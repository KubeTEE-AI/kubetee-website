import { ApiPromise, WsProvider } from '@polkadot/api';
import type { SubmittableExtrinsic } from '@polkadot/api/promise/types';
import type { Signer } from '@polkadot/api/types';
import type { SubmittableResult } from '@polkadot/api';
import { encodeAddress } from '@polkadot/util-crypto';
import type { Account } from './account.ts';
import type { StartConfig } from './config.ts';
import { PageError } from './errors.ts';
import type { MintQuote } from './money.ts';

/**
 * rejected: nothing was sent. failed: the chain refused it, and at most the network fee was paid.
 * unknown: it was sent, and this page lost sight of it.
 */
export class TransactionError extends PageError {
  constructor(
    readonly outcome: 'rejected' | 'failed' | 'unknown',
    message: string,
    /** For unknown: from this block on it can no longer arrive. Null when the page cannot say. */
    readonly expires: number | null = null,
  ) {
    super(message);
  }
}

export interface Payment {
  payer: string;
  signer: Signer;
  /** The KubeTEE account credited. */
  hotkey: string;
  quote: MintQuote;
}

/**
 * Another call of the visitor's wallet: /stake has three. `mint` signs, checks and sends it exactly as it
 * does a payment. The code for it stands behind PUBLIC_STAKE_PAGE, which is read when the site is built:
 * without /stake it is not in the site, and /start is the same, byte for byte.
 */
export interface OtherCall {
  payer: string;
  signer: Signer;
  call: SubmittableExtrinsic;
  /** The amount its events tell, or null without a receipt. */
  receipt: (events: SubmittableResult['events']) => bigint | null;
  /** What to say when the chain refused it, such as "Nothing was staked." */
  nothing: string;
}

export interface Chain {
  genesis: string;
  /** For /stake, and only in a build that has it. */
  api?: ApiPromise;
  gammaFor(tao: bigint): Promise<bigint>;
  /** Free TAO of an address. */
  balance(address: string): Promise<bigint>;
  /** Network fee of the payment. */
  fee(payment: Omit<Payment, 'signer'>): Promise<bigint>;
  /** Buys gamma for the account; returns the gamma bought. Resolves once in a block. */
  mint(payment: Payment | OtherCall, onSigned: () => void): Promise<bigint>;
  /** Gamma bought for the account and not yet turned into credit. */
  deposit(hotkey: string): Promise<bigint>;
  /** The only wallet the chain lets pay into the account, or null before its first payment. */
  payer(hotkey: string): Promise<string | null>;
  /** Gamma the account has turned into KubeTEE credit, ever. */
  spent(hotkey: string): Promise<bigint>;
  spend(account: Account, gamma: bigint): Promise<void>;
  /** The newest block that can no longer be undone. */
  finalized(): Promise<number>;
}

/** /stake adds the refusals only it can meet. */
export const REASONS: Record<string, string> = {
  SlippageTooHigh: 'The price moved too much.',
  NotEnoughBalanceToStake: 'This wallet does not hold enough TAO.',
  TaoUsdPriceUnavailable: 'The chain has no fresh TAO price right now. Try again in a few minutes.',
  GammaDisabled: 'Credit cannot be bought on the chain right now. Try again later.',
  AmountTooLow: 'This amount is too small.',
  NonAssociatedColdKey: 'This KubeTEE account belongs to another wallet. Pay from the wallet that paid the first time.',
  TooManyGammaDeposits:
    'This wallet already has as many accounts as the chain allows. Open the file of one of them to add credit.',
  ColdkeySwapAnnounced: 'This wallet is being replaced by another one (a coldkey swap), so it cannot pay.',
};

export const chainReason = (name: string) => REASONS[name] ?? `The chain refused the transaction (${name}).`;

/**
 * A block from which a transaction signed by now can no longer arrive, or null if it never expires.
 * It is a little late on purpose: `head` comes from one node, and another may be some blocks ahead.
 */
export function expiryBlock(era: any, head: number): number | null {
  return era.isMortalEra ? head + era.asMortalEra.period.toNumber() + 8 : null;
}

export async function connectChain(config: StartConfig): Promise<Chain> {
  const provider = new WsProvider(config.rpc, 2500, {}, 20_000);
  const ready = ApiPromise.create({ provider, noInitWarn: true, throwOnConnect: false });
  const api = await withTimeout(ready, 30_000, 'The Bittensor network did not answer. Check your connection and reload.');
  const genesis = api.genesisHash.toHex();
  if (config.genesis && genesis !== config.genesis) {
    await api.disconnect();
    throw new PageError('The network endpoint is not Bittensor. Stop here and tell KubeTEE.');
  }
  const { netuid, service } = config;
  const { subtensorModule } = api.query;
  if (((await subtensorModule.services(netuid, service)) as any).isNone) {
    throw new PageError('KubeTEE does not sell credit on the chain right now. Try again later.');
  }
  const gammaApi = api.call.gammaRuntimeApi;
  const mintCall = ({ hotkey, quote }: Omit<Payment, 'signer'>) =>
    api.tx.subtensorModule.mintGamma(hotkey, netuid, quote.tao, quote.minimum, null);

  function moduleError(error: any): string {
    return error.isModule ? api.registry.findMetaError(error.asModule).name : error.type ?? 'unknown error';
  }

  function connected(): Promise<unknown> {
    if (api.isConnected) return Promise.resolve();
    const back = new Promise((resolve) => api.once('connected', () => resolve(null)));
    return withTimeout(back, 30_000, 'The connection to the network was lost.');
  }

  const height = async () => (await api.rpc.chain.getHeader()).number.toNumber();

  /** `seen` is the height before the signature: after a new connection the next node may be behind. */
  async function submit(signed: SubmittableExtrinsic, seen: number): Promise<SubmittableResult> {
    // The connection may have been cut while the wallet was open. Nothing is sent before it is back,
    // so until then the answer is certain: nothing was paid.
    const expires = await connected()
      .then(height)
      .then((head) => expiryBlock(signed.era, Math.max(seen, head)))
      .catch(() => {
        throw new TransactionError('rejected', 'The connection to the network was lost before anything was sent.');
      });
    return new Promise((resolve, reject) => {
      let stop: (() => void) | undefined;
      let done = false;
      const finish = (act: () => void) => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        api.off('disconnected', lost);
        stop?.();
        act();
      };
      const lost = () =>
        finish(() => reject(new TransactionError('unknown', 'This page lost sight of the transaction.', expires)));
      const timer = setTimeout(lost, 120_000);
      // A phone cuts the connection while the wallet is in front, and news of a transaction does
      // not come back with it: the caller then asks the chain.
      api.on('disconnected', lost);
      signed
        .send((result: SubmittableResult) => {
          const { status, dispatchError } = result;
          if (status.isInBlock || status.isFinalized) {
            finish(() =>
              dispatchError
                ? reject(new TransactionError('failed', chainReason(moduleError(dispatchError))))
                : resolve(result),
            );
          } else if (status.isInvalid || status.isDropped || status.isUsurped || status.isFinalityTimeout) {
            lost();
          }
        })
        .then((unsubscribe: () => void) => {
          stop = unsubscribe;
          if (done) unsubscribe();
        })
        .catch((error: Error) => {
          // 1010 and its neighbours are the node refusing the transaction before it enters the pool,
          // except 1013: the same transaction is there already.
          // For the calls of /stake also 1012: it was there, and may be in a block by now.
          const ofStake = import.meta.env.PUBLIC_STAKE_PAGE && !['mintGamma', 'spendGamma'].includes(signed.method.method);
          const refused = (ofStake ? /^10(?!1[23])\d\d:/ : /^10(?!13)\d\d:/).test(error.message);
          if (refused) finish(() => reject(new TransactionError('failed', 'The network refused the transaction.')));
          else lost();
        });
    });
  }

  return {
    genesis,
    ...(import.meta.env.PUBLIC_STAKE_PAGE ? { api } : {}),
    async gammaFor(tao) {
      const quote = (await gammaApi.simMintGamma(netuid, tao)) as any;
      if (quote.isErr) throw new PageError(chainReason(moduleError(quote.asErr)));
      return quote.asOk[2].toBigInt();
    },
    async balance(address) {
      const { data } = (await api.query.system.account(address)) as any;
      const free: bigint = data.free.toBigInt();
      const frozen: bigint = data.frozen?.toBigInt() ?? 0n;
      return free > frozen ? free - frozen : 0n;
    },
    async fee(payment) {
      return (await mintCall(payment).paymentInfo(payment.payer)).partialFee.toBigInt();
    },
    async mint(payment, onSigned) {
      const call = import.meta.env.PUBLIC_STAKE_PAGE && 'call' in payment ? payment.call : mintCall(payment as Payment);
      const head = await height().catch(() => 0);
      let signed: SubmittableExtrinsic;
      try {
        signed = await call.signAsync(payment.payer, {
          signer: payment.signer,
          nonce: -1,
          // A wallet with a Ledger may have to add a metadata hash and return the whole transaction.
          withSignedTransaction: true,
        });
      } catch {
        const nothing = import.meta.env.PUBLIC_STAKE_PAGE && 'call' in payment ? payment.nothing : 'Nothing was paid.';
        throw new TransactionError('rejected', `The wallet did not sign. ${nothing}`);
      }
      // The library accepts any call in a transaction the wallet returns; this page does not.
      if (signed.method.toHex() !== call.method.toHex()) {
        throw new TransactionError('rejected', 'The wallet signed something else than this payment. Nothing was sent.');
      }
      onSigned();
      const result = await submit(signed, head).catch((error) => {
        if (!(error instanceof TransactionError) || error.outcome !== 'failed') throw error;
        const nothing = import.meta.env.PUBLIC_STAKE_PAGE && 'call' in payment ? payment.nothing : 'Nothing was bought.';
        throw new TransactionError('failed', `${error.message} ${nothing} At most the network fee was paid.`);
      });
      if (import.meta.env.PUBLIC_STAKE_PAGE && 'call' in payment) {
        const amount = payment.receipt(result.events);
        if (amount === null) throw new TransactionError('unknown', 'The transaction is in a block without its receipt.');
        return amount;
      }
      const minted = result.events.find(({ event }) => event.section === 'subtensorModule' && event.method === 'GammaMinted');
      if (!minted) throw new TransactionError('unknown', 'The payment is in a block without its receipt.');
      return (minted.event.data as any).gamma.toBigInt();
    },
    async deposit(hotkey) {
      const info = (await gammaApi.getGammaDeposit(netuid, hotkey)) as any;
      return info.isSome ? info.unwrap().deposit.balance.toBigInt() : 0n;
    },
    async payer(hotkey) {
      const info = (await gammaApi.getGammaDeposit(netuid, hotkey)) as any;
      return info.isSome ? encodeAddress(info.unwrap().deposit.coldkey.toU8a(), 42) : null;
    },
    async spent(hotkey) {
      return ((await subtensorModule.gammaSpent(netuid, service, hotkey)) as any).toBigInt();
    },
    async spend(account, gamma) {
      const head = await height();
      const signed = await api.tx.subtensorModule.spendGamma(service, netuid, gamma).signAsync(account, { nonce: -1 });
      await submit(signed, head);
    },
    async finalized() {
      const { number } = await api.rpc.chain.getHeader(await api.rpc.chain.getFinalizedHead());
      return number.toNumber();
    },
  };
}

function withTimeout<T>(work: Promise<T>, ms: number, message: string): Promise<T> {
  return Promise.race([
    work,
    new Promise<never>((_, reject) => setTimeout(() => reject(new PageError(message)), ms)),
  ]);
}
