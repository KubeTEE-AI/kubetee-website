// Tries the built /stake page in a browser without a wallet and without real TAO:
//
//   docker run --rm -p 127.0.0.1:9944:9944 ghcr.io/raofoundation/subtensor-localnet:v603
//   PUBLIC_STAKE_PAGE=local pnpm build && node tests/stake/try.ts
//
// then open http://127.0.0.1:8787/stake/ . The server, the gateway and the mock wallet, with its
// ?wallet= settings, are those of ../start/try.ts. "Test wallet" has stake here, "Second wallet" has none.
// They are not //Alice and //Bob: those two pay the rewards and tell the price, so they send transactions all
// the time. A "day" of rewards is 6 blocks here, so wait a minute for the first 30 days.
import { Keyring } from '@polkadot/keyring';
import { enableGamma, LOCAL_NETUID, send } from '../start/localnet-setup.ts';
import { addValidators, reward } from './localnet-setup.ts';

const SERVICE = process.env.PUBLIC_START_SERVICE || '5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE';

const { api, alice } = await enableGamma(SERVICE);
const validators = await addValidators(api, alice, [SERVICE]);
process.env.WALLETS = '//Staker,//Newcomer';
const keyring = new Keyring({ type: 'sr25519', ss58Format: 42 });
const [staker, newcomer] = process.env.WALLETS.split(',').map((uri) => keyring.addFromUri(uri));
for (const { address } of [staker, newcomer]) {
  await send(api, api.tx.balances.transferKeepAlive(address, 20_000_000_000n), alice);
}
await send(api, api.tx.subtensorModule.addStake(validators[1], LOCAL_NETUID, 5_000_000_000n), staker);
setInterval(async () => {
  for (const validator of validators) {
    await reward(api, alice, validator, 2n).catch((error) => console.error('reward:', error.message));
  }
}, 5_000);

await import('../start/try.ts');
console.log('http://127.0.0.1:8787/stake/');
