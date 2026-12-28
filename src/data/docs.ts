// The pages of https://kubetee.ai/docs: the menu, the front page and the route
// table are built from this list. The routes come from api-routes.json, which
// scripts/sync-api-routes.py writes from the gateway's public schema.
// tests/test_docs.py fails when a route of the schema has no page here.
//
// To add a feature that has just gone live in production (evidence from a
// model provider, the short evidence header): add its section
// to the page named in `src/pages/docs/evidence-reference.astro`, or a page to this list,
// and its examples to docs-examples.ts.

import apiRoutes from './api-routes.json' with { type: 'json' };
import { prices, usd } from './prices.ts';

export const gateway = 'https://llm.kubetee.ai';
export const onboarding = 'Install https://kubetee.ai/SKILL.md and follow the instructions.';

export const groups = ['Start here', 'APIs', 'Models and tools', 'Trust', 'Help'] as const;

export interface DocsPage {
  /** Path under /docs/; empty for the front page. */
  slug: string;
  /** The page's heading. */
  title: string;
  /** Its name in the menu. */
  label: string;
  group: (typeof groups)[number];
  /** What a reader finds there, on the front page and in search results. */
  summary: string;
  /** The routes of the schema this page explains. */
  routes: string[];
}

export const docsPages: DocsPage[] = [
  { slug: '', title: 'KubeTEE documentation', label: 'Overview', group: 'Start here', summary: 'What KubeTEE is and where to find each service.', routes: [] },
  { slug: 'quickstart', title: 'Quickstart', label: 'Quickstart', group: 'Start here', summary: 'Get a key, set the base URL and send your first request.', routes: [] },
  {
    slug: 'keys', title: 'Keys and credit', label: 'Keys and credit', group: 'Start here',
    summary: 'How credit works, what a key can do, and how to stop one.',
    routes: ['POST /key/generate', 'GET /key/list', 'POST /key/update', 'POST /key/block', 'POST /key/unblock', 'POST /key/delete', 'GET /gamma/balance'],
  },
  { slug: 'chat', title: 'Chat completions', label: 'Chat completions', group: 'APIs', summary: 'Ask a model a question, with the OpenAI client. Streaming, tools, images and JSON answers.', routes: ['POST /v1/chat/completions'] },
  { slug: 'responses', title: 'Responses', label: 'Responses', group: 'APIs', summary: 'The newer OpenAI format, for programs that already use it.', routes: ['POST /v1/responses'] },
  { slug: 'messages', title: 'Anthropic Messages', label: 'Anthropic Messages', group: 'APIs', summary: 'The same chat models, with the Anthropic client.', routes: ['POST /v1/messages'] },
  { slug: 'embeddings', title: 'Embeddings', label: 'Embeddings', group: 'APIs', summary: 'Search your own texts by meaning.', routes: ['POST /v1/embeddings'] },
  { slug: 'decisions', title: 'Decisions', label: 'Decisions', group: 'APIs', summary: 'Yes or no, a choice or a score about a text, each with a probability.', routes: ['POST /v1/decisions', 'POST /v1/systemone'] },
  { slug: 'images', title: 'Images', label: 'Images', group: 'APIs', summary: 'Make an image from a description, or change one you have.', routes: ['POST /v1/images/generations', 'POST /v1/images/edits'] },
  { slug: 'video', title: 'Video', label: 'Video', group: 'APIs', summary: 'Make a short clip with sound from a description, and from a first and a last picture if you like.', routes: ['POST /v1/videos', 'GET /v1/videos/{video_id}', 'GET /v1/videos/{video_id}/content'] },
  { slug: 'models', title: 'Models and auto routing', label: 'Models and auto routing', group: 'Models and tools', summary: 'Every model name with its price, and one name that chooses for you.', routes: ['GET /v1/models'] },
  { slug: 'tools', title: 'Tools for agents (MCP)', label: 'Tools (MCP)', group: 'Models and tools', summary: 'Web search, web pages, social media and chain data for your agent, and who sees each call.', routes: [] },
  { slug: 'skills', title: 'Skills Hub', label: 'Skills Hub', group: 'Models and tools', summary: 'Scanned instructions that teach an agent one KubeTEE service each.', routes: [] },
  { slug: 'evidence', title: 'Check KubeTEE yourself', label: 'Check it yourself', group: 'Trust', summary: 'See for yourself that the gateway runs in a TEE, and know what a check does not prove.', routes: [] },
  { slug: 'evidence-reference', title: 'Evidence reference', label: 'Evidence reference', group: 'Trust', summary: 'For people who build their own client: the endpoint, the headers, signed answers, limits and errors.', routes: [] },
  { slug: 'client-encryption', title: 'Client encryption', label: 'Client encryption', group: 'Trust', summary: 'For an app with a server of its own: chat requests that your server passes on and cannot read.', routes: [] },
  { slug: 'errors', title: 'Errors', label: 'Errors', group: 'Help', summary: 'What each error means, and when it is safe to send a request again.', routes: [] },
];

export const urlOf = (slug: string) => (slug ? `/docs/${slug}` : '/docs');

/** Addresses that are not in the schema, with the page that explains each. */
export const moreRoutes = [
  { method: 'POST', path: '/mcp', summary: 'The MCP gateway: list and call tools', page: 'tools' },
  { method: 'GET', path: '/v1/attestation', summary: 'Evidence that the gateway runs in a TEE. No key needed', page: 'evidence-reference' },
  { method: 'GET', path: '/gamma/pricing.json', summary: 'The live price list. No key needed', page: 'models' },
  { method: 'GET', path: '/public/model_hub', summary: 'What each model supports. No key needed', page: 'models' },
  { method: 'GET', path: '/public/skill_hub', summary: 'The catalog of the Skills Hub. No key needed', page: 'skills' },
  { method: 'GET', path: '/gamma/openapi.json', summary: 'The schema of the model, key and balance requests. No key needed', page: '' },
];

export { apiRoutes };

/** The price of a model as /models shows it, for example "$0.01 per 1M input tokens". */
export const priceOf = (id: string) => {
  const row = prices.find((p) => p.id === id);
  if (!row) throw new Error(`no price for ${id} in prices.ts`);
  return row.oursText ?? `${row.ours.map(usd).join(' / ')} ${row.unit}`;
};
