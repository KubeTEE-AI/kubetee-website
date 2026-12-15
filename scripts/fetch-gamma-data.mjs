// Collects gamma minted and spent on SN90 for the /dashboard page.
//
// Gamma is Bittensor's prepaid service credit: a customer burns SN90 alpha
// (or pays TAO that buys and burns it) to mint gamma, one per US dollar, and
// spends it at a service. KubeTEE's service is the SN90 owner hotkey below.
//
// Sources
//   1. Chain state, no key needed (public finney archive RPC over HTTPS):
//        SubtensorModule.GammaSpent(90, service, hotkey)  -> gamma spent
//        SubtensorModule.GammaDeposits(90, hotkey)        -> gamma held in deposits
//        SubtensorModule.GammaBalances(90, coldkey)       -> gamma held at no hotkey
//      minted = spent + deposits + balances (a spend burns the gamma; nothing
//      else removes it short of the subnet being dissolved).
//      One snapshot per UTC day, read at the last block of that day, plus one
//      at the finalized head for the running day.
//   2. Taostats REST API (TAOSTATS_API_KEY), optional enrichment: SN90 alpha
//      burned and TAO paid per day, which exist only in events. If the key is
//      missing or the call fails, the chain figures are still written and the
//      burn figures already stored are kept.
//
// Output: src/data/gamma.json, committed so the static build needs no API.
// Finished days are never recomputed; each run adds the missing days and
// refreshes the running one.
//
//   node scripts/fetch-gamma-data.mjs            # write src/data/gamma.json
//   node scripts/fetch-gamma-data.mjs --dry-run  # print, write nothing

import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const OUT = join(__dirname, '..', 'src', 'data', 'gamma.json');
const DRY_RUN = process.argv.includes('--dry-run');

const NETUID = 90;
// KubeTEE's gamma service: the SN90 owner hotkey, published in
// https://llm.kubetee.ai/gamma/services.json
const SERVICE_HOTKEY = '5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE';
const SERVICE_URL = 'https://llm.kubetee.ai/gamma/services.json';
// UTC day of the first gamma mint on SN90, and a block before it (2026-12-03
// 07:48 UTC, no gamma state yet) that bounds the block search from below.
const START_DAY = '2026-12-03';
const FLOOR_BLOCK = 9_640_000;

const RPC_URLS = (process.env.GAMMA_RPC_URL ?? 'https://archive.chain.opentensor.ai')
  .split(',')
  .map((s) => s.trim())
  .filter(Boolean);
const TAOSTATS_API = 'https://api.taostats.io';
const TAOSTATS_KEY = process.env.TAOSTATS_API_KEY;

const REQUEST_TIMEOUT_MS = 30_000;
const MAX_ATTEMPTS = 6;
const BACKOFF_BASE_MS = 5_000;       // 5s, 10s, 20s, 40s, 80s
const RPC_MIN_INTERVAL_MS = 250;     // the public endpoint answers 429 to bursts
const BLOCK_MS = 12_000;             // finney block time
const DAY_MS = 86_400_000;
const UNIT = 1_000_000_000n; // gamma, alpha and TAO all use 10^9 base units

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fail = (msg) => {
  console.error(`fetch-gamma-data: ${msg}`);
  process.exit(1);
};

// --- twox128 (two xxHash64 rounds), for storage key prefixes ---
const M = (1n << 64n) - 1n;
const P1 = 11400714785074694791n;
const P2 = 14029467366897019727n;
const P3 = 1609587929392839161n;
const P4 = 9650029242287828579n;
const P5 = 2870177450012600261n;
const rotl = (x, r) => ((x << r) | (x >> (64n - r))) & M;
const readLe = (b, i, n) => {
  let v = 0n;
  for (let k = n - 1; k >= 0; k--) v = (v << 8n) | BigInt(b[i + k]);
  return v;
};
const xxRound = (acc, input) => (rotl((acc + input * P2) & M, 31n) * P1) & M;
const xxMerge = (h, v) => (((h ^ xxRound(0n, v)) * P1) + P4) & M;
function xxh64(b, seed) {
  const n = b.length;
  let i = 0;
  let h;
  if (n >= 32) {
    let v1 = (seed + P1 + P2) & M;
    let v2 = (seed + P2) & M;
    let v3 = seed;
    let v4 = (seed - P1) & M;
    for (; i <= n - 32; i += 32) {
      v1 = xxRound(v1, readLe(b, i, 8));
      v2 = xxRound(v2, readLe(b, i + 8, 8));
      v3 = xxRound(v3, readLe(b, i + 16, 8));
      v4 = xxRound(v4, readLe(b, i + 24, 8));
    }
    h = (rotl(v1, 1n) + rotl(v2, 7n) + rotl(v3, 12n) + rotl(v4, 18n)) & M;
    h = xxMerge(xxMerge(xxMerge(xxMerge(h, v1), v2), v3), v4);
  } else {
    h = (seed + P5) & M;
  }
  h = (h + BigInt(n)) & M;
  for (; i <= n - 8; i += 8) {
    h = ((rotl(h ^ xxRound(0n, readLe(b, i, 8)), 27n) * P1) + P4) & M;
  }
  if (i <= n - 4) {
    h = ((rotl(h ^ ((readLe(b, i, 4) * P1) & M), 23n) * P2) + P3) & M;
    i += 4;
  }
  for (; i < n; i++) h = (rotl(h ^ ((BigInt(b[i]) * P5) & M), 11n) * P1) & M;
  h ^= h >> 33n;
  h = (h * P2) & M;
  h ^= h >> 29n;
  h = (h * P3) & M;
  h ^= h >> 32n;
  return h;
}
const hexLe64 = (v) => {
  let s = '';
  for (let k = 0n; k < 8n; k++) s += Number((v >> (8n * k)) & 255n).toString(16).padStart(2, '0');
  return s;
};
const twox128 = (text) => {
  const b = new TextEncoder().encode(text);
  return hexLe64(xxh64(b, 0n)) + hexLe64(xxh64(b, 1n));
};
// Known answer: the System.Number storage key every Substrate chain shares.
if (twox128('System') + twox128('Number')
  !== '26aa394eea5630e07c48ae0c9558cef702a5c1b19ab7a04f536c519aca4983ac') {
  fail('twox128 self-check failed');
}

// --- SS58 (prefix 42) ---
const B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
function ss58ToHex(address) {
  let n = 0n;
  for (const c of address) {
    const d = B58.indexOf(c);
    if (d < 0) fail(`bad SS58 address ${address}`);
    n = n * 58n + BigInt(d);
  }
  const raw = Buffer.from(n.toString(16).padStart(70, '0'), 'hex'); // 1 + 32 + 2
  const sum = createHash('blake2b512')
    .update(Buffer.concat([Buffer.from('SS58PRE'), raw.subarray(0, 33)]))
    .digest();
  if (raw.length !== 35 || raw[33] !== sum[0] || raw[34] !== sum[1]) {
    fail(`bad SS58 checksum ${address}`);
  }
  return raw.subarray(1, 33).toString('hex');
}
const SERVICE_HEX = ss58ToHex(SERVICE_HOTKEY);

// --- JSON-RPC with retry and endpoint fallback ---
let rpcId = 0;
let lastRpcAt = 0;
async function rpcOnce(url, method, params) {
  const wait = lastRpcAt + RPC_MIN_INTERVAL_MS - Date.now();
  if (wait > 0) await sleep(wait);
  lastRpcAt = Date.now();
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ jsonrpc: '2.0', id: ++rpcId, method, params }),
    signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
  });
  if (!res.ok) throw new Error(`${method} -> HTTP ${res.status}`);
  const json = await res.json();
  if (json.error) throw new Error(`${method} -> ${JSON.stringify(json.error)}`);
  return json.result;
}
async function rpc(method, params = []) {
  let lastErr;
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    for (const url of RPC_URLS) {
      try {
        return await rpcOnce(url, method, params);
      } catch (err) {
        lastErr = err;
      }
    }
    if (attempt < MAX_ATTEMPTS) {
      const delay = BACKOFF_BASE_MS * 2 ** (attempt - 1);
      console.warn(`fetch-gamma-data: ${lastErr.message}; retry in ${delay / 1000}s`);
      await sleep(delay);
    }
  }
  throw lastErr;
}

// --- Chain reads ---
const PALLET = twox128('SubtensorModule');
const NETUID_KEY = Buffer.from([NETUID & 255, NETUID >> 8]).toString('hex'); // u16 LE, Identity hasher
const itemPrefix = (item) => `0x${PALLET}${twox128(item)}${NETUID_KEY}`;
const TIMESTAMP_NOW = `0x${twox128('Timestamp')}${twox128('Now')}`;

const u64At = (hex, byteOffset = 0) => {
  const start = 2 + byteOffset * 2;
  if (hex.length < start + 16) fail(`storage value too short: ${hex}`);
  return readLe(Buffer.from(hex.slice(start, start + 16), 'hex'), 0, 8);
};

const blockHashCache = new Map();
async function blockHash(number) {
  if (!blockHashCache.has(number)) {
    const hash = await rpc('chain_getBlockHash', [number]);
    if (!hash) fail(`no hash for block ${number}`);
    blockHashCache.set(number, hash);
  }
  return blockHashCache.get(number);
}
const blockTimeCache = new Map();
async function blockTime(number) {
  if (!blockTimeCache.has(number)) {
    const raw = await rpc('state_getStorage', [TIMESTAMP_NOW, await blockHash(number)]);
    if (!raw) fail(`no timestamp at block ${number}`);
    blockTimeCache.set(number, Number(u64At(raw)));
  }
  return blockTimeCache.get(number);
}

// Every (key, value) under a prefix at one block.
async function entries(prefix, hash) {
  const keys = [];
  let startKey = null;
  for (;;) {
    const page = await rpc('state_getKeysPaged', [prefix, 500, startKey, hash]);
    keys.push(...page);
    if (page.length < 500) break;
    startKey = page.at(-1);
  }
  const out = [];
  for (let i = 0; i < keys.length; i += 200) {
    const batch = keys.slice(i, i + 200);
    const res = await rpc('state_queryStorageAt', [batch, hash]);
    for (const [key, value] of res[0].changes) if (value) out.push([key, value]);
  }
  return out;
}

const toGamma = (units) => Number(units / UNIT) + Number(units % UNIT) / 1e9;

async function snapshot(number) {
  const hash = await blockHash(number);
  // GammaSpent key: prefix ++ blake2_128(service) ++ service ++ blake2_128(hotkey) ++ hotkey
  const prefixLen = itemPrefix('GammaSpent').length;
  let spent = 0n;
  let spentAtService = 0n;
  const spenders = new Set();
  for (const [key, value] of await entries(itemPrefix('GammaSpent'), hash)) {
    const amount = u64At(value);
    spent += amount;
    if (key.slice(prefixLen + 32, prefixLen + 96) === SERVICE_HEX) spentAtService += amount;
    if (amount > 0n) spenders.add(key.slice(-64));
  }
  // GammaDeposit value: coldkey (32 bytes) ++ balance (u64) ++ daily cap (Option)
  let deposited = 0n;
  let deposits = 0;
  for (const [, value] of await entries(itemPrefix('GammaDeposits'), hash)) {
    deposited += u64At(value, 32);
    deposits += 1;
  }
  let loose = 0n;
  for (const [, value] of await entries(itemPrefix('GammaBalances'), hash)) loose += u64At(value);
  return {
    block: number,
    ts: new Date(await blockTime(number)).toISOString(),
    minted: toGamma(spent + deposited + loose),
    spent: toGamma(spent),
    spentAtService: toGamma(spentAtService),
    outstanding: toGamma(deposited + loose),
    deposits,
    spenders: spenders.size,
  };
}

// Last block whose timestamp is before `t` (ms), searched in [lo, hi].
// Blocks are 12 s apart, so interpolating from the bracket's timestamps lands
// on or next to the answer in two or three reads.
async function lastBlockBefore(t, lo, hi) {
  if ((await blockTime(lo)) >= t) fail(`block ${lo} is not before ${new Date(t).toISOString()}`);
  if ((await blockTime(hi)) < t) return hi;
  while (hi - lo > 1) {
    const guess = hi - Math.ceil(((await blockTime(hi)) - t) / BLOCK_MS) - 1;
    const mid = Math.min(hi - 1, Math.max(lo + 1, guess));
    if ((await blockTime(mid)) < t) {
      lo = mid;
      // Usually the very next block is the first one of the new day.
      if (hi - lo > 1 && (await blockTime(lo + 1)) >= t) hi = lo + 1;
    } else {
      hi = mid;
    }
  }
  return lo;
}

// --- Taostats enrichment (optional) ---
async function taostats(path) {
  let lastErr;
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    try {
      const res = await fetch(`${TAOSTATS_API}${path}`, {
        headers: { Accept: 'application/json', Authorization: TAOSTATS_KEY },
        signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
      });
      if (res.ok) return await res.json();
      lastErr = new Error(`GET ${path} -> ${res.status}`);
      if (res.status < 500 && res.status !== 429) throw lastErr;
    } catch (err) {
      lastErr = err;
      if (err.message?.includes('-> 4') && !err.message.endsWith('429')) throw err;
    }
    if (attempt < MAX_ATTEMPTS) await sleep(BACKOFF_BASE_MS * 2 ** (attempt - 1));
  }
  throw lastErr;
}

const fromRao = (v) => (v == null ? null : Number(v) / 1e9);

// Per-UTC-day alpha burned and TAO paid for SN90 gamma mints.
async function fetchBurnByDay() {
  const byDay = new Map();
  let page = 1;
  for (let guard = 0; guard < 40; guard++) {
    const json = await taostats(`/v1/gamma/subnets/history?netuid=${NETUID}&limit=200&page=${page}`);
    for (const row of json.data ?? []) {
      if (Number(row.netuid) !== NETUID || !row.timestamp) continue;
      byDay.set(String(row.timestamp).slice(0, 10), {
        alphaBurned: fromRao(row.alpha_burned_for_gamma),
        taoPaid: fromRao(row.tao_spent_on_gamma),
        mints: row.mint_count != null ? Number(row.mint_count) : null,
        spends: row.spend_count != null ? Number(row.spend_count) : null,
      });
    }
    const next = json.pagination?.next_page;
    if (!next || next === page) break;
    page = next;
  }
  return byDay;
}

async function fetchBurnTotals() {
  const json = await taostats(`/v1/gamma/subnets?netuid=${NETUID}`);
  const row = (json.data ?? []).find((r) => Number(r.netuid) === NETUID);
  if (!row) throw new Error('no SN90 row in /v1/gamma/subnets');
  return {
    alphaBurned: fromRao(row.alpha_burned_for_gamma),
    taoPaid: fromRao(row.tao_spent_on_gamma),
    mints: row.mint_count != null ? Number(row.mint_count) : null,
    spends: row.spend_count != null ? Number(row.spend_count) : null,
    gammaMinted: row.gamma_minted != null ? Number(row.gamma_minted) : null,
    gammaSpent: row.gamma_spent != null ? Number(row.gamma_spent) : null,
  };
}

// Taostats reports gamma either whole or in 10^9 base units depending on the
// route; accept either when comparing against the chain read.
const sameGamma = (theirs, ours) =>
  theirs != null
  && (Math.abs(theirs - ours) < 1e-5 || Math.abs(theirs / 1e9 - ours) < 1e-5);

// --- Main ---
const previous = existsSync(OUT) ? JSON.parse(readFileSync(OUT, 'utf8')) : null;
const prevDays = new Map((previous?.days ?? []).map((d) => [d.date, d]));

const headHash = await rpc('chain_getFinalizedHead');
const headNumber = parseInt((await rpc('chain_getHeader', [headHash])).number, 16);
blockHashCache.set(headNumber, headHash);
const headTime = await blockTime(headNumber);
const today = new Date(headTime).toISOString().slice(0, 10);

const round9 = (v) => Math.round(v * 1e9) / 1e9;
const days = [];
let lo = FLOOR_BLOCK;
for (let t = Date.parse(`${START_DAY}T00:00:00Z`); ; t += DAY_MS) {
  const date = new Date(t).toISOString().slice(0, 10);
  const stored = prevDays.get(date);
  let snap;
  if (date === today) {
    snap = { ...(await snapshot(headNumber)), partial: true };
  } else if (stored && !stored.partial && Number.isInteger(stored.block)) {
    snap = {
      block: stored.block,
      ts: stored.ts,
      minted: stored.minted,
      spent: stored.spent,
      spentAtService: stored.spentAtService,
      outstanding: stored.outstanding,
      deposits: stored.deposits,
      spenders: stored.spenders,
    };
  } else {
    snap = await snapshot(await lastBlockBefore(t + DAY_MS, lo, headNumber));
    console.log(`day ${date}: block ${snap.block} minted=${snap.minted} spent=${snap.spent}`);
  }
  lo = snap.block;
  const prev = days.at(-1);
  days.push({
    date,
    ...snap,
    mintedDay: round9(snap.minted - (prev?.minted ?? 0)),
    spentDay: round9(snap.spent - (prev?.spent ?? 0)),
    alphaBurned: stored?.alphaBurned ?? null,
    taoPaid: stored?.taoPaid ?? null,
    mints: stored?.mints ?? null,
    spends: stored?.spends ?? null,
  });
  if (date === today) break;
}

// Burn figures: Taostats when it answers, otherwise what is already stored.
let burnTotals = previous?.totals
  ? {
      alphaBurned: previous.totals.alphaBurned ?? null,
      taoPaid: previous.totals.taoPaid ?? null,
      mints: previous.totals.mints ?? null,
      spends: previous.totals.spends ?? null,
    }
  : { alphaBurned: null, taoPaid: null, mints: null, spends: null };
let burnSource = previous?.burnSource ?? null;
if (!TAOSTATS_KEY) {
  console.warn('fetch-gamma-data: TAOSTATS_API_KEY not set; alpha burned and TAO paid not refreshed');
} else {
  try {
    const [byDay, totals] = [await fetchBurnByDay(), await fetchBurnTotals()];
    for (const day of days) {
      const row = byDay.get(day.date);
      // A day Taostats has no row for had no gamma activity.
      Object.assign(day, row ?? { alphaBurned: 0, taoPaid: 0, mints: 0, spends: 0 });
    }
    burnTotals = {
      alphaBurned: totals.alphaBurned,
      taoPaid: totals.taoPaid,
      mints: totals.mints,
      spends: totals.spends,
    };
    burnSource = { name: 'Taostats', fetchedAt: new Date().toISOString() };
    const head = days.at(-1);
    const agree = sameGamma(totals.gammaMinted, head.minted) && sameGamma(totals.gammaSpent, head.spent);
    console.log(
      `taostats cross-check: minted=${totals.gammaMinted} spent=${totals.gammaSpent} `
        + `chain minted=${head.minted} spent=${head.spent} -> ${agree ? 'match' : 'DIFFER (indexer lag?)'}`,
    );
  } catch (err) {
    console.warn(`fetch-gamma-data: Taostats enrichment failed (${err.message}); keeping stored burn figures`);
  }
}

// --- Validation (nothing is written unless all pass) ---
for (let i = 0; i < days.length; i++) {
  const d = days[i];
  for (const k of ['minted', 'spent', 'outstanding']) {
    if (!Number.isFinite(d[k]) || d[k] < 0) fail(`${d.date}: ${k} is ${d[k]}`);
  }
  if (i > 0 && (d.minted < days[i - 1].minted || d.spent < days[i - 1].spent || d.block < days[i - 1].block)) {
    fail(`${d.date}: cumulative figures or block went backwards`);
  }
}
const last = days.at(-1);
if (previous?.totals && (last.minted < previous.totals.minted || last.spent < previous.totals.spent)) {
  fail('totals are below the stored ones; not writing');
}

const payload = {
  generatedAt: new Date().toISOString(),
  netuid: NETUID,
  service: { hotkey: SERVICE_HOTKEY, url: SERVICE_URL },
  source: {
    chain: 'SubtensorModule.GammaSpent, GammaDeposits and GammaBalances at each block listed',
    burn: 'Taostats /v1/gamma/subnets and /v1/gamma/subnets/history',
  },
  burnSource,
  head: { block: last.block, ts: last.ts },
  totals: {
    minted: last.minted,
    spent: last.spent,
    spentAtService: last.spentAtService,
    outstanding: last.outstanding,
    deposits: last.deposits,
    spenders: last.spenders,
    ...burnTotals,
  },
  days,
};

if (DRY_RUN) {
  console.log(JSON.stringify({ head: payload.head, totals: payload.totals, days: days.length }, null, 2));
  process.exit(0);
}
mkdirSync(dirname(OUT), { recursive: true });
writeFileSync(OUT, `${JSON.stringify(payload, null, 2)}\n`);
console.log(
  `fetch-gamma-data: block ${last.block}, minted ${last.minted}, spent ${last.spent}, `
    + `outstanding ${last.outstanding}, ${days.length} days -> ${OUT}`,
);
