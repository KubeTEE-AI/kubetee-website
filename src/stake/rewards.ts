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
/** Days that are always read, in days ago. Others are read only where the wallet bought or sold, up to this many in all. */
const ALWAYS = [DAYS, 22, 15, WEEK, 0];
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

/** The chain keeps shares as mantissa x 10^exponent. Here they are whole numbers of 10^-30. */
export function scaled(mantissa: bigint, exponent: number): bigint {
  const digits = exponent + SCALE;
  return digits >= 0 ? mantissa * 10n ** BigInt(digits) : mantissa / 10n ** BigInt(-digits);
}

const samePool = (a: Pool, b: Pool) => a.alpha > 0n && a.shares > 0n && b.shares > 0n && a.epoch === b.epoch;
const changed = (a: Point, b: Point) => a.mine !== b.mine || a.epoch !== b.epoch;
/** The shares changed, and the days between were not read. */
const unclear = (a: Point, b: Point) => changed(a, b) && a.daysAgo - b.daysAgo > 1;

/**
 * SN90 the wallet received between two points. On a day with a purchase or a sale only the shares it held
 * at both ends count (for a loss, the larger number). Over several days even those may have been gone in
 * between, so then nothing counts. Both ways the sum can be too low, never too high.
 */
function between(a: Point, b: Point): bigint {
  if (!samePool(a, b)) return 0n;
  const growth = b.alpha * a.shares - a.alpha * b.shares;
  if (growth > 0n && unclear(a, b)) return 0n;
  const held = (growth > 0n) === (a.mine < b.mine) ? a.mine : b.mine;
  return (held * growth) / (a.shares * b.shares);
}

/** SN90 the wallet received between the first point and the last. */
export function received(points: Point[]): bigint {
  const sum = points.slice(1).reduce((sum, point, i) => sum + between(points[i], point), 0n);
  return sum > 0n ? sum : 0n;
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

const keysOf = (keys: StateKeys, coldkey: string, hotkeys: Iterable<string>) => [
  keys.wallet(coldkey),
  ...[...hotkeys].flatMap((hotkey) => [...keys.pool(hotkey), ...keys.part(hotkey, coldkey)]),
];

function position(keys: StateKeys, { at, daysAgo, read }: Day, hotkey: string, coldkey: string): Point {
  const all = pool(keys, read, hotkey);
  const [mine, epoch] = keys.part(hotkey, coldkey);
  // Shares written before the pool was last emptied are worth nothing.
  const current = all.epoch === 0n || integer(read(epoch)) === all.epoch;
  const wallet = read(keys.wallet(coldkey));
  const sent = wallet ? u8aToBigInt(hexToU8a(wallet).subarray(0, 4), { isLe: true }) : 0n;
  return { ...all, at, daysAgo, mine: current ? float(read(mine)) : 0n, sent };
}

/** The wallet's part of these pools now, all from one block. Any node knows it. */
export async function present(node: Archive, keys: StateKeys, coldkey: string, hotkeys: string[]): Promise<Map<string, Point>> {
  const day = await readDay(node.send.bind(node), keys, keysOf(keys, coldkey, hotkeys), 0);
  return new Map(hotkeys.map((hotkey) => [hotkey, position(keys, day, hotkey, coldkey)]));
}

/** Adds the present to what was read, so that a payment made on this visit counts too. */
export function goOn(rewards: Rewards, now: Map<string, Point>) {
  for (const [hotkey, points] of rewards.points) {
    const point = now.get(hotkey);
    if (point && point.at > points.at(-1)!.at) points.push(point);
  }
}

interface HistoryConfig {
  /** Blocks in a day. */
  day: number;
  genesis: string | null;
  sleep?: (ms: number) => Promise<void>;
}

/** A figure read from the chain, or an error. Never an estimate. */
export function history(archive: Archive, keys: StateKeys, config: HistoryConfig): History {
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

  async function height(): Promise<number> {
    const [genesis, newest] = await Promise.all([ask('chain_getBlockHash', [0]), ask('chain_getFinalizedHead', [])]);
    if (config.genesis && genesis !== config.genesis) throw new Error('the archive node is on another chain');
    return Number((await ask('chain_getHeader', [newest])).number);
  }

  const state = async (head: number, daysAgo: number, wanted: string[]): Promise<Day> =>
    readDay(ask, keys, wanted, daysAgo, await ask('chain_getBlockHash', [head - daysAgo * config.day]));

  return {
    async rewards(coldkey, known) {
      const head = await height();
      const list = keys.hotkeys(coldkey);
      const hotkeys = new Set(known);
      let days = new Map<number, Day>(); // by days ago

      /** Reads one day. False when it names a validator that was not asked about on the other days. */
      async function look(daysAgo: number): Promise<boolean> {
        const day = await state(head, daysAgo, [list, ...keysOf(keys, coldkey, hotkeys)]);
        days.set(daysAgo, day);
        const before = hotkeys.size;
        for (const hotkey of addresses(day.read(list))) hotkeys.add(hotkey);
        if (hotkeys.size > MOST_VALIDATORS) throw new Error('too many validators');
        return hotkeys.size === before;
      }

      const points = (hotkey: string) =>
        [...days.values()].sort((a, b) => b.daysAgo - a.daysAgo).map((day) => position(keys, day, hotkey, coldkey));

      /**
       * The middle of the newest time in which the wallet bought or sold and which is not clear yet. Rewards
       * leave its shares alone, so with the same shares at both ends the days in between would add nothing.
       */
      function nextDay(): number | null {
        if (days.size >= MOST_DAYS) return null;
        const middles = [...hotkeys].flatMap((hotkey) =>
          points(hotkey).flatMap((b, i, all) => (i && unclear(all[i - 1], b) ? [(all[i - 1].daysAgo + b.daysAgo) >> 1] : [])),
        );
        return middles.length ? Math.min(...middles) : null;
      }

      /** False when another validator came up: then begin again, and ask about it on every day. */
      async function lookAround(): Promise<boolean> {
        days = new Map();
        for (const daysAgo of ALWAYS) if (!(await look(daysAgo))) return false;
        for (let day = nextDay(); day !== null; day = nextDay()) {
          try {
            if (!(await look(day))) return false;
          } catch (error) {
            // What is not clear without the missing days counts as nothing (see `between` and `unused`).
            if (isTooFast(error)) return true;
            throw error;
          }
        }
        return true;
      }
      while (!(await lookAround()));

      const all = new Map([...hotkeys].map((hotkey) => [hotkey, points(hotkey)]));
      const of = new Map([...all].map(([hotkey, points]) => [hotkey, received(points)] as const).filter(([, sum]) => sum > 0n));
      const total = [...of.values()].reduce((sum, part) => sum + part, 0n);
      return { from: days.get(DAYS)!.at, to: days.get(0)!.at, days: days.size, total, of, points: all };
    },

    async growth(hotkeys) {
      const [head, wanted] = [await height(), hotkeys.flatMap(keys.pool)];
      const [month, week, now] = await Promise.all([DAYS, WEEK, 0].map((daysAgo) => state(head, daysAgo, wanted)));
      const since = (then: Read, hotkey: string) => growth(pool(keys, then, hotkey), pool(keys, now.read, hotkey));
      return {
        from: month.at,
        to: now.at,
        of: new Map(
          hotkeys.map((hotkey) => [hotkey, { week: since(week.read, hotkey), month: since(month.read, hotkey) }]),
        ),
      };
    },
  };
}
