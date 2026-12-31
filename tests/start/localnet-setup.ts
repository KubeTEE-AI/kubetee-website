// Prepares a fresh local Bittensor chain so gamma can be minted and spent on subnet 1:
//
//   docker run --rm -p 127.0.0.1:9944:9944 ghcr.io/raofoundation/subtensor-localnet:v603
//
// It signs with //Alice and //Bob, public development keys that only a local chain funds, and refuses
// any chain that is not local. LOCAL_RPC=ws://127.0.0.1:<port> names another local chain, for tests side by
// side; give each container its own `--network`, or the chains find each other and stop.
import { type AddressInfo, connect, createServer, type Socket } from 'node:net';
import { ApiPromise, WsProvider } from '@polkadot/api';
import type { Signer } from '@polkadot/api/types';
import { Keyring } from '@polkadot/keyring';
import type { KeyringPair } from '@polkadot/keyring/types';
import { u8aToHex } from '@polkadot/util';

export const LOCAL_RPC = process.env.LOCAL_RPC || 'ws://127.0.0.1:9944';
export const LOCAL_NETUID = 1;

export async function localChain() {
  const api = await ApiPromise.create({ provider: new WsProvider(LOCAL_RPC), noInitWarn: true });
  // A local chain is also named "Bittensor": its type and genesis are what tell it apart.
  const type = (await api.rpc.system.chainType()).toString();
  if (type !== 'Local' || api.genesisHash.toHex().startsWith('0x2f0555cc')) {
    await api.disconnect();
    throw new Error('refusing to run against the live chain');
  }
  const keyring = new Keyring({ type: 'sr25519', ss58Format: 42 });
  return { api, alice: keyring.addFromUri('//Alice'), bob: keyring.addFromUri('//Bob') };
}

export function send(api: ApiPromise, tx: any, from: KeyringPair): Promise<string[]> {
  return new Promise((resolve, reject) => {
    tx.signAndSend(from, { nonce: -1 }, ({ status, events, dispatchError }: any) => {
      if (!status.isInBlock) return;
      const sudo = events.find(({ event }: any) => event.section === 'sudo' && event.method === 'Sudid');
      const failed = dispatchError ?? (sudo?.event.data[0].isErr ? sudo.event.data[0].asErr : null);
      if (failed) {
        reject(new Error(failed.isModule ? api.registry.findMetaError(failed.asModule).name : failed.toString()));
      } else {
        resolve(events.map(({ event }: any) => `${event.section}.${event.method}`));
      }
    }).catch(reject);
  });
}

/** Sends an admin call, again while the chain holds them back: it does so shortly before each round of weights. */
async function admin(api: ApiPromise, call: any, from: KeyringPair) {
  for (let tries = 0; ; tries++) {
    try {
      return await send(api, api.tx.sudo.sudo(call), from);
    } catch (error) {
      if (tries === 60 || (error as Error).message !== 'AdminActionProhibitedDuringWeightsWindow') throw error;
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
  }
}

export async function enableGamma(service: string) {
  const { api, alice, bob } = await localChain();
  const { subtensorModule, adminUtils, system } = api.tx;
  const store = api.query.subtensorModule;
  const set: [string, string][] = [
    [store.services.key(LOCAL_NETUID, service), u8aToHex(api.createType('Bytes', 'http://localhost').toU8a())],
    [store.subtokenEnabled.key(LOCAL_NETUID), '0x01'],
  ];
  await admin(api, system.setStorage(set), alice);
  await admin(api, adminUtils.sudoSetGammaEnabled(true), alice);
  await admin(api, adminUtils.sudoSetSubnetGammaEnabled(LOCAL_NETUID, true), alice);
  await admin(api, adminUtils.sudoSetTaoUsdPriceOracle(bob.address), alice);
  // The chain drops a price after 300 blocks, which a local chain makes in about a minute.
  const feed = (price = 170_000_000_000n) => send(api, subtensorModule.feedTaoUsdPrice(price), bob);
  await feed();
  return { api, alice, bob, feed };
}

/** Signs what a wallet extension is given: the JSON payload, not the page's own objects. */
export function extensionSigner(api: ApiPromise, pair: KeyringPair, prompts: any[]): Signer {
  return {
    signPayload: async (payload) => {
      prompts.push(payload);
      const raw = api.registry.createType('ExtrinsicPayload', payload, { version: payload.version });
      return { id: prompts.length, ...raw.sign(pair) };
    },
  };
}

/** A way to the local chain that the test can cut. The page's connection comes back by itself, as in a browser. */
export async function shakyConnection(onNews = () => {}) {
  const sockets = new Set<Socket>();
  const proxy = createServer((near) => {
    const far = connect(Number(new URL(LOCAL_RPC).port), '127.0.0.1');
    for (const [one, other] of [[near, far], [far, near]]) {
      sockets.add(one);
      one.pipe(other);
      one.on('error', () => {}).on('close', () => other.destroy());
    }
    // The node's first word on a transaction: it has it.
    far.on('data', (data) => data.includes('author_extrinsicUpdate') && onNews());
  });
  await new Promise<void>((resolve) => proxy.listen(0, '127.0.0.1', resolve));
  const { port } = proxy.address() as AddressInfo;
  return { rpc: `ws://127.0.0.1:${port}`, cut: () => sockets.forEach((socket) => socket.destroy()), close: () => proxy.close() };
}
