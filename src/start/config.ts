// Where the /start page points. It is chosen at build time and never by the visitor:
//
//   PUBLIC_START_PAGE unset       the page is not built at all (the default)
//   PUBLIC_START_PAGE=staging     staging gateway
//   PUBLIC_START_PAGE=production  production gateway
//   PUBLIC_START_PAGE=local       a local test chain and a local gateway (see README)
//
// Staging and production read the same chain and the same service hotkey, so a payment made
// through a staging build is a real payment.

export type StartMode = 'staging' | 'production' | 'local';

export interface StartConfig {
  mode: StartMode;
  gateway: string;
  rpc: string;
  netuid: number;
  /** The hotkey credit is bought from. Pinned here, never taken from the network. */
  service: string;
  /** Genesis hash the RPC endpoint must report, or null for a local test chain. */
  genesis: string | null;
}

const FINNEY = {
  rpc: 'wss://entrypoint-finney.opentensor.ai:443',
  netuid: 90,
  service: '5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE',
  genesis: '0x2f0555cc76fc2840a25a6ea3b9637146806f1f44b090c175ffde2a7e5ab36c03',
};

export function startConfig(env: Record<string, string | undefined>): StartConfig | null {
  switch (env.PUBLIC_START_PAGE || '') {
    case '':
      return null;
    case 'staging':
      return { mode: 'staging', gateway: 'https://staging-llm.kubetee.ai', ...FINNEY };
    case 'production':
      return { mode: 'production', gateway: 'https://llm.kubetee.ai', ...FINNEY };
    case 'local':
      return {
        mode: 'local',
        gateway: 'http://127.0.0.1:8787',
        rpc: 'ws://127.0.0.1:9944',
        netuid: 1,
        service: env.PUBLIC_START_SERVICE || FINNEY.service,
        genesis: null,
      };
    default:
      throw new Error('PUBLIC_START_PAGE must be staging, production, local or unset');
  }
}

/**
 * Requests from the page can go to these two hosts only. A browser still lets a page open another
 * address, so this narrows what a changed script could do and does not replace trust in the script.
 */
export function contentSecurityPolicy(config: StartConfig): string {
  return [
    "default-src 'none'",
    // The signature code (sr25519) is WebAssembly bundled with the page.
    "script-src 'self' 'wasm-unsafe-eval'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    `connect-src ${config.gateway} ${config.rpc}`,
    "base-uri 'none'",
    "form-action 'none'",
  ].join('; ');
}

/** The model the example lines name. */
export const EXAMPLE_MODEL = 'kubetee/auto-tee';

/** The deposit bonus, as the home page announces it. */
export const BONUS = {
  until: Date.parse('2027-01-01T00:00:00Z'),
  capUnits: 500_000_000_000n,
  text: 'Until 31 December 2026 (23:59 UTC) KubeTEE doubles your purchases, up to $500 of bonus for each account.',
};

export const AMOUNTS_USD = [10, 25, 50, 100];
export const MIN_USD = 5;
export const MAX_USD = 500;

/** A payment fails, and costs only the network fee, if it would buy over 5% less than quoted. */
export const TOLERANCE_PERCENT = 5n;

/** Shortest password accepted for the account file. */
export const MIN_PASSWORD = 10;
