// From one wallet confirmation to an API key. Every step can be picked up again from the account
// alone: the chain and the gateway hold the state, this page holds none.
import type { Account } from './account.ts';
import { type Chain, type Payment, TransactionError } from './chain.ts';
import { PageError, told } from './errors.ts';
import { type Gateway, GatewayError, keyAlias } from './gateway.ts';

export type Step = 'wallet' | 'payment' | 'credit' | 'key';

export interface Services {
  chain: Chain;
  gateway: Gateway;
  onStep?: (step: Step) => void;
  /** Something the visitor should read while the page works, or '' to take it away. */
  onNotice?: (text: string) => void;
  sleep?: (ms: number) => Promise<void>;
}

export interface AccountState {
  /** Paid for and not turned into credit yet. */
  deposit: bigint;
  /** Turned into credit, ever. */
  spent: bigint;
  /** Lifetime credit at KubeTEE, bonus included. */
  credited: bigint;
  /** Credit left to use. */
  remaining: bigint;
  /** The only wallet that can add credit, or null before the first payment. */
  payer: string | null;
}

export interface Receipt {
  key: string;
  /** What the list of keys calls it. */
  name: string;
  credited: bigint;
  remaining: bigint;
}

const POLL_MS = 6_000;
const CREDIT_TRIES = 50; // about five minutes
/** The gateway rounds credit to a millionth of a dollar, up or down. The chain counts finer. */
const ROUNDING = 2_000n;
const LOST_TRIES = 150; // fifteen minutes; a transaction usually expires within nine

const pause = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/**
 * The account as the chain and KubeTEE see it. It also proves, before any payment, that KubeTEE
 * answers this browser and accepts this account's signature.
 */
export async function readAccount({ chain, gateway }: Services, account: Account): Promise<AccountState> {
  const [deposit, spent, payer, balance] = await Promise.all([
    chain.deposit(account.address),
    chain.spent(account.address),
    chain.payer(account.address),
    gateway.credited(account),
  ]);
  return { deposit, spent, payer, ...balance };
}

/** A payment that may or may not have been made, and the account as it was before. */
export class LostPayment extends TransactionError {
  constructor(
    readonly before: AccountState,
    expires: number | null,
  ) {
    super(
      'unknown',
      'This page cannot tell whether the payment went through. Do not pay again: look again here, or open your account file on this page in ten minutes.',
      expires,
    );
  }
}

/** Pays, turns the payment into credit and makes a key. The wallet is asked once. */
export async function payAndCreateKey(
  services: Services,
  account: Account,
  payment: Payment,
): Promise<Receipt> {
  const { chain, onStep } = services;
  const before = await readAccount(services, account);
  onStep?.('wallet');
  try {
    await chain.mint(payment, () => onStep?.('payment'));
  } catch (error) {
    if (!(error instanceof TransactionError) || error.outcome !== 'unknown') throw error;
    return resume(services, account, new LostPayment(before, error.expires));
  }
  return finish(services, account, before);
}

/**
 * Looks for a payment this page lost sight of, until it has arrived or no longer can, and goes on
 * with it. It never asks for another one.
 */
export async function resume(services: Services, account: Account, lost: LostPayment): Promise<Receipt> {
  const { chain, onStep, onNotice, sleep = pause } = services;
  const { before } = lost;
  onStep?.('payment');
  onNotice?.('This page lost sight of the payment and is looking for it on the chain. Do not pay again. This can take ten minutes.');
  const paid = await cameThrough(chain, lost, sleep, async () => {
    // Another tab may have turned it into credit already, so count both.
    const now = (await chain.deposit(account.address)) + (await chain.spent(account.address));
    return now > before.deposit + before.spent;
  });
  if (paid === null) throw lost;
  if (!paid) {
    throw new TransactionError('failed', 'The payment did not reach the chain in time, and it no longer can. Nothing was paid.');
  }
  onNotice?.('');
  return finish(services, account, before);
}

/** Whether a transaction this page lost sight of has landed: yes, no and never will, or null for no answer. */
async function cameThrough(
  chain: Chain,
  { expires }: TransactionError,
  sleep: (ms: number) => Promise<void>,
  landed: () => Promise<boolean>,
): Promise<boolean | null> {
  for (let i = 0; i < LOST_TRIES; i++) {
    try {
      // In this order: whether it can still land, and only then whether it has.
      const over = expires !== null && (await chain.finalized().catch(() => 0)) >= expires;
      if (await landed()) return true;
      if (over) return false;
    } catch {
      // The connection may be back at the next try.
    }
    await sleep(POLL_MS);
  }
  return null;
}

/** Turns whatever the account holds into credit, waits for it and makes a key. */
export async function finish(
  services: Services,
  account: Account,
  before?: AccountState,
): Promise<Receipt> {
  const { chain, gateway, onStep, sleep = pause } = services;
  let paid = !!before;
  try {
    const start = before ?? (await readAccount(services, account));
    if (!start.deposit && !start.spent && !start.credited && !before) {
      throw new PageError('No payment has reached this account, so there is no credit to make a key for.');
    }
    const deposit = await chain.deposit(account.address);
    paid ||= deposit > 0n;
    onStep?.('credit');
    if (deposit > 0n) await spendAll(chain, account, deposit, sleep);
    const spent = await chain.spent(account.address);
    const grown = start.credited + (spent - start.spent);
    const target = grown > spent ? grown : spent;
    const balance = await waitForCredit(gateway, account, target - ROUNDING, sleep);
    onStep?.('key');
    const name = keyAlias();
    return { key: await gateway.createKey(account, name), name, ...balance };
  } catch (error) {
    if (!paid) throw error;
    throw new PageError(
      `Your payment is safe in your account. Nothing is lost. ${told(error)} Press \u201cTry to finish\u201d, or open your account file here later.`,
    );
  }
}

async function spendAll(chain: Chain, account: Account, deposit: bigint, sleep: (ms: number) => Promise<void>) {
  const gone = async () => (await chain.deposit(account.address)) < deposit;
  try {
    await chain.spend(account, deposit);
  } catch (error) {
    // Another tab may have been first, or the answer was lost: the chain says whether it is done.
    if (error instanceof TransactionError && error.outcome === 'unknown') {
      if (await cameThrough(chain, error, sleep, gone)) return;
    } else {
      await sleep(POLL_MS);
      if (await gone()) return;
    }
    throw error;
  }
}

async function waitForCredit(
  gateway: Gateway,
  account: Account,
  target: bigint,
  sleep: (ms: number) => Promise<void>,
) {
  for (let i = 0; i < CREDIT_TRIES; i++) {
    try {
      const balance = await gateway.credited(account);
      if (balance.credited >= target) return balance;
    } catch (error) {
      if (!(error instanceof GatewayError) || error.code === 'clock_or_signature') throw error;
    }
    await sleep(POLL_MS);
  }
  throw new PageError('The credit has not appeared yet.');
}
