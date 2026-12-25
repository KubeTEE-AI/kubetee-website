import { ApiPromise, WsProvider } from '@polkadot/api';
import type { SubmittableExtrinsic } from '@polkadot/api/promise/types';
import type { Signer } from '@polkadot/api/types';
import type { SubmittableResult } from '@polkadot/api';
import type { Account } from './account.ts';
import type { StartConfig } from './config.ts';
import type { MintQuote } from './money.ts';

/**
 * rejected: nothing was sent. failed: the chain refused it, and at most the network fee was paid.
 * unknown: it was sent, and this page lost sight of it.
 */
export class TransactionError extends Error {
  constructor(
    readonly outcome: 'rejected' | 'failed' | 'unknown',
    message: string,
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

export interface Chain {
  genesis: string;
  gammaFor(tao: bigint): Promise<bigint>;
  /** Free TAO of an address. */
  balance(address: string): Promise<bigint>;
  /** Network fee of the payment. */
  fee(payment: Omit<Payment, 'signer'>): Promise<bigint>;
  /** Buys gamma for the account; returns the gamma bought. Resolves once in a block. */
  mint(payment: Payment, onSent: () => void): Promise<bigint>;
  /** Gamma bought for the account and not yet turned into credit. */
  deposit(hotkey: string): Promise<bigint>;
  /** Gamma the account has turned into KubeTEE credit, ever. */
  spent(hotkey: string): Promise<bigint>;
  spend(account: Account, gamma: bigint): Promise<void>;
}

const REASONS: Record<string, string> = {
  SlippageTooHigh: 'The price moved while you were confirming, so nothing was bought. Only the network fee was paid.',
  NotEnoughBalanceToStake: 'This wallet does not hold enough TAO. Only the network fee was paid.',
  TaoUsdPriceUnavailable: 'The chain has no fresh TAO price right now. Try again in a few minutes.',
  GammaDisabled: 'Credit cannot be bought on the chain right now. Try again later.',
  AmountTooLow: 'This amount is too small.',
};

export const chainReason = (name: string) => REASONS[name] ?? `The chain refused the transaction (${name}).`;

export async function connectChain(config: StartConfig): Promise<Chain> {
  const provider = new WsProvider(config.rpc, 2500, {}, 20_000);
  const ready = ApiPromise.create({ provider, noInitWarn: true, throwOnConnect: false });
  const api = await withTimeout(ready, 30_000, 'The Bittensor network did not answer. Check your connection and reload.');
  const genesis = api.genesisHash.toHex();
  if (config.genesis && genesis !== config.genesis) {
    await api.disconnect();
    throw new Error('The network endpoint is not Bittensor. Stop here and tell KubeTEE.');
  }
  const { netuid, service } = config;
  const { subtensorModule } = api.query;
  if (((await subtensorModule.services(netuid, service)) as any).isNone) {
    throw new Error('KubeTEE does not sell credit on the chain right now. Try again later.');
  }
  const gammaApi = api.call.gammaRuntimeApi;
  const mintCall = ({ hotkey, quote }: Omit<Payment, 'signer'>) =>
    api.tx.subtensorModule.mintGamma(hotkey, netuid, quote.tao, quote.minimum, null);

  function moduleError(error: any): string {
    return error.isModule ? api.registry.findMetaError(error.asModule).name : error.type ?? 'unknown error';
  }

  function submit(signed: SubmittableExtrinsic, onSent?: () => void): Promise<SubmittableResult> {
    return new Promise((resolve, reject) => {
      let stop: (() => void) | undefined;
      let done = false;
      const finish = (act: () => void) => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        stop?.();
        act();
      };
      const lost = () =>
        finish(() => reject(new TransactionError('unknown', 'This page lost sight of the transaction.')));
      const timer = setTimeout(lost, 120_000);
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
          else onSent?.();
        })
        .catch((error: Error) => {
          // 1010 and its neighbours are the node refusing the transaction before it enters the pool,
          // except 1013: the same transaction is there already.
          const refused = /^10(?!13)\d\d:/.test(error.message);
          finish(() =>
            reject(
              refused
                ? new TransactionError('failed', 'The network refused the transaction. Nothing was paid.')
                : new TransactionError('unknown', 'This page lost sight of the transaction.'),
            ),
          );
        });
    });
  }

  return {
    genesis,
    async gammaFor(tao) {
      const quote = (await gammaApi.simMintGamma(netuid, tao)) as any;
      if (quote.isErr) throw new Error(chainReason(moduleError(quote.asErr)));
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
    async mint(payment, onSent) {
      const call = mintCall(payment);
      let signed: SubmittableExtrinsic;
      try {
        signed = await call.signAsync(payment.payer, {
          signer: payment.signer,
          nonce: -1,
          // A wallet with a Ledger may have to add a metadata hash and return the whole transaction.
          withSignedTransaction: true,
        });
      } catch {
        throw new TransactionError('rejected', 'The wallet did not sign. Nothing was paid.');
      }
      // The library accepts any call in a transaction the wallet returns; this page does not.
      if (signed.method.toHex() !== call.method.toHex()) {
        throw new TransactionError('rejected', 'The wallet signed something else than this payment. Nothing was sent.');
      }
      const result = await submit(signed, onSent);
      const minted = result.events.find(({ event }) => event.section === 'subtensorModule' && event.method === 'GammaMinted');
      if (!minted) throw new TransactionError('unknown', 'The payment is in a block without its receipt.');
      return (minted.event.data as any).gamma.toBigInt();
    },
    async deposit(hotkey) {
      const info = (await gammaApi.getGammaDeposit(netuid, hotkey)) as any;
      return info.isSome ? info.unwrap().deposit.balance.toBigInt() : 0n;
    },
    async spent(hotkey) {
      return ((await subtensorModule.gammaSpent(netuid, service, hotkey)) as any).toBigInt();
    },
    async spend(account, gamma) {
      const signed = await api.tx.subtensorModule.spendGamma(service, netuid, gamma).signAsync(account, { nonce: -1 });
      await submit(signed);
    },
  };
}

function withTimeout<T>(work: Promise<T>, ms: number, message: string): Promise<T> {
  return Promise.race([
    work,
    new Promise<never>((_, reject) => setTimeout(() => reject(new Error(message)), ms)),
  ]);
}
