# KubeTEE onboarding: OpenCode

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

## Set up: Step 4 for OpenCode

[//]: # (begin setup)
### OpenCode

OpenCode 1.19.6 (npm package `opencode-ai`, version 1) was tested. OpenCode 2
(npm package `@opencode/cli`) is not supported yet: it does not read three of
the settings that keep plugins and outside skills off (`OPENCODE_PURE`,
`OPENCODE_DISABLE_EXTERNAL_SKILLS`, `OPENCODE_DISABLE_DEFAULT_PLUGINS`). If
`opencode --version` prints 2 or higher, stop and tell the user.

Parts: the shared order above with `CLI=opencode`;
the setup part is **Default opencode (OpenCode)** or **opencode-kubetee
launcher (OpenCode)**.

#### Default opencode (OpenCode)

This adds a `kubetee` provider and the MCP server to
`~/.config/opencode/opencode.json` and makes the saved model the default; the
rest stays, and the old file is kept once as `opencode.json.before-kubetee`.
OpenCode reads the key file itself (`{file:...}`). `FAST` is the user's answer
for `small_model`, used for background calls such as titles. Empty uses the
choice stored by the key, model and effort block (the main model unless the
user named another). The block stops if settings are in
`opencode.jsonc`: ask the user to merge them into `opencode.json`.

```bash
FAST=
python3 - "$FAST" "${XDG_CONFIG_HOME:-$HOME/.config}" <<'EOF'
import json, os, shutil, sys
fast, xdg = sys.argv[1:3]
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
def saved(name):
    with open(os.path.join(conf, "opencode." + name)) as f:
        return f.read().strip()
def saved_or_empty(name):
    try:
        return saved(name)
    except OSError:
        return ""
model, effort, info = saved("model"), saved("effort"), json.loads(saved("info.json"))
if model not in info:
    sys.exit("model not available to this key: " + model)
cfgdir = os.path.join(xdg, "opencode")
path = os.path.join(cfgdir, "opencode.json")
if os.path.exists(os.path.join(cfgdir, "opencode.jsonc")):
    sys.exit("settings are in opencode.jsonc: ask the user to merge them into opencode.json first")
os.makedirs(cfgdir, exist_ok=True)
cfg = {"$schema": "https://opencode.ai/config.json"}
if os.path.exists(path):
    with open(path) as f:
        text = f.read()
    try:
        cfg = json.loads(text) if text.strip() else {}
    except ValueError:
        sys.exit(path + " is not valid JSON: ask the user to fix it first")
    if not isinstance(cfg, dict):
        sys.exit(path + " does not hold a JSON object: ask the user to fix it first")
    if "llm.kubetee.ai" not in text and not os.path.exists(path + ".before-kubetee"):
        shutil.copy2(path, path + ".before-kubetee")
        print("kept the old settings as", path + ".before-kubetee")
keyref = "{file:~/.config/kubetee/opencode.key}"
cfg.setdefault("provider", {})["kubetee"] = {
    "npm": "@ai-sdk/openai-compatible", "name": "KubeTEE",
    "options": {"baseURL": "https://llm.kubetee.ai/v1", "apiKey": keyref},
    "models": {name: {"name": name + " (KubeTEE)",
                      "limit": {"context": i["context"], "output": i["output"]},
                      "options": {"reasoningEffort": effort}}
               for name, i in sorted(info.items())}}
# The gateway can take over 30 s to list its tools (OpenCode's default wait is 5 s).
cfg.setdefault("mcp", {})["kubetee"] = {
    "type": "remote", "url": "https://llm.kubetee.ai/mcp", "timeout": 90000,
    "headers": {"Authorization": "Bearer " + keyref}}
fast = fast or saved_or_empty("fast") or model
if fast not in info:
    sys.exit("FAST is no longer offered (%s); ask the user for a new FAST from %s"
             % (fast, " ".join(sorted(info))))
fd = os.open(os.path.join(conf, "opencode.fast.new"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(fast + "\n")
os.replace(os.path.join(conf, "opencode.fast.new"), os.path.join(conf, "opencode.fast"))
cfg["model"] = "kubetee/" + model
cfg["small_model"] = "kubetee/" + fast
# Keep the user's other providers usable.
if cfg.get("enabled_providers") == ["kubetee"]:
    del cfg["enabled_providers"]
elif isinstance(cfg.get("enabled_providers"), list) and "kubetee" not in cfg["enabled_providers"]:
    cfg["enabled_providers"].append("kubetee")
if isinstance(cfg.get("disabled_providers"), list) and "kubetee" in cfg["disabled_providers"]:
    cfg["disabled_providers"].remove("kubetee")
fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump(cfg, f, indent=2)
    f.write("\n")
os.replace(path + ".new", path)
print("OpenCode settings written to", path)
others = sorted(set(cfg["mcp"]) - {"kubetee"})
print("other MCP servers (outside services):", " ".join(others) or "none")
print("other providers:", " ".join(sorted(set(cfg["provider"]) - {"kubetee"})) or "none")
EOF
```

Tell the user which other MCP servers and providers the file still has: each
is an outside service. Their previous `model` is in
`opencode.json.before-kubetee`. Then run **KubeTEE skills (coding CLIs)** and
the check with `MODE=default`.

#### opencode-kubetee launcher (OpenCode)

This saves `~/.local/bin/opencode-kubetee` and its home
`~/.config/opencode-kubetee`. The launcher points OpenCode's config, data,
state and cache directories (`XDG_*_HOME`) at that home, so OpenCode does not
see the user's normal settings, logins or sessions; commands the agent runs
get the user's own `XDG_*_HOME` back through a small `sh` wrapper.
Confidential mode is always on:

- only the `kubetee` provider, its MCP server, this skill and the Hub skills;
  no project settings, plugins, Claude Code files, `.claude/skills` or
  `.agents/skills`. OpenCode 1.19 still loads a project's plugins, so the
  launcher refuses to start in or below a directory whose OpenCode settings
  list a plugin or that has `.opencode/plugin(s)/`;
- web fetch and search denied, sharing off, no update checks, no models.dev or
  LSP downloads, no `OTEL_*` variables;
- every shell command asks first, and OpenCode's file tools may not read
  `~/.config/kubetee` (a shell command the user approves can);
- `upgrade`, `uninstall`, `github`, `pr`, `attach`/`--attach`, `serve`, `web`,
  `plugin`, `providers` and `debug config` (it prints the key) are refused;
- the settings directory is read-only between runs (else OpenCode downloads
  its plugin library from npm into it).

```bash
FAST=
python3 - "$FAST" <<'EOF'
import json, os, sys
fast = sys.argv[1]
home = os.path.expanduser("~")
conf = os.path.join(home, ".config", "kubetee")
def saved(name):
    with open(os.path.join(conf, "opencode." + name)) as f:
        return f.read().strip()
model, info = saved("model"), json.loads(saved("info.json"))
if model not in info:
    sys.exit("model not available to this key: " + model)
def saved_or_empty(name):
    try:
        return saved(name)
    except OSError:
        return ""
root = os.path.join(home, ".config", "opencode-kubetee")
cfgdir = os.path.join(root, "config", "opencode")
os.makedirs(cfgdir, exist_ok=True)
os.chmod(cfgdir, 0o755)  # writable while this block runs; the end of the block makes it read-only
os.makedirs(os.path.join(root, "bin"), exist_ok=True)
fast = fast or saved_or_empty("fast") or model
if not fast.endswith("-tee"):
    sys.exit("confidential mode requires the fast model id to end in -tee; refusing " + fast)
if fast not in info:
    sys.exit("FAST is no longer offered (%s); ask the user for a new FAST from %s"
             % (fast, " ".join(sorted(info))))
fd = os.open(os.path.join(conf, "opencode.fast.new"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(fast + "\n")
os.replace(os.path.join(conf, "opencode.fast.new"), os.path.join(conf, "opencode.fast"))
def ours(path):
    with open(path, errors="replace") as f:
        text = f.read()
    return "kubetee-launcher" in text or "llm.kubetee.ai" in text
def set_aside(path):
    """Move a file this skill did not write out of the way, once."""
    if not os.path.lexists(path) or (os.path.isfile(path) and ours(path)):
        return
    if os.path.lexists(path + ".before-kubetee"):
        sys.exit("%s was not written by this skill and %s.before-kubetee exists: "
                 "ask the user what to keep" % (path, path))
    os.rename(path, path + ".before-kubetee")
    print("moved", path, "to", path + ".before-kubetee")
# Files OpenCode would also load from this home: other config files, and
# plugins or custom tools, which run code.
for name in ("config.json", "opencode.jsonc", "plugin", "plugins", "tool", "tools"):
    path = os.path.join(cfgdir, name)
    if os.path.lexists(path):
        off, n = path + ".kubetee-off", 1
        while os.path.lexists(off):
            n += 1
            off = path + ".kubetee-off.%d" % n
        os.rename(path, off)
        print("moved", path, "aside as", off)
shell = os.path.join(root, "bin", "sh")
set_aside(shell)
with open(shell + ".new", "w") as f:
    f.write("#!/bin/sh\n"
            "# kubetee-launcher 2.2.19 opencode shell: commands the agent runs get the\n"
            "# user's own XDG directories back.\n"
            "for v in CONFIG DATA STATE CACHE; do\n"
            "  eval \"saved=\\${KUBETEE_USER_XDG_${v}_HOME-unset}\"\n"
            "  if [ \"$saved\" = unset ]; then unset \"XDG_${v}_HOME\"; else export \"XDG_${v}_HOME=$saved\"; fi\n"
            "  unset \"KUBETEE_USER_XDG_${v}_HOME\"\n"
            "done\n"
            "exec /bin/sh \"$@\"\n")
os.chmod(shell + ".new", 0o755)
os.replace(shell + ".new", shell)
keyref = "{file:~/.config/kubetee/opencode.key}"
cfg = {
    "$schema": "https://opencode.ai/config.json",
    "provider": {"kubetee": {
        "npm": "@ai-sdk/openai-compatible", "name": "KubeTEE",
        "options": {"baseURL": "https://llm.kubetee.ai/v1", "apiKey": keyref},
        "models": {name: {"name": name, "limit": {"context": i["context"], "output": i["output"]},
                          "options": {"reasoningEffort": "{env:KUBETEE_EFFORT}"}}
                   for name, i in sorted(info.items())}}},
    "enabled_providers": ["kubetee"],
    "model": "kubetee/{env:KUBETEE_MODEL}",
    "small_model": "kubetee/" + fast,
    "mcp": {"kubetee": {"type": "remote", "url": "https://llm.kubetee.ai/mcp", "timeout": 90000,
                        "headers": {"Authorization": "Bearer " + keyref}}},
    "plugin": [],
    "share": "disabled",
    "autoupdate": False,
    "shell": shell,
    "permission": {"webfetch": "deny", "websearch": "deny", "bash": "ask",
                   "external_directory": {"*": "ask", "~/.config/kubetee/**": "deny"}},
}
path = os.path.join(cfgdir, "opencode.json")
set_aside(path)
fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump(cfg, f, indent=2)
    f.write("\n")
os.replace(path + ".new", path)
print("opencode-kubetee settings written to", path)
EOF
rc=$?
# Read-only again, also when the step above failed.
if test -d "$HOME/.config/opencode-kubetee/config/opencode"; then chmod 555 "$HOME/.config/opencode-kubetee/config/opencode"; fi
L="$HOME/.local/bin/opencode-kubetee"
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
# kubetee-launcher 2.2.19 opencode
# OpenCode on KubeTEE, confidential, home ~/.config/opencode-kubetee.
set -eu
conf="$HOME/.config/kubetee"
home="$HOME/.config/opencode-kubetee"
if ! test -s "$conf/opencode.key"; then
  echo "opencode-kubetee: no key in $conf/opencode.key" >&2
  exit 1
fi
model="${KUBETEE_MODEL:-$(cat "$conf/opencode.model")}"
effort="${KUBETEE_EFFORT:-$(cat "$conf/opencode.effort")}"
case "$model" in ""|*[!A-Za-z0-9._:/-]*) echo "opencode-kubetee: unusable model id: $model" >&2; exit 1 ;; esac
case "$model" in *-tee) ;; *) echo "opencode-kubetee: confidential mode requires a model id ending in -tee; refusing $model" >&2; exit 1 ;; esac
case "$effort" in
  low|medium|high|max) ;;
  *) echo "opencode-kubetee: effort must be low, medium, high or max" >&2; exit 1 ;;
esac
case "${1:-}" in
  upgrade|uninstall|github|pr|attach|serve|web|plugin|plug|providers|auth)
    echo "opencode-kubetee: 'opencode $1' is not available in confidential mode; use plain opencode" >&2
    exit 1 ;;
esac
if test "${1:-}" = debug && test "${2:-}" = config; then
  echo "opencode-kubetee: 'debug config' would print the key" >&2
  exit 1
fi
for a in "$@"; do
  case "$a" in
    --attach|--attach=*) echo "opencode-kubetee: --attach is not available in confidential mode" >&2; exit 1 ;;
  esac
done
# OpenCode 1.19 loads a project's plugins even with project settings off, and
# a plugin is code. Refuse any directory that declares one.
refuse_plugins() {
  d="$(cd "$1" 2>/dev/null && pwd -P)" || return 0
  while :; do
    for f in "$d"/opencode.json "$d"/opencode.jsonc "$d"/tui.json "$d"/tui.jsonc \
             "$d"/.opencode/opencode.json "$d"/.opencode/opencode.jsonc \
             "$d"/.opencode/tui.json "$d"/.opencode/tui.jsonc; do
      if test -f "$f" && grep -q '"plugin' "$f"; then
        echo "opencode-kubetee: $f lists OpenCode plugins, which run code. Not starting here." >&2
        exit 1
      fi
    done
    for f in "$d"/.opencode/plugin "$d"/.opencode/plugins; do
      if test -e "$f"; then
        echo "opencode-kubetee: $f holds OpenCode plugins, which run code. Not starting here." >&2
        exit 1
      fi
    done
    test "$d" = / && break
    d="$(dirname "$d")"
  done
}
refuse_plugins .
for a in "$@"; do
  if test -d "$a"; then refuse_plugins "$a"; fi
done
# The wrapper in $home/bin/sh gives these back to the commands the agent runs.
if test -n "${XDG_CONFIG_HOME+set}"; then export KUBETEE_USER_XDG_CONFIG_HOME="$XDG_CONFIG_HOME"; else unset KUBETEE_USER_XDG_CONFIG_HOME; fi
if test -n "${XDG_DATA_HOME+set}"; then export KUBETEE_USER_XDG_DATA_HOME="$XDG_DATA_HOME"; else unset KUBETEE_USER_XDG_DATA_HOME; fi
if test -n "${XDG_STATE_HOME+set}"; then export KUBETEE_USER_XDG_STATE_HOME="$XDG_STATE_HOME"; else unset KUBETEE_USER_XDG_STATE_HOME; fi
if test -n "${XDG_CACHE_HOME+set}"; then export KUBETEE_USER_XDG_CACHE_HOME="$XDG_CACHE_HOME"; else unset KUBETEE_USER_XDG_CACHE_HOME; fi
export XDG_CONFIG_HOME="$home/config" XDG_DATA_HOME="$home/data"
export XDG_STATE_HOME="$home/state" XDG_CACHE_HOME="$home/cache"
export KUBETEE_MODEL="$model" KUBETEE_EFFORT="$effort"
export OPENCODE_DISABLE_PROJECT_CONFIG=1 OPENCODE_DISABLE_CLAUDE_CODE=1
export OPENCODE_DISABLE_EXTERNAL_SKILLS=1 OPENCODE_DISABLE_CLAUDE_CODE_SKILLS=1
export OPENCODE_DISABLE_DEFAULT_PLUGINS=1
export OPENCODE_PURE=1 OPENCODE_DISABLE_AUTOUPDATE=1
export OPENCODE_DISABLE_MODELS_FETCH=1 OPENCODE_DISABLE_LSP_DOWNLOAD=1
unset OPENCODE_CONFIG OPENCODE_CONFIG_DIR OPENCODE_CONFIG_CONTENT OPENCODE_TUI_CONFIG
unset OPENCODE_PERMISSION OPENCODE_AUTO_SHARE OPENCODE_DB OPENCODE_AUTH_CONTENT
unset OPENCODE_API_KEY OPENCODE_CONSOLE_TOKEN OPENCODE_MODELS_URL OPENCODE_MODELS_PATH
unset OPENCODE_EXPERIMENTAL OPENCODE_ENABLE_EXA OPENCODE_EXPERIMENTAL_EXA EXA_API_KEY
unset OPENCODE_ENABLE_PARALLEL OPENCODE_EXPERIMENTAL_PARALLEL OPENCODE_WEBSEARCH_PROVIDER
unset $(awk 'BEGIN { for (k in ENVIRON) if (k ~ /^OTEL_/) print k }')
if ! command -v "${OPENCODE_BIN:-opencode}" > /dev/null 2>&1; then
  echo "opencode-kubetee: OpenCode is not installed (no '${OPENCODE_BIN:-opencode}' on PATH): install it, for example with npm install -g opencode-ai, then run this again" >&2
  exit 1
fi
exec "${OPENCODE_BIN:-opencode}" "$@"
EOF
chmod 755 "$L.new" && mv "$L.new" "$L"
command -v opencode-kubetee || echo "add ~/.local/bin to PATH"
fi
```

Then run **KubeTEE skills (coding CLIs)** and the check with `MODE=kubetee`.

#### Check and record (OpenCode)

The call must read a file with OpenCode's `read` tool and answer `KubeTEE OK`;
the check then requires only KubeTEE models (for `opencode-kubetee`), the
KubeTEE MCP server connected (`mcp list`, with a second try) and this skill
and the Hub skills. Never run `opencode debug config` for the user: it prints
the key.

```bash
MODE=
case "$MODE" in
  kubetee) OC=opencode-kubetee; SKILLS="$HOME/.config/opencode-kubetee/config/opencode/skills" ;;
  default) OC=opencode; SKILLS="${XDG_CONFIG_HOME:-$HOME/.config}/opencode/skills" ;;
  *) OC= ;;
esac
if test -z "$OC"; then
  echo "set MODE to kubetee or default"; false
elif test ! -f "$HOME/.config/kubetee/kubetee-record.py"; then
  echo "run KubeTEE skills (coding CLIs) first"; false
else
  D="$(mktemp -d)"
  printf 'KubeTEE OK\n' > "$D/kubetee-check.txt"
  (cd "$D" && "$OC" run --format json "Use your read tool on the file kubetee-check.txt and reply with exactly its content." < /dev/null > "$D/out.json")
  if test "$MODE" = kubetee; then "$OC" models > "$D/models.txt" 2>&1; else "$OC" models kubetee > "$D/models.txt" 2>&1; fi
  "$OC" mcp list < /dev/null > "$D/mcp.txt" 2>&1
  grep -q '✓ kubetee' "$D/mcp.txt" || "$OC" mcp list < /dev/null > "$D/mcp.txt" 2>&1
  # A file, not a pipe: OpenCode cuts long output short when it writes to a pipe.
  (cd "$D" && "$OC" debug skill < /dev/null > "$D/skills.json")
  python3 - "$D" "$MODE" <<'EOF'
import json, os, re, sys
d, mode = sys.argv[1:3]
def lines(name):
    return [re.sub(r"\x1b\[[0-9;]*m", "", l).strip() for l in open(os.path.join(d, name))]
tools, text = [], ""
if os.path.getsize(os.path.join(d, "out.json")) == 0:
    sys.exit("check failed, nothing recorded: OpenCode did not run or gave no answer (see the lines above)")
for line in open(os.path.join(d, "out.json")):
    try:
        part = json.loads(line).get("part") or {}
    except ValueError:
        continue
    if part.get("type") == "tool":
        tools.append(part.get("tool"))
    if part.get("type") == "text":
        text += part.get("text") or ""
models = [l for l in lines("models.txt") if "/" in l and " " not in l]
ids = set(open(os.path.join(os.path.expanduser("~"), ".config", "kubetee", "opencode.models")).read().split())
names = [m[len("kubetee/"):] if m.startswith("kubetee/") else m for m in models]
mcp = [l for l in lines("mcp.txt") if re.search(r"\bkubetee\b", l) and ("✓" in l or "✗" in l)]
try:
    skills = [s["name"] for s in json.load(open(os.path.join(d, "skills.json"))) if s.get("location") != "<built-in>"]
except (ValueError, TypeError, KeyError):
    skills = []
print("tools used:", " ".join(tools) or "none", "/ reply:", text.strip())
print("models:", len(models), "/ MCP:", mcp[0] if mcp else "kubetee not listed")
print("skills:", " ".join(skills) or "none")
problems = []
if "read" not in tools or text.strip() != "KubeTEE OK":
    problems.append("the read tool or the reply KubeTEE OK is missing")
if not models or not set(names) <= ids or (mode == "kubetee" and any(not n.endswith("-tee") for n in names)):
    problems.append("the model list is empty, holds ids outside the gateway reply, or holds a non-tee id in strict mode")
if not mcp or "\u2713" not in mcp[0]:
    problems.append("the KubeTEE MCP server is not connected")
if "kubetee" not in skills or len(skills) < 2:
    problems.append("this skill or the Hub skills are missing: run KubeTEE skills (coding CLIs)")
if problems:
    try:  # written by Install a missing CLI: the installed version, and the one this skill was tested with
        with open(os.path.expanduser("~/.config/kubetee/opencode.cli-version")) as f:
            lines = f.read().splitlines()
        seen, tested = lines[0].split()[:2]
    except (OSError, ValueError, IndexError):
        seen, tested, lines = "", "", []
    note = "" if seen == tested else (" (this is OpenCode " + seen + "; this skill was tested with " + tested
                                      + ": report both versions)")
    note += "".join(". " + l for l in lines[1:2] if l.startswith("NODE WARNING:"))
    sys.exit("check failed, nothing recorded: " + "; ".join(problems) + note)
EOF
  ok=$?
  ( if cd "$D"; then rm -f kubetee-check.txt out.json models.txt mcp.txt skills.json; fi )
  rmdir "$D" 2> /dev/null
  test "$ok" -eq 0 && python3 "$HOME/.config/kubetee/kubetee-record.py" opencode "$MODE" "$SKILLS"
fi
```

`✗ kubetee failed` in `mcp list` means the gateway did not list its tools in
time: wait a minute and run the check again. Tell the user that
`opencode-kubetee` reads its own instructions in
`~/.config/opencode-kubetee/config/opencode/AGENTS.md` (written by **KubeTEE
instructions (coding CLIs)**) but not the project's `opencode.json`, `.opencode/`
or `AGENTS.md`, does not start in a project with OpenCode plugins (use plain
`opencode` there, or remove the plugins), and asks before each shell command.

**Undo (OpenCode).** `opencode-kubetee`: `chmod -R u+w
~/.config/opencode-kubetee`, then delete it and `~/.local/bin/opencode-kubetee`.
Default `opencode`: restore `opencode.json.before-kubetee` (or remove the
`kubetee` provider and MCP entry and set `model` back). Then delete the key
(Step 5), unless another agent still holds it: **Key choice (all agents)** shows that.

[//]: # (end setup)
