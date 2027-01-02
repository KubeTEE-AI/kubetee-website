// Tries the built /start page in a browser without a wallet and without real TAO:
//
//   docker run --rm -p 127.0.0.1:9944:9944 ghcr.io/raofoundation/subtensor-localnet:v603
//   PUBLIC_START_PAGE=local pnpm build && node tests/start/try.ts
//
// then open http://127.0.0.1:8787/start/ . One server is the site, the KubeTEE gateway (see
// local-gateway.ts) and a mock wallet that signs with //Alice or //Bob, the public keys of local chains.
// Add ?wallet=none to see the page without a wallet, ?wallet=empty for a wallet whose first account holds
// no TAO, ?wallet=decline for one that says no, or ?wallet=silent for one that never answers.
// BONUS=off leaves out the 5% added for slippage and fees. WALLETS=//One,//Two signs with other development keys.
// NOW=2027-01-02T10:00:00Z moves the gateway's clock, for a browser whose clock is moved too.
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { extname, join, normalize } from 'node:path';
import { Keyring } from '@polkadot/keyring';
import { localGateway } from './local-gateway.ts';
import { enableGamma, LOCAL_NETUID } from './localnet-setup.ts';

const SERVICE = process.env.PUBLIC_START_SERVICE || '5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE';
const DIST = process.env.DIST || 'dist';
const TYPES: Record<string, string> = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml' };

const { api, feed } = await enableGamma(SERVICE);
const keyring = new Keyring({ type: 'sr25519', ss58Format: 42 });
const [first, second] = (process.env.WALLETS || '//Alice,//Bob').split(',').map((uri) => keyring.addFromUri(uri));
setInterval(() => feed().catch((error) => console.error('price feed:', error.message)), 10_000);
const spent = async (hotkey: string) =>
  ((await api.query.subtensorModule.gammaSpent(LOCAL_NETUID, SERVICE, hotkey)) as any).toBigInt() as bigint;
const shift = process.env.NOW ? Date.parse(process.env.NOW) - Date.now() : 0;
const gateway = localGateway({ receiver: SERVICE, spent, bonus: process.env.BONUS !== 'off', now: () => Date.now() + shift });

const MOCK_WALLET = `
const mode = new URLSearchParams(location.search).get('wallet');
if (mode !== 'none') {
  const accounts = [
    { address: '${first.address}', name: 'Test wallet', type: 'sr25519' },
    { address: '${second.address}', name: 'Second wallet', type: 'sr25519' },
  ];
  if (mode === 'empty') accounts.unshift({ address: '${SERVICE}', name: 'Empty wallet', type: 'sr25519' });
  const signPayload = async (payload) => {
    if (mode === 'decline') throw new Error('Cancelled');
    if (mode === 'silent') return new Promise(() => {});
    const reply = await fetch('http://127.0.0.1:8787/mock-wallet/sign', { method: 'POST', body: JSON.stringify(payload) });
    return reply.json();
  };
  window.injectedWeb3 = { talisman: { version: '0', enable: async () => ({ accounts: { get: async () => accounts }, signer: { signPayload } }) } };
}`;

createServer(async (request, response) => {
  const { pathname } = new URL(request.url!, 'http://127.0.0.1');
  if (pathname.startsWith('/gamma/') || pathname.startsWith('/key/')) {
    gateway.server.emit('request', request, response);
  } else if (pathname === '/mock-wallet.js') {
    response.writeHead(200, { 'Content-Type': 'text/javascript' }).end(MOCK_WALLET);
  } else if (pathname === '/mock-wallet/sign') {
    let body = '';
    for await (const chunk of request) body += chunk;
    const payload = JSON.parse(body);
    const pair = payload.address === second.address ? second : first;
    const signed = api.registry.createType('ExtrinsicPayload', payload, { version: payload.version }).sign(pair);
    response.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify({ id: 1, ...signed }));
  } else {
    const file = normalize(pathname).replace(/\/$/, '/index.html');
    try {
      let content: Buffer | string = await readFile(join(DIST, file));
      if (file.endsWith('.html')) {
        content = content.toString().replace('<title>', '<script src="/mock-wallet.js"></script><title>');
      }
      response.writeHead(200, { 'Content-Type': TYPES[extname(file)] ?? 'application/octet-stream' }).end(content);
    } catch {
      response.writeHead(404).end();
    }
  }
}).listen(8787, '127.0.0.1', () => console.log('http://127.0.0.1:8787/start/'));
