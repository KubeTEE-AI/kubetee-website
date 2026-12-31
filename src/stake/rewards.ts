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

/** One pool at one block, and the wallet's part of it. */
export interface Point {
  /** SN90 in the pool. */
  alpha: bigint;
  /** All shares, and those of the wallet. */
  shares: bigint;
  mine: bigint;
  /** Changes when the pool is emptied or opened again: a share of before is not a share of after. */
  epoch: bigint;
}

/** The chain keeps shares as mantissa x 10^exponent. Here they are whole numbers of 10^-30. */
export function scaled(mantissa: bigint, exponent: number): bigint {
  const digits = exponent + SCALE;
  return digits >= 0 ? mantissa * 10n ** BigInt(digits) : mantissa / 10n ** BigInt(-digits);
}

const samePool = (a: Point, b: Point) => a.alpha > 0n && a.shares > 0n && b.shares > 0n && a.epoch === b.epoch;

/**
 * SN90 the wallet received between the first point and the last. Between two points only the shares it
 * held at both count (for a loss, the larger number), so a purchase or a sale never makes the sum too high.
 */
export function received(points: Point[]): bigint {
  let sum = 0n;
  for (let i = 1; i < points.length; i++) {
    const [a, b] = [points[i - 1], points[i]];
    if (!samePool(a, b)) continue;
    const growth = b.alpha * a.shares - a.alpha * b.shares;
    const held = (growth > 0n) === (a.mine < b.mine) ? a.mine : b.mine;
    sum += (held * growth) / (a.shares * b.shares);
  }
  return sum > 0n ? sum : 0n;
}

/** What one share grew by, in hundredths of a percent, rounded down. Null when the pool did not exist at both points. */
export function growth(a: Point, b: Point): bigint | null {
  if (!samePool(a, b)) return null;
  return (b.alpha * a.shares * 10_000n) / (b.shares * a.alpha) - 10_000n;
}

/** A node that keeps old state, asked over its JSON-RPC (a WsProvider). */
export interface Archive {
  send(method: string, params: unknown[]): Promise<any>;
}

/** Storage keys of the subnet, in hex. */
export interface StateKeys {
  now: string;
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

interface HistoryConfig {
  /** Blocks in a day. */
  day: number;
  genesis: string | null;
  sleep?: (ms: number) => Promise<void>;
}

interface Day {
  at: Date;
  read: Read;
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

  async function state(head: number, daysAgo: number, wanted: string[]): Promise<Day> {
    const hash = await ask('chain_getBlockHash', [head - daysAgo * config.day]);
    const [{ changes }] = await ask('state_queryStorageAt', [[keys.now, ...wanted], hash]);
    const found = new Map<string, string | null>(changes);
    const read: Read = (key) => found.get(key) ?? null;
    const time = read(keys.now);
    if (!time) throw new Error('no state for this block');
    return { at: new Date(Number(integer(time))), read };
  }

  function pool(read: Read, hotkey: string): Point {
    const [alpha, shares, epoch] = keys.pool(hotkey);
    return { alpha: integer(read(alpha)), shares: float(read(shares)), mine: 0n, epoch: integer(read(epoch)) };
  }

  function position(read: Read, hotkey: string, coldkey: string): Point {
    const all = pool(read, hotkey);
    const [mine, epoch] = keys.part(hotkey, coldkey);
    // Shares written before the pool was last emptied are worth nothing.
    const current = all.epoch === 0n || integer(read(epoch)) === all.epoch;
    return { ...all, mine: current ? float(read(mine)) : 0n };
  }

  return {
    async rewards(coldkey, known) {
      const head = await height();
      const list = keys.hotkeys(coldkey);
      const hotkeys = new Set(known);
      let days = new Map<number, Day>(); // by days ago

      /** Reads one day. False when it names a validator that was not asked about on the other days. */
      async function look(daysAgo: number): Promise<boolean> {
        const wanted = [...hotkeys].flatMap((hotkey) => [...keys.pool(hotkey), ...keys.part(hotkey, coldkey)]);
        const day = await state(head, daysAgo, [list, ...wanted]);
        days.set(daysAgo, day);
        const before = hotkeys.size;
        for (const hotkey of addresses(day.read(list))) hotkeys.add(hotkey);
        if (hotkeys.size > MOST_VALIDATORS) throw new Error('too many validators');
        return hotkeys.size === before;
      }

      const at = (daysAgo: number, hotkey: string) => position(days.get(daysAgo)!.read, hotkey, coldkey);
      const read = () => [...days.keys()].sort((a, b) => b - a);

      /**
       * The middle of the longest time in which the wallet bought or sold. Rewards leave its shares alone,
       * so with the same shares at both ends the days in between would add nothing.
       */
      function nextDay(): number | null {
        const order = read();
        const gaps = order.slice(1).flatMap((to, i) => {
          const from = order[i];
          const changed = [...hotkeys].some((hotkey) => {
            const [a, b] = [at(from, hotkey), at(to, hotkey)];
            return a.mine !== b.mine || a.epoch !== b.epoch;
          });
          return changed && from - to > 1 ? [{ from, to }] : [];
        });
        if (!gaps.length || order.length >= MOST_DAYS) return null;
        const { from, to } = gaps.reduce((a, b) => (b.from - b.to > a.from - a.to ? b : a));
        return (from + to) >> 1;
      }

      /** False when another validator came up: then begin again, and ask about it on every day. */
      async function lookAround(): Promise<boolean> {
        days = new Map();
        for (const daysAgo of ALWAYS) if (!(await look(daysAgo))) return false;
        for (let day = nextDay(); day !== null; day = nextDay()) {
          try {
            if (!(await look(day))) return false;
          } catch (error) {
            // Fewer days make the sum lower, never higher.
            if (isTooFast(error)) return true;
            throw error;
          }
        }
        return true;
      }
      while (!(await lookAround()));

      const order = read();
      const of = new Map<string, bigint>();
      for (const hotkey of hotkeys) {
        const sum = received(order.map((daysAgo) => at(daysAgo, hotkey)));
        if (sum > 0n) of.set(hotkey, sum);
      }
      const total = [...of.values()].reduce((sum, part) => sum + part, 0n);
      return { from: days.get(DAYS)!.at, to: days.get(0)!.at, days: order.length, total, of };
    },

    async growth(hotkeys) {
      const [head, wanted] = [await height(), hotkeys.flatMap(keys.pool)];
      const [month, week, now] = await Promise.all([DAYS, WEEK, 0].map((daysAgo) => state(head, daysAgo, wanted)));
      const since = (then: Read, hotkey: string) => growth(pool(then, hotkey), pool(now.read, hotkey));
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
