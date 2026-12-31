// The daily file of this site: the pools of SN90's validators on each of the last days, one reading a day
// (scripts/fetch-sn90-pools.mjs). With it the page asks the archive node for the visitor's own shares only.
// A file that is not right in every part is not used at all: then the page reads everything itself.
import { DAY_MS, type PastDay, scaled } from './rewards.ts';

const FINISHED = 31;

function check(right: unknown): asserts right {
  if (!right) throw new Error('the daily file is not right');
}
function whole(text: unknown): bigint {
  check(typeof text === 'string' && /^\d+$/.test(text));
  return BigInt(text);
}
/** Mantissa and exponent, such as 863e-21. */
function float(text: unknown): bigint {
  const parts = typeof text === 'string' && /^(\d+)e(-?\d{1,3})$/.exec(text);
  check(parts);
  return scaled(BigInt(parts[1]), Number(parts[2]));
}

/** The days of the file, oldest first: the finished ones, without a gap, and last the running one. */
export function pastDays(file: any, genesis: string): PastDay[] {
  check(file?.genesis === genesis && Array.isArray(file.days) && file.days.length === FINISHED + 1);
  const days = file.days.map(({ date, block, hash, time, pools }: any, i: number): PastDay => {
    const [day, at] = [Date.parse(`${date}T00:00:00Z`) / DAY_MS, new Date(time)];
    check(Number.isInteger(day) && at.getTime() < (day + 1) * DAY_MS);
    check(Number.isInteger(block) && /^0x[0-9a-f]{64}$/.test(hash) && (i < FINISHED) === !file.days[i].partial);
    return {
      day,
      at,
      block,
      hash,
      pools: new Map(
        Object.entries<any>(pools).map(([hotkey, row]) => {
          check(Array.isArray(row) && row.length === 3);
          return [hotkey, { alpha: whole(row[0]), shares: float(row[1]), epoch: whole(row[2]) }];
        }),
      ),
    };
  });
  days.forEach((one: PastDay, i: number) => {
    const before = days[i - 1];
    check(!i || (one.day === before.day + 1 && one.block >= before.block && one.at >= before.at));
  });
  return days;
}
