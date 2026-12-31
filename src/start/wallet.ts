// Browser wallets, through the interface every Polkadot-style wallet injects (window.injectedWeb3).
// The page asks one wallet, the one the visitor picks, and only for its addresses and signatures.
import type { Signer } from '@polkadot/api/types';
import { decodeAddress, encodeAddress } from '@polkadot/util-crypto';
import { PageError } from './errors.ts';

export interface WalletAccount {
  address: string;
  name: string;
}

export interface ConnectedWallet {
  name: string;
  accounts: WalletAccount[];
  signer: Signer;
}

interface Injected {
  version?: string;
  enable?: (origin: string) => Promise<{
    accounts: { get(): Promise<InjectedAccount[]> };
    signer: Signer;
  }>;
}

interface InjectedAccount {
  address: string;
  name?: string;
  type?: string;
  genesisHash?: string | null;
}

const NAMES: Record<string, string> = {
  talisman: 'Talisman',
  'subwallet-js': 'SubWallet',
  'nova-wallet': 'Nova Wallet',
  'polkadot-js': 'Polkadot.js',
  // TAO.com's extension was the "Bittensor Wallet" before: its names in latent-to/taoapp, wallet-extensions.ts.
  '@opentensor/bittensor-extension': 'TAO.com',
  '@Opentensor/Bittensor Extension': 'TAO.com',
  'Opentensor/Bittensor Extension': 'TAO.com',
  'bittensor-wallet': 'TAO.com',
  bittensor: 'TAO.com',
  'tao-com': 'TAO.com',
};

const injected = (): Record<string, Injected> => (window as any).injectedWeb3 ?? {};

export const walletLabel = (key: string) => NAMES[key] ?? key.slice(0, 40);

/**
 * Lists one wallet once, by its own name: SubWallet and Nova also answer as "polkadot-js" on a phone, and
 * TAO.com has several names.
 */
export function distinctWallets(wallets: Record<string, Injected>): string[] {
  const keys = Object.keys(wallets).filter((key) => typeof wallets[key]?.enable === 'function');
  return keys
    .filter((key) => key !== 'polkadot-js' || !keys.some((k) => k !== key && wallets[k] === wallets[key]))
    .filter((key, i, all) => all.findIndex((k) => walletLabel(k) === walletLabel(key)) === i);
}

/** Wallets add themselves while the page loads, some of them late: look again for a moment. */
export async function findWallets(waitMs = 1500): Promise<string[]> {
  const stop = Date.now() + waitMs;
  let found: string[] = [];
  do {
    found = distinctWallets(injected());
    if (found.length) break;
    await new Promise((resolve) => setTimeout(resolve, 100));
  } while (Date.now() < stop);
  return found;
}

/** The accounts that can sign on Bittensor: not Ethereum ones, nor ones tied to another chain. */
export function usableAccounts(accounts: InjectedAccount[], genesis: string): WalletAccount[] {
  return accounts.flatMap((account) => {
    if (account.type && !['sr25519', 'ed25519'].includes(account.type)) return [];
    if (account.genesisHash && account.genesisHash !== genesis) return [];
    try {
      const publicKey = decodeAddress(account.address);
      if (publicKey.length !== 32) return [];
      return [{ address: encodeAddress(publicKey, 42), name: account.name || 'Account' }];
    } catch {
      return [];
    }
  });
}

export async function connectWallet(key: string, genesis: string): Promise<ConnectedWallet> {
  const name = walletLabel(key);
  let wallet;
  try {
    wallet = await injected()[key].enable!('KubeTEE');
  } catch {
    throw new PageError(`${name} did not connect. Open the wallet, allow this site and try again.`);
  }
  const accounts = usableAccounts(await wallet.accounts.get(), genesis);
  if (!accounts.length) {
    throw new PageError(`${name} shares no Bittensor account with this site. Allow one in the wallet and try again.`);
  }
  return { name, accounts, signer: wallet.signer };
}
