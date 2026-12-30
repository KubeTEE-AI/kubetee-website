// Content of /services. Every figure here was read from the linked public
// page on the `checked` date; the pull request that changes a figure lists
// its source. Do not add per-model limits, prices or internal test results.

export const checked = '28 December 2026';

/** The day on which every figure of the leaderboard tables was read. */
export const boardsChecked = '30 December 2026';

export interface Result {
  value: string;
  label: string;
  /** Who published the figure, when it is not the model's maker. */
  by?: string;
  /** Where the figure is published; absent for a figure we measured ourselves. */
  src?: string;
}

/** The independent leaderboards used for the like-for-like rows. */
export const boards = {
  aa: {
    name: 'Artificial Analysis Intelligence Index',
    short: 'Intelligence Index',
    what: 'one overall score from a set of independent tests; higher is better',
    src: 'https://artificialanalysis.ai/leaderboards/models',
  },
  tb: {
    name: 'Terminal-Bench 4.1',
    short: 'Terminal-Bench 4.1',
    what: 'share of real software tasks completed in a computer terminal',
    src: 'https://www.tbench.ai/?version=4.1',
  },
  vals: {
    name: 'Vals Index',
    short: 'Vals Index',
    what: 'share of business tasks (finance, law, coding) done correctly',
    src: 'https://www.vals.ai/benchmarks/vals_index',
  },
  lb: {
    name: 'LiveBench',
    short: 'LiveBench',
    what: 'overall score on long, practical tasks such as reports, bug fixes and apps, out of 100',
    src: 'https://livebench.ai/',
  },
  cost: {
    name: 'LiveBench, cost per solved task',
    short: 'LiveBench, cost per solved task',
    what: 'the cost of the LiveBench test for each task solved, in US dollars; lower is better. LiveBench works it out, and it is not our price',
    src: 'https://livebench.ai/',
  },
} as const;

type BoardKey = keyof typeof boards;
type Scores = Partial<Record<BoardKey, string>>;

/** Current models of the three vendors, as each leaderboard printed them. */
const rivals = {
  sonnet: { name: 'Claude Sonnet 5.6', aa: '59', tb: '69.4%', vals: '68.28%', lb: '82.8', cost: '$3.17' },
  opus: { name: 'Claude Opus 5.6', aa: '65', tb: '70.3%', vals: '70.03%', lb: '87.4', cost: '$5.75' },
  terra: { name: 'GPT-6.1 Terra', aa: '47', tb: '53.3%', vals: '59.84%', lb: '76.9', cost: '$0.71' },
  luna: { name: 'GPT-6 Luna', aa: '24', tb: '15.2%', lb: '58.3', cost: '$0.14' },
  grok: { name: 'Grok 4.7', aa: '34', tb: '38.8%', lb: '64.2', cost: '$4.77' },
} satisfies Record<string, Scores & { name: string }>;

type Rival = (typeof rivals)[keyof typeof rivals];

export interface Compare {
  /** This model, then the models it is compared with. */
  heads: string[];
  rows: { board: { short: string }; values: (string | undefined)[] }[];
}

/** Claude 5.6 stands in every table; `closest` is the nearest model of OpenAI and of xAI. */
function compare(name: string, ours: Scores, closest: [Rival, Rival]): Compare {
  const picks: Rival[] = [rivals.sonnet, rivals.opus, ...closest];
  const keys = (Object.keys(boards) as BoardKey[]).filter((k) => ours[k]);
  return {
    heads: [name, ...picks.map((p) => p.name)],
    rows: keys.map((k) => ({
      board: boards[k],
      values: [ours[k], ...picks.map((p) => (p as Scores)[k])],
    })),
  };
}

export interface Model {
  id: string;
  name: string;
  maker: string;
  kind: 'Chat' | 'Auto routing' | 'Image' | 'Video' | 'Decisions' | 'Embeddings';
  /** What kind of model it is, when that needs saying. */
  about?: string;
  /** Shown at the top of the card when the model cannot be called for now, or is being withdrawn. */
  notice?: string;
  /** Where the model comes from. */
  links?: { label: string; href: string }[];
  goodFor: string;
  results: Result[];
  /** Shown under the results, or in their place when there are none. */
  resultsNote?: string;
  compare?: Compare;
  /** Heading of the comparison, when it is not with Claude 5.6, OpenAI and xAI. */
  compareHeading?: string;
  /** Plain sentences on the closest products, with or without a table. */
  versus: string;
}

/** LMArena's own copy of its leaderboards: rank, score and date of each model. */
const arena = 'https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset';

const large: [Rival, Rival] = [rivals.terra, rivals.grok];
const small: [Rival, Rival] = [rivals.luna, rivals.grok];

export const models: Model[] = [
  {
    id: 'kubetee/auto-tee',
    name: 'Auto routing',
    maker: 'KubeTEE',
    kind: 'Auto routing',
    about:
      'One model name that picks the model for you. Each prompt is classified inside our gateway, in a TEE, and goes to the TEE model that fits it.',
    goodFor:
      'starting out, and any time you do not want to choose a model yourself: you use one name for every request. It works with images as input, streaming and tool calls.',
    results: [],
    resultsNote:
      'None of its own: it is not a model. The results of each model it can choose are on that model\'s card.',
    compareHeading: 'The models it can choose',
    versus:
      'The current set, by tier: Qwen4 35B (SIMPLE), DeepSeek V4.1 Flash 1214 (MEDIUM) and Kimi K3.1 Pro (COMPLEX and REASONING). You pay the price of the model that answers. The response header x-litellm-complexity-router-tier names the tier that was chosen.',
  },
  {
    id: 'moonshotai/kimi-k3.1-pro-tee',
    name: 'Kimi K3.1 Pro',
    maker: 'Moonshot AI',
    kind: 'Chat',
    goodFor:
      'the most demanding work: writing and fixing software, long research tasks, financial analysis, and reading images and charts. Our strongest model.',
    results: [
      { value: '65.7', label: 'Terminal-Bench 4.0: software tasks done in a computer terminal', src: 'https://huggingface.co/moonshotai/Kimi-K3.1-Pro' },
      { value: '94.2', label: 'GPQA Diamond: graduate-level science questions', src: 'https://huggingface.co/moonshotai/Kimi-K3.1-Pro' },
      { value: '79.6', label: 'OSWorld V2.1: operating a computer like a person would', src: 'https://huggingface.co/moonshotai/Kimi-K3.1-Pro' },
      { value: '84.1', label: 'MMMU-Pro: understanding images and charts', src: 'https://huggingface.co/moonshotai/Kimi-K3.1-Pro' },
    ],
    compare: compare(
      'Kimi K3.1 Pro',
      { aa: '43', tb: '59.7%', vals: '61.15%', lb: '66.3', cost: '$1.13' },
      large,
    ),
    versus:
      'Below Claude Sonnet 5.6 and Claude Opus 5.6 on all four boards, and closest to them on the Vals Index. In LiveBench, a solved task cost about a third of what it cost with Claude Sonnet 5.6. Above GPT-6.1 Terra on Terminal-Bench 4.1 and the Vals Index, and below it on the other two. Above Grok 4.7 on every board that lists both.',
  },
  {
    id: 'z-ai/glm-5.4-tee',
    name: 'GLM-5.4',
    maker: 'Z.ai',
    kind: 'Chat',
    links: [{ label: 'Model card', href: 'https://huggingface.co/zai-org/GLM-5.4' }],
    goodFor:
      'software work, and research that ends in a written report. Here it works with text only.',
    results: [
      { value: '86.0', label: 'LiveBench, research tasks, out of 100', by: 'measured by LiveBench', src: 'https://livebench.ai/' },
      { value: '60.4', label: 'LiveBench, coding tasks, out of 100', by: 'measured by LiveBench', src: 'https://livebench.ai/' },
      { value: '57.6%', label: 'AutomationBench-AA v1.5: work across several business applications', by: 'measured by Artificial Analysis', src: 'https://artificialanalysis.ai/models/glm-5-4' },
    ],
    resultsNote:
      'The figures on this card were read on 30 December 2026. The leaderboards list them for GLM-5.4, not for the version that runs here: a compressed, mostly 4-bit version made by Canada Quant Labs. Our service takes text only; the original also reads images and video.',
    compare: compare(
      'GLM-5.4',
      { aa: '37', tb: '44.2%', vals: '56.09%', lb: '66.1', cost: '$1.89' },
      large,
    ),
    versus:
      'In the research tasks of LiveBench it is close to Claude Sonnet 5.6 (86.0 against 86.3), and Claude Opus 5.6 has 93.4. Overall it is below both, on all four boards. Above Grok 4.7 on the Intelligence Index, Terminal-Bench 4.1 and LiveBench, and below GPT-6.1 Terra on all four. Among our models, Kimi K3.1 Pro and DeepSeek V4.1 Flash 1214 score higher on all four boards; GLM-5.4 is ahead of both in the research tasks of LiveBench.',
  },
  {
    id: 'z-ai/glm-5.3-tee',
    name: 'GLM-5.3',
    maker: 'Z.ai',
    kind: 'Chat',
    goodFor:
      'complex software work and long tasks that take many steps. It works with text only.',
    results: [
      { value: '88.2', label: 'Terminal Bench 2.1: software tasks done in a computer terminal', src: 'https://z.ai/blog/glm-5.3' },
      { value: '66.9', label: 'DeepSWE v1.1: fixing real software problems', src: 'https://z.ai/blog/glm-5.3' },
      { value: '84.5', label: 'CyberGym: finding security flaws in software', src: 'https://z.ai/blog/glm-5.3' },
      { value: '62.5', label: "Humanity's Last Exam, with tools: very hard expert questions", src: 'https://z.ai/blog/glm-5.3' },
    ],
    compare: compare('GLM-5.3', { tb: '41.2%' }, large),
    versus:
      'Well below Claude Sonnet 5.6 and Claude Opus 5.6 on Terminal-Bench 4.1. A little above Grok 4.7 there, and below GPT-6.1 Terra. The newer GLM-5.4 scores a little higher (44.2%). The Intelligence Index shows no score for it, so the closest models from OpenAI and xAI were chosen from Terminal-Bench 4.1. The Vals Index ranking and LiveBench do not list it.',
  },
  {
    id: 'z-ai/glm-5.3-flash-tee',
    name: 'GLM-5.3-Flash',
    maker: 'Z.ai',
    kind: 'Chat',
    goodFor:
      'everyday coding and agent work at a lower cost, with images as input. A lighter, faster companion to GLM-5.3.',
    results: [
      { value: '84.3', label: 'Terminal Bench 2.1: software tasks done in a computer terminal', src: 'https://z.ai/blog/glm-5.3-flash' },
      { value: '63.4', label: 'DeepSWE v1.1: fixing real software problems', src: 'https://z.ai/blog/glm-5.3-flash' },
      { value: '78.4', label: 'Toolathlon Verified: using many tools to finish a task', src: 'https://z.ai/blog/glm-5.3-flash' },
      { value: '59.1', label: 'OSWorld 2.0: operating a computer like a person would', src: 'https://z.ai/blog/glm-5.3-flash' },
    ],
    compare: compare('GLM-5.3-Flash', { aa: '26', tb: '37.0%', vals: '49.57%', lb: '59.4', cost: '$0.19' }, small),
    versus: 'A smaller model, well below Claude Sonnet 5.6 and Claude Opus 5.6 on all four boards. In LiveBench, a solved task cost $0.19, against $3.17 with Claude Sonnet 5.6. A little above GPT-6 Luna on the Intelligence Index and LiveBench, and well above it on Terminal-Bench 4.1. Below Grok 4.7 on every board that lists both.',
  },
  {
    id: 'deepseek/deepseek-v4.1-flash-1214-tee',
    name: 'DeepSeek V4.1 Flash 1214',
    maker: 'DeepSeek',
    kind: 'Chat',
    goodFor:
      'reasoning, coding and agent tasks at a low cost, with images as input. A good default for high-volume work.',
    results: [
      { value: '61.1', label: 'Terminal-Bench 4.1: software tasks done in a computer terminal', src: 'https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214' },
      { value: '83.3', label: 'OSWorld V2.1, offline subset of 82 tasks: operating a computer like a person would', src: 'https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214' },
      { value: '65.7', label: 'THU-ResearchMath: 65 research-level mathematics problems, a private benchmark from Tsinghua University', src: 'https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214' },
    ],
    resultsNote: 'DeepSeek ran the coding-agent tests with the Claude Code harness.',
    compare: compare('DeepSeek V4.1 Flash 1214', { aa: '40', tb: '57.0%', vals: '61.46%', lb: '70.2', cost: '$0.16' }, large),
    versus:
      'Below Claude Sonnet 5.6 and Claude Opus 5.6 on all four boards, at a much lower cost: in LiveBench, a solved task cost $0.16, against $3.17 with Claude Sonnet 5.6. Above Grok 4.7 on every board that lists both. Above GPT-6.1 Terra on Terminal-Bench 4.1 and the Vals Index, and below it on the Intelligence Index and LiveBench.',
  },
  {
    id: 'amazon/ergo-1.0-tee',
    name: 'Amazon Ergo 1.0',
    maker: 'Amazon',
    kind: 'Chat',
    notice:
      'Deprecated on 31 December 2026. It answers until that date and can be withdrawn after it without further notice. For software work by AI agents, use DeepSeek V4.1 Flash 1214 or Kimi K3.1 Pro.',
    goodFor:
      'software engineering by AI agents and long professional tasks. It works with text only.',
    results: [
      { value: '74.2', label: 'DeepSWE: fixing real software problems', src: 'https://www.aboutamazon.com/amazon-ergo' },
      { value: '46.2', label: 'Terminal-Bench 4.0: software tasks done in a computer terminal', src: 'https://www.aboutamazon.com/amazon-ergo' },
      { value: '86.2', label: 'GDPval-AA 1.0: everyday professional work', src: 'https://www.aboutamazon.com/amazon-ergo' },
    ],
    compare: compare('Amazon Ergo 1.0', { aa: '35', tb: '33.9%', vals: '56.59%', lb: '60.5', cost: '$0.74' }, small),
    versus:
      'Below Claude Sonnet 5.6 and Claude Opus 5.6 on all four boards. Level with Grok 4.7 on the Intelligence Index, a little below it on Terminal-Bench 4.1 and LiveBench, and ahead of GPT-6 Luna. The Vals Index also lists a newer entry, Ergo 1.0 (12/11/26), at 57.48%.',
  },
  {
    id: 'tencent/hy4.1-flash-tee',
    name: 'Hy4.1 Flash',
    maker: 'Tencent',
    kind: 'Chat',
    links: [
      { label: 'Model card', href: 'https://huggingface.co/tencent/Hy4.1-flash' },
      { label: 'Source code', href: 'https://github.com/Tencent-Hunyuan/Hy4.1-flash' },
    ],
    goodFor:
      'office work with documents, slides and spreadsheets, building web pages, and operating a computer, with images as input.',
    results: [
      { value: '74.9%', label: 'OSWorld 2.1: operating a computer like a person would', by: "the maker's own test", src: 'https://huggingface.co/tencent/Hy4.1-flash' },
    ],
    resultsNote:
      "This is the maker's own figure, read on 26 December 2026. We have not measured this model ourselves. Here it runs in the maker's compressed INT4 version.",
    versus:
      'The Intelligence Index, Terminal-Bench 4.1 and the Vals Index did not list this model on 26 December 2026, so we show no table.',
  },
  {
    id: 'qwen/qwen4-35b-a3b-tee',
    name: 'Qwen4 35B',
    maker: 'Alibaba',
    kind: 'Chat',
    goodFor:
      'agent tasks and office work at a very low cost. It reads text, images and video.',
    results: [
      { value: '76%', label: 'MMMU-Pro: understanding images and charts', by: 'measured by Artificial Analysis', src: 'https://artificialanalysis.ai/models/qwen4-35b-a3b' },
      { value: '21.7%', label: 'Terminal-Bench 4.1: software tasks done in a computer terminal', by: 'measured by Artificial Analysis', src: 'https://artificialanalysis.ai/models/qwen4-35b-a3b' },
    ],
    resultsNote:
      'Alibaba publishes its own results for this model only as a picture, so we quote independent measurements instead.',
    compare: compare('Qwen4 35B', { aa: '24', lb: '57.4', cost: '$0.06' }, small),
    versus:
      'A small model, far below Claude Sonnet 5.6 and Claude Opus 5.6. In LiveBench, a solved task cost $0.06, against $3.17 with Claude Sonnet 5.6. Close to GPT-6 Luna, and below Grok 4.7. Terminal-Bench and the Vals Index do not list it.',
  },
  {
    id: 'thinkingmachines/inkling-2-mini-tee',
    name: 'Inkling 2 Mini',
    maker: 'Thinking Machines Lab',
    kind: 'Chat',
    goodFor:
      'coding help and agents that use tools, at a very low cost. It reads text and images.',
    results: [
      { value: '79.2%', label: 'SWE-bench Verified, bash only: fixing real software problems', src: 'https://thinkingmachines.ai/model-card/inkling-2-mini/' },
      { value: '71.6%', label: 'Terminal-Bench 2.1: software tasks done in a computer terminal', src: 'https://thinkingmachines.ai/model-card/inkling-2-mini/' },
      { value: '86.6%', label: 'GPQA Diamond: graduate-level science questions', src: 'https://thinkingmachines.ai/model-card/inkling-2-mini/' },
      { value: '74.9%', label: 'MMMU Pro: understanding images and charts', src: 'https://thinkingmachines.ai/model-card/inkling-2-mini/' },
    ],
    compare: compare('Inkling 2 Mini', { aa: '19', vals: '44.10%', lb: '52.9', cost: '$0.17' }, small),
    versus:
      'A small model, far below Claude Sonnet 5.6 and Claude Opus 5.6, and below GPT-6 Luna and Grok 4.7 on the boards that list them. Terminal-Bench 4.1 does not list it.',
  },
  {
    id: 'google/gemma-4-31b-turbo-tee',
    name: 'Gemma 4 31B',
    maker: 'Google',
    kind: 'Chat',
    goodFor:
      'general questions, summaries and simple agent tasks, with images as input. A compact open model from Google, served in a faster "turbo" setup.',
    results: [
      { value: '85.2%', label: 'MMLU Pro: broad general knowledge', src: 'https://gemma.ai/models/gemma-4/model-card/' },
      { value: '84.3%', label: 'GPQA Diamond: graduate-level science questions', src: 'https://gemma.ai/models/gemma-4/model-card/' },
      { value: '89.2%', label: 'AIME 2026, no tools: competition mathematics', src: 'https://gemma.ai/models/gemma-4/model-card/' },
      { value: '76.9%', label: 'MMMU Pro: understanding images and charts', src: 'https://gemma.ai/models/gemma-4/model-card/' },
    ],
    resultsNote:
      "These are Google's results for Gemma 4 31B. No separate results are published for the faster setup we serve.",
    versus:
      'An older, compact model. None of the four leaderboards shows a score for it now, so we show no table. Choose it for simple tasks at a low cost.',
  },
  {
    id: 'qwen/qwen-image-tee',
    name: 'Qwen Image',
    maker: 'Alibaba',
    kind: 'Image',
    about:
      'Makes an image from a description. It is Qwen-Image-2512, an open model published under the Apache-2.0 licence.',
    links: [{ label: 'Model card', href: 'https://huggingface.co/Qwen/Qwen-Image-2512' }],
    goodFor:
      'pictures of people and nature, and images with text in them, in English or Chinese. The maker names these as the improvements of this version.',
    results: [
      { value: '#52 of 90', label: 'LMArena text-to-image: people compare images without knowing the model. Score 1,124', by: 'LMArena, 16 December 2026', src: arena },
    ],
    compareHeading: 'Next to other image models',
    versus:
      'On the same LMArena board, OpenAI GPT-Image-2.5 Sunburst is #1 (1,428), xAI Grok Imagine Image 2.0 is #10 (1,318) and OpenAI GPT-Image-1 is #56 (1,115).',
  },
  {
    id: 'qwen/qwen-image-edit-2511-tee',
    name: 'Qwen Image Edit 2511',
    maker: 'Alibaba',
    kind: 'Image',
    about:
      'Changes an image that you send, as your text says. An open model, published under the Apache-2.0 licence.',
    links: [{ label: 'Model card', href: 'https://huggingface.co/Qwen/Qwen-Image-Edit-2511' }],
    goodFor:
      'changing a picture while the people in it stay recognisable, putting people from two pictures into one, and product design. The maker names these as the strengths of this version.',
    results: [
      { value: '#47 of 67', label: 'LMArena image editing: people compare images without knowing the model. Score 1,233', by: 'LMArena, 16 December 2026', src: arena },
    ],
    compareHeading: 'Next to other image models',
    versus:
      'On the same LMArena board, OpenAI GPT-Image-2.5 Sunburst is #1 (1,518), xAI Grok Imagine Image 2.0 is #9 (1,438) and OpenAI GPT-Image-1 is #63 (1,139).',
  },
  {
    id: 'minimaxai/minimax-h3',
    name: 'MiniMax H3',
    maker: 'MiniMax',
    kind: 'Video',
    about:
      'Not in a TEE. An outside provider runs this model on MiniMax\'s own service, outside confidential computing, so your description and reference images leave our TEE. Use it for material you could publish.',
    goodFor:
      'short video clips with sound, made from a written description or from your own reference images. Marketing drafts, product visuals, training material.',
    results: [
      { value: '#4 of 53', label: 'LMArena image-to-video: people compare clips without knowing the model. Score 1,498', by: 'LMArena, 22 December 2026', src: arena },
      { value: '#14 of 53', label: 'LMArena text-to-video. Score 1,453', by: 'LMArena, 22 December 2026', src: arena },
    ],
    resultsNote: 'MiniMax publishes no benchmark figures of its own for H3.',
    versus:
      'On the same LMArena boards, xAI Grok Imagine Video 1.5 is #7 for text-to-video (1,487) and #14 for image-to-video (1,451). OpenAI Sora 2 Pro is #16 for text-to-video (1,367); OpenAI closed its Sora service to developers in September 2026. Anthropic has no video model.',
  },
  {
    id: 'jaredpalmer/kev-4b-tee',
    name: 'Kev-4B',
    maker: 'Jared Palmer',
    kind: 'Decisions',
    about:
      'A decision model, not a chat model. You give it a text and a set of closed questions, and it returns a probability for each possible answer instead of writing a reply. A small open model, built on Qwen3.5-4B and published under the Apache-2.0 licence.',
    links: [
      { label: 'Model card', href: 'https://huggingface.co/jaredpalmer/kev-4b' },
      { label: 'Source code', href: 'https://github.com/jaredpalmer/kev' },
    ],
    goodFor:
      'sorting, routing and checking short documents in English, each answer with a confidence figure: sending a request to the right team, approving or escalating a case, checking a text against a rule. It gives a decision, not a written reply.',
    results: [
      { value: '0.838', label: 'Accuracy on 656 questions from sources it was never trained on (transfer-v4 test)', by: "the maker's own test", src: 'https://huggingface.co/jaredpalmer/kev-4b' },
      { value: '0.690', label: 'Accuracy on 3,089 questions from 14 public datasets it was never trained on (breadth-v1 test)', by: "the maker's own test", src: 'https://huggingface.co/jaredpalmer/kev-4b' },
    ],
    resultsNote:
      "These are the maker's own results for jaredpalmer/kev-4b. We have not measured this model ourselves. Here it runs in a TEE (Intel TDX). The maker validated it on texts of up to about 8,000 tokens.",
    compareHeading: 'Next to other decision models',
    versus:
      "A much smaller model than REAX 1.5. On the 14 public datasets above, the maker reports 0.690 for Kev-4B against 0.757 for Jev, TypeSafe's hosted decision model. There is no like-for-like public comparison with the chat models of Anthropic, OpenAI and xAI: they are a different kind of model. Try it on your own questions before you rely on it.",
  },
  {
    id: 'decisionmodels/reax-1.5-tee',
    name: 'REAX 1.5',
    maker: 'Decision Models',
    kind: 'Decisions',
    notice:
      'Temporarily unavailable. A request to this name is refused and not charged. Until it is back, use Kev-4B for decisions.',
    about:
      'A decision model, not a chat model. You give it a text and a closed question, and it returns a probability for each possible answer instead of writing a reply. It comes from REAX, an open network on Bittensor subnet 92 where participants compete to train decision models.',
    links: [
      { label: 'REAX, Bittensor subnet 92', href: 'https://reax.co/' },
      { label: 'Model card', href: 'https://huggingface.co/decisionmodels/REAX-1.5' },
    ],
    goodFor:
      'many small, well-defined decisions about a text, each with a confidence figure: sending a request to the right team, approving or escalating a case, sorting documents into classes, scoring a text against a rule. It gives a decision, not a written reply.',
    results: [
      { value: '75.30', label: 'Decision Index, public test suite 0.3, all 140,178 scored requests, run on the weights and hardware named below', by: 'measured by KubeTEE, 16 December 2026' },
      { value: '75.48', label: "Decision Index, public test suite 0.3, the maker's own run of the same 140,178 requests", src: 'https://huggingface.co/decisionmodels/REAX-1.5' },
    ],
    resultsNote:
      "What we measured on 16 December 2026: decisionmodels/REAX-1.5 at weight revision 300387ea0b8ce52bbe45ca17996c1cf6034c58f3, on one NVIDIA B200 GPU, in a TEE (Intel TDX). The maker's own run used other hardware. Both scores come from the public tests only. They are not a Decision Index board score: the board ranks models by its Full score, which includes tests it keeps private. Scores run from 0 (random guessing) to 100 (perfect).",
    compareHeading: 'Next to other decision models',
    versus:
      "We show no table: the Decision Index board publishes scores from a newer version of its tests, including private ones, so they are not like-for-like with the scores above. There is no like-for-like public comparison with the chat models of Anthropic, OpenAI and xAI either: they are a different kind of model, and none of them is ranked on the Decision Index.",
  },
  {
    id: 'qwen/qwen3-embedding-8b-tee',
    name: 'Qwen3 Embedding 8B',
    maker: 'Alibaba',
    kind: 'Embeddings',
    about:
      'An embedding model, not a chat model. It turns a text into a list of numbers, so that a computer can find texts with a similar meaning. A large open model from the Qwen family, built for more than 100 languages and for code.',
    links: [
      { label: 'Model card', href: 'https://huggingface.co/Qwen/Qwen3-Embedding-8B' },
      { label: 'Source code', href: 'https://github.com/QwenLM/Qwen3-Embedding' },
    ],
    goodFor:
      'search inside your own documents when quality matters: many languages, code and long texts. Each text comes back as a list of 4,096 numbers. You can ask for a shorter list (vector) with the dimensions parameter.',
    results: [
      { value: '70.58', label: 'MTEB multilingual, mean over all tasks; first on that leaderboard on 5 June 2025', by: "the maker's own figure", src: 'https://huggingface.co/Qwen/Qwen3-Embedding-8B' },
      { value: '75.22', label: 'MTEB English v2, mean over all tasks', by: "the maker's own figure", src: 'https://huggingface.co/Qwen/Qwen3-Embedding-8B' },
    ],
    resultsNote:
      "These are the maker's figures from June 2025, and the leaderboard has moved since. We have not measured this model ourselves. The maker gives a context length of 32k tokens.",
    compareHeading: 'Next to other embedding models',
    versus:
      "In the maker's table, on MTEB multilingual, it scores 70.58 against 68.37 for Google's gemini-embedding-exp-03-07 and 58.93 for OpenAI's text-embedding-3-large (leaderboard scores of May 2025). Anthropic does not offer an embedding model, and xAI lists none.",
  },
];

export const rivalNote =
  'Every chat model with a table stands next to Claude Sonnet 5.6 and Claude Opus 5.6 from Anthropic, so each card shows the distance to two of the strongest current models. Next to them we show the current models from OpenAI and xAI whose Artificial Analysis Intelligence Index score is nearest to ours, or whose Terminal-Bench 4.1 score is when the Index shows none. xAI offers one current text model, Grok 4.7. A dash means the ranking of that leaderboard does not list the model.';

export const mcpServices = [
  {
    name: 'Firecrawl',
    by: 'run by KubeTEE',
    tools: 5,
    does: 'Reads web pages for your agent. It can read one page, follow a whole website, or list the pages a site has, and hands the content back as clean text.',
    useFor: 'market and competitor research, reading supplier or regulator pages, keeping an internal knowledge base up to date.',
    inside: true,
    confidentiality:
      'We run Firecrawl ourselves, inside our confidential computing environment. To do its job it contacts the public websites and search engines you ask about, so they see the address or the search words, as they would from any browser.',
    link: 'https://www.firecrawl.dev/',
  },
  {
    name: 'Desearch',
    by: 'outside service (Bittensor subnet 22)',
    tools: 16,
    does: 'Searches the web, and reads public posts, profiles and comments on X, Reddit, YouTube, TikTok, Instagram, Facebook and Threads. A web search gives the title, the link and the best matching passage of each page.',
    useFor: 'finding current information on the web, and following what is said about your brand, your market or a public topic on social media.',
    inside: false,
    confidentiality:
      'Desearch is an outside service. Your search is sent to it and is not a confidential path. Use it for public topics only, and keep confidential content out of the search.',
    link: 'https://desearch.ai/',
  },
  {
    name: 'Taostats',
    by: 'outside service',
    tools: 19,
    does: 'Gives live figures from the Bittensor network: subnets, validators, wallets, staking and prices.',
    useFor: 'reports and checks for teams that hold, stake or build on Bittensor.',
    inside: false,
    confidentiality:
      'Taostats is an outside service. The question your agent asks, for example a wallet address or a subnet number, is sent to it.',
    link: 'https://taostats.io/',
  },
  {
    name: 'DeepWiki',
    by: 'outside service',
    tools: 3,
    does: 'Explains public software projects on GitHub: it reads their documentation and answers questions about how they work.',
    useFor: 'helping engineering teams evaluate or adopt open-source software faster.',
    inside: false,
    confidentiality:
      'DeepWiki is an outside service that covers public projects only. The project name and the question are sent to it.',
    link: 'https://deepwiki.com/',
  },
  {
    name: 'Hugging Face',
    by: 'outside service',
    tools: 3,
    does: 'Searches the Hugging Face Hub, the largest public library of AI models, datasets and demo apps, and reads their details.',
    useFor: 'finding and comparing public AI models and datasets for a project.',
    inside: false,
    confidentiality:
      'Hugging Face is an outside service. The search words are sent to it. Only public information is read.',
    link: 'https://huggingface.co/',
  },
];

export const scanner = {
  name: 'NVIDIA SkillSpector',
  link: 'https://github.com/NVIDIA/SkillSpector',
  what: "NVIDIA's open-source security scanner for AI agent skills. It looks for hidden instructions, attempts to send data out, unsafe software parts and other known attack patterns.",
};

export const skills = [
  {
    name: 'kubetee-gateway-quickstart',
    title: 'Quick start',
    does: 'Checks that your agent can reach KubeTEE and runs one harmless test request.',
  },
  {
    name: 'kubetee-model-discovery',
    title: 'Model discovery',
    does: 'Finds the models available to your key and helps pick the right one for a task.',
  },
  {
    name: 'kubetee-request-troubleshooting',
    title: 'Troubleshooting',
    does: 'Works out why a request failed, without retrying blindly and without exposing your key.',
  },
  {
    name: 'kubetee-attestation-verification',
    title: 'Confidential computing check',
    does: 'Audits the public evidence that the KubeTEE service runs in confidential computing, so you do not have to take our word for it.',
  },
  {
    name: 'kubetee-decisions',
    title: 'Decisions',
    does: 'Asks yes or no, multiple-choice and scoring questions about a text, for checks and routing.',
  },
  {
    name: 'kubetee-image-generation',
    title: 'Image generation',
    does: 'Creates or edits images and saves the files.',
  },
  {
    name: 'kubetee-video-generation',
    title: 'Video generation',
    does: 'Creates video from a description or from reference images, and asks you to approve the cost first.',
  },
];
