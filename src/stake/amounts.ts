// Prices, limits and refusals. Amounts are whole units in a bigint, as in ../start/money.ts.
import { PageError } from '../start/errors.ts';
import { TOLERANCE_PERCENT } from '../start/config.ts';
import { type MintQuote, parseUnits, UNIT } from '../start/money.ts';
import { FEE_RESERVE, PRICE_TOLERANCE_PERCENT } from './config.ts';
import { type Rewards, unused } from './rewards.ts';

/** What a trade with the subnet's pool gives now: `net` is the part of the amount left after the pool's fee. */
export interface Swap {
  net: bigint;
  out: bigint;
}

export interface Trade {
  pay: bigint;
  get: bigint;
  /** For the signed call: the worst price per SN90, in billionths of a TAO. Beyond it the chain does nothing. */
  limit: bigint;
  /** The least `get` can be within that limit. */
  least: bigint;
}

type Ask = (amount: bigint) => Promise<Swap>;

/**
 * The chain compares the limit with the price the trade leaves behind, not with the average one. Asking
 * for a little more tells that price, whatever the shape of the pool.
 */
async function priceAfter(amount: bigint, ask: Ask, atLeast: bigint) {
  const more = amount / 100n > atLeast ? amount / 100n : atLeast;
  const [now, next] = await Promise.all([ask(amount), ask(amount + more)]);
  const got = next.out - now.out;
  if (now.out <= 0n || got <= 0n) throw new PageError('The chain gave no price for this amount. Try another one.');
  return { now, more, got };
}

export async function quoteStake(tao: bigint, ask: Ask): Promise<Trade> {
  const { now, more, got } = await priceAfter(tao, ask, UNIT / 1000n);
  const limit = (more * UNIT * (100n + PRICE_TOLERANCE_PERCENT)) / (got * 100n) + 1n;
  return { pay: tao, get: now.out, limit, least: (now.net * UNIT) / limit };
}

export async function quoteUnstake(alpha: bigint, ask: Ask): Promise<Trade> {
  const { now, more, got } = await priceAfter(alpha, ask, UNIT / 100n);
  const limit = (got * UNIT * (100n - PRICE_TOLERANCE_PERCENT)) / (more * 100n);
  return { pay: alpha, get: now.out, limit, least: (now.net * limit) / UNIT };
}

/** For the signed call: the least gamma, as on /start. */
export function quotePayment(gamma: bigint): MintQuote {
  return { tao: 0n, gamma, minimum: gamma - (gamma * TOLERANCE_PERCENT) / 100n };
}

export const shownDay = (date: Date) =>
  date.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });

/** The chain takes no payment this small. */
export class TooSmall extends PageError {}

/**
 * What to suggest for a payment, and why: the rewards of the last 30 days with this validator, less what
 * was paid or unstaked since. No amount without a sure figure, none that would take all that is staked
 * there (only the visitor decides that), and none that the chain called `tooSmall` before.
 */
export function offer(
  rewards: Rewards | 'reading' | null,
  hotkey: string,
  staked: bigint,
  tooSmall = 0n,
): { amount: bigint | null; hint: string } {
  const none = (hint: string) => ({ amount: null, hint });
  if (rewards === 'reading') return none('Reading the rewards of the last 30 days…');
  if (!rewards) return none('The rewards of the last 30 days are not available, so no amount is suggested.');
  const found = unused(rewards.points.get(hotkey) ?? []);
  if (!found) {
    return none(
      'The chain could not be read on enough days to know what you already paid or unstaked, so no amount is suggested. Try again later.',
    );
  }
  const since = found.since
    ? ` Only rewards after ${shownDay(found.since)} count here: this page cannot tell how much of the earlier ones you already used.`
    : '';
  const amount = found.left - (found.left % 100_000n); // the four decimals the page shows
  if (!amount) {
    return none(
      `Nothing is left of your rewards with this validator in the last 30 days after what you already paid or unstaked, so no amount is suggested.${since}`,
    );
  }
  if (amount >= staked) {
    return none(`Your rewards of the last 30 days are all that is staked there, so no amount is suggested. You decide how much to use.${since}`);
  }
  const sum = `Your rewards with this validator in the last 30 days, less what you already paid or unstaked: ${shortUnits(amount)} SN90.`;
  if (amount <= tooSmall) return none(`${sum} That is too little for a payment, so no amount is suggested.${since}`);
  // The page reads one figure a day, so SN90 that comes in on that day hides one that was paid. With two
  // transactions of the wallet itself it notices (see `unused`).
  const hidden =
    ' If SN90 came into this stake on the day of a payment, from another wallet, through a proxy or in the same transaction, this page cannot see that payment.';
  return { amount, hint: sum + since + hidden };
}

/**
 * What the visitor typed. In many languages the keyboard for numbers has a comma and no point. So 1,000 is 1:
 * less than was meant, and the page shows the amount before anything is signed.
 */
export const typedAmount = (text: string): bigint | null => parseUnits(text.replace(',', '.'));

/** For reading: cut to `digits` decimals, with thousands separators. */
export function shortUnits(units: bigint, digits = 4): string {
  const fraction = (units % UNIT).toString().padStart(9, '0').slice(0, digits).replace(/0+$/, '');
  return `${(units / UNIT).toLocaleString('en-US')}${fraction ? `.${fraction}` : ''}`;
}

/** The same for a least amount: rounded up, so that the amount shown is enough. */
export const roundedUp = (units: bigint) => shortUnits(units + 99_999n);

/** An account must keep this much TAO to exist on the chain. */
const KEEP = 1_000n;

const tooFewFees = 'This wallet does not hold enough TAO for the network fee.';

interface Stake {
  /** SN90 staked on the chosen validator, and the part of it that no lock holds. */
  staked: bigint;
  free: bigint;
  /** Free TAO of the wallet. */
  balance: bigint;
  /** Network fee in TAO. */
  fee: bigint;
}

// Each answers with the reason not to ask the wallet yet, or ''.

export function stakeRefusal(o: { tao: bigint | null; minimum: bigint; balance: bigint; fee: bigint }): string {
  const { tao, minimum, balance, fee } = o;
  if (tao === null) return 'Enter an amount in TAO.';
  if (tao < minimum) return `Stake at least ${roundedUp(minimum)} TAO.`; // rounded up
  const most = balance - fee - FEE_RESERVE;
  if (most < minimum) return `This wallet does not hold enough TAO. Keep ${shortUnits(FEE_RESERVE)} TAO in it for network fees.`;
  if (tao > most) return `Stake ${shortUnits(most)} TAO or less: ${shortUnits(FEE_RESERVE)} TAO stays in the wallet for network fees.`;
  return '';
}

/** Why the wallet holds too little TAO to stake this amount, or anything at all when `tao` is null. Or ''. */
export function tooLittleTao(o: { tao: bigint | null; minimum: bigint; balance: bigint; fee: bigint }): string {
  const most = o.balance - o.fee - FEE_RESERVE;
  if (most < o.minimum) return 'This wallet holds too little TAO to stake. Add TAO to it first.';
  return o.tao !== null && o.tao > most ? 'This wallet holds too little TAO for this amount. Add TAO to it, or stake less.' : '';
}

function tooMuch(alpha: bigint, { staked, free }: Stake): string {
  if (alpha > staked) return `There are ${shortUnits(staked)} SN90 staked there.`;
  if (alpha > free) return `A lock holds a part of this stake. You can use ${shortUnits(free)} SN90 now.`;
  return '';
}

export function unstakeRefusal(o: Stake & { alpha: bigint | null; get: bigint; minimum: bigint }): string {
  const { alpha, staked, balance, fee, get, minimum } = o;
  if (alpha === null) return 'Enter an amount in SN90.';
  const reason = tooMuch(alpha, o);
  if (reason) return reason;
  if (get < minimum && alpha < staked) return 'This amount is too small. Unstake more, or all of it.';
  // Without TAO the chain takes the fee out of this stake first, and then the whole of it is no longer there.
  if (balance < fee + KEEP && get > 0n) {
    const forFee = (2n * fee * alpha) / get;
    if (alpha + forFee > staked) {
      return `This wallet has no TAO for the network fee, so the chain takes it from your SN90. Leave ${roundedUp(forFee)} SN90 for it.`;
    }
  }
  return '';
}

export function payRefusal(o: Stake & { alpha: bigint | null }): string {
  if (o.alpha === null) return 'Enter an amount in SN90.';
  return tooMuch(o.alpha, o) || (o.balance < o.fee + KEEP ? tooFewFees : '');
}
