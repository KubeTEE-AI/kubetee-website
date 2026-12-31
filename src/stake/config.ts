// Where the /stake page points. Like /start, it is chosen at build time and never by the visitor:
//
//   PUBLIC_STAKE_PAGE unset       the page is not built at all (the default)
//   PUBLIC_STAKE_PAGE=staging, production or local: as PUBLIC_START_PAGE (see ../start/config.ts)
//
// Staging and production read the same chain, so what is signed through a staging build is real.
import { contentSecurityPolicy, type StartConfig, startConfig } from '../start/config.ts';

export interface StakeConfig extends StartConfig {
  /** A node that still knows the state of 30 days ago. The one in `rpc` drops it after some minutes. */
  archive: string;
  /** Blocks in a day. */
  day: number;
}

export function stakeConfig(env: Record<string, string | undefined>): StakeConfig | null {
  const mode = env.PUBLIC_STAKE_PAGE || '';
  if (!['', 'staging', 'production', 'local'].includes(mode)) {
    throw new Error('PUBLIC_STAKE_PAGE must be staging, production, local or unset');
  }
  const config = startConfig({ ...env, PUBLIC_START_PAGE: mode });
  if (!config) return null;
  return config.mode === 'local'
    ? { ...config, archive: config.rpc, day: 6 } // it keeps the state of 256 blocks: 30 short days fit
    : { ...config, archive: 'wss://archive.chain.opentensor.ai:443', day: 7200 };
}

/** The policy of /start, and the archive node. */
export const stakeSecurityPolicy = (config: StakeConfig): string =>
  contentSecurityPolicy({ ...config, rpc: `${config.rpc} ${config.archive}` });

/** Stays in the wallet when TAO is staked, so that it can pay the fees of what comes after. */
export const FEE_RESERVE = 10_000_000n; // 0.01 TAO

/** The price limit in a signed call: this much worse than the price after the trade itself. */
export const PRICE_TOLERANCE_PERCENT = 1n;
