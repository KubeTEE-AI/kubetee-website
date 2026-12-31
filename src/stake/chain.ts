// What /stake reads and signs. The connection, the signature check and the sending are those of /start.
import type { ApiPromise, SubmittableResult } from '@polkadot/api';
import type { SubmittableExtrinsic } from '@polkadot/api/promise/types';
import type { Signer } from '@polkadot/api/types';
import { type Chain, chainReason, connectChain, REASONS } from '../start/chain.ts';
import { PageError } from '../start/errors.ts';
import type { MintQuote } from '../start/money.ts';
import { quotePayment, quoteStake, quoteUnstake, TooSmall, type Trade } from './amounts.ts';
import type { StakeConfig } from './config.ts';
import { type Archive, type Point, present, scaled, type StateKeys } from './rewards.ts';

export type StakeCall =
  | { kind: 'stake' | 'unstake'; validator: string; trade: Trade }
  /** Burns SN90 staked with `validator` into gamma for the KubeTEE account. */
  | { kind: 'pay'; validator: string; account: string; alpha: bigint; quote: MintQuote };

export interface Validator {
  hotkey: string;
  /** The name its owner gave it on the chain, if any. Anybody can write anything there. */
  name: string | null;
  /** SN90 staked with it, by everybody. */
  alpha: bigint;
  /** Its part of the rewards, in hundredths of a percent. */
  fee: number;
  /** Only a validator with a permit gives rewards. */
  active: boolean;
}

export interface Holdings {
  /** Free TAO. */
  balance: bigint;
  positions: { hotkey: string; alpha: bigint }[];
  /** SN90 of the wallet on all validators that no lock holds. */
  free: bigint;
  /** The same positions as the rewards are read from. */
  now: Map<string, Point>;
}

export interface StakeChain {
  /** The chain as /start knows it: deposits, credit, and sending. */
  base: Chain;
  keys: StateKeys;
  /** The same node, asked as the archive node is, so that both are read by the same code. */
  node: Archive;
  /** The least TAO the chain takes for a stake, the pool's fee included. */
  minimum: bigint;
  /** What an unstake must give, in TAO, unless it takes everything. */
  least: bigint;
  /** When less TAO than this is left with a validator after an unstake, the chain unstakes the rest too. */
  leftover: bigint;
  /** Validators with a permit, and any other hotkey asked for. */
  validators(others: string[]): Promise<Validator[]>;
  holdings(coldkey: string): Promise<Holdings>;
  /** The wallet's shares with a validator. Rewards leave them alone; only staking and unstaking change them. */
  shares(coldkey: string, hotkey: string): Promise<bigint>;
  quoteStake(tao: bigint): Promise<Trade>;
  quoteUnstake(alpha: bigint): Promise<Trade>;
  quotePayment(alpha: bigint): Promise<MintQuote>;
  /** Network fee. */
  fee(payer: string, call: StakeCall): Promise<bigint>;
  /** Signs and sends; returns the SN90, TAO or gamma received. Resolves once in a block. */
  send(payer: string, signer: Signer, call: StakeCall, onSigned: () => void): Promise<bigint>;
}

Object.assign(REASONS, {
  // Of the pool: the price was already beyond the limit.
  PriceLimitExceeded: REASONS.SlippageTooHigh,
  InsufficientLiquidity: 'The pool of the subnet is too small for this amount.',
  ReservesTooLow: 'The pool of the subnet is too small for this amount.',
  NotEnoughStakeToWithdraw: 'This wallet has less SN90 staked there.',
  StakeUnavailable: 'A lock holds a part of this stake.',
  HotKeyAccountNotExists: 'This validator does not exist any more.',
  SubtokenDisabled: 'The chain does not allow staking on this subnet right now.',
  TooManyStakingHotkeys: 'This wallet already stakes with as many validators as the chain allows.',
});

const RECEIPTS = {
  stake: { event: 'StakeAdded', amount: (data: any) => data[3], nothing: 'Nothing was staked.' },
  unstake: { event: 'StakeRemoved', amount: (data: any) => data[2], nothing: 'Nothing was unstaked.' },
  pay: { event: 'GammaMinted', amount: (data: any) => data.gamma, nothing: 'No SN90 was burned.' },
};

/** An unstake can have two receipts: the chain also unstakes a rest that is too small to stay. */
export function receiptOf(kind: StakeCall['kind'], events: SubmittableResult['events']): bigint | null {
  const { event: name, amount } = RECEIPTS[kind];
  const found = events.filter(({ event }) => event.section === 'subtensorModule' && event.method === name);
  if (!found.length) return null;
  return found.reduce((sum, { event }) => sum + (amount(event.data).toBigInt() as bigint), 0n);
}

/** The call the wallet signs. The chain takes its arguments by position, two of them hotkeys: the tests check each one. */
export function signedCall(calls: ApiPromise['tx']['subtensorModule'], netuid: number, call: StakeCall): SubmittableExtrinsic {
  const worst = call.kind === 'pay' ? call.quote.minimum : call.trade.limit;
  if (worst <= 0n) throw new PageError('There is no limit for the price of this transaction. Nothing was sent.');
  switch (call.kind) {
    case 'stake':
      // The last argument is allow_partial: all of the amount, or nothing.
      return calls.addStakeLimit(call.validator, netuid, call.trade.pay, worst, false);
    case 'unstake':
      return calls.removeStakeLimit(call.validator, netuid, call.trade.pay, worst, false);
    case 'pay':
      return calls.mintGammaWithStake(call.validator, call.account, netuid, call.alpha, worst, null);
  }
}

export async function connectStake(config: StakeConfig): Promise<StakeChain> {
  const base = await connectChain(config);
  const api = base.api!;
  const { netuid } = config;
  const store = api.query.subtensorModule;
  const { swapRuntimeApi, gammaRuntimeApi, stakeInfoRuntimeApi } = api.call;

  const buy = async (tao: bigint) => {
    const { taoAmount, alphaAmount } = (await swapRuntimeApi.simSwapTaoForAlpha(netuid, tao)) as any;
    return { net: taoAmount.toBigInt() as bigint, out: alphaAmount.toBigInt() as bigint };
  };
  const sell = async (alpha: bigint) => {
    const { taoAmount, alphaAmount } = (await swapRuntimeApi.simSwapAlphaForTao(netuid, alpha)) as any;
    return { net: alphaAmount.toBigInt() as bigint, out: taoAmount.toBigInt() as bigint };
  };

  const extrinsic = (call: StakeCall) => signedCall(api.tx.subtensorModule, netuid, call);

  const least = (api.consts.subtensorModule.initialMinStake as any).toBigInt() as bigint;
  const [factor, first] = await Promise.all([store.nominatorMinRequiredStake() as any, buy(least)]);

  const keys: StateKeys = {
    now: api.query.timestamp.now.key(),
    wallet: (coldkey) => api.query.system.account.key(coldkey),
    hotkeys: (coldkey) => store.stakingHotkeys.key(coldkey),
    pool: (hotkey) => [
      store.totalHotkeyAlpha.key(hotkey, netuid),
      store.totalHotkeySharesV2.key(hotkey, netuid),
      store.alphaSharePoolEpoch.key(hotkey, netuid),
    ],
    part: (hotkey, coldkey) => [
      store.alphaV2.key(hotkey, coldkey, netuid),
      store.alphaShareEpoch.key(hotkey, coldkey, netuid),
    ],
  };
  const node: Archive = {
    send: (method, params) => {
      const { queryStorageAt } = api.rpc.state;
      const { getBlockHash, getHeader } = api.rpc.chain;
      const rpc = { state_queryStorageAt: queryStorageAt, chain_getBlockHash: getBlockHash, chain_getHeader: getHeader }[method] as any;
      return rpc.raw(...params);
    },
  };

  return {
    base,
    minimum: least + (least - first.net),
    least,
    leftover: (least * factor.toBigInt()) / 1_000_000n,
    keys,
    node,
    async validators(others) {
      const permits = ((await store.validatorPermit(netuid)) as any).toJSON() as boolean[];
      const uids = permits.flatMap((permit, uid) => (permit ? [uid] : []));
      const permitted = (await store.keys.multi(uids.map((uid) => [netuid, uid]))).map(String);
      const hotkeys = [...new Set([...permitted, ...others])];
      const [alphas, fees, owners] = await Promise.all([
        store.totalHotkeyAlpha.multi(hotkeys.map((hotkey) => [hotkey, netuid])) as Promise<any[]>,
        store.delegates.multi(hotkeys) as Promise<any[]>,
        store.owner.multi(hotkeys),
      ]);
      const identities = (await store.identitiesV2.multi(owners)) as any[];
      return hotkeys.map((hotkey, i) => ({
        hotkey,
        name: identities[i].isSome ? new TextDecoder().decode(identities[i].unwrap().name.toU8a(true)).trim().slice(0, 40) || null : null,
        alpha: alphas[i].toBigInt(),
        fee: Math.round((fees[i].toNumber() / 65_535) * 10_000),
        active: i < permitted.length,
      }));
    },
    async holdings(coldkey) {
      const [balance, stakes, availability] = await Promise.all([
        base.balance(coldkey),
        stakeInfoRuntimeApi.getStakeInfoForColdkey(coldkey) as Promise<any>,
        stakeInfoRuntimeApi.getStakeAvailabilityForColdkeys([coldkey], [netuid]) as Promise<any>,
      ]);
      const positions = [...stakes]
        .filter((stake: any) => stake.netuid.toNumber() === netuid && stake.stake.toBigInt() > 0n)
        .map((stake: any) => ({ hotkey: stake.hotkey.toString(), alpha: stake.stake.toBigInt() as bigint }))
        .sort((a, b) => (a.alpha < b.alpha ? 1 : -1));
      let free = 0n;
      for (const subnets of availability.values()) for (const one of subnets.values()) free = one.available.toBigInt();
      return { balance, positions, free, now: await present(node, keys, coldkey, positions.map(({ hotkey }) => hotkey)) };
    },
    async shares(coldkey, hotkey) {
      const { mantissa, exponent } = (await store.alphaV2(hotkey, coldkey, netuid)) as any;
      return scaled(mantissa.toBigInt(), exponent.toNumber());
    },
    quoteStake: (tao) => quoteStake(tao, buy),
    quoteUnstake: (alpha) => quoteUnstake(alpha, sell),
    async quotePayment(alpha) {
      const quote = (await gammaRuntimeApi.simMintGammaWithStake(netuid, alpha)) as any;
      if (quote.isErr) {
        const error = quote.asErr;
        const reason = chainReason(error.isModule ? api.registry.findMetaError(error.asModule).name : error.type);
        throw reason === REASONS.AmountTooLow ? new TooSmall(reason) : new PageError(reason);
      }
      return quotePayment(quote.asOk[2].toBigInt());
    },
    async fee(payer, call) {
      return (await extrinsic(call).paymentInfo(payer)).partialFee.toBigInt();
    },
    send(payer, signer, call, onSigned) {
      const { nothing } = RECEIPTS[call.kind];
      const receipt = (events: SubmittableResult['events']) => receiptOf(call.kind, events);
      return base.mint({ payer, signer, call: extrinsic(call), receipt, nothing }, onSigned);
    },
  };
}
