// scripts/fetch-sn90-pools.mjs against a made-up chain. Its keys and numbers are encoded here by the
// packages the page uses, so that the script's own encoding is checked too.
import { bnToU8a, stringToU8a, u8aConcat, u8aToHex } from '@polkadot/util';
import { blake2AsHex, decodeAddress, encodeAddress, xxhashAsHex } from '@polkadot/util-crypto';
import { describe, expect, it } from 'vitest';
import { blake2_128, hexToSs58, ss58ToHex, twox128 } from '../../scripts/chain.mjs';
import { asText, checkAge, GENESIS, refresh } from '../../scripts/fetch-sn90-pools.mjs';

const hex = (address: string) => u8aToHex(decodeAddress(address)).slice(2);
/** Addresses made of a word: nobody has them. */
const key = (word: string) => encodeAddress(stringToU8a(word.padEnd(32, '.')), 42);
const [A, B, MINER, SELF, GONE] = ['validator a', 'validator b', 'a miner', 'its own owner', 'validator once'].map(key);

const [BLOCK, DAY] = [12_000, 86_400_000];
const START = Date.UTC(2026, 10, 1);
const at = (text: string) => Date.parse(`${text}Z`);

interface World {
  now: number;
  /** Times without blocks. */
  halts?: [from: number, to: number][];
  /** Validators at a time, by their number on the subnet. */
  permits?: (time: number) => string[];
  registered?: string[];
  pools?: (time: number) => Record<string, [alpha: bigint, mantissa: bigint, exponent: number, epoch?: bigint]>;
}

/** Block 0 at midnight of 1 November, and one every 12 seconds except in the halts. */
function chain({ now, halts = [], permits = () => [A, B], registered = [A, MINER, B, SELF], pools = () => grown(1n) }: World) {
  const times: number[] = [];
  for (let time = START; time <= now; time += BLOCK) if (!halts.some(([from, to]) => time >= from && time < to)) times.push(time);
  const item = (name: string) => `${xxhashAsHex('SubtensorModule', 128)}${xxhashAsHex(name, 128).slice(2)}`;
  const account = (address: string) => blake2AsHex(decodeAddress(address), 128).slice(2) + hex(address);
  const u64 = (value: bigint) => u8aToHex(bnToU8a(value, { bitLength: 64 }));

  function state(time: number): Record<string, string> {
    const found: Record<string, string> = { [xxhashAsHex('Timestamp', 128) + xxhashAsHex('Now', 128).slice(2)]: u64(BigInt(time)) };
    found[`${item('ValidatorPermit')}5a00`] = u8aToHex(new Uint8Array([registered.length << 2, ...registered.map((one) => Number(permits(time).includes(one)))]));
    registered.forEach((one, uid) => (found[`${item('Keys')}5a00${uid.toString(16).padStart(2, '0')}00`] = `0x${hex(one)}`));
    for (const one of [A, B, MINER, SELF, GONE]) found[item('Owner') + account(one)] = `0x${hex(one === SELF ? one : key(`owner of ${one.slice(0, 9)}`))}`;
    for (const [one, [alpha, mantissa, exponent, epoch]] of Object.entries(pools(time))) {
      found[`${item('TotalHotkeyAlpha')}${account(one)}5a00`] = u64(alpha);
      found[`${item('TotalHotkeySharesV2')}${account(one)}5a00`] = u8aToHex(
        u8aConcat(bnToU8a(mantissa, { bitLength: 128 }), bnToU8a(BigInt(exponent), { bitLength: 64, isNegative: true })),
      );
      if (epoch) found[`${item('AlphaSharePoolEpoch')}${account(one)}5a00`] = u64(epoch);
    }
    return found;
  }
  const asked: string[] = [];
  const hash = (n: number) => (n === 0 ? GENESIS : n < times.length ? `0x${n.toString(16).padStart(64, '0')}` : null);
  const rpc = async (method: string, params: any[] = []): Promise<any> => {
    asked.push(method);
    if (method === 'chain_getFinalizedHead') return hash(times.length - 1);
    if (method === 'chain_getHeader') return { number: `0x${Number(params[0]).toString(16)}` };
    if (method === 'chain_getBlockHash') return Array.isArray(params[0]) ? params[0].map(hash) : hash(params[0]);
    if (method !== 'state_queryStorageAt') throw new Error(method);
    const [keys, block] = params;
    const found = state(times[Number(block)]);
    return [{ block, changes: keys.map((one: string) => [one, found[one] ?? null]) }];
  };
  return { rpc, asked, times };
}
const grown = (times: bigint) => ({
  [A]: [123_456_789_012_345n + times, 863_000_000_000_000_000_000n, -21, 1n] as [bigint, bigint, number, bigint],
  [B]: [5_000_000_000n, 5n * 10n ** 20n, -20] as [bigint, bigint, number],
  [MINER]: [7n, 7n, 0] as [bigint, bigint, number],
  [SELF]: [8n, 8n, 0] as [bigint, bigint, number],
});

describe('keys and addresses', () => {
  it('are those of the packages', () => {
    for (const address of [A, B, MINER, '5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE']) {
      expect(ss58ToHex(address)).toBe(hex(address));
      expect(hexToSs58(hex(address))).toBe(address);
      expect(blake2_128(hex(address))).toBe(blake2AsHex(decodeAddress(address), 128).slice(2));
    }
    expect(twox128('TotalHotkeySharesV2')).toBe(xxhashAsHex('TotalHotkeySharesV2', 128).slice(2));
    expect(() => ss58ToHex(`${A.slice(0, -1)}${A.endsWith('1') ? '2' : '1'}`)).toThrow('checksum');
  });
});

describe('the daily file of the pools', () => {
  const now = at('2026-12-31T01:17:36');

  it('has the last block of each of the last 31 UTC days, and the running day', async () => {
    const { rpc, times } = chain({
      now,
      halts: [
        [at('2026-12-05T23:59:48'), at('2026-12-06T00:00:00')], // the last block of a day is missing
        [at('2026-12-11T10:00:00'), at('2026-12-11T10:01:12')],
        [at('2026-12-19T21:00:00'), at('2026-12-20T01:47:00')], // no block for hours, over midnight
      ],
    });
    const { netuid, genesis, days } = await refresh(null, rpc);
    expect({ netuid, genesis }).toEqual({ netuid: 90, genesis: GENESIS });
    expect(days).toHaveLength(32);
    expect(days[0].date).toBe('2026-11-30');
    days.slice(0, -1).forEach((day: any) => {
      const midnight = at(`${day.date}T00:00:00`) + DAY;
      const last = times.findLastIndex((time) => time < midnight);
      expect(day).toMatchObject({ block: last, hash: `0x${last.toString(16).padStart(64, '0')}`, time: new Date(times[last]).toISOString() });
      expect(day).not.toHaveProperty('partial');
    });
    expect(days.find(({ date }: any) => date === '2026-12-05').time).toBe('2026-12-05T23:59:36.000Z');
    expect(days.at(-1)).toMatchObject({ date: '2026-12-31', time: '2026-12-31T01:17:36.000Z', partial: true });
  });

  it('has the exact numbers of every validator with SN90 in its pool, and nobody else', async () => {
    const { rpc } = chain({ now, permits: () => [A, B, SELF], pools: (time) => grown(BigInt(time - START)) });
    const { days } = await refresh(null, rpc);
    for (const { time, pools } of days) {
      expect(pools).toEqual({
        [A]: [String(123_456_789_012_345n + BigInt(Date.parse(time) - START)), '863000000000000000000e-21', '1'],
        [B]: ['5000000000', '500000000000000000000e-20', '0'],
      });
    }
    // An address that is its own owner is somebody's wallet, validator or not.
    for (const one of [SELF, MINER]) expect(asText({ days })).not.toContain(one);
  });

  it('leaves a pool without SN90 out', async () => {
    const { rpc } = chain({ now, pools: () => ({ ...grown(1n), [B]: [0n, 0n, 0, 2n] }) });
    expect((await refresh(null, rpc)).days.map(({ pools }: any) => Object.keys(pools))).toEqual(Array(32).fill([A]));
  });

  it('goes on from the file of the day before: finished days are not read again, old ones are dropped', async () => {
    const before = await refresh(null, chain({ now: at('2026-12-30T01:17:36') }).rpc);
    const { rpc, asked } = chain({ now, pools: () => grown(2n) }); // other numbers, to see what was read
    const after = await refresh(before, rpc);
    expect(after.days).toHaveLength(32);
    expect(after.days.slice(0, 30)).toEqual(before.days.slice(1, 31));
    expect(after.days.slice(30).map(({ date, partial, pools }: any) => [date, partial, pools[A][0]])).toEqual([
      ['2026-12-30', undefined, '123456789012347'],
      ['2026-12-31', true, '123456789012347'],
    ]);
    expect(asked.filter((method) => method === 'state_queryStorageAt')).toHaveLength(3);
    expect(asked.length).toBeLessThanOrEqual(6);
  });

  it('takes a guess for the last block of a day only as a place to begin', async () => {
    const { days } = await refresh(null, chain({ now }).rpc);
    for (const off of [-300, -2, -1, 0, 1, 2]) {
      const { rpc, asked } = chain({ now });
      const guesses = new Map<string, number>(days.map(({ date, block }: any) => [date, block + off]));
      expect((await refresh(null, rpc, guesses)).days).toEqual(days);
      if (!off) expect(asked).toHaveLength(2 + 1 + 31 + 2); // the head, all hashes, the days, and twice the present
    }
  });

  it('reads the days that a failed run left out', async () => {
    const before = await refresh(null, chain({ now: at('2026-12-27T01:17:36') }).rpc);
    const { days } = await refresh(before, chain({ now }).rpc);
    expect(days).toEqual((await refresh(null, chain({ now }).rpc)).days);
  });

  it('keeps a validator that lost its place while SN90 is left with it', async () => {
    const left = at('2026-12-29T12:00:00');
    const world = {
      permits: (time: number) => (time < left ? [A, B, GONE] : [A, B]),
      registered: [A, B, GONE],
      pools: () => ({ ...grown(1n), [GONE]: [9n, 9n, 0] as [bigint, bigint, number] }),
    };
    const { days } = await refresh(await refresh(null, chain({ ...world, now: at('2026-12-29T01:00:00') }).rpc), chain({ ...world, now }).rpc);
    expect(days.map(({ pools }: any) => GONE in pools)).toEqual(Array(32).fill(true));
    // The same when all days are read at once.
    expect((await refresh(null, chain({ ...world, now }).rpc)).days).toEqual(days);
  });

  it('is reported when the node stands still, which gives no error of its own', async () => {
    const file = await refresh(null, chain({ now }).rpc);
    expect(() => checkAge(file, now + 5 * 3_600_000)).not.toThrow();
    expect(() => checkAge(file, now + 7 * 3_600_000)).toThrow('7 hours old');
  });

  it('gives nothing on another chain, or when the state is not what it knows', async () => {
    const { rpc } = chain({ now });
    const other = async (method: string, params: any) =>
      method === 'chain_getBlockHash' ? (await rpc(method, params)).map(() => '0xother') : rpc(method, params);
    await expect(refresh(null, other)).rejects.toThrow('another chain');
    const longer = async (method: string, params: any) => {
      const answer = await rpc(method, params);
      if (method === 'state_queryStorageAt') for (const change of answer[0].changes) if (change[1]?.length === 50) change[1] += '00';
      return answer;
    };
    await expect(refresh(null, longer)).rejects.toThrow('unexpected state');
  });

  it('is written with one line for each day, so that a change of one day is a small one', async () => {
    const file = await refresh(null, chain({ now }).rpc);
    expect(JSON.parse(asText(file))).toEqual(file);
    expect(asText(file).split('\n').filter((line: string) => line.includes('"date"'))).toHaveLength(32);
  });
});
