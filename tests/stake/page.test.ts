import { experimental_AstroContainer as AstroContainer } from 'astro/container';
import { afterEach, describe, expect, it, vi } from 'vitest';
import Page from '../../src/stake/Page.astro';
import StartPage from '../../src/start/Page.astro';

afterEach(() => vi.unstubAllEnvs());

/** The page as a build with these settings has it. */
async function page(start = '') {
  vi.stubEnv('PUBLIC_STAKE_PAGE', 'production');
  vi.stubEnv('PUBLIC_START_PAGE', start);
  return (await AstroContainer.create()).renderToString(Page);
}
const text = (html: string) => html.replace(/<style[\s\S]*?<\/style>|<[^>]+>/g, ' ').replace(/\s+/g, ' ');
/** From the element with this id to the one with the other. */
const part = (html: string, from: string, to: string) => html.slice(html.indexOf(`id="${from}"`), html.indexOf(`id="${to}"`));

describe('/stake', () => {
  it('has the help of /start open when no wallet is found, and nothing else to say there', async () => {
    const block = part(await page(), 'no-wallet', 'connected');
    expect(block).toMatch(/<details[^>]*\sopen\b/);
    expect(text(block)).toMatch(/No Bittensor wallet was found in this browser\. New to TAO or don.t have a wallet\?/);
    expect(block).not.toContain('Polkadot.js');
  });
  it('has it closed with the wallet otherwise, and next to the amount the way to it', async () => {
    const html = await page();
    const block = part(html, 'more-tao', 'action');
    expect(block).toMatch(/^id="more-tao" hidden/);
    expect(block).toMatch(/<details id="get-tao"/);
    expect(block).not.toMatch(/<details[^>]*\sopen\b/);
    const warning = part(html, 'too-little', 'leftover');
    expect(warning).toMatch(/^id="too-little"[^>]*\shidden/);
    expect(warning).toContain('href="#get-tao"');
    expect(warning).not.toContain('<details');
  });
  it('has a place for the validator right before the button, and in the warning about the burned SN90', async () => {
    const html = await page();
    expect(html).toMatch(/<p id="act-validator"[^>]*><\/p>\s*<button id="act"/);
    expect(text(part(html, 'burn', 'act-validator'))).toContain('This SN90 is burned. It cannot come back');
    expect(part(html, 'burn', 'act-validator')).toContain('id="burn-from"');
  });
  it('sends to /start for an account when that page exists', async () => {
    const block = part(await page('production'), 'account-form', 'open-file');
    expect(block).toContain('href="/start/"');
    expect(text(block)).toContain('No account yet? Save an account file on /start (step 3, no payment needed) and come back.');
  });
  it('says what gamma is where the payment is explained', async () => {
    for (const start of ['', 'production']) {
      expect(text(part(await page(start), 'account-form', 'open-file'))).toContain(
        'and the gamma becomes credit of your KubeTEE account: 1 gamma is $1. We add 5% to cover the slippage and fees of the transaction.',
      );
    }
  });
  it('names the way to an API key next to the new credit: an account that only ever paid here has none', async () => {
    const block = part(await page('production'), 'result-account', 'again');
    expect(text(block)).toContain('No API key yet? Open your account file on /start and make one.');
    expect(block).toContain('href="/start/#open-file"');
    expect(part(await page(), 'result-account', 'again')).not.toContain('API key');
  });
  it('says that an account file is needed when it does not, without a dead link', async () => {
    const html = await page();
    expect(html).not.toContain('/start');
    expect(text(part(html, 'account-form', 'open-file'))).toContain(
      'Without such a file you cannot pay here, and new accounts cannot be made on this site yet.',
    );
  });
  it('has one link on /start, and only when it is built', async () => {
    vi.stubEnv('PUBLIC_START_PAGE', 'production');
    const start = async (stake: string) => {
      vi.stubEnv('PUBLIC_STAKE_PAGE', stake);
      return (await AstroContainer.create()).renderToString(StartPage);
    };
    const open = await start('production');
    expect(open.match(/href="\/stake/g)).toHaveLength(1);
    expect(open).toContain('href="/stake/#pay"');
    expect(text(open)).toContain('Hold SN90? Pay with your staking rewards .');
    const closed = await start('');
    expect(closed).not.toContain('href="/stake');
    expect(text(closed)).not.toMatch(/stak|SN90/i);
  });
  it('promises nothing', async () => {
    expect(text(await page('production'))).not.toMatch(/\b(earn\w*|yields?|returns?|up to|APY|APR|per year|yearly|bonus)\b/i);
  });
});
