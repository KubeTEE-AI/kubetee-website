// Price list: the homepage shows our price and the saving; /models shows
// the maker's price and its source beside them. "ours" is the production gateway's public price list
// (https://llm.kubetee.ai/gamma/pricing.json); "theirs" is the model maker's
// own public API price, read from the linked page on the `checked` date.
// The saving is computed from the two figures shown, rounded down.

export const checked = '29 December 2026';
export const ourSource = 'https://llm.kubetee.ai/gamma/pricing.json';

/** A gateway name ends in -tee when every backend behind it runs in a TEE. */
export const inTee = (id: string) => id.endsWith('-tee');

export interface PriceRow {
  /** The gateway's name for the model; it decides the TEE label. */
  id: string;
  name: string;
  maker: string;
  /** What it is for, in a few words (homepage). */
  use: string;
  /** Shown beside the name when the model cannot be called for now, or is being withdrawn. */
  status?: string;
  /** Homepage: which maker price the saving is measured against, when the maker has several. */
  basis?: string;
  /** What the figures count. */
  unit: string;
  /** Our price: [input, output] per 1M tokens, or a single figure. */
  ours: number[];
  /** In place of a figure, for a name that has no price of its own. */
  oursText?: string;
  /** The maker's own price in the same unit, when one is published. */
  theirs?: number[];
  /** Where the maker's price was read. */
  src?: string;
  note?: string;
}

const tokens = 'per 1M tokens, input / output';

export const prices: PriceRow[] = [
  {
    id: 'kubetee/auto-tee',
    name: 'Auto routing',
    maker: 'KubeTEE',
    use: 'Picks one of three TEE models for each prompt',
    unit: tokens,
    ours: [],
    oursText: 'Price of the model that answers',
    note: 'The model that answers is Qwen4 35B, DeepSeek V4.1 Flash 1214 or Kimi K3.1 Pro, at its price in this table.',
  },
  { id: 'moonshotai/kimi-k3.1-pro-tee', name: 'Kimi K3.1 Pro', maker: 'Moonshot AI', use: 'Our strongest model: software, research, analysis', unit: tokens, ours: [2.0, 10.0], theirs: [2.0, 10.0], src: 'https://platform.kimi.ai/docs/pricing/chat' },
  { id: 'z-ai/glm-5.4-tee', name: 'GLM-5.4', maker: 'Z.ai', use: 'Software work and research reports, text only', unit: tokens, ours: [1.4, 4.4], theirs: [1.4, 4.4], src: 'https://docs.z.ai/guides/overview/pricing', note: "Z.ai's price, read on 30 December 2026." },
  { id: 'z-ai/glm-5.3-tee', name: 'GLM-5.3', maker: 'Z.ai', use: 'Complex software work in many steps', unit: tokens, ours: [1.4, 4.4], theirs: [1.4, 4.4], src: 'https://docs.z.ai/guides/overview/pricing' },
  { id: 'z-ai/glm-5.3-flash-tee', name: 'GLM-5.3-Flash', maker: 'Z.ai', use: 'Everyday coding and agent work', unit: tokens, ours: [0.15, 0.5], theirs: [0.15, 0.5], src: 'https://docs.z.ai/guides/overview/pricing' },
  {
    id: 'deepseek/deepseek-v4.1-flash-1214-tee',
    name: 'DeepSeek V4.1 Flash 1214',
    maker: 'DeepSeek',
    use: 'High-volume reasoning and coding',
    unit: tokens,
    ours: [0.3, 1.2],
    theirs: [0.3, 1.2],
    src: 'https://api-docs.deepseek.com/quick_start/pricing',
    basis: "at DeepSeek's peak hours",
    note: "DeepSeek's peak-hours price. Its off-peak price, $0.15 / $0.60, is lower than ours.",
  },
  { id: 'amazon/ergo-1.0-tee', name: 'Amazon Ergo 1.0', status: 'Deprecated on 31 December 2026', maker: 'Amazon', use: 'Software engineering by AI agents', unit: tokens, ours: [0.85, 2.65], theirs: [1.0, 3.0], src: 'https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html' },
  {
    id: 'tencent/hy4.1-flash-tee',
    name: 'Hy4.1 Flash',
    maker: 'Tencent',
    use: 'Office documents, web pages and computer use',
    unit: tokens,
    ours: [0.15, 0.6],
    theirs: [0.035, 0.1405],
    src: 'https://openrouter.ai/tencent/hy4.1-flash',
    note: "Tencent's price on OpenRouter, read on 26 December 2026 and marked there as a 50% discount. It is lower than ours.",
  },
  { id: 'qwen/qwen4-35b-a3b-tee', name: 'Qwen4 35B', maker: 'Alibaba', use: 'Agent tasks and office work', unit: tokens, ours: [0.06, 0.36], theirs: [0.06, 0.36], src: 'https://www.alibabacloud.com/help/en/model-studio/model-pricing', note: "Alibaba's price in its international region." },
  { id: 'thinkingmachines/inkling-2-mini-tee', name: 'Inkling 2 Mini', maker: 'Thinking Machines Lab', use: 'Coding help at a very low cost', unit: tokens, ours: [0.06, 0.24], theirs: [0.15, 0.5], src: 'https://tinker-docs.thinkingmachines.ai/tinker/models/models_and_pricing/' },
  { id: 'google/gemma-4-31b-turbo-tee', name: 'Gemma 4 31B', maker: 'Google', use: 'General questions and summaries', unit: tokens, ours: [0.12, 0.37], note: 'Google sells no paid service for this model.' },
  { id: 'qwen/qwen-image-tee', name: 'Qwen Image', maker: 'Alibaba', use: 'Makes an image from a description', unit: 'per image', ours: [0.0119375], note: 'We read no maker price for this exact model.' },
  { id: 'qwen/qwen-image-edit-2511-tee', name: 'Qwen Image Edit 2511', maker: 'Alibaba', use: 'Edits one or more images', unit: 'per image', ours: [0.008875], note: 'We read no maker price for this exact model.' },
  {
    id: 'minimaxai/minimax-h3',
    name: 'MiniMax H3, video',
    maker: 'MiniMax',
    use: 'Short video clips with sound',
    unit: 'per second of video',
    ours: [0.072],
    theirs: [0.08],
    src: 'https://platform.minimax.io/docs/pricing/overview',
    basis: "against MiniMax's 768P price",
    note: "Not in a TEE: an outside provider runs this model. MiniMax's price at 768P; its price at 2K is $0.13 per second.",
  },
  {
    id: 'jaredpalmer/kev-4b-tee',
    name: 'Kev-4B, decisions',
    maker: 'Jared Palmer',
    use: 'Decisions about a text, with a confidence figure',
    unit: 'per 1M input tokens',
    ours: [0.042],
    note: 'The maker sells no service for this model. Output is free.',
  },
  {
    id: 'decisionmodels/reax-1.5-tee',
    name: 'REAX 1.5, decisions',
    status: 'Temporarily unavailable',
    maker: 'Decision Models',
    use: 'Decisions about a text, with a confidence figure',
    unit: 'per 1M input tokens',
    ours: [0.041],
    theirs: [0.041],
    src: 'https://decisionmodels.io/pricing',
    note: "The maker's price for a text request, read on 28 December 2026. Output is free, at the maker and here.",
  },
  { id: 'qwen/qwen3-embedding-8b-tee', name: 'Qwen3 Embedding 8B, embeddings', maker: 'Alibaba', use: 'Search in many languages, in code and in long texts', unit: 'per 1M input tokens', ours: [0.01], note: 'We read no maker price for this exact model.' },
];

export const usd = (n: number) => {
  const [whole, frac = ''] = n.toFixed(7).replace(/0+$/, '').split('.');
  return `$${whole}.${frac.padEnd(2, '0')}`;
};

/** Whole percent below the maker's price, rounded down; 0 when equal. */
export const saving = (ours: number, theirs: number) =>
  Math.floor(((theirs - ours) / theirs) * 100 + 1e-9);

/**
 * Our price per 1M input tokens that the model has just read in an earlier request (cache_read_input_token_cost of
 * the public price list). A model without a figure here has no such price.
 */
export const cachedInput: Record<string, number> = {
  'moonshotai/kimi-k3.1-pro-tee': 0.2,
  'z-ai/glm-5.4-tee': 0.26,
  'z-ai/glm-5.3-tee': 0.26,
  'z-ai/glm-5.3-flash-tee': 0.03,
  'deepseek/deepseek-v4.1-flash-1214-tee': 0.006,
  'amazon/ergo-1.0-tee': 0.032725,
  'tencent/hy4.1-flash-tee': 0.015,
  'qwen/qwen4-35b-a3b-tee': 0.003,
  'thinkingmachines/inkling-2-mini-tee': 0.02838,
  'google/gemma-4-31b-turbo-tee': 0.0708,
};
