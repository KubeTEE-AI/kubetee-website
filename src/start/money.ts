// TAO, alpha and gamma all have nine decimals. Amounts are whole units in a bigint, never a float.
import { BONUS, TOLERANCE_PERCENT } from './config.ts';
import { PageError } from './errors.ts';

export const UNIT = 1_000_000_000n;

/** "12.5" to units. Null for anything that is not a plain positive decimal. */
export function parseUnits(text: string): bigint | null {
  const match = /^(\d{1,9})(?:\.(\d{1,9}))?$/.exec(text.trim());
  if (!match) return null;
  const units = BigInt(match[1]) * UNIT + BigInt((match[2] ?? '').padEnd(9, '0'));
  return units > 0n ? units : null;
}

/** Units as a decimal string with every significant digit. */
export function formatUnits(units: bigint): string {
  const fraction = (units % UNIT).toString().padStart(9, '0').replace(/0+$/, '');
  return `${units / UNIT}${fraction ? `.${fraction}` : ''}`;
}

/** Dollars and cents, rounded down so the page never promises more than is paid for. */
export function formatUsd(units: bigint): string {
  const cents = units / 10_000_000n;
  return `$${cents / 100n}.${(cents % 100n).toString().padStart(2, '0')}`;
}

export interface MintQuote {
  tao: bigint;
  gamma: bigint;
  /** The least gamma the chain may mint for this payment: it goes into the signed call. */
  minimum: bigint;
}

/** An account must keep this much TAO to exist on the chain; a payment may not go below it. */
const KEEP = 1_000n;

/** Whether a wallet holds a payment, its fee and what must stay. Null while the balance or the price is not known. */
export function holdsEnough(balance: bigint | null, quote: { tao: bigint; fee: bigint | null } | null): boolean | null {
  if (balance === null || !quote) return null;
  return balance >= quote.tao + (quote.fee ?? 0n) + KEEP;
}

type GammaFor = (tao: bigint) => Promise<bigint>;

const PROBE = UNIT / 10n;
const STEP = 1_000n; // 0.000001 TAO

/**
 * The TAO that buys `usd` of gamma now. The chain only answers "how much gamma for this much
 * TAO", and the pool moves with the amount, so ask, correct and ask again.
 */
export async function quoteForUsd(usd: bigint, gammaFor: GammaFor): Promise<MintQuote> {
  let tao = PROBE;
  let gamma = await gammaFor(tao);
  for (let i = 0; i < 6; i++) {
    if (gamma <= 0n) break;
    if (gamma >= usd && (gamma - usd) * 1000n <= usd) {
      // The part that may be missing is rounded down, so the least is never below the promise.
      return { tao, gamma, minimum: gamma - (gamma * TOLERANCE_PERCENT) / 100n };
    }
    // One part in 100,000 over, then up to a round number of digits.
    const next = (tao * usd * 100_001n) / (gamma * 100_000n) + 1n;
    tao = ((next + STEP - 1n) / STEP) * STEP;
    gamma = await gammaFor(tao);
  }
  throw new PageError('The chain did not give a stable price. Try again in a minute.');
}

/**
 * The least bonus this payment earns: the deposit again, up to the cap, less everything the
 * account already spent here (some of which may be older than the bonus). It counts when the credit
 * is added, not when the visitor pays, so none is promised in the last half hour.
 */
export function bonusFor(paid: bigint, spentBefore: bigint, now: number): bigint {
  if (now >= BONUS.until - 30 * 60_000) return 0n;
  const left = BONUS.capUnits > spentBefore ? BONUS.capUnits - spentBefore : 0n;
  return paid < left ? paid : left;
}
