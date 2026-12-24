// A stand-in for the KubeTEE gateway, for tests and for trying the page on a local chain.
// It checks btauth/1 as the real one does (receiver, freshness, signature, replay), reads the
// credit from the chain it is given, and doubles it up to 500 USD like the deposit bonus.
import { createServer } from 'node:http';
import { hexToU8a, stringToU8a } from '@polkadot/util';
import { cryptoWaitReady, signatureVerify } from '@polkadot/util-crypto';
import { buildPayload } from '../../src/start/btauth.ts';
import { formatUnits } from '../../src/start/money.ts';

const CAP = 500_000_000_000n;

interface Options {
  receiver: string;
  spent: (hotkey: string) => Promise<bigint>;
  origin?: string;
  now?: () => number;
}

export function localGateway({ receiver, spent, origin = '*', now = Date.now }: Options) {
  const seen = new Set<string>();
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
      const credited = formatUnits(paid + (paid < CAP ? paid : CAP));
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
      return Response.json({ key: `sk-local-test-${alias}`, key_alias: alias }, { headers: cors });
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
