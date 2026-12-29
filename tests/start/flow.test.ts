import { beforeAll, describe, expect, it, vi } from 'vitest';
import { createAccount, type Account } from '../../src/start/account.ts';
import { type Chain, type Payment, TransactionError } from '../../src/start/chain.ts';
import { finish, LostPayment, payAndCreateKey, readAccount, resume, type Step, UnfinishedPayment } from '../../src/start/flow.ts';
import { type Gateway, GatewayError } from '../../src/start/gateway.ts';
import { UNIT } from '../../src/start/money.ts';

const usd = (n: number) => BigInt(n) * UNIT;
const sleep = async () => {};
let account: Account;
beforeAll(async () => {
  account = await createAccount();
});

const payment = { payer: '5Payer', signer: {}, hotkey: '', quote: { tao: 1n, gamma: usd(10), minimum: usd(9) } } as Payment;

/** A chain and a gateway that behave, with the credit arriving a few polls late. */
function world({ deposit = 0n, spent = 0n, delay = 2 } = {}) {
  const state = { deposit, spent, delay, credited: spent };
  const chain: Chain = {
    genesis: '0x',
    gammaFor: async () => usd(10),
    balance: async () => usd(1),
    fee: async () => 1n,
    payer: async () => null,
    finalized: vi.fn(async () => 100),
    mint: vi.fn(async (_: Payment, onSigned: () => void) => {
      onSigned();
      state.deposit += usd(10);
      return usd(10);
    }),
    deposit: vi.fn(async () => state.deposit),
    spent: async () => state.spent,
    spend: vi.fn(async (_: Account, gamma: bigint) => {
      state.deposit -= gamma;
      state.spent += gamma;
    }),
  };
  const gateway: Gateway = {
    credited: vi.fn(async () => {
      if (state.credited !== state.spent && state.delay-- <= 0) state.credited = state.spent;
      return { credited: state.credited, remaining: state.credited };
    }),
    createKey: vi.fn(async () => 'sk-new'),
    keys: async () => [],
    blockKey: async () => {},
  };
  return { state, chain, gateway };
}

describe('paying', () => {
  it('asks the wallet once and ends with a key', async () => {
    const { chain, gateway } = world();
    const steps: Step[] = [];
    const receipt = await payAndCreateKey({ chain, gateway, sleep, onStep: (s) => steps.push(s) }, account, payment);
    expect(receipt).toEqual({ key: 'sk-new', name: expect.stringMatching(/^web-/), credited: usd(10), remaining: usd(10) });
    expect(steps).toEqual(['wallet', 'payment', 'credit', 'key']);
    expect(chain.mint).toHaveBeenCalledTimes(1);
    expect(chain.spend).toHaveBeenCalledWith(account, usd(10));
  });

  it('takes no payment when the gateway refuses the signature or is down', async () => {
    for (const code of ['clock_or_signature', 'unreachable'] as const) {
      const { chain, gateway } = world();
      gateway.credited = async () => {
        throw new GatewayError(code, 'no');
      };
      await expect(payAndCreateKey({ chain, gateway, sleep }, account, payment)).rejects.toMatchObject({ code });
      expect(chain.mint).not.toHaveBeenCalled();
    }
  });

  it('stops when the visitor declines in the wallet', async () => {
    const { chain, gateway } = world();
    chain.mint = async () => {
      throw new TransactionError('rejected', 'no');
    };
    await expect(payAndCreateKey({ chain, gateway, sleep }, account, payment)).rejects.toMatchObject({
      outcome: 'rejected',
    });
    expect(chain.spend).not.toHaveBeenCalled();
    expect(gateway.createKey).not.toHaveBeenCalled();
  });

  it('goes on when it lost sight of a payment that did arrive', async () => {
    const { state, chain, gateway } = world();
    chain.mint = async () => {
      state.deposit = usd(10);
      throw new TransactionError('unknown', 'lost');
    };
    expect((await payAndCreateKey({ chain, gateway, sleep }, account, payment)).key).toBe('sk-new');
  });

  it('waits for a payment that lands late, and says so', async () => {
    const { state, chain, gateway } = world();
    const notices: string[] = [];
    let polls = 0;
    chain.mint = async () => {
      throw new TransactionError('unknown', 'lost', 164);
    };
    const later = async () => {
      if (++polls === 30) state.deposit = usd(10);
    };
    const receipt = await payAndCreateKey(
      { chain, gateway, sleep: later, onNotice: (text) => notices.push(text) },
      account,
      payment,
    );
    expect(receipt.credited).toBe(usd(10));
    expect(notices[0]).toContain('Do not pay again');
    expect(notices.at(-1)).toBe('');
  });

  it('knows that a lost payment turned into credit by another tab did arrive', async () => {
    const { state, chain, gateway } = world();
    chain.mint = async () => {
      state.spent = usd(10);
      throw new TransactionError('unknown', 'lost', 164);
    };
    expect((await payAndCreateKey({ chain, gateway, sleep }, account, payment)).key).toBe('sk-new');
    expect(chain.spend).not.toHaveBeenCalled();
  });

  it('says nothing was paid once a lost payment can no longer arrive', async () => {
    const { chain, gateway } = world();
    let head = 100;
    chain.finalized = async () => head++;
    chain.mint = async () => {
      throw new TransactionError('unknown', 'lost', 110);
    };
    await expect(payAndCreateKey({ chain, gateway, sleep }, account, payment)).rejects.toMatchObject({
      outcome: 'failed',
      message: expect.stringContaining('Nothing was paid'),
    });
    expect(head).toBeGreaterThan(110);
  });

  it('says not to pay again when it cannot tell', async () => {
    for (const [expires, finalized] of [
      [null, async () => 1_000_000],
      [164, async () => Promise.reject(new Error('disconnected'))],
    ] as const) {
      const { chain, gateway } = world();
      chain.finalized = finalized;
      chain.mint = async () => {
        throw new TransactionError('unknown', 'lost', expires);
      };
      await expect(payAndCreateKey({ chain, gateway, sleep }, account, payment)).rejects.toMatchObject({
        outcome: 'unknown',
        message: expect.stringContaining('Do not pay again'),
      });
    }
  });

  it('accepts a credit the gateway rounded to six decimals', async () => {
    // The chain counts nine. Without a bonus the credit is the payment, rounded, half of the time down.
    for (const [paid, credited] of [
      [10_000_123_456n, 10_000_123_000n],
      [10_000_123_500n, 10_000_124_000n],
      [10_000_122_500n, 10_000_122_000n],
    ]) {
      const { state, chain, gateway } = world();
      chain.mint = async () => (state.deposit = paid);
      gateway.credited = async () => {
        const credit = state.spent ? credited : 0n;
        return { credited: credit, remaining: credit };
      };
      expect((await payAndCreateKey({ chain, gateway, sleep }, account, payment)).key).toBe('sk-new');
      expect((await finish({ chain, gateway, sleep }, account)).key).toBe('sk-new');
    }
  });

  it('does not take older credit for a lost payment', async () => {
    const { state, chain, gateway } = world({ spent: usd(30) });
    chain.finalized = async () => Promise.reject(new Error('disconnected'));
    chain.mint = async () => {
      throw new TransactionError('unknown', 'lost', 164);
    };
    const lost = await payAndCreateKey({ chain, gateway, sleep }, account, payment).catch((error) => error);
    expect(lost).toBeInstanceOf(LostPayment);
    await expect(resume({ chain, gateway, sleep }, account, lost)).rejects.toBeInstanceOf(LostPayment);
    expect(gateway.createKey).not.toHaveBeenCalled();
    state.deposit = usd(10);
    expect((await resume({ chain, gateway, sleep }, account, lost)).credited).toBe(usd(40));
  });

  it('says that a payment is safe whatever fails after it', async () => {
    for (const broken of [
      { createKey: async () => Promise.reject(new GatewayError('refused', 'KubeTEE refused the request (503).')) },
      { createKey: async () => Promise.reject(new Error('Failed WS Request: {"id":1}')) },
    ]) {
      const { chain, gateway } = world();
      Object.assign(gateway, broken);
      const error = await payAndCreateKey({ chain, gateway, sleep }, account, payment).catch((e) => e);
      expect(error.message).toContain('Your payment is safe');
      expect(error.message).not.toContain('WS');
    }
  });

  it('stays with a payment through any number of retries, and waits for its credit', async () => {
    // 15 paid and 15 of bonus before: the old credit alone would pass for the new payment.
    const { state, chain, gateway } = world({ spent: usd(15) });
    let bonus = usd(15);
    let down = false;
    gateway.credited = async () => {
      if (down) throw new GatewayError('unreachable', 'KubeTEE did not answer.');
      const credit = state.delay-- > 0 ? usd(30) : state.spent + bonus;
      return { credited: credit, remaining: credit };
    };
    const spend = chain.spend;
    chain.spend = async (...args) => {
      await spend(...args);
      down = true;
      state.delay = 3;
    };
    let error = await payAndCreateKey({ chain, gateway, sleep }, account, payment).catch((e) => e);
    for (let i = 0; i < 2; i++) {
      expect(error).toBeInstanceOf(UnfinishedPayment);
      expect(error.message).toContain('Your payment is safe');
      error = await finish({ chain, gateway, sleep }, account, error.before).catch((e) => e);
    }
    down = false;
    expect((await finish({ chain, gateway, sleep }, account, error.before)).credited).toBe(usd(40));
    expect(chain.mint).toHaveBeenCalledTimes(1);
  });

  it('waits until the chain shows the payment before it goes on', async () => {
    const { state, chain, gateway } = world({ spent: usd(30) });
    let stale = 3;
    chain.deposit = async () => (state.deposit && stale-- > 0 ? 0n : state.deposit);
    expect((await payAndCreateKey({ chain, gateway, sleep }, account, payment)).credited).toBe(usd(40));
    expect(chain.spend).toHaveBeenCalledWith(account, usd(10));
  });

  it('adds to an account that already has credit and waits for the new part', async () => {
    const { chain, gateway } = world({ spent: usd(30) });
    const receipt = await payAndCreateKey({ chain, gateway, sleep }, account, payment);
    expect(receipt.credited).toBe(usd(40));
  });
});

describe('finishing from the account file', () => {
  it('turns a paid deposit into credit without another payment', async () => {
    const { chain, gateway } = world({ deposit: usd(25) });
    expect((await finish({ chain, gateway, sleep }, account)).credited).toBe(usd(25));
    expect(chain.mint).not.toHaveBeenCalled();
    expect(chain.spend).toHaveBeenCalledWith(account, usd(25));
  });

  it('makes another key when there is credit and nothing to spend', async () => {
    const { chain, gateway } = world({ spent: usd(5) });
    expect((await finish({ chain, gateway, sleep }, account)).key).toBe('sk-new');
    expect(chain.spend).not.toHaveBeenCalled();
  });

  it('goes on when the spend was lost but the deposit is gone', async () => {
    const { state, chain, gateway } = world({ deposit: usd(5) });
    chain.spend = async () => {
      state.deposit = 0n;
      state.spent = usd(5);
      throw new TransactionError('unknown', 'lost');
    };
    expect((await finish({ chain, gateway, sleep }, account)).credited).toBe(usd(5));
  });

  it('waits for a lost spend that lands late, and says so', async () => {
    const { state, chain, gateway } = world({ deposit: usd(5) });
    const notices: string[] = [];
    chain.spend = async () => {
      throw new TransactionError('unknown', 'lost', 164);
    };
    let polls = 0;
    const later = async () => {
      if (++polls !== 5) return;
      state.deposit = 0n;
      state.spent = usd(5);
    };
    const onNotice = (text: string) => notices.push(text);
    expect((await finish({ chain, gateway, sleep: later, onNotice }, account)).credited).toBe(usd(5));
    expect(notices).toEqual([expect.stringContaining('Your payment is safe'), '']);
  });

  it('never says that nothing was paid when only the second step failed', async () => {
    for (const error of [
      new TransactionError('failed', 'The network refused the transaction.'),
      new TransactionError('unknown', 'lost', 50),
    ]) {
      const { chain, gateway } = world({ deposit: usd(5) });
      chain.spend = async () => {
        throw error;
      };
      const stopped = finish({ chain, gateway, sleep }, account);
      await expect(stopped).rejects.toThrow('Your payment is safe');
      await expect(stopped).rejects.not.toThrow('othing was paid');
      expect(gateway.createKey).not.toHaveBeenCalled();
    }
  });

  it('asks for no key when nothing was ever paid', async () => {
    const { chain, gateway } = world();
    await expect(finish({ chain, gateway, sleep }, account)).rejects.toThrow('No payment has reached this account');
    expect(gateway.createKey).not.toHaveBeenCalled();
  });

  it('knows which wallet the account belongs to', async () => {
    const { chain, gateway } = world();
    chain.payer = async () => '5Payer';
    expect((await readAccount({ chain, gateway }, account)).payer).toBe('5Payer');
  });

  it('keeps waiting through a short gateway outage', async () => {
    const { chain, gateway } = world({ deposit: usd(5) });
    const real = gateway.credited;
    let calls = 0;
    gateway.credited = async (signer) => {
      if (++calls === 2) throw new GatewayError('unreachable', 'down');
      return real(signer);
    };
    expect((await finish({ chain, gateway, sleep }, account)).key).toBe('sk-new');
  });

  it('says nothing is lost when the credit is late', async () => {
    const { chain, gateway } = world({ deposit: usd(5), delay: 1000 });
    await expect(finish({ chain, gateway, sleep }, account)).rejects.toThrow('Nothing is lost');
    expect(gateway.createKey).not.toHaveBeenCalled();
  });
});
