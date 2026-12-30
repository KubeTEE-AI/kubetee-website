# KubeTEE onboarding: what the coding CLIs share

Part of the KubeTEE onboarding skill, version 2.2.17 (https://kubetee.ai/SKILL.md).
Do not start here. Start at `SKILL.md`: its Step 0 downloaded this file and
checked its SHA-256, and its **Rules for the agent following this skill**
apply to every block below. A section named here that is not in this file is
in `SKILL.md` (Steps 0, 1, 4 and 5, **Agent key (all agents)**, **Model
choices (all agents)**, **Other agents**, Errors) or in another part:
`parts/first-time.md` (the form, the three pauses, Steps 2 and 3),
`parts/hub-skills.md` (the Hub sync script, the key choice), `parts/coding-clis.md` (what the
four coding CLIs share) and one file per agent.

## Update: Step 0 for the coding CLIs

[//]: # (begin update)
**Coding CLIs** (Claude Code, Codex, OpenCode, Kimi Code). Run this block
every time, in any agent. It saves itself as
`~/.config/kubetee/kubetee-cli-update.py` (the daily update runs it), reads
`~/.config/kubetee/installed.json`, replaces this skill's copy in each
recorded skills directory (checked by SHA-256 against the index and the
published scan result), shows what changed, and
records the new version for a setup with no part to run. A CLI with no record
is not set up yet. It always exits 0:

```bash
mkdir -p "$HOME/.config/kubetee" && chmod 700 "$HOME/.config/kubetee" &&
cat > "$HOME/.config/kubetee/kubetee-cli-update.py" <<'EOF'
"""Update this skill in every coding CLI it set up, and show what changed since.

usage: kubetee-cli-update.py [--daily]    (--daily: print only a change or a failure)
"""
import hashlib, json, os, re, ssl, sys, urllib.request
BASE = "https://kubetee.ai/.well-known/skills/"
CLIS = ("claude-code", "codex", "opencode", "kimi-code")
daily = "--daily" in sys.argv[1:]
def say(*text):
    """A routine line: not printed by the daily job."""
    if not daily:
        print(*text)
home = os.path.expanduser("~")
path = os.path.join(home, ".config", "kubetee", "installed.json")
def ver(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return None
def clean(text, limit=300):
    return re.sub(r"[^\x20-\x7e]", " ", str(text))[:limit]
def fetch(url):
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    with urllib.request.urlopen(url, timeout=30, context=ctx) as r:
        return r.read(8 * 1024 * 1024)
try:
    with open(path) as f:
        record = json.load(f)
except FileNotFoundError:
    record = {}
    say("coding CLIs: no installed.json")
except ValueError:
    record = {}
    print("coding CLIs: %s is unreadable: tell the user" % path)
setups = []
for cli in CLIS:
    entry = record.get(cli) if isinstance(record, dict) else None
    if not isinstance(entry, dict):
        continue
    for mode in ("default", "kubetee"):
        e = entry.get(mode)
        if isinstance(e, dict) and ver(e.get("version")):
            setups.append((cli, mode, e))
            say("%s %s: set up with %s, policy %s" % (cli, mode, clean(e["version"], 20),
                                                      clean(e.get("policy"), 20)))
if not setups:
    say("coding CLIs: none recorded by this skill")
    sys.exit(0)
try:
    index = json.loads(fetch(BASE + "index.json"))
    published = next(s for s in index["skills"] if s["name"] == "kubetee")
    text = fetch(BASE + "kubetee/SKILL.md")
    if hashlib.sha256(text).hexdigest() != published["sha256"]:
        raise ValueError("the published copy does not match its SHA-256 in the index")
    scan = json.loads(fetch(BASE + "skillspector.json"))
    if (scan["version"] != published["version"] or scan["result"]["gate"] != "passed"
            or scan["files"]["SKILL.md"] != published["sha256"]):
        raise ValueError("the published copy is not the file of the published scan result")
except Exception as e:
    text = None
    print("skill copies: not updated (%s)" % clean(e, 160))
for cli, mode, e in setups if text else []:
    skills = e.get("skills")
    if not isinstance(skills, str) or not os.path.isabs(skills):
        print("%s %s: no skills directory recorded: run 'KubeTEE skills (coding CLIs)'" % (cli, mode))
        continue
    target = os.path.join(skills, "kubetee", "SKILL.md")
    old = None
    if os.path.exists(target):
        with open(target, "rb") as f:
            old = f.read()
        if not old.startswith(b"---\nname: kubetee\n"):
            print("%s %s: %s holds another skill, left as it is" % (cli, mode, target))
            continue
        m = re.search(rb"(?m)^version: ([0-9.]+)$", old[:4000])
        if m and ver(m.group(1).decode()) and ver(m.group(1).decode()) > ver(published["version"]):
            say("%s %s: this skill's copy is newer than the published one, left as it is" % (cli, mode))
            continue
    if old == text:
        say("%s %s: this skill is current (%s)" % (cli, mode, clean(published["version"], 20)))
        continue
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target + ".new", "wb") as f:
        f.write(text)
    os.replace(target + ".new", target)
    print("%s %s: this skill updated to %s in %s" % (cli, mode, clean(published["version"], 20), target))
try:
    log = json.loads(fetch(BASE + "kubetee/CHANGELOG.json"))
    entries = [c for c in log if isinstance(c, dict) and ver(c.get("version"))]
except Exception as e:
    print("changelog: unavailable (%s)" % clean(e, 120))
    sys.exit(0)
services, changed, pending = [], False, False
for cli, mode, e in setups:
    newer = sorted((c for c in entries if ver(c["version"]) > ver(e["version"])),
                   key=lambda c: ver(c["version"]))
    if not newer:
        say("%s %s: no changes since %s" % (cli, mode, clean(e["version"], 20)))
        continue
    parts = []
    for c in newer:
        print("CHANGE %s (%s): %s" % (clean(c["version"], 20), clean(c.get("date", "?"), 20),
                                      clean(c.get("summary", ""))))
        apply = c.get("apply") if isinstance(c.get("apply"), dict) else {}
        for part in apply.get(cli) or []:
            if not isinstance(part, str) or part in parts:
                continue
            if (mode == "kubetee" and part.startswith("Default ")) or (
                    mode == "default" and " launcher (" in part):
                continue
            parts.append(part)
        services += [clean(s) for s in c.get("new_services") or [] if clean(s) not in services]
    for part in parts:
        # This heading holds two blocks: say so, or the second one is missed.
        two = " (both blocks: the sync script and the instructions script)" if part.endswith(": the sync script") else ""
        print("RERUN %s %s: %s%s" % (cli, mode, clean(part, 80), two))
        pending = True
    if not parts and text and ver(published["version"]) >= ver(newer[-1]["version"]):
        e["version"], changed = newer[-1]["version"], True
        say("%s %s: no parts to run; recorded %s" % (cli, mode, clean(e["version"], 20)))
for s in services:
    print("NEW_SERVICE:", s)
if daily and (services or pending):
    print("To apply these changes, open the agent and use the kubetee skill (its Step 0).")
if changed:
    fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(record, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(path + ".new", path)
EOF
chmod 600 "$HOME/.config/kubetee/kubetee-cli-update.py" &&
python3 "$HOME/.config/kubetee/kubetee-cli-update.py"
```

Read every line to the user. If a skill copy was updated, read this file again
from that copy. Run each `RERUN` part of Step 4 in the order printed, with
`CLI` and `MODE` from the line. Before **Key, model and effort (coding
CLIs)**, run **Model choices** with `SETUPS=<cli>:default` (or
`<cli>:strict` for a `kubetee` line), show the user the stored model, effort
and fast/small choices and ask keep or change; then pass the kept or new
values as `MODEL`, `EFFORT` and `FAST`, never empty. Skip **Agent key (all
agents)** unless the user wants a new key, and run a part named for several CLIs once. The CLI's **Check and
record** records the new version. A CLI that is not listed is not set up yet:
set it up in Step 4 only if the user asks. Handle `NEW_SERVICE` as for
Hermes. `no parts to run; recorded <version>` needs nothing more. If your
agent asks to read `~/.config/kubetee`, allow it.

[//]: # (end update)

## Set up: Step 4, the parts every coding CLI runs

[//]: # (begin setup)
### Coding CLIs: key, model and skills

The shared order for each coding CLI: **Install a missing CLI (coding CLIs)**
(it installs a missing CLI, and says when an installed one is behind), **Agent key (all agents)** with the CLI's
name as key name,
**Key, model and effort (coding CLIs)**, the CLI's setup part, the Hub sync
script (if not saved yet), **KubeTEE skills (coding CLIs)**, **KubeTEE
instructions (coding CLIs)**, then the CLI's **Check and record**. Set `CLI` to `claude-code`, `codex`, `opencode` or
`kimi-code`, and `MODE` to `default` (normal CLI) or `kubetee` (`*-kubetee`).
Every part can run again and replaces only what it wrote.

Each `*-kubetee` launcher in `~/.local/bin` has its own config home (plain
`<cli>` is unchanged) and a `# kubetee-launcher <version> <cli>` line; a file
there this skill did not write is kept once as `<file>.before-kubetee`. It
reads key, model and effort from `~/.config/kubetee/` at start, never
prints the key, and takes `KUBETEE_MODEL=<id>` and `KUBETEE_EFFORT=<level>`
for one run. Each check records the setup in `installed.json` only if its real
call replied `KubeTEE OK` and every condition holds.

#### Install a missing CLI (coding CLIs)

Run it for every coding CLI the user chose, with `UPDATE` empty. It installs
a missing CLI from the npm registry at its latest release (npm's `latest`
tag: never a beta, canary or `next` release) into npm's global directory, as
the user (never as root), and checks that the command is on `PATH`. No
version is pinned: the versions in `tested_with`, at the top of `SKILL.md`,
are the ones this skill was tested with, and a check that fails on another
version names both. The plain command it installs is not set up for KubeTEE
and has no login; the user runs the `*-kubetee` command.

A CLI that is already installed is never updated without a yes, and never
replaced by an older release. When the block prints `UPDATE AVAILABLE:`, ask the
user once with a question card. Say first, with the two versions from that
line: *"`<CLI>` `<installed>` is installed and the latest release is
`<latest>`. Updating it replaces the installed CLI with the latest release;
your settings stay."* Answers: **Update it**; **Keep the installed version**.
On a yes run the block again with `UPDATE=yes`; on a no go on, and say in the
report which version is used. A CLI that is not in npm's global directory
(installed another way) is left to its own updater: the block says so. Set `CLI`:

```bash
CLI=
UPDATE=
python3 - "$CLI" "$UPDATE" <<'EOF'
import json, os, re, shutil, subprocess, sys
cli, update = sys.argv[1], sys.argv[2]
# command, npm package, the version this skill was tested with, oldest Node.js it is known to run on
PKG = {"claude-code": ("claude", "@anthropic-ai/claude-code", "2.1.332", (18, 0)),
       "codex": ("codex", "@openai/codex", "0.177.1", (18, 0)),
       "opencode": ("opencode", "opencode-ai", "1.19.6", (18, 0)),
       "kimi-code": ("kimi", "@moonshot-ai/kimi-code", "2.9.0", (22, 19))}
if cli not in PKG:
    sys.exit("set CLI to claude-code, codex, opencode or kimi-code")
if update not in ("", "yes"):
    sys.exit("UPDATE must be empty or yes")
cmd, name, tested, need = PKG[cli]
def num(v):
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", v or "")
    return tuple(int(x) for x in m.groups()) if m else None
def out(args):
    try:
        return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              text=True, timeout=120).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""
def record(version, warning=""):
    """The installed version and the tested one (and a Node.js warning), for the message of a check that fails."""
    conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
    path = os.path.join(conf, cli + ".cli-version")
    os.makedirs(conf, mode=0o700, exist_ok=True)
    if os.path.lexists(path):
        try:  # the same version as before: its Node.js warning still holds
            with open(path) as f:
                was = f.read().splitlines()
            if not warning and len(was) > 1 and was[0].split()[:1] == [version]:
                warning = was[1]
        except OSError:
            pass
        os.remove(path)
    if version:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write("%s %s\n%s" % (version, tested, warning + "\n" if warning else ""))
found, npm, node = shutil.which(cmd), shutil.which("npm"), shutil.which("node")
latest = out([npm, "view", name, "dist-tags.latest"]) if npm else ""
if not re.fullmatch(r"\d+\.\d+\.\d+", latest):     # a pre-release is never taken as the latest
    latest = ""
if found:
    try:
        have = json.loads(out([npm, "ls", "--global", "--depth=0", "--json", name]))["dependencies"][name]["version"]
    except (ValueError, KeyError, TypeError):
        have = ""
    record(have)
    if not have:
        print("%s is already installed: %s, not with npm (or not in this npm's global directory), so this skill "
              "does not update it%s"
              % (cmd, found, ". The latest release is %s: the user can update it with its own updater" % latest
                 if latest else ""))
        raise SystemExit(0)
    if not latest:
        print("%s %s is already installed: %s. The latest release could not be read from npm, so nothing was "
              "compared or changed" % (cmd, have, found))
        raise SystemExit(0)
    if num(have) is None or num(have) >= num(latest):   # never a downgrade
        print("%s %s is already installed: %s. The latest release is %s: nothing to do" % (cmd, have, found, latest))
        raise SystemExit(0)
    if update != "yes":
        print("UPDATE AVAILABLE: %s %s is installed and the latest release is %s. Ask the user; a no keeps %s"
              % (cmd, have, latest, have))
        raise SystemExit(0)
if not npm or not node:
    sys.exit("Node.js %d.%d or newer with npm is needed to install %s: install it from https://nodejs.org or the "
             "system's package manager, then run this block again" % (need + (cmd,)))
if not latest:
    sys.exit("npm did not return the latest release of %s (see npm view %s dist-tags.latest): nothing installed"
             % (name, name))
# Two levels, like npm: below the Node.js the table names, nothing is installed. At or above it but below
# what the latest release asks for (its engines.node), the CLI is installed with one NODE WARNING line.
ver = out([node, "--version"])
m = re.match(r"v(\d+)\.(\d+)", ver)
have_node = (int(m.group(1)), int(m.group(2))) if m else None
if have_node is None or have_node < need:
    sys.exit("Node.js %s is too old for %s: Node.js %d.%d or newer with npm is needed" % ((ver or "?", cmd) + need))
m = re.match(r">=\s*(\d+)(?:\.(\d+))?", out([npm, "view", name + "@latest", "engines.node"]))
asks = (int(m.group(1)), int(m.group(2) or 0)) if m else None
warning = ""
if asks and have_node < asks:
    warning = ("NODE WARNING: %s %s asks for Node.js %d.%d or newer; this computer has %s. It was installed; if its "
               "check fails, update Node.js and run this again." % ((cmd, latest) + asks + (ver.lstrip("v"),)))
# No version in the package name, only the latest tag. The tag is named: with a bare package name npm
# picks an older release when the latest asks for a newer Node.js. npm 12 and later run a
# package's install script (which fetches the native binary of Claude Code and OpenCode) only when allowed;
# older npm ignores the option.
# --engine-strict=false: a strict setting in the user's npm config must not turn the warning into an error.
r = subprocess.run([npm, "install", "--global", "--no-fund", "--no-audit", "--engine-strict=false",
                    "--allow-scripts=" + name, name + "@latest"], stdin=subprocess.DEVNULL)
if r.returncode:
    sys.exit("npm could not install %s (see its error above). If it says EACCES, npm's global directory "
             "belongs to another user: tell the user; never run npm as root" % name)
prefix = out([npm, "prefix", "--global"])
found = shutil.which(cmd)
if not found:
    sys.exit("%s was installed in %s, which is not on PATH: ask the user to add that directory to PATH, "
             "then run this block again" % (cmd, os.path.join(prefix, "bin")))
try:
    ver = subprocess.run([found, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, timeout=120).stdout.strip().splitlines()
except (OSError, subprocess.TimeoutExpired) as e:
    sys.exit("%s was installed but does not run (%s): its install script did not finish; tell the user "
             "and run npm uninstall --global %s" % (found, e, name))
if not ver:
    sys.exit("%s was installed but prints no version: tell the user" % found)
got = ".".join(str(x) for x in num(ver[0])) if num(ver[0]) else ""
record(got, warning)
print("installed %s: %s (%s)" % (name, found, ver[0]))
if warning:
    print(warning)
if got and got != tested:
    print("this skill was tested with %s %s: if a check fails, report both versions" % (cmd, tested))
EOF
```

It must end with `installed <package>: <path> (<version>)`, `already
installed`, or `UPDATE AVAILABLE:`. A Node.js older than the one this skill
knows the CLI runs on stops the install. A Node.js that is new enough for
that, but older than the latest release asks for, does not: the CLI is
installed and the block prints one `NODE WARNING:` line. Repeat that line to
the user; the CLI's check then decides. The daily update job never installs or
updates a CLI. **Undo:** `npm uninstall --global <package>` (for example
`npm uninstall --global @openai/codex`), after the CLI's own Undo.

#### Key, model and effort (coding CLIs)

Set `CLI` and `MODE`. With a shared key (`KEYS=shared`), run **Key choice
(all agents)** with `KEYS=shared` first: it puts the shared key in `$KEYDIR`
for this CLI. The block moves the key from `$KEYDIR/key` to
`~/.config/kubetee/<CLI>.key` (mode 600), or keeps the stored one. Default
setups list every chat id returned by the gateway. Confidential setups list every
and only the chat ids ending in `-tee`. Confidential refuses a requested or stored
non-`-tee` main or fast/small model. A model the block lists as not active
yet for a CLI is refused as that CLI's main or fast/small model, and stays in
the catalog; today no model is. Set `MODEL` and `EFFORT` to the user's answers from
**Model choices (all agents)** (on an update, the values the user kept or
chose there). For Claude Code and OpenCode, an empty `FAST` means the same
model as `MODEL` (or the stored fast/small model on an update); set it only
when the user named another. A fresh setup without answers stops instead of
selecting anything. A stored id the gateway no longer offers also stops and
asks. For a `-tee` id the block reports whether the gateway tags it `tee`; a
missing tag does not block setup:

```bash
CLI=
MODE=
MODEL=
EFFORT=
FAST=
KEYDIR="$HOME/.config/kubetee-onboarding"
python3 - "$CLI" "$KEYDIR" "$MODEL" "$EFFORT" "$MODE" "$FAST" <<'EOF'
import json, os, sys, urllib.request
cli, keydir, model, effort, mode, fast = sys.argv[1:7]
if cli not in ("claude-code", "codex", "opencode", "kimi-code"):
    sys.exit("set CLI to claude-code, codex, opencode or kimi-code")
if mode not in ("default", "kubetee"):
    sys.exit("set MODE to default or kubetee")
if not keydir.endswith("/kubetee-onboarding"):
    sys.exit("KEYDIR must be $HOME/.config/kubetee-onboarding")
# The list of models comes only from the gateway (/v1/models): none is written in this file.
# {cli: {model ids}} the gateway lists but that are not active yet for that CLI: refused as main
# or fast/small model, kept in <cli>.models so they work once active. Empty: every model is active.
NOT_ACTIVE_YET = {}
NEEDS_FAST = {"claude-code", "opencode"}
EFFORTS = ("low", "medium", "high", "max")
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
os.makedirs(conf, mode=0o700, exist_ok=True)
os.chmod(conf, 0o700)
def path(name):
    return os.path.join(conf, name)
def read(name):
    try:
        with open(path(name)) as f:
            return f.read().strip()
    except OSError:
        return ""
def write(name, text):
    fd = os.open(path(name) + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(path(name) + ".new", path(name))
new = os.path.join(keydir, "key")
if os.path.isfile(new):
    with open(new) as f:
        key = f.read().strip()
    source = "the new key"
    try:
        alias = open(os.path.join(keydir, "alias")).read().strip()
    except OSError:
        alias = ""
    if alias:
        print("key name:", alias)
elif read(cli + ".key"):
    key, source = read(cli + ".key"), None
else:
    sys.exit("no key: run Agent key (all agents) with the key name %s first" % cli)
if not key.startswith("sk-"):
    sys.exit("the key file does not hold an sk- key")
strict = mode == "kubetee"
try:
    request = urllib.request.Request("https://llm.kubetee.ai/v1/models?include_metadata=true",
                                     headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(request, timeout=60) as r:
        models_data = json.load(r)["data"]
    request = urllib.request.Request("https://llm.kubetee.ai/v1/model/info",
                                     headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(request, timeout=60) as r:
        rows = json.load(r)["data"]
except Exception as e:
    sys.exit("the gateway refused the key or cannot be reached (%s): check the key "
             "and the credit" % str(e)[:200])
chat = list(dict.fromkeys(m["id"] for m in models_data if m.get("mode") in (None, "chat")))
rows_by_id = {r.get("model_name"): r for r in rows}
info = {}
for name in chat:
    if strict and not name.endswith("-tee"):
        continue
    row = rows_by_id.get(name) or {}
    i = row.get("model_info") or {}
    if i.get("mode") not in (None, "chat"):
        continue
    raw_efforts = i.get("supported_reasoning_efforts") or i.get("reasoning_effort_levels") or []
    info[name] = {"context": int(i.get("max_input_tokens") or 131072),
                  "output": int(i.get("max_output_tokens") or 32768),
                  "vision": bool(i.get("supports_vision")),
                  "efforts": [e for e in EFFORTS if e in raw_efforts] if raw_efforts else list(EFFORTS)}
if not info:
    sys.exit("this key may use no %schat model" % ("-tee " if strict else ""))
stored = read(cli + ".model")
stored_effort = read(cli + ".effort")
stored_fast = read(cli + ".fast")
requested = model or stored
if not requested:
    sys.exit("ask the user which default model they want, then set MODEL to one of: "
             + " ".join(sorted(info)))
if strict and not requested.endswith("-tee"):
    sys.exit("confidential KubeTEE setup requires a model id ending in -tee; refusing the requested or "
             "preconfigured model %s. Set MODEL to a -tee id returned by /v1/models" % requested)
if requested not in info:
    if model:
        sys.exit("MODEL is not available to %s with this key: %s\navailable: %s"
                 % (cli, model, " ".join(sorted(info))))
    sys.exit("the stored model is no longer offered (%s); ask the user for a new MODEL from: %s"
             % (requested, " ".join(sorted(info))))
model = requested
effort = effort or stored_effort
if not effort:
    sys.exit("ask the user which thinking/effort level they want (low, medium, high or max), then set EFFORT")
if effort not in EFFORTS:
    sys.exit("EFFORT must be low, medium, high or max; ask the user rather than reusing an unknown effort")
if effort not in info[model]["efforts"]:
    sys.exit("EFFORT %s is not supported by %s; ask the user for one of: %s"
             % (effort, model, " ".join(info[model]["efforts"])))
# The fast/small model is the main model unless the user named another (or one is stored).
fast = (fast or stored_fast or model) if cli in NEEDS_FAST else fast
if fast:
    if strict and not fast.endswith("-tee"):
        sys.exit("confidential KubeTEE setup requires a fast/small model id ending in -tee; refusing %s" % fast)
    if fast not in info:
        sys.exit("FAST is not available to %s with this key: %s\navailable: %s"
                 % (cli, fast, " ".join(sorted(info))))
for kind, name in (("MODEL", model), ("FAST", fast)):
    if name in NOT_ACTIVE_YET.get(cli, set()):
        sys.exit("%s %s is not active yet for %s; ask the user for another %s" % (kind, name, cli, kind))
# Only an explicitly answered or previously stored fast/small model reaches this point.
def tag_report(name):
    if not name.endswith("-tee"):
        return
    row = rows_by_id.get(name) or {}
    custom = (row.get("model_info") or {}).get("custom_tags") or []
    gateway = (row.get("litellm_params") or {}).get("tags") or []
    if "tee" in custom or "tee" in gateway:
        print("tee tag: present for " + name)
    else:
        print("WARNING: no tee tag is present for %s; setup continues because the gateway "
              "tag rollout may be incomplete" % name)
tag_report(model)
if fast and fast != model:
    tag_report(fast)
if source:
    write(cli + ".key", key)
    print("key stored in", path(cli + ".key"), "from", source)
    if alias:
        write(cli + ".alias", alias + "\n")
write(cli + ".model", model + "\n")
write(cli + ".effort", effort + "\n")
if fast:
    write(cli + ".fast", fast + "\n")
before = set(read(cli + ".models").split())
if before and before != set(info):
    added, removed = sorted(set(info) - before), sorted(before - set(info))
    print("model list: %d added%s, %d removed%s; now %d models" % (
        len(added), " (%s)" % " ".join(added) if added else "",
        len(removed), " (%s)" % " ".join(removed) if removed else "", len(info)))
write(cli + ".models", "".join(n + "\n" for n in sorted(info)))
write(cli + ".windows", "".join("%s\t%d\n" % (n, i["context"]) for n, i in sorted(info.items())))
write(cli + ".info.json", json.dumps(info, indent=1, sort_keys=True) + "\n")
for name in ("key", "alias", "credit-before.json"):
    if os.path.exists(os.path.join(keydir, name)):
        os.remove(os.path.join(keydir, name))
try:
    os.rmdir(keydir)
except OSError:
    pass
print(cli, "model:", model, "/ effort:", effort + (" / fast/small: " + fast if fast else ""))
print("available:", " ".join(sorted(info)))
EOF
```

It writes `<CLI>.alias` (the name of a new key, so Step 5 can tell which
listed key is this CLI's), `<CLI>.model`, `<CLI>.effort`, `<CLI>.models` (every id allowed by the
setup), `<CLI>.windows` and `<CLI>.info.json` (context, output limit, image
support and advertised effort levels) next to the key. For Claude Code and
OpenCode it also writes `<CLI>.fast`. To change any choice later, ask the user
again, run this block with the answers, then the CLI's setup part.

**Refresh the model list.** The saved list is a copy made by this block: a
model published later is not in it. Claude Code also asks the gateway for its
`/model` list; the other CLIs do not. To refresh the saved list ("refresh the
KubeTEE model list"), run this block with
`MODEL`, `EFFORT` and `FAST` empty, then the CLI's setup part. The key, the
model and the effort stay as they are, and the block prints a `model list:`
line when ids were added or removed: tell the user that line. If the stored
model is no longer offered, the block stops and you ask the user.

#### KubeTEE skills (coding CLIs)

Save the Hub sync script first. Set `CLI` and `MODE`. The block installs or
updates the Hub skills (plain skill folders: no hooks, MCP servers or
commands) and this skill (checked against the index SHA-256, so Step 0 runs
inside the CLI) in that CLI's skills directory, and saves
`~/.config/kubetee/kubetee-record.py` for the checks:

```bash
CLI=
MODE=
case "$CLI:$MODE" in
  claude-code:kubetee) SKILLS="$HOME/.claude-kubetee/skills" ;;
  claude-code:default) SKILLS="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills" ;;
  codex:kubetee) SKILLS="$HOME/.codex-kubetee/skills" ;;
  codex:default) SKILLS="${CODEX_HOME:-$HOME/.codex}/skills" ;;
  opencode:kubetee) SKILLS="$HOME/.config/opencode-kubetee/config/opencode/skills" ;;
  opencode:default) SKILLS="${XDG_CONFIG_HOME:-$HOME/.config}/opencode/skills" ;;
  kimi-code:kubetee) SKILLS="$HOME/.kimi-code-kubetee/skills" ;;
  kimi-code:default) SKILLS="${KIMI_CODE_HOME:-$HOME/.kimi-code}/skills" ;;
  *) SKILLS="" ;;
esac
if test -z "$SKILLS"; then
  echo "CLI must be claude-code, codex, opencode or kimi-code, and MODE default or kubetee"; false
elif test ! -f "$HOME/.config/kubetee/kubetee-hub-sync.py"; then
  echo "save the Hub sync script first"; false
else
  cat > "$HOME/.config/kubetee/kubetee-record.py" <<'EOF'
"""Record a coding CLI setup in ~/.config/kubetee/installed.json: kubetee-record.py <cli> <mode> <skills dir>"""
import json, os, sys
VERSION = "2.2.17"
cli, mode, skills = sys.argv[1:4]
if mode not in ("default", "kubetee"):
    sys.exit("MODE must be default or kubetee")
# Record the version of the copy this CLI actually has: Step 0 updates the copies
# without saving this script again.
try:
    with open(os.path.join(skills, "kubetee", "SKILL.md")) as f:
        head = f.read(4096).split("\n---", 1)[0]
    VERSION = next((l.split(":", 1)[1].strip() for l in head.splitlines() if l.startswith("version:")), VERSION)
except OSError:
    pass
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
policy = "strict" if mode == "kubetee" else "relaxed"
path = os.path.join(conf, "installed.json")
try:
    with open(path) as f:
        data = json.load(f)
except FileNotFoundError:
    data = {}
except ValueError:
    data = None
if not isinstance(data, dict):
    if os.path.exists(path):
        os.replace(path, path + ".unreadable")
        print("installed.json was unreadable; kept it as installed.json.unreadable")
    data = {}
entry = data.get(cli) if isinstance(data.get(cli), dict) else {}
entry = {m: e for m, e in entry.items() if m in ("default", "kubetee") and isinstance(e, dict)}
entry[mode] = {"version": VERSION, "policy": policy, "skills": os.path.abspath(skills)}
data[cli] = entry
fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump(data, f, indent=2, sort_keys=True)
    f.write("\n")
os.replace(path + ".new", path)
print("recorded", cli, mode, json.dumps(entry[mode], sort_keys=True), "in", path)
EOF
  chmod 600 "$HOME/.config/kubetee/kubetee-record.py"
  # opencode-kubetee keeps its settings directory read-only between runs.
  if test "$CLI:$MODE" = opencode:kubetee; then chmod 755 "$(dirname "$SKILLS")"; fi
  python3 "$HOME/.config/kubetee/kubetee-hub-sync.py" "$SKILLS" "$HOME/.config/kubetee/$CLI.key"
  rc=$?
  python3 - "$SKILLS" <<'EOF' || rc=1
import hashlib, json, os, re, ssl, sys, urllib.request
skills = sys.argv[1]
base = "https://kubetee.ai/.well-known/skills/"
try:
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    with urllib.request.urlopen(base + "index.json", timeout=30, context=ctx) as r:
        entry = next(s for s in json.load(r)["skills"] if s["name"] == "kubetee")
    with urllib.request.urlopen(base + "kubetee/SKILL.md", timeout=30, context=ctx) as r:
        text = r.read(8 * 1024 * 1024)
    with urllib.request.urlopen(base + "skillspector.json", timeout=30, context=ctx) as r:
        scan = json.loads(r.read(1024 * 1024))
    scanned = (scan["version"] == entry["version"] and scan["result"]["gate"] == "passed"
               and scan["files"]["SKILL.md"] == entry["sha256"])
except Exception as e:
    sys.exit("this skill: cannot read the published copy (%s)" % str(e)[:160])
if hashlib.sha256(text).hexdigest() != entry["sha256"]:
    sys.exit("this skill: the published copy does not match its SHA-256 in the index")
if not scanned:
    sys.exit("this skill: the published copy is not the file of the published scan result")
target = os.path.join(skills, "kubetee", "SKILL.md")
old = None
if os.path.exists(target):
    with open(target, "rb") as f:
        old = f.read()
    if not old.startswith(b"---\nname: kubetee\n"):
        sys.exit("this skill: %s holds another skill, left as it is: ask the user" % target)
    m = re.search(rb"(?m)^version: ([0-9.]+)$", old[:4000])
    if m and tuple(map(int, m.group(1).split(b"."))) > tuple(map(int, entry["version"].split("."))):
        print("this skill: the copy in", target, "is newer than the published one, left as it is")
        sys.exit(0)
if old == text:
    print("this skill: current", entry["version"], "in", target)
    sys.exit(0)
os.makedirs(os.path.dirname(target), exist_ok=True)
with open(target + ".new", "wb") as f:
    f.write(text)
os.replace(target + ".new", target)
print("this skill:", "updated to" if old else "installed", entry["version"], "in", target)
EOF
  if test "$CLI:$MODE" = opencode:kubetee; then chmod 555 "$(dirname "$SKILLS")"; fi
  test "$rc" -eq 0
fi
```

It prints each Hub skill it installs, updates or removes, and `this skill: …
in <directory>`. The skills load in new sessions of the CLI.

#### KubeTEE instructions (coding CLIs)

Save the instructions script first (it is in `parts/hub-skills.md`, after the
Hub sync script). Set `CLI` and `MODE`. For a Confidential setup
(`MODE=kubetee`) the block writes the KubeTEE instructions, with the model
stored in `<CLI>.model`, into the file that CLI reads in every session of its
KubeTEE home. Run it again after a model change. For `MODE=default` it writes
nothing: this skill never edits the user's own instruction file, and the
installed `kubetee` skill and Hub skills carry the guidance there.

| CLI | File the KubeTEE agent reads |
|---|---|
| Claude Code | `~/.claude-kubetee/CLAUDE.md` |
| Codex | `~/.codex-kubetee/AGENTS.md` (read although project `AGENTS.md` files are off) |
| OpenCode | `~/.config/opencode-kubetee/config/opencode/AGENTS.md` |
| Kimi Code | `~/.kimi-code-kubetee/AGENTS.md` |

```bash
CLI=
MODE=
case "$CLI" in
  claude-code) FILE="$HOME/.claude-kubetee/CLAUDE.md" ;;
  codex) FILE="$HOME/.codex-kubetee/AGENTS.md" ;;
  opencode) FILE="$HOME/.config/opencode-kubetee/config/opencode/AGENTS.md" ;;
  kimi-code) FILE="$HOME/.kimi-code-kubetee/AGENTS.md" ;;
  *) FILE="" ;;
esac
if test -z "$FILE"; then
  echo "CLI must be claude-code, codex, opencode or kimi-code"; false
elif test "$MODE" = default; then
  echo "$CLI default: no instruction file written; the kubetee skill and the Hub skills carry the guidance"
elif test "$MODE" != kubetee; then
  echo "set MODE to kubetee or default"; false
elif test ! -f "$HOME/.config/kubetee/kubetee-instructions.py"; then
  echo "save the instructions script first (parts/hub-skills.md)"; false
elif test ! -s "$HOME/.config/kubetee/$CLI.model"; then
  echo "no stored model: run Key, model and effort (coding CLIs) first"; false
else
  # opencode-kubetee keeps its settings directory read-only between runs.
  if test "$CLI" = opencode; then mkdir -p "$(dirname "$FILE")" && chmod 755 "$(dirname "$FILE")"; fi
  python3 "$HOME/.config/kubetee/kubetee-instructions.py" "$CLI" "$FILE" "$(cat "$HOME/.config/kubetee/$CLI.model")"
  rc=$?
  if test "$CLI" = opencode; then chmod 555 "$(dirname "$FILE")"; fi
  test "$rc" -eq 0
fi
```

It must print `instructions for <CLI> (model <id>) written to <file>`,
`instructions already current`, or the `default` line. A file of the user's at
that place keeps its other content: only the marked section is replaced.

[//]: # (end setup)

## Daily update (after the CLI's own file)

[//]: # (begin daily)
### Daily update (coding CLIs, optional)

When the user said yes to the daily update and no Hermes profile got the
Hermes daily job (that job already covers the coding CLIs), install a user job
that runs `~/.config/kubetee/kubetee-cli-update.py --daily` (saved by the
Coding CLIs block of Step 0) every day at 09:00: a launchd agent on macOS, a
user crontab line on Linux. It runs no model and costs no credit. It updates
this skill's copy in each coding CLI set up by this skill and prints only a
change or a failure (macOS: into `~/.config/kubetee/update.log`; Linux: cron
mails it). Running the block again replaces the one job:

```bash
PY="$(command -v python3)"
S="$HOME/.config/kubetee/kubetee-cli-update.py"
if test ! -f "$S"; then
  echo "run the Coding CLIs block of Step 0 first: it saves $S"; false
elif test "$(uname)" = Darwin; then
  PLIST="$HOME/Library/LaunchAgents/ai.kubetee.update.plist"
  mkdir -p "$HOME/Library/LaunchAgents" &&
  python3 - "$PLIST" "$PY" "$S" "$HOME/.config/kubetee/update.log" <<'EOF' &&
import os, plistlib, sys
path, py, script, log = sys.argv[1:5]
with open(path + ".new", "wb") as f:
    plistlib.dump({"Label": "ai.kubetee.update", "ProgramArguments": [py, script, "--daily"],
                   "StartCalendarInterval": {"Hour": 9, "Minute": 0},
                   "StandardOutPath": log, "StandardErrorPath": log}, f)
os.replace(path + ".new", path)
print("saved", path)
EOF
  { launchctl bootout "gui/$(id -u)/ai.kubetee.update" 2> /dev/null || true; } &&
  launchctl bootstrap "gui/$(id -u)" "$PLIST" &&
  launchctl print "gui/$(id -u)/ai.kubetee.update" > /dev/null && echo "daily job ai.kubetee.update loaded"
else
  { crontab -l 2> /dev/null | grep -v 'kubetee-cli-update.py'
    printf '0 9 * * * "%s" "%s" --daily\n' "$PY" "$S"; } | crontab - &&
  crontab -l | grep 'kubetee-cli-update.py'
fi
```

**Undo (daily update).** macOS: `launchctl bootout gui/$(id -u)/ai.kubetee.update`
and delete `~/Library/LaunchAgents/ai.kubetee.update.plist`. Linux: `crontab -l |
grep -v kubetee-cli-update.py | crontab -`.

[//]: # (end daily)
