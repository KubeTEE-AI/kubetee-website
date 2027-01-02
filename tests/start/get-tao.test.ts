import { experimental_AstroContainer as AstroContainer } from 'astro/container';
import { beforeAll, describe, expect, it, vi } from 'vitest';
import GetTao from '../../src/start/GetTao.astro';
import { holdsEnough, UNIT } from '../../src/start/money.ts';
import Page from '../../src/start/Page.astro';

const text = (html: string) => html.replace(/<[^>]+>/g, ' ').replace(/&quot;|&#34;/g, '"').replace(/&#39;/g, "'").replace(/\s+/g, ' ');
const tags = (html: string, name: string) => html.match(new RegExp(`<${name}\\b[^>]*>`, 'g')) ?? [];
/** The element with this id and everything in it. */
function element(html: string, id: string): string {
  const start = html.search(new RegExp(`<\\w+ id="${id}"`));
  const name = /^<(\w+)/.exec(html.slice(start))![1];
  let depth = 0;
  for (const tag of html.slice(start).matchAll(new RegExp(`<(/?)${name}\\b[^>]*>`, 'g'))) {
    depth += tag[1] ? -1 : 1;
    if (!depth) return html.slice(start, start + tag.index + tag[0].length);
  }
  throw new Error(`#${id} is not closed`);
}
/** What only a phone, or only a computer, shows. */
const only = (html: string, device: 'phone' | 'computer') =>
  text([...html.matchAll(new RegExp(`<(\\w+) class="${device}"[^>]*>[\\s\\S]*?</\\1>`, 'g'))].map(([part]) => part).join(' '));

let part: string;
let page: string;
beforeAll(async () => {
  vi.stubEnv('PUBLIC_START_PAGE', 'production');
  const container = await AstroContainer.create();
  part = await container.renderToString(GetTao);
  page = await container.renderToString(Page);
});

describe('the part "New to TAO or don\'t have a wallet?"', () => {
  it('names TAO.com, SubWallet, Talisman, then an exchange, by their official pages', () => {
    expect(tags(part, 'a').map((tag) => /href="([^"]+)"/.exec(tag)![1])).toEqual([
      'https://www.tao.com/',
      'https://www.subwallet.app/download',
      'https://talisman.xyz/download/',
      'https://www.kraken.com/buy/tao',
    ]);
  });
  it('says for each wallet where it runs, where it sells TAO and how it pays here', () => {
    const [tao, subwallet, talisman] = [...part.matchAll(/<li\b[^>]*>([\s\S]*?)<\/li>/g)].map(([, item]) => text(item));
    expect(tao).toMatch(/TAO\.com.*phone app and Chrome extension.*"Buy TAO", then "Pay with Coinbase"/);
    expect(tao).toContain('Not offered in some countries, for example the United Kingdom and India.');
    expect(tao).toMatch(/To pay on this page, use its extension on a computer, with the same wallet/);
    expect(subwallet).toMatch(/SubWallet.*phone and computer.*"Buy".*On a phone, this page opens in the app's own browser/);
    expect(talisman).toMatch(/Talisman.*browser extension for a computer.*"More", then "Buy\/Sell"/);
  });
  it('opens links in a new tab without telling the other site anything', () => {
    for (const tag of tags(part, 'a')) {
      expect(tag).toContain('target="_blank"');
      expect(tag).toContain('rel="noopener noreferrer"');
    }
  });
  it('loads nothing: links only', () => {
    for (const name of ['script', 'iframe', 'img', 'form', 'link', 'object', 'embed']) expect(tags(part, name)).toEqual([]);
    expect(part).not.toMatch(/\son\w+=/);
  });
  it('says who sells, what can stop a purchase and what KubeTEE does not do', () => {
    const said = text(part);
    expect(said).toMatch(/^ ?New to TAO or don.t have a wallet\?/);
    for (const line of [
      'TAO is the coin of the Bittensor network',
      'checks your identity',
      'not offered in every country',
      'a new account can take time',
      'KubeTEE does not sell TAO, never holds yours and gets no payment from these companies',
      'the amount you want to spend, plus a little for fees',
      'Type your recovery phrase only in the wallet itself',
    ]) expect(said).toContain(line);
    // The provider shows its fees; a figure here would soon be wrong.
    expect(said).not.toMatch(/\d\s*%|[$€]\s*\d/);
  });
  it('is closed unless asked, and takes the last step from the page around it', async () => {
    const container = await AstroContainer.create();
    expect(tags(part, 'details')[0]).not.toMatch(/\sopen\b/);
    const other = await container.renderToString(GetTao, { props: { id: 'help', open: true }, slots: { default: 'Go on there.' } });
    expect(tags(other, 'details')[0]).toMatch(/id="help".*\sopen\b/);
    expect(text(other)).toContain('Go on there.');
  });
});

describe('/start without a wallet', () => {
  const block = () => element(page, 'no-wallet');
  it('shows the part already open', () => {
    expect(tags(block(), 'details')).toHaveLength(1);
    expect(tags(block(), 'details')[0]).toMatch(/\sopen\b/);
  });
  it('names the wallets in the same order as the help', () => {
    expect(only(block(), 'computer')).toMatch(/Already have TAO\.com, SubWallet, Talisman or Polkadot\.js\?/);
    expect(only(block(), 'phone')).toMatch(/^[^]*?TAO\.com[^]*?SubWallet/);
  });
  it('tells a phone to pay on a computer with TAO.com, or here with SubWallet, by the button that was there', () => {
    expect(block()).toContain('id="subwallet"');
    expect(only(block(), 'phone')).toMatch(/With TAO\.com, open this page on a computer/);
    expect(only(block(), 'phone')).toContain('press "Open in SubWallet" above');
    expect(only(block(), 'phone')).not.toContain('reload');
  });
  it('tells a computer to reload, because a new extension is not seen before', () => {
    expect(only(block(), 'computer')).toContain('reload it and connect the wallet');
  });
  it('names Nova Wallet and Polkadot.js only for people who have them', () => {
    expect(only(block(), 'phone')).toContain('Already use Nova Wallet?');
    expect(only(block(), 'computer')).toMatch(/Already have .*Polkadot\.js.*reload this page/);
    expect(part).not.toMatch(/Nova|Polkadot\.js/);
    expect(page.match(/Nova Wallet/g)).toHaveLength(1);
  });
});

describe('/start, the amount', () => {
  it('says the two things to know before a payment, and nothing else about the price', () => {
    const step = element(page, 'step-amount');
    const said = [...step.matchAll(/<p\b(?![^>]*\brole=)[^>]*>([\s\S]*?)<\/p>/g)].map(([, words]) => text(words).trim());
    expect(said).toEqual([
      'We add 5% to cover the slippage and fees of the transaction.',
      'Your credit never expires. A payment is final. Credit cannot be refunded, moved or turned back into TAO.',
    ]);
    expect([...step.matchAll(/<dt\b[^>]*>([^<]*)<\/dt>/g)].map(([, name]) => name)).toEqual(['You pay', 'Your credit']);
    expect(text(page)).not.toMatch(/bonus|doubl|gamma is|at least/i);
  });
  it('keeps what nobody may miss', () => {
    for (const line of [
      'KubeTEE never asks for a seed phrase or a private key.',
      'Nobody can restore them, KubeTEE included. To add credit later, pay from the same wallet.',
      'Open it to finish a payment, make another key or add credit.',
    ]) expect(text(page)).toContain(line);
  });
});

describe('/start, the payment', () => {
  it('says that it is the wallet that may show only code, and what to do then', () => {
    expect(text(element(page, 'step-pay'))).toContain('Does your wallet show only code? Decline, update it and try again.');
  });
});

describe('/start with a wallet', () => {
  const quote = { tao: UNIT, fee: 700_000n };
  it('keeps the part closed and one click away, in the first step', () => {
    const more = element(element(page, 'step-wallet'), 'more-tao');
    expect(tags(more, 'details')[0]).toContain('id="get-tao"');
    expect(tags(more, 'details')[0]).not.toMatch(/\sopen\b/);
    expect(tags(element(page, 'step-amount'), 'details')).toEqual([]);
  });
  it('says next to the amount when the wallet holds too little, and leads to the part', () => {
    const warning = element(element(page, 'step-amount'), 'too-little');
    expect(warning).toMatch(/^<p[^>]*\shidden/);
    expect(text(warning)).toContain('does not hold enough TAO for this amount');
    expect(warning).toContain('href="#get-tao"');
  });
  it('knows a wallet with enough TAO, to the last unit', () => {
    // The payment, its fee, and what an account must keep to exist.
    expect(holdsEnough(1_000_701_000n, quote)).toBe(true);
    expect(holdsEnough(1_000_700_999n, quote)).toBe(false);
    expect(holdsEnough(0n, { tao: UNIT, fee: null })).toBe(false);
  });
  it('does not guess while the balance or the price is being asked', () => {
    expect(holdsEnough(null, quote)).toBeNull();
    expect(holdsEnough(5n, null)).toBeNull();
  });
});
