// What the wallet is asked to sign, and what is read from the receipt. No chain is needed: the names of
// the arguments, in their order, are those of the runtime, and localnet.test.ts compares them with it.
import { describe, expect, it } from 'vitest';
import { quotePayment } from '../../src/stake/amounts.ts';
import { receiptOf, signedCall, type StakeCall } from '../../src/stake/chain.ts';
import { ARGUMENTS } from './arguments.ts';

const [VALIDATOR, ACCOUNT] = ['5Validator', '5Account'];
const calls = Object.fromEntries(
  Object.entries(ARGUMENTS).map(([name, names]) => [
    name,
    (...values: unknown[]) => ({ name, count: values.length, ...Object.fromEntries(names.map((key, i) => [key, values[i]])) }),
  ]),
) as any;
const sign = (call: StakeCall) => signedCall(calls, 90, call);
const trade = { pay: 100n, get: 200n, limit: 7n, least: 190n };

describe('the call the wallet signs', () => {
  it('stakes with the chosen validator, all of the amount or nothing, up to the limit price', () => {
    expect(sign({ kind: 'stake', validator: VALIDATOR, trade })).toEqual({
      name: 'addStakeLimit', count: 5, hotkey: VALIDATOR, netuid: 90, amountStaked: 100n, limitPrice: 7n, allowPartial: false,
    });
  });
  it('unstakes from the chosen validator, all of the amount or nothing, down to the limit price', () => {
    expect(sign({ kind: 'unstake', validator: VALIDATOR, trade })).toEqual({
      name: 'removeStakeLimit', count: 5, hotkey: VALIDATOR, netuid: 90, amountUnstaked: 100n, limitPrice: 7n, allowPartial: false,
    });
  });
  it('pays from the stake with the validator into the account, never the other way round', () => {
    const quote = { tao: 0n, gamma: 1000n, minimum: 950n };
    expect(sign({ kind: 'pay', validator: VALIDATOR, account: ACCOUNT, alpha: 100n, quote })).toEqual({
      name: 'mintGammaWithStake', count: 6, originHotkey: VALIDATOR, destinationHotkey: ACCOUNT, netuid: 90, alphaAmount: 100n, minAmountOut: 950n, dailySpendCap: null,
    });
  });
  it('is none without a limit', () => {
    for (const kind of ['stake', 'unstake'] as const) {
      expect(() => sign({ kind, validator: VALIDATOR, trade: { ...trade, limit: 0n } })).toThrow('no limit');
    }
    const quote = { tao: 0n, gamma: 1000n, minimum: 0n };
    expect(() => sign({ kind: 'pay', validator: VALIDATOR, account: ACCOUNT, alpha: 100n, quote })).toThrow('no limit');
  });
});

describe('the least gamma of a payment', () => {
  it('is 5% below the price, rounded up, and never zero', () => {
    for (const gamma of [1n, 19n, 100_000_000n, 9_220_000_001n]) {
      const quote = quotePayment(gamma);
      expect(quote).toMatchObject({ tao: 0n, gamma });
      expect(quote.minimum).toBeGreaterThan(0n);
      expect(quote.minimum).toBeLessThanOrEqual(gamma);
      expect(quote.minimum * 100n).toBeGreaterThanOrEqual(gamma * 95n);
    }
    expect(quotePayment(9_220_000_000n).minimum).toBe(8_759_000_000n);
  });
});

describe('the amount in the receipt', () => {
  const number = (value: bigint) => ({ toBigInt: () => value });
  const event = (method: string, data: unknown, section = 'subtensorModule') => ({ event: { section, method, data } });
  // Of both: wallet, validator, TAO, SN90, subnet, fee.
  const moved = (tao: bigint, alpha: bigint) => ['5Wallet', VALIDATOR, number(tao), number(alpha), number(90n), number(3n)];
  const read = (kind: StakeCall['kind'], ...events: unknown[]) => receiptOf(kind, events as any);

  it('is the SN90 of a stake and the TAO of an unstake', () => {
    expect(read('stake', event('Transfer', [], 'balances'), event('StakeAdded', moved(11n, 22n)))).toBe(22n);
    expect(read('unstake', event('StakeRemoved', moved(11n, 22n)))).toBe(11n);
  });
  it('counts the rest that the chain unstakes too', () => {
    expect(read('unstake', event('StakeRemoved', moved(11n, 22n)), event('StakeRemoved', moved(4n, 5n)))).toBe(15n);
  });
  it('is the gamma of a payment, not the SN90 burned nor its value', () => {
    const data = { netuid: number(90n), tao: number(1n), alpha: number(2n), value: number(3n), gamma: number(4n) };
    expect(read('pay', event('GammaMinted', data))).toBe(4n);
  });
  it('is unknown, not zero, without the receipt of this very call', () => {
    expect(read('stake')).toBeNull();
    expect(read('stake', event('StakeRemoved', moved(11n, 22n)))).toBeNull();
    expect(read('unstake', event('StakeAdded', moved(11n, 22n)))).toBeNull();
    expect(read('pay', event('StakeRemoved', moved(11n, 22n)))).toBeNull();
    expect(read('stake', event('StakeAdded', moved(11n, 22n), 'other'))).toBeNull();
  });
});
