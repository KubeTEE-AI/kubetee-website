// The KubeTEE account: a fresh sr25519 key made in this tab. It holds no TAO. It only spends the
// credit paid into it and signs requests for API keys. It exists in memory and in the encrypted
// file the visitor saves; the page writes it nowhere else.
import { Keyring } from '@polkadot/keyring';
import type { KeyringPair, KeyringPair$Json } from '@polkadot/keyring/types';
import { cryptoWaitReady, randomAsU8a } from '@polkadot/util-crypto';
import { MIN_PASSWORD } from './config.ts';

export type Account = KeyringPair;

const keyring = () => new Keyring({ type: 'sr25519', ss58Format: 42 });

export async function createAccount(): Promise<Account> {
  await cryptoWaitReady();
  const seed = randomAsU8a(32);
  const account = keyring().addFromSeed(seed);
  seed.fill(0);
  return account;
}

/** The standard Polkadot keystore (scrypt, xsalsa20-poly1305), which other wallets import too. */
export function encryptAccount(account: Account, password: string): string {
  if (password.length < MIN_PASSWORD) {
    throw new Error(`Use at least ${MIN_PASSWORD} characters.`);
  }
  account.setMeta({ name: 'KubeTEE account' });
  return JSON.stringify(account.toJson(password));
}

export async function openAccount(file: string, password: string): Promise<Account> {
  await cryptoWaitReady();
  let json: KeyringPair$Json;
  try {
    json = JSON.parse(file);
    if (typeof json.address !== 'string' || typeof json.encoded !== 'string') throw new Error();
    if (!json.encoding.content.includes('sr25519')) throw new Error();
  } catch {
    throw new Error('This is not a KubeTEE account file.');
  }
  const account = keyring().createFromJson(json);
  try {
    account.decodePkcs8(password);
  } catch {
    throw new Error('Wrong password for this file.');
  }
  if (account.address !== keyring().encodeAddress(json.address)) {
    throw new Error('This account file is damaged.');
  }
  return account;
}
