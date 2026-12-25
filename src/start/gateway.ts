import { freshNonce, signRequest, type RequestSigner } from './btauth.ts';
import { parseUnits } from './money.ts';

export class GatewayError extends Error {
  constructor(
    readonly code: 'clock_or_signature' | 'unreachable' | 'refused',
    message: string,
  ) {
    super(message);
  }
}

export interface Gateway {
  /** Lifetime credit of the account, bonus included, in units of one billionth of a dollar. */
  credited(signer: RequestSigner): Promise<{ credited: bigint; remaining: bigint }>;
  createKey(signer: RequestSigner, alias: string): Promise<string>;
}

export function gatewayClient(origin: string, receiver: string, fetcher: typeof fetch = fetch): Gateway {
  async function call(signer: RequestSigner, method: 'GET' | 'POST', target: string, body = '') {
    const headers = signRequest({ method, target, body, receiver, nonce: freshNonce() }, signer);
    let response: Response;
    let reply: any;
    try {
      response = await fetcher(origin + target, {
        method,
        headers: body ? { ...headers, 'Content-Type': 'application/json' } : headers,
        body: body || undefined,
        cache: 'no-store',
        credentials: 'omit',
        referrerPolicy: 'no-referrer',
        redirect: 'error',
        signal: AbortSignal.timeout(20_000),
      });
      reply = await response.json();
    } catch {
      throw new GatewayError('unreachable', 'KubeTEE did not answer. Check your connection and try again.');
    }
    if (response.ok) return reply;
    if (response.status === 401 && reply?.error === 'gamma_auth_failed') {
      throw new GatewayError(
        'clock_or_signature',
        "KubeTEE refused the signature. This device's clock is probably wrong: set it to automatic and try again.",
      );
    }
    const detail = reply?.error?.code ?? reply?.error;
    throw new GatewayError('refused', `KubeTEE refused the request (${response.status}${typeof detail === 'string' ? `, ${detail}` : ''}).`);
  }

  return {
    async credited(signer) {
      const reply = await call(signer, 'GET', `/gamma/balance?hotkey=${signer.address}`);
      const units = (value: unknown) => (value === '0' ? 0n : typeof value === 'string' ? parseUnits(value) : null);
      const credited = units(reply.credited_usd);
      const remaining = units(reply.remaining_usd);
      if (reply.hotkey !== signer.address || credited === null || remaining === null) {
        throw new GatewayError('refused', 'KubeTEE sent a balance this page cannot read.');
      }
      return { credited, remaining };
    },
    async createKey(signer, alias) {
      const reply = await call(signer, 'POST', '/key/generate', JSON.stringify({ key_alias: alias }));
      if (typeof reply.key !== 'string' || !/^sk-[A-Za-z0-9_-]+$/.test(reply.key)) {
        throw new GatewayError('refused', 'KubeTEE did not return a key.');
      }
      return reply.key;
    },
  };
}

/** No personal data: the date and four random characters. */
export function keyAlias(now = new Date()): string {
  const [random] = crypto.getRandomValues(new Uint16Array(1));
  return `web-${now.toISOString().slice(2, 10).replaceAll('-', '')}-${random.toString(16).padStart(4, '0')}`;
}
