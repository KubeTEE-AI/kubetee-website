import { beforeAll, describe, expect, it, vi } from 'vitest';
import { createAccount, type Account } from '../../src/start/account.ts';
import { type Chain, type Payment, TransactionError } from '../../src/start/chain.ts';
import { finish, payAndCreateKey, type Step } from '../../src/start/flow.ts';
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
    mint: vi.fn(async (_: Payment, onSent: () => void) => {
      onSent();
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
  };
  return { state, chain, gateway };
}

describe('paying', () => {
  it('asks the wallet once and ends with a key', async () => {
    const { chain, gateway } = world();
    const steps: Step[] = [];
    const receipt = await payAndCreateKey({ chain, gateway, sleep, onStep: (s) => steps.push(s) }, account, payment);
    expect(receipt).toEqual({ key: 'sk-new', credited: usd(10), remaining: usd(10) });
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

  it('says not to pay again when it cannot tell', async () => {
    const { chain, gateway } = world();
    chain.mint = async () => {
      throw new TransactionError('unknown', 'lost');
    };
    await expect(payAndCreateKey({ chain, gateway, sleep }, account, payment)).rejects.toThrow('Do not pay again');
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
