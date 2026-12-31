// The daily file (scripts/fetch-sn90-pools.mjs) on the page: when it is used, what it saves, and that a wrong
// one changes no figure.
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { stakeConfig } from '../../src/stake/config.ts';
import { pastDays } from '../../src/stake/past-days.ts';
import { history, scaled } from '../../src/stake/rewards.ts';
import { blockOf, DAY, type DayState, fakeArchive, GENESIS, hashOf, keys, type PoolState } from './fake-archive.ts';

const [A, B, ME] = [
  '5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE',
  '5FHneW46xGXgs5mUiveU4sbTyGBzmstUspZC92UhjJM694ty',
  '5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY',
];
const sn90 = (n: number) => BigInt(Math.round(n * 1e9));
const config = { day: DAY, genesis: GENESIS, sleep: async () => {} };

/** Days 0 to 30 are the ends of 30 November to 30 December, day 31 is now: 31 December, 17:00. */
const NOW = 31;
const time = (day: number) => Date.UTC(2026, 11, 1 + day) - (day < NOW ? 12_000 : 7 * 3_600_000);
const world = (state: (day: number) => DayState) => Array.from({ length: NOW + 1 }, (_, day) => state(day));
const pool = (day: number, mine?: number, more: Partial<PoolState> = {}): PoolState => ({
  alpha: sn90(1000 + 10 * day),
  shares: [1000n * 10n ** 18n, -18],
  ...(mine ? { mine: [BigInt(mine) * 10n ** 18n, -18] } : {}),
  ...more,
});

/** What the daily job wrote at 01:17 of the running day, or `late` days before that. */
function fileOf(days: DayState[], late = 0, only = [A, B]): any {
  const row = (day: number, state = days[day]) => ({
    date: new Date(Date.UTC(2026, 10, 30 + day)).toISOString().slice(0, 10),
    block: blockOf(day),
    hash: hashOf(blockOf(day)),
    time: new Date(time(day)).toISOString(),
    pools: Object.fromEntries(
      Object.entries(state)
        .filter(([hotkey]) => only.includes(hotkey))
        .map(([hotkey, { alpha, shares: [mantissa, exponent], epoch = 0n }]) => [hotkey, [`${alpha}`, `${mantissa}e${exponent}`, `${epoch}`]]),
    ),
  });
  const running = NOW - late;
  const block = blockOf(running - 1) + 5;
  const finished = Array.from({ length: 31 }, (_, i) => running - 31 + i).map((day) => row(day, days[Math.max(day, 0)]));
  return {
    netuid: 90,
    genesis: GENESIS,
    days: [
      ...finished,
      { ...row(running, days[running - 1]), block, hash: hashOf(block), time: new Date(Date.UTC(2026, 10, 30 + running, 1, 17)).toISOString(), partial: true },
    ],
  };
}

/** A visit with this file: what it found, and what the archive node was asked. */
function visit(days: DayState[], file: any, sent: (day: number) => number = () => 0, archiveDays = days) {
  const archive = fakeArchive(ME, archiveDays, GENESIS, sent, time);
  const live = fakeArchive(ME, days, GENESIS, sent, time);
  const past = history({ archive, live, file: async () => pastDays(file, GENESIS) }, keys, config);
  return { archive, live, past };
}

describe('the daily file', () => {
  const days = world((day) => ({ [A]: pool(day, 100, { epoch: 3n }), [B]: pool(day) }));

  it('gives the numbers of the chain, unchanged', () => {
    const read = pastDays(fileOf(days), GENESIS);
    expect(read).toHaveLength(32);
    expect(read[4]).toMatchObject({ block: blockOf(4), hash: hashOf(blockOf(4)), at: new Date(time(4)) });
    expect(read[4].pools.get(A)).toEqual({ alpha: sn90(1040), shares: scaled(1000n * 10n ** 18n, -18), epoch: 3n });
  });

  it('is refused as a whole when any part of it is not right', () => {
    const wrong = (change: (file: any) => void) => {
      const file = structuredClone(fileOf(days));
      change(file);
      return () => pastDays(file, GENESIS);
    };
    expect(wrong(() => {})).not.toThrow();
    for (const change of [
      (file: any) => (file.genesis = '0xother'),
      (file: any) => delete file.days,
      (file: any) => file.days.pop(), // no running day
      (file: any) => file.days.shift(), // 30 days are too few
      (file: any) => file.days.splice(9, 1),
      (file: any) => Object.assign(file.days[0], { date: '2026-11-29', time: '2026-11-29T23:59:48.000Z' }), // a gap
      (file: any) => (file.days[9].date = 'yesterday'),
      (file: any) => (file.days[9].time = file.days[10].time), // after the end of its day
      (file: any) => (file.days[9].time = 'noon'),
      (file: any) => (file.days[9].block = file.days[10].block + 1),
      (file: any) => (file.days[9].block = '5'),
      (file: any) => (file.days[9].hash = '0x12'),
      (file: any) => delete file.days[9].pools,
      (file: any) => (file.days[9].pools[A] = ['1', '1e0']),
      (file: any) => (file.days[9].pools[A][0] = 1.5e21),
      (file: any) => (file.days[9].pools[A][0] = '-1'),
      (file: any) => (file.days[9].pools[A][1] = '1.5e3'),
      (file: any) => (file.days[9].pools[A][2] = ''),
    ]) {
      expect(wrong(change), String(change)).toThrow();
    }
    for (const nothing of [null, undefined, 'text', [], {}]) expect(() => pastDays(nothing, GENESIS)).toThrow();
  });

  it('that is in the repository can be used', () => {
    const { genesis } = stakeConfig({ PUBLIC_STAKE_PAGE: 'production' })!;
    const file = JSON.parse(readFileSync('src/data/sn90-pools.json', 'utf8'));
    expect(pastDays(file, genesis!)).toHaveLength(32);
  });
});

describe('figures of the validators', () => {
  it('come from the file, for 7 and 30 whole days, without a question to the archive node', async () => {
    const days = world((day) => (day < 20 ? { [A]: pool(day) } : { [A]: pool(day), [B]: pool(day) }));
    const { archive, past } = visit(days, fileOf(days));
    const { from, to, of } = await past.growth([A, B, ME]);
    expect(archive.calls).toEqual([]);
    expect([from, to]).toEqual([new Date('2026-11-30T23:59:48Z'), new Date('2026-12-30T23:59:48Z')]);
    expect(of.get(A)).toEqual({ week: 569n, month: 3000n }); // 1300/1230 and 1300/1000
    expect(of.get(B)).toEqual({ week: 569n, month: null });
    expect(of.get(ME)).toEqual({ week: null, month: null }); // not a validator of the file
  });
});

describe('rewards of a wallet', () => {
  /** Where the wallet did something, by day, and its shares from then on. */
  const stories: Record<string, [day: number, a: number, b: number][]> = {
    'nothing bought or sold': [[0, 100, 10]],
    'a purchase': [[0, 100, 0], [11, 300, 0]],
    'a payment and a purchase': [[0, 100, 40], [26, 90, 40], [29, 120, 40]],
    'moved to another validator and back': [[0, 100, 0], [6, 0, 100], [25, 100, 0]],
    'a new wallet': [[28, 100, 0]],
    'all sold': [[0, 100, 0], [20, 0, 0]],
  };
  const tell = (story: [number, number, number][]) => {
    const on = (day: number) => story.findLast(([from]) => from <= day);
    const days = world((day) => ({ [A]: pool(day, on(day)?.[1]), [B]: pool(day, on(day)?.[2]) }));
    return { days, sent: (day: number) => story.filter(([from]) => from && from <= day).length };
  };
  const real = ([, a, b]: [number, number, number]) => [a, b];

  it.each(Object.keys(stories))('%s: the same as from the archive alone, with fewer questions, and never too much', async (name) => {
    const { days, sent } = tell(stories[name]);
    const used = [A, B].filter((_, i) => real(stories[name].at(-1)!)[i]);
    const [with_, without] = [visit(days, fileOf(days), sent), visit(days, null, sent)];
    const [mine, before] = [await with_.past.rewards(ME, used), await without.past.rewards(ME, used)];
    // Every day, read one by one: day 1 is the first that ended less than 30 days ago.
    let most = 0;
    for (let day = 2; day <= NOW; day++) {
      const [then, now] = [day - 1, day].map((at) => real(stories[name].findLast(([from]) => from <= at) ?? [0, 0, 0]));
      most += (Math.min(then[0], now[0]) + Math.min(then[1], now[1])) / 100;
    }
    expect(mine.total).toBe(sn90(most));
    expect(mine.from).toEqual(new Date(time(1)));
    expect(mine.to).toEqual(new Date(time(NOW)));
    expect(before.total).toBe(mine.total);
    // Nothing but old state is asked for, and no more of it.
    expect(new Set(with_.archive.calls)).toEqual(new Set(['state_queryStorageAt']));
    expect(with_.archive.reads.length).toBeLessThanOrEqual(without.archive.reads.length);
    expect(with_.archive.calls.length).toBeLessThan(without.archive.calls.length / 1.9);
  });

  it('asks the archive node for one old day when the wallet sent nothing since', async () => {
    const { days } = tell(stories['nothing bought or sold']);
    const { archive, past } = visit(days, fileOf(days));
    expect((await past.rewards(ME, [A, B])).total).toBe(sn90(33));
    expect(archive.calls).toEqual(['state_queryStorageAt']);
  });

  it('asks it only for the shares of the wallet, but for the first day, where the file is checked', async () => {
    const { days, sent } = tell(stories['a purchase']);
    const { archive, past } = visit(days, fileOf(days, 0, [A]), sent); // the file does not know B
    await past.rewards(ME, [A, B]);
    const [first, ...others] = archive.reads.toSorted((a, b) => a.day - b.day);
    expect(first.keys).toEqual(expect.arrayContaining([...keys.pool(A), ...keys.part(A, ME)]));
    expect(others.length).toBeGreaterThan(3);
    for (const { keys: asked } of others) {
      expect(asked).toEqual(expect.arrayContaining([...keys.part(A, ME), ...keys.part(B, ME), ...keys.pool(B)]));
      for (const key of keys.pool(A)) expect(asked).not.toContain(key);
    }
  });

  it('reads the days that a late file does not have, and counts them', async () => {
    for (const late of [1, 2]) {
      const story: [number, number, number][] = [[0, 100, 0], [30, 200, 0]];
      const { days, sent } = tell(story);
      const { archive, live, past } = visit(days, fileOf(days, late), sent);
      const { total } = await past.rewards(ME, [A]);
      expect(total).toBe(sn90(28 + 1 + 2)); // the day of the purchase, and the one after it
      expect(archive.reads.map(({ day }) => day)).toEqual(expect.arrayContaining([29, 30]));
      expect(live.calls).not.toContain('chain_getHeader'); // asked only to do without the file
    }
  });

  it('finds shares that changed without a transaction of the wallet', async () => {
    const days = world((day) => ({ [A]: pool(day, day < 11 ? 100 : 200) }));
    const { past } = visit(days, fileOf(days));
    expect((await past.rewards(ME, [A])).total).toBe(sn90(9 + 1 + 40));
  });
});

describe('a file that is not of this chain or time', () => {
  const days = world((day) => ({ [A]: pool(day, 100), [B]: pool(day) }));
  const changed = (change: (file: any) => void) => {
    const file = fileOf(days);
    change(file);
    return file;
  };
  const wrongPool = (day: number) => (file: any) => (file.days[day].pools[A][0] = `${sn90(500)}`);

  it.each<[string, any]>([
    ['missing', null],
    ['malformed', { days: 'none' }],
    ['of another chain', { ...fileOf(days), genesis: '0xother' }],
    ['of another branch of the chain', changed((file) => (file.days.at(-1).hash = hashOf(1)))],
    ['older than 3 days', fileOf(days, 4)],
    ['from the future', changed((file) => (file.days.at(-1).time = '2026-12-31T23:00:00.000Z'))],
  ])('%s: everything is read as without it', async (_, file) => {
    const { live, past } = visit(days, file);
    expect((await past.growth([A])).of.get(A)).toEqual({ week: 564n, month: 2970n });
    expect((await past.rewards(ME, [A])).total).toBe(sn90(30));
    expect(live.calls).toContain('chain_getHeader');
  });

  it('is still used 3 days after it was made', async () => {
    const { archive, past } = visit(days, fileOf(days, 2));
    expect((await past.growth([A])).to).toEqual(new Date('2026-12-28T23:59:48Z'));
    expect(archive.calls).toEqual([]);
  });

  it('is not believed when the archive node tells another pool or time on the day that is checked', async () => {
    for (const change of [wrongPool(1), (file: any) => (file.days[1].time = '2026-12-01T23:59:36.000Z')]) {
      const { live, past } = visit(days, changed(change));
      expect((await past.rewards(ME, [A])).total).toBe(sn90(30));
      expect(live.calls).toContain('chain_getHeader');
    }
  });

  it('and an archive node that stands still: 30 days are still 30 days, or there is no figure', async () => {
    for (const behind of [1, 4, 10]) {
      const { past } = visit(days, null, undefined, days.slice(0, -behind));
      const { total, from, to } = await past.rewards(ME, [A]);
      expect([total, from, to]).toEqual([sn90(30), new Date(time(1)), new Date(time(NOW))]);
      // Too far behind for 7 days ago.
      if (behind > 7) await expect(past.growth([A])).rejects.toThrow();
      else expect((await past.growth([A])).of.get(A)).toEqual({ week: 564n, month: 2970n });
    }
  });

  it('gives no figure when the archive node does not answer either', async () => {
    const live = fakeArchive(ME, days, GENESIS, undefined, time);
    const archive = { send: async () => Promise.reject(new Error('WebSocket is not connected')) };
    const past = history({ archive, live, file: async () => null }, keys, config);
    await expect(past.growth([A])).rejects.toThrow();
    await expect(past.rewards(ME, [A])).rejects.toThrow();
  });

  it('does not ask more when the archive node refuses for too many questions', async () => {
    let questions = 0;
    const archive = { send: async () => { questions++; throw Object.assign(new Error('limit exceeded'), { code: -32004 }); } };
    const live = fakeArchive(ME, days, GENESIS, undefined, time);
    const past = history({ archive, live, file: async () => pastDays(fileOf(days), GENESIS) }, keys, config);
    await expect(past.rewards(ME, [A])).rejects.toThrow('limit exceeded');
    expect(questions).toBe(5);
    expect((await past.growth([A])).of.get(A)!.month).toBe(3000n); // the validators' figures need no archive node
  });
});
