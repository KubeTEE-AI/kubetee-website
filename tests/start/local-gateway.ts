// A stand-in for the KubeTEE gateway, for tests and for trying the page on a local chain.
// It checks btauth/1 as the real one does (receiver, freshness, signature, replay), reads the
// credit from the chain it is given, doubles it up to 500 USD like the deposit bonus (unless `bonus`
// is false) and rounds it to six decimals, half to even.
import { createServer } from 'node:http';
import { hexToU8a, stringToU8a, u8aToHex } from '@polkadot/util';
import { cryptoWaitReady, sha256AsU8a, signatureVerify } from '@polkadot/util-crypto';
import { buildPayload } from '../../src/start/btauth.ts';
import { formatUnits } from '../../src/start/money.ts';

const CAP = 500_000_000_000n;

interface Options {
  receiver: string;
  spent: (hotkey: string) => Promise<bigint>;
  origin?: string;
  now?: () => number;
  bonus?: boolean;
}

/** Nine decimals to six, half to even, still counted in nine. */
function rounded(units: bigint): bigint {
  const rest = units % 1000n;
  const down = units / 1000n;
  return (rest > 500n || (rest === 500n && down % 2n === 1n) ? down + 1n : down) * 1000n;
}

export function localGateway({ receiver, spent, origin = '*', now = Date.now, bonus = true }: Options) {
  const seen = new Set<string>();
  const keys: { hotkey: string; token: string; key_alias: string; blocked: boolean }[] = [];
  const cors = { 'Access-Control-Allow-Origin': origin, Vary: 'Origin' };

  async function reply(method: string, target: string, headers: Headers, body: string): Promise<Response> {
    const refuse = () => Response.json({ error: 'gamma_auth_failed' }, { status: 401, headers: cors });
    const hotkey = headers.get('x-bittensor-hotkey') ?? '';
    const nonce = headers.get('x-bittensor-nonce') ?? '';
    if (headers.get('x-bittensor-version') !== '1' || !/^\d+$/.test(nonce)) return refuse();
    if (headers.get('x-bittensor-receiver') !== receiver || seen.has(`${hotkey}${nonce}`)) return refuse();
    const age = now() - Number(BigInt(nonce) / 1_000_000n);
    if (age > 10_000 || age < -2_000) return refuse();
    const payload = buildPayload(
      { method: method as 'GET' | 'POST', target, body, receiver, nonce: BigInt(nonce) },
      hotkey,
    );
    await cryptoWaitReady();
    const signature = hexToU8a(headers.get('x-bittensor-signature'));
    if (!signatureVerify(stringToU8a(payload), signature, hotkey).isValid) return refuse();
    seen.add(`${hotkey}${nonce}`);

    const paid = await spent(hotkey);
    if (method === 'GET' && target === `/gamma/balance?hotkey=${hotkey}`) {
      const credited = formatUnits(rounded(paid + (bonus ? (paid < CAP ? paid : CAP) : 0n)));
      return Response.json(
        { hotkey, credited_usd: credited, used_usd: '0', remaining_usd: credited },
        { headers: cors },
      );
    }
    if (method === 'POST' && target === '/key/generate') {
      if (paid === 0n) {
        return Response.json(
          { error: { code: 'unknown_account', message: 'no Gamma account for this hotkey' } },
          { status: 401, headers: cors },
        );
      }
      const alias = JSON.parse(body).key_alias;
      const key = `sk-local-test-${alias}`;
      keys.push({ hotkey, token: u8aToHex(sha256AsU8a(key)).slice(2), key_alias: alias, blocked: false });
      return Response.json({ key, key_alias: alias }, { headers: cors });
    }
    const mine = keys.filter((key) => key.hotkey === hotkey);
    if (method === 'GET' && target === '/key/list') {
      return Response.json({ keys: mine.map(({ hotkey: _, ...key }) => ({ ...key, spend: 0 })) }, { headers: cors });
    }
    if (method === 'POST' && target === '/key/block') {
      const key = mine.find(({ token }) => token === JSON.parse(body).key);
      if (!key) return Response.json({ error: { code: 'not_found' } }, { status: 404, headers: cors });
      key.blocked = true;
      return Response.json({ token: key.token, status: 'ok' }, { headers: cors });
    }
    return Response.json({ error: 'not_found' }, { status: 404, headers: cors });
  }

  const fetcher = (async (url: string, init: RequestInit = {}) => {
    const { pathname, search } = new URL(url);
    return reply(init.method ?? 'GET', pathname + search, new Headers(init.headers), String(init.body ?? ''));
  }) as typeof fetch;

  const server = createServer(async (request, response) => {
    if (request.method === 'OPTIONS') {
      response.writeHead(204, {
        ...cors,
        'Access-Control-Allow-Methods': 'GET, POST',
        'Access-Control-Allow-Headers': request.headers['access-control-request-headers'] ?? '',
      });
      response.end();
      return;
    }
    const chunks: Buffer[] = [];
    for await (const chunk of request) chunks.push(chunk as Buffer);
    const answer = await reply(
      request.method!,
      request.url!,
      new Headers(request.headers as Record<string, string>),
      Buffer.concat(chunks).toString(),
    );
    response.writeHead(answer.status, Object.fromEntries(answer.headers));
    response.end(await answer.text());
  });
  return { fetcher, server };
}
