// Staking rewards, read from the state of the chain and never estimated.
//
// All SN90 staked with a validator is one pool, cut into shares. Rewards make the pool larger and leave
// the shares alone; staking and unstaking change the shares. So what a wallet received is its shares
// times what one share grew by.
import { compactFromU8a, hexToU8a, u8aToBigInt } from '@polkadot/util';
import { encodeAddress } from '@polkadot/util-crypto';

const SCALE = 30;
const DAYS = 30;
const WEEK = 7;
/**
 * Days read when the wallet sent transactions around them, in days ago: they show a validator used only in
 * between. Others are read only where the wallet bought or sold, up to this many in all, the present included.
 */
const BETWEEN = [15, 22, WEEK];
const MOST_DAYS = 16;
/** A wallet with more validators than this gets no figure instead of a very long wait. */
const MOST_VALIDATORS = 200;

/** A validator's pool at one block. */
export interface Pool {
  /** SN90 in the pool. */
  alpha: bigint;
  shares: bigint;
  /** Changes when the pool is emptied or opened again: a share of before is not a share of after. */
  epoch: bigint;
}

/** And the wallet's part of it. */
export interface Point extends Pool {
  at: Date;
  daysAgo: number;
  /** Shares of the wallet. */
  mine: bigint;
  /** How many transactions the wallet had sent until then. */
  sent: bigint;
}

export const DAY_MS = 86_400_000;
/** The daily file is no longer used when it is older. */
const MOST_AGE_MS = 3 * DAY_MS;
const HOUR_MS = 3_600_000;

/** One day of the site's daily file (see past-days.ts): the last block of a UTC day, and the validators' pools after it. */
export interface PastDay {
  /** Days since 1970. */
  day: number;
  at: Date;
  block: number;
  hash: string;
  pools: Map<string, Pool>;
}

/** The chain keeps shares as mantissa x 10^exponent. Here they are whole numbers of 10^-30. */
export function scaled(mantissa: bigint, exponent: number): bigint {
  const digits = exponent + SCALE;
  return digits >= 0 ? mantissa * 10n ** BigInt(digits) : mantissa / 10n ** BigInt(-digits);
}

const samePool = (a: Pool, b: Pool) => a.alpha > 0n && a.shares > 0n && b.shares > 0n && a.epoch === b.epoch;
const changed = (a: Point, b: Point) => a.mine !== b.mine || a.epoch !== b.epoch;
/** The shares changed, and the days between were not read. */
const unclear = (a: Point, b: Point) => changed(a, b) && a.daysAgo - b.daysAgo > 1;
/** The shares changed, and other changes may have come before: over several days, or with several transactions. */
const goneBetween = (a: Point, b: Point) => unclear(a, b) || (changed(a, b) && b.sent > a.sent + 1n);

/**
 * SN90 the wallet received between two points. On a day with a purchase or a sale only the shares it held
 * at both ends count (for a loss, the larger number). Where even those may have been gone in between,
 * nothing counts. So the sum can be too low, and not too high. One case does not show: a stake that comes
 * or goes on the same day without a transaction of the wallet, as from another wallet or through a proxy.
 */
function between(a: Point, b: Point): bigint {
  if (!samePool(a, b)) return 0n;
  const growth = b.alpha * a.shares - a.alpha * b.shares;
  if (growth > 0n && goneBetween(a, b)) return 0n;
  const held = (growth > 0n) === (a.mine < b.mine) ? a.mine : b.mine;
  return (held * growth) / (a.shares * b.shares);
}

/** SN90 the wallet received between the first point and the last. */
export function received(points: Point[]): bigint {
  const sum = points.slice(1).reduce((sum, point, i) => sum + between(points[i], point), 0n);
  return sum > 0n ? sum : 0n;
}

/** For each validator with rewards, and in all. */
function sums(points: Map<string, Point[]>): Pick<Rewards, 'of' | 'total'> {
  const of = new Map([...points].map(([hotkey, all]) => [hotkey, received(all)] as const).filter(([, sum]) => sum > 0n));
  return { of, total: [...of.values()].reduce((sum, part) => sum + part, 0n) };
}

const worth = (shares: bigint, pool: Pool) => (pool.shares ? (shares * pool.alpha) / pool.shares : 0n);

/**
 * What is left of these rewards after all SN90 that left the stake, by a payment or an unstake, at the
 * higher of the two prices. Each takes from the rewards before it, never from later ones, and never below
 * zero. The shares tell only the difference between two points, so SN90 that came in can hide a payment.
 * Nothing is hidden when the wallet sent one transaction in between and its shares never grow by
 * themselves, as those of a validator's owner do. Otherwise the rewards until that day (`since`) count as
 * used. Null when the days that would tell are missing.
 */
export function unused(points: Point[]): { left: bigint; since: Date | null } | null {
  const steps = points.slice(1).map((b, i) => [points[i], b]);
  const fed = steps.some(([a, b]) => b.mine > a.mine && b.sent === a.sent);
  let left = 0n;
  let since: Date | null = null;
  for (const [a, b] of steps) {
    const gone = a.epoch !== b.epoch ? a.mine : a.mine > b.mine ? a.mine - b.mine : 0n;
    const [before, after] = [worth(gone, a), worth(gone, b)];
    left += between(a, b) - (before > after ? before : after);
    if (left <= 0n) left = 0n;
    const tells = !changed(a, b) || b.sent === a.sent || (b.sent === a.sent + 1n && !fed);
    if (tells || !left) continue;
    if (unclear(a, b)) return null;
    [left, since] = [0n, b.at];
  }
  return { left, since };
}

/** What one share grew by, in hundredths of a percent, rounded down. Null when the pool did not exist at both points. */
export function growth(a: Pool, b: Pool): bigint | null {
  if (!samePool(a, b)) return null;
  return (b.alpha * a.shares * 10_000n) / (b.shares * a.alpha) - 10_000n;
}

/** A node, asked over its JSON-RPC (a WsProvider). For the past it must keep old state. */
export interface Archive {
  send(method: string, params: unknown[]): Promise<any>;
}

/** Storage keys of the subnet, in hex. */
export interface StateKeys {
  now: string;
  /** The wallet itself. It begins with the number of transactions it has sent. */
  wallet(coldkey: string): string;
  /** Every hotkey the wallet stakes on. */
  hotkeys(coldkey: string): string;
  /** The pool's SN90, its shares and its epoch. */
  pool(hotkey: string): [string, string, string];
  /** The wallet's shares, and the epoch they were written in. */
  part(hotkey: string, coldkey: string): [string, string];
}

export interface Rewards {
  from: Date;
  to: Date;
  /** When the past was read. Later `to` moves on (see goOn), and `from` does not. */
  read: Date;
  /** On how many days the chain was read. */
  days: number;
  total: bigint;
  /** For each validator, those the wallet has left included. */
  of: Map<string, bigint>;
  /** What was read for each validator, oldest first. */
  points: Map<string, Point[]>;
}

export interface Growth {
  from: Date;
  to: Date;
  of: Map<string, { week: bigint | null; month: bigint | null }>;
}

export interface History {
  /** `known`: validators the wallet uses now, so that they need no question of their own. */
  rewards(coldkey: string, known: string[]): Promise<Rewards>;
  growth(hotkeys: string[]): Promise<Growth>;
}

type Read = (key: string) => string | null;

/** Bytes of exactly this length. Another length is another format, which this page must not guess at. */
function bytes(hex: string, length: number): Uint8Array {
  const raw = hexToU8a(hex);
  if (raw.length !== length) throw new Error('unexpected state');
  return raw;
}
const integer = (hex: string | null) => (hex ? u8aToBigInt(bytes(hex, 8), { isLe: true }) : 0n);
function float(hex: string | null): bigint {
  if (!hex) return 0n;
  const raw = bytes(hex, 24);
  const exponent = u8aToBigInt(raw.subarray(16), { isLe: true, isNegative: true });
  return scaled(u8aToBigInt(raw.subarray(0, 16), { isLe: true }), Number(exponent));
}
function addresses(hex: string | null): string[] {
  if (!hex) return [];
  const raw = hexToU8a(hex);
  const [start, count] = compactFromU8a(raw);
  return Array.from({ length: count.toNumber() }, (_, i) => {
    const at = start + 32 * i;
    return encodeAddress(raw.subarray(at, at + 32), 42);
  });
}

/**
 * What a public archive node answers to a visitor who has read a lot of old state. The page then waits a
 * moment, and makes do with fewer days if that does not help.
 */
const TOO_FAST = -32004;
const TRIES = 5;
const TRY_AGAIN_MS = 3_000;
const isTooFast = (error: unknown) => (error as { code?: number }).code === TOO_FAST;

interface Day {
  at: Date;
  daysAgo: number;
  read: Read;
  /** What the daily file says of this day. */
  file?: PastDay;
}

async function readDay(ask: Archive['send'], keys: StateKeys, wanted: string[], daysAgo: number, hash?: string): Promise<Day> {
  const [{ changes }] = await ask('state_queryStorageAt', [[keys.now, ...wanted], ...(hash ? [hash] : [])]);
  const found = new Map<string, string | null>(changes);
  const read: Read = (key) => found.get(key) ?? null;
  const time = read(keys.now);
  if (!time) throw new Error('no state for this block');
  return { at: new Date(Number(integer(time))), daysAgo, read };
}

function pool(keys: StateKeys, read: Read, hotkey: string): Pool {
  const [alpha, shares, epoch] = keys.pool(hotkey);
  return { alpha: integer(read(alpha)), shares: float(read(shares)), epoch: integer(read(epoch)) };
}

/** From the daily file where it knows the pool. */
const poolOn = (keys: StateKeys, { file, read }: Day, hotkey: string) => file?.pools.get(hotkey) ?? pool(keys, read, hotkey);

/** How many transactions the wallet had sent. */
function sentBy(keys: StateKeys, { read }: Day, coldkey: string): bigint {
  const wallet = read(keys.wallet(coldkey));
  return wallet ? u8aToBigInt(hexToU8a(wallet).subarray(0, 4), { isLe: true }) : 0n;
}

const keysOf = (keys: StateKeys, coldkey: string, hotkeys: Iterable<string>) => [
  keys.wallet(coldkey),
  ...[...hotkeys].flatMap((hotkey) => [...keys.pool(hotkey), ...keys.part(hotkey, coldkey)]),
];

function position(keys: StateKeys, day: Day, hotkey: string, coldkey: string): Point {
  const { at, daysAgo, read } = day;
  const all = poolOn(keys, day, hotkey);
  const [mine, epoch] = keys.part(hotkey, coldkey);
  // Shares written before the pool was last emptied are worth nothing.
  const current = all.epoch === 0n || integer(read(epoch)) === all.epoch;
  return { ...all, at, daysAgo, mine: current ? float(read(mine)) : 0n, sent: sentBy(keys, day, coldkey) };
}

/** The wallet's part of these pools now, all from one block. Any node knows it. */
export async function present(node: Archive, keys: StateKeys, coldkey: string, hotkeys: string[]): Promise<Map<string, Point>> {
  const day = await readDay(node.send.bind(node), keys, keysOf(keys, coldkey, hotkeys), 0);
  return new Map(hotkeys.map((hotkey) => [hotkey, position(keys, day, hotkey, coldkey)]));
}

/** Adds the present to what was read, so that new rewards and a payment made on this visit count too. */
export function goOn(rewards: Rewards, now: Map<string, Point>) {
  for (const [hotkey, points] of rewards.points) {
    const point = now.get(hotkey);
    if (!point || point.at <= points.at(-1)!.at) continue;
    points.push(point);
    rewards.to = point.at;
  }
  Object.assign(rewards, sums(rewards.points));
}

/**
 * Whether these are more than the last 30 days, because the page stayed open. Never in the first hour after
 * they were read: the archive node limits what a visitor may read.
 */
export const outOfDate = ({ from, read, to }: Rewards) =>
  to.getTime() - read.getTime() >= HOUR_MS && to.getTime() - from.getTime() > DAYS * DAY_MS;

interface HistoryConfig {
  /** Blocks in a day. */
  day: number;
  genesis: string | null;
  sleep?: (ms: number) => Promise<void>;
}

/** Where the state of the chain comes from. */
interface Sources {
  /** Keeps old state, and refuses a visitor who reads much of it. */
  archive: Archive;
  /** Any node: it knows the present, its newest block, and the hashes of old ones. */
  live: Archive;
  /** The daily file of this site, checked by pastDays(), or null without one. */
  file: () => Promise<PastDay[] | null>;
}

/** Where the past days are. */
interface Past {
  hash(daysAgo: number): Promise<string>;
  file(daysAgo: number): PastDay | undefined;
}

/** A block that the chain does not have yet. */
class NoBlock extends Error {}

/** A figure read from the chain, or an error. Never an estimate. */
export function history({ archive, live, file }: Sources, keys: StateKeys, config: HistoryConfig): History {
  const { sleep = (ms) => new Promise<void>((resolve) => setTimeout(resolve, ms)) } = config;

  async function ask(method: string, params: unknown[]): Promise<any> {
    for (let i = 1; ; i++) {
      try {
        return await archive.send(method, params);
      } catch (error) {
        if (!isTooFast(error) || i === TRIES) throw error;
        await sleep(TRY_AGAIN_MS);
      }
    }
  }
  const askLive = live.send.bind(live);

  async function hashOf(block: number): Promise<string> {
    const hash = await ask('chain_getBlockHash', [block]);
    if (!hash) throw new NoBlock();
    return hash;
  }

  /** The daily file and the time now, if it is of this chain and not old. The live node tells both. */
  async function daily(): Promise<{ days: PastDay[]; now: Date } | null> {
    try {
      const days = await file();
      if (!days) return null;
      const newest = days.at(-1)!;
      const [{ at: now }, hash] = await Promise.all([readDay(askLive, keys, [], 0), askLive('chain_getBlockHash', [newest.block])]);
      const age = now.getTime() - newest.at.getTime();
      return hash === newest.hash && age >= 0 && age <= MOST_AGE_MS ? { days, now } : null;
    } catch {
      return null;
    }
  }

  /**
   * Days ago are UTC days here, each read at its end, so the 30 days are up to one day short and never
   * longer. The newest days are missing until the job has run: their ends are counted on from the last one.
   */
  function fromFile({ days, now }: { days: PastDay[]; now: Date }): Past {
    const today = Math.floor(now.getTime() / DAY_MS);
    const finished = new Map(days.slice(0, -1).map((day) => [today - day.day, day]));
    const last = days.at(-2)!;
    return {
      file: (daysAgo) => finished.get(daysAgo),
      hash: async (daysAgo) => finished.get(daysAgo)?.hash ?? hashOf(last.block + (today - last.day - daysAgo) * config.day),
    };
  }

  /**
   * Without the file: days ago are counted back from the newest block of the live node. So 30 days stay 30
   * days when the archive node stands still: it only lacks the newest ones.
   */
  async function fromArchive(): Promise<Past> {
    const [genesis, newest] = await Promise.all([ask('chain_getBlockHash', [0]), askLive('chain_getHeader', [])]);
    if (config.genesis && genesis !== config.genesis) throw new Error('the archive node is on another chain');
    const head = Number(newest.number);
    return { file: () => undefined, hash: (daysAgo) => hashOf(head - daysAgo * config.day) };
  }

  async function readRewards(past: Past, coldkey: string, known: string[]): Promise<Rewards> {
    const list = keys.hotkeys(coldkey);
    const hotkeys = new Set(known);
    let days = new Map<number, Day>(); // by days ago

    /** One day of the past, from the archive node: the wallet's shares, and the pools that the file does not know. */
    async function old(daysAgo: number): Promise<Day> {
      const file = past.file(daysAgo);
      // On the oldest day the file is checked: this costs no question of its own.
      const checked = daysAgo === DAYS;
      const wanted = [...hotkeys].flatMap((hotkey) => [
        ...(file?.pools.has(hotkey) && !checked ? [] : keys.pool(hotkey)),
        ...keys.part(hotkey, coldkey),
      ]);
      const day = await readDay(ask, keys, [list, keys.wallet(coldkey), ...wanted], daysAgo, await past.hash(daysAgo));
      if (!file) return day;
      const right = (hotkey: string) => {
        const [real, told] = [pool(keys, day.read, hotkey), file.pools.get(hotkey)];
        return !told || (told.alpha === real.alpha && told.shares === real.shares && told.epoch === real.epoch);
      };
      if (day.at.getTime() !== file.at.getTime() || (checked && ![...hotkeys].every(right))) {
        throw new Error('the daily file is not what the chain says');
      }
      return { ...day, file };
    }

    /** Reads one day. False when it names a validator that was not asked about on the other days. */
    async function look(daysAgo: number): Promise<boolean> {
      const day = daysAgo ? await old(daysAgo) : await readDay(askLive, keys, [list, ...keysOf(keys, coldkey, hotkeys)], 0);
      days.set(daysAgo, day);
      const before = hotkeys.size;
      for (const hotkey of addresses(day.read(list))) hotkeys.add(hotkey);
      if (hotkeys.size > MOST_VALIDATORS) throw new Error('too many validators');
      return hotkeys.size === before;
    }

    const inOrder = () => [...days.values()].sort((a, b) => b.daysAgo - a.daysAgo);
    const points = (hotkey: string) => inOrder().map((day) => position(keys, day, hotkey, coldkey));

    /** Whether the wallet sent a transaction between the days read before and after this one. */
    function active(daysAgo: number): boolean {
      const read = inOrder();
      const [before, after] = [read.findLast((day) => day.daysAgo > daysAgo)!, read.find((day) => day.daysAgo < daysAgo)!];
      return sentBy(keys, before, coldkey) !== sentBy(keys, after, coldkey);
    }

    /**
     * After the days in between: the middle of the newest time in which the wallet bought or sold and which
     * is not clear yet. Rewards leave its shares alone, so with the same shares at both ends the days in
     * between would add nothing.
     */
    function nextDay(): number | null {
      if (days.size >= MOST_DAYS) return null;
      const between = BETWEEN.find((daysAgo) => !days.has(daysAgo) && active(daysAgo));
      if (between) return between;
      const middles = [...hotkeys].flatMap((hotkey) =>
        points(hotkey).flatMap((b, i, all) => (i && unclear(all[i - 1], b) ? [(all[i - 1].daysAgo + b.daysAgo) >> 1] : [])),
      );
      return middles.length ? Math.min(...middles) : null;
    }

    /** False when another validator came up: then begin again, and ask about it on every day. */
    async function lookAround(): Promise<boolean> {
      days = new Map();
      for (const daysAgo of [0, DAYS]) if (!(await look(daysAgo))) return false;
      for (let day = nextDay(); day !== null; day = nextDay()) {
        try {
          if (!(await look(day))) return false;
        } catch (error) {
          // What is not clear without the missing days counts as nothing (see `between` and `unused`).
          if (isTooFast(error) || error instanceof NoBlock) return true;
          throw error;
        }
      }
      return true;
    }
    while (!(await lookAround()));

    const all = new Map([...hotkeys].map((hotkey) => [hotkey, points(hotkey)]));
    const to = days.get(0)!.at;
    return { from: days.get(DAYS)!.at, to, read: to, days: days.size, ...sums(all), points: all };
  }

  return {
    async rewards(coldkey, known) {
      const found = await daily();
      if (found) {
        try {
          return await readRewards(fromFile(found), coldkey, known);
        } catch (error) {
          if (isTooFast(error)) throw error; // it would refuse the rest too
        }
      }
      return readRewards(await fromArchive(), coldkey, known);
    },

    async growth(hotkeys) {
      const found = await daily();
      let read: { at: Date; pool: (hotkey: string) => Pool }[];
      if (found) {
        // Whole days, up to the last finished one: the present would make the 7 and 30 days longer or shorter.
        const none: Pool = { alpha: 0n, shares: 0n, epoch: 0n };
        const finished = found.days.slice(0, -1);
        read = [DAYS, WEEK, 0].map((before) => {
          const { at, pools } = finished.at(-1 - before)!;
          return { at, pool: (hotkey) => pools.get(hotkey) ?? none };
        });
      } else {
        const [past, wanted] = [await fromArchive(), hotkeys.flatMap(keys.pool)];
        const old = async (daysAgo: number) => readDay(ask, keys, wanted, daysAgo, await past.hash(daysAgo));
        read = (await Promise.all([old(DAYS), old(WEEK), readDay(askLive, keys, wanted, 0)])).map(({ at, read }) => ({
          at,
          pool: (hotkey) => pool(keys, read, hotkey),
        }));
      }
      const [month, week, last] = read;
      return {
        from: month.at,
        to: last.at,
        of: new Map(
          hotkeys.map((hotkey) => {
            const [a, b, c] = [month, week, last].map(({ pool }) => pool(hotkey));
            return [hotkey, { week: growth(b, c), month: growth(a, c) }];
          }),
        ),
      };
    },
  };
}
