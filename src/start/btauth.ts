// btauth/1: https://www.bittensor.com/docs/guides/signed-requests
import { u8aToHex } from '@polkadot/util';
import { sha256AsU8a } from '@polkadot/util-crypto';

export interface RequestSigner {
  address: string;
  sign(message: Uint8Array): Uint8Array;
}

export interface SignedRequest {
  method: 'GET' | 'POST';
  /** Path and query exactly as sent. */
  target: string;
  body: string;
  receiver: string;
  /** Unix time in nanoseconds. Over Number.MAX_SAFE_INTEGER, so a bigint throughout. */
  nonce: bigint;
}

const utf8 = new TextEncoder();

export function buildPayload(request: SignedRequest, sender: string): string {
  return [
    'btauth/1',
    'sr25519',
    request.method,
    request.target,
    u8aToHex(sha256AsU8a(utf8.encode(request.body)), undefined, false),
    request.nonce.toString(),
    sender,
    request.receiver,
  ].join('\n');
}

export function signRequest(request: SignedRequest, signer: RequestSigner): Record<string, string> {
  return {
    'X-Bittensor-Version': '1',
    'X-Bittensor-Hotkey': signer.address,
    'X-Bittensor-Receiver': request.receiver,
    'X-Bittensor-Nonce': request.nonce.toString(),
    'X-Bittensor-Signature': u8aToHex(signer.sign(utf8.encode(buildPayload(request, signer.address)))),
  };
}

/** The clock has milliseconds; the rest is random so two requests never share a nonce. */
export function freshNonce(now = Date.now()): bigint {
  const [random] = crypto.getRandomValues(new Uint32Array(1));
  return BigInt(now) * 1_000_000n + BigInt(random % 1_000_000);
}
