// The KubeTEE account: a fresh sr25519 key made in this tab. It holds no TAO. It only spends the
// credit paid into it and signs requests for API keys. It exists in memory and in the encrypted
// file the visitor saves; the page writes it nowhere else.
import { Keyring } from '@polkadot/keyring';
import type { KeyringPair, KeyringPair$Json } from '@polkadot/keyring/types';
import { cryptoWaitReady, randomAsU8a } from '@polkadot/util-crypto';
import { MIN_PASSWORD } from './config.ts';
import { PageError } from './errors.ts';

export type Account = KeyringPair;

const FILE_NAME = 'KubeTEE account';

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
    throw new PageError(`Use at least ${MIN_PASSWORD} characters.`);
  }
  account.setMeta({ name: FILE_NAME });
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
    throw new PageError('This is not a KubeTEE account file.');
  }
  // Never open the file of a visitor's own wallet, which has the same format.
  if (json.meta?.name !== FILE_NAME) {
    throw new PageError(
      `This is not a KubeTEE account file, but the file of a wallet account. Did you import your KubeTEE account into a wallet? Then name it \u201c${FILE_NAME}\u201d there and export it again.`,
    );
  }
  const account = keyring().createFromJson(json);
  try {
    account.decodePkcs8(password);
  } catch {
    throw new PageError('Wrong password for this file.');
  }
  if (account.address !== keyring().encodeAddress(json.address)) {
    throw new PageError('This account file is damaged.');
  }
  return account;
}
