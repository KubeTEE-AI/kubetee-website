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
import { history } from '../../src/stake/rewards.ts';
import { localGateway } from '../start/local-gateway.ts';
import { enableGamma, extensionSigner, LOCAL_NETUID, send, shakyConnection } from '../start/localnet-setup.ts';
import { addValidators, reward } from './localnet-setup.ts';

const config = stakeConfig({ PUBLIC_STAKE_PAGE: 'local' })!;
const sleep = () => new Promise<void>((resolve) => setTimeout(resolve, 300));

describe.skipIf(!process.env.START_LOCALNET)('staking on a local chain', () => {
  let api: ApiPromise, alice: KeyringPair, chain: StakeChain, validators: string[];
  let feed: () => Promise<string[]>;
  const prompts: any[] = [];
  const wallet = (pair: KeyringPair) => extensionSigner(api, pair, prompts);
  const free = async (pair: KeyringPair) => chain.base.balance(pair.address);
  const held = async (pair: KeyringPair, validator = validators[1]) =>
    (await chain.holdings(pair.address)).positions.find(({ hotkey }) => hotkey === validator)?.alpha ?? 0n;

  beforeAll(async () => {
    vi.stubEnv('PUBLIC_STAKE_PAGE', 'local'); // as in a build that has the page
    ({ api, alice, feed } = await enableGamma(config.service));
    validators = await addValidators(api, alice);
    chain = await connectStake(config);
  }, 90_000);
  afterAll(async () => {
    vi.unstubAllEnvs();
    await api?.disconnect();
  });

  /** A wallet that sends the transaction itself before it hands the signature to the page. */
  const eagerWallet = (pair: KeyringPair): Signer => ({
    signPayload: async (payload) => {
      const result = await wallet(pair).signPayload!(payload);
      const signed = api.createType('Extrinsic', { method: payload.method }, { version: payload.version }) as any;
      signed.addSignature(pair.address, result.signature, payload);
      await new Promise<void>((resolve, reject) => {
        api.rpc.author.submitAndWatchExtrinsic(signed, (status) => { if (status.isInBlock) resolve(); }).catch(reject);
      });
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
    expect(prompts).toHaveLength(1);
    const { method, args } = api.createType('Call', prompts[0].method) as any;
    expect(method).toBe('addStakeLimit');
    expect(args.map(String)).toEqual([validators[1], String(LOCAL_NETUID), String(UNIT / 10n), String(call.kind === 'stake' && call.trade.limit), 'false']);
    expect(got).toBeGreaterThanOrEqual(call.kind === 'stake' ? call.trade.least : 0n);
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
    const got = (await changeStake({ chain, sleep }, staker.address, wallet(staker), call))!;
    expect(got).toBeGreaterThanOrEqual(call.kind === 'unstake' ? call.trade.least : 0n);
    expect(await free(staker)).toBeGreaterThan(before + (got * 99n) / 100n);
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

  it('does not call a stake refused that is in a block already', async () => {
    const staker = await newWallet();
    const call = await stakeCall(UNIT / 10n);
    await changeStake({ chain, sleep }, staker.address, eagerWallet(staker), call);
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
      const receipt = await payWithStake(services(), staker.address, wallet(staker), account, call);
      expect(prompts).toHaveLength(1);
      expect((api.createType('Call', prompts[0].method) as any).method).toBe('mintGammaWithStake');
      expect(receipt.credited).toBeGreaterThanOrEqual(call.quote.minimum - 1000n);
      expect(await readAccount({ ...services(), chain: chain.base }, account)).toMatchObject({ deposit: 0n, payer: staker.address });
      const left = await held(staker);
      expect(left).toBeGreaterThanOrEqual(all - all / 10n - 1n);
      expect(left).toBeLessThan((all * 91n) / 100n);
    }, 60_000);

    it('takes no payment from another wallet than the first one', async () => {
      const [one, two] = [await staked(), await staked()];
      await payWithStake(services(), one.staker.address, wallet(one.staker), one.account, await one.pay(one.all / 10n));
      const wrong = { ...(await two.pay(two.all / 10n)), account: one.account.address };
      await expect(payWithStake(services(), two.staker.address, wallet(two.staker), one.account, wrong)).rejects.toThrow(
        /belongs to another wallet.*No SN90 was burned/,
      );
      expect(await held(two.staker)).toBeGreaterThanOrEqual(two.all);
    }, 60_000);

    it('burns nothing below the least gamma in the signed call', async () => {
      const { staker, account, pay, all } = await staked();
      const call = await pay(all / 10n);
      call.quote = { ...call.quote, minimum: call.quote.gamma * 2n };
      await expect(payWithStake(services(), staker.address, wallet(staker), account, call)).rejects.toThrow('No SN90 was burned');
      expect(await held(staker)).toBeGreaterThanOrEqual(all);
    }, 60_000);

    it('finishes when the connection is cut right after the payment was sent, and burns once', async () => {
      const { staker, account, pay, all } = await staked();
      let news = 0;
      const { rpc, cut, close } = await shakyConnection(() => news++ || cut());
      const shaky = await connectStake({ ...config, rpc });
      prompts.length = 0;
      const receipt = await payWithStake({ ...services(), chain: shaky }, staker.address, wallet(staker), account, await pay(all / 10n));
      expect(receipt.credited).toBeGreaterThan(0n);
      expect(prompts).toHaveLength(1);
      expect(await held(staker)).toBeGreaterThanOrEqual(all - all / 10n - 1n);
      close();
    }, 60_000);

    it('finds a payment that is in a block already, and burns once', async () => {
      const { staker, account, pay, all } = await staked();
      prompts.length = 0;
      const receipt = await payWithStake(services(), staker.address, eagerWallet(staker), account, await pay(all / 10n));
      expect(receipt.credited).toBeGreaterThan(0n);
      expect(prompts).toHaveLength(1);
      expect(await held(staker)).toBeGreaterThanOrEqual(all - all / 10n - 1n);
    }, 60_000);

    it('gives no price for less than 0.1 gamma', async () => {
      await feed();
      await expect(chain.quotePayment(1000n)).rejects.toThrow('too small');
    }, 60_000);
  });

  it('reads the rewards of a wallet from old state, and leaves purchases out', async () => {
    const staker = await newWallet(3n * UNIT);
    const archive = new WsProvider(config.archive);
    await archive.isReady;
    await changeStake({ chain, sleep }, staker.address, wallet(staker), await stakeCall(UNIT));
    const start = await held(staker);
    const height = async () => (await api.rpc.chain.getHeader()).number.toNumber();
    const days = async (n: number) => {
      const until = (await height()) + n * config.day;
      while ((await height()) < until) await sleep();
    };
    await days(3);
    await reward(api, alice, validators[1], 50n);
    await days(3);
    const grown = await held(staker);
    await changeStake({ chain, sleep }, staker.address, wallet(staker), await stakeCall(UNIT));
    const more = (await held(staker)) - grown;
    await days(8); // finalized blocks are some behind
    const { total, of } = await history(archive, chain.keys, config).rewards(staker.address, []);
    const real = (await held(staker)) - start - more;
    expect(total).toBeGreaterThanOrEqual((start * 49n) / 1000n);
    expect(total).toBeLessThanOrEqual(real);
    expect(of).toEqual(new Map([[validators[1], total]]));
    const { of: rates } = await history(archive, chain.keys, config).growth(validators);
    expect(rates.get(validators[1])!.month).toBeGreaterThanOrEqual(490n);
    await archive.disconnect();
  }, 90_000);
});
