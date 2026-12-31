// What the page suggests to pay with, visit after visit. Only the chain remembers what was paid before.
import { describe, expect, it } from 'vitest';
import { offer } from '../../src/stake/amounts.ts';
import { goOn, history, outOfDate, type Point, present, unused } from '../../src/stake/rewards.ts';
import { DAY, type DayState, fakeArchive, GENESIS, keys } from './fake-archive.ts';

const sn90 = (n: number) => BigInt(Math.round(n * 1e9));
const [VALIDATOR, ME] = ['5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE', '5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY'];
const config = { day: DAY, genesis: GENESIS, sleep: async () => {} };
const LIMIT = Object.assign(new Error('limit exceeded'), { code: -32004 });

/**
 * A wallet with 1,000 SN90 on a validator whose pool grows by 0.25% a day. It moves SN90 at the end of a
 * day: more than 0 stakes, less than 0 pays or unstakes. The chain does not tell those two apart.
 */
function wallet() {
  const ONE = 10n ** 18n;
  let [alpha, all, mine, sent, block] = [sn90(5000), 5000n * ONE, 1000n * ONE, 0, 0];
  const days: DayState[] = [];
  const counts: number[] = [];
  const got: bigint[] = [];
  const write = () => {
    days[days.length - 1] = { [VALIDATOR]: { alpha, shares: [all, -18], ...(mine ? { mine: [mine, -18] as [bigint, number] } : {}) } };
    counts[days.length - 1] = sent;
  };
  const story = {
    /** Lets days go by. */
    wait(n: number) {
      for (let i = 0; i < n; i++) {
        const before = (mine * alpha) / all;
        if (days.length) alpha += alpha / 400n;
        got.push((mine * alpha) / all - before);
        days.push({});
        write();
      }
      return story;
    },
    /** Each number is one transaction. */
    move(...amounts: bigint[]) {
      for (const amount of amounts) {
        const shares = (amount * all) / alpha;
        [alpha, all, mine, sent] = [alpha + amount, all + shares, mine + shares, sent + 1];
      }
      write();
      return story;
    },
    /** Shares that come without a transaction of the wallet. */
    come(amount: bigint) {
      story.move(amount);
      sent--;
      write();
      return story;
    },
    /** A day on which all of the stake leaves in the first hour and comes back in the last one. */
    dayWithout() {
      const amount = story.staked();
      [alpha, all, mine] = [alpha - amount, all - mine, 0n];
      story.wait(1);
      sent++;
      return story.move(amount);
    },
    /** A transaction that has nothing to do with this stake. */
    other() {
      sent++;
      write();
      return story;
    },
    staked: () => (mine * alpha) / all,
    /** What the last 30 days really brought. */
    received: () => got.slice(-30).reduce((sum, one) => sum + one, 0n),
    /** A new visit: everything is read again. `refuses` tells after how many old days the archive node does. */
    async visit(refuses = Infinity) {
      const archive = fakeArchive(ME, days, GENESIS, (day) => counts[day]);
      let reads = 0;
      const send = (method: string, params: unknown[]) =>
        method === 'state_queryStorageAt' && ++reads > refuses ? Promise.reject(LIMIT) : archive.send(method, params);
      const rewards = await history({ archive: { send }, live: archive, file: async () => null }, keys, config).rewards(ME, [VALIDATOR]);
      return { rewards, offer: () => offer(rewards, VALIDATOR, story.staked()) };
    },
    /** What the page reads between two visits, from any node. */
    async now() {
      const archive = fakeArchive(ME, days, GENESIS, (day) => counts[day]);
      const now = await present(archive, keys, ME, [VALIDATOR]);
      now.get(VALIDATOR)!.at.setSeconds(++block); // some blocks after the one of the visit
      return now;
    },
  };
  return story.wait(31);
}
const near = (a: bigint, b: bigint, by = sn90(0.2)) => {
  expect(a).toBeLessThanOrEqual(b);
  expect(a).toBeGreaterThan(b - by);
};

describe('a payment is not suggested twice', () => {
  it('suggests all rewards of 30 days before the first payment', async () => {
    const me = wallet();
    const { amount, hint } = (await me.visit()).offer();
    near(amount!, me.received());
    expect(hint).toBe(
      `Your rewards with this validator in the last 30 days, less what you already paid or unstaked: ${Number(amount) / 1e9} SN90.` +
        ' If SN90 came into this stake on the day of a payment, from another wallet, through a proxy or in the same transaction, this page cannot see that payment.',
    );
  });

  it('suggests nothing on a new visit after they were paid with', async () => {
    const me = wallet();
    const { amount } = (await me.visit()).offer();
    me.move(-amount!);
    const after = (await me.visit()).offer();
    expect(after.amount).toBeNull();
    expect(after.hint).toContain('Nothing is left of your rewards with this validator in the last 30 days');
  });

  it('two payments and a new visit between them: the second suggests only the rest, a third nothing', async () => {
    const me = wallet();
    const all = (await me.visit()).offer().amount!;
    me.move(-all / 3n).wait(1);
    const rest = (await me.visit()).offer().amount!;
    // One more day of rewards came, and the oldest one left the 30 days.
    near(rest, me.received() - all / 3n);
    me.move(-rest).wait(1);
    const third = (await me.visit()).offer().amount ?? 0n;
    expect(all / 3n + rest + third).toBeLessThanOrEqual(me.received() + sn90(3)); // the day after each payment
    expect(third).toBeLessThan(sn90(3));
  });

  it('suggests the rewards that came after a payment of all before', async () => {
    const me = wallet();
    me.move(-(await me.visit()).offer().amount!);
    const before = me.staked();
    me.wait(14);
    near((await me.visit()).offer().amount!, me.staked() - before);
  });

  it('never burns more than the rewards, however often each suggestion is taken, and misses little', async () => {
    for (const every of [1, 4, 9, 30]) {
      const me = wallet();
      let [paid, real] = [0n, me.received()];
      for (let day = 0; day <= 90; day += every) {
        const amount = (await me.visit()).offer().amount!;
        me.move(-amount);
        paid += amount;
        expect(paid).toBeLessThanOrEqual(real);
        expect(paid).toBeGreaterThan((real * 97n) / 100n);
        const before = me.staked();
        me.wait(every);
        real += me.staked() - before;
      }
    }
  });

  it('stake, partial unstake, new visit: what was unstaked is taken off too', async () => {
    const me = wallet().move(sn90(200)).wait(3).move(sn90(-20)).wait(3);
    const { amount } = (await me.visit()).offer();
    near(amount!, me.received() - sn90(20), sn90(3));
    // More than the rewards: nothing of them is left, and later rewards count again.
    me.move(sn90(-500));
    expect((await me.visit()).offer().amount).toBeNull();
    const before = me.staked();
    me.wait(2);
    near((await me.visit()).offer().amount!, me.staked() - before);
  });

  it('takes it off at the price of the day, not of 30 days ago', async () => {
    const me = wallet().wait(5);
    me.move(sn90(-30)).wait(1);
    const { rewards } = await me.visit();
    const { left } = unused(rewards.points.get(VALIDATOR)!)!;
    expect(left).toBeLessThanOrEqual(rewards.of.get(VALIDATOR)! - sn90(30) + 1n);
    expect(left).toBeGreaterThan(rewards.of.get(VALIDATOR)! - sn90(30.2));
  });
});

describe('a stake can hide a payment of the same day', () => {
  // The shares tell only the difference. More was staked than paid, or less, or as much.
  it.each([500, 40, 74.9])('payment and stake of %d SN90 on one day: only later rewards are suggested', async (stake) => {
    const me = wallet();
    const paid = (await me.visit()).offer().amount!;
    me.move(-paid, sn90(stake));
    const { amount, hint } = (await me.visit()).offer();
    expect(amount).toBeNull();
    expect(hint).toContain('31 December 2026');
    me.wait(4);
    const later = (await me.visit()).offer();
    const four = me.staked() - (me.staked() * 400n ** 4n) / 401n ** 4n;
    near(later.amount!, four);
    expect(later.hint).toMatch(/Only rewards after 31 December 2026 count here: this page cannot tell how much of the earlier ones you already used/);
  });
  it('one transaction that day hides nothing: all rewards are suggested', async () => {
    const me = wallet().move(sn90(100)).wait(1);
    const { amount, hint } = (await me.visit()).offer();
    near(amount!, me.received(), sn90(0.5));
    expect(hint).not.toContain('Only rewards after');
  });
  it('other transactions on a day without a change of this stake do not matter', async () => {
    const me = wallet().other().other().other().wait(1);
    near((await me.visit()).offer().amount!, me.received());
  });
});

describe('a stake that was gone for a part of a day', () => {
  // The ends of such a day look like those of any other: only the number of transactions tells.
  it.each([1, 14])('is not counted for the day, %d days long', async (days) => {
    const me = wallet();
    for (let day = 0; day < days; day++) me.dayWithout();
    const { rewards, offer } = await me.visit();
    expect(rewards.total).toBeLessThanOrEqual(me.received());
    if (days === 1) near(rewards.total, me.received());
    expect(offer().amount ?? 0n).toBeLessThanOrEqual(me.received());
  });
});

describe('shares that grow by themselves, as those of a validator\'s owner', () => {
  it('can hide a payment too: only rewards after it are suggested', async () => {
    const me = wallet();
    for (let day = 0; day < 6; day++) me.wait(1).come(sn90(20));
    const all = (await me.visit()).offer().amount!;
    expect(all).toBeGreaterThan(0n);
    me.wait(1).come(sn90(20)).move(-sn90(15)); // 5 more than before, and one transaction
    expect((await me.visit()).offer().amount).toBeNull();
    me.wait(1).come(sn90(20));
    expect((await me.visit()).offer().amount).toBeLessThan(sn90(4)); // one day
  });
});

describe('when the archive node refuses partway', () => {
  it('suggests nothing when it cannot tell what was paid, and says so', async () => {
    const me = wallet().wait(2);
    me.move(-sn90(50)).wait(1).move(sn90(300)).wait(1);
    const { amount, hint } = (await me.visit(3)).offer();
    expect(amount).toBeNull();
    expect(hint).toBe(
      'The chain could not be read on enough days to know what you already paid or unstaked, so no amount is suggested. Try again later.',
    );
    // With all days it can.
    expect((await me.visit()).offer().amount).toBeGreaterThan(sn90(20));
  });
  it('still knows a single payment, because it is the only transaction', async () => {
    const me = wallet().wait(2).move(-sn90(30)).wait(1);
    const { amount } = (await me.visit(3)).offer();
    expect(amount).toBeGreaterThan(sn90(20));
    expect(amount).toBeLessThan(me.received() - sn90(30));
  });
});

describe('during one visit', () => {
  it('goes on from what the chain says now: two payments, and the rest after each', async () => {
    const me = wallet();
    const visit = await me.visit();
    const all = visit.offer().amount!;
    const news = async () => goOn(visit.rewards, await me.now());
    await news();
    expect(visit.offer().amount).toBe(all); // nothing happened
    me.move(-sn90(20));
    await news();
    near(visit.offer().amount!, all - sn90(20), sn90(0.001));
    me.move(-sn90(30));
    await news();
    near(visit.offer().amount!, all - sn90(50), sn90(0.001));
    me.move(-visit.offer().amount!);
    await news();
    expect(visit.offer().amount).toBeNull();
  });
  it('shows the rewards of now next to what is left of them', async () => {
    const me = wallet();
    const { rewards, offer } = await me.visit();
    const [before, { from }] = [rewards.total, rewards];
    me.wait(1);
    const now = await me.now();
    goOn(rewards, now);
    near(rewards.total, before + me.staked() / 401n, 10n);
    expect(rewards.of).toEqual(new Map([[VALIDATOR, rewards.total]]));
    expect(rewards).toMatchObject({ from, to: now.get(VALIDATOR)!.at });
    expect(offer().amount).toBe(rewards.total - (rewards.total % 100_000n));
  });
  it('reads everything again when these are not the last 30 days any more, once an hour at most', async () => {
    const [HOUR, DAY_MS] = [3_600_000, 86_400_000];
    const { rewards } = await wallet().visit();
    const after = (days: number, ms: number) => {
      const read = new Date(rewards.from.getTime() + days * DAY_MS);
      return outOfDate({ ...rewards, read, to: new Date(read.getTime() + ms) });
    };
    // With the daily file a reading covers a part of a day less.
    expect(after(29.5, 0)).toBe(false);
    expect(after(29.5, 11 * HOUR)).toBe(false);
    expect(after(29.5, 13 * HOUR)).toBe(true);
    // Without it, a little more when the chain was slow.
    expect(after(30.1, 0)).toBe(false);
    expect(after(30.1, HOUR / 2)).toBe(false);
    expect(after(30.1, 2 * HOUR)).toBe(true);
  });
  it('does not take an old answer for news', async () => {
    const me = wallet();
    const old = await me.now();
    me.wait(1).move(-sn90(20));
    const visit = await me.visit();
    const { amount } = visit.offer();
    goOn(visit.rewards, old);
    expect(visit.offer().amount).toBe(amount);
  });
});

describe('without a figure', () => {
  it('says so and suggests nothing', () => {
    expect(offer('reading', VALIDATOR, sn90(100))).toEqual({ amount: null, hint: 'Reading the rewards of the last 30 days…' });
    expect(offer(null, VALIDATOR, sn90(100))).toEqual({
      amount: null,
      hint: 'The rewards of the last 30 days are not available, so no amount is suggested.',
    });
  });
  it('has nothing to suggest for a validator that the wallet did not use before', async () => {
    const { rewards } = await wallet().visit();
    expect(offer(rewards, ME, sn90(100)).amount).toBeNull();
  });
  it('never suggests all that is staked there', async () => {
    const { rewards } = await wallet().visit();
    const { amount } = offer(rewards, VALIDATOR, sn90(1000));
    for (const staked of [amount!, amount! / 2n]) {
      expect(offer(rewards, VALIDATOR, staked)).toEqual({ amount: null, hint: expect.stringContaining('all that is staked there') });
    }
  });
  it('does not suggest what the chain takes for too little to pay with', async () => {
    const { rewards } = await wallet().visit();
    const { amount } = offer(rewards, VALIDATOR, sn90(1000));
    expect(offer(rewards, VALIDATOR, sn90(1000), amount! - 1n).amount).toBe(amount);
    for (const tooSmall of [amount!, amount! + 1n]) {
      expect(offer(rewards, VALIDATOR, sn90(1000), tooSmall)).toEqual({
        amount: null,
        hint: expect.stringMatching(/less what you already paid or unstaked: [\d.]+ SN90\. That is too little for a payment/),
      });
    }
  });
  it('takes a pool that was emptied for a stake that is gone', () => {
    const point = (daysAgo: number, epoch: bigint, mine: number, sent: bigint): Point => ({
      at: new Date(Date.UTC(2026, 11, 31 - daysAgo)), daysAgo, epoch, sent, alpha: sn90(1000 + 100 * (30 - daysAgo)), shares: 1000n, mine: BigInt(mine),
    });
    expect(unused([point(30, 1n, 100, 0n), point(2, 1n, 100, 0n), point(1, 2n, 100, 1n)])).toMatchObject({ left: 0n });
  });
});
