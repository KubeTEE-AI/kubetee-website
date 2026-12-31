// The page's own chain and signing code against a real Bittensor runtime, on a local chain
// (see localnet-setup.ts). Skipped unless START_LOCALNET=1.
import { type AddressInfo, connect, createServer, type Socket } from 'node:net';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import type { ApiPromise } from '@polkadot/api';
import type { Signer } from '@polkadot/api/types';
import type { KeyringPair } from '@polkadot/keyring/types';
import { type Account, createAccount, encryptAccount, openAccount } from '../../src/start/account.ts';
import { type Chain, connectChain, expiryBlock } from '../../src/start/chain.ts';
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
  let api: ApiPromise, alice: KeyringPair, bob: KeyringPair, chain: Chain;
  let feed: (price?: bigint) => Promise<string[]>;
  beforeAll(async () => {
    ({ api, alice, bob, feed } = await enableGamma(config.service));
    chain = await connectChain(config);
  }, 60_000);
  afterAll(() => api?.disconnect());

  const services = (bonus = true) => {
    const { fetcher } = localGateway({ receiver: config.service, spent: (hotkey) => chain.spent(hotkey), bonus });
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
    // The gateway tells it in six decimals, the chain in nine.
    expect(Math.abs(Number(receipt.credited - state.spent * 2n))).toBeLessThanOrEqual(500);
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
    // Without a bonus the credit is the payment itself, in the six decimals of the gateway.
    expect((await finish(services(false), reopened)).key).toMatch(/^sk-/);
    expect(await chain.deposit(account.address)).toBe(0n);
  }, 60_000);

  /** The page's chain through a connection the test can cut. It comes back by itself, as in a browser. */
  async function shakyChain(onNews = () => {}) {
    const sockets = new Set<Socket>();
    const proxy = createServer((near) => {
      const far = connect(9944, '127.0.0.1');
      for (const [one, other] of [[near, far], [far, near]]) {
        sockets.add(one);
        one.pipe(other);
        one.on('error', () => {}).on('close', () => other.destroy());
      }
      // The node's first word on a transaction: it has it.
      far.on('data', (data) => data.includes('author_extrinsicUpdate') && onNews());
    });
    await new Promise<void>((resolve) => proxy.listen(0, '127.0.0.1', resolve));
    const { port } = proxy.address() as AddressInfo;
    const shaky = await connectChain({ ...config, rpc: `ws://127.0.0.1:${port}` });
    return { shaky, cut: () => sockets.forEach((socket) => socket.destroy()), close: () => proxy.close() };
  }

  it('finishes when the connection is cut right after the payment was sent', async () => {
    let news = 0;
    const { shaky, cut, close } = await shakyChain(() => news++ || cut());
    const account = await createAccount();
    const quote = await quoteForUsd(usd(5), shaky.gammaFor);
    const notices: string[] = [];
    const prompts: any[] = [];
    const payment = { payer: alice.address, signer: extensionSigner(api, alice, prompts), hotkey: account.address, quote };
    const receipt = await payAndCreateKey(
      { ...services(), chain: shaky, onNotice: (text) => notices.push(text) },
      account,
      payment,
    );
    expect(receipt.key).toMatch(/^sk-/);
    expect(prompts).toHaveLength(1);
    expect(notices).toEqual([expect.stringContaining('Do not pay again'), '']);
    close();
  }, 60_000);

  it('connects again before it sends, when the connection was cut while the wallet was open', async () => {
    const { shaky, cut, close } = await shakyChain();
    const account = await createAccount();
    const quote = await quoteForUsd(usd(5), shaky.gammaFor);
    const wallet = extensionSigner(api, alice, []);
    const signer: Signer = {
      signPayload: async (payload) => {
        const signed = await wallet.signPayload!(payload);
        cut();
        await new Promise((resolve) => setTimeout(resolve, 200));
        return signed;
      },
    };
    const notices: string[] = [];
    const payment = { payer: alice.address, signer, hotkey: account.address, quote };
    const receipt = await payAndCreateKey(
      { ...services(), chain: shaky, onNotice: (text) => notices.push(text) },
      account,
      payment,
    );
    expect(receipt.key).toMatch(/^sk-/);
    expect(notices).toEqual([]);
    close();
  }, 60_000);

  it('takes later payments only from the wallet that opened the account', async () => {
    const account = await createAccount();
    const quote = await quoteForUsd(usd(5), chain.gammaFor);
    const pay = (pair: KeyringPair) =>
      chain.mint({ payer: pair.address, signer: extensionSigner(api, pair, []), hotkey: account.address, quote }, () => {});
    expect(await chain.payer(account.address)).toBeNull();
    await pay(alice);
    await chain.spend(account, await chain.deposit(account.address));
    expect(await chain.payer(account.address)).toBe(alice.address);
    await expect(pay(bob)).rejects.toMatchObject({
      outcome: 'failed',
      message: expect.stringContaining('belongs to another wallet'),
    });
  }, 60_000);

  it('knows the block after which a payment can no longer arrive', async () => {
    const account = await createAccount();
    const quote = await quoteForUsd(usd(5), chain.gammaFor);
    const signed = await api.tx.subtensorModule
      .mintGamma(account.address, config.netuid, quote.tao, quote.minimum, null)
      .signAsync(alice, { nonce: -1, era: 8 });
    const head = (await api.rpc.chain.getHeader()).number.toNumber();
    const expires = expiryBlock(signed.era, head)!;
    expect(expires).toBe(head + 16);
    while ((await api.rpc.chain.getHeader()).number.toNumber() < expires) await sleep();
    await expect(signed.send()).rejects.toThrow(/^1010:/);
    expect(expiryBlock(api.createType('ExtrinsicEra', '0x00'), head)).toBeNull();
    expect(await chain.finalized()).toBeGreaterThan(0);
  }, 60_000);

  it('buys at a price up to 5% worse than the quote, and nothing beyond that', async () => {
    /** Pays while the price of TAO falls to `per1000` of the quoted one, with the wallet open. */
    const payAt = async (account: Account, per1000: bigint) => {
      // The chain takes a lower price at once and a higher one slowly, so start from the one it uses.
      const { accepted } = ((await api.query.subtensorModule.taoUsdPrice()) as any).unwrap();
      const price: bigint = accepted.toBigInt();
      await feed(price);
      const quote = await quoteForUsd(usd(10), chain.gammaFor);
      const wallet = extensionSigner(api, alice, []);
      const signer: Signer = {
        signPayload: async (payload) => {
          await feed((price * per1000) / 1000n);
          return wallet.signPayload!(payload);
        },
      };
      await payAndCreateKey(services(false), account, { payer: alice.address, signer, hotkey: account.address, quote });
      return quote;
    };
    try {
      const [near, beyond] = [await createAccount(), await createAccount()];
      const quote = await payAt(near, 955n);
      const got = await chain.spent(near.address);
      expect(got).toBeGreaterThanOrEqual(quote.minimum);
      expect(Number(got) / Number(quote.gamma)).toBeCloseTo(0.955, 3);
      await expect(payAt(beyond, 945n)).rejects.toMatchObject({
        outcome: 'failed',
        message: expect.stringContaining('The price moved'),
      });
      expect((await chain.deposit(beyond.address)) + (await chain.spent(beyond.address))).toBe(0n);
    } finally {
      await feed();
    }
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
