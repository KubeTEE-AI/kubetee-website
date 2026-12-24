// The page: reads the form, shows what flow.ts does, and shows the key. Nothing here writes to
// storage, logs, or sends anything except through chain.ts and gateway.ts.
import { type Account, createAccount, encryptAccount, openAccount } from './account.ts';
import { type Chain, connectChain, TransactionError } from './chain.ts';
import { EXAMPLE_MODEL, MAX_USD, MIN_USD, startConfig } from './config.ts';
import { type AccountState, finish, payAndCreateKey, readAccount, type Receipt, type Services, type Step } from './flow.ts';
import { gatewayClient } from './gateway.ts';
import { bonusFor, formatUnits, formatUsd, type MintQuote, parseUnits, quoteForUsd, UNIT } from './money.ts';
import { connectWallet, type ConnectedWallet, findWallets, walletLabel } from './wallet.ts';

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const input = (id: string) => $<HTMLInputElement>(id);
const show = (id: string, visible: boolean) => ($(id).hidden = !visible);
const reason = (error: unknown) => (error instanceof Error ? error.message : 'Something went wrong. Try again.');

function status(id: string, text: string, bad = false) {
  $(id).textContent = text;
  $(id).classList.toggle('bad', bad);
}

/** An account must keep this much TAO to exist on the chain; a payment may not go below it. */
const KEEP = 1_000n;
const QUOTE_EVERY_MS = 30_000;
const QUOTE_FRESH_MS = 60_000;

const config = startConfig(import.meta.env)!;
const gateway = gatewayClient(config.gateway, config.service, (...args) => fetch(...args));

let chain: Chain;
let account: Account;
let known: AccountState | null = null; // set for an account opened from a file
let wallet: ConnectedWallet | null = null;
let balance: bigint | null = null;
let quote: (MintQuote & { usd: bigint; fee: bigint | null; at: number }) | null = null;
let quoteRun = 0;
let saved = false;
let busy = false;
let keyVisible = false;

const services = (): Services => ({ chain, gateway, onStep: showStep });

// Amount and price

function chosenUsd(): bigint | null {
  const picked = document.querySelector<HTMLInputElement>('input[name=usd]:checked')!.value;
  const usd = parseUnits(picked === 'other' ? input('other-usd').value : picked);
  return usd && usd >= BigInt(MIN_USD) * UNIT && usd <= BigInt(MAX_USD) * UNIT ? usd : null;
}

async function refreshQuote(keepOld = false) {
  const run = ++quoteRun;
  const usd = chosenUsd();
  if (!keepOld) quote = null;
  render();
  if (!usd) {
    status('quote-status', input('other-usd').value ? `Enter an amount from ${MIN_USD} to ${MAX_USD}.` : '', true);
    return;
  }
  if (!quote) status('quote-status', 'Asking the chain for the price…');
  try {
    const next = await quoteForUsd(usd, chain.gammaFor);
    const payer = selectedPayer();
    const fee = payer ? await chain.fee({ payer, hotkey: account.address, quote: next }) : null;
    if (run !== quoteRun || busy) return;
    quote = { ...next, usd, fee, at: Date.now() };
    status('quote-status', '');
  } catch (error) {
    if (run !== quoteRun || busy) return;
    quote = null;
    status('quote-status', reason(error), true);
  }
  render();
}

// Wallet

const selectedPayer = () => (wallet ? $<HTMLSelectElement>('payer').value : null);

async function lookForWallets() {
  const found = await findWallets();
  if (!found.length) {
    show('no-wallet', true);
    $('wallets').replaceChildren();
    setTimeout(lookForWallets, 1000); // some wallets arrive late
    return;
  }
  $('wallets').replaceChildren(
    ...found.map((key) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = `Connect ${walletLabel(key)}`;
      button.addEventListener('click', () => connect(key, button));
      return button;
    }),
  );
  show('no-wallet', false);
}

async function connect(key: string, button: HTMLButtonElement) {
  button.disabled = true;
  status('wallet-status', 'Allow this site in your wallet…');
  try {
    wallet = await connectWallet(key, chain.genesis);
    $('payer').replaceChildren(
      ...wallet.accounts.map(({ address, name }) => new Option(`${name} · ${address.slice(0, 6)}…${address.slice(-6)}`, address)),
    );
    show('connected', true);
    status('wallet-status', '');
    await Promise.all([refreshBalance(), refreshQuote(true)]);
  } catch (error) {
    status('wallet-status', reason(error), true);
  } finally {
    button.disabled = false;
  }
}

async function refreshBalance() {
  const payer = selectedPayer();
  balance = null;
  render();
  if (!payer) return;
  try {
    const free = await chain.balance(payer);
    if (payer === selectedPayer()) balance = free;
  } catch {
    status('wallet-status', 'The balance could not be read. Reload the page.', true);
  }
  render();
}

// Account file

function accountFile(): string | null {
  try {
    return encryptAccount(account, input('password').value);
  } catch (error) {
    status('save-status', reason(error), true);
    return null;
  }
}

function fileKept(message: string) {
  status('save-status', message);
  input('saved').checked = false;
  saved = false;
  show('saved-row', true);
  render();
}

function saveFile() {
  const file = accountFile();
  if (!file) return;
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([file], { type: 'application/json' }));
  link.download = `kubetee-account-${account.address.slice(0, 8)}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
  fileKept(`Look for ${link.download} in your downloads. No file there? Copy the text instead.`);
}

async function openExisting() {
  const button = $<HTMLButtonElement>('open');
  button.disabled = true;
  status('open-status', 'Opening…');
  try {
    const file = input('open-file').files?.[0];
    if (file && file.size > 10_000) throw new Error('This is not a KubeTEE account file.');
    const text = file ? await file.text() : input('open-text').value.trim();
    if (!text) throw new Error('Choose your account file or paste its text.');
    const opened = await openAccount(text, input('open-password').value);
    const state = await readAccount(services(), opened);
    [account, known, saved] = [opened, state, true];
    input('open-password').value = '';
    $('opened-address').textContent = account.address;
    status('open-status', '');
    showAccountState();
    void refreshQuote();
  } catch (error) {
    status('open-status', reason(error), true);
  } finally {
    button.disabled = false;
  }
}

function showAccountState() {
  if (!known) return;
  show('opened', true);
  show('new-account', false);
  show('account-open', true);
  $('opened-credit').textContent = formatUsd(known.remaining);
  $('opened-paid').textContent = formatUsd(known.deposit);
  show('opened-paid-row', known.deposit > 0n);
  const usable = known.deposit > 0n || known.credited > 0n || known.spent > 0n;
  show('resume', usable);
  $('resume').textContent = known.deposit > 0n ? 'Finish the payment and get a key' : 'Make another key';
  render();
}

// Payment and key

const STEPS: Step[] = ['wallet', 'payment', 'credit', 'key'];

function showStep(step: Step | 'done') {
  const now = step === 'done' ? STEPS.length : STEPS.indexOf(step);
  document.querySelectorAll<HTMLElement>('.progress li').forEach((item, i) => {
    item.classList.toggle('past', i < now);
    item.classList.toggle('now', i === now);
    if (i === now) item.setAttribute('aria-current', 'step');
    else item.removeAttribute('aria-current');
  });
}

async function run(work: () => Promise<Receipt>, paying: boolean) {
  if (busy) return;
  busy = true;
  render();
  show('existing', false);
  document.querySelector<HTMLElement>('.steps')!.hidden = true;
  document.querySelectorAll<HTMLElement>('.progress li').forEach((item, i) => (item.hidden = !paying && i < 2));
  show('progress-status', false);
  show('retry', false);
  show('progress', true);
  $('progress-title').textContent = 'Working on it. Keep this page open';
  $('progress-title').focus();
  try {
    showKey(await work());
  } catch (error) {
    busy = false;
    $('progress-title').textContent = 'Not finished';
    $('progress-status').textContent = reason(error);
    show('progress-status', true);
    const nothingPaid = paying && !(await somethingPaid(error));
    $('retry').textContent = nothingPaid ? 'Back' : 'Try to finish';
    $('retry').onclick = nothingPaid ? backToForm : () => run(() => finish(services(), account), false);
    show('retry', true);
  }
}

/** After a stop: may this account hold a payment? When in doubt, yes, so nobody pays twice. */
async function somethingPaid(error: unknown): Promise<boolean> {
  if (error instanceof TransactionError && error.outcome === 'rejected') return false;
  if (error instanceof TransactionError && error.outcome === 'unknown') return true;
  try {
    const [deposit, spent] = await Promise.all([chain.deposit(account.address), chain.spent(account.address)]);
    return deposit > (known?.deposit ?? 0n) || spent > (known?.spent ?? 0n);
  } catch {
    return true;
  }
}

function backToForm() {
  show('progress', false);
  show('existing', true);
  document.querySelector<HTMLElement>('.steps')!.hidden = false;
  void refreshBalance();
  void refreshQuote();
  $('pay').scrollIntoView({ block: 'center' });
}

async function pay() {
  const payer = selectedPayer();
  if (!quote || !payer || !wallet) return;
  if (Date.now() - quote.at > QUOTE_FRESH_MS) {
    status('pay-hint', 'The price was old, so it was asked again. Check the amount and press Pay once more.');
    return refreshQuote();
  }
  const payment = { payer, signer: wallet.signer, hotkey: account.address, quote };
  await run(() => payAndCreateKey(services(), account, payment), true);
}

function showKey(receipt: Receipt) {
  showStep('done');
  show('progress', false);
  const base = `${config.gateway}/v1`;
  $('key').textContent = receipt.key;
  $('result-credit').textContent = formatUsd(receipt.remaining);
  $('lines-client').textContent = `OPENAI_BASE_URL=${base}\nOPENAI_API_KEY=${receipt.key}\n# model: ${EXAMPLE_MODEL}`;
  $('lines-env').textContent = `export KUBETEE_API_KEY=${receipt.key}`;
  $('lines-agent').textContent =
    `Use KubeTEE for AI models: the OpenAI-compatible API at ${base}, model ${EXAMPLE_MODEL}, ` +
    'with the API key in the environment variable KUBETEE_API_KEY. Never print the key.';
  show('result', true);
  $('result-title').focus();
  keyVisible = true;
}

// What is on the screen

const shortTao = (units: bigint) => `${formatUnits(units)} TAO`;

function render() {
  const bonus = quote ? bonusFor(quote.gamma, known ? known.spent + known.deposit : 0n, Date.now()) : 0n;
  $('q-tao').textContent = quote ? shortTao(quote.tao) : '…';
  $('q-credit').textContent = quote ? `${formatUsd(quote.gamma + bonus)} credit` : '…';
  $('q-bonus').textContent = quote && bonus > 0n ? `${formatUsd(quote.gamma)} paid + ${formatUsd(bonus)} bonus` : '';
  if (quote?.fee) $('q-fee').textContent = `about ${formatUnits((quote.fee / 10_000n) * 10_000n)} TAO`;
  const least = quote ? quote.minimum + bonusFor(quote.minimum, known ? known.spent + known.deposit : 0n, Date.now()) : 0n;
  $('q-least').textContent = quote ? formatUsd(least) : '…';
  $('balance').textContent = balance === null ? '…' : shortTao(balance);
  $('pay-amount').textContent = quote ? shortTao(quote.tao) : '…';
  $('pay-account').textContent = account?.address ?? '…';
  $('pay').textContent = quote ? `Pay ${shortTao(quote.tao)}` : 'Pay';

  const enough = quote && balance !== null && balance >= quote.tao + (quote.fee ?? 0n) + KEEP;
  $('step-wallet').classList.toggle('done', !!wallet);
  $('step-amount').classList.toggle('done', !!quote);
  $('step-account').classList.toggle('done', saved);
  const missing = !wallet
    ? 'Connect your wallet first.'
    : !quote
      ? 'Waiting for the price.'
      : balance === null
        ? 'Reading your balance.'
        : !enough
          ? 'This wallet does not hold enough TAO for the amount and the network fee.'
          : !saved
            ? 'Save your account file first.'
            : '';
  $<HTMLButtonElement>('pay').disabled = !!missing || busy;
  if (missing || !$('pay-hint').textContent?.startsWith('The price was old')) status('pay-hint', missing);
}

async function copy(text: string, button: HTMLElement) {
  const label = button.textContent;
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = 'Copied';
    $('copied').textContent = 'Copied';
  } catch {
    button.textContent = 'Copy failed. Select the text instead';
  }
  setTimeout(() => {
    button.textContent = label;
    $('copied').textContent = '';
  }, 2500);
}

function bind() {
  document.querySelectorAll('input[name=usd]').forEach((radio) =>
    radio.addEventListener('change', () => {
      show('other', (radio as HTMLInputElement).value === 'other');
      void refreshQuote();
    }),
  );
  let typing: ReturnType<typeof setTimeout>;
  input('other-usd').addEventListener('input', () => {
    clearTimeout(typing);
    quoteRun++;
    quote = null;
    render();
    typing = setTimeout(refreshQuote, 500);
  });
  $('payer').addEventListener('change', () => {
    void refreshBalance();
    void refreshQuote(true);
  });
  input('show-password').addEventListener('change', (event) => {
    input('password').type = (event.target as HTMLInputElement).checked ? 'text' : 'password';
  });
  // A saved file opens with the password it was saved with, so a new password needs a new file.
  input('password').addEventListener('input', () => {
    saved = false;
    show('saved-row', false);
    status('save-status', '');
    render();
  });
  $('save').addEventListener('click', saveFile);
  $('copy-file').addEventListener('click', async () => {
    const file = accountFile();
    if (!file) return;
    await copy(file, $('copy-file'));
    fileKept('Paste the text somewhere safe before you go on.');
  });
  input('saved').addEventListener('change', () => {
    saved = input('saved').checked;
    render();
  });
  $('open').addEventListener('click', openExisting);
  $('resume').addEventListener('click', () => run(() => finish(services(), account), false));
  $('pay').addEventListener('click', pay);
  $('copy-page').addEventListener('click', () => copy(location.href, $('copy-page')));
  document.querySelectorAll<HTMLElement>('[data-copy]').forEach((button) =>
    button.addEventListener('click', () => copy($(button.dataset.copy!).textContent!, button)),
  );
  window.addEventListener('beforeunload', (event) => {
    if (busy || keyVisible) event.preventDefault();
  });
}

async function start() {
  // The site cannot send a header against framing, so the page refuses it itself.
  if (window.top !== window.self) throw new Error('Open this page in its own tab.');
  bind();
  $<HTMLAnchorElement>('subwallet').href =
    `https://mobile.subwallet.app/browser?url=${encodeURIComponent(location.origin + location.pathname)}`;
  [account, chain] = await Promise.all([createAccount(), connectChain(config)]);
  render();
  void lookForWallets();
  await refreshQuote();
  setInterval(() => {
    if (!busy && !keyVisible && document.visibilityState === 'visible') void refreshQuote(true);
  }, QUOTE_EVERY_MS);
}

start().catch((error) => {
  $('fatal').textContent = reason(error);
  show('fatal', true);
  document.querySelector<HTMLElement>('.steps')!.hidden = true;
  show('existing', false);
});
