// Every code block of https://kubetee.ai/docs. The pages show these strings and
// nothing else, so what a reader copies is what was run:
// scripts/run-docs-examples.py sends them to the production gateway.
// Run it before you change one, and copy the new answer into the `answer` block.
// Model names come from the site's data. No key, price or per-model limit here.

import { imageModels } from './agent-reference.ts';
import { prices } from './prices.ts';
import { models, type Model } from './services.ts';

export interface Example {
  id: string;
  /** Slug of the page that shows it. */
  page: string;
  lang: 'bash' | 'python' | 'javascript' | 'json' | 'text';
  /** Heading of the code block. */
  label: string;
  code: string;
  /** request: can be run. image, video: can be run and is charged per image or per second. setup: only for the reader's computer. answer: what a request returned, shortened. */
  kind: 'request' | 'image' | 'video' | 'setup' | 'answer';
  /** Break long lines instead of scrolling, when the end of the line matters. */
  wrap?: boolean;
}

/** The first model of a kind that answers and is not being withdrawn. */
const pick = (kind: Model['kind']) =>
  models.find((m) => m.kind === kind && !m.notice && !prices.find((p) => p.id === m.id)?.status)!.id;

const auto = pick('Auto routing');
const embedding = pick('Embeddings');
const decision = pick('Decisions');
const video = pick('Video');
const image = imageModels[0].id;
const imageEdit = imageModels[1].id;

/** The commit of the public verifier repository that the client encryption page copies the library from. */
const libraryRevision = '9fea1c264d79be0d3d225a3b81b801b9b95214ba';

const openai = (extra = '') => `import os
from openai import OpenAI

client = OpenAI(
    base_url="https://llm.kubetee.ai/v1",
    api_key=os.environ["KUBETEE_API_KEY"],${extra}
)
`;
const once = '\n    max_retries=0,  # never pay twice for one result';
const post = (path: string) => `curl https://llm.kubetee.ai${path} \\
  -H "Authorization: Bearer $KUBETEE_API_KEY" \\
`;
const json = `  -H "Content-Type: application/json" \\
`;

export const examples: Example[] = [
  // Quickstart
  {
    id: 'key-env', page: 'quickstart', lang: 'bash', label: 'Terminal', kind: 'setup',
    code: `KEY_FILE="/full/path/to/the/file"
export KUBETEE_API_KEY="$(cat "$KEY_FILE")"`,
  },
  {
    id: 'first-curl', page: 'quickstart', lang: 'bash', label: 'curl', kind: 'request',
    code: `${post('/v1/chat/completions')}${json}  -d '{
    "model": "${auto}",
    "max_tokens": 1000,
    "messages": [{"role": "user", "content": "What is 17 + 25?"}]
  }'`,
  },
  { id: 'install-python', page: 'quickstart', lang: 'bash', label: 'Terminal', kind: 'setup', code: 'pip install --upgrade openai' },
  {
    id: 'first-python', page: 'quickstart', lang: 'python', label: 'Python', kind: 'request',
    code: `${openai()}
answer = client.chat.completions.create(
    model="${auto}",
    max_tokens=1000,
    messages=[{"role": "user", "content": "What is 17 + 25?"}],
)
print(answer.choices[0].message.content)`,
  },
  { id: 'first-answer', page: 'quickstart', lang: 'text', label: 'Answer', kind: 'answer', code: '17 + 25 = 42' },

  // Chat completions
  {
    id: 'chat-curl', page: 'chat', lang: 'bash', label: 'curl', kind: 'request',
    code: `${post('/v1/chat/completions')}${json}  -d '{
    "model": "${auto}",
    "max_tokens": 1000,
    "messages": [
      {"role": "system", "content": "Answer in one short sentence."},
      {"role": "user", "content": "Why is the sky blue?"}
    ]
  }'`,
  },
  {
    id: 'chat-python', page: 'chat', lang: 'python', label: 'Python', kind: 'request',
    code: `${openai()}
answer = client.chat.completions.create(
    model="${auto}",
    max_tokens=1000,
    messages=[
        {"role": "system", "content": "Answer in one short sentence."},
        {"role": "user", "content": "Why is the sky blue?"},
    ],
)
print(answer.choices[0].message.content)`,
  },
  { id: 'chat-answer', page: 'chat', lang: 'json', label: 'Answer, shortened', kind: 'answer', code: `{
  "model": "${auto}",
  "choices": [
    {
      "finish_reason": "stop",
      "message": {
        "role": "assistant",
        "content": "Air molecules scatter short-wavelength blue light more than other colors, so the sky looks blue from the ground.",
        "reasoning_content": "The user asks a simple question and wants one short sentence."
      }
    }
  ],
  "usage": {"prompt_tokens": 39, "completion_tokens": 36, "total_tokens": 75}
}` },
  {
    id: 'chat-stream', page: 'chat', lang: 'python', label: 'Python', kind: 'request',
    code: `${openai()}
stream = client.chat.completions.create(
    model="${auto}",
    max_tokens=1000,
    messages=[{"role": "user", "content": "Count from one to five."}],
    stream=True,
)
for chunk in stream:
    if chunk.choices and chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)
print()`,
  },
  {
    id: 'chat-image', page: 'chat', lang: 'python', label: 'Python', kind: 'request',
    code: `import base64
${openai()}
with open("photo.jpg", "rb") as f:
    photo = base64.b64encode(f.read()).decode()

answer = client.chat.completions.create(
    model="${auto}",
    max_tokens=1000,
    messages=[{
        "role": "user",
        "content": [
            {"type": "text", "text": "What is in this picture?"},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + photo}},
        ],
    }],
)
print(answer.choices[0].message.content)`,
  },
  {
    id: 'chat-video', page: 'chat', lang: 'python', label: 'Python', kind: 'request',
    code: `import base64
${openai()}
with open("clip.mp4", "rb") as f:
    clip = base64.b64encode(f.read()).decode()

answer = client.chat.completions.create(
    model="qwen/qwen4-35b-a3b-tee",
    max_tokens=1000,
    messages=[{
        "role": "user",
        "content": [
            {"type": "text", "text": "What happens in this clip?"},
            {"type": "video_url", "video_url": {"url": "data:video/mp4;base64," + clip}},
        ],
    }],
)
print(answer.choices[0].message.content)`,
  },
  {
    id: 'chat-json', page: 'chat', lang: 'python', label: 'Python', kind: 'request',
    code: `import json
${openai()}
answer = client.chat.completions.create(
    model="${auto}",
    max_tokens=1000,
    messages=[{"role": "user", "content": "Invoice 118, 40 euros, due 3 March."}],
    response_format={
        "type": "json_schema",
        "json_schema": {
            "name": "invoice",
            "schema": {
                "type": "object",
                "properties": {
                    "number": {"type": "string"},
                    "amount": {"type": "number"},
                    "due": {"type": "string"},
                },
                "required": ["number", "amount", "due"],
            },
        },
    },
)
print(json.loads(answer.choices[0].message.content))`,
  },
  {
    id: 'chat-tools', page: 'chat', lang: 'python', label: 'Python', kind: 'request',
    code: `${openai()}
answer = client.chat.completions.create(
    model="${auto}",
    max_tokens=1000,
    messages=[{"role": "user", "content": "What is the weather in Paris?"}],
    tools=[{
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Current weather in a city",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            },
        },
    }],
)
for call in answer.choices[0].message.tool_calls or []:
    print(call.function.name, call.function.arguments)`,
  },

  // Responses
  {
    id: 'responses-curl', page: 'responses', lang: 'bash', label: 'curl', kind: 'request',
    code: `${post('/v1/responses')}${json}  -d '{
    "model": "${auto}",
    "max_output_tokens": 1000,
    "input": "What is 17 + 25?"
  }'`,
  },
  {
    id: 'responses-python', page: 'responses', lang: 'python', label: 'Python', kind: 'request',
    code: `${openai()}
answer = client.responses.create(
    model="${auto}",
    max_output_tokens=1000,
    input="What is 17 + 25?",
)
print(answer.output_text)`,
  },
  { id: 'responses-answer', page: 'responses', lang: 'json', label: 'Answer, shortened', kind: 'answer', code: `{
  "model": "${auto}",
  "status": "completed",
  "output": [
    {"type": "reasoning", "content": [{"type": "output_text", "text": "The user is asking a simple arithmetic question: 17 + 25 = 42."}]},
    {"type": "message", "content": [{"type": "output_text", "text": "17 + 25 = 42."}]}
  ],
  "usage": {"input_tokens": 32, "output_tokens": 34}
}` },

  // Anthropic Messages
  { id: 'install-anthropic', page: 'messages', lang: 'bash', label: 'Terminal', kind: 'setup', code: 'pip install --upgrade anthropic' },
  {
    id: 'messages-curl', page: 'messages', lang: 'bash', label: 'curl', kind: 'request',
    code: `${post('/v1/messages')}  -H "anthropic-version: 2023-06-01" \\
${json}  -d '{
    "model": "${auto}",
    "max_tokens": 1000,
    "messages": [{"role": "user", "content": "What is 17 + 25?"}]
  }'`,
  },
  {
    id: 'messages-python', page: 'messages', lang: 'python', label: 'Python', kind: 'request',
    code: `import os
from anthropic import Anthropic

client = Anthropic(
    base_url="https://llm.kubetee.ai",
    api_key=os.environ["KUBETEE_API_KEY"],
)

answer = client.messages.create(
    model="${auto}",
    max_tokens=1000,
    messages=[{"role": "user", "content": "What is 17 + 25?"}],
)
for block in answer.content:
    if block.type == "text":
        print(block.text)`,
  },
  { id: 'messages-answer', page: 'messages', lang: 'json', label: 'Answer, shortened', kind: 'answer', code: `{
  "type": "message",
  "role": "assistant",
  "model": "${auto}",
  "content": [
    {"type": "thinking", "thinking": "The user asks a simple arithmetic question: 17 + 25 = 42."},
    {"type": "text", "text": "17 + 25 = **42**"}
  ],
  "stop_reason": "end_turn",
  "usage": {"input_tokens": 32, "output_tokens": 33}
}` },

  // Embeddings
  {
    id: 'embeddings-curl', page: 'embeddings', lang: 'bash', label: 'curl', kind: 'request',
    code: `${post('/v1/embeddings')}${json}  -d '{
    "model": "${embedding}",
    "input": ["a cat", "a dog"],
    "dimensions": 1024
  }'`,
  },
  {
    id: 'embeddings-python', page: 'embeddings', lang: 'python', label: 'Python', kind: 'request',
    code: `${openai()}
result = client.embeddings.create(
    model="${embedding}",
    input=["a cat", "a dog"],
    dimensions=1024,
)
print(len(result.data), "vectors of", len(result.data[0].embedding), "numbers")`,
  },
  { id: 'embeddings-answer', page: 'embeddings', lang: 'json', label: 'Answer, shortened', kind: 'answer', code: `{
  "model": "${embedding}",
  "data": [
    {"index": 0, "embedding": [0.0417, 0.0057, 0.0005, -0.0664, 0.0708]},
    {"index": 1, "embedding": [-0.0208, -0.01, 0.0237, -0.0535, 0.0352]}
  ],
  "usage": {"prompt_tokens": 6}
}` },
  {
    id: 'embeddings-search', page: 'embeddings', lang: 'python', label: 'Python', kind: 'request',
    code: `${openai()}
texts = ["Refunds take five working days.", "The office is closed on Sunday.", "Parking is free for visitors."]
question = "When do I get my money back?"

result = client.embeddings.create(model="${embedding}", input=texts + [question])
vectors = [item.embedding for item in result.data]


def similarity(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5


best = max(range(len(texts)), key=lambda i: similarity(vectors[i], vectors[-1]))
print(texts[best])`,
  },

  // Decisions
  {
    id: 'decisions-curl', page: 'decisions', lang: 'bash', label: 'curl', kind: 'request',
    code: `${post('/v1/decisions')}${json}  -d '{
    "model": "${decision}",
    "input": "I was charged twice and want one charge refunded today.",
    "questions": [
      {"name": "refund", "type": "predicate",
       "instructions": "Is the customer asking for a refund?"},
      {"name": "team", "type": "choice",
       "instructions": "Which team should answer?",
       "choices": [{"value": "billing", "description": "payments and refunds"},
                   {"value": "support", "description": "technical problems"}]},
      {"name": "mood", "type": "score",
       "instructions": "How upset is the customer?",
       "levels": [{"label": "calm"}, {"label": "annoyed"}, {"label": "angry"}]}
    ]
  }'`,
  },
  {
    id: 'decisions-python', page: 'decisions', lang: 'python', label: 'Python', kind: 'request',
    code: `${openai()}
result = client.decisions.create(
    model="${decision}",
    input="I was charged twice and want one charge refunded today.",
    questions=[
        {"name": "refund", "type": "predicate",
         "instructions": "Is the customer asking for a refund?"},
        {"name": "team", "type": "choice",
         "instructions": "Which team should answer?",
         "choices": [{"value": "billing", "description": "payments and refunds"},
                     {"value": "support", "description": "technical problems"}]},
        {"name": "mood", "type": "score",
         "instructions": "How upset is the customer?",
         "levels": [{"label": "calm"}, {"label": "annoyed"}, {"label": "angry"}]},
    ],
)
refund, team, mood = result.answers
print(refund.probability, team.choice, mood.score)`,
  },
  { id: 'decisions-answer', page: 'decisions', lang: 'json', label: 'Answer, shortened', kind: 'answer', code: `{
  "model": "${decision}",
  "answers": [
    {"type": "predicate", "name": "refund", "probability": 0.8552},
    {"type": "choice", "name": "team", "choice": "billing", "confidence": 0.8428,
     "probabilities": [{"value": "billing", "probability": 0.9214},
                       {"value": "support", "probability": 0.0786}]},
    {"type": "score", "name": "mood", "score": 1.125, "confidence": 0.3476,
     "probabilities": [{"value": 0, "label": "calm", "probability": 0.155},
                       {"value": 1, "label": "annoyed", "probability": 0.5651},
                       {"value": 2, "label": "angry", "probability": 0.28}]}
  ]
}` },
  {
    id: 'systemone-curl', page: 'decisions', lang: 'bash', label: 'curl', kind: 'request',
    code: `${post('/v1/systemone')}${json}  -d '{
    "model": "${decision}",
    "state": "I was charged twice and want one charge refunded today.",
    "questions": {
      "refund": {"type": "noul",
                 "instructions": "Is the customer asking for a refund?"},
      "team": {"type": "choice",
               "instructions": "Which team should answer?",
               "criteria": {"billing": "payments and refunds",
                            "support": "technical problems"}},
      "mood": {"type": "score",
               "instructions": "How upset is the customer?",
               "criteria": ["calm", "annoyed", "angry"]}
    }
  }'`,
  },
  {
    id: 'systemone-python', page: 'decisions', lang: 'python', label: 'Python', kind: 'request',
    code: `${openai()}
result = client.post("/systemone", cast_to=object, body={
    "model": "${decision}",
    "state": "I was charged twice and want one charge refunded today.",
    "questions": {
        "refund": {"type": "noul",
                   "instructions": "Is the customer asking for a refund?"},
        "team": {"type": "choice",
                 "instructions": "Which team should answer?",
                 "criteria": {"billing": "payments and refunds",
                              "support": "technical problems"}},
        "mood": {"type": "score",
                 "instructions": "How upset is the customer?",
                 "criteria": ["calm", "annoyed", "angry"]},
    },
})
print(result["answers"]["team"]["choice"])`,
  },
  { id: 'systemone-answer', page: 'decisions', lang: 'json', label: 'Answer, shortened', kind: 'answer', code: `{
  "model": "${decision}",
  "answers": {
    "refund": {"type": "noul", "noul": 0.8552},
    "team": {"type": "choice", "choice": "billing", "confidence": 0.8428,
             "probabilities": {"billing": 0.9214, "support": 0.0786}},
    "mood": {"type": "score", "score": 1.125, "confidence": 0.3476,
             "legend": {"0": "calm", "1": "annoyed", "2": "angry"},
             "probabilities": {"0": 0.155, "1": 0.5651, "2": 0.28}}
  }
}` },

  // Images
  {
    id: 'images-curl', page: 'images', lang: 'bash', label: 'curl', kind: 'image',
    code: `${post('/v1/images/generations')}${json}  -o image.json \\
  -d '{
    "model": "${image}",
    "prompt": "a red cube on a white table",
    "size": "512x512"
  }'
python3 -c 'import base64, json; open("cube.jpg", "wb").write(base64.b64decode(json.load(open("image.json"))["data"][0]["b64_json"]))'`,
  },
  {
    id: 'images-python', page: 'images', lang: 'python', label: 'Python', kind: 'image',
    code: `import base64
${openai(once)}
result = client.images.generate(
    model="${image}",
    prompt="a red cube on a white table",
    size="512x512",
)
with open("cube.jpg", "wb") as f:
    f.write(base64.b64decode(result.data[0].b64_json))`,
  },
  { id: 'images-answer', page: 'images', lang: 'json', label: 'Answer, shortened', kind: 'answer', code: `{
  "data": [
    {"b64_json": "/9j/4AAQSkZJRgABAQAAAQABAAD..."}
  ]
}` },
  {
    id: 'images-edit-curl', page: 'images', lang: 'bash', label: 'curl', kind: 'image',
    code: `${post('/v1/images/edits')}  -o edited.json \\
  -F model=${imageEdit} \\
  -F "prompt=make the cube blue" \\
  -F "image=@cube.jpg"
python3 -c 'import base64, json; open("blue.jpg", "wb").write(base64.b64decode(json.load(open("edited.json"))["data"][0]["b64_json"]))'`,
  },
  {
    id: 'images-edit-python', page: 'images', lang: 'python', label: 'Python', kind: 'image',
    code: `import base64
${openai(once)}
result = client.images.edit(
    model="${imageEdit}",
    prompt="make the cube blue",
    image=open("cube.jpg", "rb"),
)
with open("blue.jpg", "wb") as f:
    f.write(base64.b64decode(result.data[0].b64_json))`,
  },

  // Video
  {
    id: 'video-prompt', page: 'video', lang: 'text', label: 'A description', kind: 'setup',
    code: 'A foggy pine forest at dawn, [pan] slowly to the left. Birds sing.',
  },
  {
    id: 'video-curl', page: 'video', lang: 'bash', label: 'curl, start the job', kind: 'video',
    code: `${post('/v1/videos')}  -F model=${video} \\
  -F "prompt=a paper boat on a calm lake at sunrise" \\
  -F seconds=6`,
  },
  {
    id: 'video-pictures', page: 'video', lang: 'python', label: 'Python, start the job with a first and a last picture', kind: 'video',
    code: `import base64
import json
from openai.types import Video
${openai(once)}
def picture(file, role):
    with open(file, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    return {"image_url": "data:image/jpeg;base64," + data, "role": role}

video = client.post("/videos", cast_to=Video, body={
    "model": "${video}",
    "prompt": "the day turns into night, [static]",
    "seconds": "4",
    "size": "1344x768",
    "image_reference": json.dumps([
        picture("first.jpg", "first_frame"),
        picture("last.jpg", "last_frame"),  # you can leave this out
    ]),
})
print("job", video.id)  # keep this id: jobs cannot be listed`,
  },
  {
    id: 'video-status', page: 'video', lang: 'bash', label: 'curl, look at the job', kind: 'video',
    code: `VIDEO_ID="the id from the answer"

curl "https://llm.kubetee.ai/v1/videos/$VIDEO_ID" \\
  -H "Authorization: Bearer $KUBETEE_API_KEY"`,
  },
  {
    id: 'video-download', page: 'video', lang: 'bash', label: 'curl, download the file', kind: 'video',
    code: `curl --fail -o clip.mp4 "https://llm.kubetee.ai/v1/videos/$VIDEO_ID/content" \\
  -H "Authorization: Bearer $KUBETEE_API_KEY"`,
  },
  {
    id: 'video-python', page: 'video', lang: 'python', label: 'Python, all three steps', kind: 'video',
    code: `import time
${openai(once)}
video = client.videos.create(
    model="${video}",
    prompt="a paper boat on a calm lake at sunrise",
    seconds="6",
)
print("job", video.id)  # keep this id: jobs cannot be listed

while video.status in ("queued", "in_progress"):
    time.sleep(15)
    video = client.videos.retrieve(video.id)

if video.status == "completed":
    client.videos.download_content(video.id).write_to_file("clip.mp4")
else:
    print("the job ended as", video.status, video.error)`,
  },
  {
    id: 'video-answer', page: 'video', lang: 'json', label: 'Answer to the first request, shortened', kind: 'answer',
    code: `{
  "id": "video_...",
  "object": "video",
  "status": "queued",
  "seconds": "6"
}`,
  },

  // Models and auto routing
  {
    id: 'models-curl', page: 'models', lang: 'bash', label: 'curl', kind: 'request',
    code: `curl https://llm.kubetee.ai/v1/models \\
  -H "Authorization: Bearer $KUBETEE_API_KEY"`,
  },
  {
    id: 'models-python', page: 'models', lang: 'python', label: 'Python', kind: 'request',
    code: `${openai()}
for model in client.models.list():
    print(model.id)`,
  },
  {
    id: 'auto-tier', page: 'models', lang: 'bash', label: 'curl', kind: 'request',
    code: `curl -sS -o answer.json -D - https://llm.kubetee.ai/v1/chat/completions \\
  -H "Authorization: Bearer $KUBETEE_API_KEY" \\
${json}  -d '{
    "model": "${auto}",
    "max_tokens": 1000,
    "messages": [{"role": "user", "content": "What is 17 + 25?"}]
  }' | grep -i -e router-tier -e response-cost:`,
  },
  { id: 'auto-tier-answer', page: 'models', lang: 'text', label: 'Answer', kind: 'answer', code: `x-litellm-response-cost: 1.5012000000000001e-05
x-litellm-complexity-router-tier: SIMPLE` },

  // Tools
  {
    id: 'tools-list', page: 'tools', lang: 'bash', label: 'curl, list the tools', kind: 'request',
    code: `${post('/mcp')}${json}  -H "Accept: application/json, text/event-stream" \\
  -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}'`,
  },
  {
    id: 'tools-call', page: 'tools', lang: 'bash', label: 'curl, search the web', kind: 'request',
    code: `${post('/mcp')}${json}  -H "Accept: application/json, text/event-stream" \\
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {
      "name": "desearch_web-search-api",
      "arguments": {"query": "bittensor subnet 90", "count": 10}
    }
  }'`,
  },
  {
    id: 'tools-stopped', page: 'tools', lang: 'json', label: 'Answer when a call stops', kind: 'answer', wrap: true,
    code: `{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "content": [
      {
        "type": "text",
        "text": "Error: MCP tool call stopped, nothing was sent. The arguments failed these checks: personal. Take that content out before you call again."
      }
    ],
    "isError": true
  }
}`,
  },

  // Skills Hub
  {
    id: 'skills-catalog', page: 'skills', lang: 'bash', label: 'curl', kind: 'request',
    code: 'curl https://llm.kubetee.ai/public/skill_hub',
  },

  // Evidence
  {
    id: 'evidence-curl', page: 'evidence-reference', lang: 'bash', label: 'curl', kind: 'request',
    code: 'curl "https://llm.kubetee.ai/v1/attestation?nonce=$(openssl rand -hex 32)"',
  },
  {
    id: 'proof-curl', page: 'evidence-reference', lang: 'bash', label: 'curl', kind: 'request',
    code: `curl -sS -o answer.json -D - https://llm.kubetee.ai/v1/chat/completions \\
  -H "Authorization: Bearer $KUBETEE_API_KEY" \\
  -H "X-KubeTEE-Proof: 1" \\
${json}  -d '{
    "model": "${auto}",
    "max_tokens": 1000,
    "messages": [{"role": "user", "content": "What is 17 + 25?"}]
  }' | grep -i x-kubetee-proof`,
  },
  { id: 'proof-answer', page: 'evidence-reference', lang: 'text', label: 'Answer, shortened', kind: 'answer', code: `x-kubetee-proof-spec: kubetee.proof.v1
x-kubetee-proof-mode: response-bound
x-kubetee-proof-response-input: sha256(utf8(jcs({content,model})))
x-kubetee-proof-response-digest: sha256:f8aa8fe0649907996552dcefa63a826bebda2e65ea986953eb2ec9b97f542bd7
x-kubetee-proof-issued-at: 2026-12-27T17:27:50Z
x-kubetee-proof-signature-alg: ES256` },
  {
    // The revision public/SKILL.md pins (VERIFIER_REV); a test compares the two.
    id: 'verify-build', page: 'evidence', lang: 'bash', label: '1. Build the verifier (needs Rust 1.88 or later)', kind: 'setup',
    code: `cargo install --locked --root verifier \\
  --git https://github.com/KubeTEE-AI/kubetee-attestation-verifier \\
  --rev 4475bc780d5f5aa047d53ebb069c8810acb864d8 \\
  kubetee-attestation-verifier`,
  },
  {
    id: 'verify-fetch', page: 'evidence', lang: 'python', label: '2. Fetch the evidence (Python)', kind: 'request',
    code: `import http.client, json, secrets, ssl, urllib.request
from pathlib import Path

files = [Path("evidence.json"), Path("certificate.der"), Path("reference.json")]
for f in files:
    f.unlink(missing_ok=True)  # never check an old answer

context = ssl.create_default_context()
context.minimum_version = ssl.TLSVersion.TLSv1_3
nonce = secrets.token_hex(32)  # your own random number, so the evidence is fresh
connection = http.client.HTTPSConnection("llm.kubetee.ai", context=context, timeout=60)
connection.request("GET", "/v1/attestation?nonce=" + nonce)
answer = connection.getresponse()
evidence = answer.read()
certificate = connection.sock.getpeercert(binary_form=True)  # of this same connection
connection.close()
reference = urllib.request.urlopen(
    "https://kubetee.ai/.well-known/tee-measurements.json", timeout=60).read()

assert answer.status == 200, answer.status
assert json.loads(evidence)["nonce"] == nonce, "this evidence is not for our number"
json.loads(reference)  # stops here if the published values did not arrive whole
for f, content in zip(files, [evidence, certificate, reference]):
    f.write_bytes(content)`,
  },
  {
    id: 'verify-run', page: 'evidence', lang: 'bash', label: '3. Check it', kind: 'request',
    code: `verifier/bin/kubetee-attestation-verifier verify \\
  --evidence evidence.json --kds=false \\
  --reference reference.json \\
  --tls-leaf certificate.der --tls-domain llm.kubetee.ai`,
  },
  { id: 'verify-answer', page: 'evidence', lang: 'text', label: 'Answer, shortened', kind: 'answer', code: `PASS amd-chain ark->ask->vcek + report-signature (Genoa, signing key VCEK)
PASS amd-revocation ARK-Genoa CRL number 13 ...: ARK 020000 and ASK 020002 not revoked
PASS request-binding report_data = SHA-384(tag||framed(pkix,nonce,context))||16-zeros
PASS deployment-config sha384(vm_config.initdata_toml)[..32] is HOST_DATA of the SNP report
PASS reference-signature ed25519
PASS reference-measurement signed release entry ...
PASS tls-key-custody the connection key is the quote-bound per-boot key
VERDICT PASS
keyset_digest sha256:...` },
  {
    id: 'e2ee-install', page: 'client-encryption', lang: 'bash', label: '1. Get the library', kind: 'setup',
    code: `git clone https://github.com/KubeTEE-AI/kubetee-attestation-verifier library-source
git -C library-source checkout --quiet ${libraryRevision}
cp -R library-source/js kubetee-e2ee
cp library-source/LICENSE kubetee-e2ee/`,
  },
  {
    id: 'e2ee-ask', page: 'client-encryption', lang: 'javascript', label: '2. Try it: ask.mjs', kind: 'request',
    code: `import { createClient } from "./kubetee-e2ee/kubetee-e2ee.mjs";

const kubetee = createClient({
  gateway: "llm.kubetee.ai",
  headers: { Authorization: \`Bearer \${process.env.KUBETEE_API_KEY}\` },
});

// Checks the gateway. It stops here with an error when a check fails.
const gateway = await kubetee.verify();
console.log("Checked:", gateway.domain, "runs", gateway.imageRef);

const answer = await kubetee.chat({
  model: "${auto}",
  max_tokens: 1000,
  messages: [{ role: "user", content: "Say hello in one short sentence." }],
});
if (!answer.ok) throw new Error(\`\${answer.status}: \${await answer.text()}\`);
console.log((await answer.json()).choices[0].message.content);`,
  },
  {
    id: 'e2ee-server', page: 'client-encryption', lang: 'javascript', label: '3. On your server: the route /api/kubetee', kind: 'setup',
    code: `import { createRelay } from "./kubetee-e2ee/examples/relay.mjs";
import { isSignedIn } from "./auth.mjs"; // your own check

const relay = createRelay({ apiKey: process.env.KUBETEE_API_KEY });

async function handle(request) {
  if (!(await isSignedIn(request))) return new Response("Sign in first", { status: 401 });
  return relay(request);
}

export const GET = handle; // /api/kubetee/v1/attestation
export const POST = handle; // /api/kubetee/v1/chat/completions and your other routes`,
  },
  {
    id: 'e2ee-page', page: 'client-encryption', lang: 'javascript', label: '4. In the page of your app', kind: 'setup',
    code: `import { createClient, KubeTeeE2eeError } from "/kubetee-e2ee/kubetee-e2ee.mjs";

const kubetee = createClient({
  gateway: "llm.kubetee.ai", // only a key made for this name is used
  endpoint: "/api/kubetee", // your server
  storage: localStorage, // remembers the newest lists between visits
});

export async function ask(question, show) {
  try {
    const answer = await kubetee.chat({
      model: "${auto}",
      max_tokens: 1000,
      stream: true,
      messages: [{ role: "user", content: question }],
    });
    if (!answer.stream) return show("KubeTEE refused: " + (await answer.text()));
    for await (const event of answer.events()) {
      const part = JSON.parse(event);
      if (part.error) return show("The model stopped: " + part.error.message);
      show(part.choices[0]?.delta?.content ?? "");
    }
  } catch (error) {
    if (!(error instanceof KubeTeeE2eeError)) throw error;
    show("No complete, checked answer: " + error.check);
  }
}`,
  },
  {
    id: 'e2ee-routes', page: 'client-encryption', lang: 'javascript', label: 'Two other routes, tried like ask.mjs', kind: 'request',
    code: `import { createClient } from "./kubetee-e2ee/kubetee-e2ee.mjs";

const kubetee = createClient({
  gateway: "llm.kubetee.ai",
  headers: { Authorization: \`Bearer \${process.env.KUBETEE_API_KEY}\` },
});

const answer = await kubetee.responses({
  model: "${auto}",
  store: false, // without this the gateway refuses the request
  max_output_tokens: 1000,
  input: "Say hello in one short sentence.",
});
if (!answer.ok) throw new Error(\`\${answer.status}: \${await answer.text()}\`);
const { output } = await answer.json();
console.log(output.find((item) => item.type === "message").content[0].text);

const vectors = await kubetee.embeddings({
  model: "${embedding}",
  input: ["The first text", "The second text"],
});
if (!vectors.ok) throw new Error(\`\${vectors.status}: \${await vectors.text()}\`);
const { data } = await vectors.json();
for (const { embedding } of data) console.log(embedding.length, "numbers");`,
  },
  { id: 'install-cryptography', page: 'evidence-reference', lang: 'bash', label: 'Terminal', kind: 'setup', code: 'pip install --upgrade cryptography' },
  {
    id: 'attested-request', page: 'evidence-reference', lang: 'python', label: 'Python: check first, then send, on one connection', kind: 'request',
    code: `import base64, hashlib, http.client, json, os, secrets, ssl, subprocess, urllib.request
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils

def must(true, otherwise):
    if not true:
        raise SystemExit("STOP: " + otherwise)

# 1. Ask for evidence, over a connection that stays open
context = ssl.create_default_context()
context.minimum_version = ssl.TLSVersion.TLSv1_3
connection = http.client.HTTPSConnection("llm.kubetee.ai", context=context, timeout=120)
nonce = secrets.token_hex(32)
connection.request("GET", "/v1/attestation?nonce=" + nonce)
answer = connection.getresponse()
evidence = answer.read()
must(answer.status == 200, "no evidence")
must(json.loads(evidence)["nonce"] == nonce, "this evidence is not for our number")
must(connection.sock, "the connection did not stay open")
certificate = connection.sock.getpeercert(binary_form=True)
connection.auto_open = 0  # never open another connection without a new check

# 2. Let the verifier decide
reference = urllib.request.urlopen(
    "https://kubetee.ai/.well-known/tee-measurements.json", timeout=60).read()
json.loads(reference)  # stops here if the published values did not arrive whole
Path("evidence.json").write_bytes(evidence)
Path("certificate.der").write_bytes(certificate)
Path("reference.json").write_bytes(reference)
check = subprocess.run([
    "verifier/bin/kubetee-attestation-verifier", "verify",
    "--evidence", "evidence.json", "--kds=false", "--reference", "reference.json",
    "--tls-leaf", "certificate.der", "--tls-domain", "llm.kubetee.ai",
], capture_output=True, text=True)
must(check.returncode == 0 and "PASS reference-measurement" in check.stdout,
     check.stdout + check.stderr)

# 3. Send the request over the same connection, and ask for a signed answer
number = secrets.token_hex(32)
connection.request("POST", "/v1/chat/completions", json.dumps({
    "model": "${auto}",
    "max_tokens": 1000,
    "messages": [{"role": "user", "content": "What is 17 + 25?"}],
}), {
    "Authorization": "Bearer " + os.environ["KUBETEE_API_KEY"],
    "Content-Type": "application/json",
    "X-KubeTEE-Proof": number,
})
answer = connection.getresponse()
body = json.loads(answer.read())
must(answer.status == 200, str(body))

# 4. Check the signature with the key of this connection
statement = answer.getheader("X-KubeTEE-Proof-Statement")
must(statement, "no proof: " + str(answer.getheader("X-KubeTEE-Proof-Error")))
raw = base64.b64decode(answer.getheader("X-KubeTEE-Proof-Signature"))
signature = utils.encode_dss_signature(
    int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
key = x509.load_der_x509_certificate(certificate).public_key()
key.verify(signature, statement.encode(), ec.ECDSA(hashes.SHA256()))  # or an error

# 5. Check that the signature is about our request and this answer
signed = json.loads(statement)
text = body["choices"][0]["message"]["content"]
content = json.dumps({"content": text, "model": body["model"]},
                     sort_keys=True, separators=(",", ":"), ensure_ascii=False)
must(signed["purpose"] == "kubetee.proof.v1", "this is another kind of statement")
must(signed["request_anchor"] == {"kind": "nonce", "value": number},
     "not our request")
must(signed["response_mode"] == "response-bound", "the answer itself is not signed")
digest = "sha256:" + hashlib.sha256(content.encode()).hexdigest()
must(signed["response_digest"] == digest, "the answer is not the signed one")
print("Checked:", text)`,
  },
  {
    id: 'provider-curl', page: 'evidence-reference', lang: 'bash', label: 'curl', kind: 'request',
    code: `curl -sS -o answer.json -D - https://llm.kubetee.ai/v1/chat/completions \\
  -H "Authorization: Bearer $KUBETEE_API_KEY" \\
  -H "X-KubeTEE-Proof: $(openssl rand -hex 32)" \\
${json}  -d '{
    "model": "moonshotai/kimi-k3.1-pro-tee",
    "max_tokens": 1000,
    "messages": [{"role": "user", "content": "What is 17 + 25?"}]
  }' | grep -i x-kubetee-backend`,
  },
  { id: 'provider-answer', page: 'evidence-reference', lang: 'text', label: 'Answer, shortened', kind: 'answer', code: `x-kubetee-backend: moonshotai/kimi-k3.1-pro-tee
x-kubetee-backend-endpoint: https://inference.phala.com/v1
x-kubetee-backend-attested: provider-evidence (provider: phala; gateway quote, signed release and receipt verified by this gateway; model upstream as stated by the provider: private-ai-verifier/phala-direct/v1, scope model_instance)
x-kubetee-backend-evidence-schema: kubetee.provider-evidence.v1
x-kubetee-backend-evidence-subject: provider:phala
x-kubetee-backend-evidence-tee: tdx
x-kubetee-backend-evidence-source: gateway-check
x-kubetee-backend-evidence-digest: 6d2e4a51a64f1d59a531803d0d51e6ce156c1b3dcb06247e2432d590296220cf
x-kubetee-backend-evidence: eyJleGNoYW5nZXMiOlt7ImFuc3dlcmVkIjp0cnVl...` },
  {
    // Lines for the end of attested-request: they use its names. A test runs them on a made-up answer.
    id: 'provider-read', page: 'evidence-reference', lang: 'python', label: 'Python: add this to the end of the program', kind: 'setup',
    code: `# 6. Take the evidence of the provider, and check that the gateway signed it
said = answer.getheader("X-KubeTEE-Backend-Attested") or "nothing"
coded = answer.getheader("X-KubeTEE-Backend-Evidence")
must(coded, "no evidence from the provider: " + said)
envelope = base64.urlsafe_b64decode(coded + "=" * (-len(coded) % 4))
must(hashlib.sha256(envelope).hexdigest() == signed["backend_evidence_digest"],
     "this is not the evidence the gateway signed")
must(said.startswith("provider-evidence ("), "the gateway could not verify it: " + said)
evidence = json.loads(envelope)
print(evidence["provider"], evidence["kind"])
for exchange in evidence["exchanges"]:
    print(exchange.get("instance_id") or exchange.get("receipt_id"), exchange["outcome"])`,
  },
  {
    // It hands the reader's key to an image that our list names, so the signature of the list is checked first, and
    // the image and the program come from that same file. A test runs it with stand-ins for the programs it calls.
    id: 'provider-check', page: 'evidence-reference', lang: 'bash', label: 'provider-check.sh (needs Docker and jq)', kind: 'request',
    code: `set -euo pipefail
stop() { echo "STOP: $1" >&2; exit 1; }

# 1. Check the gateway and our list of releases, before anything from the list is used
checked="$(verifier/bin/kubetee-attestation-verifier verify \\
  --evidence evidence.json --kds=false \\
  --reference reference.json \\
  --tls-leaf certificate.der --tls-domain llm.kubetee.ai)" || stop "$checked"
grep "^PASS reference-signature" <<< "$checked" || stop "the signature of the list is not good"
grep "^PASS reference-measurement signed" <<< "$checked" || stop "the gateway runs no release of the list"

# 2. Take the image and the version of the program from that same list
image="$(jq -r .provenance.image_ref reference.json)"
commit="$(jq -r .provenance.source_commit reference.json)"
[[ "$image" =~ ^ghcr\\.io/kubetee-ai/litellm-database:[A-Za-z0-9._-]+@sha256:[0-9a-f]{64}$ ]] || stop "image: $image"
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || stop "commit: $commit"

# 3. Put the program in a new folder, and run it
folder="$(mktemp -d "$PWD/provider-check.XXXXXX")"
curl -fsS -o "$folder/check_provider_evidence.py" \\
  "https://raw.githubusercontent.com/KubeTEE-AI/litellm/$commit/tools/kubetee-litellm-overlay/client_checks/check_provider_evidence.py"
chmod -R a+rX "$folder"
docker run --rm --platform linux/amd64 -e KUBETEE_API_KEY \\
  -v "$folder:/check:ro" --entrypoint /app/.venv/bin/python "$image" \\
  /check/check_provider_evidence.py \\
  --gateway https://llm.kubetee.ai --model qwen/qwen4-35b-a3b-tee`,
  },
  { id: 'provider-check-answer', page: 'evidence-reference', lang: 'text', label: 'Answer for a model at Chutes, shortened', kind: 'answer', code: `PASS reference-signature ed25519
PASS reference-measurement signed release entry ...
gateway says: provider-evidence (provider: chutes; tdx instance verified by this gateway: admitted)
gateway signature: verified over the envelope and the request (not the answer) (3783 characters of evidence, 1 instance(s))
instance 6729e6df-0683-4acc-a51b-4dbf8cb79fe0: verified with our own nonce: admitted, VM image 1.6.1, TCB UpToDate
not checked here: the gateway's own SNP report, GPU evidence, the model's weights` },
  {
    id: 'config-check', page: 'evidence-reference', lang: 'python', label: 'Python: fetch the configuration of the gateway you checked', kind: 'request',
    code: `import hashlib, json, re, urllib.request
from pathlib import Path

evidence = json.loads(Path("evidence.json").read_bytes())  # the file that passed
host_data = bytes(evidence["evidence"]["snp"]["attestation_report"]["host_data"])
folder = "https://kubetee.ai/.well-known/tee-gateway-configs/" + host_data.hex() + "/"
start = urllib.request.urlopen(folder + "initdata.toml", timeout=60).read()
config = urllib.request.urlopen(folder + "config.yaml", timeout=60).read()

if hashlib.sha384(start).digest()[:32] != host_data:
    raise SystemExit("STOP: this gateway did not start with this file")
named = re.findall(rb'"KUBETEE_CONFIG_SHA256=([0-9a-f]{64})"', start)
if named != [hashlib.sha256(config).hexdigest().encode()]:
    raise SystemExit("STOP: the start-up file names another configuration")
Path("config.yaml").write_bytes(config)
print("config.yaml is the configuration this gateway started with")`,
  },

  // Keys and credit
  {
    id: 'cost-curl', page: 'keys', lang: 'bash', label: 'curl', kind: 'request',
    code: `curl -sS -o answer.json -D - https://llm.kubetee.ai/v1/chat/completions \\
  -H "Authorization: Bearer $KUBETEE_API_KEY" \\
${json}  -d '{
    "model": "${auto}",
    "max_tokens": 1000,
    "messages": [{"role": "user", "content": "What is 17 + 25?"}]
  }' | grep -i x-litellm-response-cost:`,
  },
  { id: 'cost-answer', page: 'keys', lang: 'text', label: 'Answer, in US dollars', kind: 'answer', code: `x-litellm-response-cost: 1.9412e-05` },

  // Errors
  {
    id: 'error-curl', page: 'errors', lang: 'bash', label: 'curl', kind: 'request',
    code: `${post('/v1/chat/completions')}${json}  -d '{
    "model": "no-such-model",
    "messages": [{"role": "user", "content": "Hello"}]
  }'`,
  },
  { id: 'error-answer', page: 'errors', lang: 'json', label: 'Answer, status 400', kind: 'answer', code: `{
  "error": {
    "message": "/chat/completions: Invalid model name passed in model=no-such-model. Call \`/v1/models\` to view available models for your key.",
    "type": "invalid_request_error",
    "param": null,
    "code": "400"
  }
}` },
];
