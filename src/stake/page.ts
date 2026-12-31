// The page: reads the form, shows what flow.ts does, and shows the outcome. Nothing here writes to
// storage, logs, or sends anything except through chain.ts, rewards.ts and ../start/gateway.ts.
import { WsProvider } from '@polkadot/api';
import { type Account, openAccount } from '../start/account.ts';
import { PageError, told } from '../start/errors.ts';
import { type AccountState, finish, LostPayment, readAccount, type Receipt, resume, UnfinishedPayment } from '../start/flow.ts';
import { gatewayClient } from '../start/gateway.ts';
import { formatUnits, formatUsd, type MintQuote, UNIT } from '../start/money.ts';
import { connectWallet, type ConnectedWallet, findWallets, walletLabel } from '../start/wallet.ts';
import {
  offer,
  payRefusal,
  roundedUp,
  shortUnits,
  shownDay,
  stakeRefusal,
  tooLittleTao,
  TooSmall,
  type Trade,
  typedAmount,
  unstakeRefusal,
} from './amounts.ts';
import { connectStake, type Holdings, type StakeCall, type StakeChain, type Validator } from './chain.ts';
import { stakeConfig } from './config.ts';
import { changeStake, creditOnly, lookAgain, LostChange, payWithStake, type StakeStep } from './flow.ts';
import { pastDays } from './past-days.ts';
import { type Archive, goOn, type Growth, type History, history, outOfDate, type Rewards } from './rewards.ts';

type Kind = StakeCall['kind'];

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const input = (id: string) => $<HTMLInputElement>(id);
const show = (id: string, visible: boolean) => ($(id).hidden = !visible);

function status(id: string, text: string, bad = false) {
  $(id).textContent = text;
  $(id).classList.toggle('bad', bad);
}

function element(tag: string, className: string, ...content: (string | Node)[]) {
  const made = document.createElement(tag);
  made.className = className;
  made.append(...content);
  return made;
}

const QUOTE_EVERY_MS = 30_000;
const QUOTE_FRESH_MS = 60_000;
const SILENT_WALLET_MS = 30_000;
const ARCHIVE_MS = 60_000; // the node may ask for a pause (see rewards.ts)

const config = stakeConfig(import.meta.env)!;
const gateway = gatewayClient(config.gateway, config.service, (...args) => fetch(...args));

interface Quote {
  kind: Kind;
  amount: bigint;
  /** What the wallet or the account receives, and the least of it. */
  get: bigint;
  least: bigint;
  trade: Trade | null; // to stake and unstake
  mint: MintQuote | null; // to pay
  fee: bigint | null; // once a wallet and a validator are chosen
  at: number;
}

let chain: StakeChain | null = null; // until the network has answered
let past: History | null = null;
let validators: Validator[] = [];
let growth: Growth | null = null;
let wallet: ConnectedWallet | null = null;
let holdings: Holdings | null = null;
let rewards: Rewards | 'reading' | null = null; // null: not available
let offered = ''; // the amount this page put into the field, and not the visitor
let account: Account | null = null;
let known: AccountState | null = null;
let quote: Quote | null = null;
let quoteRun = 0;
let busy = false;
let opening = false;
let renewed = false; // the price was too old to sign, and was asked again
let tooSmall = 0n; // the largest amount of SN90 the chain did not take for a payment
let tooLittle = ''; // why the wallet cannot stake, while the page says how to get TAO

const services = () => ({ chain: chain!, gateway, onStep: showStep, onNotice: showNotice });

const short = (address: string) => `${address.slice(0, 6)}…${address.slice(-6)}`;
const isOurs = (hotkey: string) => hotkey === config.service;

// What is chosen

const checked = (name: string) => document.querySelector<HTMLInputElement>(`input[name=${name}]:checked`)?.value ?? null;
const kind = () => checked('kind') as Kind;
const payer = () => (wallet ? $<HTMLSelectElement>('payer').value : null);
const validator = () => (kind() === 'stake' ? checked('validator') : $<HTMLSelectElement>('position').value) || null;
const amount = () => typedAmount(input('amount').value);
const staked = (hotkey: string | null) => holdings?.positions.find((one) => one.hotkey === hotkey)?.alpha ?? 0n;

function callOf(quote: Quote, hotkey: string): StakeCall | null {
  if (quote.kind === 'pay') {
    return account && { kind: 'pay', validator: hotkey, account: account.address, alpha: quote.amount, quote: quote.mint! };
  }
  return { kind: quote.kind, validator: hotkey, trade: quote.trade! };
}

// Price

async function refreshQuote(keepOld = false) {
  if (!chain) return;
  const run = ++quoteRun;
  const [asked, units] = [kind(), amount()];
  if (!keepOld) quote = null;
  render();
  status('quote-status', '');
  if (!units) return;
  if (!quote) status('quote-status', 'Asking the chain for the price…');
  try {
    const mint = asked === 'pay' ? await chain.quotePayment(units) : null;
    const trade = asked === 'stake' ? await chain.quoteStake(units) : asked === 'unstake' ? await chain.quoteUnstake(units) : null;
    const [get, least] = mint ? [mint.gamma, mint.minimum] : [trade!.get, trade!.least];
    const next: Quote = { kind: asked, amount: units, get, least, trade, mint, fee: null, at: Date.now() };
    const [from, hotkey] = [payer(), validator()];
    const call = from && hotkey && callOf(next, hotkey);
    if (call) next.fee = await chain.fee(from, call);
    if (run !== quoteRun || busy) return;
    quote = next;
    status('quote-status', '');
  } catch (error) {
    if (run !== quoteRun || busy) return;
    quote = null;
    if (asked === 'pay' && error instanceof TooSmall && units > tooSmall) tooSmall = units;
    // An amount of the page's own is taken back, with the reason next to it.
    if (error instanceof TooSmall && input('amount').value === offered) {
      suggest();
      if (run !== quoteRun) return;
    }
    status('quote-status', told(error), true);
  }
  render();
}

// Validators

const percent = (hundredths: number) => `${(hundredths / 100).toFixed(2).replace(/\.?0+$/, '')}%`;

/** What 100 SN90 received: hundredths of a percent are hundredths of an SN90. */
function per100(part: bigint | null): string {
  if (part === null) return 'not available';
  const size = part < 0n ? -part : part;
  return `${part < 0n ? '-' : ''}${size / 100n}.${(size % 100n).toString().padStart(2, '0')}`;
}

function received(hotkey: string): string {
  const past = growth?.of.get(hotkey);
  if (!past || (past.week === null && past.month === null)) return 'Rewards received: not available';
  return `100 SN90 received ${per100(past.week)} in 7 days, ${per100(past.month)} in 30 days`;
}

function named(hotkey: string): string {
  const name = validators.find((one) => one.hotkey === hotkey)?.name;
  return `${name ? `${name} · ` : ''}${short(hotkey)}${isOurs(hotkey) ? ' (run by KubeTEE AI LTD)' : ''}`;
}

/** Validators the wallet already uses first, then by size. Nothing is chosen for the visitor. */
function listValidators() {
  const before = checked('validator');
  const focused = $('validators').contains(document.activeElement);
  const order = [...validators].sort((a, b) => {
    const [x, y] = [staked(a.hotkey), staked(b.hotkey)];
    if (x !== y) return x < y ? 1 : -1;
    return a.alpha < b.alpha ? 1 : -1;
  });
  $('validators').replaceChildren(
    ...order
      .filter(({ active }) => active)
      .map(({ hotkey, name, alpha, fee }) => {
        const radio = document.createElement('input');
        Object.assign(radio, { type: 'radio', name: 'validator', value: hotkey, checked: hotkey === before });
        radio.addEventListener('change', () => void refreshQuote(true));
        const lines = element('span', 'lines', element('span', 'name', name ?? short(hotkey)));
        if (isOurs(hotkey)) lines.append(element('span', 'ours', 'run by KubeTEE AI LTD'));
        if (name) lines.append(element('span', 'mono', short(hotkey)));
        lines.append(element('span', '', `${shortUnits(alpha, alpha < 100n * UNIT ? 4 : 0)} SN90 staked in total · fee ${percent(fee)}`));
        lines.append(element('span', '', received(hotkey)));
        const mine = staked(hotkey);
        if (mine) lines.append(element('span', 'mine', `You have ${shortUnits(mine)} SN90 here`));
        const label = element('label', 'validator', radio, lines);
        label.title = hotkey;
        return label;
      }),
  );
  if (focused) document.querySelector<HTMLInputElement>('input[name=validator]:checked')?.focus({ preventScroll: true });
  status(
    'growth-dates',
    growth ? `Rewards are read from the chain, after the validator's fee, from ${shownDay(growth.from)} to ${shownDay(growth.to)}.` : '',
  );
}

async function refreshValidators() {
  if (!chain) return;
  try {
    validators = await chain.validators(holdings?.positions.map(({ hotkey }) => hotkey) ?? []);
    status('validators-status', '');
  } catch (error) {
    if (!validators.length) status('validators-status', told(error), true);
  }
  listValidators();
  listPositions();
}

// Old state, from the daily file of this site and the archive node. Without an answer the page shows no figure.

/** Connected with the first question: the list of validators needs none when the daily file is there. */
let connection: Promise<WsProvider> | null = null;
const archive: Archive = {
  async send(method, params) {
    connection ??= (async () => {
      const provider = new WsProvider(config.archive);
      await provider.isReady;
      return provider;
    })();
    return (await connection).send(method, params);
  },
};

function pastOf({ base, node, keys }: StakeChain): History {
  // A part of this page's script, so that no other page loads it.
  const file = async () => pastDays((await import('../data/sn90-pools.json')).default, base.genesis);
  return (past ??= history({ archive, live: node, file }, keys, config));
}

function inTime<T>(work: Promise<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    setTimeout(() => reject(new Error('no answer')), ARCHIVE_MS);
    work.then(resolve, reject);
  });
}

async function refreshGrowth() {
  const hotkeys = validators.filter(({ active }) => active).map(({ hotkey }) => hotkey);
  growth = await inTime(pastOf(chain!).growth(hotkeys)).catch(() => null);
  listValidators();
}

async function refreshRewards() {
  const from = payer();
  if (!from) return;
  rewards = 'reading';
  listPositions();
  suggest();
  const positions = holdings?.positions.map(({ hotkey }) => hotkey) ?? [];
  const found = await inTime(pastOf(chain!).rewards(from, positions)).catch(() => null);
  if (from !== payer()) return;
  rewards = found;
  if (found && holdings) goOn(found, holdings.now);
  listPositions();
  suggest();
}

// Wallet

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
  show('more-tao', true); // the same help, closed and one click away
}

async function connect(key: string, button: HTMLButtonElement) {
  if (!chain) return;
  button.disabled = true;
  status('wallet-status', 'Allow this site in your wallet. No window? Open the wallet yourself, the request waits there.');
  try {
    wallet = await connectWallet(key, chain.base.genesis);
    $('payer').replaceChildren(...wallet.accounts.map(({ address, name }) => new Option(`${name} · ${short(address)}`, address)));
    show('connected', true);
    status('wallet-status', '');
    await openWallet();
  } catch (error) {
    status('wallet-status', told(error), true);
  } finally {
    button.disabled = false;
  }
}

/** Everything that belongs to the chosen address of the wallet. */
async function openWallet() {
  holdings = null;
  rewards = null;
  $<HTMLSelectElement>('position').value = '';
  await refreshHoldings();
  void refreshRewards();
  void refreshQuote(true);
}

async function refreshHoldings(keepOld = false) {
  const from = payer();
  if (!from || !chain) return;
  render();
  try {
    const now = await chain.holdings(from);
    if (from !== payer()) return;
    holdings = now;
    if (rewards && rewards !== 'reading') goOn(rewards, now.now);
    status('wallet-status', '');
    await refreshValidators();
    suggest();
  } catch {
    if (!keepOld) status('wallet-status', 'Your stake could not be read. Reload the page.', true);
  }
  render();
}

function listPositions() {
  const positions = holdings?.positions ?? [];
  const sums = rewards && rewards !== 'reading' ? rewards : null;
  $('positions').replaceChildren(
    ...positions.map(({ hotkey, alpha }) =>
      element(
        'li',
        '',
        element('span', 'name', named(hotkey)),
        element('span', '', `${shortUnits(alpha)} SN90 staked`),
        ...(sums ? [element('span', '', `${shortUnits(sums.of.get(hotkey) ?? 0n)} SN90 received`)] : []),
      ),
    ),
  );
  show('no-positions', !!holdings && !positions.length);
  $('total').textContent = holdings ? `${shortUnits(positions.reduce((sum, { alpha }) => sum + alpha, 0n))} SN90` : '…';
  $('rewards').textContent = rewards === 'reading' ? 'reading…' : sums ? `${shortUnits(sums.total)} SN90` : 'not available';
  $('rewards-dates').textContent = sums
    ? `From ${shownDay(sums.from)} to ${shownDay(sums.to)}, read from the chain on ${sums.days} days. On a day when you staked or unstaked, only the smaller stake counts. With several transactions on such a day, or when it could not be read, nothing counts.`
    : holdings && !rewards
      ? 'The node that keeps the past of the chain did not answer. Reload this page later to try again.'
      : '';

  const select = $<HTMLSelectElement>('position');
  const before = select.value;
  // Do not close a list that the visitor has open.
  const same = [...select.options].slice(1).map(({ value }) => value).join() === positions.map(({ hotkey }) => hotkey).join();
  if (same && positions.length && select === document.activeElement) return;
  select.replaceChildren(
    new Option(positions.length ? 'Choose a validator' : 'No SN90 staked', ''),
    ...positions.map(({ hotkey, alpha }) => new Option(`${named(hotkey)}: ${shortUnits(alpha)} SN90`, hotkey)),
  );
  // With a single one there is nothing to choose.
  select.value = positions.some(({ hotkey }) => hotkey === before) ? before : positions.length === 1 ? positions[0].hotkey : '';
}

// The amount

/** Offers what is left of the rewards for a payment. It never changes an amount the visitor typed or took away. */
function suggest() {
  const hotkey = validator();
  const paying = kind() === 'pay' && hotkey && holdings;
  const { amount, hint } = paying ? offer(rewards, hotkey, staked(hotkey), tooSmall) : { amount: null, hint: '' };
  $('suggested').textContent = hint;
  const text = amount === null ? '' : shortUnits(amount).replaceAll(',', '');
  if (input('amount').value !== offered || text === offered) return;
  input('amount').value = offered = text;
  void refreshQuote();
}

/** Another action, wallet or validator: an amount typed for the one before must not stay. */
function clearAmount() {
  input('amount').value = offered = '';
  quoteRun++;
  quote = null;
  status('quote-status', '');
  suggest();
  render();
}

// KubeTEE account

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
    const state = await readAccount(creditOnly(services()), opened);
    [account, known] = [opened, state];
    for (const id of ['open-password', 'open-text', 'open-file']) input(id).value = '';
    status('open-status', '');
    void refreshQuote(true);
  } catch (error) {
    status('open-status', told(error), true);
  } finally {
    button.disabled = false;
    opening = false;
    render();
  }
}

/** Reads the opened account again: another tab may have paid into it. */
async function refreshAccount() {
  const mine = account;
  if (!mine) return;
  const now = await readAccount(creditOnly(services()), mine).catch(() => null);
  if (now && mine === account) known = now;
}

function renderAccount() {
  show('account-form', !account);
  show('opened', !!account);
  if (!account || !known) return;
  $('opened-address').textContent = account.address;
  $('opened-credit').textContent = formatUsd(known.remaining);
  $('opened-payer').textContent = known.payer;
  show('opened-payer-row', !!known.payer);
  $('opened-paid').textContent = formatUsd(known.deposit);
  show('unfinished', known.deposit > 0n);
}

// Working on it

const STEPS: StakeStep[] = ['wallet', 'payment', 'credit'];

let silent: ReturnType<typeof setTimeout>;

function showStep(step: StakeStep | 'done') {
  clearTimeout(silent);
  if (step === 'wallet') {
    silent = setTimeout(
      () =>
        showNotice(
          'Your wallet has not answered. Open it yourself: the request may be waiting there. Did you close it without confirming? Then nothing was sent: reload this page.',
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

/**
 * Runs one transaction, or what is left of one. `steps` are those to show. `work` holds the wallet, the
 * account and the amounts it began with, so nothing on the form can change them.
 */
async function run<T>(steps: StakeStep[], work: () => Promise<T>, done: (result: T) => void, mine: Account | null) {
  if (busy) return;
  busy = true;
  render();
  show('form', false);
  document.querySelectorAll<HTMLElement>('.progress li').forEach((item, i) => (item.hidden = !steps.includes(STEPS[i])));
  show('progress-status', false);
  showNotice('');
  show('retry', false);
  show('back', false);
  show('progress', true);
  $('progress-title').textContent = 'Working on it. Keep this page open';
  $('progress-title').focus();
  try {
    const result = await work();
    showStep('done');
    show('progress', false);
    done(result);
    show('result', true);
    $('result-title').focus();
  } catch (error) {
    showNotice('');
    $('progress-title').textContent = 'Not finished';
    $('progress-status').textContent = told(error);
    show('progress-status', true);
    // Each of these looks for the same transaction again. None asks the wallet for another one.
    let retry: (() => void) | null = null;
    if (error instanceof LostChange) retry = () => run(['payment'], () => lookAgain(services(), error) as Promise<T>, done, mine);
    if (error instanceof LostPayment) {
      retry = () => run(['payment', 'credit'], () => resume(creditOnly(services()), mine!, error) as Promise<T>, done, mine);
    }
    if (error instanceof UnfinishedPayment) {
      retry = () => run(['credit'], () => finish(creditOnly(services()), mine!, error.before) as Promise<T>, done, mine);
    }
    $('retry').textContent = error instanceof UnfinishedPayment ? 'Try to finish' : 'Look again';
    $('retry').onclick = retry;
    show('retry', !!retry);
    // The form behind it can send again, so never while a transaction is on its way.
    show('back', !retry);
  } finally {
    clearTimeout(silent);
    busy = false;
  }
}

function result(title: string, text: string) {
  $('result-title').textContent = title;
  $('result-text').textContent = text;
}

function showCredit({ credited, remaining }: Receipt) {
  result('Credit added', 'The API keys of this account use it at once.');
  $('result-credited').textContent = formatUsd(credited);
  $('result-credit').textContent = formatUsd(remaining);
  show('result-account', true);
}

/** Back to the form: empty after a transaction, and as it was when the wallet or the chain refused one. */
async function backToForm(sent: boolean) {
  show('progress', false);
  show('result', false);
  show('result-account', false);
  show('form', true);
  if (sent) {
    holdings = null; // it is another one now, and so is what is left of the rewards
    clearAmount();
  } else void refreshQuote(true);
  render();
  $('action').scrollIntoView();
  await refreshAccount();
  await refreshHoldings(true);
}

async function act() {
  const [from, hotkey] = [payer(), validator()];
  if (!quote || !from || !hotkey || !wallet || busy || whatIsMissing()) return;
  renewed = false;
  if (Date.now() - quote.at > QUOTE_FRESH_MS) {
    await refreshQuote();
    renewed = !!quote;
    return render();
  }
  const [{ signer }, call, mine] = [wallet, callOf(quote, hotkey)!, account];
  if (call.kind === 'pay') {
    const seen = holdings!.now.get(hotkey)?.mine ?? 0n;
    return run(STEPS, () => payWithStake(services(), from, signer, mine!, call, seen), showCredit, mine);
  }
  await run(
    ['wallet', 'payment'],
    () => changeStake(services(), from, signer, call),
    (got) => {
      if (call.kind === 'stake') {
        result('SN90 staked', `${got === null ? 'The stake is on the chain' : `${shortUnits(got)} SN90 is staked`} with ${named(hotkey)}.`);
      } else {
        result('SN90 unstaked', got === null ? 'The TAO is in your wallet.' : `${shortUnits(got)} TAO is in your wallet.`);
      }
    },
    mine,
  );
}

// What is on the screen

const TEXT: Record<Kind, { title: string; unit: string; pay: string; get: string; least: string; button: string; call: string }> = {
  stake: {
    title: 'Stake SN90',
    unit: 'TAO',
    pay: 'You pay',
    get: 'SN90 staked',
    least: 'Least SN90, if the price moves',
    button: 'Stake',
    call: 'SubtensorModule.add_stake_limit (or addStakeLimit)',
  },
  pay: {
    title: 'Pay with staking rewards',
    unit: 'SN90',
    pay: 'SN90 burned',
    get: 'Your credit',
    least: 'Least credit, if the price moves',
    button: 'Pay with',
    call: 'SubtensorModule.mint_gamma_with_stake (or mintGammaWithStake)',
  },
  unstake: {
    title: 'Unstake SN90',
    unit: 'SN90',
    pay: 'SN90 unstaked',
    get: 'You receive',
    least: 'Least TAO, if the price moves',
    button: 'Unstake',
    call: 'SubtensorModule.remove_stake_limit (or removeStakeLimit)',
  },
};

/** The first reason not to ask the wallet, or ''. */
function whatIsMissing(): string {
  if (!chain) return 'Connecting to the Bittensor network.';
  if (opening) return 'Opening your account file.';
  if (!wallet) return 'Connect your wallet first.';
  if (!holdings) return 'Reading your stake.';
  const now = kind();
  if (now === 'pay') {
    if (!account) return 'Open your KubeTEE account file first.';
    if (known?.deposit) return 'Finish the payment that is waiting in this account first.';
    if (known?.payer && known.payer !== payer()) {
      return `Choose the wallet that paid the first time. Only ${known.payer} can add credit to this account.`;
    }
  }
  if (now !== 'stake' && !holdings.positions.length) return 'This wallet has no SN90 staked.';
  const hotkey = validator();
  if (!hotkey) return 'Choose a validator.';
  const fee = quote?.fee ?? 0n;
  const stake = { staked: staked(hotkey), free: holdings.free, balance: holdings.balance, fee };
  const refusal =
    now === 'stake'
      ? stakeRefusal({ tao: amount(), minimum: chain.minimum, balance: holdings.balance, fee })
      : now === 'pay'
        ? payRefusal({ ...stake, alpha: amount() })
        : // Before there is a price, nothing is known to be too small.
          unstakeRefusal({ ...stake, alpha: amount(), get: quote?.get ?? chain.least, minimum: chain.least });
  if (refusal) return refusal;
  if (!quote || quote.fee === null) return 'Waiting for the price.';
  if (now === 'stake' && !input('agree').checked) return 'Read the warning above and tick its box first.';
  return '';
}

/** Opens the help on getting TAO when the wallet turns out to hold too little to stake, and closes it when it holds enough. */
function renderTaoHelp() {
  let reason = '';
  if (kind() === 'stake') {
    // Not known yet, or the visitor is still typing.
    if (!holdings || !chain || (input('amount').value && !quote)) return;
    reason = tooLittleTao({ tao: quote?.amount ?? null, minimum: chain.minimum, balance: holdings.balance, fee: quote?.fee ?? 0n });
  }
  if (reason === tooLittle) return;
  // Only when it begins or ends: the visitor may open or close it in between.
  if (!reason || !tooLittle) $<HTMLDetailsElement>('get-tao').open = !!reason;
  tooLittle = reason;
  $('too-little-reason').textContent = reason;
  show('too-little', !!reason);
}

function render() {
  const now = kind();
  const text = TEXT[now];
  const [paying, staking] = [now === 'pay', now === 'stake'];
  const got = (units: bigint) => (paying ? formatUsd(units) : `${shortUnits(units)} ${staking ? 'SN90' : 'TAO'}`);

  $('balance').textContent = holdings ? `${shortUnits(holdings.balance)} TAO` : '…';
  show('choose-validator', staking);
  show('choose-position', !staking);
  show('agree-row', staking);
  show('account', paying);
  show('burn', paying);
  show('all', now === 'unstake');
  renderTaoHelp();
  if (paying) renderAccount();

  $('action-title').textContent = text.title;
  $('amount-label').textContent = `Amount in ${text.unit}${staking && chain ? `, at least ${roundedUp(chain.minimum)}` : ''}`;
  $('q-pay-label').textContent = text.pay;
  $('q-get-label').textContent = text.get;
  $('q-least-label').textContent = text.least;
  $('q-pay').textContent = quote ? `${formatUnits(quote.amount)} ${text.unit}` : '…';
  $('q-get').textContent = quote ? `about ${got(quote.get)}` : '…';
  $('q-least').textContent = quote ? got(quote.least) : '…';
  $('q-fee').textContent = quote?.fee ? `about ${shortUnits(quote.fee, 6)} TAO` : '…';
  const [tao, alpha] = quote ? (staking ? [quote.amount, quote.get] : [quote.get, quote.amount]) : [0n, 1n];
  const price = (tao * UNIT) / alpha;
  $('q-price').textContent = quote ? `1 SN90 = ${paying ? `$${shortUnits(price)}` : `${shortUnits(price, 6)} TAO`}` : '…';

  show('q-limit-row', !paying);
  $('q-limit').textContent = quote?.trade ? `1 SN90 = ${shortUnits(quote.trade.limit, 6)} TAO` : '…';

  const left = quote && !staking ? staked(validator()) - quote.amount : 0n;
  const clears = now === 'unstake' && left > 0n && !!chain && (left * price) / UNIT < chain.leftover;
  $('leftover').textContent = clears ? `The rest would be worth less than ${shortUnits(chain!.leftover)} TAO, so the chain unstakes it too.` : '';

  $('c-call').textContent = text.call;
  $('c-validator').textContent = validator() ?? '…';
  $('c-amount').textContent = quote ? `${formatUnits(quote.amount)} (or ${quote.amount})` : '…';
  $('c-limit-label').textContent = paying ? 'Least gamma (min_amount_out)' : 'Limit price for 1 SN90, in TAO';
  const limit = quote && (quote.mint?.minimum ?? quote.trade!.limit);
  $('c-limit').textContent = limit ? `${formatUnits(limit)} (or ${limit})` : '…';
  $('c-account').textContent = account?.address ?? '…';
  show('c-account-row', paying);
  show('c-partial-row', !paying);

  const chosen = validator();
  $('burn-from').textContent = chosen ? `taken from your stake with ${named(chosen)} and ` : '';
  $('act-validator').textContent = chosen ? `Validator: ${named(chosen)}` : '';

  const missing = whatIsMissing();
  $('act').textContent = quote ? `${text.button} ${formatUnits(quote.amount)} ${text.unit}` : text.button;
  $<HTMLButtonElement>('act').disabled = !!missing || busy;
  status('act-hint', missing || (renewed ? 'The price was old, so it was asked again. Check the amounts and press the button once more.' : ''));
}

function bind() {
  document.querySelectorAll('input[name=kind]').forEach((radio) => radio.addEventListener('change', clearAmount));
  $('position').addEventListener('change', clearAmount);
  $('payer').addEventListener('change', () => {
    clearAmount();
    void openWallet();
  });
  let typing: ReturnType<typeof setTimeout>;
  input('amount').addEventListener('input', () => {
    clearTimeout(typing);
    quoteRun++;
    quote = null;
    renewed = false;
    render();
    typing = setTimeout(refreshQuote, 500);
  });
  $('all').addEventListener('click', () => {
    const [all, free] = [staked(validator()), holdings?.free ?? 0n];
    input('amount').value = formatUnits(all < free ? all : free);
    void refreshQuote();
  });
  input('agree').addEventListener('change', render);
  $('open').addEventListener('click', openExisting);
  $('close').addEventListener('click', () => {
    account = known = null;
    render();
  });
  $('finish').addEventListener('click', () => {
    const [mine, before] = [account!, { ...known!, deposit: 0n }];
    void run(['credit'], () => finish(creditOnly(services()), mine, before), showCredit, mine);
  });
  $('act').addEventListener('click', act);
  $('back').addEventListener('click', () => backToForm(false));
  $('again').addEventListener('click', () => backToForm(true));
  window.addEventListener('beforeunload', (event) => {
    if (busy) event.preventDefault();
  });
}

async function start() {
  // The site cannot send a header against framing, so the page refuses it itself.
  if (window.top !== window.self) throw new PageError('Open this page in its own tab.');
  bind();
  if (location.hash === '#pay') document.querySelector<HTMLInputElement>('input[name=kind][value=pay]')!.checked = true; // from /start
  render();
  chain = await connectStake(config);
  $<HTMLButtonElement>('open').disabled = false;
  void lookForWallets();
  await refreshValidators();
  void refreshGrowth();
  render();
  setInterval(async () => {
    if (busy || opening || document.visibilityState !== 'visible' || $('form').hidden) return;
    await Promise.all([refreshAccount(), refreshHoldings(true)]);
    if (rewards && rewards !== 'reading' && outOfDate(rewards)) void refreshRewards();
    void refreshQuote(true);
  }, QUOTE_EVERY_MS);
}

start().catch((error) => {
  $('fatal').textContent = told(error);
  show('fatal', true);
  show('form', false);
});
