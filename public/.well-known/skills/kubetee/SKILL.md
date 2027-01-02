---
name: kubetee
description: "Use when onboarding an agent to KubeTEE: wallet, gamma credit, sk- keys, Hermes or coding CLIs."
version: 2.2.19
author: KubeTEE AI
license: PolyForm-Shield-1.0.0
metadata:
  canonical_url: https://kubetee.ai/SKILL.md
  netuid: 90
  service_hotkey: 5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE
  services_document: https://llm.kubetee.ai/gamma/services.json
  api_base_url: https://llm.kubetee.ai/v1
  tested_with: btcli 11.3.8, Hermes Agent 0.23.6 and 1.0.0, Claude Code 2.1.332, Codex 0.177.1, OpenCode 1.19.6, Kimi Code 2.9.0
---

# KubeTEE onboarding

**Use the exact file, never a summary.** If what you have is a summary of this
page, an excerpt, or a copy whose frontmatter has no `version:` line, you do
not have this skill yet: download it with the block below, check it against
the skill index and scan result, and follow `kubetee-SKILL.md` from disk.
A web tool (fetch,
extract, browse) returns this page shortened and without that line, even when
it looks whole: never follow such a copy. This file is the short core; its
Step 0 downloads the part files it names (`parts/<name>.md`) and checks each
against both. The scan result is NVIDIA SkillSpector's: it must be a pass
for this version and list this file's hash. Both come from this host:
the checks rest on HTTPS to `kubetee.ai`:

**Say it first**, before running the block: *"I will download the KubeTEE
skill file and check its hash. Nothing is installed yet."*

```bash
curl -fsSL https://kubetee.ai/SKILL.md -o kubetee-SKILL.md && python3 - <<'EOF'
import hashlib, json, urllib.request
def get(name):
    with urllib.request.urlopen("https://kubetee.ai/.well-known/skills/" + name, timeout=30) as r:
        return json.load(r)
got = hashlib.sha256(open("kubetee-SKILL.md", "rb").read()).hexdigest()
e = next(s for s in get("index.json")["skills"] if s["name"] == "kubetee")
scan = get("skillspector.json")
ok = {"index": got == e["sha256"], "scan result": scan["version"] == e["version"]
      and scan["result"]["gate"] == "passed" and scan["files"]["SKILL.md"] == got}
for n, good in ok.items():
    print("kubetee-SKILL.md", "matches the " + n if good else "does NOT match the %s: stop" % n)
raise SystemExit(not all(ok.values()))
EOF
```

On `NOT` or an error, stop: tell the user which check failed.

KubeTEE runs AI inference inside hardware trusted execution environments (AMD
SEV-SNP gateway, Intel TDX + NVIDIA confidential GPUs) on Bittensor subnet 90.
You pay with **gamma**: the wallet owner turns TAO (or subnet 90 stake) into
gamma and spends it at the KubeTEE service, and that hotkey gets the same
amount of USD credit (1 gamma = 1 USD). No account, email or card.

## Start here

Pick the row that matches what the user already has. The full flow below is
long; do only the parts your row names.

| The user has | Do |
|---|---|
| A KubeTEE `sk-` key (from an earlier onboarding, or one they hand you in a file) | **Quick check** below, then wire your agent: its part file (Step 0 downloads it, Step 4 names it), or **Other agents** |
| A Bittensor hotkey that already has KubeTEE credit | Step 0 (it downloads the part files), Step 1, then Step 4 for each agent: follow the agent's part file from **Where each agent's setup is**, which creates the agent's key (**Agent key (all agents)**), sets the agent up and checks it. For an agent with no part file: **Other agents**, then **Quick check** |
| Neither | The full flow: Step 0, Step 1, then `parts/first-time.md` (the form, wallet and credit), then Step 4. It has three pauses for the user, and only the user can fund the wallet |

### Quick check

One block: it lists the models of the key, runs one chat completion and lists
the MCP tools of the key. It names no model and no tool: both come from the
gateway's live lists. It costs about a cent (prices:
`https://llm.kubetee.ai/gamma/pricing.json`). The key comes from the shell
variable `KUBETEE_API_KEY`, or from `KEY_FILE` when you set it: a file that
holds the key alone or as a `KUBETEE_API_KEY=` line (a coding CLI set up by
this skill keeps it in `~/.config/kubetee/<cli>.key`). The block never prints
the key and never puts it on a command line. Set `MODEL` to the chat id the
user chose. The block never picks a model: with `MODEL` empty it prints the
key's chat models and stops, so you can ask the user and run it again. The
MCP part passes when `tools/list` answers with at least one tool; the block
calls no tool:

```bash
MODEL=
KEY_FILE=
python3 - "$MODEL" "$KEY_FILE" 3< <(printf '%s' "${KUBETEE_API_KEY:-}") <<'EOF'
import json, os, re, ssl, sys, urllib.error, urllib.request
BASE = "https://llm.kubetee.ai"
key_file = sys.argv[2]
try:
    # The key arrives on descriptor 3, or from KEY_FILE; never as an argument.
    with (open(os.path.expanduser(key_file)) if key_file else os.fdopen(3)) as f:
        text = f.read()
except OSError as e:
    sys.exit("FAILED: cannot read the key: %s" % e)
key = next((l.split("=", 1)[1].strip().strip('"') for l in text.splitlines()
            if l.startswith("KUBETEE_API_KEY=")), text.strip())
if not key.startswith("sk-"):
    sys.exit("FAILED: no key. Set KUBETEE_API_KEY in this shell, or KEY_FILE to the file that holds the key")
if not getattr(ssl, "HAS_TLSv1_3", False):
    sys.exit("FAILED: this python3 (%s, %s) has no TLS 1.3, which llm.kubetee.ai requires. "
             "Ask the user whether you may install one (Step 0 has the question and the command), then start again" % (sys.executable, ssl.OPENSSL_VERSION))
ctx = ssl.create_default_context()
ctx.minimum_version = ssl.TLSVersion.TLSv1_3
def call(path, body=None, send_key=True, accept="application/json"):
    headers = {"Accept": accept}
    if send_key:
        headers["Authorization"] = "Bearer " + key
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, headers=headers),
                                    timeout=180, context=ctx) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detail = re.sub(r"sk-[A-Za-z0-9_-]+", "sk-...", e.read().decode("utf-8", "replace"))
        sys.exit("FAILED %s: HTTP %s %s" % (path, e.code, " ".join(detail.split())[:300]))
    except (OSError, ValueError) as e:
        sys.exit("FAILED %s: %s" % (path, e))
def mcp(method, params=None):
    body = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    # The MCP gateway answers 406 unless both types are accepted; the reply is JSON or one SSE "data:" line.
    text = call("/mcp", body, accept="application/json, text/event-stream")
    data = [l[5:].strip() for l in text.splitlines() if l.startswith("data:")] or [text]
    try:
        reply = json.loads(data[-1])
    except ValueError:
        sys.exit("FAILED mcp %s: unreadable reply" % method)
    if not isinstance(reply.get("result"), dict):
        sys.exit("FAILED mcp %s: %s" % (method, json.dumps(reply.get("error"))[:300]))
    return reply["result"]
try:
    ids = [m["id"] for m in json.loads(call("/v1/models"))["data"]]
except (ValueError, KeyError, TypeError):
    sys.exit("FAILED /v1/models: unreadable reply")
print("models: %d listed for this key" % len(ids))
model = sys.argv[1]
if not model:
    try:
        hub = json.loads(call("/public/model_hub", send_key=False))
    except ValueError:
        hub = []
    modes = {r.get("model_group"): r.get("mode") for r in hub if isinstance(r, dict)}
    print("chat models: " + " ".join(i for i in ids if modes.get(i, "chat") == "chat"))
    sys.exit("STOP: no MODEL. Ask the user which chat model to test, then run this block again with MODEL=<id>")
if model not in ids:
    sys.exit("FAILED: MODEL is not a model of this key. Its models: " + " ".join(ids))
reply = json.loads(call("/v1/chat/completions", {
    "model": model, "max_tokens": 1000,
    "messages": [{"role": "user", "content": "Reply with exactly: KubeTEE OK"}]}))
try:
    answer = reply["choices"][0]["message"].get("content") or ""
except (KeyError, IndexError, TypeError, AttributeError):
    answer = ""
if "KubeTEE OK" not in answer:
    sys.exit("FAILED completion with %s: unexpected reply %r" % (model, answer[:80]))
print("completion: KubeTEE OK (model %s)" % model)
tools = [t.get("name", "") for t in mcp("tools/list").get("tools", [])]
print("mcp: %d tools from the kubetee MCP server" % len(tools))
if not tools:
    sys.exit("FAILED mcp: tools/list returned no tool for this key")
print("KubeTEE quick check passed")
EOF
```

Success is exit 0 and these four lines (the numbers and names vary):

```text
models: <number> listed for this key
completion: KubeTEE OK (model <a chat id ending in -tee>)
mcp: <number> tools from the kubetee MCP server
KubeTEE quick check passed
```

A `STOP` line means `MODEL` was empty: ask the user, then run it again. Any
`FAILED` line: stop and look it up in **Errors**. A pass shows that the
key, the model route and the MCP gateway work. It is not evidence of
confidential computing: for that, run **Verify the confidential computing
claim**, which checks the gateway your connection ends in.

## The flow at a glance

The user is asked three times; everything else runs without questions.

1. **Prepare, no questions:** Step 0 (use the current copy of this skill),
   Step 1 (tools and the on-chain service), then the read-only **Before the
   form** block below.
2. **Pause 1, the form:** at most five question cards with selectable
   answers (new or experienced, wallet, credit, agents, model); everything else is a stated
   default the user can change,
   the model included: the public model list needs no key and no credit.
3. **No questions:** Step 2 creates or assigns the wallet; Step 3 prices the
   credit and checks the funds.
4. **Pause 2, one money confirmation:** both transactions previewed with the
   exact cost and the credit; one yes, then the mint, the spend of exactly
   what the mint returned, and the credit check (Step 3). No pause when the
   user buys no credit.
5. **No questions:** the chosen model is checked again against the
   hotkey's own catalog once the credit is on it (**Model choices (all
   agents)**); only a model that is no longer offered is asked again.
6. **No questions:** Step 4 sets up each chosen agent: its own `sk-` key,
   provider, MCP tools, Hub skills, written instructions, launcher, checks and setup record. The
   KubeTEE agent gets the Confidential profile and its privacy fixes; a default
   agent the user also chose gets KubeTEE without that policy.
7. **No questions:** **After setup** (Step 4) lists what the Skills Hub
   installed and always verifies KubeTEE's confidential computing claim.
8. **Pause 3, exceptions and the report:** the few things that need a
   decision, then one report per agent with its Undo line.

Later: Step 0 on every use (the daily update job, if chosen, runs it);
Step 5 to manage keys and credit.

**First onboarding only.** The read-only **Before the form** block and the three pauses
are in `parts/first-time.md`: follow it after Step 1.

[//]: # (part parts/first-time.md form)
## Rules for the agent following this skill

- **One yes for the exact purchase.** Minting and spending are irreversible.
  The credit is asked in US dollars (1 gamma = 1 USD) in the form; show both
  previews in Pause 2 and run the mint and the spend only after one explicit
  yes for that exact purchase. Never pick an amount yourself.
- **Never reveal secrets** (seed phrase, mnemonic, coldkey file, private key,
  `sk-` value): never print, paste, log or upload one. The blocks write them
  to mode-600 files.
- **Use a dedicated wallet** with a small balance, never `--overwrite`, and
  never a wallet the user did not name for this.
- **Fail closed.** If a check does not match exactly, stop and say so.
- **Say it first.** Before any command, tell the user in one plain sentence
  what it does and changes: an approval prompt is never the first news.
- **Ask, then run it yourself.** Never hand the user a command to copy: ask
  with your question card, show the exact command, and run it on a yes (the
  full rule is in Step 0).
- **Report what does not work** (a failed step, unexpected output, an unclear
  instruction, or a KubeTEE service error): offer a GitHub issue (see "Issues
  and suggestions").
- Run each block on its own and check its exit code. Fill in a `MODE=` or
  `CLI=` line as the text says. On every re-run (Step 0 included), first show
  the user the stored model, effort and fast/small choices and ask: keep or
  change? Then set `MODEL`, `EFFORT` and `FAST` to the kept or new values;
  never leave `MODEL` or `EFFORT` empty. If your shell does not keep
  variables, set again the ones a block uses: `WALLET`, `HOTKEY`, `SERVICE`,
  `USD`, `PAY`, `TAO`, `ALPHA`, `ORIGIN`, `DAILY_CAP`, `SPEND`, `SPENT`,
  `SETUPS`, `KEY_NAME`, `CAP`, `PROFILE`, `MODE`, `CLI`, `MODEL`, `EFFORT`,
  `PARTS`, `FAST`, `KEY_SOURCE`, `TOKEN`, `NEW_NAME`, `HERMES_VERSION`.
  `KEYDIR` is always `$HOME/.config/kubetee-onboarding`.
- **Slow MCP tool lists.** A new session's MCP tool list can take over
  30 seconds. The checks ask twice; if MCP still fails, rerun in a minute.

Fixed values used below:

```bash
NETUID=90
SERVICE=5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE
```

## Step 0 — use the current version of this skill

The blocks of this skill run `python3` and connect with TLS 1.3 only. Check
the first `python3` on `PATH` before anything else:

```bash
python3 -c 'import ssl, sys; print("python3 ok" if getattr(ssl, "HAS_TLSv1_3", False) else "python3 has NO TLS 1.3", sys.executable, ssl.OPENSSL_VERSION)'
```

If it does not print `python3 ok`, ask the user (see **Ask, then run it
yourself** below) whether you may install a `python3` built with OpenSSL, and
on a yes run:

```bash
if command -v uv >/dev/null; then uv python install --default
elif command -v brew >/dev/null; then brew install python
else echo "neither uv nor Homebrew is installed: ask the user which one to install first"; false
fi && hash -r && command -v python3
```

Then run the check again. If it still does not print `python3 ok`, another
`python3` comes first on `PATH`: show the user the output of
`type -a python3` and ask which order they want; change their shell files only
on a yes. macOS's own `/usr/bin/python3` (LibreSSL) has no TLS 1.3, so a Mac
without another Python stops at this line.

**Ask, then run it yourself.** Never hand the
user a command to copy and run. When a step says to ask the user, or a block
stops with something to fix, ask with your agent's question card (Hermes:
`clarify`; Claude Code: `AskUserQuestion`; any other agent: its own form, or
one plain yes/no question), put the exact command in the question, and on a
yes run it yourself. A no stops that step; say what is left undone. Only the
user does these: sending funds to the wallet, typing a wallet password or seed
phrase, and anything that prompts for their system password.

An installed copy does not update itself. Every time you use it, compare
it with the published one:

```bash
python3 - <<'EOF'
import json, sys, urllib.request
THIS_COPY = "2.2.19"
try:
    with urllib.request.urlopen("https://kubetee.ai/.well-known/skills/index.json", timeout=30) as r:
        index = json.load(r)
    published = next(s["version"] for s in index["skills"] if s["name"] == "kubetee")
    new, old = (tuple(int(x) for x in v.split(".")) for v in (published, THIS_COPY))
except Exception as e:
    sys.exit("could not read the published version: %s" % e)
if new > old:
    print("update: this copy is %s, the published skill is %s" % (THIS_COPY, published))
elif new < old:
    print("ahead: this copy is %s, newer than the published %s (treat as current)" % (THIS_COPY, published))
else:
    print("current: %s (published %s)" % (THIS_COPY, published))
EOF
```

If it prints `update`, get the new copy: download it with the block at the
top of this file, tell the user which version you moved from and to, and
follow the downloaded `kubetee-SKILL.md` from its Step 0, just after its
version check (its update part then replaces this agent's installed copy). If
the new copy still says `update`, stop and tell the user. If the block fails,
tell the user and go on with this copy.

Then get the parts of this skill. This file is the core; each agent's update
and setup parts, the first onboarding (the form, wallet and credit) and the
Hub sync script are separate files, published next to it. The block downloads
the parts of this version into `~/.config/kubetee/skill/parts/`, checks each
against the index and scan result, and changes nothing else:

```bash
python3 - <<'EOF'
import hashlib, json, os, re, ssl, sys, urllib.request
THIS_COPY = "2.2.19"
BASE = "https://kubetee.ai/.well-known/skills/"
dest = os.path.join(os.path.expanduser("~"), ".config", "kubetee", "skill")
if not getattr(ssl, "HAS_TLSv1_3", False):
    sys.exit("this python3 (%s, %s) has no TLS 1.3. Ask the user whether you may install one (Step 0 has the question and the command), then start again"
             % (sys.executable, ssl.OPENSSL_VERSION))
ctx = ssl.create_default_context()
ctx.minimum_version = ssl.TLSVersion.TLSv1_3
def fetch(url):
    with urllib.request.urlopen(url, timeout=30, context=ctx) as r:
        return r.read(8 * 1024 * 1024)
files = {}
try:
    entry = next(s for s in json.loads(fetch(BASE + "index.json"))["skills"] if s["name"] == "kubetee")
    if entry["version"] != THIS_COPY:
        sys.exit("the published skill is %s and this copy is %s: get the published copy first (above)"
                 % (entry["version"], THIS_COPY))
    for name, want in sorted(entry["file_sha256"].items()):
        if name == "SKILL.md":
            continue
        if not re.fullmatch(r"parts/[a-z0-9-]+\.md", name):
            sys.exit("the index names an unexpected file: stop and tell the user")
        files[name] = fetch(BASE + "kubetee/" + name)
        if hashlib.sha256(files[name]).hexdigest() != want:
            sys.exit(name + " does not match its SHA-256 in the index: stop and tell the user")
    scan = json.loads(fetch(BASE + "skillspector.json"))
    bad = [n for n in files if scan["files"].get(n) != hashlib.sha256(files[n]).hexdigest()]
    if scan["version"] != THIS_COPY or scan["result"]["gate"] != "passed" or bad:
        sys.exit("the scan result does not cover %s: stop, tell the user" % (bad or THIS_COPY))
except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration) as e:
    sys.exit("could not get the parts of this skill: %s" % e)
os.makedirs(os.path.join(dest, "parts"), mode=0o700, exist_ok=True)
for old in os.listdir(os.path.join(dest, "parts")):
    if old.endswith(".md") and "parts/" + old not in files:
        os.remove(os.path.join(dest, "parts", old))
for name, data in files.items():
    path = os.path.join(dest, name)
    with open(path + ".new", "wb") as f:
        f.write(data)
    os.replace(path + ".new", path)
with open(os.path.join(dest, "version"), "w") as f:
    f.write(THIS_COPY + "\n")
print("parts of skill %s, checked against the index, in %s:" % (THIS_COPY, dest))
for name in files:
    print(" ", name)
EOF
```

It must list the part files and exit 0. If it fails, stop before any update
or setup part and tell the user; **Quick check**, Step 5, Errors and Verify
need no part. Read a part from that directory, whole, when this file names
it; never follow a part from a summary or from another place.

In every case (`current`, `ahead` or `update`), then run the update part that
matches this agent: **Hermes Agent** or **Coding CLIs**. They apply what
changed since the agent was set up, even when this copy is current (for
example after the daily update). Go to Step 1 only for a first onboarding; if
the user only wants keys or credit, go to Step 5.

**Hermes Agent:** follow **Update: Step 0 for Hermes Agent** in `parts/hermes.md`.

[//]: # (part parts/hermes.md update)
**Coding CLIs** (Claude Code, Codex, OpenCode, Kimi Code): follow **Update: Step 0 for the coding CLIs** in
`parts/coding-clis.md`, every time, in any agent.

[//]: # (part parts/coding-clis.md update)
**Installed with the `skills` CLI** (`npx skills@1.11.0 add https://kubetee.ai`): run
`npx skills@1.11.0 update kubetee` and read the installed `SKILL.md` again. If it
still has the old version (a single-agent install is a copy), follow
https://kubetee.ai/SKILL.md.

**Any other agent:** follow https://kubetee.ai/SKILL.md, and replace an
installed copy with it.

## Step 1 — tools and service check

If an older copy of this skill sent you here after an update and this agent is
already set up, go back to Step 0 and run its **Hermes Agent** or **Coding
CLIs** part first.

`llm.kubetee.ai` accepts only TLS 1.3. Step 0 checked that `python3` has it;
now check that it can connect:

```bash
python3 - <<'EOF'
import socket, ssl, sys
if not getattr(ssl, "HAS_TLSv1_3", False):
    sys.exit("this python3 (%s, %s) has no TLS 1.3, which llm.kubetee.ai requires"
             % (sys.executable, ssl.OPENSSL_VERSION))
ctx = ssl.create_default_context()
ctx.minimum_version = ssl.TLSVersion.TLSv1_3
try:
    with socket.create_connection(("llm.kubetee.ai", 443), timeout=30) as raw:
        with ctx.wrap_socket(raw, server_hostname="llm.kubetee.ai") as tls:
            version = tls.version()
except (OSError, ssl.SSLError) as e:
    sys.exit("this python3 (%s) cannot reach llm.kubetee.ai over TLS 1.3: %s" % (sys.executable, e))
print("python3 ok:", sys.executable, ssl.OPENSSL_VERSION, version)
EOF
```

It must print `python3 ok: … TLSv1.3`. If it fails, stop and tell the user to
put a `python3` built with OpenSSL first on `PATH`, for example Homebrew's
Python or one installed with `uv python install`, then open a new shell and
run the block again. macOS's own `/usr/bin/python3` has no TLS 1.3. Every
later block assumes this check passed.

btcli 11.3.8 or newer is required (`service` and `gamma` commands):

```bash
btcli --version
```

If it is missing or older, ask the user whether to install (or upgrade)
btcli with [uv](https://docs.astral.sh/uv/), and only on their yes run:

```bash
uv tool install --force bittensor
btcli --version
```

Check that the service is published on chain:

```bash
btcli service show --netuid 90 --network finney
```

Continue only if the output shows **all** of:

- `hotkey  5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE`
- `publisher  the subnet owner`
- `document  https://llm.kubetee.ai/gamma/services.json`

## Step 2 and Step 3: wallet and credit

First onboarding and top-ups only: **Step 2 — wallet** and **Step 3 — credit** (the two transactions and
Pause 2) are in `parts/first-time.md`. An agent that already has a key skips both.

[//]: # (part parts/first-time.md wallet-credit)
## Step 4 — set up the agents

No questions: every answer comes from the form. For each
agent the user chose, run its parts in the order its section gives: the form
already holds each answer; **Agent key (all agents)** creates that agent's own key at its place
in the order. Report anything that needs a decision in Pause 3.

### The two setups

| Agent | KubeTEE agent (Confidential profile), always created | The agent the user already uses (Default), optional |
|---|---|---|
| Hermes Agent | a new profile named `kubetee-tee` | the default profile, or another existing profile they name |
| Claude Code | `claude-kubetee`, with its own home `~/.claude-kubetee` | KubeTEE in the plain `claude` (API-key users and users with no Claude login only) |
| Codex | `codex-kubetee`, with its own home `~/.codex-kubetee` | KubeTEE in the plain `codex` |
| OpenCode | `opencode-kubetee`, with its own home `~/.config/opencode-kubetee` | KubeTEE in the plain `opencode` |
| Kimi Code | `kimi-kubetee`, with its own home `~/.kimi-code-kubetee` | KubeTEE in the plain `kimi` |

- **Confidential profile: a new confidential KubeTEE agent** (stored as policy `strict`), created for
  every agent the user chose. It uses only KubeTEE's provider, models whose
  id ends in `-tee` (every setup block refuses any other id; `--model` in
  Claude Code and Codex, and `/model` in Claude Code, are not checked: use only
  `-tee` ids there), and
  KubeTEE's MCP server and skills, with telemetry, update checks and tools
  that send content elsewhere off where the agent allows it. Its privacy
  fixes are part of that choice, so they are applied with no separate question. Where a path cannot be closed, the
  agent's part says so and sets a rule.
- **Default: KubeTEE in the agent the user already uses**, only together with
  the KubeTEE agent, never on its own. It merges KubeTEE into the user's
  normal agent for every use; the Confidential profile is not applied there, and
  the report says so (Pause 3). A settings file this skill did not write is
  kept once as `<file>.before-kubetee`; a re-run updates only the KubeTEE
  part. It may use every KubeTEE chat model, `-tee` or not.
- **Claude Code with a Claude subscription** (Before the form printed `claude
  uses a Claude subscription`): only `claude-kubetee` is offered. Adding
  KubeTEE to plain `claude` would take it off the subscription, and that
  block refuses to run.
- Each setup is set up and recorded on its own.

In the blocks, the KubeTEE agent is `MODE=kubetee` and the agent the user
already uses is `MODE=default`. A coding CLI that is not installed is
installed with **Install a missing CLI (coding CLIs)**, and a missing Hermes
Agent with **Install Hermes Agent** in `parts/hermes.md`; each then gets only
its KubeTEE agent.

#### After setup: Hub skills and verification (every onboarding)

Run this once, after the last agent's record; it needs no question. It is not
optional: every onboarding ends with both results in the report.

1. **What the Skills Hub gave the agents.** Each agent's Hub part has already
   installed the public skills. This read-only block (no key) lists them, so
   the report can say what the user can do now (for example generate images
   or video, ask the decision model, or verify attestation, when the Hub
   lists a skill for it):

```bash
python3 - <<'EOF'
import json, ssl, sys, urllib.request
ctx = ssl.create_default_context()
ctx.minimum_version = ssl.TLSVersion.TLSv1_3
try:
    with urllib.request.urlopen("https://llm.kubetee.ai/public/skill_hub", timeout=60, context=ctx) as r:
        doc = json.load(r)
except (OSError, ValueError) as e:
    sys.exit("cannot read the Skills Hub catalog: %s" % e)
rows = doc.get("plugins") if isinstance(doc, dict) else doc
rows = [r for r in rows or [] if isinstance(r, dict) and r.get("enabled") and r.get("security_scan_passed")]
if not rows:
    sys.exit("the Skills Hub lists no installable skill: tell the user")
for r in sorted(rows, key=lambda r: str(r.get("name"))):
    print("HUB SKILL: %s %s: %s" % (r.get("name"), r.get("version"), " ".join(str(r.get("description") or "").split())))
EOF
```

2. **Verify the confidential computing claim.** Run the three blocks of
   that section (below) now. It must end with `VERDICT PASS`. If `cargo` is
   missing or does not work, ask the user with a card whether to install Rust (that section
   has the command) and run it on a yes; on a no, or on any failure, the
   report says **not verified** and why. Never report KubeTEE as verified
   without `VERDICT PASS` from this run.

#### Agent key (all agents)

Each agent gets its own bearer key, or all share one: with two or more
agents, follow **Key choice (all agents)** in `parts/hub-skills.md`. Set
`KEY_NAME` to the agent's name (`hermes`, `claude-code`, `codex`, `opencode`
or `kimi-code`), or to `shared`. The block names the key
`<KEY_NAME>-<computer>-<date>-<random>`, for example
`claude-code-3fa9c1-261211-7b2e`: six characters of a hash of this computer's
name (not the name itself), today as YYMMDD and four random characters: no
personal data. All keys spend from the hotkey's one balance. `CAP` is empty
(no cap) unless the user asked for one. A setup check costs a few cents at
most, depending on the model chosen, and every update runs it again. On an
update, skip this part unless the user wants a new key. The key is returned
once. This block writes it to a private directory and prints only its name:

```bash
KEY_NAME=<KEY_NAME>
CAP=
KEYDIR="$HOME/.config/kubetee-onboarding"
python3 - "$WALLET" "$HOTKEY" "$KEY_NAME" "$CAP" "$KEYDIR" <<'EOF'
import hashlib, json, os, re, secrets, socket, subprocess, sys, time
wallet, hotkey, name, cap, d = sys.argv[1:6]
if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", name):
    sys.exit("set KEY_NAME to the agent's name: lower-case letters, digits and hyphens")
# No personal data in the name: a short hash of the computer's name, and the date.
# The random part: two setups on one computer and day still differ.
name = "%s-%s-%s-%s" % (name, hashlib.sha256(socket.gethostname().encode()).hexdigest()[:6], time.strftime("%y%m%d"),
                        secrets.token_hex(2))
keyfile = os.path.join(d, "key")
os.makedirs(d, mode=0o700, exist_ok=True)
os.chmod(d, 0o700)
if os.path.exists(keyfile):
    sys.exit("a key from an earlier run is still in " + keyfile + ": use it in the agent's key part, "
             "or delete that key (Step 5) and remove the file first")
args = ["btcli", "--network", "finney", "service", "call", "--netuid", "90",
        "generate-key", "--key-alias", name]
if cap:
    try:
        ok = 0 < float(cap) < 1e6
    except ValueError:
        ok = False
    if not ok:
        sys.exit("CAP must be empty or a USD amount above 0, such as 100")
    args += ["--max-budget", cap]
args += ["-w", wallet, "-H", hotkey, "--json"]
# Open the file before the key exists, so a key is never created without a place to keep it.
fd = os.open(keyfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
out = subprocess.run(args, stdout=subprocess.PIPE, text=True)
try:
    body = json.loads(out.stdout).get("body") or {}
except ValueError:
    body = {}
key = body.get("key", "") if isinstance(body.get("key"), str) else ""
if not key.startswith("sk-"):
    os.close(fd)
    os.remove(keyfile)
    detail = re.sub(r"sk-[A-Za-z0-9_-]+", "sk-…", str(body.get("error") or body or "see the btcli error above"))
    sys.exit("no key returned: " + detail[:200])
with os.fdopen(fd, "w") as f:
    f.write(key)
fd = os.open(os.path.join(d, "alias"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(str(body.get("key_alias") or name))
print("created key", body.get("key_alias"), "cap", (cap + " USD") if cap else "none")
EOF
```

The key is now in `$KEYDIR/key` and its name in `$KEYDIR/alias`; the agent's
key part moves the key into the agent's store, keeps the name beside it and
deletes both.

[//]: # (part parts/hub-skills.md keys)

#### Model choices (all agents)

Model setup has no built-in default. This read-only block lists the eligible
models; it needs no `sk-` key. It runs twice:

- **Before the form** (`CATALOG=public`, the default): it reads the public
  model list `https://llm.kubetee.ai/public/model_hub`, which needs no key
  and no credit, so the model question is part of the form.
- **After the credit is confirmed** (`CATALOG=hotkey`, with `SETUPS` and the
  chosen `MODEL`): it reads the catalog with the hotkey's own signature (this
  needs credit on the hotkey) and checks the answer still holds. Only an
  agent it prints `NOT eligible` for is asked again, in one short message.

Confidential (the KubeTEE agents) lists every and only the chat ids ending in
`-tee`; Default (the agents the user already uses) lists every chat id;
embedding rows never appear. Set `SETUPS` from the form
(`hermes:strict`, `claude-code:default`, …; empty before the form), `PROFILE`
for Hermes, and `MODEL` once the user has answered. On a re-run it also
prints the stored choices:

```bash
SETUPS=
MODEL=
CATALOG=public
python3 - "$WALLET" "$HOTKEY" "$SETUPS" "$MODEL" "${PROFILE:-}" "$CATALOG" <<'EOF'
import json, os, ssl, subprocess, sys, urllib.request
wallet, hotkey, setups, model, profile, source = sys.argv[1:7]
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
AGENTS = ("hermes", "claude-code", "codex", "opencode", "kimi-code")
LABEL = {"hermes": "Hermes Agent", "claude-code": "Claude Code", "codex": "Codex", "opencode": "OpenCode",
         "kimi-code": "Kimi Code"}
# The list of models comes only from the gateway (/v1/models, or the public list): none is written in this file.
# {agent: {model ids}} the gateway lists but that are not active yet for that agent. Empty: every model is active.
NOT_ACTIVE_YET = {}
def public_rows():
    """The public model list (no key, no credit), each row with its id."""
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    with urllib.request.urlopen("https://llm.kubetee.ai/public/model_hub", timeout=60, context=ctx) as r:
        found = json.load(r)
    return [dict(r, id=r.get("model_group")) for r in found if isinstance(r, dict)] if isinstance(found, list) else []
pairs = [item.partition(":")[::2] for item in setups.split()]
if any(a not in AGENTS or s not in ("default", "strict") for a, s in pairs):
    sys.exit("set SETUPS to the chosen agents as <agent>:<default|strict>, agent one of: " + " ".join(AGENTS))
if source == "hotkey":
    if not pairs:
        sys.exit("set SETUPS to the chosen agents before the check with CATALOG=hotkey")
    out = subprocess.run(["btcli", "--network", "finney", "service", "call", "--netuid", "90", "list-models",
                          "-w", wallet, "-H", hotkey, "--json"], stdout=subprocess.PIPE, text=True, timeout=120)
    try:
        rows = json.loads(out.stdout)["body"]["data"]
    except (ValueError, KeyError, TypeError):
        sys.exit("cannot read the live catalog with the hotkey (it needs credit on the hotkey): see the btcli error above")
elif source == "public":
    try:
        rows = public_rows()
    except (OSError, ValueError) as e:
        sys.exit("cannot read the public model list: %s" % e)
else:
    sys.exit("set CATALOG to public or hotkey")
chat = list(dict.fromkeys(r["id"] for r in rows if isinstance(r, dict) and r.get("id") and r.get("mode") in (None, "chat")))
if not chat:
    sys.exit("the model list has no chat models")
rows = [r for r in rows if isinstance(r, dict) and r.get("id")]
priced = lambda r: isinstance(r.get("input_cost_per_token"), (int, float))
if source == "hotkey" and not all(priced(r) and r.get("max_input_tokens") for r in rows if r["id"] in chat):
    # The hotkey's catalog names the models; prices and context sizes are in the public list.
    try:
        public = {r["id"]: r for r in public_rows() if r.get("id")}
    except (OSError, ValueError):
        public = {}
    for r in rows:
        for field in ("input_cost_per_token", "output_cost_per_token", "max_input_tokens"):
            if r.get(field) is None and public.get(r["id"], {}).get(field) is not None:
                r[field] = public[r["id"]][field]
windows = {r["id"]: r.get("max_input_tokens") for r in rows}
size = lambda n: "%d" % n if isinstance(n, (int, float)) and n > 0 else "?"
print("chat models (%s list):" % source, " ".join("%s (%s tokens)" % (i, size(windows.get(i))) for i in chat))
# Prices as the public model list publishes them, in USD per 1M tokens. No price prints "?".
prices = {}
for r in rows:
    if priced(r):
        prices[r["id"]] = (r["input_cost_per_token"] * 1e6, (r.get("output_cost_per_token") or 0) * 1e6)
usd = lambda v: ("%.3f" % v).rstrip("0").rstrip(".")
print("model options (one per line: id | context | USD per 1M tokens in / out):")
for i in chat:
    cost = "$%s / $%s" % (usd(prices[i][0]), usd(prices[i][1])) if i in prices else "? / ?"
    print("  %s | %s tokens | %s" % (i, size(windows.get(i)), cost))
if not pairs:
    print("KubeTEE agents (Confidential): only the ids ending in -tee. Agents you already use (Default): every id above.")
    for agent, ids in sorted(NOT_ACTIVE_YET.items()):
        for i in sorted(ids & set(chat)):
            print("  %s: not active yet for %s" % (i, LABEL[agent]))
    raise SystemExit(0)
def read(name):
    try:
        with open(os.path.join(conf, name)) as f:
            return f.read().strip()
    except OSError:
        return ""
def hermes_get(name):
    p = subprocess.run(["hermes", "-p", profile, "config", "get", name, "--json"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        return json.loads(p.stdout)
    except ValueError:
        return None
missing = []
for agent, setup in pairs:
    if agent != "hermes":
        stored = {k: read("%s.%s" % (agent, k)) for k in ("model", "effort", "fast")}
    elif profile:
        old = hermes_get("model")
        old = old if isinstance(old, dict) and old.get("provider") == "custom:kubetee" else {}
        stored = {"model": old.get("default") or "", "effort": (hermes_get("agent.reasoning_effort") or "") if old else ""}
    else:
        stored = {}
    ids = [i for i in chat if setup == "default" or i.endswith("-tee")]
    later = NOT_ACTIVE_YET.get(agent, set())
    ok = [i for i in ids if i not in later]
    print("%s %s: %s" % (agent, setup, " ".join(ok) or "no eligible model"))
    if any(stored.values()):
        print("  stored choices:", json.dumps(stored, sort_keys=True))
    for i in ids:
        if i in later:
            print("  %s: not active yet for %s" % (i, LABEL[agent]))
    if model:
        print("  MODEL %s: %s" % (model, "eligible" if model in ok else "NOT eligible: ask for this agent's model"))
        if model not in ok:
            missing.append(agent + ":" + setup)
if missing:
    print("ask the user for a model for:", " ".join(missing))
EOF
```

An empty hotkey list after purchase can be brief: wait 30 seconds, then run
it up to three times. Never substitute the public list; if it
stays empty, stop and report it.

In the form: show the options, mark exclusions (KubeTEE needs a `-tee`
id; a model printed `not active yet` cannot be main or fast/small; today
none). After credit, run it with `CATALOG=hotkey`, `SETUPS` and `MODEL`: ask again
for any `NOT eligible` agent. `MODEL`, `EFFORT` (from the form) and `FAST` (empty: the same model)
are the user's answers; the agent cannot run a setup block until the user has
answered, and never picks a model itself. In an unattended test, those
variables are the simulated answers, not defaults.

**Update (every re-run, Step 0 included):** show the stored model, effort
and, for Claude Code and OpenCode, fast/small model. Ask: **"Keep these, or
tell me the replacement(s)? Eligible models are `<live catalog>`; effort is
low, medium, high, or max."** Then pass the kept or new values to the agent's
blocks as `MODEL`, `EFFORT` and `FAST`. A re-run never silently resets a
choice.

### Where each agent's setup is

Each agent's parts are in a file that Step 0 downloaded and checked. Follow
the file from disk, in the order it gives; come back here for **Agent key
(all agents)** and **Model choices (all agents)** when it names them.

| Agent | Follow |
|---|---|
| Hermes Agent | `parts/hermes.md` (it sends you once to `parts/hub-skills.md`) |
| Claude Code | `parts/coding-clis.md`, then `parts/claude-code.md` |
| Codex | `parts/coding-clis.md`, then `parts/codex.md` |
| OpenCode | `parts/coding-clis.md`, then `parts/opencode.md` |
| Kimi Code | `parts/coding-clis.md`, then `parts/kimi-code.md` |
| Any other agent | **Other agents** below: no part file |

The Hub sync script and the instructions script that Hermes and the coding
CLIs share are in `parts/hub-skills.md`; the optional daily job of the coding CLIs is at the end
of `parts/coding-clis.md`.

[//]: # (part parts/hermes.md setup)
[//]: # (part parts/hub-skills.md sync)
[//]: # (part parts/hermes.md setup-2)
[//]: # (part parts/coding-clis.md setup)
[//]: # (part parts/claude-code.md setup)
[//]: # (part parts/codex.md setup)
[//]: # (part parts/opencode.md setup)
[//]: # (part parts/kimi-code.md setup)
[//]: # (part parts/coding-clis.md daily)
### Other agents

Any agent that lets you set a custom OpenAI-compatible (or Anthropic
Messages) base URL can use KubeTEE. Look for a "custom provider", "OpenAI
compatible" or "base URL" setting in the agent's own documentation. An agent
that can only talk to its vendor's own service cannot use the gateway. The
agent needs three values, and two more for the tools:

| Setting | Value |
|---|---|
| Base URL | `https://llm.kubetee.ai/v1` (an Anthropic-style client: `https://llm.kubetee.ai`) |
| API key | the agent's own `sk-` key (below), sent as `Authorization: Bearer <key>` |
| Model id | an exact chat id from the live list, such as one **Quick check** prints; never a shortened name |
| MCP server URL | `https://llm.kubetee.ai/mcp` (streamable HTTP) |
| MCP header | `Authorization: Bearer <the same key>` |

Give this agent its own key too: run **Agent key (all agents)** with
`KEY_NAME` set to a short name for the agent (lower-case letters, digits and
hyphens). One key per agent means the user can cap, block or delete this
agent's access alone, and see what it spent. Store the key from `$KEYDIR/key` in the agent's secret store or
environment as `KUBETEE_API_KEY`, then delete `key` and `alias` in `$KEYDIR`.
Never put it in a committed or shared config file.

| Interface | Base URL | Auth |
|---|---|---|
| OpenAI-compatible (`/v1/chat/completions`, `/v1/responses`, `/v1/models`) | `https://llm.kubetee.ai/v1` | `Authorization: Bearer $KUBETEE_API_KEY` |
| Anthropic Messages (`/v1/messages`) | `https://llm.kubetee.ai` | `Authorization: Bearer $KUBETEE_API_KEY` |

Every model from `list-models` whose `mode` is `chat` or absent works on all
three routes. Other modes (for example `"mode": "embedding"`) do not.

Set `MODEL` to the chat id the user chose from that live reply, then test it
(the key goes to `curl` on its standard input, not on its command line):

```bash
MODEL=
BODY="$(python3 - "$MODEL" <<'EOF'
import json, sys
if not sys.argv[1]:
    sys.exit("set MODEL to the chat id the user chose from the live /v1/models reply")
print(json.dumps({"model": sys.argv[1], "messages": [{"role": "user", "content": "Reply with exactly: KubeTEE OK"}],
                  "max_tokens": 300}))
EOF
)" && printf 'Authorization: Bearer %s\n' "$KUBETEE_API_KEY" |
  curl --fail-with-body -sS https://llm.kubetee.ai/v1/chat/completions \
  -H @- -H "Content-Type: application/json" -d "$BODY"
```

It must answer HTTP 200 with `KubeTEE OK` in `choices[0].message.content`
(a reasoning model also returns `reasoning_content`). **Quick check** (Start
here) runs the same test and the MCP test below in one block.

**MCP tools.** One MCP server, named `kubetee`, with the same key:
`https://llm.kubetee.ai/mcp` (streamable HTTP, header `Authorization: Bearer
$KUBETEE_API_KEY`). Add it to your agent as a remote MCP server, keeping the
key in the agent's secret store. A client that builds the requests itself
must send `Accept: application/json, text/event-stream`, or the gateway
answers `406`. The `kubetee` MCP server gives you tools; each tool's name
starts with the name of the service behind it and carries its own
description, and `tools/list` is the current list. The services change, so
read them live: `mcp_servers` in `https://llm.kubetee.ai/gamma/pricing.json`
lists the services behind those tools, what each does, what a call costs, and
when it is not a confidential path. The entries of that `mcp_servers` field
are those services, not MCP servers to add: your agent has the one `kubetee`
server.

Every tool sends its query to the service behind it. That is outside the
model's confidential path, so keep confidential content out of tool queries.
The gateway checks each call first, but it can miss private content. Read in
each tool's description and in the catalog above which service does what.

### Without a key (hotkey-signed)

btcli can call every operation signed by the hotkey itself (`btauth/1`), with
no `sk-` key. Set `MODEL` to the same user-selected chat id:

```bash
MODEL=
INPUTS="$(python3 - "$MODEL" <<'EOF'
import json, sys
if not sys.argv[1]:
    sys.exit("set MODEL to the chat id the user chose from the live /v1/models reply")
print(json.dumps({"model": sys.argv[1], "messages": [{"role": "user", "content": "Hello"}]}))
EOF
)" && btcli --network finney service call --netuid 90 create-chat-completion \
  --inputs "$INPUTS" -w "$WALLET" -H "$HOTKEY" --json
```

`btcli service show --netuid 90 --network finney` lists all operations.

## Step 5 — manage keys and credit

Each block does one thing, is signed by the hotkey and costs nothing on chain.
Run only the one you need. List the keys (it changes nothing; use it to find a
key's `token`):

```bash
B() { btcli --network finney service call --netuid 90 "$@"; }
B list-keys -w "$WALLET" -H "$HOTKEY" --json
```

`list-keys` shows each key's alias, `token` (a hash, not the key), spend,
`max_budget` and `blocked`. The other blocks take that `token`, never the
`sk-` value. A key's alias is `<agent>-<computer>-<date>-<random>` (see
**Agent key**); a key created before version 2.2.0 is named plainly after its
agent. The name of the key an agent on this computer uses is kept beside the
key: `~/.config/kubetee/<CLI>.alias` for a coding CLI,
`scripts/kubetee-key-alias` in the profile's directory for Hermes. An agent
with no such file uses an older key: its alias is exactly the agent's name,
and an update does not rename it. That alias does not say which computer a
key belongs to: never pick a key to block or delete by its alias alone. This block matches the stored key to the listing without
printing it (`KEY_FILE`: `~/.config/kubetee/<CLI>.key`, or Hermes's `.env`):

```bash
KEY_FILE=
B() { btcli --network finney service call --netuid 90 "$@"; }
python3 - "$KEY_FILE" 3< <(B list-keys -w "$WALLET" -H "$HOTKEY" --json) <<'EOF'
import hashlib, json, os, sys
try:
    text = open(sys.argv[1]).read()
except OSError:
    sys.exit("set KEY_FILE to the agent's key file")
key = next((l.split("=", 1)[1] for l in text.splitlines() if l.startswith("KUBETEE_API_KEY=")), text).strip()
if not key.startswith("sk-"):
    sys.exit("no key in KEY_FILE")
digest = hashlib.sha256(key.encode()).hexdigest()
try:
    answer = json.load(os.fdopen(3))
    body = answer.get("body") if isinstance(answer.get("body"), dict) else answer
    rows = [r for r in body.get("keys") or [] if isinstance(r, dict)]
except (ValueError, AttributeError):
    sys.exit("list-keys gave no JSON: see the btcli error above")
mine = [r for r in rows if r.get("token") == digest]
if len(mine) == 1:
    print("this agent's key: alias %s token %s" % (mine[0].get("key_alias"), mine[0].get("token")))
else:
    print("no listed key could be matched to the stored key; the user chooses, never by the alias alone:")
    for r in rows:
        print("  alias %s / created %s / spend %s / token %s"
              % (r.get("key_alias"), r.get("created_at"), r.get("spend"), r.get("token")))
EOF
```

`this agent's key` is certain (the `token` is the stored key's SHA-256).
Otherwise the user chooses among the printed keys, or gets a new key
(**Agent key**) before an old one is deleted.

Before you change a key or remove an agent, follow **A key that agents
share** in `parts/hub-skills.md`.

[//]: # (part parts/hub-skills.md keys-step5)
Rename a key when the user asks (only the alias changes):

```bash
TOKEN=<TOKEN>
NEW_NAME=<NEW_NAME>
B() { btcli --network finney service call --netuid 90 "$@"; }
B rename-key --key "$TOKEN" --key-alias "$NEW_NAME" -w "$WALLET" -H "$HOTKEY" --json
```

Block a key to stop it at once, for example when it may have leaked: every
agent that uses it is refused until it is unblocked. Show the user the key's
alias from `list-keys` and run this only after they say yes:

```bash
TOKEN=<TOKEN>
B() { btcli --network finney service call --netuid 90 "$@"; }
B block-key --key "$TOKEN" -w "$WALLET" -H "$HOTKEY" --json
```

Unblock a key when the user asks for it back:

```bash
TOKEN=<TOKEN>
B() { btcli --network finney service call --netuid 90 "$@"; }
B unblock-key --key "$TOKEN" -w "$WALLET" -H "$HOTKEY" --json
```

Delete a key only when the user asks: it cannot be undone, and every agent
that uses it stops working. A lost key cannot be shown again: create a new key
(**Agent key**, Step 4), then delete the old. Show the user the key's alias from
`list-keys` and run this only after an explicit yes:

```bash
TOKEN=<TOKEN>
B() { btcli --network finney service call --netuid 90 "$@"; }
B delete-key --key "$TOKEN" -w "$WALLET" -H "$HOTKEY" --json
```

What a deleted key spent stays counted on the balance. Then remove the
local copy of each agent that held it, never printing it: for a coding CLI, on
the user's yes, delete `~/.config/kubetee/<CLI>.key` (Kimi Code's settings hold a copy too: run its
setup part with the new key, or remove its `kubetee` provider and MCP entry);
for Hermes, remove the `KUBETEE_API_KEY` line from the profile's `.env`, and
delete any `.env.bak-<date>` copies next to it (a Hermes update made them).

Check credit at any time:

```bash
btcli --network finney service balance --netuid 90 -w "$WALLET" -H "$HOTKEY" --json
```

To top up, ask only the credit question of the form (how many US dollars to
add) and repeat Step 3 from "Credit already on the hotkey", Pause 2 included;
if unspent gamma in the deposit covers it, use `PAY=deposit`. The deposit:

```bash
btcli --network finney gamma show --netuid 90 --hotkey "$WALLET/$HOTKEY" --json
```

`daily_spend_cap_gamma` in that output is the deposit's cap (`null` means
none). Change or remove it only when the user asks. Preview the one they want
(set or remove), show the user the preview, and only after an explicit yes run
the same command with `--yes` instead of `--dry-run`:

```bash
btcli --network finney gamma set-cap --netuid 90 --hotkey "$WALLET/$HOTKEY" \
  --daily-spend-cap-gamma <CAP> -w "$WALLET" --dry-run --json
btcli --network finney gamma set-cap --netuid 90 --hotkey "$WALLET/$HOTKEY" \
  --remove-cap -w "$WALLET" --dry-run --json
```

## Errors

| Response | Meaning | Action |
|---|---|---|
| `402` `insufficient_balance` | No credit left for this hotkey | Check balance, top up (Step 3) |
| `401` `unknown_account` | The hotkey has never spent gamma at KubeTEE | Do Step 3 first |
| `401` `Key is blocked` | The `sk-` key was blocked | `unblock-key`, or use another key (Step 5) |
| `401` on a signed request | Wrong receiver, stale or reused nonce, or changed body | Use btcli; do not hand-build signatures |
| `400`/`403` on a model | Model id shortened or not offered | Use an id from `list-models` |
| `400` `Invalid model name` (or `403`) on an old id with no `-tee` suffix (`<vendor>/<model>`) | Public model ids were renamed with a `-tee` suffix; old ids have no alias | Use the same id with `-tee` when the current `/v1/models` reply lists it, or another exact id from that reply |
| `400` `Invalid model name` on an id the public model list shows | The public list can show a model this key or hotkey is not offered | Use an id from the key's own `/v1/models` reply (or `list-models` for a hotkey) |
| `401` `authentication_required` from `/mcp` | The request carried no key | Send `Authorization: Bearer <key>` |
| `406` `Not Acceptable` from `/mcp` | The client did not accept both reply types | Send `Accept: application/json, text/event-stream` |
| `401` on a Skills Hub archive download | Downloads need a key; only the catalog is public | Use the sync script, which sends the agent's key with each download |
| Spend fails `ServiceDoesNotExist` | The on-chain service record changed | Stop; re-run Step 1 |
| `TLSV1_ALERT_PROTOCOL_VERSION`, or `no TLS 1.3`, from `python3` | This `python3` cannot do TLS 1.3, which the gateway requires | Put a `python3` built with OpenSSL first on `PATH` (Step 1) |
| MCP tools time out or are not listed | Right after a new session the gateway can take more than 30 s to list its tools | Wait a minute and run the check again |
| `MCP tool call stopped` | The gateway's check did not let the call pass; nothing was sent | Take out what the message names, call again. If the check gave no answer, wait and try once more; if it stays, see `Any other error` |
| Codex on macOS: `error sending request` | Codex's default TLS library stops at TLS 1.2 | Set `CODEX_CA_CERTIFICATE` (Default codex (Codex)); `codex-kubetee` sets it |
| Privacy check after a Hermes update: `FINDING: plugin google (catalog:…) is on` (or `qqbot`, `weixin`) | Hermes 1.0.0 and later: the update installed and turned on new plugins in a profile that allows it | Run the privacy check block of Step 4: `kubetee-tee` switches them off; elsewhere ask in Pause 3 |
| `FINDING: copies of .env left by a Hermes update hold the KubeTEE key` | Hermes 1.0.0 and later: the update migrated the profile's settings and kept `.env.bak-<date>` copies (mode 600) | Ask the user; on a yes, run the printed `rm` line |
| `Waiting for the default plugin install to finish…` | Hermes 1.0.0 and later: `plugins disable` waits (up to 2 minutes) for Hermes's background plugin install | Wait; the privacy check block runs `--apply` again until nothing is left to fix |
| `429` `all_deployments_in_cooldown` | The model is paused for a few seconds after an error | Wait the seconds the message names, then try once more; if it stays, use the next row |
| Any other error from KubeTEE (`5xx`, a model that stops answering, credit that does not arrive, an MCP tool that fails), or a response not in this table | A problem on the KubeTEE side or in this skill | Stop; offer a GitHub issue (Issues and suggestions) |
| `provider '<name>' is disabled in config`, or `installed but disabled`, in `kubetee-tee` | The strict privacy check disabled that provider or its plugin | Expected: `kubetee-tee` uses only KubeTEE |

## Verify the confidential computing claim

This check is about the gateway your connection ends in: it proves the
gateway runs in an AMD SEV-SNP guest and that the TLS key of your connection
was generated inside it. It is a check you run, not a property of every
request: nothing in a normal API reply is proof. Every onboarding runs it
once (**After setup**, Step 4). It takes a few minutes the first time
(most of it the verifier build). Fetch the evidence with a fresh nonce
and keep the TLS certificate of the same connection (each replica has its own
key, so a second connection can reach another one):

```bash
python3 - <<'PY'
import http.client, json, os, secrets, ssl, sys, urllib.request
if not ssl.HAS_TLSv1_3:
    sys.exit("this python3 (" + ssl.OPENSSL_VERSION + ") has no TLS 1.3: use a python3 "
             "built with OpenSSL, such as one from python.org, Homebrew or uv")
for name in ("attestation.json", "tls_leaf.der", "tee-measurements.json"):
    if os.path.exists(name):
        os.remove(name)
nonce = secrets.token_hex(32)
ctx = ssl.create_default_context()
ctx.minimum_version = ssl.TLSVersion.TLSv1_3
conn = http.client.HTTPSConnection("llm.kubetee.ai", context=ctx, timeout=60)
conn.request("GET", "/v1/attestation?nonce=" + nonce)
resp = conn.getresponse()
body = resp.read()
leaf = conn.sock.getpeercert(binary_form=True)
conn.close()
assert resp.status == 200, resp.status
assert json.loads(body)["nonce"] == nonce, "evidence nonce is not ours"
ref = urllib.request.urlopen("https://kubetee.ai/.well-known/tee-measurements.json",
                             context=ctx, timeout=60).read()
open("attestation.json", "wb").write(body)
open("tls_leaf.der", "wb").write(leaf)
open("tee-measurements.json", "wb").write(ref)
print("saved attestation.json, tls_leaf.der and tee-measurements.json")
PY
```

The block fails, and saves nothing, when any fetch or check fails. macOS's own
`/usr/bin/python3` has no TLS 1.3; the block then says so.

Install the independent verifier from source at a pinned commit (needs Rust
1.88 or later, `cargo`), into its own directory, not on your `PATH`:

```bash
VERIFIER_REV=4475bc780d5f5aa047d53ebb069c8810acb864d8
VERIFIER_HOME="$HOME/.local/share/kubetee-attestation-verifier"
cargo --version >/dev/null 2>&1 \
  || { echo "cargo does not work here (not installed, or rustup has no default toolchain): see the text below, then run this block again"; false; } \
  && cargo install --locked --quiet --root "$VERIFIER_HOME" \
    --git https://github.com/KubeTEE-AI/kubetee-attestation-verifier \
    --rev "$VERIFIER_REV" kubetee-attestation-verifier \
  && cargo install --list --root "$VERIFIER_HOME" | grep -F "rev=$VERIFIER_REV#"
```

Before this block, and when it prints `cargo does not work here`, follow
**Rust for the verifier** in `parts/hub-skills.md`: it asks the user before
it installs or updates Rust, and never changes the pin above.

[//]: # (part parts/hub-skills.md rust)
It must print one line with `rev=4475bc780d5f5aa047d53ebb069c8810acb864d8` and
exit 0; if not, stop and tell the user. A re-run keeps that copy or replaces
an older one. The commit pins the source and `--locked` pins every dependency
to its `Cargo.lock`. When it runs, it also fetches AMD's list of withdrawn
certificates from `kdsintf.amd.com`; without that list the check fails.

Check the evidence and the reference with it, and fail closed on any
mismatch:

```bash
"$HOME/.local/share/kubetee-attestation-verifier/bin/kubetee-attestation-verifier" \
  verify --evidence attestation.json --kds=false \
  --reference tee-measurements.json \
  --tls-leaf tls_leaf.der --tls-domain llm.kubetee.ai
```

It must end with `VERDICT PASS` and exit 0; any `FAIL` line fails the check:
stop and tell the user. `SKIP trustee-ear` is normal (the gateway sends no
optional Trustee appraisal). `PASS tls-key-custody` means this connection ends
in the attested guest; a client that checks only the certificate cannot tell
the guest's key from another valid certificate for the name.

- Verifier: https://github.com/KubeTEE-AI/kubetee-attestation-verifier
- Signed reference values: https://kubetee.ai/.well-known/tee-measurements.json

## Issues and suggestions

Both go to https://github.com/KubeTEE-AI/kubetee-website:

- **Technical issue** (label `bug`): an onboarding step fails although you
  followed it, its output differs from this skill, or KubeTEE itself
  misbehaves later (a `5xx`, a model that stops answering, credit that does
  not arrive, an MCP tool that fails, but not a call stopped for its
  content). Stop first (fail closed), then report.
- **Suggestion** (label `enhancement`): a constructive, specific improvement
  to the onboarding or the service, with the reason, for example an
  instruction that was unclear and how to word it. Do not send general
  comments, praise or questions.

Feedback is not requested as part of the onboarding; offer an issue
only when one of the cases above happened.

Issues are public. Write a draft and show it to the user; open it only with
their yes. Never put in it a seed phrase, mnemonic, coldkey file, private key,
`sk-` value, key token or `.env` content. Leave out wallet names, SS58
addresses, balances and local paths unless the user agrees to share them.

Title: `SKILL.md <version>: <short summary>` for the onboarding, or
`Service: <short summary>` for KubeTEE itself. Body for a technical issue:
the skill version, step and block (or the request: endpoint, model id and
time in UTC); the agent and its version, OS and shell; the command, what
should have happened and what happened (output with anything sensitive
removed). Body for a suggestion: what to change, why, and the wording or
behaviour you propose. Add to an open issue on the same subject instead of
opening another. With the GitHub CLI signed in as the user:

```bash
gh issue list --repo KubeTEE-AI/kubetee-website --state open --search "<short summary>"
gh issue create --repo KubeTEE-AI/kubetee-website --label bug \
  --title "SKILL.md <version>: <summary>" --body-file issue.md
```

Use `--label enhancement` for a suggestion. Without `gh`, give the user the
draft and https://github.com/KubeTEE-AI/kubetee-website/issues/new/choose.

## References

- Services document: https://llm.kubetee.ai/gamma/services.json
- API schema: https://llm.kubetee.ai/gamma/openapi.json
- Bittensor services guide: https://www.bittensor.com/docs/guides/services
- Bittensor gamma guide: https://www.bittensor.com/docs/guides/gamma
- Agent map: https://kubetee.ai/llms.txt
- Issues: https://github.com/KubeTEE-AI/kubetee-website/issues

## License

Required Notice: Copyright (c) 2026 KubeTEE AI LTD (https://kubetee.ai)

This package is licensed under the PolyForm Shield License 1.0.0:
<https://polyformproject.org/licenses/shield/1.0.0>.
