// @ts-check
import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';

// /start (pay with a wallet, get an API key) is part of the site only when this is set.
const startPage = {
  name: 'start-page',
  hooks: {
    /** @param {{ injectRoute: Function }} setup */
    'astro:config:setup': ({ injectRoute }) => {
      if (process.env.PUBLIC_START_PAGE) {
        injectRoute({ pattern: '/start', entrypoint: './src/start/Page.astro' });
      }
    },
  },
};

// /stake (stake SN90, pay with staking rewards, unstake) is part of the site only when this is set.
const stakePage = {
  name: 'stake-page',
  hooks: {
    /** @param {{ injectRoute: Function }} setup */
    'astro:config:setup': ({ injectRoute }) => {
      if (process.env.PUBLIC_STAKE_PAGE) {
        injectRoute({ pattern: '/stake', entrypoint: './src/stake/Page.astro' });
      }
    },
  },
};

// https://astro.build/config
export default defineConfig({
  site: 'https://kubetee.ai',
  // Astro 7 defaults to JSX whitespace rules, which drop the space between text and
  // inline elements written on separate lines. Keep the HTML-aware behaviour of Astro 5.
  compressHTML: true,
  integrations: [sitemap({ filter: (page) => !/\/(start|stake)\b/.test(page) }), startPage, stakePage],
});
