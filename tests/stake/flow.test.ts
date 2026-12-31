import { beforeAll, describe, expect, it, vi } from 'vitest';
import { type Account, createAccount } from '../../src/start/account.ts';
import { TransactionError } from '../../src/start/chain.ts';
import { finish, LostPayment, resume, UnfinishedPayment } from '../../src/start/flow.ts';
import { type Gateway, GatewayError } from '../../src/start/gateway.ts';
import { UNIT } from '../../src/start/money.ts';
import type { StakeCall, StakeChain } from '../../src/stake/chain.ts';
import { changeStake, creditOnly, lookAgain, LostChange, payWithStake, type StakeStep } from '../../src/stake/flow.ts';

const units = (n: number) => BigInt(n) * UNIT;
const sleep = async () => {};
const signer = {};
const trade = { pay: units(1), get: units(125), limit: 1n, least: units(120) };
const stake: StakeCall = { kind: 'stake', validator: '5Validator', trade };
const unstake: StakeCall = { ...stake, kind: 'unstake' };
let account: Account;
beforeAll(async () => {
  account = await createAccount();
});

/** A chain and a gateway that behave. `lost` loses the connection right after the signature. */
function world({ shares = 100n, deposit = 0n, spent = 0n, lost = false, expires = 164 as number | null, lands = true } = {}) {
  const state = { shares, deposit, spent, head: 100, burned: 0n };
  const change = (call: StakeCall) => {
    if (call.kind === 'stake') state.shares += 50n;
    if (call.kind === 'unstake') state.shares -= 50n;
    if (call.kind === 'pay') {
      state.shares -= 5n;
      state.burned += call.alpha;
      state.deposit += call.quote.gamma;
    }
  };
  const base = {
    genesis: '0x',
    finalized: vi.fn(async () => (state.head += 10)),
    mint: vi.fn(async () => Promise.reject(new Error('never with TAO'))),
    deposit: async () => state.deposit,
    spent: async () => state.spent,
    payer: async () => null,
    spend: vi.fn(async (_: Account, gamma: bigint) => {
      state.deposit -= gamma;
      state.spent += gamma;
    }),
  };
  const send = vi.fn(async (_payer: string, _signer: unknown, call: StakeCall, onSigned: () => void) => {
    onSigned();
    if (lands) change(call);
    if (lost) throw new TransactionError('unknown', 'lost', expires);
    return call.kind === 'pay' ? call.quote.gamma : call.trade.get;
  });
  const holdings = async () => ({ now: new Map([['5Validator', { mine: state.shares }]]) });
  const chain = { base, send, holdings, shares: async () => state.shares } as unknown as StakeChain;
  const gateway = {
    credited: vi.fn(async () => ({ credited: state.spent, remaining: state.spent })),
    createKey: vi.fn(async () => 'sk-new'),
  } as unknown as Gateway;
  return { state, chain, gateway, send, base, change };
}

describe('staking and unstaking', () => {
  it('asks the wallet once and tells what was received', async () => {
    for (const call of [stake, unstake]) {
      const { chain, send } = world();
      const steps: StakeStep[] = [];
      const got = await changeStake({ chain, sleep, onStep: (step) => steps.push(step) }, '5Payer', signer, call);
      expect(got).toBe(units(125));
      expect(steps).toEqual(['wallet', 'payment']);
      expect(send).toHaveBeenCalledTimes(1);
    }
  });

  it('passes on a refusal of the wallet or of the chain, and does not look for anything', async () => {
    for (const outcome of ['rejected', 'failed'] as const) {
      const { chain, send, base } = world();
      send.mockRejectedValue(new TransactionError(outcome, 'The price moved too much.'));
      await expect(changeStake({ chain, sleep }, '5Payer', signer, stake)).rejects.toMatchObject({ outcome });
      expect(base.finalized).not.toHaveBeenCalled();
    }
  });

  it('finds a transaction it lost sight of, and never sends another', async () => {
    for (const call of [stake, unstake]) {
      const { chain, send } = world({ lost: true });
      const notices: string[] = [];
      const onNotice = (text: string) => notices.push(text);
      expect(await changeStake({ chain, sleep, onNotice }, '5Payer', signer, call)).toBeNull();
      expect(send).toHaveBeenCalledTimes(1);
      expect(notices).toEqual([expect.stringContaining('Do not send it again'), '']);
    }
  });

  it('waits for one that lands late', async () => {
    const { chain, change } = world({ lost: true, lands: false, expires: 1000 });
    let polls = 0;
    const later = async () => void (++polls === 20 && change(stake));
    expect(await changeStake({ chain, sleep: later }, '5Payer', signer, stake)).toBeNull();
    expect(polls).toBe(20);
  });

  it('says that nothing changed only once it can no longer arrive', async () => {
    const { state, chain } = world({ lost: true, lands: false });
    await expect(changeStake({ chain, sleep }, '5Payer', signer, stake)).rejects.toMatchObject({
      outcome: 'failed',
      message: expect.stringContaining('Nothing was staked'),
    });
    expect(state.head).toBeGreaterThanOrEqual(164);
  });

  it('says not to send again when it cannot tell, and can look again', async () => {
    const { chain, send, change } = world({ lost: true, lands: false, expires: null });
    const lost = await changeStake({ chain, sleep }, '5Payer', signer, stake).catch((error) => error);
    expect(lost).toBeInstanceOf(LostChange);
    expect(lost.message).toContain('Do not send it again');
    await expect(lookAgain({ chain, sleep }, lost)).rejects.toBe(lost);
    change(stake);
    expect(await lookAgain({ chain, sleep }, lost)).toBeNull();
    expect(send).toHaveBeenCalledTimes(1);
  });
});

describe('paying with rewards', () => {
  const pay = () =>
    ({
      kind: 'pay',
      validator: '5Validator',
      account: account.address,
      alpha: units(7),
      quote: { tao: 0n, gamma: units(9), minimum: units(8) },
    }) as StakeCall & { kind: 'pay' };

  it('burns the SN90, turns it into credit and makes no key', async () => {
    const { state, chain, gateway, base } = world();
    const steps: StakeStep[] = [];
    const receipt = await payWithStake({ chain, gateway, sleep, onStep: (step) => steps.push(step) }, '5Payer', signer, account, pay(), 100n);
    expect(receipt).toMatchObject({ credited: units(9), remaining: units(9) });
    expect(state.burned).toBe(units(7));
    expect(base.spend).toHaveBeenCalledWith(account, units(9));
    expect(base.mint).not.toHaveBeenCalled();
    expect(gateway.createKey).not.toHaveBeenCalled();
    expect(steps).toEqual(['wallet', 'payment', 'credit']);
  });

  it('burns nothing when the gateway is down', async () => {
    const { chain, gateway, send } = world();
    gateway.credited = async () => Promise.reject(new GatewayError('unreachable', 'down'));
    await expect(payWithStake({ chain, gateway, sleep }, '5Payer', signer, account, pay(), 100n)).rejects.toMatchObject({ code: 'unreachable' });
    expect(send).not.toHaveBeenCalled();
  });

  it('refuses a payment into another account than the opened one', async () => {
    const { chain, gateway, send } = world();
    await expect(
      payWithStake({ chain, gateway, sleep }, '5Payer', signer, account, { ...pay(), account: '5Other' }, 100n),
    ).rejects.toThrow('another account');
    expect(send).not.toHaveBeenCalled();
  });

  it('does not ask the wallet when another tab has paid since: neither before its credit step nor after', async () => {
    for (const paid of [{ shares: 95n, deposit: units(9) }, { shares: 100n, deposit: units(9) }, { shares: 95n, spent: units(9) }]) {
      const { chain, gateway, send } = world(paid);
      const again = payWithStake({ chain, gateway, sleep }, '5Payer', signer, account, pay(), 100n);
      await expect(again).rejects.toThrow(paid.deposit ? /waits to become credit.*Nothing was paid/ : /stake has changed.*Nothing was paid/);
      expect(send).not.toHaveBeenCalled();
    }
  });

  it('goes on with a payment it lost sight of, and burns once', async () => {
    const { state, chain, gateway, send } = world({ lost: true });
    expect((await payWithStake({ chain, gateway, sleep }, '5Payer', signer, account, pay(), 100n)).credited).toBe(units(9));
    expect(send).toHaveBeenCalledTimes(1);
    expect(state.burned).toBe(units(7));
  });

  it('says not to pay again when it cannot tell, and finishes when the payment shows', async () => {
    const { chain, gateway, send, change } = world({ lost: true, lands: false, expires: null });
    const services = creditOnly({ chain, gateway, sleep });
    const lost = await payWithStake({ chain, gateway, sleep }, '5Payer', signer, account, pay(), 100n).catch((error) => error);
    expect(lost).toBeInstanceOf(LostPayment);
    expect(lost.message).toContain('Do not pay again');
    change(pay());
    expect((await resume(services, account, lost)).credited).toBe(units(9));
    expect(send).toHaveBeenCalledTimes(1);
    expect(gateway.createKey).not.toHaveBeenCalled();
  });

  it('says that the payment is safe when a later step fails, and finishes without another one', async () => {
    const { chain, gateway, base, send } = world();
    const spend = base.spend.getMockImplementation()!;
    base.spend.mockRejectedValue(new TransactionError('failed', 'The network refused the transaction.'));
    const error = await payWithStake({ chain, gateway, sleep }, '5Payer', signer, account, pay(), 100n).catch((e) => e);
    expect(error).toBeInstanceOf(UnfinishedPayment);
    expect(error.message).toContain('Your payment is safe');
    base.spend.mockImplementation(spend);
    expect((await finish(creditOnly({ chain, gateway, sleep }), account, error.before)).credited).toBe(units(9));
    expect(send).toHaveBeenCalledTimes(1);
  });
});
