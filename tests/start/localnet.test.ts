// The page's own chain and signing code against a real Bittensor runtime, on a local chain
// (see localnet-setup.ts). Skipped unless START_LOCALNET=1.
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import type { ApiPromise } from '@polkadot/api';
import type { Signer } from '@polkadot/api/types';
import type { KeyringPair } from '@polkadot/keyring/types';
import { createAccount, encryptAccount, openAccount } from '../../src/start/account.ts';
import { type Chain, connectChain } from '../../src/start/chain.ts';
import { startConfig } from '../../src/start/config.ts';
import { finish, payAndCreateKey, readAccount } from '../../src/start/flow.ts';
import { gatewayClient } from '../../src/start/gateway.ts';
import { quoteForUsd, UNIT } from '../../src/start/money.ts';
import { localGateway } from './local-gateway.ts';
import { enableGamma } from './localnet-setup.ts';

const config = startConfig({ PUBLIC_START_PAGE: 'local' })!;
const usd = (n: number) => BigInt(n) * UNIT;
const sleep = () => new Promise<void>((resolve) => setTimeout(resolve, 300));

/** Signs what a wallet extension is given: the JSON payload, not the page's own objects. */
export function extensionSigner(api: ApiPromise, pair: KeyringPair, prompts: any[]): Signer {
  return {
    signPayload: async (payload) => {
      prompts.push(payload);
      const raw = api.registry.createType('ExtrinsicPayload', payload, { version: payload.version });
      return { id: prompts.length, ...raw.sign(pair) };
    },
  };
}

describe.skipIf(!process.env.START_LOCALNET)('on a local chain', () => {
  let api: ApiPromise, alice: KeyringPair, chain: Chain;
  beforeAll(async () => {
    ({ api, alice } = await enableGamma(config.service));
    chain = await connectChain(config);
  }, 60_000);
  afterAll(() => api?.disconnect());

  const services = () => {
    const { fetcher } = localGateway({ receiver: config.service, spent: (hotkey) => chain.spent(hotkey) });
    return { chain, gateway: gatewayClient(config.gateway, config.service, fetcher), sleep };
  };

  it('buys credit and gets a key with one wallet prompt', async () => {
    const account = await createAccount();
    const quote = await quoteForUsd(usd(10), chain.gammaFor);
    const prompts: any[] = [];
    const payment = { payer: alice.address, signer: extensionSigner(api, alice, prompts), hotkey: account.address, quote };
    expect(await chain.fee(payment)).toBeGreaterThan(0n);
    const held = await chain.balance(alice.address);

    const receipt = await payAndCreateKey(services(), account, payment);

    expect(prompts).toHaveLength(1);
    expect(receipt.key).toMatch(/^sk-local-test-web-/);
    const state = await readAccount(services(), account);
    expect(state.deposit).toBe(0n);
    expect(state.spent).toBeGreaterThanOrEqual(quote.minimum);
    expect(receipt.credited).toBe(state.spent * 2n);
    expect(held - (await chain.balance(alice.address))).toBeGreaterThanOrEqual(quote.tao);
    // The account itself never held TAO and is owned by nobody on the chain.
    expect(await chain.balance(account.address)).toBe(0n);
  }, 60_000);

  it('finishes from the saved file when the page closed right after the payment', async () => {
    const account = await createAccount();
    const file = encryptAccount(account, 'correct horse');
    const quote = await quoteForUsd(usd(5), chain.gammaFor);
    await chain.mint({ payer: alice.address, signer: extensionSigner(api, alice, []), hotkey: account.address, quote }, () => {});
    expect(await chain.deposit(account.address)).toBeGreaterThan(0n);

    const reopened = await openAccount(file, 'correct horse');
    expect((await finish(services(), reopened)).key).toMatch(/^sk-/);
    expect(await chain.deposit(account.address)).toBe(0n);
  }, 60_000);

  it('buys nothing when the price is below the minimum in the signed call', async () => {
    const account = await createAccount();
    const quote = await quoteForUsd(usd(5), chain.gammaFor);
    const greedy = { ...quote, minimum: quote.gamma * 2n };
    const payment = { payer: alice.address, signer: extensionSigner(api, alice, []), hotkey: account.address, quote: greedy };
    await expect(payAndCreateKey(services(), account, payment)).rejects.toMatchObject({
      outcome: 'failed',
      message: expect.stringContaining('The price moved'),
    });
    expect(await chain.deposit(account.address)).toBe(0n);
  }, 60_000);

  it('accepts a whole transaction from the wallet, but only for the call it asked for', async () => {
    const wallet = (change: (call: any) => any): Signer => ({
      signPayload: async (payload) => {
        const call = change(api.createType('Call', payload.method));
        const raw = api.registry.createType('ExtrinsicPayload', { ...payload, method: call.toHex() }, { version: payload.version });
        const { signature } = raw.sign(alice);
        const extrinsic = api.createType('Extrinsic', call);
        extrinsic.addSignature(alice.address, signature, { ...payload, method: call.toHex() } as any);
        return { id: 1, signature, signedTransaction: extrinsic.toHex() };
      },
    });
    const quote = await quoteForUsd(usd(5), chain.gammaFor);
    const account = await createAccount();
    const pay = (signer: Signer) =>
      payAndCreateKey(services(), account, { payer: alice.address, signer, hotkey: account.address, quote });

    const elsewhere = wallet(() => api.tx.balances.transferKeepAlive(config.service, 1_000_000).method);
    await expect(pay(elsewhere)).rejects.toMatchObject({ outcome: 'rejected' });
    expect((await pay(wallet((call) => call))).key).toMatch(/^sk-/);
  }, 60_000);

  it('reports a declined signature as nothing paid', async () => {
    const account = await createAccount();
    const quote = await quoteForUsd(usd(5), chain.gammaFor);
    const signer: Signer = { signPayload: async () => Promise.reject(new Error('Cancelled')) };
    await expect(
      payAndCreateKey(services(), account, { payer: alice.address, signer, hotkey: account.address, quote }),
    ).rejects.toMatchObject({ outcome: 'rejected' });
  }, 60_000);
});
