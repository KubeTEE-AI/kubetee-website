# KubeTEE onboarding: Kimi Code

Part of the KubeTEE onboarding skill, version 2.2.18 (https://kubetee.ai/SKILL.md).
Do not start here. Start at `SKILL.md`: its Step 0 downloaded this file and
checked its SHA-256, and its **Rules for the agent following this skill**
apply to every block below. A section named here that is not in this file is
in `SKILL.md` (Steps 0, 1, 4 and 5, **Agent key (all agents)**, **Model
choices (all agents)**, **Other agents**, Errors) or in another part:
`parts/first-time.md` (the form, the three pauses, Steps 2 and 3),
`parts/hub-skills.md` (the Hub sync script, the key choice), `parts/coding-clis.md` (what the
four coding CLIs share) and one file per agent.

Run **Set up: Step 4, the parts every coding CLI runs** in `parts/coding-clis.md` as this file tells you to.

## Set up: Step 4 for Kimi Code

[//]: # (begin setup)
### Kimi Code

Kimi Code 2.9.0 was tested. Parts: the shared order above with
`CLI=kimi-code`; the setup part is **Default kimi (Kimi Code)** or
**kimi-kubetee launcher (Kimi Code)**. Model aliases are `kubetee/<model id>`.

Both setups give the model every MCP tool with each request. Kimi Code can
also load tool definitions on demand, but through the gateway a definition
loaded that way does not reach the model, which then cannot call the tool: so
the model entries this skill writes do not claim that ability
(`dynamically_loaded_tools`). Tell the user the cost in one sentence: every
request carries the definitions of all KubeTEE tools, about 33,000 more input
tokens when measured; after the first request of a session the gateway
reported most of them as cached input, which the public model list prices
lower.

#### Recommended model (Kimi Code)

Kimi Code is built for the Kimi models, so this skill recommends one for it:
strongly, and only as a recommendation. The model is chosen by rule from the
live list, never by a name written here: among the chat models whose id
starts with `moonshotai/` and ends in `-tee`, the "pro" one with the newest
version. The block reads the public model list (no key, no credit) and
prints `KIMI RECOMMENDED: <id>`, or `KIMI RECOMMENDED: none` when no model
matches (then recommend nothing):

```bash
python3 - <<'EOF'
import json, re, ssl, urllib.request
ctx = ssl.create_default_context()
ctx.minimum_version = ssl.TLSVersion.TLSv1_3
try:
    with urllib.request.urlopen("https://llm.kubetee.ai/public/model_hub", timeout=60, context=ctx) as r:
        rows = json.load(r)
except (OSError, ValueError) as e:
    rows = []
    print("cannot read the public model list (%s)" % str(e)[:120])
ids = [r.get("model_group") for r in rows if isinstance(r, dict) and r.get("mode") in (None, "chat")]
def version(i):  # the numbers of the model name, as a tuple: a higher version sorts first
    return tuple(int(n) for n in re.findall(r"\d+", i.split("/", 1)[1]))
pro = [i for i in dict.fromkeys(ids) if isinstance(i, str) and i.startswith("moonshotai/") and i.endswith("-tee")
       and "pro" in re.split(r"[-_.]", i.split("/", 1)[1])]
print("KIMI RECOMMENDED:", max(pro, key=version) if pro else "none")
EOF
```

How to use it, one question at a time:

- **First setup, Kimi Code is the only agent chosen.** The Model card says
  first: **"Kimi Code is built for the Kimi models: `<id>` is recommended."**
  The recommended id is the first answer; the other ids follow as printed.
- **First setup, Kimi Code with other agents.** Ask the Model card as usual
  (one model for every agent). If the answer is not the recommended id, ask
  one more card: **"Kimi Code is built for the Kimi models: `<id>` is
  recommended. Which model for Kimi Code?"** The first answer is the
  recommended id, the second the model the user just chose, then the others.
  The answer is Kimi Code's `MODEL`; the other agents keep theirs.
- The answers stay the model ids themselves, with size and price as printed.
  Do not add a word such as "recommended" to an answer: the recommendation is
  in the question's text.
- **The user picks another model.** Say once: **"Kimi Code works best with
  `<id>`. I will set it up with `<chosen id>` as you asked."** Then accept the
  choice; never override it.
- **An update, or a setup that already has a model for Kimi Code.** Keep the
  stored model. Do not ask this question and do not change the selection;
  mention the recommendation only if the user asks which model to use.
- `KIMI RECOMMENDED: none`: ask the Model card as usual and recommend
  nothing.

#### Default kimi (Kimi Code)

This adds a `kubetee` provider, its models and the MCP server to
`~/.kimi-code` (or `$KIMI_CODE_HOME`), makes the saved model the default and
sets `telemetry = false`; the rest stays, and old files are kept once as
`*.before-kubetee`. It also sets `startup_wait_ms = 90000` under `[mcp]`, only
when the user's config sets no `startup_wait_ms`: Kimi Code then waits for
the MCP tool lists before a session starts, at most 90 seconds, in place of 2
seconds. It is one setting for all the user's MCP servers; a value the user
set is never changed. Tell the user the line the block prints about it. Like Kimi's own login, it writes the key into
`config.toml` and `mcp.json` (mode 600): tell the user, and run it again after
a new key.

```bash
python3 - "${KIMI_CODE_HOME:-$HOME/.kimi-code}" <<'EOF'
import json, os, re, shutil, sys
kdir = sys.argv[1]
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
def saved(name):
    with open(os.path.join(conf, "kimi-code." + name)) as f:
        return f.read().strip()
key, model, effort, info = saved("key"), saved("model"), saved("effort"), json.loads(saved("info.json"))
if model not in info:
    sys.exit("model not available to this key: " + model)
os.makedirs(kdir, exist_ok=True)
def backup(path):
    if os.path.exists(path):
        with open(path) as f:
            text = f.read()
        if "llm.kubetee.ai" not in text and not os.path.exists(path + ".before-kubetee"):
            shutil.copy2(path, path + ".before-kubetee")
            os.chmod(path + ".before-kubetee", 0o600)
            print("kept the old file as", path + ".before-kubetee")
        return text
    return ""
def write(path, text):
    fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(path + ".new", path)
path = os.path.join(kdir, "config.toml")
text = backup(path)
# Drop the tables an earlier run wrote (provider kubetee, models kubetee/...),
# keep everything else as it is.
ours = re.compile(r'\[(providers\.kubetee|models\."kubetee/[^"]*")(\]|\.)')
kept, skip = [], False
for line in text.splitlines():
    if re.match(r"\s*\[", line):
        skip = bool(ours.match(line.strip()))
    if not skip:
        kept.append(line)
text = "\n".join(kept)
first = re.search(r"(?m)^\s*\[", text)
head, rest = (text[:first.start()], text[first.start():]) if first else (text, "")
head = re.sub(r"(?m)^(default_model|telemetry)\s*=.*\n?", "", head).strip("\n")
alias = lambda name: json.dumps("kubetee/" + name)
out = ["default_model = " + alias(model), "telemetry = false"] + ([head] if head else []) + [""]
if rest.strip():
    out += [rest.strip("\n"), ""]
# How long a session waits for the MCP tool lists before it starts (Kimi Code's default is 2 s). Set only
# when the user's config says nothing about it; a value of theirs is never changed.
WAIT = "startup_wait_ms = 90000  # set by the KubeTEE skill: wait for the MCP tool lists, at most 90 s"
body = "\n".join(out)
table = re.search(r"(?m)^[ \t]*\[mcp\][ \t]*(#.*)?$", body)
theirs = re.search(r"(?m)^[ \t]*startup_wait_ms[ \t]*=[ \t]*([^#\n]*)",
                   re.split(r"(?m)^[ \t]*\[", body[table.end():], maxsplit=1)[0]) if table else None
if theirs is None:
    theirs = re.search(r"(?m)^[ \t]*mcp\.startup_wait_ms[ \t]*=[ \t]*([^#\n]*)", head)
if theirs is not None:
    said = "startup_wait_ms is already %s in this config: left as it is" % theirs.group(1).strip()
elif re.search(r"(?m)^[ \t]*mcp[ \t]*=", head) or re.search(r"(?m)^[ \t]*mcp\.", head):
    said = "this config sets [mcp] in a form this skill does not edit: startup_wait_ms was not set"
elif table:
    out = (body[:table.end()] + "\n" + WAIT + body[table.end():]).split("\n")
    said = "set startup_wait_ms = 90000 under [mcp]: a session now waits for the MCP tool lists, at most 90 s (it was 2 s)"
else:
    out += ["[mcp]", WAIT, ""]
    said = "set startup_wait_ms = 90000 under [mcp]: a session now waits for the MCP tool lists, at most 90 s (it was 2 s)"
out += ["[providers.kubetee]", 'type = "openai"', 'base_url = "https://llm.kubetee.ai/v1"',
        "api_key = " + json.dumps(key), ""]
for name, i in sorted(info.items()):
    # No "dynamically_loaded_tools": through the gateway a tool definition loaded on demand does not reach the
    # model, so every tool is declared with the request.
    caps = ["thinking", "tool_use"] + (["image_in"] if i["vision"] else [])
    out += ["[models.%s]" % alias(name), 'provider = "kubetee"', "model = " + json.dumps(name),
            "max_context_size = %d" % i["context"],
            "capabilities = " + json.dumps(caps),
            "support_efforts = " + json.dumps(i["efforts"]),
            "default_effort = " + json.dumps(effort), ""]
write(path, "\n".join(out))
print("Kimi Code settings written to", path)
print("MCP wait:", said)
path = os.path.join(kdir, "mcp.json")
text = backup(path)
try:
    mcp = json.loads(text) if text.strip() else {}
except ValueError:
    sys.exit(path + " is not valid JSON: ask the user to fix it first")
# The gateway can take over 30 s to list its tools (Kimi Code's default wait).
mcp.setdefault("mcpServers", {})["kubetee"] = {
    "url": "https://llm.kubetee.ai/mcp", "headers": {"Authorization": "Bearer " + key},
    "startupTimeoutMs": 90000}
write(path, json.dumps(mcp, indent=2) + "\n")
print("other MCP servers (outside services):", " ".join(sorted(set(mcp["mcpServers"]) - {"kubetee"})) or "none")
EOF
```

Tell the user which other MCP servers Kimi Code still has (each is an outside
service), and that `WebSearch` and `FetchURL` stay on in the default agent
(`FetchURL` fetches pages from this computer, or through Moonshot's service
when the user is logged in to Kimi). Then run **KubeTEE skills (coding CLIs)**
and the check with `MODE=default`.

#### kimi-kubetee launcher (Kimi Code)

This saves `~/.local/bin/kimi-kubetee` and its home `~/.kimi-code-kubetee`
(`KIMI_CODE_HOME`). The key goes into that home's `config.toml` and `mcp.json`
(mode 600), not into the environment: Kimi Code passes its whole environment
to every command it runs. Run this block again after a new key. Confidential
mode is always on:

- only the `kubetee` provider and MCP server, the skills in its home
  (`--skills-dir`), and Kimi Code's own tools without `WebSearch` and
  `FetchURL`;
- telemetry, update checks, the feedback survey, the plugin marketplace and
  Kimi's own service (`api.kimi.ai`) off; earlier plugins in that home are
  moved aside;
- it refuses a project with its own MCP servers or permission rules
  (`.mcp.json` at the repository root, `.kimi-code/mcp.json`,
  `.kimi-code/local.toml`): once trusted, such a server could get the key and
  such rules could turn off approvals;
- a session waits for the KubeTEE tool list before it starts, at most 90
  seconds (`[mcp] startup_wait_ms`; Kimi Code's default is 2 seconds). Where
  the list is fast the start is not slower;
- `login`, `upgrade`, `web`, `rc`, `acp`, `app`, `vis`, `migrate`,
  `import-sessions` (it reads `~/.claude`) and `provider` other than `provider
  list` (it can add providers) are refused. `session`, `fork`, `export` and
  `doctor` only read or copy this home's files and start no model.

Each model appears once per effort, as `kubetee/<id>:<effort>`, so the
launcher picks the effort with `-m`.

```bash
python3 - <<'EOF'
import json, os, shutil, sys
home = os.path.expanduser("~")
conf = os.path.join(home, ".config", "kubetee")
def saved(name):
    with open(os.path.join(conf, "kimi-code." + name)) as f:
        return f.read().strip()
key, model, info = saved("key"), saved("model"), json.loads(saved("info.json"))
if model not in info:
    sys.exit("model not available to this key: " + model)
kh = os.path.join(home, ".kimi-code-kubetee")
os.makedirs(kh, exist_ok=True)
def set_aside(path):
    """Move a file or directory this skill did not write out of the way, once."""
    if not os.path.lexists(path):
        return
    if os.path.isfile(path):
        with open(path, errors="replace") as f:
            if "llm.kubetee.ai" in f.read():
                return
    if os.path.lexists(path + ".before-kubetee"):
        sys.exit("%s was not written by this skill and %s.before-kubetee exists: "
                 "ask the user what to keep" % (path, path))
    os.rename(path, path + ".before-kubetee")
    print("moved", path, "to", path + ".before-kubetee")
for name in ("config.toml", "mcp.json", "plugins"):
    set_aside(os.path.join(kh, name))
def write(path, text):
    fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(path + ".new", path)
out = ["# Written by the KubeTEE skill (kimi-kubetee, confidential mode).",
       "# Running the skill again rewrites this file.",
       "default_model = " + json.dumps("kubetee/%s:%s" % (model, saved("effort"))),
       "telemetry = false", "disable_feedback_survey = true", "",
       "[providers.kubetee]", 'type = "openai"', 'base_url = "https://llm.kubetee.ai/v1"',
       "api_key = " + json.dumps(key), "",
       "[workspace]", "require_trust = true", "",
       # A session waits for the KubeTEE tool list before it starts, at most 90 s (Kimi Code's default is 2 s).
       "[mcp]", "startup_wait_ms = 90000", "",
       "[tools]",
       "enabled = " + json.dumps(["Agent", "AgentSwarm", "AskUserQuestion", "Bash", "CreateGoal", "CronCreate", "CronDelete", "CronList", "Edit", "ExitPlanMode", "GetGoal", "Glob", "Grep", "NotifyUser", "Read", "ReadMediaFile", "SetGoalBudget", "Skill", "TaskList", "TaskOutput", "TaskStop", "TodoList", "UpdateGoal", "WaitFor", "Write", "mcp__kubetee__*"]),
       'disabled = ["WebSearch", "FetchURL"]', ""]
for name, i in sorted(info.items()):
    # No "dynamically_loaded_tools": through the gateway a tool definition loaded on demand does not reach the
    # model, so every tool is declared with the request.
    caps = ["thinking", "tool_use"] + (["image_in"] if i["vision"] else [])
    for e in i["efforts"]:
        out += ["[models.%s]" % json.dumps("kubetee/%s:%s" % (name, e)), 'provider = "kubetee"',
                "model = " + json.dumps(name), "display_name = " + json.dumps("%s (%s)" % (name, e)),
                "max_context_size = %d" % i["context"],
                "capabilities = " + json.dumps(caps),
                "support_efforts = " + json.dumps(i["efforts"]), "default_effort = " + json.dumps(e), ""]
write(os.path.join(kh, "config.toml"), "\n".join(out))
write(os.path.join(kh, "mcp.json"), json.dumps({"mcpServers": {"kubetee": {
    "url": "https://llm.kubetee.ai/mcp", "headers": {"Authorization": "Bearer " + key},
    "startupTimeoutMs": 90000}}}, indent=2) + "\n")
print("kimi-kubetee settings written to", kh)
EOF
rc=$?
L="$HOME/.local/bin/kimi-kubetee"
mkdir -p "$HOME/.local/bin"
if test "$rc" -ne 0; then
  false
elif test -e "$L" && ! sed -n 2p "$L" | grep -q '^# kubetee-launcher ' && test -e "$L.before-kubetee"; then
  echo "$L was not written by this skill and $L.before-kubetee exists: ask the user"; false
else
if test -e "$L" && ! sed -n 2p "$L" | grep -q '^# kubetee-launcher '; then
  mv "$L" "$L.before-kubetee" && echo "moved your old $L to $L.before-kubetee"
fi
cat > "$L.new" <<'EOF'
#!/bin/sh
# kubetee-launcher 2.2.18 kimi-code
# Kimi Code on KubeTEE, confidential, home ~/.kimi-code-kubetee.
if [ -z "${BASH_VERSION:-}" ]; then exec bash -p "$0" "$@"; fi  # sh is not bash here, and "hash -p" needs it
set -eu
conf="$HOME/.config/kubetee"
home="$HOME/.kimi-code-kubetee"
if ! test -s "$conf/kimi-code.key"; then
  echo "kimi-kubetee: no key in $conf/kimi-code.key" >&2
  exit 1
fi
model="${KUBETEE_MODEL:-$(cat "$conf/kimi-code.model")}"
effort="${KUBETEE_EFFORT:-$(cat "$conf/kimi-code.effort")}"
case "$model" in ""|*[!A-Za-z0-9._:/-]*) echo "kimi-kubetee: unusable model id: $model" >&2; exit 1 ;; esac
case "$model" in *-tee) ;; *) echo "kimi-kubetee: confidential mode requires a model id ending in -tee; refusing $model" >&2; exit 1 ;; esac
case "$effort" in
  low|medium|high|max) ;;
  *) echo "kimi-kubetee: effort must be low, medium, high or max" >&2; exit 1 ;;
esac
case "${1:-}" in
  login|upgrade|update|web|rc|remote|acp|app|install-desktop|vis|migrate|import-sessions)
    echo "kimi-kubetee: 'kimi $1' is not available in confidential mode; use plain kimi" >&2
    exit 1 ;;
esac
# A trusted project's own MCP servers can be handed the key, and its own
# permission rules can turn off approvals: refuse such projects.
refuse_project() {
  d="$(cd "$1" 2>/dev/null && pwd -P)" || return 0
  root="$(cd "$d" && git rev-parse --show-toplevel 2>/dev/null)" || root="$d"
  for f in "$root/.mcp.json" "$root/.kimi-code/mcp.json" "$d/.kimi-code/mcp.json" \
           "$root/.kimi-code/local.toml" "$d/.kimi-code/local.toml"; do
    if test -e "$f"; then
      echo "kimi-kubetee: $f sets MCP servers or permissions for this project. Not starting here." >&2
      exit 1
    fi
  done
}
refuse_project .
for a in "$@"; do
  if test -d "$a"; then refuse_project "$a"; fi
done
export KIMI_CODE_HOME="$home"
unset KUBETEE_API_KEY
export KIMI_DISABLE_TELEMETRY=1 KIMI_CODE_NO_AUTO_UPDATE=1
export KIMI_CODE_PLUGIN_MARKETPLACE_URL="$home/no-marketplace.json"
# Kimi's own service (banners, client settings) is unused here: point
# Kimi's own service at a closed local port.
export KIMI_CODE_BASE_URL=http://127.0.0.1:9 KIMI_CODE_OAUTH_HOST=http://127.0.0.1:9
unset KIMI_CODE_TRUST_WORKSPACE KIMI_MODEL_NAME KIMI_MODEL_API_KEY KIMI_MODEL_BASE_URL
unset KIMI_API_KEY KIMI_BASE_URL KIMI_OAUTH_HOST
unset KIMI_WEB_SEARCH_BASE_URL KIMI_WEB_SEARCH_API_KEY KIMI_WEB_FETCH_BASE_URL KIMI_WEB_FETCH_API_KEY
unset KIMI_CODE_CUSTOM_HEADERS
unset $(awk 'BEGIN { for (k in ENVIRON) if (k ~ /^OTEL_/) print k }')
# KIMI_BIN: start another Kimi Code program, given by its name on PATH or its path.
if ! bin="$(type -P "${KIMI_BIN:-kimi}")"; then
  echo "kimi-kubetee: Kimi Code is not installed (no '${KIMI_BIN:-kimi}' on PATH): install it, for example with npm install -g @moonshot-ai/kimi-code, then run this again" >&2
  exit 1
fi
# Start exactly that file: bash takes the file of a name from its hash table first and, outside
# posix mode, does not search PATH when that file is gone.
set +o posix
hash -p "$bin" kimi
case "${1:-}" in
  provider)
    if test "${2:-}" != list; then
      echo "kimi-kubetee: only 'kimi provider list' is available in confidential mode; use plain kimi" >&2
      exit 1
    fi
    exec kimi "$@" ;;
  export|fork|session|doctor) exec kimi "$@" ;;
  help) exec kimi --help ;;  # Kimi Code has --help, no help command
esac
exec kimi -m "kubetee/$model:$effort" --skills-dir "$home/skills" "$@"
EOF
chmod 755 "$L.new" && mv "$L.new" "$L"
command -v kimi-kubetee || echo "add ~/.local/bin to PATH"
fi
```

Then run **KubeTEE skills (coding CLIs)** and the check with `MODE=kubetee`.

#### Check and record (Kimi Code)

The call must use Kimi Code's `Read` tool and answer `KubeTEE OK`. The saved
session must name only KubeTEE models, show the MCP tools
(`mcp.tools_discovered`), give them to the model with its first request
(`llm.tools_snapshot`) and offer this skill and the Hub skills;
`kimi-kubetee`'s `provider list` must show only `kubetee`.

Kimi Code starts a conversation after waiting at most 2 seconds for the MCP
tools and goes on listing them in the background. On some computers that
list takes much longer than the short check call, which then ends with no
result for the tools: neither listed nor failed. The block does not fail on
that. With `startup_wait_ms` in the config (written since version 2.2.7) the first
call already waits. For a config without it, or with a lower value of the
user's, the block runs the call once more with Kimi Code's own setting
`KIMI_MCP_STARTUP_WAIT_MS=90000`, for that run only: the session then waits
for the tools, at most 90 seconds, before it starts. The block ends in one of
three ways for the tools: listed (and it says how long that took when it was
slow), failed (with Kimi Code's reason), or not finished in 90 seconds.

```bash
MODE=
case "$MODE" in
  kubetee) KIMI=kimi-kubetee; KH="$HOME/.kimi-code-kubetee" ;;
  default) KIMI=kimi; KH="${KIMI_CODE_HOME:-$HOME/.kimi-code}" ;;
  *) KIMI= ;;
esac
if test -z "$KIMI"; then
  echo "set MODE to kubetee or default"; false
elif test ! -f "$HOME/.config/kubetee/kubetee-record.py"; then
  echo "run KubeTEE skills (coding CLIs) first"; false
else
  D="$(mktemp -d)"
  printf 'KubeTEE OK\n' > "$D/kubetee-check.txt"
  ask() { (cd "$D" && "$@" "$KIMI" -p "Use your Read tool on the file kubetee-check.txt and reply with exactly its content." < /dev/null > "$D/out.txt" 2> /dev/null); }
  judge() {
  python3 - "$D" "$KH" "$MODE" "$1" <<'EOF'
import glob, json, os, re, sys
d, kh, mode, stage = sys.argv[1:5]
WAIT = 90  # seconds: KIMI_MCP_STARTUP_WAIT_MS of the second call, and startupTimeoutMs in mcp.json
reply = open(os.path.join(d, "out.txt")).read().strip()
if not reply:
    sys.exit("check failed, nothing recorded: Kimi Code did not run or gave no answer; run "
             "'%s -p hi' to see why" % ("kimi-kubetee" if mode == "kubetee" else "kimi"))
wires = glob.glob(os.path.join(kh, "sessions", "*", "session_*", "agents", "main", "wire.jsonl"))
if not wires:
    sys.exit("check failed, nothing recorded: no Kimi Code session found in " + kh)
tools, models, servers, skills = [], set(), set(), []
start = listed = failed = given = None
for line in open(max(wires, key=os.path.getmtime)):
    try:
        e = json.loads(line)
    except ValueError:
        continue
    t, ev = e.get("type"), e.get("event") or {}
    if start is None and isinstance(e.get("time"), (int, float)):
        start = e["time"]
    if t == "llm.tools_snapshot" and given is None:  # the tools declared to the model with its first request
        given = sum(1 for x in e.get("tools") or [] if str((x or {}).get("name", "")).startswith("mcp__kubetee__"))
    if e.get("serverName") == "kubetee" and t == "mcp.tools_discovered" and listed is None:
        listed = e.get("time")
    elif e.get("serverName") == "kubetee" and t == "mcp.server_failed":
        failed = re.sub(r"sk-[A-Za-z0-9_-]+", "sk-...", str(e.get("error") or "no reason given"))[:200]
    if t == "context.append_loop_event" and ev.get("type") == "tool.call":
        tools.append(ev.get("name"))
    elif t == "usage.record":  # the alias: kubetee/<id> or kubetee/<id>:<effort>
        models.add(re.sub(r"^kubetee/|:(low|medium|high|max)$", "", str(e.get("model"))))
    elif t == "mcp.tools_discovered":
        servers.add(e.get("serverName"))
    elif t == "profile.bind":
        listing = e.get("systemPrompt", "").split("Current available skills:")[-1]
        skills = re.findall(r"(?m)^- ([a-z0-9][a-z0-9-]*):", listing.split("### Built-in")[0])
if stage == "first" and "kubetee" not in servers and failed is None:
    sys.exit(75)  # the session ended before Kimi Code had a result for the MCP tools: ask once more, waiting
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
took = round((listed - start) / 1000) if isinstance(listed, (int, float)) and start is not None else None
slow = os.path.join(conf, "kimi-code.mcp-slow")
if os.path.lexists(slow):
    os.remove(slow)
ids = set(open(os.path.join(conf, "kimi-code.models")).read().split())
providers = re.findall(r"(?m)^(\S+)\s+type=", open(os.path.join(d, "providers.txt")).read())
reply = reply.splitlines()[-1].lstrip("\u2022 ").strip()  # print mode starts the answer with a bullet
print("reply:", reply or "none", "/ tools used:", " ".join(tools) or "none")
print("models:", " ".join(sorted(models)) or "none", "/ MCP servers with tools:", " ".join(sorted(servers)) or "none")
print("skills:", " ".join(skills) or "none")
print("KubeTEE tools given to the model with its first request:", given if given is not None else "none")
problems = []
if "Read" not in tools or not reply.endswith("KubeTEE OK"):
    problems.append("the Read tool or the reply KubeTEE OK is missing")
if not models or not models <= ids:
    problems.append("a model that is not a KubeTEE model answered")
advice = ("The gateway answers a direct tool list in a few seconds, so the wait is in Kimi Code on this computer: "
          "update Node.js or Kimi Code, then run this check again")
if "kubetee" in servers:
    # Slow: listed only in the call that waited, or after 10 seconds or more in a first call that waited by its config.
    if stage == "waited" or (took is not None and took >= 10):
        fd = os.open(slow, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write("%s\n" % (took if took is not None else ""))
        print("MCP TOOLS SLOW: Kimi Code needed %s to list the KubeTEE tools on this computer. %s"
              % ("%d seconds" % took if took is not None else "a long time",
                 "In a new session the tools may appear only after that time" if stage == "waited" else
                 "A new session waits for them, so it starts that much later"))
    if not given:
        problems.append("the KubeTEE tools were listed but not given to the model, which cannot call them: run "
                        "this CLI's setup part again (Default kimi or the kimi-kubetee launcher), then this check")
elif failed is not None:
    problems.append("Kimi Code could not use the KubeTEE MCP server: " + failed
                    + ((". " + advice) if "imed out" in failed else ""))
else:
    problems.append("Kimi Code did not finish listing the KubeTEE MCP tools in %d seconds, and reported no "
                    "failure. %s" % (WAIT, advice))
if mode == "kubetee" and servers - {"kubetee"}:
    problems.append("another MCP server is on in kimi-kubetee")
if "kubetee" not in skills or len(skills) < 2:
    problems.append("this skill or the Hub skills are missing: run KubeTEE skills (coding CLIs)")
if mode == "kubetee" and providers != ["kubetee"]:
    problems.append("kimi-kubetee has providers other than kubetee: " + " ".join(providers))
if problems:
    try:  # written by Install a missing CLI: the installed version, and the one this skill was tested with
        with open(os.path.expanduser("~/.config/kubetee/kimi-code.cli-version")) as f:
            lines = f.read().splitlines()
        seen, tested = lines[0].split()[:2]
    except (OSError, ValueError, IndexError):
        seen, tested, lines = "", "", []
    note = "" if seen == tested else (" (this is Kimi Code " + seen + "; this skill was tested with " + tested
                                      + ": report both versions)")
    note += "".join(". " + l for l in lines[1:2] if l.startswith("NODE WARNING:"))
    sys.exit("check failed, nothing recorded: " + "; ".join(problems) + note)
EOF
  }
  "$KIMI" provider list < /dev/null > "$D/providers.txt" 2>&1
  ask env
  judge first; ok=$?
  if test "$ok" -eq 75; then
    echo "Kimi Code has no result for the KubeTEE MCP tools yet: asking once more, waiting up to 90 seconds for them"
    ask env KIMI_MCP_STARTUP_WAIT_MS=90000
    judge waited; ok=$?
  fi
  ( if cd "$D"; then rm -f kubetee-check.txt out.txt providers.txt; fi )
  rmdir "$D" 2> /dev/null
  test "$ok" -eq 0 && python3 "$HOME/.config/kubetee/kubetee-record.py" kimi-code "$MODE" "$KH/skills"
fi
```

If the block printed `MCP TOOLS SLOW:`, the check passed. Tell the user that
line in one sentence: Kimi Code's first tool list is slow on this computer,
so a session starts later, or KubeTEE tools may appear some seconds after a
session starts. The time is
kept in `~/.config/kubetee/kimi-code.mcp-slow`.

Tell the user, for `kimi-kubetee`:

- Its own instructions are in `~/.kimi-code-kubetee/AGENTS.md` (written by
  **KubeTEE instructions (coding CLIs)**). It still reads `AGENTS.md`
  (project and `~/.agents/`) as instructions too.
- In `kimi-kubetee -p` Kimi Code runs each tool call straight away and never stops for the user's OK: do not use `-p` on
  files you do not trust. Interactively, shell commands ask first.
- `kimi-kubetee -p` prints the answer on standard output, starting with a
  bullet (`• `), and the model's reasoning on standard error. Kimi Code has no option to turn the reasoning
  off: add `2> /dev/null` to see only the answer.
- A session starts when Kimi Code has the KubeTEE tool list, usually within a
  few seconds. If the list does not come (the gateway does not answer), the
  session starts after 90 seconds without the KubeTEE tools; a refused
  connection or an error does not wait.
- Kimi Code ends a run with `To resume this session: kimi -r <id>`. Plain
  `kimi` opens the user's normal home, where that session does not exist:
  resume with `kimi-kubetee -r <id>`.
- Kimi Code's tools can read the key in its home's `config.toml` and
  `mcp.json`: do not ask it to print its settings; block the key (Step 5) if
  you suspect a leak.
- When Kimi Code asks whether to trust a project, choose **Trust and
  continue**: the launcher already refused projects with their own MCP servers
  or rules.

**Undo (Kimi Code).** `kimi-kubetee`: delete `~/.local/bin/kimi-kubetee` and
`~/.kimi-code-kubetee`. Default `kimi`: restore `config.toml.before-kubetee`
and `mcp.json.before-kubetee` (or remove the `kubetee` provider, models and
MCP entry, and the `startup_wait_ms` line marked `set by the KubeTEE skill`
under `[mcp]`). Then delete the key (Step 5), unless another agent still holds it: **Key choice (all agents)** shows that.

[//]: # (end setup)
