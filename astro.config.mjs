// @ts-check
import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';

// https://astro.build/config
export default defineConfig({
  site: 'https://kubetee.ai',
  // Astro 7 defaults to JSX whitespace rules, which drop the space between text and
  // inline elements written on separate lines. Keep the HTML-aware behaviour of Astro 5.
  compressHTML: true,
  integrations: [sitemap()],
});
