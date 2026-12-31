// The calls of /stake against a real Bittensor runtime, on the local chain of ../start/localnet-setup.ts.
// Skipped unless START_LOCALNET=1.
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { type ApiPromise, WsProvider } from '@polkadot/api';
import { Keyring } from '@polkadot/keyring';
import type { KeyringPair } from '@polkadot/keyring/types';
import type { Signer } from '@polkadot/api/types';
import { randomAsU8a } from '@polkadot/util-crypto';
import { createAccount } from '../../src/start/account.ts';
import { readAccount } from '../../src/start/flow.ts';
import { gatewayClient } from '../../src/start/gateway.ts';
import { UNIT } from '../../src/start/money.ts';
import { connectStake, type StakeCall, type StakeChain } from '../../src/stake/chain.ts';
import { stakeConfig } from '../../src/stake/config.ts';
import { changeStake, payWithStake } from '../../src/stake/flow.ts';
import { offer, TooSmall } from '../../src/stake/amounts.ts';
import { goOn, history } from '../../src/stake/rewards.ts';
import { localGateway } from '../start/local-gateway.ts';
import { enableGamma, extensionSigner, LOCAL_NETUID, LOCAL_RPC, send, shakyConnection } from '../start/localnet-setup.ts';
import { ARGUMENTS } from './arguments.ts';
import { addValidators, reward } from './localnet-setup.ts';

const config = { ...stakeConfig({ PUBLIC_STAKE_PAGE: 'local' })!, rpc: LOCAL_RPC, archive: LOCAL_RPC };
const sleep = () => new Promise<void>((resolve) => setTimeout(resolve, 300));

describe.skipIf(!process.env.START_LOCALNET)('staking on a local chain', () => {
  let api: ApiPromise, alice: KeyringPair, chain: StakeChain, validators: string[];
  let feed: () => Promise<string[]>;
  let born: number; // the block by which the validators had stake
  const prompts: any[] = [];
  /** As on the page, without the daily file: that one is of another chain. */
  const past = (archive: WsProvider) => history({ archive, live: chain.node, file: async () => null }, chain.keys, config);
  const wallet = (pair: KeyringPair) => extensionSigner(api, pair, prompts);
  const free = async (pair: KeyringPair) => chain.base.balance(pair.address);
  const held = async (pair: KeyringPair, validator = validators[1]) =>
    (await chain.holdings(pair.address)).positions.find(({ hotkey }) => hotkey === validator)?.alpha ?? 0n;

  /** The shares, as the page has read them before a payment. */
  const seen = async (pair: KeyringPair) => (await chain.holdings(pair.address)).now.get(validators[1])!.mine;

  beforeAll(async () => {
    vi.stubEnv('PUBLIC_STAKE_PAGE', 'local'); // as in a build that has the page
    ({ api, alice, feed } = await enableGamma(config.service));
    validators = await addValidators(api, alice);
    born = await height();
    chain = await connectStake(config);
  }, 90_000);
  afterAll(async () => {
    vi.unstubAllEnvs();
    await api?.disconnect();
  });

  /** The call in the first question to the wallet, with the chain's own names of its arguments. */
  function asked(): Record<string, string> {
    const { method, args, meta } = api.createType('Call', prompts[0].method) as any;
    const names: string[] = meta.args.map(({ name }: any) => String(name));
    expect(names).toEqual(ARGUMENTS[method as keyof typeof ARGUMENTS]);
    return { method, ...Object.fromEntries(names.map((name, i) => [name, String(args[i])])) };
  }

  /** The price of the pool right now, in billionths of a TAO per SN90, as the chain itself tells it. */
  const price = async () => Number((await api.call.swapRuntimeApi.currentAlphaPrice(LOCAL_NETUID)) as any);

  const height = async () => (await api.rpc.chain.getHeader()).number.toNumber();
  async function blocks(n: number) {
    const until = (await height()) + n;
    while ((await height()) < until) await sleep();
  }

  /** A wallet that sends the transaction itself before it hands the signature to the page, some blocks `late`. */
  const eagerWallet = (pair: KeyringPair, late = 0): Signer => ({
    signPayload: async (payload) => {
      const result = await wallet(pair).signPayload!(payload);
      const signed = api.createType('Extrinsic', { method: payload.method }, { version: payload.version }) as any;
      signed.addSignature(pair.address, result.signature, payload);
      await new Promise<void>((resolve, reject) => {
        api.rpc.author.submitAndWatchExtrinsic(signed, (status) => { if (status.isInBlock) resolve(); }).catch(reject);
      });
      if (late) await blocks(late);
      return result;
    },
  });

  /** A new wallet with some TAO. */
  async function newWallet(tao = 2n * UNIT): Promise<KeyringPair> {
    const pair = new Keyring({ type: 'sr25519', ss58Format: 42 }).addFromSeed(randomAsU8a(32));
    if (tao) await send(api, api.tx.balances.transferKeepAlive(pair.address, tao), alice);
    return pair;
  }
  const stakeCall = async (tao: bigint, validator = validators[1]): Promise<StakeCall> => ({
    kind: 'stake',
    validator,
    trade: await chain.quoteStake(tao),
  });
  const unstakeCall = async (alpha: bigint, validator = validators[1]): Promise<StakeCall> => ({
    kind: 'unstake',
    validator,
    trade: await chain.quoteUnstake(alpha),
  });
  const services = () => {
    const { fetcher } = localGateway({ receiver: config.service, spent: (hotkey) => chain.base.spent(hotkey), bonus: false });
    return { chain, gateway: gatewayClient(config.gateway, config.service, fetcher), sleep };
  };

  it('lists the validators with their names, fees and stake', async () => {
    const list = await chain.validators([]);
    expect(list.map(({ hotkey }) => hotkey)).toEqual(expect.arrayContaining(validators));
    const one = list.find(({ hotkey }) => hotkey === validators[1])!;
    expect(one).toMatchObject({ name: 'Alice validators', active: true, fee: 1800 });
    expect(one.alpha).toBeGreaterThan(0n);
    const stranger = (await newWallet(0n)).address;
    expect((await chain.validators([stranger])).at(-1)).toMatchObject({ hotkey: stranger, name: null, active: false });
  }, 60_000);

  it('stakes with one wallet prompt, all of the amount or nothing', async () => {
    const staker = await newWallet();
    const call = await stakeCall(UNIT / 10n);
    expect(await chain.fee(staker.address, call)).toBeGreaterThan(0n);
    prompts.length = 0;
    const got = (await changeStake({ chain, sleep }, staker.address, wallet(staker), call))!;
    const after = await price();
    expect(prompts).toHaveLength(1);
    const { trade } = call as Extract<StakeCall, { trade: unknown }>;
    expect(asked()).toEqual({
      method: 'addStakeLimit',
      hotkey: validators[1],
      netuid: String(LOCAL_NETUID),
      amountStaked: String(UNIT / 10n),
      limitPrice: String(trade.limit),
      allowPartial: 'false',
    });
    expect(Number(trade.limit) / after).toBeGreaterThan(1.005);
    expect(Number(trade.limit) / after).toBeLessThan(1.02);
    expect(got).toBeGreaterThanOrEqual(trade.least);
    expect(await held(staker)).toBeGreaterThanOrEqual(got - 1n);
    expect(await free(staker)).toBeLessThan(2n * UNIT - UNIT / 10n);
  }, 60_000);

  it('knows the least amount the chain takes', async () => {
    const staker = await newWallet();
    const stake = async (tao: bigint) => changeStake({ chain, sleep }, staker.address, wallet(staker), await stakeCall(tao));
    await expect(stake(chain.minimum - 1n)).rejects.toMatchObject({
      outcome: 'failed',
      message: 'This amount is too small. Nothing was staked. At most the network fee was paid.',
    });
    expect(await stake(chain.minimum)).toBeGreaterThan(0n);
  }, 60_000);

  it('buys nothing beyond the price limit', async () => {
    const staker = await newWallet(3n * UNIT);
    const call = await stakeCall(UNIT / 10n);
    // Somebody else moves the price by far more than 1% while the wallet is open.
    await send(api, api.tx.subtensorModule.addStake(validators[2], LOCAL_NETUID, UNIT), alice);
    await expect(changeStake({ chain, sleep }, staker.address, wallet(staker), call)).rejects.toMatchObject({
      outcome: 'failed',
      message: 'The price moved too much. Nothing was staked. At most the network fee was paid.',
    });
    expect(await held(staker)).toBe(0n);
    expect(await free(staker)).toBeGreaterThan(3n * UNIT - UNIT / 100n);
  }, 60_000);

  it('unstakes a part and then all of it, and refuses more than there is', async () => {
    const staker = await newWallet();
    await changeStake({ chain, sleep }, staker.address, wallet(staker), await stakeCall(UNIT));
    const all = await held(staker);
    const before = await free(staker);
    const call = await unstakeCall(all / 2n);
    prompts.length = 0;
    const got = (await changeStake({ chain, sleep }, staker.address, wallet(staker), call))!;
    const { trade } = call as Extract<StakeCall, { trade: unknown }>;
    expect(asked()).toEqual({
      method: 'removeStakeLimit',
      hotkey: validators[1],
      netuid: String(LOCAL_NETUID),
      amountUnstaked: String(all / 2n),
      limitPrice: String(trade.limit),
      allowPartial: 'false',
    });
    // The limit is 1% below the price that the trade itself leaves behind: that is what the chain compares it with.
    const after = await price();
    expect(Number(trade.limit) / after).toBeGreaterThan(0.98);
    expect(Number(trade.limit) / after).toBeLessThan(0.995);
    expect(got).toBeGreaterThanOrEqual(trade.least);
    expect(got).toBeLessThanOrEqual(trade.get + 1n);
    // TAO, not SN90: it is in the wallet, less the fee.
    expect(await free(staker)).toBeGreaterThan(before + (got * 99n) / 100n);
    expect(await free(staker)).toBeLessThanOrEqual(before + got);
    expect(await held(staker)).toBeLessThan((all * 51n) / 100n);
    await expect(
      changeStake({ chain, sleep }, staker.address, wallet(staker), await unstakeCall(all)),
    ).rejects.toMatchObject({ message: expect.stringMatching(/less SN90 staked there.*Nothing was unstaked/) });
    await changeStake({ chain, sleep }, staker.address, wallet(staker), await unstakeCall(await held(staker)));
    expect(await held(staker)).toBe(0n);
  }, 60_000);

  it('lets a wallet without any TAO out, with the fee taken from its SN90', async () => {
    const [staker, poor] = [await newWallet(), await newWallet(0n)];
    await changeStake({ chain, sleep }, staker.address, wallet(staker), await stakeCall(UNIT));
    const all = await held(staker);
    await send(api, api.tx.subtensorModule.transferStake(poor.address, validators[1], LOCAL_NETUID, LOCAL_NETUID, all), staker);
    expect(await free(poor)).toBe(0n);
    const mine = await held(poor);
    await changeStake({ chain, sleep }, poor.address, wallet(poor), await unstakeCall((mine * 99n) / 100n));
    expect(await free(poor)).toBeGreaterThan(0n);
  }, 60_000);

  it('knows what a lock holds', async () => {
    const staker = await newWallet();
    await changeStake({ chain, sleep }, staker.address, wallet(staker), await stakeCall(UNIT / 2n));
    const all = await held(staker);
    await send(api, api.tx.subtensorModule.lockStake(validators[1], LOCAL_NETUID, all / 2n), staker);
    const { free: usable } = await chain.holdings(staker.address);
    expect(usable).toBeLessThan((all * 6n) / 10n);
    expect(usable).toBeGreaterThan((all * 4n) / 10n);
    await expect(
      changeStake({ chain, sleep }, staker.address, wallet(staker), await unstakeCall((all * 9n) / 10n)),
    ).rejects.toThrow('A lock holds a part of this stake. Nothing was unstaked.');
  }, 60_000);

  it('finds a stake again when the connection is cut right after it was sent', async () => {
    let news = 0;
    const { rpc, cut, close } = await shakyConnection(() => news++ || cut());
    const shaky = await connectStake({ ...config, rpc });
    const staker = await newWallet();
    const notices: string[] = [];
    prompts.length = 0;
    const call = await stakeCall(UNIT / 10n);
    const onNotice = (text: string) => notices.push(text);
    expect(await changeStake({ chain: shaky, sleep, onNotice }, staker.address, wallet(staker), call)).toBeNull();
    expect(prompts).toHaveLength(1);
    expect(notices).toEqual([expect.stringContaining('Do not send it again'), '']);
    expect(await held(staker)).toBeGreaterThan(0n);
    close();
  }, 60_000);

  // Late, the node says 1012 instead of 1013: it no longer has the transaction, because a block took it.
  it.each([0, 6])('does not call a stake refused that is in a block already, %d blocks before', async (late) => {
    const staker = await newWallet();
    const call = await stakeCall(UNIT / 10n);
    prompts.length = 0;
    await changeStake({ chain, sleep }, staker.address, eagerWallet(staker, late), call);
    expect(prompts).toHaveLength(1);
    expect(await held(staker)).toBeGreaterThan(0n);
  }, 60_000);

  describe('paying with rewards', () => {
    async function staked() {
      await feed();
      const [staker, account] = [await newWallet(), await createAccount()];
      await changeStake({ chain, sleep }, staker.address, wallet(staker), await stakeCall(UNIT));
      const pay = async (alpha: bigint): Promise<StakeCall & { kind: 'pay' }> => ({
        kind: 'pay',
        validator: validators[1],
        account: account.address,
        alpha,
        quote: await chain.quotePayment(alpha),
      });
      return { staker, account, pay, all: await held(staker) };
    }

    it('burns only the chosen part and turns it into credit', async () => {
      const { staker, account, pay, all } = await staked();
      const call = await pay(all / 10n);
      prompts.length = 0;
      const receipt = await payWithStake(services(), staker.address, wallet(staker), account, call, await seen(staker));
      expect(prompts).toHaveLength(1);
      expect(asked()).toEqual({
        method: 'mintGammaWithStake',
        originHotkey: validators[1],
        destinationHotkey: account.address,
        netuid: String(LOCAL_NETUID),
        alphaAmount: String(all / 10n),
        minAmountOut: String(call.quote.minimum),
        dailySpendCap: '',
      });
      expect(receipt.credited).toBeGreaterThanOrEqual(call.quote.minimum - 1000n);
      expect(await readAccount({ ...services(), chain: chain.base }, account)).toMatchObject({ deposit: 0n, payer: staker.address });
      const left = await held(staker);
      expect(left).toBeGreaterThanOrEqual(all - all / 10n - 1n);
      expect(left).toBeLessThan((all * 91n) / 100n);
    }, 60_000);

    it('takes no payment from another wallet than the first one', async () => {
      const [one, two] = [await staked(), await staked()];
      await payWithStake(services(), one.staker.address, wallet(one.staker), one.account, await one.pay(one.all / 10n), await seen(one.staker));
      const wrong = { ...(await two.pay(two.all / 10n)), account: one.account.address };
      await expect(payWithStake(services(), two.staker.address, wallet(two.staker), one.account, wrong, await seen(two.staker))).rejects.toThrow(
        /belongs to another wallet.*No SN90 was burned/,
      );
      expect(await held(two.staker)).toBeGreaterThanOrEqual(two.all);
    }, 60_000);

    it('burns nothing below the least gamma in the signed call', async () => {
      const { staker, account, pay, all } = await staked();
      const call = await pay(all / 10n);
      call.quote = { ...call.quote, minimum: call.quote.gamma * 2n };
      await expect(payWithStake(services(), staker.address, wallet(staker), account, call, await seen(staker))).rejects.toThrow('No SN90 was burned');
      expect(await held(staker)).toBeGreaterThanOrEqual(all);
    }, 60_000);

    it('finishes when the connection is cut right after the payment was sent, and burns once', async () => {
      const { staker, account, pay, all } = await staked();
      let news = 0;
      const { rpc, cut, close } = await shakyConnection(() => news++ || cut());
      const shaky = await connectStake({ ...config, rpc });
      prompts.length = 0;
      const receipt = await payWithStake({ ...services(), chain: shaky }, staker.address, wallet(staker), account, await pay(all / 10n), await seen(staker));
      expect(receipt.credited).toBeGreaterThan(0n);
      expect(prompts).toHaveLength(1);
      expect(await held(staker)).toBeGreaterThanOrEqual(all - all / 10n - 1n);
      close();
    }, 60_000);

    it.each([0, 6])('finds a payment that is in a block already, %d blocks before, and burns once', async (late) => {
      const { staker, account, pay, all } = await staked();
      prompts.length = 0;
      const receipt = await payWithStake(services(), staker.address, eagerWallet(staker, late), account, await pay(all / 10n), await seen(staker));
      expect(receipt.credited).toBeGreaterThan(0n);
      expect(prompts).toHaveLength(1);
      expect(await held(staker)).toBeGreaterThanOrEqual(all - all / 10n - 1n);
    }, 60_000);

    it('burns nothing when another tab has paid since the page read the stake', async () => {
      const { staker, account, pay, all } = await staked();
      const [call, before] = [await pay(all / 10n), await seen(staker)];
      const once = () => payWithStake(services(), staker.address, wallet(staker), account, call, before);
      await once();
      prompts.length = 0;
      await expect(once()).rejects.toThrow('Your stake has changed');
      expect(prompts).toEqual([]);
    }, 60_000);

    it('gives no price for less than 0.1 gamma', async () => {
      await feed();
      await expect(chain.quotePayment(1000n)).rejects.toThrow(TooSmall);
    }, 60_000);
  });

  describe('visit after visit', () => {
    let archive: WsProvider;
    beforeAll(async () => {
      archive = new WsProvider(config.archive);
      await archive.isReady;
      while ((await height()) < 31 * config.day) await sleep(); // 30 days of the past
    }, 90_000);
    afterAll(() => archive?.disconnect());

    /** What a new visit suggests to pay with. Nothing is remembered from the one before. */
    async function visit(staker: KeyringPair) {
      const rewards = await past(archive).rewards(staker.address, []);
      goOn(rewards, (await chain.holdings(staker.address)).now);
      return { ...offer(rewards, validators[1], await held(staker)), received: rewards.of.get(validators[1]) ?? 0n };
    }
    /** A wallet that staked 1 TAO and then received a tenth of its stake. */
    async function rewarded() {
      await feed();
      const staker = await newWallet(3n * UNIT);
      await changeStake({ chain, sleep }, staker.address, wallet(staker), await stakeCall(UNIT));
      await blocks(2 * config.day);
      const before = await held(staker);
      await reward(api, alice, validators[1], 100n);
      const real = (await held(staker)) - before;
      await blocks(2 * config.day + 4); // finalized blocks are some behind
      return { staker, real };
    }

    it('two payments and a new visit between them burn the rewards once', async () => {
      const { staker, real } = await rewarded();
      const account = await createAccount();
      const pay = async (alpha: bigint) => {
        const call = { kind: 'pay', validator: validators[1], account: account.address, alpha, quote: await chain.quotePayment(alpha) } as const;
        await payWithStake(services(), staker.address, wallet(staker), account, call, await seen(staker));
      };
      const first = await visit(staker);
      expect(first.amount).toBeGreaterThan((real * 98n) / 100n);
      const half = first.amount! / 2n;
      await pay(half);
      const second = await visit(staker); // at once: the payment is not final yet
      expect(second.amount).toBeGreaterThan(0n);
      expect(second.amount).toBeLessThanOrEqual(second.received - half + 100n);
      await pay(second.amount!);
      const third = await visit(staker);
      // Only what the epochs of the chain paid in these seconds may be left.
      expect(half + second.amount! + (third.amount ?? 0n)).toBeLessThan((real * 105n) / 100n);
      expect(third.amount ?? 0n).toBeLessThan(real / 20n);
    }, 90_000);

    it('a stake, a partial unstake and a new visit: what was unstaked is not suggested', async () => {
      const { staker, real } = await rewarded();
      const part = (real * 4n) / 10n;
      await changeStake({ chain, sleep }, staker.address, wallet(staker), await unstakeCall(part));
      const { amount, received } = await visit(staker);
      expect(amount).toBeGreaterThan((real * 5n) / 10n);
      expect(amount).toBeLessThanOrEqual(received - part + 100n);
      await changeStake({ chain, sleep }, staker.address, wallet(staker), await unstakeCall(real));
      expect(await visit(staker)).toMatchObject({ amount: null, hint: expect.stringContaining('Nothing is left of your rewards') });
    }, 90_000);
  });

  it('reads the rewards of a wallet from old state, and leaves purchases out', async () => {
    // At the end, some 14 days on, the validators must have had stake for 30 days, also when this test runs alone.
    await blocks(born + 20 * config.day - (await height()));
    const staker = await newWallet(3n * UNIT);
    const archive = new WsProvider(config.archive);
    await archive.isReady;
    await changeStake({ chain, sleep }, staker.address, wallet(staker), await stakeCall(UNIT));
    const start = await held(staker);
    const days = (n: number) => blocks(n * config.day);
    await days(3);
    await reward(api, alice, validators[1], 50n);
    await days(3);
    const grown = await held(staker);
    await changeStake({ chain, sleep }, staker.address, wallet(staker), await stakeCall(UNIT));
    const more = (await held(staker)) - grown;
    await days(8); // finalized blocks are some behind
    const { total, of } = await past(archive).rewards(staker.address, []);
    const real = (await held(staker)) - start - more;
    expect(total).toBeGreaterThanOrEqual((start * 49n) / 1000n);
    expect(total).toBeLessThanOrEqual(real);
    expect(of).toEqual(new Map([[validators[1], total]]));
    const { of: rates } = await past(archive).growth(validators);
    expect(rates.get(validators[1])!.month).toBeGreaterThanOrEqual(490n);
    await archive.disconnect();
  }, 150_000);
});
