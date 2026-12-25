// From one wallet confirmation to an API key. Every step can be picked up again from the account
// alone: the chain and the gateway hold the state, this page holds none.
import type { Account } from './account.ts';
import { type Chain, type Payment, TransactionError } from './chain.ts';
import { type Gateway, GatewayError, keyAlias } from './gateway.ts';

export type Step = 'wallet' | 'payment' | 'credit' | 'key';

export interface Services {
  chain: Chain;
  gateway: Gateway;
  onStep?: (step: Step) => void;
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
}

export interface Receipt {
  key: string;
  credited: bigint;
  remaining: bigint;
}

const POLL_MS = 6_000;
const CREDIT_TRIES = 50; // about five minutes
const LOST_TRIES = 20; // two minutes, longer than a transaction stays valid once lost

const pause = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/**
 * The account as the chain and KubeTEE see it. It also proves, before any payment, that KubeTEE
 * answers this browser and accepts this account's signature.
 */
export async function readAccount({ chain, gateway }: Services, account: Account): Promise<AccountState> {
  const [deposit, spent, balance] = await Promise.all([
    chain.deposit(account.address),
    chain.spent(account.address),
    gateway.credited(account),
  ]);
  return { deposit, spent, ...balance };
}

/** Pays, turns the payment into credit and makes a key. The wallet is asked once. */
export async function payAndCreateKey(
  services: Services,
  account: Account,
  payment: Payment,
): Promise<Receipt> {
  const { chain, onStep, sleep = pause } = services;
  const before = await readAccount(services, account);
  onStep?.('wallet');
  try {
    await chain.mint(payment, () => onStep?.('payment'));
  } catch (error) {
    if (!(error instanceof TransactionError) || error.outcome !== 'unknown') throw error;
    // It may still have gone through. The deposit says so; never ask for a second payment.
    if (!(await arrived(chain, account.address, before.deposit, sleep))) {
      throw new TransactionError(
        'unknown',
        'This page cannot tell whether the payment went through. Do not pay again: open your account file here in a few minutes, and the page will finish it or show that nothing was paid.',
      );
    }
  }
  return finish(services, account, before);
}

async function arrived(chain: Chain, hotkey: string, before: bigint, sleep: (ms: number) => Promise<void>) {
  for (let i = 0; i < LOST_TRIES; i++) {
    const now = await chain.deposit(hotkey).catch(() => before);
    if (now > before) return true;
    await sleep(POLL_MS);
  }
  return false;
}

/** Turns whatever the account holds into credit, waits for it and makes a key. */
export async function finish(
  services: Services,
  account: Account,
  before?: AccountState,
): Promise<Receipt> {
  const { chain, gateway, onStep, sleep = pause } = services;
  const start = before ?? (await readAccount(services, account));
  onStep?.('credit');
  const deposit = await chain.deposit(account.address);
  if (deposit > 0n) {
    try {
      await chain.spend(account, deposit);
    } catch (error) {
      // Lost or refused as a duplicate: the chain says whether the deposit is gone.
      await sleep(POLL_MS);
      if ((await chain.deposit(account.address)) > 0n) throw error;
    }
  }
  const spent = await chain.spent(account.address);
  const grown = start.credited + (spent - start.spent);
  const target = grown > spent ? grown : spent;
  const balance = await waitForCredit(gateway, account, target, sleep);
  onStep?.('key');
  return { key: await gateway.createKey(account, keyAlias()), ...balance };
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
  throw new Error(
    'Your payment is on the chain, but the credit has not appeared yet. Nothing is lost: open your account file here later to get your key.',
  );
}
