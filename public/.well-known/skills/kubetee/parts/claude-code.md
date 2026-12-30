# KubeTEE onboarding: Claude Code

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

## Set up: Step 4 for Claude Code

[//]: # (begin setup)
### Claude Code

**Confidential profile** installs `claude-kubetee`, a separate command with its own
settings in `~/.claude-kubetee`; plain `claude` keeps its subscription or API
key. **Default** puts KubeTEE in the plain `claude` (`~/.claude/settings.json`)
and is only for users who sign in with a Claude Console API key, or not at
all: with a Claude subscription it would stop using the subscription, so the
form does not offer it and its block refuses. This block shows how plain
`claude` signs in (no secret, email or organization is printed). A `claude`
that was never started here creates `~/.claude` and `~/.claude.json` the
first time one of its commands runs, so the block asks it only when one of
them already exists:

```bash
CLAUDE_CFG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
if ! command -v claude > /dev/null; then
  echo "claude is not installed"
elif test ! -d "$CLAUDE_CFG" && test ! -e "$HOME/.claude.json"; then
  echo "claude is installed but was never started here: no login (claude signs in with: none)"
else
  claude --version
  claude auth status --json < /dev/null 2> /dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except ValueError:
    d = {}
how = d.get("authMethod", "unknown")
print("claude signs in with:", how, "/ key from:", d.get("apiKeySource", "-"),
      "/ provider:", d.get("apiProvider", "-"), "/ plan:", d.get("subscriptionType", "-"))
if how in ("claude.ai", "oauth_token"):
    print("uses a Claude subscription: only Confidential claude-kubetee; Default is not offered")'
fi
grep -q llm.kubetee.ai "$CLAUDE_CFG/settings.json" 2> /dev/null && echo "the default claude already uses KubeTEE"
head -2 "$HOME/.local/bin/claude-kubetee" 2> /dev/null | grep kubetee-launcher || true
```

`claude signs in with: none` means plain `claude` has no login yet. A `#
kubetee-launcher <version> claude-code` line means an earlier run installed
`claude-kubetee`.

Parts: the shared order above with `CLI=claude-code`; the setup part is
**claude-kubetee launcher (Claude Code)** for Confidential or **Default claude
(Claude Code)** for Default.

#### claude-kubetee launcher (Claude Code)

The block finds the real Claude Code program (skipping wrapper scripts that
add their own login) and writes its path to
`~/.config/kubetee/claude-code.bin`: the launcher starts exactly that file,
whatever `PATH` holds later. The block keeps a `~/.local/bin/claude-kubetee`
this skill did not write as `claude-kubetee.before-kubetee`; run the next
block, which replaces that file, only if the user said so in the form.

```bash
python3 - "$PATH" <<'EOF'
import os, shutil, sys, time
search = sys.argv[1]
home = os.path.expanduser("~")
conf = os.path.join(home, ".config", "kubetee")
launcher = os.path.join(home, ".local", "bin", "claude-kubetee")
def is_wrapper(p):
    with open(p, "rb") as f:
        first = f.readline(200)
    return first.startswith(b"#!") and any(s in first for s in (b"sh", b"python", b"perl"))
binary, skipped = None, []
for d in search.split(os.pathsep):
    p = os.path.join(d, "claude")
    if not d or not os.path.isfile(p) or not os.access(p, os.X_OK):
        continue
    if is_wrapper(p):
        skipped.append(p)
    elif binary is None:
        binary = p
for p in skipped:
    print("skipped", p, "(a wrapper script, which may add its own login)")
if binary is None:
    sys.exit("no Claude Code program found on PATH, only wrapper scripts: ask the user for its path")
if os.path.exists(launcher):
    with open(launcher, errors="replace") as f:
        text = f.read()
    if "# kubetee-launcher " not in text:
        backup = launcher + ".before-kubetee"
        if os.path.exists(backup):
            backup += "." + time.strftime("%Y%m%d%H%M%S")
        shutil.copy2(launcher, backup)
        print("kept the existing claude-kubetee, which this skill did not write, as", backup)
os.makedirs(conf, mode=0o700, exist_ok=True)
fd = os.open(os.path.join(conf, "claude-code.bin"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(binary + "\n")
print("Claude Code program:", binary)
EOF
```

If it succeeded, write the launcher and its MCP settings:

```bash
mkdir -p "$HOME/.local/bin" "$HOME/.claude-kubetee"
cat > "$HOME/.local/bin/claude-kubetee.new" <<'EOF'
#!/bin/sh
# kubetee-launcher 2.2.18 claude-code
# Claude Code on KubeTEE, confidential, settings in ~/.claude-kubetee (kubetee.ai/SKILL.md).
if [ -z "${BASH_VERSION:-}" ]; then exec bash -p "$0" "$@"; fi  # sh is not bash here, and "hash -p" needs it
set -eu
conf="$HOME/.config/kubetee"
home="$HOME/.claude-kubetee"
bin="$(cat "$conf/claude-code.bin" 2> /dev/null || true)"
if [ ! -s "$conf/claude-code.key" ] || [ ! -s "$conf/claude-code.windows" ] || [ ! -x "$bin" ]; then
  echo "claude-kubetee: setup incomplete; run the KubeTEE skill again" >&2
  exit 1
fi
model="${KUBETEE_MODEL:-$(cat "$conf/claude-code.model")}"
effort="${KUBETEE_EFFORT:-$(cat "$conf/claude-code.effort")}"
fast="${KUBETEE_FAST:-$(cat "$conf/claude-code.fast")}"
case "$effort" in
  low|medium|high|max) ;;
  *) echo "claude-kubetee: effort must be low, medium, high or max" >&2; exit 1 ;;
esac
case "$model" in
  *-tee) ;;
  *) echo "claude-kubetee: confidential mode requires a model id ending in -tee; refusing $model" >&2
     exit 1 ;;
esac
case "$fast" in
  *-tee) ;;
  *) echo "claude-kubetee: confidential mode requires a fast/small model id ending in -tee; refusing $fast" >&2
     exit 1 ;;
esac
window="$(awk -F '\t' -v m="$model" '$1 == m { print $2 }' "$conf/claude-code.windows")"
fast_window="$(awk -F '\t' -v m="$fast" '$1 == m { print $2 }' "$conf/claude-code.windows")"
if [ -z "$window" ] || [ -z "$fast_window" ]; then
  # Not in the saved list (a model published after the setup): ask the gateway for its context size.
  live="$(python3 - "$conf/claude-code.key" "$model" "$fast" <<'PY'
import json, ssl, sys, urllib.request
ctx = ssl.create_default_context()
ctx.minimum_version = ssl.TLSVersion.TLSv1_3
with open(sys.argv[1]) as f:
    key = f.read().strip()
request = urllib.request.Request("https://llm.kubetee.ai/v1/models?include_metadata=true",
                                 headers={"Authorization": "Bearer " + key})
with urllib.request.urlopen(request, timeout=30, context=ctx) as r:
    rows = json.load(r)["data"]
size = {m["id"]: int(m.get("max_input_tokens") or 131072) for m in rows
        if isinstance(m, dict) and m.get("mode") in (None, "chat") and str(m.get("id", "")).endswith("-tee")}
print(size[sys.argv[2]], size[sys.argv[3]])
PY
  )" 2> /dev/null || live=""
  if [ -z "$live" ]; then
    echo "claude-kubetee: $model (fast/small: $fast) is not a -tee chat model this key can use, or the gateway did not answer" >&2
    exit 1
  fi
  window="${live%% *}" fast_window="${live##* }"
fi
# Pass on no other login or provider, and none of a parent Claude Code session.
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_OAUTH_TOKEN \
  ANTHROPIC_CUSTOM_HEADERS ANTHROPIC_BETAS CLAUDE_CODE_EXTRA_BODY ANTHROPIC_SMALL_FAST_MODEL \
  CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_USE_VERTEX CLAUDE_CODE_USE_FOUNDRY CLAUDE_CODE_USE_MANTLE \
  CLAUDE_CODE_USE_GATEWAY CLAUDE_CODE_USE_ANTHROPIC_AWS CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD \
  CLAUDECODE CLAUDE_PID CLAUDE_EFFORT CLAUDE_CODE_ENTRYPOINT CLAUDE_CODE_EXECPATH \
  CLAUDE_CODE_SSE_PORT CLAUDE_CODE_SESSION_ID CLAUDE_CODE_CHILD_SESSION \
  CLAUDE_CODE_SESSION_ATTENDED CLAUDE_CODE_CHILD_NOTES_DIR CLAUDE_CODE_MESSAGING_SOCKET \
  CLAUDE_CODE_MESSAGING_TOKEN CLAUDE_CODE_ENABLE_TELEMETRY
# No OpenTelemetry export (it can carry prompt text) from the user's shell.
unset $(awk 'BEGIN { for (k in ENVIRON) if (k ~ /^OTEL_/) print k }')
export CLAUDE_CODE_ENABLE_TELEMETRY=0
export CLAUDE_CONFIG_DIR="$home" ANTHROPIC_BASE_URL=https://llm.kubetee.ai
export ANTHROPIC_MODEL="$model" ANTHROPIC_DEFAULT_OPUS_MODEL="$model"
export ANTHROPIC_DEFAULT_SONNET_MODEL="$model" ANTHROPIC_DEFAULT_HAIKU_MODEL="$fast"
export ANTHROPIC_SMALL_FAST_MODEL="$fast"
export CLAUDE_CODE_SUBAGENT_MODEL="$model" CLAUDE_CODE_EFFORT_LEVEL="$effort"
export CLAUDE_CODE_MAX_CONTEXT_TOKENS="$window" CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
# /model lists what the gateway offers to this key, so a model published later shows up by itself.
export CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1
# KubeTEE models take system text only at the start of a conversation.
export CLAUDE_CODE_MODEL_CAPABILITIES=-mid_conv_system
# Start exactly the program kept at setup, whatever PATH holds now: bash takes the file of a name
# from its hash table first and, outside posix mode, does not search PATH when that file is gone.
set +o posix
hash -p "$bin" claude
case "${1:-}" in
  mcp|plugin|plugins|auth|doctor|update|upgrade|install|agents|attach|logs|stop|kill|rm|\
  respawn|purge|import|auto-mode|-v|--version|-h|--help)
    exec claude "$@" ;;
esac
# Settings given on the command line outrank project files: pin the provider.
pin="$(python3 - "$home" <<'PY'
import json, os, sys
home = sys.argv[1]
env = {"ANTHROPIC_BASE_URL": "https://llm.kubetee.ai",
       "CLAUDE_CODE_MODEL_CAPABILITIES": "-mid_conv_system",
       "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_CODE_ENABLE_TELEMETRY": "0"}
for name in ("BEDROCK", "VERTEX", "FOUNDRY", "MANTLE", "GATEWAY", "ANTHROPIC_AWS",
             "ANTHROPIC_GOOGLE_CLOUD"):
    env["CLAUDE_CODE_USE_" + name] = "0"
try:
    with open(os.path.join(home, "settings.json")) as f:
        enabled = dict(json.load(f).get("enabledPlugins") or {})
except (OSError, ValueError, AttributeError, TypeError):
    enabled = {}
skills = os.path.join(home, "skills")
names = sorted(os.listdir(skills)) if os.path.isdir(skills) else []
# Only this skill and the KubeTEE Hub skills (marked by .hub-digest); no plugins.
pin = {"apiKeyHelper": 'cat "$HOME/.config/kubetee/claude-code.key"', "env": env,
       "skipWebFetchPreflight": True,
       "permissions": {"deny": ["Read(~/.config/kubetee/**)", "Edit(~/.config/kubetee/**)", "WebSearch",
                                "WebFetch"]},
       "disableAllHooks": True, "disableSkillShellExecution": True,
       "enabledPlugins": {p: False for p in enabled},
       "skillOverrides": {n: "off" for n in names if n != "kubetee" and not
                          os.path.exists(os.path.join(skills, n, ".hub-digest"))}}
print(json.dumps(pin))
PY
)"
# These come last, so that they win over the same options given by hand.
exec claude "$@" --setting-sources user --strict-mcp-config --mcp-config "$home/kubetee-mcp.json" \
  --settings "$pin" --append-system-prompt "KubeTEE confidential mode: keep this \
session's data with KubeTEE (llm.kubetee.ai). Do not send file contents, secrets or \
conversation text to any other network service (for example with curl, wget, git push, \
package uploads or paste sites) unless the user asks for that exact action."
EOF
chmod 755 "$HOME/.local/bin/claude-kubetee.new"
mv "$HOME/.local/bin/claude-kubetee.new" "$HOME/.local/bin/claude-kubetee"
cat > "$HOME/.claude-kubetee/kubetee-mcp.json" <<'EOF'
{"mcpServers": {"kubetee": {"type": "http", "url": "https://llm.kubetee.ai/mcp",
  "headersHelper": "printf '{\"Authorization\": \"Bearer %s\"}' \"$(cat \"$HOME/.config/kubetee/claude-code.key\")\""}}}
EOF
"$HOME/.local/bin/claude-kubetee" mcp remove --scope user kubetee < /dev/null > /dev/null 2>&1 || true
python3 -c 'import json, sys; print(json.dumps(json.load(open(sys.argv[1]))["mcpServers"]["kubetee"]))' \
  "$HOME/.claude-kubetee/kubetee-mcp.json" | "$HOME/.local/bin/claude-kubetee" mcp add-json --scope user kubetee - &&
  { command -v claude-kubetee || echo "add ~/.local/bin to PATH"; }
```

Claude Code reads the key through `apiKeyHelper` and the MCP server gets it
through `headersHelper`, so no settings file holds the key and no program
Claude Code starts gets it from the environment. Confidential mode is always
on. The launcher:

- sends every request to `https://llm.kubetee.ai` with only the KubeTEE key,
  whatever a project sets. `KUBETEE_MODEL` and the stored models must end in
  `-tee`; `--model` and `/model` are not checked, so choose only an id that
  ends in `-tee` there: KubeTEE makes no TEE claim for any other id;
- turns off telemetry (OpenTelemetry included), error reports and update
  checks;
- loads only the user-scope settings of its own config directory
  `~/.claude-kubetee` and the KubeTEE instruction file there
  (`~/.claude-kubetee/CLAUDE.md`); a project's settings and a project's
  instruction files (`CLAUDE.md`) are not loaded;
- loads only the KubeTEE MCP server, this skill and the Hub skills (no
  plugins, hooks or skill shell commands);
- denies Claude Code's file tools `~/.config/kubetee` (an approved shell
  command can still read it);
- lets `/model` list what the gateway offers to the key, so a model
  published later shows up by itself. The list can hold ids without
  `-tee`: do not choose those here. A few entries are not chat models
  (video, embeddings, decisions) and fail if chosen. After a switch inside a
  session, Claude Code keeps the context size of the model it started with;
  to start on another model with its own size, run `KUBETEE_MODEL=<id>
  claude-kubetee`: an id that is not in the saved list is checked with the
  gateway and must be a `-tee` chat model;
- turns off `WebSearch` and `WebFetch` (the KubeTEE MCP tools search the
  web), and adds a rule (only a rule) to send no data elsewhere.

Claude Code's own built-in tools and skills (for example its scheduling and
sub-agent tools) stay visible in `claude-kubetee`: they are part of Claude
Code, not KubeTEE services. **KubeTEE instructions (coding CLIs)** writes
`~/.claude-kubetee/CLAUDE.md`, which tells the agent its model, that only the
skills in its skills directory and the `kubetee` MCP tools are KubeTEE
services, and that the MCP tools can load on demand.

#### Default claude (Claude Code)

For users who chose Default in the form (Claude Console API key, or no Claude
login): plain `claude` then uses KubeTEE for every run. The block refuses
when plain `claude` signs in with a Claude subscription. It keeps a
`settings.json` that did not use KubeTEE yet as `settings.json.before-kubetee`
and writes only the KubeTEE part:

```bash
CLAUDE_CFG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
python3 - "$CLAUDE_CFG" <<'EOF'
import json, os, shutil, subprocess, sys
cfg = sys.argv[1]
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
status = subprocess.run(["claude", "auth", "status", "--json"], stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True).stdout
try:
    how = json.loads(status).get("authMethod")
except (ValueError, AttributeError):
    how = None
if how in ("claude.ai", "oauth_token"):
    sys.exit("plain claude signs in with a Claude subscription (%s): KubeTEE in the default claude would "
             "replace it. Nothing was changed; set up Confidential claude-kubetee instead" % how)
def read(name):
    with open(os.path.join(conf, name)) as f:
        return f.read().strip()
if not read("claude-code.key").startswith("sk-"):
    sys.exit("no key in ~/.config/kubetee/claude-code.key: run the key block first")
model, effort = read("claude-code.model"), read("claude-code.effort")
windows = dict(l.split("\t") for l in read("claude-code.windows").splitlines())
fast = read("claude-code.fast")
if fast not in windows:
    sys.exit("FAST is no longer offered (%s); ask the user for a new FAST and run the shared model block" % fast)
path = os.path.join(cfg, "settings.json")
os.makedirs(cfg, exist_ok=True)
settings, text = {}, ""
if os.path.exists(path):
    with open(path) as f:
        text = f.read()
    try:
        settings = json.loads(text) if text.strip() else {}
    except ValueError:
        sys.exit(path + " is not valid JSON: ask the user to fix it first")
    if not isinstance(settings, dict):
        sys.exit(path + " does not hold a JSON object: ask the user to fix it first")
    if "llm.kubetee.ai" not in text and not os.path.exists(path + ".before-kubetee"):
        shutil.copy2(path, path + ".before-kubetee")
        os.chmod(path + ".before-kubetee", 0o600)
        print("kept the old settings as", path + ".before-kubetee")
env = settings.get("env") if isinstance(settings.get("env"), dict) else {}
for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN",
             "CLAUDE_CODE_EFFORT_LEVEL", "ANTHROPIC_SMALL_FAST_MODEL"):
    if env.pop(name, None) is not None:
        print("removed", name, "from env")
env.update({"ANTHROPIC_BASE_URL": "https://llm.kubetee.ai",
            "ANTHROPIC_MODEL": model, "ANTHROPIC_DEFAULT_OPUS_MODEL": model,
            "ANTHROPIC_DEFAULT_SONNET_MODEL": model, "ANTHROPIC_DEFAULT_HAIKU_MODEL": fast,
            "ANTHROPIC_SMALL_FAST_MODEL": fast, "CLAUDE_CODE_SUBAGENT_MODEL": model,
            "CLAUDE_CODE_MAX_CONTEXT_TOKENS": windows[model],
            "CLAUDE_CODE_MODEL_CAPABILITIES": "-mid_conv_system",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_CODE_ENABLE_TELEMETRY": "0"})
settings["env"] = env
settings["apiKeyHelper"] = 'cat "$HOME/.config/kubetee/claude-code.key"'
settings["model"] = model
if effort == "max":
    settings.pop("effortLevel", None)
    env["CLAUDE_CODE_EFFORT_LEVEL"] = "max"
else:
    settings["effortLevel"] = effort
settings["skipWebFetchPreflight"] = True
perms = settings.get("permissions") if isinstance(settings.get("permissions"), dict) else {}
deny = perms.get("deny") if isinstance(perms.get("deny"), list) else []
for rule in ("WebSearch", "Read(~/.config/kubetee/**)", "Edit(~/.config/kubetee/**)"):
    if rule not in deny:
        deny.append(rule)
perms["deny"] = deny
settings["permissions"] = perms
fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump(settings, f, indent=2)
    f.write("\n")
os.replace(path + ".new", path)
print("Claude Code settings written to", path)
EOF
```

If it succeeded, add the MCP server and check which key plain `claude` now
sends:

```bash
cat > "$HOME/.config/kubetee/claude-code-mcp.json" <<'EOF'
{"type": "http", "url": "https://llm.kubetee.ai/mcp",
 "headersHelper": "printf '{\"Authorization\": \"Bearer %s\"}' \"$(cat \"$HOME/.config/kubetee/claude-code.key\")\""}
EOF
claude mcp remove --scope user kubetee < /dev/null > /dev/null 2>&1 || true
claude mcp add-json --scope user kubetee "$(cat "$HOME/.config/kubetee/claude-code-mcp.json")" < /dev/null &&
claude auth status --json < /dev/null | python3 -c '
import json, sys
d = json.load(sys.stdin)
src, how = d.get("apiKeySource"), d.get("authMethod")
print("claude signs in with:", how, "/ key from:", src)
if src != "apiKeyHelper" or how != "api_key_helper":
    sys.exit("another login or key is set (" + str(how) + ", " + str(src) + "): Claude Code would "
             "send it to KubeTEE too. Ask the user to remove ANTHROPIC_API_KEY / "
             "ANTHROPIC_AUTH_TOKEN from their shell setup.")'
```

It must print `api_key_helper / key from: apiKeyHelper`. If it names
`ANTHROPIC_API_KEY` or `oauth_token`, the user's shell sets
`ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN`, which Claude Code would send to
KubeTEE too: ask the user to remove it from their shell profile and run the
block again. The user's own MCP servers stay (`claude mcp list`); each is an
outside service.

#### Check and record (Claude Code)

Set `MODE` (`kubetee` for `claude-kubetee`, `default` for plain `claude`). The
call must read a file and reply `KubeTEE OK`, name only KubeTEE model ids,
show the KubeTEE MCP server connected with its tools, and find this skill and
the Hub skills; only then the block records the setup:

```bash
MODE=
case "$MODE" in
  kubetee) CMD=claude-kubetee; SKILLS="$HOME/.claude-kubetee/skills" ;;
  default) CMD=claude; SKILLS="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills" ;;
  *) CMD= ;;
esac
if test -z "$CMD"; then
  echo "set MODE to kubetee or default"; false
elif test ! -f "$HOME/.config/kubetee/kubetee-record.py"; then
  echo "run KubeTEE skills (coding CLIs) first"; false
else
  D="$(mktemp -d)"
  printf 'KubeTEE OK\n' > "$D/kubetee-check.txt"
  "$CMD" mcp list < /dev/null > "$D/mcp.txt" 2>&1
  if ! grep -q '^kubetee:.*✔ Connected' "$D/mcp.txt"; then
    sleep 10; "$CMD" mcp list < /dev/null > "$D/mcp.txt" 2>&1
  fi
  (cd "$D" && "$CMD" -p "Read the file kubetee-check.txt and reply with exactly its content." \
    --output-format stream-json --verbose --max-turns 4 < /dev/null > "$D/out.jsonl")
  python3 - "$D/out.jsonl" "$SKILLS" "$D/mcp.txt" <<'EOF'
import json, os, sys
out, skills, mcplist = sys.argv[1:4]
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
ids = set(open(os.path.join(conf, "claude-code.models")).read().split())
init, result, tools = {}, {}, []
for line in open(out):
    try:
        e = json.loads(line)
    except ValueError:
        continue
    if e.get("type") == "system" and e.get("subtype") == "init":
        init = e
    elif e.get("type") == "assistant":
        tools += [c.get("name") for c in e["message"].get("content", []) if c.get("type") == "tool_use"]
    elif e.get("type") == "result":
        result = e
mcp = {s.get("name"): s.get("status") for s in init.get("mcp_servers", [])}
mcptools = [t for t in init.get("tools", []) if str(t).startswith("mcp__kubetee__")]
listed = [l.strip() for l in open(mcplist) if l.startswith("kubetee:")]
used = sorted(result.get("modelUsage", {}))
hub = sorted(n for n in (os.listdir(skills) if os.path.isdir(skills) else [])
             if os.path.exists(os.path.join(skills, n, ".hub-digest")))
mine = os.path.isfile(os.path.join(skills, "kubetee", "SKILL.md"))
print("reply:", result.get("result"))
print("models:", " ".join(used), "/ tools used:", " ".join(t for t in tools if t))
print("MCP:", listed[0] if listed else "kubetee not listed", "/ KubeTEE tools in the session:", len(mcptools))
print("skills:", "kubetee" if mine else "no kubetee", "/ Hub:", " ".join(hub) or "none")
problems = []
if result.get("is_error") or (result.get("result") or "").strip() != "KubeTEE OK":
    problems.append("the reply is not KubeTEE OK")
if "Read" not in tools:
    problems.append("the file was not read")
if not used or set(used) - ids:
    problems.append("a model that is not a KubeTEE model answered")
# `claude mcp list` gives the tool list only 5 seconds; the session waits longer.
if not mcptools and not (listed and "\u2714 Connected" in listed[0]):
    problems.append("the KubeTEE MCP server is not connected with its tools")
if not (mine and hub):
    problems.append("this skill or the Hub skills are missing: run KubeTEE skills (coding CLIs)")
others = sorted(n for n in mcp if n != "kubetee")
if others:
    print("other MCP servers in this session:", " ".join(others))
if problems:
    try:  # written by Install a missing CLI: the installed version, and the one this skill was tested with
        with open(os.path.expanduser("~/.config/kubetee/claude-code.cli-version")) as f:
            lines = f.read().splitlines()
        seen, tested = lines[0].split()[:2]
    except (OSError, ValueError, IndexError):
        seen, tested, lines = "", "", []
    note = "" if seen == tested else (" (this is Claude Code " + seen + "; this skill was tested with " + tested
                                      + ": report both versions)")
    note += "".join(". " + l for l in lines[1:2] if l.startswith("NODE WARNING:"))
    sys.exit("check failed, nothing recorded: " + "; ".join(problems) + note)
EOF
  rc=$?
  ( if cd "$D"; then rm -f kubetee-check.txt mcp.txt out.jsonl; fi )
  rmdir "$D" 2> /dev/null
  test "$rc" -eq 0 && python3 "$HOME/.config/kubetee/kubetee-record.py" claude-code "$MODE" "$SKILLS"
fi
```

In `-p` runs Claude Code prints `[claude-code:unrecognized_model]` on stderr:
it does not know KubeTEE's model ids, which is harmless. Its `total_cost_usd`
uses Anthropic's prices; Step 5 shows the real spend.

**Privacy notes.** `claude-kubetee` does not use the plugins, hooks, MCP
servers or login of plain `claude`. Remote Control and Claude Code on the web
do not work with KubeTEE: both need a claude.ai login and Anthropic's API.

**Undo (Claude Code).** `claude-kubetee`: delete `~/.local/bin/claude-kubetee`
and `~/.claude-kubetee` (a launcher of the user's own is in
`claude-kubetee.before-kubetee`). Default `claude`: restore
`settings.json.before-kubetee` and run `claude mcp remove --scope user
kubetee`. Then delete the key (Step 5), unless another agent still holds it: **Key choice (all agents)** shows that.

[//]: # (end setup)
