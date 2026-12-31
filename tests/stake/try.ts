// Tries the built /stake page in a browser without a wallet and without real TAO:
//
//   docker run --rm -p 127.0.0.1:9944:9944 ghcr.io/raofoundation/subtensor-localnet:v603
//   PUBLIC_STAKE_PAGE=local pnpm build && node tests/stake/try.ts
//
// then open http://127.0.0.1:8787/stake/ . The server, the gateway and the mock wallet, with its
// ?wallet= settings, are those of ../start/try.ts. "Test wallet" has stake here, "Second wallet" has none.
// A "day" of rewards is 6 blocks here, so wait a minute for the first 30 days.
import { enableGamma } from '../start/localnet-setup.ts';
import { addValidators, reward } from './localnet-setup.ts';

const SERVICE = process.env.PUBLIC_START_SERVICE || '5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE';

const { api, alice } = await enableGamma(SERVICE);
const validators = await addValidators(api, alice, [SERVICE]);
setInterval(async () => {
  for (const validator of validators) {
    await reward(api, alice, validator, 2n).catch((error) => console.error('reward:', error.message));
  }
}, 5_000);

await import('../start/try.ts');
console.log('http://127.0.0.1:8787/stake/');
