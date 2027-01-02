# KubeTEE onboarding: Codex

Part of the KubeTEE onboarding skill, version 2.2.19 (https://kubetee.ai/SKILL.md).
Do not start here. Start at `SKILL.md`: its Step 0 downloaded this file and
checked its SHA-256, and its **Rules for the agent following this skill**
apply to every block below. A section named here that is not in this file is
in `SKILL.md` (Steps 0, 1, 4 and 5, **Agent key (all agents)**, **Model
choices (all agents)**, **Other agents**, Errors) or in another part:
`parts/first-time.md` (the form, the three pauses, Steps 2 and 3),
`parts/hub-skills.md` (the Hub sync script, the key choice), `parts/coding-clis.md` (what the
four coding CLIs share) and one file per agent.

Run **Set up: Step 4, the parts every coding CLI runs** in `parts/coding-clis.md` as this file tells you to.

## Set up: Step 4 for Codex

[//]: # (begin setup)
### Codex

Codex (0.177 tested) uses the gateway's Responses route
(`https://llm.kubetee.ai/v1/responses`). Default adds a `kubetee` provider and
the MCP server to `~/.codex/config.toml` (or `$CODEX_HOME`) and keeps the
rest, telemetry included. Confidential installs `codex-kubetee` with its own home
`~/.codex-kubetee`. Both read `~/.config/kubetee/codex.key` only when needed;
no config file holds the key.

Parts: check Codex (below), then the shared order above with `CLI=codex`, with
**Helper file (Codex)** before the setup part, **Default codex (Codex)** or
**codex-kubetee launcher (Codex)**. Effort `max` becomes `xhigh`.

**Check Codex.** This needs Codex 0.174 or later. `codex --version` creates
`~/.codex` in a home where Codex never ran, so the block then gives it an
empty read-only directory as home, where it can write nothing:

```bash
if ! command -v codex; then
  echo "codex is not installed"
elif test -d "${CODEX_HOME:-$HOME/.codex}"; then
  codex --version
else
  T="$(mktemp -d)" && chmod 555 "$T" && CODEX_HOME="$T" codex --version 2> /dev/null; rmdir "$T"
fi
```

If Codex is missing or older, ask the user first, then install it with `npm
install -g @openai/codex` or `brew install --cask codex`.

#### Helper file (Codex)

Both setups use `~/.config/kubetee/codex-mcp-headers`, a small script that
gives Codex the MCP `Authorization` header from the key file:

```bash
CONF="$HOME/.config/kubetee"
mkdir -p "$CONF" && chmod 700 "$CONF"
python3 - "$CONF/codex.key" > "$CONF/codex-mcp-headers.new" <<'EOF'
import shlex, sys
print("#!/bin/sh")
print("# kubetee-helper 2.2.19 codex: prints the KubeTEE MCP Authorization header.")
print("# Codex runs it when it connects; never run it by hand.")
print("k=\"$(cat %s)\" && printf '{\"Authorization\":\"Bearer %%s\"}\\n' \"$k\"" % shlex.quote(sys.argv[1]))
EOF
chmod 700 "$CONF/codex-mcp-headers.new" && mv "$CONF/codex-mcp-headers.new" "$CONF/codex-mcp-headers"
ls -l "$CONF/codex-mcp-headers"
```

#### Default codex (Codex)

Tell the user first: plain `codex` then sends every request to KubeTEE, not
OpenAI. The config is backed up once as `config.toml.before-kubetee`. The
block writes two marked sections (`# >>> kubetee`) and comments out the user's
`model`, `model_provider` and `model_reasoning_effort` lines (and any
`kubetee` table it did not write) with `# kubetee-replaced:`. If Codex cannot
read the result, it restores the old file:

```bash
CH="${CODEX_HOME:-$HOME/.codex}"
mkdir -p "$CH"
python3 - "$CH" <<'EOF'
import json, os, re, sys, time
VERSION = "2.2.19"
ch = sys.argv[1]
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
cfg = os.path.join(ch, "config.toml")
model = open(os.path.join(conf, "codex.model")).read().strip()
effort = open(os.path.join(conf, "codex.effort")).read().strip()
effort = {"low": "low", "medium": "medium", "high": "high", "max": "xhigh"}[effort]
q = json.dumps  # a JSON string is a valid TOML basic string
top = "\n".join([
    "# >>> kubetee top (managed by https://kubetee.ai/SKILL.md %s) >>>" % VERSION,
    "model_provider = \"kubetee\"",
    "model = %s" % q(model),
    "model_reasoning_effort = %s" % q(effort),
    "# <<< kubetee top <<<", ""])
tables = "\n".join([
    "# >>> kubetee tables (managed by https://kubetee.ai/SKILL.md %s) >>>" % VERSION,
    "[model_providers.kubetee]",
    "name = \"KubeTEE\"",
    "base_url = \"https://llm.kubetee.ai/v1\"",
    "[model_providers.kubetee.auth]",
    "command = \"/bin/cat\"",
    "args = [%s]" % q(os.path.join(conf, "codex.key")),
    "[mcp_servers.kubetee]",
    "url = \"https://llm.kubetee.ai/mcp\"",
    "http_headers_helper = %s" % q(os.path.join(conf, "codex-mcp-headers")),
    "startup_timeout_sec = 90",
    "# <<< kubetee tables <<<", ""])
old = open(cfg, encoding="utf-8").read() if os.path.exists(cfg) else ""
def save(path, text):  # mode 600: config.toml can hold other servers' tokens
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
if old and "# >>> kubetee " not in old:
    backup = cfg + ".before-kubetee"
    if os.path.exists(backup):
        backup += "." + time.strftime("%Y%m%d%H%M%S")
    save(backup, old)
    print("backed up", cfg, "to", backup)
text = re.sub(r"(?ms)^# >>> kubetee (top|tables) .*?^# <<< kubetee \1 <<<\n?", "", old)
out, in_table, own_table = [], False, False
for line in text.split("\n"):
    header = re.match(r"\s*\[\[?\s*([^\]]+?)\s*\]", line)
    if header:
        in_table = True
        name = header.group(1).replace('"', "").replace(" ", "")
        own_table = re.match(r"(model_providers|mcp_servers)\.kubetee(\.|$)", name) is not None
    if line.startswith("# kubetee-replaced: ") or not line.strip():
        pass
    elif own_table or (not in_table and re.match(
            r"\s*(model|model_provider|model_reasoning_effort|(model_providers|mcp_servers)\.kubetee\.[^=]*)\s*=", line)):
        line = "# kubetee-replaced: " + line
    out.append(line)
body = "\n".join(out).rstrip("\n")
new = top + body + ("\n\n" if body else "") + tables
if old:
    save(cfg + ".kubetee-prev", old)
save(cfg + ".new", new)
os.replace(cfg + ".new", cfg)
print("updated", cfg)
EOF
rc=$?
if test "$rc" -ne 0; then
  echo "config.toml was not updated (see the error above)"; false
elif codex mcp list --json < /dev/null > /dev/null; then
  ( if cd "$CH"; then rm -f config.toml.kubetee-prev; fi )
else
  echo "Codex cannot read the new config.toml; the old one is back. Tell the user."
  if test -f "$CH/config.toml.kubetee-prev"; then
    mv "$CH/config.toml.kubetee-prev" "$CH/config.toml"
  else
    ( if cd "$CH"; then rm -f config.toml; fi )
  fi
  false
fi && codex mcp list
```

`mcp list` must show `kubetee` with `https://llm.kubetee.ai/mcp`.

On macOS, plain `codex` also needs `CODEX_CA_CERTIFICATE` (Codex's default TLS
there stops at 1.2; a CA bundle switches it to rustls, which speaks TLS 1.3).
Codex then trusts only `/etc/ssl/cert.pem`, not CAs added to the macOS
system trust store (such as a company proxy's). It is part of Default codex on macOS (the form
said so): add it to the user's shell startup files (`~/.zshrc`,
`~/.bash_profile`, `~/.bashrc`; `codex-kubetee` sets it itself) and list it in
the report:

```bash
if test "$(uname)" = Darwin; then
  for rc in "$HOME/.zshrc" "$HOME/.bash_profile" "$HOME/.bashrc"; do
    if test -f "$rc"; then
      grep -q 'kubetee-codex-tls' "$rc" 2>/dev/null || printf '\n%s\n%s\n' \
        '# kubetee-codex-tls: lets Codex reach llm.kubetee.ai over TLS 1.3 (rustls)' \
        'export CODEX_CA_CERTIFICATE="${CODEX_CA_CERTIFICATE:-/etc/ssl/cert.pem}"' >> "$rc"
      echo "$rc: $(grep -c 'kubetee-codex-tls' "$rc") kubetee line"
    fi
  done
fi
```

It takes effect in new terminals. Then run the check with `MODE=default`.

#### codex-kubetee launcher (Codex)

This writes `~/.codex-kubetee/config.toml` and the launcher; both carry a
`kubetee-` marker line, and a file of that name the skill did not write is
kept once as `<file>.before-kubetee`. The launcher turns confidential mode on
for every run with command-line settings, which take priority over
`config.toml` and project files:

- only the `kubetee` provider (`forced_login_method = "api"`); `cloud`, `app`,
  `login`, `update`, `remote-control`, `--search`, `--cloud`, `--remote`,
  `-c`, `--config`, `--enable`, `--profile` and `--oss` are refused (use plain
  `codex`). `KUBETEE_MODEL` and the stored model must end in `-tee`; `-m` and
  `--model` are not checked, so give them only an id that ends in `-tee`:
  KubeTEE makes no TEE claim for any other id;
- only the `kubetee` MCP server, and Codex asks before each of its tool calls
  (`codex exec` refuses them);
- skills only from `~/.codex-kubetee/skills`; bundled, `/etc/codex/skills`
  and `.agents/skills` skills are off for the run. Codex
  always reads `~/.agents/skills`, whatever its home: the launcher switches
  off each skill there at start, so one added during a session is seen until
  the next start. Tell the user;
- projects are untrusted: no project `.codex/`, hooks, rules or `AGENTS.md`;
- plugins, apps, hooks, `notify`, hosted web search, image generation, browser
  and computer use, tool suggestions, skill MCP installs, analytics,
  OpenTelemetry, feedback upload, the daemon and update checks are off.

```bash
mkdir -p "$HOME/.local/bin" "$HOME/.codex-kubetee"
keep() {
  if test -e "$1" && ! head -n 2 "$1" | grep -q "kubetee-$2"; then
    b="$1.before-kubetee"
    if test -e "$b"; then b="$b.$(date +%Y%m%d%H%M%S)"; fi
    cp -p "$1" "$b" && echo "backed up $1 to $b"
  fi
}
keep "$HOME/.codex-kubetee/config.toml" managed
python3 - > "$HOME/.codex-kubetee/config.toml.new" <<'EOF'
import json, os
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
q = json.dumps  # a JSON string is a valid TOML basic string
print("# kubetee-managed 2.2.19 codex strict: written by https://kubetee.ai/SKILL.md;")
print("# re-running the skill replaces this file. codex-kubetee adds the confidential settings.")
print("model_provider = \"kubetee\"")
print("sandbox_mode = \"workspace-write\"")
print("approval_policy = \"on-request\"")
print("")
print("[model_providers.kubetee]")
print("name = \"KubeTEE\"")
print("base_url = \"https://llm.kubetee.ai/v1\"")
print("[model_providers.kubetee.auth]")
print("command = \"/bin/cat\"")
print("args = [%s]" % q(os.path.join(conf, "codex.key")))
print("")
print("[mcp_servers.kubetee]")
print("url = \"https://llm.kubetee.ai/mcp\"")
print("http_headers_helper = %s" % q(os.path.join(conf, "codex-mcp-headers")))
print("startup_timeout_sec = 90")
print("required = true")
EOF
mv "$HOME/.codex-kubetee/config.toml.new" "$HOME/.codex-kubetee/config.toml"
keep "$HOME/.local/bin/codex-kubetee" launcher
cat > "$HOME/.local/bin/codex-kubetee.new" <<'EOF'
#!/bin/sh
# kubetee-launcher 2.2.19 codex
# Codex on KubeTEE, confidential, settings in ~/.codex-kubetee (kubetee.ai/SKILL.md).
set -eu
conf="$HOME/.config/kubetee"
export CODEX_HOME="$HOME/.codex-kubetee"
bin="${CODEX_BIN:-codex}"
die() { echo "codex-kubetee: $*" >&2; exit 2; }
command -v "$bin" > /dev/null 2>&1 || die "Codex is not installed (no '$bin' on PATH): install it, for example with npm install -g @openai/codex, then run this again"
test -s "$conf/codex.key" || die "no key in $conf/codex.key; run the KubeTEE skill again"
model="${KUBETEE_MODEL:-$(cat "$conf/codex.model")}"
effort="${KUBETEE_EFFORT:-$(cat "$conf/codex.effort" 2>/dev/null || true)}"
test -n "$effort" || die "no effort in $conf/codex.effort; run the KubeTEE skill again"
case "$model" in ""|*[!A-Za-z0-9._:/-]*) die "unusable model id: $model" ;; esac
case "$model" in *-tee) ;; *) die "confidential mode requires a model id ending in -tee; refusing $model" ;; esac
case "$effort" in low|medium|high) ;; max) effort=xhigh ;; *) die "effort must be low, medium, high or max" ;; esac
case "${1:-}" in cloud|app|login|update|remote-control) die "'codex $1' is off in confidential mode" ;; esac
dirs="$PWD"
prev=""
for a in "$@"; do
  case "$a" in
    --search|--cloud|--cloud=*|--remote|--remote=*|--oss|--local-provider|--local-provider=*)
      die "$a is off in confidential mode" ;;
    -c|-c?*|--config|--config=*|--enable|--enable=*|-p|--profile|--profile=*)
      die "$a would change the confidential settings; use plain codex for that" ;;
  esac
  case "$prev" in -C|--cd) dirs="$dirs
$(cd "$a" 2>/dev/null && pwd || echo "$a")" ;; esac
  case "$a" in --cd=*) dirs="$dirs
${a#--cd=}" ;; esac
  prev="$a"
done
# TOML strings below are built from paths; refuse paths that would need escaping.
bad() { case "$1" in *'"'*|*'\'*) return 0 ;; esac; return 1; }
nl='
'
skills=""
projects=""
off_skills() {
  test -d "$1" || return 0
  found="$(find -L "$1" -name SKILL.md -type f 2>/dev/null)" || true
  saved_ifs="$IFS"; IFS="$nl"
  for f in $found; do
    bad "$f" && die "cannot switch off the skill at $f"
    skills="$skills{path=\"$f\",enabled=false},"
  done
  IFS="$saved_ifs"
}
# Every config file Codex merges without --profile (refused above): only the
# KubeTEE MCP server may stay on.
cfgs="$CODEX_HOME/config.toml"
for f in /etc/codex/config.toml /etc/codex/managed_config.toml; do
  if test -f "$f"; then cfgs="$cfgs$nl$f"; fi
done
set -f
off_skills "$HOME/.agents/skills"
off_skills /etc/codex/skills
outer_ifs="$IFS"; IFS="$nl"
for d in $dirs; do
  IFS="$outer_ifs"
  while :; do
    bad "$d" && die "cannot use the directory $d"
    off_skills "$d/.agents/skills"
    projects="$projects${projects:+,}\"$d\"={trust_level=\"untrusted\"}"
    test "$d" = / && break
    d="$(dirname "$d")"
  done
done
IFS="$outer_ifs"
# Switch off every other MCP server those files define. Read the files, not
# `codex mcp list`, which contacts each server.
IFS="$nl"
grep -qE '^[[:space:]]*(\[[[:space:]]*mcp_servers[[:space:]]*\]|mcp_servers[[:space:]]*=)' $cfgs 2>/dev/null \
  && die "write each MCP server as [mcp_servers.<name>] in $CODEX_HOME/config.toml"
servers="$(sed -n -e 's/^[[:space:]]*\[[[:space:]]*mcp_servers\.\([^].[:space:]]*\).*/\1/p' \
  -e 's/^[[:space:]]*mcp_servers\.\([^.=[:space:]]*\).*/\1/p' $cfgs 2>/dev/null | sort -u)"
IFS="$outer_ifs"
for s in $servers; do
  case "$s" in kubetee) ;; *[!A-Za-z0-9_-]*) die "cannot switch off the MCP server $s" ;; *) set -- -c "mcp_servers.$s.enabled=false" "$@" ;; esac
done
set +f
unset OPENAI_API_KEY OPENAI_BASE_URL CODEX_API_KEY KUBETEE_API_KEY
# On macOS Codex's default TLS stack stops at TLS 1.2, and llm.kubetee.ai needs
# TLS 1.3. A CA bundle makes Codex use rustls, which speaks TLS 1.3.
if test "$(uname)" = Darwin && test -z "${CODEX_CA_CERTIFICATE:-}" && test -f /etc/ssl/cert.pem; then
  export CODEX_CA_CERTIFICATE=/etc/ssl/cert.pem
fi
exec "$bin" -c model_provider='"kubetee"' -c "model=\"$model\"" -c "model_reasoning_effort=\"$effort\"" \
  -c web_search='"disabled"' -c check_for_update_on_startup=false \
  -c analytics.enabled=false -c feedback.enabled=false -c otel.exporter='"none"' \
  -c otel.metrics_exporter='"none"' -c otel.trace_exporter='"none"' \
  -c forced_login_method='"api"' -c 'notify=[]' -c project_doc_max_bytes=0 \
  -c skills.bundled.enabled=false -c "skills.config=[$skills]" -c "projects={$projects}" \
  -c mcp_servers.kubetee.default_tools_approval_mode='"prompt"' \
  --disable plugins --disable remote_plugin --disable apps --disable hooks \
  --disable image_generation --disable browser_use --disable computer_use \
  --disable tool_suggest --disable skill_mcp_dependency_install \
  --disable daemon_auto_start --disable daemon_updates "$@"
EOF
chmod 755 "$HOME/.local/bin/codex-kubetee.new"
mv "$HOME/.local/bin/codex-kubetee.new" "$HOME/.local/bin/codex-kubetee"
command -v codex-kubetee > /dev/null || echo "add ~/.local/bin to PATH"
"$HOME/.local/bin/codex-kubetee" mcp list
```

`mcp list` must show `kubetee` with `https://llm.kubetee.ai/mcp`. If it
prints `Codex is not installed`, run **Install a missing CLI (coding CLIs)**
with `CLI=codex` first (ask the user). `required = true`, set only in this
`codex-kubetee` config and never in the user's own `~/.codex/config.toml`,
makes Codex wait for the KubeTEE MCP server before the first turn, so Codex
has the server's tool list from the first turn, in `codex-kubetee exec` too.
Whether the model then sees those tools is tested by **Check and record
(Codex)**. The launcher therefore does not start
while the gateway cannot be reached or refuses the key: plain `codex` is not
affected.
If the
user's `codex` is a wrapper that adds its own login, set `CODEX_BIN` in the
launcher to the real binary. Then run the check with `MODE=kubetee`.

#### Check and record (Codex)

Codex must run a shell command that reads a file and reply `KubeTEE OK`; the
session must name provider `kubetee` and only this key's model ids; the app
server must list tools for `kubetee` (and, for `codex-kubetee`, no other
server); and Codex must list this skill and the Hub skills. It can take two or
three minutes:

```bash
MODE=
case "$MODE" in
  kubetee) RUN="$HOME/.local/bin/codex-kubetee"; CH="$HOME/.codex-kubetee"; CA="" ;;
  default) RUN=codex; CH="${CODEX_HOME:-$HOME/.codex}"; CA="${CODEX_CA_CERTIFICATE:-}"
    if test "$(uname)" = Darwin && test -z "$CA"; then CA=/etc/ssl/cert.pem; fi ;;
  *) RUN= ;;
esac
if test -z "$RUN"; then
  echo "set MODE to kubetee or default"; false
elif test ! -f "$HOME/.config/kubetee/kubetee-record.py"; then
  echo "run KubeTEE skills (coding CLIs) first"; false
else
  python3 - "$RUN" "$CH" "$MODE" "$CA" <<'EOF' && python3 "$HOME/.config/kubetee/kubetee-record.py" codex "$MODE" "$CH/skills"
import glob, json, os, queue, shutil, subprocess, sys, tempfile, threading, time
run, ch, mode, ca = sys.argv[1:5]
if not shutil.which(run):
    sys.exit("check failed, nothing recorded: %s is not installed: run Install a missing CLI (coding CLIs) "
             "with CLI=codex, then the setup part and this check again" % run)
pre = ["env", "CODEX_CA_CERTIFICATE=" + ca] if ca else []
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
check = tempfile.mkdtemp()
with open(os.path.join(check, "kubetee-check.txt"), "w") as f:
    f.write("KubeTEE OK\n")
ask = ("Run a shell command that prints the file kubetee-check.txt in the current directory. "
       "Then reply with the exact content of that file and nothing else.")
out = subprocess.run(pre + [run, "exec", "--skip-git-repo-check", "-s", "read-only", "--json", ask], cwd=check,
                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True).stdout
prompt = subprocess.run(pre + [run, "debug", "prompt-input", "list skills"], cwd=check,
                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True).stdout
# What the model is given, not what Codex is connected to: Codex sends MCP tools to the model as one tool
# group named mcp__<server>, and only the model can say whether that group reached it.
probe = ("Run no command and call no tool. Look only at the tools you were given for this turn. "
         "If at least one of them is in a tool group named mcp__kubetee, or has a name that starts with "
         "mcp__kubetee, reply with exactly KUBETEE-TOOL: followed by the full name of one such tool, and nothing "
         "else. Otherwise reply with exactly KUBETEE-TOOLS-MISSING and nothing else.")
seen = subprocess.run(pre + [run, "exec", "--skip-git-repo-check", "-s", "read-only", "--json", probe], cwd=check,
                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True).stdout
os.remove(os.path.join(check, "kubetee-check.txt"))
os.rmdir(check)
if not out.strip() and not prompt.strip():
    sys.exit("check failed, nothing recorded: Codex did not run (see the line above). If Codex is not "
             "installed, run Install a missing CLI (coding CLIs) with CLI=codex, then this check again")
def mcp_tools():
    """{server: number of tools} from `codex app-server` (mcpServerStatus/list); no model call."""
    p = subprocess.Popen(pre + [run, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True)
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(l) for l in p.stdout], daemon=True).start()
    def call(n, method, params):
        p.stdin.write(json.dumps({"id": n, "method": method, "params": params}) + "\n")
        p.stdin.flush()
        end = time.monotonic() + 120
        while time.monotonic() < end:
            try:
                m = json.loads(lines.get(timeout=1))
            except (queue.Empty, ValueError):
                continue
            if m.get("id") == n:
                return m.get("result") or {}
        return {}
    try:
        call(1, "initialize", {"clientInfo": {"name": "kubetee-check", "version": "1"}})
        p.stdin.write(json.dumps({"method": "initialized"}) + "\n")
        rows = call(2, "mcpServerStatus/list", {"detail": "toolsAndAuthOnly"}).get("data") or []
    except OSError:  # the app server stopped before it answered
        rows = []
    finally:
        p.kill()
    for r in rows:
        if isinstance(r, dict) and r.get("name") == "kubetee":
            t = r.get("tools") or {}
            names.update(t if isinstance(t, dict) else [x.get("name") for x in t if isinstance(x, dict)])
    return {r.get("name"): len(r.get("tools") or {}) for r in rows if isinstance(r, dict)}
names = set()  # the kubetee server's tool names, as Codex lists them
servers = mcp_tools()
if not servers.get("kubetee"):
    servers = mcp_tools()  # the gateway was slow to list its tools: ask once more
events = [json.loads(l) for l in out.splitlines() if l.startswith("{")]
items = [e["item"] for e in events if e.get("type") == "item.completed"]
ran = any(i.get("type") == "command_execution" and i.get("exit_code") == 0 for i in items)
reply = [i.get("text", "").strip() for i in items if i.get("type") == "agent_message"]
thread = next((e.get("thread_id") for e in events if e.get("type") == "thread.started"), "none")
models, providers = set(), set()
def walk(v):
    if isinstance(v, dict):
        for k, x in v.items():
            if k == "model" and isinstance(x, str):
                models.add(x)
            elif k in ("model_provider", "model_provider_id") and isinstance(x, str):
                providers.add(x)
            else:
                walk(x)
    elif isinstance(v, list):
        for x in v:
            walk(x)
for path in glob.glob(os.path.join(ch, "sessions", "*", "*", "*", "rollout-*%s.jsonl" % thread)):
    for line in open(path):
        try:
            walk(json.loads(line))
        except ValueError:
            pass
ids = set(open(os.path.join(conf, "codex.models")).read().split())
skills = os.path.join(ch, "skills")
hub = sorted(n for n in (os.listdir(skills) if os.path.isdir(skills) else [])
             if os.path.exists(os.path.join(skills, n, ".hub-digest")))
print("reply:", reply[-1] if reply else "none")
print("provider:", " ".join(sorted(providers)) or "none", "/ models:", " ".join(sorted(models)) or "none")
said = ""
for l in seen.splitlines():
    try:
        e = json.loads(l)
    except ValueError:
        continue
    if isinstance(e, dict) and e.get("type") == "item.completed" and (e.get("item") or {}).get("type") == "agent_message":
        said = (e["item"].get("text") or "").strip()
# "yes" only when the model names a tool that the server really has: a bare claim does not count.
norm = lambda s: "".join(c if c.isalnum() else "_" for c in str(s).lower())
named = norm(said.split("KUBETEE-TOOL:", 1)[1]) if "KUBETEE-TOOL:" in said else ""
sees = "yes" if named and any(n and norm(n) in named for n in names) else (
    "no" if named or "KUBETEE-TOOLS-MISSING" in said else "unclear")
print("MCP server, as Codex lists it (no model call):", " ".join("%s=%d tools" % kv for kv in sorted(servers.items()))
      or "no MCP server answered")
print("MCP tools the model sees in codex exec (the model's own answer):", sees)
if sees != "yes":
    print("NOTE: Codex is connected to the kubetee MCP server, but the model did not confirm that it was given the "
          "server's tools. The expected answer is yes: run this check once more, and if it stays so, tell the "
          "user that the model in Codex may not have the KubeTEE MCP tools (chat, shell commands and skills work).")
print("skills listed:", " ".join(n for n in ["kubetee"] + hub if "- %s: " % n in prompt) or "none")
problems = []
if not (ran and reply and reply[-1] == "KubeTEE OK"):
    problems.append("the shell command or the reply KubeTEE OK is missing")
if providers != {"kubetee"} or not models or not models <= ids:
    problems.append("a provider or model outside KubeTEE was used")
if not servers.get("kubetee"):
    problems.append("the KubeTEE MCP server listed no tools")
if mode == "kubetee" and any(n != "kubetee" and t for n, t in servers.items()):
    problems.append("another MCP server is on in codex-kubetee")
if not hub or any("- %s: " % n not in prompt for n in ["kubetee"] + hub):
    problems.append("this skill or the Hub skills are not listed: run KubeTEE skills (coding CLIs)")
if problems:
    try:  # written by Install a missing CLI: the installed version, and the one this skill was tested with
        with open(os.path.expanduser("~/.config/kubetee/codex.cli-version")) as f:
            lines = f.read().splitlines()
        seen, tested = lines[0].split()[:2]
    except (OSError, ValueError, IndexError):
        seen, tested, lines = "", "", []
    note = "" if seen == tested else (" (this is Codex " + seen + "; this skill was tested with " + tested
                                      + ": report both versions)")
    note += "".join(". " + l for l in lines[1:2] if l.startswith("NODE WARNING:"))
    sys.exit("check failed, nothing recorded: " + "; ".join(problems) + note)
EOF
fi
```

Expected: `Auth Unknown` in `codex mcp list` (the helper file gives the
header), approval `WARNING` lines and, with Codex 0.180.0, three `is
deprecated` warnings (`web_search`, `model_reasoning_effort`,
`forced_login_method`): those settings still work. In `codex-kubetee`, a line `MCP server
unavailable … startup still pending; omitted from this turn` means the config
has no `required = true`: run the launcher part again. Plain `codex` (Default
setup) has no `required` line, so that `codex` still starts when the gateway
is down; `codex exec` can then print that line.

**What the check says about MCP tools.** It prints two different things, and
only the second is what the user gets:

- `MCP server, as Codex lists it`: Codex connected to the `kubetee` server and
  read its tool list. No model is involved. The setup is not recorded without
  it.
- `MCP tools the model sees in codex exec`: one more model call asks the model
  to name one `mcp__kubetee` tool it was given. `yes` means it named a tool
  the server really has; a claim without such a name counts as `no`. The
  setup is recorded in each case; on `no` or `unclear`, give the user the
  `NOTE` line.

The expected answer is `yes` (tested with Codex 0.177.1): the KubeTEE tools
are listed for the model, as `mcp__kubetee__<tool>`, in `codex-kubetee exec`
and in the interactive session. Codex sends them inside one tool group of the
type `namespace`, for few tools and for many, with every approval setting.

A tool call is different. In `codex-kubetee exec` each call is refused with
`MCP tool call cancelled: interactive approval is unavailable in exec mode`:
the launcher makes every KubeTEE tool call ask the user first, and `exec`
cannot ask. Use the interactive `codex-kubetee` for work that needs KubeTEE
tools. Do not turn the approval off to make `exec` call tools: calls would
then run without the user's yes.

Cost: Codex sends every tool definition with each request, so a session with
the tools uses many input tokens. A two-step test run used about 390,000
input tokens, two thirds of them cached.
**KubeTEE instructions (coding CLIs)** writes
`~/.codex-kubetee/AGENTS.md`; Codex reads that file although the launcher
turns project `AGENTS.md` files off. Restart any running Codex
session; in the TUI, `/mcp` lists the tools Codex read from the server and
`/skills` the skills.

**Privacy notes.** In `codex-kubetee`, Codex itself sends prompts, files and
tool output only to `llm.kubetee.ai`. KubeTEE MCP tools pass their queries on
to the service they are named after, and commands the user approves can reach
the network (the sandbox blocks it otherwise). Plain `codex` still loads the
user's plugins, MCP servers, hooks and skills and sends analytics to OpenAI.
Codex Cloud and ChatGPT sign-in do not work with KubeTEE.

**Undo (Codex).** `codex-kubetee`: delete `~/.local/bin/codex-kubetee` and
`~/.codex-kubetee`. Default `codex`: delete the two `# >>> kubetee` sections
from `config.toml` and the `# kubetee-replaced: ` prefixes from the user's
lines (or restore `config.toml.before-kubetee`), and the `kubetee-codex-tls`
lines from the shell startup files. Then delete the key (Step 5), unless another agent still holds it: **Key choice (all agents)** shows that.

[//]: # (end setup)
