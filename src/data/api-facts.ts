// Facts about the API that two texts need: /llms-full.txt (agent-reference.ts),
// written for agents, and /docs, written for people. Change one here and both follow.

export interface ApiError {
  status: string;
  /** The `code` or `type` in the answer, where it tells two cases apart. */
  codes: string[];
  meaning: string;
  agent: string;
  /** For /docs. What stands between backticks becomes code. */
  person: string;
}

export const apiErrors: ApiError[] = [
  {
    status: '400', codes: [],
    meaning: 'The request has a wrong shape, or the nonce is not 64 hex characters',
    agent: 'Read the message and correct the request',
    person: 'Read the message: it names the problem. A model name that does not exist gives this error too. Correct the request and send it again.',
  },
  {
    status: '401', codes: [],
    meaning: 'Wrong, missing or blocked key, or a route that needs a signature',
    agent: 'Check the key; do not print it',
    person: 'Check that your program sends the key. For the balance and the key routes the answer says `signature_required`: see Keys and credit.',
  },
  {
    status: '402', codes: ['budget_exceeded', 'insufficient_balance'],
    meaning: 'The credit, or the cap of this key, is used up',
    agent: 'Tell the user; never buy credit without a yes',
    person: 'With a key the answer says `budget_exceeded`: your credit, or the cap of this key, is used up. With a request signed by a hotkey it says `insufficient_balance`. Add credit, or use a key with a higher cap.',
  },
  {
    status: '403', codes: [],
    meaning: 'The model is not open to this key, or was taken out of service',
    agent: 'Choose another from `GET /v1/models`',
    person: 'Choose another model from the list of your key.',
  },
  {
    status: '429', codes: [],
    meaning: 'Too many requests, or fresh evidence more than once a minute',
    agent: 'Wait, then try once',
    person: 'Wait a minute, then send it once more.',
  },
  {
    status: '5xx or a timeout', codes: [],
    meaning: 'The request may still have run',
    agent: 'Tell the user; do not send the same request again blindly, it may be charged twice',
    person: 'Do not send it again blindly: it may be charged twice. See the next section.',
  },
];

/** What `X-KubeTEE-Proof: 1` signs, by kind of answer. */
export const proofCoverage = [
  { what: 'Chat completions without streaming', mode: 'response-bound', covers: 'the text of the answer and the model name shown in it, not tool calls or reasoning' },
  { what: 'Decisions', mode: 'response-bound', covers: 'the answers and the model name shown with them' },
  { what: 'Streams, `/v1/messages` and an answer without text (only a tool call)', mode: 'request-bound', covers: 'the request and does not cover the answer' },
  { what: '`/v1/responses` and embeddings, only when the answer has evidence from the provider', mode: 'request-bound', covers: 'the `input` and the `model` of the request and does not cover the answer' },
];
