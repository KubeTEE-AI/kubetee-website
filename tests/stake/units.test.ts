import { describe, expect, it } from 'vitest';
import {
  payRefusal,
  quoteStake,
  quoteUnstake,
  roundedUp,
  shortUnits,
  stakeRefusal,
  type Swap,
  tooLittleTao,
  typedAmount,
  unstakeRefusal,
} from '../../src/stake/amounts.ts';
import { stakeConfig, stakeSecurityPolicy } from '../../src/stake/config.ts';
import { type Archive, growth, history, type Point, received, scaled } from '../../src/stake/rewards.ts';
import { UNIT } from '../../src/start/money.ts';
import { DAY, type DayState, fakeArchive, GENESIS, keys, type PoolState } from './fake-archive.ts';

const sn90 = (n: number) => BigInt(Math.round(n * 1e9));

describe('configuration', () => {
  it('builds no page unless asked, whatever /start is set to', () => {
    expect(stakeConfig({})).toBeNull();
    expect(stakeConfig({ PUBLIC_STAKE_PAGE: '' })).toBeNull();
    expect(stakeConfig({ PUBLIC_START_PAGE: 'production' })).toBeNull();
    expect(() => stakeConfig({ PUBLIC_STAKE_PAGE: 'prod' })).toThrow('PUBLIC_STAKE_PAGE must be');
  });
  it('points at the gateway, the chain and the service of /start', () => {
    const production = stakeConfig({ PUBLIC_STAKE_PAGE: 'production', PUBLIC_START_SERVICE: 'other' })!;
    expect(production).toMatchObject({
      gateway: 'https://llm.kubetee.ai',
      netuid: 90,
      service: '5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE',
      day: 7200,
    });
    expect(stakeConfig({ PUBLIC_STAKE_PAGE: 'staging', PUBLIC_START_PAGE: 'production' })!.gateway).toBe(
      'https://staging-llm.kubetee.ai',
    );
  });
  it('lets the page reach the gateway, the chain and its archive only', () => {
    const policy = stakeSecurityPolicy(stakeConfig({ PUBLIC_STAKE_PAGE: 'production' })!);
    expect(policy).toContain(
      'connect-src https://llm.kubetee.ai wss://entrypoint-finney.opentensor.ai:443 wss://archive.chain.opentensor.ai:443;',
    );
    expect(policy).toContain("default-src 'none'");
    expect(policy).not.toMatch(/script-src[^;]*(unsafe-inline|https?:|'unsafe-eval')/);
  });
});

/** A pool of 1,000 shares that grows by 1% of its first size each day. */
const point = (day: number, mine: number): Point => ({
  alpha: sn90(1000 + 10 * day),
  shares: scaled(1000n, 0),
  mine: scaled(BigInt(mine), 0),
  epoch: 0n,
  sent: 0n,
  daysAgo: 30 - day,
  at: new Date(Date.UTC(2026, 11, 1 + day)),
});
/** What a wallet with these shares received in 30 days, read every day. */
const days = (mine: (day: number) => number) => received(Array.from({ length: 31 }, (_, day) => point(day, mine(day))));

describe('rewards', () => {
  it('counts what the shares grew by', () => {
    expect(days(() => 100)).toBe(sn90(30)); // 100 of 1,000 shares, 10 SN90 a day for the pool
  });
  it('counts nothing for a purchase or a sale, and never more than was received', () => {
    // Bought 900 more on day 10: 10 days of 1 a day, then 20 days of 10.
    expect(days((day) => (day < 10 ? 100 : 1000))).toBe(sn90(9 + 1 + 200));
    // Sold 900 on day 10. The day of the sale counts as if they were gone all day.
    expect(days((day) => (day < 10 ? 1000 : 100))).toBe(sn90(90 + 21));
  });
  it('counts a new wallet from the first day after its purchase', () => {
    expect(days((day) => (day < 27 ? 0 : 100))).toBe(sn90(3));
    expect(days((day) => (day < 30 ? 0 : 100))).toBe(0n);
    expect(days(() => 0)).toBe(0n);
  });
  it('takes a loss of the pool off in full, and never tells a negative sum', () => {
    const at = (day: number, alpha: number, mine: number): Point => ({ ...point(day, mine), alpha: sn90(alpha) });
    expect(received([at(0, 1000, 100), at(1, 1100, 100), at(2, 1050, 500)])).toBe(0n);
    expect(received([at(0, 1000, 100), at(1, 1100, 100), at(20, 1050, 500)])).toBe(0n);
    expect(received([at(0, 1000, 100), at(1, 1100, 100), at(2, 1090, 100)])).toBe(sn90(9));
  });
  it('counts nothing for days that were not read when the shares changed in them', () => {
    // Sold 900 of 1,000 right after the first day and bought them back before the last: 300 would be too much.
    const some = (mine: (day: number) => number, read: number[]) => received(read.map((day) => point(day, mine(day))));
    const away = (day: number) => (day < 1 || day > 28 ? 1000 : day < 8 ? 100 : 101);
    const real = days(away);
    expect(some(away, [0, 8, 15, 23, 30])).toBeLessThanOrEqual(real);
    expect(some(away, [0, 8, 15, 23, 30])).toBe((sn90(15) * 101n) / 100n); // only from day 8 to day 23
    expect(some((day) => (day < 15 ? 100 : 200), [0, 14, 15, 30])).toBe(sn90(14 + 1 + 30));
    expect(some((day) => (day < 15 ? 100 : 200), [0, 13, 15, 30])).toBe(sn90(13 + 30));
  });
  it('counts nothing for a day with a change and several transactions: the stake may have been gone in between', () => {
    const at = (day: number, mine: number, sent: bigint): Point => ({ ...point(day, mine), sent });
    expect(received([at(0, 1000, 5n), at(1, 990, 7n), at(2, 990, 7n)])).toBe(sn90(9.9));
    expect(received([at(0, 1000, 5n), at(1, 990, 6n), at(2, 990, 6n)])).toBe(sn90(9.9 + 9.9)); // a single one
    expect(received([at(0, 1000, 5n), at(1, 1000, 9n)])).toBe(sn90(10)); // none of them changed this stake
    // A loss still counts in full.
    expect(received([at(0, 1000, 5n), at(3, 1000, 5n), { ...at(2, 990, 8n), daysAgo: 26 }])).toBe(sn90(20));
  });
  it('counts nothing across a pool that was emptied and opened again', () => {
    const before: Point = { ...point(0, 100), epoch: 1n };
    expect(received([before, { ...before, alpha: sn90(5000), epoch: 3n }])).toBe(0n);
    expect(received([before, { ...before, alpha: 0n, shares: 0n, mine: 0n, epoch: 2n }, { ...before, epoch: 3n }])).toBe(0n);
  });
  it('reads shares whose decimal point moves', () => {
    expect(scaled(5n, 3)).toBe(scaled(5_000_000n, -3));
    expect(scaled(863_000_000_000_000_000_000n, -21) * 1000n).toBe(scaled(863n, 0));
  });
  it('tells the growth of a pool in hundredths of a percent, rounded down', () => {
    const [a, b] = [point(0, 0), { ...point(0, 0), alpha: sn90(1073.499) }];
    expect(growth(a, b)).toBe(734n);
    expect(growth({ ...a, shares: 0n }, b)).toBeNull(); // no such pool yet
    expect(growth(a, { ...b, epoch: 1n })).toBeNull();
  });
});

describe('rewards from an archive node', () => {
  const [A, B, ME] = [
    '5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE',
    '5FHneW46xGXgs5mUiveU4sbTyGBzmstUspZC92UhjJM694ty',
    '5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY',
  ];
  const config = { day: DAY, genesis: GENESIS, sleep: async () => {} };
  const pool = (day: number, mine?: number, more: Partial<PoolState> = {}): PoolState => ({
    alpha: sn90(1000 + 10 * day),
    shares: [1000n * 10n ** 18n, -18],
    ...(mine ? { mine: [BigInt(mine) * 10n ** 9n, -9] } : {}),
    ...more,
  });
  const month = (state: (day: number) => DayState | null) => Array.from({ length: 31 }, (_, day) => state(day));
  /** The live node knows the same chain. Without the daily file (past-days.test.ts), all of the past comes from the archive. */
  const past = (archive: Archive, days: (DayState | null)[], sent?: (day: number) => number) =>
    history({ archive, live: fakeArchive(ME, days, GENESIS, sent), file: async () => null }, keys, config);
  const read = (days: (DayState | null)[], genesis?: string, sent?: (day: number) => number) =>
    past(fakeArchive(ME, days, genesis, sent), days, sent).rewards(ME, []);

  it('reads 30 days for each validator, with the dates of the chain', async () => {
    const rewards = await read(month((day) => ({ [A]: pool(day, 100), [B]: pool(day, 10) })));
    expect(rewards.total).toBe(sn90(33));
    expect(rewards.of).toEqual(new Map([[A, sn90(30)], [B, sn90(3)]]));
    expect([rewards.from, rewards.to]).toEqual([new Date('2026-12-01T00:00:00Z'), new Date('2026-12-31T00:00:00Z')]);
  });
  it('counts both validators when the stake was moved from one to the other', async () => {
    const rewards = await read(month((day) => (day < 15 ? { [A]: pool(day, 100), [B]: pool(day) } : { [A]: pool(day), [B]: pool(day, 100) })));
    expect(rewards.of).toEqual(new Map([[A, sn90(14)], [B, sn90(15)]]));
    expect(rewards.total).toBe(sn90(29)); // the day of the move counts for neither
  });
  it('counts nothing for shares left over from an emptied pool', async () => {
    const rewards = await read(month((day) => ({ [A]: pool(day, 100, { epoch: 3n, mineEpoch: 1n }) })));
    expect(rewards.total).toBe(0n);
  });
  it('reads few days: a public archive node limits what one visitor may read', async () => {
    const count = async (days: (DayState | null)[], known: string[], sent?: (day: number) => number) => {
      const archive = fakeArchive(ME, days, GENESIS, sent);
      const { total } = await past(archive, days, sent).rewards(ME, known);
      return [archive.reads.length, total];
    };
    // The present is not old state, so the live node tells it. No transaction since the first day: that day tells all.
    const quiet = month((day) => ({ [A]: pool(day, 100), [B]: pool(day, 10) }));
    expect(await count(quiet, [A, B])).toEqual([1, sn90(33)]);
    // Transactions that changed nothing here: four days, to find a validator used only for some days.
    expect(await count(quiet, [A, B], (day) => day)).toEqual([4, sn90(33)]);
    // One purchase: only the days around it are looked for.
    const [reads, total] = await count(month((day) => ({ [A]: pool(day, day < 11 ? 100 : 200) })), [A]);
    expect(total).toBe(sn90(11 + 2 * 19));
    expect(reads).toBeLessThan(10);
    // A purchase every day: it stops at 16 days, now included, and counts the newest ones, which it knows for sure.
    const daily = (day: number) => 100 + day;
    const [most, less] = await count(month((day) => ({ [A]: pool(day, daily(day)) })), [A]);
    expect(most).toBe(15);
    const real = days(daily);
    expect(less).toBeLessThan(real);
    expect(less).toBeGreaterThan((real * 35n) / 100n);
  });
  it('finds a validator that the wallet used only for some days in between', async () => {
    const days = month((day) => (day > 5 && day < 25 ? { [A]: pool(day), [B]: pool(day, 100) } : { [A]: pool(day, 100), [B]: pool(day) }));
    const sent = (day: number) => (day > 5 ? (day < 25 ? 1 : 2) : 0); // the two moves
    expect((await read(days, GENESIS, sent)).of).toEqual(new Map([[A, sn90(10)], [B, sn90(18)]]));
  });
  it('waits when the archive node asks for a pause, and makes do with the days it got', async () => {
    const limited = (state: (day: number) => DayState, refuses: (question: number) => boolean, sent?: (day: number) => number) => {
      const archive = fakeArchive(ME, month(state), GENESIS, sent);
      let question = 0;
      return {
        send: async (method: string, params: unknown[]) => {
          if (method === 'state_queryStorageAt' && refuses(++question)) throw Object.assign(new Error('limit exceeded'), { code: -32004 });
          return archive.send(method, params);
        },
      };
    };
    const ask = (...o: Parameters<typeof limited>) => past(limited(...o), month(o[0]), o[2]).rewards(ME, [A]);
    const steady = (day: number) => ({ [A]: pool(day, 100) });
    expect((await ask(steady, (question) => question < 4)).total).toBe(sn90(30));
    await expect(ask(steady, () => true)).rejects.toThrow('limit exceeded');
    // Refused from the fourth old day on: the purchase of day 11 leaves days 8 to 15 unclear, and they count nothing.
    const bought = (day: number) => ({ [A]: pool(day, day < 11 ? 100 : 200) });
    const purchase = (day: number) => Number(day >= 11);
    expect(await ask(bought, (question) => question > 3, purchase)).toMatchObject({ total: sn90(8 + 2 * 15), days: 4 });
  });
  it('is zero for a wallet that never staked', async () => {
    expect(await read(month((day) => ({ [A]: pool(day) })))).toMatchObject({ total: 0n });
  });
  it('gives no figure when the archive does not answer, is another chain or has dropped the state', async () => {
    const full = month((day) => ({ [A]: pool(day, 100) }));
    const silent = { send: async () => Promise.reject(new Error('WebSocket is not connected')) };
    await expect(past(silent, full).rewards(ME, [])).rejects.toThrow();
    await expect(read(full, '0xother')).rejects.toThrow('another chain');
    await expect(read(month((day) => (day === 0 ? null : full[day])))).rejects.toThrow();
  });
  it('tells what 100 SN90 received at each validator in 7 and in 30 days', async () => {
    const days = month((day) => (day < 20 ? { [A]: pool(day) } : { [A]: pool(day), [B]: pool(day) }));
    const { of, to } = await past(fakeArchive(ME, days), days).growth([A, B]);
    expect(of.get(A)).toEqual({ week: 569n, month: 3000n }); // 1300/1230 and 1300/1000
    expect(of.get(B)).toEqual({ week: 569n, month: null });
    expect(to).toEqual(new Date('2026-12-31T00:00:00Z'));
  });
});

describe('prices', () => {
  // The live pool of 31 December 2026: 5,240 TAO and 657,785 SN90, 0.05% fee.
  const [T, S] = [5_240_377_096_402n, 657_784_807_925_266n];
  const less = (n: bigint) => n - (n * 33n) / 65_535n;
  const buy = async (tao: bigint): Promise<Swap> => ({ net: less(tao), out: (S * less(tao)) / (T + less(tao)) });
  const sell = async (alpha: bigint): Promise<Swap> => ({ net: less(alpha), out: (T * less(alpha)) / (S + less(alpha)) });
  /** Price of the pool after a purchase or a sale, in billionths of a TAO. */
  const after = (tao: bigint, alpha: bigint) => (tao * UNIT) / alpha;

  it('sets a limit 1% above the price after the purchase itself', async () => {
    for (const tao of [UNIT / 100n, UNIT, 100n * UNIT, 1000n * UNIT]) {
      const trade = await quoteStake(tao, buy);
      const { net, out } = await buy(tao);
      const end = after(T + net, S - out);
      expect(trade).toMatchObject({ pay: tao, get: out });
      expect(Number(trade.limit) / Number(end)).toBeGreaterThan(1.009);
      expect(Number(trade.limit) / Number(end)).toBeLessThan(1.014);
      expect(trade.least).toBeLessThan(out);
      expect(trade.least * trade.limit).toBeLessThanOrEqual(net * UNIT); // never promises more
    }
  });
  it('sets a limit 1% below the price after the sale itself', async () => {
    for (const alpha of [sn90(0.5), sn90(100), sn90(50_000)]) {
      const trade = await quoteUnstake(alpha, sell);
      const { net, out } = await sell(alpha);
      const end = after(T - out, S + net);
      expect(Number(trade.limit) / Number(end)).toBeLessThan(0.991);
      expect(Number(trade.limit) / Number(end)).toBeGreaterThan(0.986);
      expect(trade.least).toBeLessThan(out);
      expect(trade.least * UNIT).toBeLessThanOrEqual(net * trade.limit);
    }
  });
  it('keeps the same limit in a small pool, like the one of the local chain', async () => {
    const [t, s] = [12_726_950_631n, 7_857_341_710n];
    const small = async (alpha: bigint): Promise<Swap> => ({ net: less(alpha), out: (t * less(alpha)) / (s + less(alpha)) });
    for (const alpha of [sn90(0.01), sn90(0.2), sn90(2)]) {
      const { net, out } = await small(alpha);
      const ratio = Number((await quoteUnstake(alpha, small)).limit) / Number(after(t - out, s + net));
      expect(ratio).toBeLessThan(0.991);
      expect(ratio).toBeGreaterThan(0.98);
    }
  });
  it('gives no price when the chain gives none', async () => {
    const nothing = async () => ({ net: 0n, out: 0n });
    await expect(quoteStake(UNIT, nothing)).rejects.toThrow('no price');
    await expect(quoteUnstake(UNIT, nothing)).rejects.toThrow('no price');
  });
});

describe('what stops a transaction before the wallet is asked', () => {
  const fee = 204_301n;
  it('staking: the minimum of the chain, and TAO kept for fees', () => {
    const wallet = { minimum: 2_001_007n, balance: UNIT, fee };
    expect(stakeRefusal({ ...wallet, tao: null })).toContain('Enter an amount');
    expect(stakeRefusal({ ...wallet, tao: 2_000_000n })).toContain('at least 0.0021 TAO');
    expect(stakeRefusal({ ...wallet, tao: 2_001_007n })).toBe('');
    expect(stakeRefusal({ ...wallet, tao: UNIT })).toContain('0.9897 TAO or less');
    expect(stakeRefusal({ ...wallet, tao: UNIT - 10_000_000n - fee })).toBe('');
    expect(stakeRefusal({ ...wallet, tao: UNIT - 10_000_000n - fee + 1n })).not.toBe('');
    expect(stakeRefusal({ ...wallet, balance: 0n, tao: 2_001_007n })).toContain('not hold enough TAO');
  });
  it('staking: says that there is too little TAO when the button would refuse, and only then', () => {
    const wallet = { minimum: 2_001_007n, balance: UNIT, fee };
    const most = UNIT - 10_000_000n - fee;
    expect(tooLittleTao({ ...wallet, tao: null })).toBe('');
    expect(tooLittleTao({ ...wallet, tao: most })).toBe('');
    expect(tooLittleTao({ ...wallet, tao: 1n })).toBe(''); // too small an amount is not too little TAO
    expect(tooLittleTao({ ...wallet, tao: most + 1n })).toContain('too little TAO for this amount');
    for (const tao of [null, 1n, UNIT]) {
      expect(tooLittleTao({ ...wallet, balance: 12_205_307n, tao })).toContain('too little TAO to stake');
    }
    expect(tooLittleTao({ ...wallet, balance: 12_205_308n, tao: null })).toBe('');
  });
  const stake = { staked: sn90(100), free: sn90(80), balance: UNIT, fee };
  it('unstaking: what is there and not locked, or all of it', () => {
    const wallet = { ...stake, free: sn90(100), get: UNIT, minimum: 2_000_000n };
    expect(unstakeRefusal({ ...wallet, alpha: null })).toContain('Enter an amount');
    expect(unstakeRefusal({ ...wallet, alpha: sn90(100) })).toBe('');
    expect(unstakeRefusal({ ...wallet, alpha: sn90(100) + 1n })).toContain('100 SN90 staked there');
    expect(unstakeRefusal({ ...wallet, free: sn90(80), alpha: sn90(90) })).toContain('80 SN90');
    expect(unstakeRefusal({ ...wallet, alpha: sn90(1), get: 1_999_999n })).toContain('too small');
    expect(unstakeRefusal({ ...wallet, alpha: sn90(100), get: 1_999_999n })).toBe(''); // all of it always goes
  });
  it('unstaking works without TAO, when a little SN90 stays for the fee', () => {
    const wallet = { ...stake, free: sn90(100), balance: 0n, get: UNIT, minimum: 2_000_000n };
    expect(unstakeRefusal({ ...wallet, alpha: sn90(99) })).toBe('');
    expect(unstakeRefusal({ ...wallet, alpha: sn90(100) })).toContain('no TAO for the network fee');
  });
  it('paying: only what is staked and not locked, and a fee in TAO', () => {
    expect(payRefusal({ ...stake, alpha: null })).toContain('Enter an amount');
    expect(payRefusal({ ...stake, alpha: sn90(80) })).toBe('');
    expect(payRefusal({ ...stake, alpha: sn90(81) })).toContain('80 SN90');
    expect(payRefusal({ ...stake, alpha: sn90(1), balance: fee })).toContain('network fee');
  });
});

describe('amounts on the page', () => {
  it('can be typed with a comma: some phones have no point on this keyboard', () => {
    for (const text of ['0.5', '0,5', ' 0,5 ']) expect(typedAmount(text), text).toBe(UNIT / 2n);
    expect(typedAmount('1,000')).toBe(UNIT); // never more than was meant
    for (const text of ['', '0', ',5', '1,000.5', '1.000,5', '1,000,000', 'abc']) expect(typedAmount(text), text).toBeNull();
  });
  it('are cut, never rounded up', () => {
    expect(shortUnits(sn90(1234.56789))).toBe('1,234.5678');
    expect(shortUnits(sn90(0.00009))).toBe('0');
    expect(shortUnits(sn90(7))).toBe('7');
    expect(shortUnits(sn90(171650.53), 0)).toBe('171,650');
    expect(roundedUp(2_001_007n)).toBe('0.0021');
    expect(roundedUp(2_000_000n)).toBe('0.002');
  });
});
