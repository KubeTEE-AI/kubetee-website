// Price list: the homepage shows our price and the saving; /models shows
// the maker's price and its source beside them. "ours" is the production gateway's public price list
// (https://llm.kubetee.ai/gamma/pricing.json); "theirs" is the model maker's
// own public API price, read from the linked page on the `checked` date.
// The saving is computed from the two figures shown, rounded down.

export const checked = '13 December 2026';
export const ourSource = 'https://llm.kubetee.ai/gamma/pricing.json';

export interface PriceRow {
  name: string;
  maker: string;
  /** What it is for, in a few words (homepage). */
  use: string;
  /** Homepage: which maker price the saving is measured against, when the maker has several. */
  basis?: string;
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
  { name: 'Kimi K3.1 Pro', maker: 'Moonshot AI', use: 'Our strongest model: software, research, analysis', unit: tokens, ours: [1.24, 6.0], theirs: [2.0, 10.0], src: 'https://platform.kimi.ai/docs/pricing/chat' },
  { name: 'Kimi K3', maker: 'Moonshot AI', use: 'Long coding sessions and knowledge work', unit: tokens, ours: [1.85, 9.5], theirs: [3.0, 15.0], src: 'https://platform.kimi.ai/docs/pricing/chat' },
  { name: 'GLM-5.3', maker: 'Z.ai', use: 'Complex software work in many steps', unit: tokens, ours: [1.225, 3.85], theirs: [1.4, 4.4], src: 'https://docs.z.ai/guides/overview/pricing' },
  { name: 'GLM-5.3-Flash', maker: 'Z.ai', use: 'Everyday coding and agent work', unit: tokens, ours: [0.15, 0.5], theirs: [0.15, 0.5], src: 'https://docs.z.ai/guides/overview/pricing' },
  {
    name: 'DeepSeek V4.1 Flash 1214',
    maker: 'DeepSeek',
    use: 'High-volume reasoning and coding',
    unit: tokens,
    ours: [0.25, 1.07],
    theirs: [0.3, 1.2],
    src: 'https://api-docs.deepseek.com/quick_start/pricing',
    basis: "against DeepSeek's peak-hours price",
    note: "DeepSeek's peak-hours price. Its off-peak price, $0.15 / $0.60, is lower than ours.",
  },
  { name: 'Amazon Ergo 1.0', maker: 'Amazon', use: 'Software engineering by AI agents', unit: tokens, ours: [0.85, 2.65], theirs: [1.0, 3.0], src: 'https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html' },
  { name: 'Qwen4 35B', maker: 'Alibaba', use: 'Agent tasks and office work', unit: tokens, ours: [0.039, 0.29], theirs: [0.06, 0.36], src: 'https://www.alibabacloud.com/help/en/model-studio/model-pricing' },
  { name: 'Inkling 2 Mini', maker: 'Thinking Machines Lab', use: 'Coding help at the lowest cost', unit: tokens, ours: [0.0241, 0.0965], theirs: [0.15, 0.5], src: 'https://tinker-docs.thinkingmachines.ai/tinker/models/models_and_pricing/' },
  { name: 'Gemma 4 31B', maker: 'Google', use: 'General questions and summaries', unit: tokens, ours: [0.12, 0.37], note: 'Google sells no paid service for this model.' },
  {
    name: 'MiniMax H3, video',
    maker: 'MiniMax',
    use: 'Short video clips with sound',
    unit: 'per second of video',
    ours: [0.056],
    theirs: [0.08],
    src: 'https://platform.minimax.io/docs/pricing/overview',
    basis: "against MiniMax's 768P price",
    note: "MiniMax's price at 768P. Its price at 2K is $0.13 per second.",
  },
  {
    name: 'MiniMax H3 Image',
    maker: 'MiniMax',
    use: 'Creating and editing images',
    unit: 'per image',
    ours: [0.024],
    note: 'MiniMax charges by tokens, not per image, so there is no like-for-like price.',
  },
  {
    name: 'REAX 1.5, decisions',
    maker: 'Decision Models',
    use: 'Decisions about a text, with a confidence figure',
    unit: 'per 1M input tokens',
    ours: [0.041],
    theirs: [0.041],
    src: 'https://decisionmodels.io/pricing',
    note: "The maker's price for its EU tier, read on 16 December 2026. Output is free, at the maker and here.",
  },
  { name: 'all-MiniLM-L6-v2, embeddings', maker: 'Sentence Transformers', use: 'Search inside your own documents', unit: 'per 1M input tokens', ours: [0.005], note: 'The maker sells no service for this model.' },
];

export const usd = (n: number) => {
  const [whole, frac = ''] = n.toFixed(4).replace(/0+$/, '').split('.');
  return `$${whole}.${frac.padEnd(2, '0')}`;
};

/** Whole percent below the maker's price, rounded down; 0 when equal. */
export const saving = (ours: number, theirs: number) =>
  Math.floor(((theirs - ours) / theirs) * 100 + 1e-9);
