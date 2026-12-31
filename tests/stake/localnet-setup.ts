// Adds validators, stake and rewards to the local chain of tests/start/localnet-setup.ts.
import type { ApiPromise } from '@polkadot/api';
import { Keyring } from '@polkadot/keyring';
import type { KeyringPair } from '@polkadot/keyring/types';
import { bnToU8a, u8aToHex } from '@polkadot/util';
import { LOCAL_NETUID, send } from '../start/localnet-setup.ts';

const UNIT = 1_000_000_000n;

/** Validators of subnet 1: the one the chain starts with, two of Alice, and any others asked for, all with a permit. */
export async function addValidators(api: ApiPromise, alice: KeyringPair, others: string[] = []): Promise<string[]> {
  const keyring = new Keyring({ type: 'sr25519', ss58Format: 42 });
  const mine = [...['//ValidatorOne', '//ValidatorTwo'].map((uri) => keyring.addFromUri(uri).address), ...others];
  const { subtensorModule } = api.tx;
  const store = api.query.subtensorModule;
  for (const hotkey of mine) {
    if ((await store.uids(LOCAL_NETUID, hotkey) as any).isNone) await send(api, subtensorModule.burnedRegister(LOCAL_NETUID, hotkey), alice);
    await send(api, subtensorModule.addStake(hotkey, LOCAL_NETUID, UNIT), alice);
  }
  await send(api, subtensorModule.setIdentity('Alice validators', '', '', '', '', '', ''), alice);
  const all = [String(await store.keys(LOCAL_NETUID, 0)), ...mine];
  // The chain gives permits out once in each epoch, every 100 blocks here.
  for (let i = 0; i < 200; i++) {
    const permits = ((await store.validatorPermit(LOCAL_NETUID)) as any).toJSON() as boolean[];
    if (permits.filter(Boolean).length >= all.length) return all;
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error('the local validators got no permit');
}

/** What an epoch does with a validator's rewards: its pool grows, and all shares stay as they are. */
export async function reward(api: ApiPromise, alice: KeyringPair, hotkey: string, perMille: bigint) {
  const store = api.query.subtensorModule;
  const pool = ((await store.totalHotkeyAlpha(hotkey, LOCAL_NETUID)) as any).toBigInt() as bigint;
  const grown = u8aToHex(bnToU8a(pool + (pool * perMille) / 1000n, { bitLength: 64, isLe: true }));
  await send(api, api.tx.sudo.sudo(api.tx.system.setStorage([[store.totalHotkeyAlpha.key(hotkey, LOCAL_NETUID), grown]])), alice);
}
