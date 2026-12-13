// Homepage price list. "ours" is the production gateway's public price list
// (https://llm.kubetee.ai/gamma/pricing.json); "theirs" is the model maker's
// own public API price, read from the linked page on the `checked` date.
// The saving is computed from the two figures shown, rounded down.

export const checked = '13 December 2026';
export const ourSource = 'https://llm.kubetee.ai/gamma/pricing.json';

export interface PriceRow {
  name: string;
  maker: string;
  /** What the figures count. */
  unit: string;
  /** Our price: [input, output] per 1M tokens, or a single figure. */
  ours: number[];
  /** The maker's own price in the same unit, when one is published. */
  theirs?: number[];
  /** Where the maker's price was read. */
  src?: string;
  note?: string;
}

const tokens = 'per 1M tokens, input / output';

export const prices: PriceRow[] = [
  { name: 'Kimi K3.1 Pro', maker: 'Moonshot AI', unit: tokens, ours: [1.24, 6.0], theirs: [2.0, 10.0], src: 'https://platform.kimi.ai/docs/pricing/chat' },
  { name: 'Kimi K3', maker: 'Moonshot AI', unit: tokens, ours: [1.85, 9.5], theirs: [3.0, 15.0], src: 'https://platform.kimi.ai/docs/pricing/chat' },
  { name: 'GLM-5.3', maker: 'Z.ai', unit: tokens, ours: [1.225, 3.85], theirs: [1.4, 4.4], src: 'https://docs.z.ai/guides/overview/pricing' },
  { name: 'GLM-5.3-Flash', maker: 'Z.ai', unit: tokens, ours: [0.15, 0.5], theirs: [0.15, 0.5], src: 'https://docs.z.ai/guides/overview/pricing' },
  {
    name: 'DeepSeek V4.1 Flash',
    maker: 'DeepSeek',
    unit: tokens,
    ours: [0.25, 1.07],
    theirs: [0.3, 1.2],
    src: 'https://api-docs.deepseek.com/quick_start/pricing',
    note: "DeepSeek's peak-hours price. Its off-peak price, $0.15 / $0.60, is lower than ours.",
  },
  { name: 'Amazon Ergo 1.0', maker: 'Amazon', unit: tokens, ours: [0.85, 2.65], theirs: [1.0, 3.0], src: 'https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html' },
  { name: 'Qwen4 35B', maker: 'Alibaba', unit: tokens, ours: [0.039, 0.29], theirs: [0.06, 0.36], src: 'https://www.alibabacloud.com/help/en/model-studio/model-pricing' },
  { name: 'Inkling 2 Mini', maker: 'Thinking Machines Lab', unit: tokens, ours: [0.0241, 0.0965], theirs: [0.15, 0.5], src: 'https://tinker-docs.thinkingmachines.ai/tinker/models/models_and_pricing/' },
  { name: 'Gemma 4 31B', maker: 'Google', unit: tokens, ours: [0.12, 0.37], note: 'Google sells no paid service for this model.' },
  {
    name: 'MiniMax H3, video',
    maker: 'MiniMax',
    unit: 'per second of video',
    ours: [0.056],
    theirs: [0.08],
    src: 'https://platform.minimax.io/docs/pricing/overview',
    note: "MiniMax's price at 768P. Its price at 2K is $0.13 per second.",
  },
  {
    name: 'MiniMax H3 Image',
    maker: 'MiniMax',
    unit: 'per image',
    ours: [0.024],
    note: 'MiniMax charges by tokens, not per image, so there is no like-for-like price.',
  },
  {
    name: 'REAX 1.4, decisions',
    maker: 'Decision Models',
    unit: 'per 1M input tokens',
    ours: [0.1],
    note: 'The maker offers only a preview that is free for now, with no availability commitment.',
  },
  { name: 'all-MiniLM-L6-v2, embeddings', maker: 'Sentence Transformers', unit: 'per 1M input tokens', ours: [0.005], note: 'The maker sells no service for this model.' },
];

export const usd = (n: number) => {
  const [whole, frac = ''] = n.toFixed(4).replace(/0+$/, '').split('.');
  return `$${whole}.${frac.padEnd(2, '0')}`;
};

/** Whole percent below the maker's price, rounded down; 0 when equal. */
export const saving = (ours: number, theirs: number) =>
  Math.floor(((theirs - ours) / theirs) * 100 + 1e-9);
