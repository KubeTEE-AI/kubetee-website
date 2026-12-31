import { beforeAll, describe, expect, it } from 'vitest';
import { u8aToHex } from '@polkadot/util';
import { cryptoWaitReady, signatureVerify } from '@polkadot/util-crypto';
import { Keyring } from '@polkadot/keyring';
import { createAccount, encryptAccount, openAccount } from '../../src/start/account.ts';
import { buildPayload, freshNonce, signRequest } from '../../src/start/btauth.ts';
import { contentSecurityPolicy, startConfig } from '../../src/start/config.ts';
import { gatewayClient, keyAlias } from '../../src/start/gateway.ts';
import { bonusFor, formatUnits, formatUsd, parseUnits, quoteForUsd, UNIT } from '../../src/start/money.ts';
import { distinctWallets, usableAccounts, walletLabel } from '../../src/start/wallet.ts';
import { localGateway } from './local-gateway.ts';

const SERVICE = '5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE';
const usd = (n: number) => BigInt(n) * UNIT;
beforeAll(() => cryptoWaitReady());

describe('configuration', () => {
  it('builds no page unless asked', () => {
    expect(startConfig({})).toBeNull();
    expect(startConfig({ PUBLIC_START_PAGE: '' })).toBeNull();
    expect(() => startConfig({ PUBLIC_START_PAGE: 'prod' })).toThrow();
  });
  it('points each mode at its own gateway, and local settings cannot reach the others', () => {
    expect(startConfig({ PUBLIC_START_PAGE: 'staging' })!.gateway).toBe('https://staging-llm.kubetee.ai');
    const production = startConfig({ PUBLIC_START_PAGE: 'production', PUBLIC_START_SERVICE: 'other' })!;
    expect(production.gateway).toBe('https://llm.kubetee.ai');
    expect(production.service).toBe(SERVICE);
  });
  it('lets the page reach the chain and the gateway only', () => {
    const policy = contentSecurityPolicy(startConfig({ PUBLIC_START_PAGE: 'staging' })!);
    expect(policy).toContain("default-src 'none'");
    expect(policy).toContain(
      'connect-src https://staging-llm.kubetee.ai wss://entrypoint-finney.opentensor.ai:443;',
    );
    expect(policy).not.toMatch(/script-src[^;]*(unsafe-inline|https?:|'unsafe-eval')/);
  });
});

describe('money', () => {
  it('reads and writes exact amounts', () => {
    expect(parseUnits('12.5')).toBe(12_500_000_000n);
    for (const bad of ['', '0', '-1', '1e3', '1,5', '1.0000000001', 'abc']) expect(parseUnits(bad)).toBeNull();
    expect(formatUnits(58_731_000n)).toBe('0.058731');
    expect(formatUnits(usd(3))).toBe('3');
    expect(formatUsd(9_999_999_999n)).toBe('$9.99');
  });
  it('finds the TAO for an amount in dollars on a pool that moves', async () => {
    // Constant product pool, 3000 TAO deep, 170 USD per TAO.
    const pool = async (tao: bigint) => (tao * 170n * 3000n * UNIT) / (3000n * UNIT + tao);
    for (const amount of [5, 10, 100, 500]) {
      const quote = await quoteForUsd(usd(amount), pool);
      expect(quote.gamma).toBeGreaterThanOrEqual(usd(amount));
      expect(quote.gamma).toBeLessThanOrEqual((usd(amount) * 1001n) / 1000n);
      expect(quote.tao % 1000n).toBe(0n);
    }
  });
  it('signs for at least 95% of the quote, to the last unit', async () => {
    for (const [gamma, minimum] of [
      [10_000_000_000n, 9_500_000_000n],
      [10_000_000_001n, 9_500_000_001n], // 95% is 9,500,000,000.95: never less than that
      [10_000_000_020n, 9_500_000_019n],
      [500_000_000_000n, 475_000_000_000n],
    ]) {
      const quote = await quoteForUsd((gamma / UNIT) * UNIT, async () => gamma);
      expect(quote).toMatchObject({ gamma, minimum });
    }
  });
  it('gives up on a price that never settles', async () => {
    let n = 0n;
    await expect(quoteForUsd(usd(20), async (tao) => tao * (++n % 2n ? 100n : 300n))).rejects.toThrow('stable price');
    await expect(quoteForUsd(usd(10), async () => 0n)).rejects.toThrow('stable price');
  });
  it('promises no more bonus than the rule gives', () => {
    const during = Date.parse('2026-12-31T23:29:59Z');
    expect(bonusFor(usd(10), 0n, during)).toBe(usd(10));
    expect(bonusFor(usd(400), usd(300), during)).toBe(usd(200));
    expect(bonusFor(usd(10), usd(600), during)).toBe(0n);
    // It counts when the credit is added, some time after the payment: promise none near the end.
    expect(bonusFor(usd(10), 0n, during + 1000)).toBe(0n);
  });
});

describe('btauth/1', () => {
  const request = {
    method: 'POST' as const,
    target: '/generate?stream=false',
    body: '{"prompt": "hello"}',
    receiver: '5FHneW46xGXgs5mUiveU4sbTyGBzmstUspZC92UhjJM694ty',
    nonce: 1752076800000000000n,
  };
  it('signs the golden payload of the Bittensor guide', () => {
    const alice = new Keyring({ type: 'sr25519', ss58Format: 42 }).addFromUri('//Alice');
    const payload = buildPayload(request, alice.address);
    expect(payload).toBe(
      [
        'btauth/1',
        'sr25519',
        'POST',
        '/generate?stream=false',
        '341c57448e531310fbbe83f44cea2a5e838bd9e8a6b82b269f01d0dbbc23c3cc',
        '1752076800000000000',
        '5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY',
        '5FHneW46xGXgs5mUiveU4sbTyGBzmstUspZC92UhjJM694ty',
      ].join('\n'),
    );
    const headers = signRequest(request, alice);
    expect(signatureVerify(payload, headers['X-Bittensor-Signature'], alice.address)).toMatchObject({
      isValid: true,
      isWrapped: false,
    });
    expect(headers['X-Bittensor-Nonce']).toBe('1752076800000000000');
  });
  it('makes nonces in the current millisecond', () => {
    const nonce = freshNonce(1_752_076_800_000);
    expect(nonce / 1_000_000n).toBe(1_752_076_800_000n);
  });
});

describe('account file', () => {
  it('opens with its password and with nothing else, and shows no secret', async () => {
    const account = await createAccount();
    const file = encryptAccount(account, 'correct horse');
    expect((await openAccount(file, 'correct horse')).address).toBe(account.address);
    await expect(openAccount(file, 'wrong horse!')).rejects.toThrow('Wrong password');
    await expect(openAccount('{}', 'correct horse')).rejects.toThrow('not a KubeTEE account file');
    expect(JSON.parse(file).encoding.type).toEqual(['scrypt', 'xsalsa20-poly1305']);
    expect(() => encryptAccount(account, 'short')).toThrow('at least');
  });
  it('still signs after the file was made', async () => {
    const account = await createAccount();
    encryptAccount(account, 'correct horse');
    expect(signatureVerify('x', u8aToHex(account.sign('x')), account.address).isValid).toBe(true);
  });
  it("refuses the file of the visitor's own wallet before it asks for the password", async () => {
    const mine = (await createAccount()) as any;
    const file = JSON.parse(encryptAccount(mine, 'correct horse'));
    file.meta.name = 'My main wallet';
    const refused = openAccount(JSON.stringify(file), 'correct horse');
    await expect(refused).rejects.toThrow('not a KubeTEE account file');
    // A wallet may have renamed a KubeTEE account, so the text says how to get it back.
    await expect(refused).rejects.toThrow('name it \u201cKubeTEE account\u201d there');
  });
  it('refuses a file whose address was changed', async () => {
    const [mine, other] = [await createAccount(), await createAccount()];
    const file = JSON.parse(encryptAccount(mine, 'correct horse'));
    file.address = other.address;
    await expect(openAccount(JSON.stringify(file), 'correct horse')).rejects.toThrow();
  });
});

describe('gateway', () => {
  it('reads a balance and makes a key with signatures the gateway accepts', async () => {
    const account = await createAccount();
    const { fetcher } = localGateway({ receiver: SERVICE, spent: async () => usd(10) });
    const gateway = gatewayClient('https://gateway.test', SERVICE, fetcher);
    expect(await gateway.credited(account)).toEqual({ credited: usd(20), remaining: usd(20) });
    expect(await gateway.createKey(account, 'web-1')).toBe('sk-local-test-web-1');
  });
  it('rounds the credit in the test gateway as the real one does', async () => {
    const account = await createAccount();
    const paid = async (units: bigint) => {
      const { fetcher } = localGateway({ receiver: SERVICE, spent: async () => units, bonus: false });
      return (await gatewayClient('https://g.test', SERVICE, fetcher).credited(account)).credited;
    };
    expect(await paid(10_000_123_456n)).toBe(10_000_123_000n);
    expect(await paid(10_000_122_500n)).toBe(10_000_122_000n);
    expect(await paid(10_000_123_500n)).toBe(10_000_124_000n);
  });
  it('lists the keys of an account and blocks one', async () => {
    const account = await createAccount();
    const { fetcher } = localGateway({ receiver: SERVICE, spent: async () => usd(10) });
    const gateway = gatewayClient('https://g.test', SERVICE, fetcher);
    expect(await gateway.keys(account)).toEqual([]);
    await gateway.createKey(account, 'web-1');
    await gateway.createKey(account, 'web-2');
    const [one, two] = await gateway.keys(account);
    expect([one.name, one.blocked, two.name]).toEqual(['web-1', false, 'web-2']);
    await gateway.blockKey(account, one.id);
    expect((await gateway.keys(account)).map(({ blocked }) => blocked)).toEqual([true, false]);
  });
  it('explains the refusals a visitor can meet', async () => {
    const account = await createAccount();
    for (const [status, code, text] of [
      [401, 'unknown_account', 'No payment has reached'],
      [429, 'limit_reached', 'as many keys'],
      [429, 'rate_limited', 'ten minutes'],
      [503, 'unavailable', '503'],
    ] as const) {
      const fetcher = (async () => Response.json({ error: { code } }, { status })) as typeof fetch;
      await expect(gatewayClient('https://g.test', SERVICE, fetcher).createKey(account, 'a')).rejects.toThrow(text);
    }
  });
  it('names the clock when the signature is refused', async () => {
    const account = await createAccount();
    const { fetcher } = localGateway({ receiver: SERVICE, spent: async () => 0n, now: () => Date.now() + 60_000 });
    await expect(gatewayClient('https://g.test', SERVICE, fetcher).credited(account)).rejects.toMatchObject({
      code: 'clock_or_signature',
    });
  });
  it('sends no cookies or referrer and follows no redirect', async () => {
    const account = await createAccount();
    let sent: RequestInit = {};
    const fetcher = (async (_: string, init: RequestInit) => {
      sent = init;
      return Response.json({ key: 'sk-x' });
    }) as typeof fetch;
    await gatewayClient('https://g.test', SERVICE, fetcher).createKey(account, 'a');
    expect(sent).toMatchObject({ credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error', cache: 'no-store' });
  });
  it('rejects a reply that is no key, and a balance of someone else', async () => {
    const account = await createAccount();
    const answer = (value: unknown) =>
      gatewayClient('https://g.test', SERVICE, (async () => Response.json(value)) as typeof fetch);
    await expect(answer({ key: '<b>sk-x</b>' }).createKey(account, 'a')).rejects.toMatchObject({ code: 'refused' });
    await expect(
      answer({ hotkey: SERVICE, credited_usd: '1', remaining_usd: '1' }).credited(account),
    ).rejects.toMatchObject({ code: 'refused' });
  });
  it('names keys within what the gateway allows', () => {
    expect(keyAlias(new Date('2026-12-24T12:00:00Z'))).toMatch(/^web-261224-[0-9a-f]{4}$/);
  });
});

describe('wallets', () => {
  it('lists a phone wallet that also answers as polkadot-js once, by its own name', () => {
    const [one, other] = [{ enable: async () => null as any }, { enable: async () => null as any }];
    expect(distinctWallets({ 'polkadot-js': one, 'nova-wallet': one })).toEqual(['nova-wallet']);
    expect(distinctWallets({ 'polkadot-js': one, talisman: other, broken: {} })).toEqual(['polkadot-js', 'talisman']);
  });
  // The names in frontend/lib/wallet-extensions.ts of latent-to/taoapp, and the one this page had.
  const TAO_COM = [
    '@opentensor/bittensor-extension',
    '@Opentensor/Bittensor Extension',
    'Opentensor/Bittensor Extension',
    'bittensor-wallet',
    'bittensor',
    'tao-com',
  ];
  it.each(TAO_COM)('shows "%s" as TAO.com', (key) => {
    expect(walletLabel(key)).toBe('TAO.com');
  });
  it('lists TAO.com once when it registers under several names', () => {
    const enable = async () => ({}) as any;
    const all = Object.fromEntries(TAO_COM.map((key) => [key, { enable }])); // another object for each name
    expect(distinctWallets({ ...all, talisman: { enable } })).toEqual([TAO_COM[0], 'talisman']);
    // The name that can connect is the one that counts.
    expect(distinctWallets({ 'bittensor-wallet': {}, bittensor: { enable } })).toEqual(['bittensor']);
  });
  it('does not merge wallets that it does not know', () => {
    const enable = async () => ({}) as any;
    expect(distinctWallets({ one: { enable }, two: { enable } })).toEqual(['one', 'two']);
  });
});

describe('wallet accounts', () => {
  const alice = '5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY';
  it('offers only accounts that can sign on Bittensor, in its address format', () => {
    const accounts = usableAccounts(
      [
        { address: '15oF4uVJwmo4TdGW7VfQxNLavjCXviqxT9S1MgbjMNHr6Sp5', name: 'Polkadot form', type: 'sr25519' },
        { address: '0xd43593c715fdd31c61141abd04a99fd6822c8558', type: 'ethereum' },
        { address: alice, genesisHash: '0xother' },
        { address: 'nonsense' },
        { address: alice, genesisHash: '0xmine' },
      ],
      '0xmine',
    );
    expect(accounts).toEqual([
      { address: alice, name: 'Polkadot form' },
      { address: alice, name: 'Account' },
    ]);
  });
});
