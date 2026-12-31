// The page: reads the form, shows what flow.ts does, and shows the key. Nothing here writes to
// storage, logs, or sends anything except through chain.ts and gateway.ts.
import { type Account, createAccount, encryptAccount, openAccount } from './account.ts';
import { type Chain, connectChain } from './chain.ts';
import { BONUS, EXAMPLE_MODEL, MAX_USD, MIN_USD, startConfig } from './config.ts';
import { PageError, told } from './errors.ts';
import {
  type AccountState,
  finish,
  LostPayment,
  UnfinishedPayment,
  payAndCreateKey,
  readAccount,
  type Receipt,
  resume,
  type Services,
  type Step,
} from './flow.ts';
import { gatewayClient, type KeyInfo } from './gateway.ts';
import { bonusFor, formatUnits, formatUsd, holdsEnough, type MintQuote, parseUnits, quoteForUsd, UNIT } from './money.ts';
import { connectWallet, type ConnectedWallet, findWallets, walletLabel } from './wallet.ts';

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const input = (id: string) => $<HTMLInputElement>(id);
const show = (id: string, visible: boolean) => ($(id).hidden = !visible);

function status(id: string, text: string, bad = false) {
  $(id).textContent = text;
  $(id).classList.toggle('bad', bad);
}

const QUOTE_EVERY_MS = 30_000;
const QUOTE_FRESH_MS = 60_000;
const SILENT_WALLET_MS = 30_000;

const config = startConfig(import.meta.env)!;
const gateway = gatewayClient(config.gateway, config.service, (...args) => fetch(...args));

let chain: Chain | null = null; // until the network has answered
let account: Account;
let known: AccountState | null = null; // set for an account opened from a file
let wallet: ConnectedWallet | null = null;
let balance: bigint | null = null;
let quote: (MintQuote & { usd: bigint; fee: bigint | null; at: number }) | null = null;
let quoteRun = 0;
let saved = false;
let busy = false;
let opening = false; // an account file is being opened: no payment may start for the account it replaces
let renewed = false; // the price was too old to pay with, and was asked again
let keyVisible = false;
let tooLittle = false; // the wallet holds too little for the amount, and the page says how to get TAO

const services = (): Services => ({ chain: chain!, gateway, onStep: showStep, onNotice: showNotice });

// Amount and price

function chosenUsd(): bigint | null {
  const picked = document.querySelector<HTMLInputElement>('input[name=usd]:checked')!.value;
  const usd = parseUnits(picked === 'other' ? input('other-usd').value : picked);
  return usd && usd >= BigInt(MIN_USD) * UNIT && usd <= BigInt(MAX_USD) * UNIT ? usd : null;
}

async function refreshQuote(keepOld = false) {
  if (!chain) return;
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
    status('quote-status', told(error), true);
  }
  render();
}

// Wallet

const selectedPayer = () => (wallet ? $<HTMLSelectElement>('payer').value : null);

/** An opened account takes credit from one wallet only: choose it when the visitor has it here. */
function selectKnownPayer() {
  const payer = known?.payer;
  if (payer && wallet?.accounts.some(({ address }) => address === payer)) $<HTMLSelectElement>('payer').value = payer;
}

async function lookForWallets() {
  const found = await findWallets();
  show('more-tao', found.length > 0); // without a wallet, the same help is open in the first step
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
  if (!chain) return;
  button.disabled = true;
  status('wallet-status', 'Allow this site in your wallet. No window? Open the wallet yourself, the request waits there.');
  try {
    wallet = await connectWallet(key, chain.genesis);
    $('payer').replaceChildren(
      ...wallet.accounts.map(({ address, name }) => new Option(`${name} · ${address.slice(0, 6)}…${address.slice(-6)}`, address)),
    );
    selectKnownPayer();
    show('connected', true);
    status('wallet-status', '');
    await Promise.all([refreshBalance(), refreshQuote(true)]);
  } catch (error) {
    status('wallet-status', told(error), true);
  } finally {
    button.disabled = false;
  }
}

async function refreshBalance(keepOld = false) {
  const payer = selectedPayer();
  if (!keepOld) balance = null;
  render();
  if (!payer || !chain) return;
  try {
    const free = await chain.balance(payer);
    if (payer === selectedPayer()) balance = free;
  } catch {
    if (!keepOld) status('wallet-status', 'The balance could not be read. Reload the page.', true);
  }
  render();
}

// Account file

function accountFile(): string | null {
  try {
    if (input('password').value !== input('password2').value) throw new PageError('The two passwords are not the same.');
    return encryptAccount(account, input('password').value);
  } catch (error) {
    status('save-status', told(error), true);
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
  opening = true;
  render();
  status('open-status', 'Opening…');
  try {
    const file = input('open-file').files?.[0];
    if (file && file.size > 10_000) throw new PageError('This is not a KubeTEE account file.');
    const text = file ? await file.text() : input('open-text').value.trim();
    if (!text) throw new PageError('Choose your account file or paste its text.');
    const opened = await openAccount(text, input('open-password').value);
    const state = await readAccount(services(), opened);
    [account, known, saved] = [opened, state, true];
    for (const id of ['open-password', 'open-text', 'password', 'password2']) input(id).value = '';
    $('opened-address').textContent = account.address;
    status('open-status', '');
    selectKnownPayer();
    showAccountState();
    void refreshBalance();
    void refreshQuote();
  } catch (error) {
    status('open-status', told(error), true);
  } finally {
    button.disabled = false;
    opening = false;
    render();
  }
}

function showAccountState() {
  if (!known) return;
  show('opened', true);
  show('new-account', false);
  show('account-open', true);
  $('opened-credited').textContent = formatUsd(known.credited);
  $('opened-credit').textContent = formatUsd(known.remaining);
  $('opened-paid').textContent = formatUsd(known.deposit);
  $('opened-payer').textContent = known.payer;
  show('opened-payer-row', !!known.payer);
  show('opened-paid-row', known.deposit > 0n);
  const usable = known.deposit > 0n || known.credited > 0n || known.spent > 0n;
  show('resume', usable);
  $('resume').textContent = known.deposit > 0n ? 'Finish the payment and get a key' : 'Make another key';
  show('opened-empty', !usable);
  render();
  void showKeys();
}

/** The keys of the opened account, each with a button that stops it. */
async function showKeys() {
  const mine = account;
  let keys: KeyInfo[] = [];
  try {
    if (known?.credited) keys = await gateway.keys(mine);
    status('keys-status', '');
  } catch (error) {
    status('keys-status', `The keys of this account could not be listed. ${told(error)}`, true);
  }
  if (mine !== account) return;
  show('keys', keys.length > 0);
  $('keys-list').replaceChildren(...keys.map((key) => keyRow(mine, key)));
}

function keyRow(mine: Account, key: KeyInfo) {
  const row = document.createElement('li');
  const name = document.createElement('span');
  name.className = 'mono';
  name.textContent = key.blocked ? `${key.name} (blocked)` : key.name;
  row.append(name);
  if (key.blocked) return row;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'secondary';
  button.textContent = 'Block';
  let asked = false;
  button.addEventListener('click', async () => {
    if (!asked) {
      asked = true;
      button.textContent = 'Yes, stop this key';
      return;
    }
    button.disabled = true;
    try {
      await gateway.blockKey(mine, key.id);
      await showKeys();
    } catch (error) {
      button.disabled = false;
      status('keys-status', `${key.name} was not blocked. ${told(error)}`, true);
    }
  });
  row.append(button);
  return row;
}

// Payment and key

const STEPS: Step[] = ['wallet', 'payment', 'credit', 'key'];

let silent: ReturnType<typeof setTimeout>;

function showStep(step: Step | 'done') {
  clearTimeout(silent);
  if (step === 'wallet') {
    silent = setTimeout(
      () =>
        showNotice(
          'Your wallet has not answered. Open it yourself: the request may be waiting there. Did you close it without confirming? Then nothing was paid: reload this page and open your account file.',
        ),
      SILENT_WALLET_MS,
    );
  } else if (step === 'payment') showNotice('');
  const now = step === 'done' ? STEPS.length : STEPS.indexOf(step);
  document.querySelectorAll<HTMLElement>('.progress li').forEach((item, i) => {
    item.classList.toggle('past', i < now);
    item.classList.toggle('now', i === now);
    if (i === now) item.setAttribute('aria-current', 'step');
    else item.removeAttribute('aria-current');
  });
}

function showNotice(text: string) {
  $('progress-note').textContent = text;
  show('progress-note', !!text);
}

/** Runs the steps for one account. The account is passed on, so nothing here can switch to another. */
async function run(mine: Account, work: () => Promise<Receipt>, paying: boolean) {
  if (busy) return;
  busy = true;
  render();
  show('existing', false);
  document.querySelector<HTMLElement>('.steps')!.hidden = true;
  document.querySelectorAll<HTMLElement>('.progress li').forEach((item, i) => (item.hidden = !paying && i < 2));
  show('progress-status', false);
  showNotice('');
  show('retry', false);
  show('back', false);
  show('progress', true);
  $('progress-title').textContent = 'Working on it. Keep this page open';
  $('progress-title').focus();
  try {
    showKey(await work());
  } catch (error) {
    clearTimeout(silent);
    busy = false;
    showNotice('');
    const lost = error instanceof LostPayment ? error : null;
    const unfinished = error instanceof UnfinishedPayment ? error.before : undefined;
    const nothingPaid = paying && !lost && !unfinished;
    const text = told(error);
    $('progress-title').textContent = 'Not finished';
    $('progress-status').textContent = nothingPaid && !/Nothing was/.test(text) ? `${text} Nothing was paid.` : text;
    show('progress-status', true);
    $('retry').textContent = lost ? 'Look again' : 'Try to finish';
    $('retry').onclick = () => run(mine, () => (lost ? resume(services(), mine, lost) : finish(services(), mine, unfinished)), !!lost);
    show('retry', !nothingPaid);
    // The form behind it can pay again, so never while a payment is on its way.
    show('back', !lost && !unfinished);
  }
}

async function backToForm() {
  show('progress', false);
  show('existing', true);
  document.querySelector<HTMLElement>('.steps')!.hidden = false;
  void refreshBalance();
  void refreshQuote();
  if (!known) return $('pay').scrollIntoView({ block: 'center' });
  $('existing').scrollIntoView();
  known = await readAccount(services(), account).catch(() => known);
  showAccountState();
}

async function pay() {
  const payer = selectedPayer();
  if (!quote || !payer || !wallet || opening || busy) return;
  renewed = false;
  if (Date.now() - quote.at > QUOTE_FRESH_MS) {
    await refreshQuote();
    renewed = !!quote;
    return render();
  }
  for (const id of ['password', 'password2']) input(id).value = '';
  const [mine, payment] = [account, { payer, signer: wallet.signer, hotkey: account.address, quote }];
  await run(mine, () => payAndCreateKey(services(), mine, payment), true);
}

function showKey(receipt: Receipt) {
  showStep('done');
  show('progress', false);
  const base = `${config.gateway}/v1`;
  $('key').textContent = receipt.key;
  // Both as KubeTEE tells them, whatever this page expected.
  $('result-credited').textContent = formatUsd(receipt.credited);
  $('result-credit').textContent = formatUsd(receipt.remaining);
  $('result-name').textContent = receipt.name;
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

function whatIsMissing(): string {
  if (!chain) return 'Connecting to the Bittensor network.';
  if (opening) return 'Opening your account file.';
  if (!wallet) return 'Connect your wallet first.';
  if (known?.payer && known.payer !== selectedPayer()) {
    return `Choose the wallet that paid the first time. Only ${known.payer} can add credit to this account.`;
  }
  if (!quote) return 'Waiting for the price.';
  if (balance === null) return 'Reading your balance.';
  if (!holdsEnough(balance, quote)) {
    return 'This wallet does not hold enough TAO for the amount and the network fee.';
  }
  return saved ? '' : 'Save your account file first.';
}

/** Opens the help on getting TAO when the wallet turns out to hold too little, and closes it when it holds enough. */
function renderTaoHelp() {
  const enough = holdsEnough(balance, quote);
  // Only on a change: the visitor may open or close it in between.
  if (enough === null || enough === !tooLittle) return;
  tooLittle = !enough;
  show('too-little', tooLittle);
  $<HTMLDetailsElement>('get-tao').open = tooLittle;
}

function render() {
  const bonus = quote ? bonusFor(quote.gamma, known ? known.spent + known.deposit : 0n, Date.now()) : 0n;
  $('q-tao').textContent = quote ? shortTao(quote.tao) : '…';
  $('q-credit').textContent = quote ? `about ${formatUsd(quote.gamma + bonus)}` : '…';
  $('q-bonus').textContent = quote && bonus > 0n ? `${formatUsd(quote.gamma)} paid + ${formatUsd(bonus)} bonus` : '';
  $('bonus-rule').textContent = bonus > 0n ? `${BONUS.text} It counts when the credit is added.` : '';
  if (quote?.fee) $('q-fee').textContent = `about ${formatUnits((quote.fee / 10_000n) * 10_000n)} TAO`;
  $('q-price').textContent = quote ? `1 TAO buys ${formatUsd((quote.gamma * UNIT) / quote.tao)}` : '…';
  const least = quote ? quote.minimum + bonusFor(quote.minimum, known ? known.spent + known.deposit : 0n, Date.now()) : 0n;
  $('q-least').textContent = quote ? formatUsd(least) : '…';
  $('pay-credit').textContent = quote ? formatUsd(quote.gamma + bonus) : '…';
  $('pay-least').textContent = quote ? formatUsd(least) : '…';
  $('balance').textContent = balance === null ? '…' : shortTao(balance);
  $('pay-amount').textContent = quote ? shortTao(quote.tao) : '…';
  $('pay-units').textContent = quote ? quote.tao.toLocaleString('en-US') : '…';
  $('pay-account').textContent = account?.address ?? '…';
  $('pay').textContent = quote ? `Pay ${shortTao(quote.tao)}` : 'Pay';

  renderTaoHelp();
  $('step-wallet').classList.toggle('done', !!wallet);
  $('step-amount').classList.toggle('done', !!quote);
  $('step-account').classList.toggle('done', saved);
  const missing = whatIsMissing();
  $<HTMLButtonElement>('pay').disabled = !!missing || busy;
  status('pay-hint', missing || (renewed ? 'The price was old, so it was asked again. Check the amount and press Pay once more.' : ''));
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
    const type = (event.target as HTMLInputElement).checked ? 'text' : 'password';
    for (const id of ['password', 'password2']) input(id).type = type;
  });
  // A saved file opens with the password it was saved with, so a new password needs a new file.
  for (const id of ['password', 'password2']) {
    input(id).addEventListener('input', () => {
      saved = false;
      show('saved-row', false);
      status('save-status', '');
      render();
    });
  }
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
  $('resume').addEventListener('click', () => {
    const mine = account;
    const before = known?.deposit ? { ...known, deposit: 0n } : undefined;
    void run(mine, () => finish(services(), mine, before), false);
  });
  $('back').addEventListener('click', backToForm);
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
  if (window.top !== window.self) throw new PageError('Open this page in its own tab.');
  $<HTMLAnchorElement>('subwallet').href =
    `https://mobile.subwallet.app/browser?url=${encodeURIComponent(location.origin + location.pathname)}`;
  const connecting = connectChain(config);
  connecting.catch(() => {}); // told below
  account = await createAccount();
  bind();
  render();
  chain = await connecting;
  $<HTMLButtonElement>('open').disabled = false;
  void lookForWallets();
  await refreshQuote();
  setInterval(() => {
    if (busy || keyVisible || opening || document.visibilityState !== 'visible') return;
    void refreshQuote(true);
    void refreshBalance(true);
  }, QUOTE_EVERY_MS);
}

start().catch((error) => {
  $('fatal').textContent = told(error);
  show('fatal', true);
  document.querySelector<HTMLElement>('.steps')!.hidden = true;
  show('existing', false);
});
