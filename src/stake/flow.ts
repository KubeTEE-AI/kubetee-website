// Staking, unstaking, and paying with staked SN90. A payment runs through the steps of /start.
import type { Signer } from '@polkadot/api/types';
import type { Account } from '../start/account.ts';
import { TransactionError } from '../start/chain.ts';
import { PageError } from '../start/errors.ts';
import { cameThrough, payAndCreateKey, type Receipt, type Services, type Step } from '../start/flow.ts';
import type { Gateway } from '../start/gateway.ts';
import type { StakeCall, StakeChain } from './chain.ts';

export type StakeStep = Exclude<Step, 'key'>;

interface StakeServices extends Pick<Services, 'onNotice' | 'sleep'> {
  chain: StakeChain;
  onStep?: (step: StakeStep) => void;
}

const pause = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** A stake or an unstake that may or may not have happened. */
export class LostChange extends TransactionError {
  constructor(
    readonly payer: string,
    readonly call: StakeCall,
    /** The wallet's shares with the validator before it. */
    readonly before: bigint,
    expires: number | null,
  ) {
    super(
      'unknown',
      'This page cannot tell whether the transaction went through. Do not send it again: look again here, or reload this page in ten minutes and read your stake.',
      expires,
    );
  }
}

/** Sends one stake or unstake. Returns what the wallet received, or null when only the changed stake shows that it arrived. */
export async function changeStake(services: StakeServices, payer: string, signer: Signer, call: StakeCall): Promise<bigint | null> {
  const { chain, onStep } = services;
  const before = await chain.shares(payer, call.validator);
  onStep?.('wallet');
  try {
    return await chain.send(payer, signer, call, () => onStep?.('payment'));
  } catch (error) {
    if (!(error instanceof TransactionError) || error.outcome !== 'unknown') throw error;
    return lookAgain(services, new LostChange(payer, call, before, error.expires));
  }
}

/** Looks for it until it has arrived or no longer can. It never sends another one. */
export async function lookAgain({ chain, onStep, onNotice, sleep = pause }: StakeServices, lost: LostChange): Promise<null> {
  const { payer, call, before } = lost;
  onStep?.('payment');
  onNotice?.('This page lost sight of the transaction and is looking for it on the chain. Do not send it again. This can take ten minutes.');
  const landed = async () => {
    const now = await chain.shares(payer, call.validator);
    return call.kind === 'stake' ? now > before : now < before;
  };
  const arrived = await cameThrough(chain.base, lost, sleep, landed);
  if (arrived === null) throw lost;
  onNotice?.('');
  if (arrived) return null;
  const nothing = call.kind === 'stake' ? 'Nothing was staked.' : 'Nothing was unstaked.';
  throw new TransactionError('failed', `The transaction did not reach the chain in time, and it no longer can. ${nothing}`);
}

/** The services of /start for this page: credit, and no new API key. The keys of the account use the credit as it is. */
export function creditOnly({ chain, gateway, onStep, ...rest }: StakeServices & { gateway: Gateway }): Services {
  return {
    ...rest,
    chain: chain.base,
    gateway: { ...gateway, createKey: async () => '' },
    onStep: (step) => step !== 'key' && onStep?.(step),
  };
}

/**
 * Burns SN90 into gamma for the account and turns it into credit. The wallet is asked once. It is not asked
 * when its shares are no longer those the page has `seen`, or when a payment waits in the account: then
 * another tab may have paid, and the same rewards would be burned twice.
 */
export async function payWithStake(
  services: StakeServices & { gateway: Gateway },
  payer: string,
  signer: Signer,
  account: Account,
  call: StakeCall & { kind: 'pay' },
  seen: bigint,
): Promise<Receipt> {
  if (call.account !== account.address) throw new PageError('This payment is for another account than the one that is open.');
  const { chain } = services;
  const credit = creditOnly(services);
  // Only the first step differs from /start: SN90 pays instead of TAO.
  const mint = async (_: unknown, onSigned: () => void) => {
    const [deposit, { now }] = await Promise.all([chain.base.deposit(account.address), chain.holdings(payer)]);
    if (deposit) throw new PageError('A payment in this account waits to become credit. Go back and finish it first. Nothing was paid now.');
    if (now.get(call.validator)?.mine !== seen) {
      throw new PageError('Your stake has changed, perhaps by a payment in another tab. Go back and check the amount. Nothing was paid now.');
    }
    return chain.send(payer, signer, call, onSigned);
  };
  const payment = { payer, signer, hotkey: account.address, quote: call.quote };
  return payAndCreateKey({ ...credit, chain: { ...credit.chain, mint } }, account, payment);
}
