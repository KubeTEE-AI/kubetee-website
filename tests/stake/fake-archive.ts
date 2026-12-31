// An archive node made of plain objects: one state for each day, encoded as the chain encodes it.
import { bnToU8a, compactToU8a, u8aConcat, u8aToHex } from '@polkadot/util';
import { decodeAddress } from '@polkadot/util-crypto';
import type { Archive, StateKeys } from '../../src/stake/rewards.ts';

/** A pool of SN90, and the wallet's shares of it. `epoch` counts how often the pool was emptied or opened. */
export interface PoolState {
  alpha: bigint;
  shares: [mantissa: bigint, exponent: number];
  mine?: [mantissa: bigint, exponent: number];
  epoch?: bigint;
  /** Epoch the wallet's shares were written in, if not the pool's own. */
  mineEpoch?: bigint;
}
export type DayState = Record<string, PoolState>;

export const GENESIS = '0xgenesis';
export const DAY = 100;
const START = Date.UTC(2026, 11, 1);

export const keys: StateKeys = {
  now: 'now',
  wallet: (coldkey) => `wallet/${coldkey}`,
  hotkeys: (coldkey) => `hotkeys/${coldkey}`,
  pool: (hotkey) => [`alpha/${hotkey}`, `shares/${hotkey}`, `epoch/${hotkey}`],
  part: (hotkey, coldkey) => [`mine/${hotkey}/${coldkey}`, `mineEpoch/${hotkey}/${coldkey}`],
};

const u64 = (value: bigint) => u8aToHex(bnToU8a(value, { bitLength: 64, isLe: true }));
const float = ([mantissa, exponent]: [bigint, number]) =>
  u8aToHex(u8aConcat(bnToU8a(mantissa, { bitLength: 128 }), bnToU8a(BigInt(exponent), { bitLength: 64, isNegative: true })));

export const blockOf = (day: number) => 5000 + day * DAY;
export const hashOf = (block: number) => `0x${block.toString(16).padStart(64, '0')}`;

/**
 * The last of `days` is now, the one 30 before it is 30 days ago. A null has no state any more. `sent`:
 * transactions of the wallet until then. A question without a block is about now, as on any node.
 */
export function fakeArchive(
  coldkey: string,
  days: (DayState | null)[],
  genesis = GENESIS,
  sent: (day: number) => number = () => 0,
  time: (day: number) => number = (day) => START + day * 86_400_000,
): Archive & { calls: string[]; reads: { day: number; keys: string[] }[] } {
  const head = blockOf(days.length - 1);
  const calls: string[] = [];
  const reads: { day: number; keys: string[] }[] = [];
  return {
    calls,
    reads,
    async send(method, params: any[]) {
      calls.push(method);
      if (method === 'chain_getFinalizedHead') return hashOf(head);
      if (method === 'chain_getHeader') return { number: `0x${head.toString(16)}` };
      if (method === 'chain_getBlockHash') return params[0] === 0 ? genesis : params[0] <= head ? hashOf(params[0]) : null;
      if (method !== 'state_queryStorageAt') throw new Error(method);
      const [wanted, block = hashOf(head)] = params;
      const index = (Number(block) - 5000) / DAY;
      reads.push({ day: index, keys: wanted });
      const day = days[index];
      if (!day) throw new Error('4003: State already discarded');
      const state: Record<string, string> = {
        now: u64(BigInt(time(index))),
        // The account of a wallet starts with its counter of transactions. What follows does not matter here.
        [keys.wallet(coldkey)]: u8aToHex(u8aConcat(bnToU8a(sent(index), { bitLength: 32 }), new Uint8Array(52))),
      };
      const held = Object.keys(day).filter((hotkey) => day[hotkey].mine);
      if (held.length) {
        state[keys.hotkeys(coldkey)] = u8aToHex(u8aConcat(compactToU8a(held.length), ...held.map((hotkey) => decodeAddress(hotkey))));
      }
      for (const [hotkey, { alpha, shares, mine, epoch, mineEpoch = epoch }] of Object.entries(day)) {
        const [a, s, e] = keys.pool(hotkey);
        const [m, me] = keys.part(hotkey, coldkey);
        Object.assign(state, { [a]: u64(alpha), [s]: float(shares) });
        if (mine) state[m] = float(mine);
        if (epoch) state[e] = u64(epoch);
        if (mine && mineEpoch) state[me] = u64(mineEpoch);
      }
      return [{ block, changes: wanted.map((key: string) => [key, state[key] ?? null]) }];
    },
  };
}
