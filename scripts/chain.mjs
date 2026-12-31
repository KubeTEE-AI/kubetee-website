// What the daily jobs need to read the state of the Bittensor chain over JSON-RPC, without a package:
// those jobs can write to this repository, so they run no code from outside it.
import { createHash } from 'node:crypto';

const REQUEST_TIMEOUT_MS = 30_000;
const MAX_ATTEMPTS = 6;
const BACKOFF_BASE_MS = 5_000;       // 5s, 10s, 20s, 40s, 80s
export const BLOCK_MS = 12_000;      // finney block time
export const DAY_MS = 86_400_000;

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const M = (1n << 64n) - 1n;
export const readLe = (b, i, n) => {
  let v = 0n;
  for (let k = n - 1; k >= 0; k--) v = (v << 8n) | BigInt(b[i + k]);
  return v;
};
const hexLe64 = (v) => {
  let s = '';
  for (let k = 0n; k < 8n; k++) s += Number((v >> (8n * k)) & 255n).toString(16).padStart(2, '0');
  return s;
};

// --- twox128 (two xxHash64 rounds), for storage key prefixes ---
const P1 = 11400714785074694791n;
const P2 = 14029467366897019727n;
const P3 = 1609587929392839161n;
const P4 = 9650029242287828579n;
const P5 = 2870177450012600261n;
const rotl = (x, r) => ((x << r) | (x >> (64n - r))) & M;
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
export const twox128 = (text) => {
  const b = new TextEncoder().encode(text);
  return hexLe64(xxh64(b, 0n)) + hexLe64(xxh64(b, 1n));
};
// Known answer: the System.Number storage key every Substrate chain shares.
if (twox128('System') + twox128('Number')
  !== '26aa394eea5630e07c48ae0c9558cef702a5c1b19ab7a04f536c519aca4983ac') {
  throw new Error('twox128 self-check failed');
}

// --- blake2_128 of an account, for storage keys. Node has only the 512-bit form, which is another hash. ---
const IV = [
  0x6a09e667f3bcc908n, 0xbb67ae8584caa73bn, 0x3c6ef372fe94f82bn, 0xa54ff53a5f1d36f1n,
  0x510e527fade682d1n, 0x9b05688c2b3e6c1fn, 0x1f83d9abfb41bd6bn, 0x5be0cd19137e2179n,
];
const SIGMA = [
  '0123456789abcdef', 'ea489fd61c02b753', 'b8c052fdae367194', '7931dcbe265a40f8', '905724afe1bc683d',
  '2c6a0b834d75fe19', 'c51fed4a0763928b', 'db7ec13950f4862a', '6fe9b308c2d714a5', 'a2847615fb9e3cd0',
].map((row) => [...row].map((digit) => parseInt(digit, 16)));
const rotr = (x, r) => (x >> r) | ((x << (64n - r)) & M);
/** Of 32 bytes in hex, the size of every account. */
export function blake2_128(hex) {
  const input = Buffer.from(hex, 'hex');
  if (input.length !== 32) throw new Error(`not an account: ${hex}`);
  const block = Buffer.concat([input, Buffer.alloc(96)]);
  const m = Array.from({ length: 16 }, (_, i) => readLe(block, 8 * i, 8));
  const h = [IV[0] ^ 0x01010000n ^ 16n, IV[1]]; // 16 bytes, no key
  const v = [h[0], ...IV.slice(1), ...IV];
  v[12] ^= 32n; // length of the input
  v[14] ^= M; // the last block
  const mix = (a, b, c, d, x, y) => {
    v[a] = (v[a] + v[b] + x) & M;
    v[d] = rotr(v[d] ^ v[a], 32n);
    v[c] = (v[c] + v[d]) & M;
    v[b] = rotr(v[b] ^ v[c], 24n);
    v[a] = (v[a] + v[b] + y) & M;
    v[d] = rotr(v[d] ^ v[a], 16n);
    v[c] = (v[c] + v[d]) & M;
    v[b] = rotr(v[b] ^ v[c], 63n);
  };
  for (let round = 0; round < 12; round++) {
    const s = SIGMA[round % 10].map((i) => m[i]);
    for (let i = 0; i < 4; i++) mix(i, 4 + i, 8 + i, 12 + i, s[2 * i], s[2 * i + 1]);
    for (let i = 0; i < 4; i++) mix(i, 4 + ((i + 1) % 4), 8 + ((i + 2) % 4), 12 + ((i + 3) % 4), s[8 + 2 * i], s[9 + 2 * i]);
  }
  return hexLe64(h[0] ^ v[0] ^ v[8]) + hexLe64(h[1] ^ v[1] ^ v[9]);
}

// --- SS58 (prefix 42) ---
const B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
const checksum = (raw) => createHash('blake2b512').update(Buffer.concat([Buffer.from('SS58PRE'), raw])).digest().subarray(0, 2);
export function ss58ToHex(address) {
  let n = 0n;
  for (const c of address) {
    const d = B58.indexOf(c);
    if (d < 0) throw new Error(`bad SS58 address ${address}`);
    n = n * 58n + BigInt(d);
  }
  const raw = Buffer.from(n.toString(16).padStart(70, '0'), 'hex'); // 1 + 32 + 2
  if (raw.length !== 35 || !checksum(raw.subarray(0, 33)).equals(raw.subarray(33))) {
    throw new Error(`bad SS58 checksum ${address}`);
  }
  return raw.subarray(1, 33).toString('hex');
}
export function hexToSs58(hex) {
  const raw = Buffer.concat([Buffer.from([42]), Buffer.from(hex, 'hex')]);
  let n = BigInt(`0x${Buffer.concat([raw, checksum(raw)]).toString('hex')}`);
  let address = '';
  for (; n; n /= 58n) address = B58[Number(n % 58n)] + address;
  return address;
}

// --- Storage keys ---
export const u16Le = (n) => Buffer.from([n & 255, n >> 8]).toString('hex');
export const subtensorItem = (item) => `0x${twox128('SubtensorModule')}${twox128(item)}`;
export const TIMESTAMP_NOW = `0x${twox128('Timestamp')}${twox128('Now')}`;

// --- JSON-RPC with retry and endpoint fallback ---
/** Asks one of `urls`, at most once in `interval` ms: the public archive node refuses bursts. */
export function rpcClient(name, urls, interval) {
  let id = 0;
  let lastAt = 0;
  async function once(url, method, params) {
    const wait = lastAt + interval - Date.now();
    if (wait > 0) await sleep(wait);
    lastAt = Date.now();
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ jsonrpc: '2.0', id: ++id, method, params }),
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
    if (!res.ok) throw new Error(`${method} -> HTTP ${res.status}`);
    const json = await res.json();
    if (json.error) throw new Error(`${method} -> ${JSON.stringify(json.error)}`);
    return json.result;
  }
  return async function rpc(method, params = []) {
    let lastErr;
    for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
      for (const url of urls) {
        try {
          return await once(url, method, params);
        } catch (err) {
          lastErr = err;
        }
      }
      if (attempt < MAX_ATTEMPTS) {
        const delay = BACKOFF_BASE_MS * 2 ** (attempt - 1);
        console.warn(`${name}: ${lastErr.message}; retry in ${delay / 1000}s`);
        await sleep(delay);
      }
    }
    throw lastErr;
  };
}
export const archiveUrls = () =>
  (process.env.GAMMA_RPC_URL ?? 'https://archive.chain.opentensor.ai')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
