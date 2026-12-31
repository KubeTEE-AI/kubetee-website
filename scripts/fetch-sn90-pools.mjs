// Collects the pools of SN90's validators, one reading a day, for the /stake page (src/stake/).
//
// All SN90 staked with a validator is one pool, cut into shares. What a share grew by is what stakers
// received. The page needs that for the past 30 days, and the public archive node refuses a visitor who
// reads much old state. So this job reads it once a day for all visitors.
//
// Output: src/data/sn90-pools.json. For each of the last 31 finished UTC days its last block, and for the
// running day the newest finalized one:
//
//   { date, block, hash, time, pools: { hotkey: [SN90, shares, epoch] } }
//
// The numbers are the chain's own, exact and as text: SN90 in units of 10^-9, shares as mantissa and
// exponent ("863e-21"), and the epoch, which changes when a pool is emptied or opened again.
//
// Which hotkeys: every validator (a hotkey with a permit) with SN90 in its pool, and any that was one before,
// for as long as SN90 is left in its pool. Nothing about stakers: no wallet, no part of a pool. A hotkey that
// is its own owner is a wallet too, so it is left out, and the page asks the archive node about it.
//
// Finished days are never read again; each run adds the missing ones and refreshes the running one.
//
//   node scripts/fetch-sn90-pools.mjs            # write src/data/sn90-pools.json
//   node scripts/fetch-sn90-pools.mjs --dry-run  # print, write nothing

import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
  archiveUrls, blake2_128, BLOCK_MS, DAY_MS, hexToSs58, readLe, rpcClient, ss58ToHex, subtensorItem, TIMESTAMP_NOW, u16Le,
} from './chain.mjs';

const NETUID = 90;
export const GENESIS = '0x2f0555cc76fc2840a25a6ea3b9637146806f1f44b090c175ffde2a7e5ab36c03';
const DAYS = 31;
const RPC_MIN_INTERVAL_MS = 1_500; // old state in a burst is refused
const MOST_HOURS = 6;

const SUBNET = u16Le(NETUID);
const account = (hotkey) => `${blake2_128(hotkey)}${hotkey}`;
const PERMITS = `${subtensorItem('ValidatorPermit')}${SUBNET}`;
const UIDS = Array.from({ length: 256 }, (_, uid) => `${subtensorItem('Keys')}${SUBNET}${u16Le(uid)}`);
const poolKeys = (hotkey) => [
  `${subtensorItem('TotalHotkeyAlpha')}${account(hotkey)}${SUBNET}`,
  `${subtensorItem('TotalHotkeySharesV2')}${account(hotkey)}${SUBNET}`,
  `${subtensorItem('AlphaSharePoolEpoch')}${account(hotkey)}${SUBNET}`,
  `${subtensorItem('Owner')}${account(hotkey)}`,
];

/** Bytes of exactly this length. Another length is another format, which must not be guessed at. */
function bytes(hex, length) {
  const raw = Buffer.from(hex.slice(2), 'hex');
  if (raw.length !== length) throw new Error(`unexpected state: ${hex}`);
  return raw;
}
const integer = (hex) => (hex ? readLe(bytes(hex, 8), 0, 8) : 0n);
function shares(hex) {
  if (!hex) return '0e0';
  const raw = bytes(hex, 24);
  return `${readLe(raw, 0, 16)}e${raw.readBigInt64LE(16)}`;
}
/** A list of yes and no, one for each number on the subnet. */
function permits(hex) {
  if (!hex) throw new Error('unexpected state: no permits');
  const raw = Buffer.from(hex.slice(2), 'hex');
  const start = raw[0] % 4 ? 2 : 1; // the length in front takes two bytes from 64 on
  if (raw.length - start !== (start === 1 ? raw[0] : raw.readUInt16LE()) >> 2) throw new Error(`unexpected state: ${hex}`);
  return [...raw.subarray(start)].map(Boolean);
}

const midnightAfter = (date) => Date.parse(`${date}T00:00:00Z`) + DAY_MS;

/**
 * The file of today, from the one of before (or null). `guesses`: blocks near the end of a day, by date.
 * They only save questions: whether a block is the last of its day is read from the chain.
 */
export async function refresh(previous, rpc, guesses = new Map()) {
  const hashes = new Map();
  async function hashOf(number) {
    if (!hashes.has(number)) hashes.set(number, await rpc('chain_getBlockHash', [number]));
    if (!hashes.get(number)) throw new Error(`no hash for block ${number}`);
    return hashes.get(number);
  }

  /** The state after one block: its time, who is a validator, and the pools of these hotkeys. */
  async function read(number, hotkeys) {
    const hash = await hashOf(number);
    const keys = [TIMESTAMP_NOW, PERMITS, ...UIDS, ...[...hotkeys].flatMap(poolKeys)];
    const [{ changes }] = await rpc('state_queryStorageAt', [keys, hash]);
    const found = new Map(changes);
    const allowed = permits(found.get(PERMITS));
    const pools = {};
    for (const hotkey of hotkeys) {
      const [alpha, parts, epoch, owner] = poolKeys(hotkey).map((key) => found.get(key));
      if (integer(alpha) && owner !== `0x${hotkey}`) pools[hexToSs58(hotkey)] = [`${integer(alpha)}`, shares(parts), `${integer(epoch)}`];
    }
    return {
      number,
      hash,
      time: Number(integer(found.get(TIMESTAMP_NOW))),
      validators: UIDS.flatMap((key, uid) => (allowed[uid] ? [bytes(found.get(key), 32).toString('hex')] : [])),
      pools,
    };
  }

  const head = await rpc('chain_getFinalizedHead');
  const newest = parseInt((await rpc('chain_getHeader', [head])).number, 16);
  hashes.set(newest, head);
  const now = await read(newest, []);
  const today = Math.floor(now.time / DAY_MS);
  const dates = Array.from({ length: DAYS }, (_, i) => new Date((today - DAYS + i) * DAY_MS).toISOString().slice(0, 10));
  const stored = new Map((previous?.days ?? []).filter(({ partial }) => !partial).map((day) => [day.date, day]));

  // Where each missing day may end, counted back from the next one. All hashes are one question.
  let end = newest - Math.floor((now.time - today * DAY_MS) / BLOCK_MS) - 1;
  const near = new Map();
  for (const date of dates.toReversed()) {
    end = stored.get(date)?.block ?? guesses.get(date) ?? end;
    if (!stored.has(date)) near.set(date, end);
    end -= DAY_MS / BLOCK_MS;
  }
  const numbers = [0, ...near.values()];
  (await rpc('chain_getBlockHash', [numbers])).forEach((hash, i) => hashes.set(numbers[i], hash));
  if (hashes.get(0) !== GENESIS) throw new Error('the node is on another chain');

  const known = new Set(now.validators);
  for (const { pools } of previous?.days ?? []) for (const hotkey of Object.keys(pools)) known.add(ss58ToHex(hotkey));

  /** The state after the last block before `midnight`. A chain that stood still makes the way longer. */
  async function lastBefore(midnight, number) {
    let [before, after] = [null, newest];
    for (let tries = 1; ; tries++) {
      const state = await read(number, known);
      if (state.time < midnight) before = state;
      else after = number;
      if (before && (after - before.number === 1 || midnight - before.time <= BLOCK_MS)) return before;
      const low = before?.number ?? 0;
      const step = Math.round((midnight - BLOCK_MS - state.time) / BLOCK_MS);
      number = Math.min(after - 1, Math.max(low + 1, tries > 4 ? (low + after) >> 1 : number + step));
    }
  }

  const row = (date, { number, hash, time, pools }) => ({
    date,
    block: number,
    hash,
    time: new Date(time).toISOString(),
    pools: Object.fromEntries(Object.entries(pools).sort(([a], [b]) => (a < b ? -1 : 1))),
  });
  const days = [];
  for (const date of dates) {
    if (stored.has(date)) {
      days.push(stored.get(date));
      continue;
    }
    const last = await lastBefore(midnightAfter(date), near.get(date));
    const others = last.validators.filter((hotkey) => !known.has(hotkey));
    if (others.length) Object.assign(last.pools, (await read(last.number, others)).pools);
    for (const hotkey of others) known.add(hotkey);
    days.push(row(date, last));
  }
  days.push({ ...row(new Date(now.time).toISOString().slice(0, 10), await read(newest, known)), partial: true });

  days.forEach((day, i) => {
    if (i && day.block < days[i - 1].block) throw new Error(`${day.date}: the block went backwards`);
    if (!Object.keys(day.pools).length) throw new Error(`${day.date}: no pool`);
  });
  return { netuid: NETUID, genesis: GENESIS, days };
}

/** An archive node that stands still gives no error, and the file would get old without anybody knowing. */
export function checkAge({ days }, now = Date.now()) {
  const hours = (now - Date.parse(days.at(-1).time)) / 3_600_000;
  if (hours > MOST_HOURS) throw new Error(`the newest block of the archive node is ${Math.floor(hours)} hours old`);
}

/** One line for each day. */
export const asText = ({ days, ...about }) =>
  `${JSON.stringify(about).slice(0, -1)}${Object.keys(about).length ? ',' : ''}"days":[\n${days.map((day) => JSON.stringify(day)).join(',\n')}\n]}\n`;

async function main() {
  const file = (name) => fileURLToPath(new URL(`../src/data/${name}`, import.meta.url));
  const load = (name) => (existsSync(file(name)) ? JSON.parse(readFileSync(file(name), 'utf8')) : null);
  const previous = load('sn90-pools.json');
  // The gamma job has just looked for the same blocks.
  const guesses = new Map((load('gamma.json')?.days ?? []).filter(({ partial }) => !partial).map(({ date, block }) => [date, block]));

  let questions = 0;
  const ask = rpcClient('fetch-sn90-pools', archiveUrls(), RPC_MIN_INTERVAL_MS);
  const next = await refresh(previous, (...question) => (questions++, ask(...question)), guesses);
  checkAge(next);
  const text = asText(next);
  const last = next.days.at(-1);
  console.log(
    `fetch-sn90-pools: ${next.days.length} days to block ${last.block}, ${Object.keys(last.pools).length} pools, `
      + `${text.length} bytes, ${questions} questions`,
  );
  if (process.argv.includes('--dry-run')) return;
  writeFileSync(file('sn90-pools.json'), text);
}
if (process.argv[1] === fileURLToPath(import.meta.url)) await main();
