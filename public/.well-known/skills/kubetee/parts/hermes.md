# KubeTEE onboarding: Hermes Agent

Part of the KubeTEE onboarding skill, version 2.2.14 (https://kubetee.ai/SKILL.md).
Do not start here. Start at `SKILL.md`: its Step 0 downloaded this file and
checked its SHA-256, and its **Rules for the agent following this skill**
apply to every block below. A section named here that is not in this file is
in `SKILL.md` (Steps 0, 1, 4 and 5, **Agent key (all agents)**, **Model
choices (all agents)**, **Other agents**, Errors) or in another part:
`parts/first-time.md` (the form, the three pauses, Steps 2 and 3),
`parts/hub-skills.md` (the Hub sync script, the key choice), `parts/coding-clis.md` (what the
four coding CLIs share) and one file per agent.

## Update: Step 0 for Hermes Agent

[//]: # (begin update)
**Hermes Agent.** Commands must target the profile this skill is set up in,
which is not always the one `hermes` picks by default. If this copy is inside
a Hermes `skills/` directory, read the profile from its path (`~` is `$HOME`):

- `~/.hermes/profiles/<NAME>/skills/kubetee/SKILL.md` → `PROFILE=<NAME>`
- `~/.hermes/skills/kubetee/SKILL.md` → `PROFILE=default`
- `<DIR>/skills/kubetee/SKILL.md` anywhere else → `PROFILE=default`, and run
  each Hermes block in a subshell, `( export HERMES_HOME=<DIR>; <the block>
  )`, so the home does not stay set

If you read this copy from the URL or a file, do not run a Hermes command
yet. On a computer where Hermes never ran, its first command creates the
Hermes home (`~/.hermes`), installs several hundred MB of dependencies and
can start a gateway for the default profile. This block asks Hermes for its
profiles only when its home already exists:

```bash
HH="${HERMES_HOME:-$HOME/.hermes}"
if ! command -v hermes > /dev/null 2>&1; then
  echo "Hermes Agent is not installed: first onboarding, go to Step 1"
elif test ! -d "$HH"; then
  echo "Hermes Agent is installed but was never started here (no $HH): first onboarding, go to Step 1"
else
  hermes profile list
fi
```

`kubetee-tee` is the confidential agent. If the block said `first onboarding`,
or the user is setting KubeTEE up for the first time, ask nothing here, go to
Step 1 and run no other Hermes block of this step.
On a first onboarding this is answered by the form's Hermes profiles card later.
Otherwise (an update or a re-run) ask which profile has KubeTEE, set
`PROFILE` to it and continue here.

Show what this profile has and what changed since it was set up. The block
saves itself in the profile's `scripts/` (the daily update uses it) and
always exits 0:

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -d "$HOME_DIR"; then
  mkdir -p "$HOME_DIR/scripts"
  cat > "$HOME_DIR/scripts/kubetee-changes.py" <<'EOF'
"""Show what changed in the KubeTEE skill since this Hermes profile was set up."""
import json, os, re, ssl, sys, urllib.request
CHANGELOG = "https://kubetee.ai/.well-known/skills/kubetee/CHANGELOG.json"
# Step 4 headings (as CHANGELOG.json names them) and the part each one sets up.
PARTS = [("Profile (Hermes)", "profile"), ("Key (Hermes)", "key"), ("Provider (Hermes)", "provider"),
         ("Model list (Hermes)", "provider"),
         ("Confidential settings (Hermes, strict only)", "confidential"), ("MCP tools (Hermes)", "mcp"),
         ("KubeTEE Hub skills: the sync script", "hub"), ("KubeTEE skills (Hermes)", "hub"),
         ("This skill in the profile (Hermes)", "skill"), ("Privacy check (Hermes)", "privacy"),
         ("Daily update (Hermes, optional)", "daily")]
NAMES = dict(PARTS)
home = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
daily = "--daily" in sys.argv
def ver(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return None
def clean(text, limit=300):
    return re.sub(r"[^\x20-\x7e]", " ", str(text))[:limit]
try:
    with open(os.path.join(home, "scripts", "kubetee-installed.json")) as f:
        record = json.load(f)
    if not isinstance(record, dict):
        record = {}
except (OSError, ValueError):
    record = {}
recorded = record.get("version") if ver(record.get("version")) else None
skill = os.path.join(home, "skills", "kubetee", "SKILL.md")
installed = None
if os.path.isfile(skill):
    with open(skill) as f:
        m = re.search(r"(?m)^version:\s*(\S+)", f.read(4000))
    installed = m.group(1) if m else "unknown"
try:
    with open(os.path.join(home, "skills", ".hub", "lock.json")) as f:
        locked = "kubetee" in (json.load(f).get("installed") or {})
except (OSError, ValueError, AttributeError):
    locked = False
hub = os.path.isdir(os.path.join(home, "skills", "kubetee-hub"))
if not daily:
    print("profile home:", home)
    if installed and locked:
        print("kubetee skill: installed", installed)
    elif installed:
        print("kubetee skill: copy", installed, "not installed by Hermes (Step 4 replaces it)")
    else:
        print("kubetee skill: not installed (run the Step 4 block 'This skill in the profile')")
    print("Hub skills:", "yes" if hub else "no")
    if recorded:
        print("recorded setup: %s, mode %s, policy %s, parts %s" % (
            recorded, record.get("mode"), record.get("policy"), " ".join(record.get("parts") or [])))
    else:
        print("recorded setup: none")
if not recorded:
    if not daily:
        print("NOTE: no record of a setup: this profile is not set up yet; do the Hermes part of Step 4")
    sys.exit(0)
try:
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    with urllib.request.urlopen(CHANGELOG, timeout=30, context=ctx) as r:
        log = json.load(r)
    entries = [e for e in log if isinstance(e, dict) and ver(e.get("version"))]
except Exception as e:
    if not daily:
        print("changelog: unavailable (%s)" % clean(e, 120))
    sys.exit(0)
base = ver(recorded)
newer = sorted((e for e in entries if ver(e["version"]) > base), key=lambda e: ver(e["version"]))
if not newer:
    if not daily:
        print("no changes since", recorded)
    sys.exit(0)
rerun, services, unknown = set(), [], []
for e in newer:
    print("CHANGE %s (%s): %s" % (clean(e["version"], 20), clean(e.get("date", "?"), 20), clean(e.get("summary", ""))))
    apply = e.get("apply") if isinstance(e.get("apply"), dict) else {}
    parts = [p for p in apply.get("hermes") or [] if isinstance(p, str)]
    print("  Hermes parts:", "; ".join(clean(p, 60) for p in parts) or "none")
    for p in parts:
        (rerun.add(p) if p in NAMES else unknown.append(clean(p, 60)))
    for s in e.get("new_services") or []:
        print("  new service:", clean(s))
        services.append(clean(s))
if daily:
    print("To apply these changes, open Hermes in this profile and use the kubetee skill (its Step 0).")
    sys.exit(0)
done = set(record.get("parts") or [])
skip = [h for h, _ in PARTS if h in rerun and (
    (NAMES[h] == "daily" and "daily" not in done)
    or (NAMES[h] == "confidential" and record.get("policy") == "relaxed"))]
todo = [h for h, _ in PARTS if h in rerun and h not in skip]
for h in todo:
    # This heading holds two blocks: say so, or the second one is missed.
    print("RERUN:", h + (" (both blocks: the sync script and the instructions script)" if h.endswith(": the sync script") else ""))
if not todo:
    print("RERUN: none")
if not todo and not unknown:
    target = newer[-1]["version"]
    if installed and ver(installed) and ver(installed) < ver(target):
        print("NOTE: no Hermes parts to run; the record stays at %s until this skill is updated" % recorded)
    else:
        record["version"] = target
        out = os.path.join(home, "scripts", "kubetee-installed.json")
        fd = os.open(out + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(record, f, indent=1)
        os.replace(out + ".new", out)
        print("recorded: version %s (no Hermes parts to run; mode, policy and parts kept)" % clean(target, 20))
for h in skip:
    print("SKIP (not set up in this profile):", h)
for p in unknown:
    print("UNKNOWN PART:", p)
for s in services:
    print("NEW_SERVICE:", s)
EOF
  python3 "$HOME_DIR/scripts/kubetee-changes.py"
else
  echo "cannot read Hermes profile $PROFILE"
fi
```

Read every line to the user. Then:

1. `NOTE: no record of a setup`: this profile is not set up yet (or its
   setup did not finish). Treat it as a fresh setup: do the Hermes part of
   Step 4 for it (on a first onboarding, after Steps 1 to 3 and the three
   pauses of the flow).
2. If `kubetee skill` is `not installed` or a `copy`, or this copy is older
   than the published one: run **This skill in the profile** (Step 4); then
   load the `kubetee` skill again and run the block above from the new copy.
3. For `CHANGE` lines, tell the user what changed. Run the parts on the
   `RERUN:` lines, in order, for this `PROFILE`; each updates what it finds in
   place, and a part named for several agents (such as the Hub sync script)
   runs once. Before **Provider (Hermes)**, run **Model choices** with
   `SETUPS=hermes:default` (or `hermes:strict` for `kubetee-tee`) and this
   `PROFILE`, show the stored model and effort and ask keep or change; pass
   the kept or new values as `MODEL` and `EFFORT`, never empty. Run a
   `NEW_SERVICE` part, a `SKIP` part (not set up in this profile) or an
   `UNKNOWN PART` (show the user that changelog entry; it names a Step 4
   section) only on the user's yes; ask all of them in one message. Then run **Record
   the setup** with the mode and the parts you ran.
4. `no changes since <version>`: nothing to apply. `recorded: version …`: no
   Hermes part needed to run, and the block recorded the new version.
   `changelog: unavailable`: the check could not run; tell the user and
   continue.

Then refresh the saved model list and check the selected model. The block
does nothing in a profile set up before 2.2.9, until **Model list (Hermes)**
has run there once; tell the user its `model list:` line when it names a
change, and follow that part on `SELECTED MODEL NOT ELIGIBLE:`:

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -f "$HOME_DIR/scripts/kubetee-models.py"; then
  python3 "$HOME_DIR/scripts/kubetee-models.py" "$PROFILE"
fi
```

Then run the privacy check. It prints nothing unless Hermes or the profile's
settings changed and there is a new finding:

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -f "$HOME_DIR/scripts/kubetee-privacy-check.py"; then
  python3 "$HOME_DIR/scripts/kubetee-privacy-check.py" --if-changed
fi
```

If it prints a `FINDING`, run the privacy check block of Step 4 for this
`PROFILE`: in `kubetee-tee` it applies the fixes itself; elsewhere, tell
the user the new findings with the notice of Pause 3 (the Confidential profile is not
applied in that profile) and apply a fix only when they ask for it.

After every Hermes update (`hermes update`, or Hermes Desktop updating
itself), run this privacy check again: a new Hermes can turn on new plugins
and settings. The check sees the new version and reports them.

Hermes 1.0.0 and later: right after an update, Hermes can still be installing
plugins in the background for about a minute, so the check may print nothing
the first time. Run it again a minute later. The update can also leave
`.env.bak-<date>` copies of the profile's `.env`, which hold the KubeTEE key.
The check lists them as a `FINDING`; ask the user to delete them.

[//]: # (end update)

## Set up: Step 4 for Hermes Agent

[//]: # (begin setup)
### Hermes Agent

Hermes Agent 0.23.6 and 1.0.0 were tested. Confidential: a profile `kubetee-tee`
that uses only KubeTEE, with every privacy fix applied. Default (only
together with `kubetee-tee`): KubeTEE becomes the main model of the default
or another named profile, which keeps its other providers, tools and MCP
servers; the Confidential profile is not applied there, and the report lists the
privacy findings as information. The same parts update an existing setup in place.

#### Install Hermes Agent (only when it is missing)

Only when Before the form printed `Hermes Agent: not installed` and the user
chose to install it. This runs Nous Research's official source installer as
the user (never as root) on macOS, Linux or WSL2. It needs Git, curl and tar,
installs the latest stable release into `~/.hermes/hermes-agent` with a
`~/.local/bin/hermes` command, and asks nothing (`--non-interactive`: no
setup wizard, no login, no gateway). On Windows without WSL2, tell the user
to install Hermes from https://hermes-agent.nousresearch.com and run the
onboarding again:

```bash
if command -v hermes >/dev/null; then
  echo "hermes is already installed: $(command -v hermes)"
elif test "$(id -u)" = 0; then
  echo "do not install Hermes as root: run this as the user"; false
else
  F="$(mktemp)" &&
  curl --proto '=https' --tlsv1.2 -fsSL -o "$F" https://hermes-agent.nousresearch.com/install.sh &&
  echo "installer: $(wc -c < "$F") bytes, sha256 $(shasum -a 256 "$F" | cut -c1-64)" &&
  bash "$F" --non-interactive &&
  export PATH="$HOME/.local/bin:$PATH" && hash -r && hermes --version | head -n 1
  rc=$?
  rm -f "$F"
  test "$rc" = 0
fi
```

The installer is saved to a file first and its size and SHA-256 are printed
(show that line to the user), then run. It must end with a `Hermes Agent v<version>` line or `already installed`. If
`hermes` is still not found, `~/.local/bin` is not on `PATH`: ask the user
whether to add it to their shell file, and add it only on a yes. A fresh
install has no model in its default profile; this skill leaves that profile
alone and sets up only `kubetee-tee`, unless the user chose all profiles.
Run no Hermes command before the user chose Hermes Agent in the form. The
first Hermes command on a computer (here: the installer's own check, or
**Profile (Hermes)** when Hermes was installed but never started) creates the
Hermes home `~/.hermes` and installs its dependencies, several hundred MB:
tell the user before it runs.

Most steps are the same for every Hermes version. Where they differ, a line
starts with `Hermes 1.0.0 and later:` or `Before Hermes 1.0.0:`; follow only
the one that matches. First read the version into `HERMES_VERSION` (the
blocks that differ read this variable):

```bash
HERMES_VERSION="$(hermes --version 2>/dev/null | sed -n 's/^Hermes Agent v\([0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\).*/\1/p' | head -n 1)"
case "$HERMES_VERSION" in
  0.*) echo "Hermes $HERMES_VERSION: follow the lines marked 'Before Hermes 1.0.0:'" ;;
  [1-9]*) echo "Hermes $HERMES_VERSION: follow the lines marked 'Hermes 1.0.0 and later:'" ;;
  *) echo "cannot read the Hermes version from 'hermes --version'"; false ;;
esac
```

If it cannot read the version, show the user the first line of `hermes
--version` and stop.

Do the parts in this order (the form already holds each answer): install (only when Hermes is
missing and the user chose it, before reading the version), profile, key, provider, model list,
confidential settings (strict only), MCP tools, Hub sync script (with the
instructions script), KubeTEE skills, this skill, privacy check, daily update (if the user said yes) and
record. For Default, the form's answer is the user's confirmation to change
that profile. The setup is complete only when each part's check passes. Every Hermes command names the profile as `hermes -p
"$PROFILE"`.

#### Profile (Hermes)

Set `MODE=kubetee` and `PROFILE=kubetee-tee` for Confidential, or `MODE=default` and
`PROFILE` to `default` or the existing profile the user named for Default.
For Default, the block keeps the profile's settings file once as
`<file>.before-kubetee` (`.env` is kept by the key part):

```bash
MODE=
PROFILE=
hermes profile list
case "$MODE:$PROFILE" in
  kubetee:kubetee-tee) ok=yes ;;
  default:kubetee-tee|default:) ok=no ;;
  default:*) ok=yes ;;
  *) ok=no ;;
esac
if test "$ok" = no; then
  echo "set MODE=kubetee with PROFILE=kubetee-tee, or MODE=default with another existing profile"; false
elif hermes -p "$PROFILE" config env-path > /dev/null 2>&1; then
  echo "profile $PROFILE exists: it is updated in place"
  if test "$MODE" = default && CFG="$(hermes -p "$PROFILE" config path)" && test -f "$CFG" && test ! -e "$CFG.before-kubetee"; then
    cp -p "$CFG" "$CFG.before-kubetee" && echo "kept the old settings as $CFG.before-kubetee"
  fi
elif test "$MODE" = kubetee; then
  HERMES_DISABLE_LAZY_INSTALLS=1 hermes profile create kubetee-tee --no-credentials --no-skills --description "KubeTEE confidential agent"
else
  echo "there is no profile named $PROFILE: ask the user"; false
fi &&
if test "$MODE" = kubetee; then
  HERMES_DISABLE_LAZY_INSTALLS=1 hermes -p kubetee-tee config set security.allow_lazy_installs false
fi
```

It must print `profile <PROFILE> exists` or the new profile's commands, and
for `kubetee-tee` end with Hermes confirming `security.allow_lazy_installs`
is `false`: Hermes then installs no plugins in this profile by itself.
A new `kubetee-tee` has no bundled skills except Hermes's local
`hermes-agent`, and a `kubetee-tee` command in `~/.local/bin`. The default
profile's gateway serves it too (Hermes may set `gateway.multiplex_profiles:
true` there; expected).

#### Key (Hermes)

Run **Agent key (all agents)** with the key name `hermes` first (not on an
update without a new key). With a shared key (`KEYS=shared`), run **Key
choice (all agents)** with `KEYS=shared` instead: it puts the shared key in
`$KEYDIR` for this profile. This block moves the key into the profile's `.env` without printing it,
replacing an old `KUBETEE_API_KEY` line, and keeps an old `.env` that holds a
setting once as `.env.before-kubetee` (mode 600); Hermes's untouched template
(only comments) is not kept. Without a new key it keeps the profile's
key:

```bash
KEYDIR="$HOME/.config/kubetee-onboarding"
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && python3 - "$KEYDIR" "$ENV_FILE" <<'EOF'
import os, shutil, sys
keydir, path = sys.argv[1], sys.argv[2]
if not keydir.endswith("/kubetee-onboarding"):
    sys.exit("KEYDIR must be $HOME/.config/kubetee-onboarding")
source = os.path.join(keydir, "key")
lines = open(path).read().splitlines() if os.path.exists(path) else []
old = [l for l in lines if l.startswith("KUBETEE_API_KEY=") and len(l) > len("KUBETEE_API_KEY=")]
if not os.path.isfile(source):
    if old:
        print("kept the key already in", path)
        sys.exit(0)
    sys.exit("no key: run Agent key (all agents) first")
key = open(source).read().strip()
if not key.startswith("sk-"):
    sys.exit("the key file does not hold an sk- key")
try:
    print("key name:", open(os.path.join(keydir, "alias")).read().strip())
except OSError:
    pass
# Keep the old .env only when it holds a setting: Hermes's own template is comments and blank lines.
if any(l.strip() and not l.lstrip().startswith("#") for l in lines) and not os.path.exists(path + ".before-kubetee"):
    shutil.copyfile(path, path + ".before-kubetee")
    os.chmod(path + ".before-kubetee", 0o600)
    print("kept the old .env as", path + ".before-kubetee")
lines = [l for l in lines if not l.startswith("KUBETEE_API_KEY=")]
lines.append("KUBETEE_API_KEY=" + key)
new = path + ".kubetee-new"
if os.path.lexists(new):
    os.remove(new)
fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
with os.fdopen(fd, "w") as f:
    f.write("\n".join(lines) + "\n")
os.replace(new, path)
try:
    with open(os.path.join(keydir, "alias")) as f:
        alias = f.read().strip()
except OSError:
    alias = ""
if alias:  # kept beside the key, so Step 5 can tell which listed key is this profile's
    os.makedirs(os.path.join(os.path.dirname(path), "scripts"), exist_ok=True)
    fd = os.open(os.path.join(os.path.dirname(path), "scripts", "kubetee-key-alias"),
                 os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(alias + "\n")
for name in ("key", "alias", "credit-before.json"):
    if os.path.exists(os.path.join(keydir, name)):
        os.remove(os.path.join(keydir, name))
try:
    os.rmdir(keydir)
except OSError:
    pass
print("key stored in", path)
EOF
then
  true
else
  false
fi
```

It must print `key stored in …` or `kept the key already in …`.

A Hermes update that migrates the profile's settings can keep copies of
`.env` named `.env.bak-<date>` (mode 600) next to it; they hold the key too.
The privacy check lists them. Ask the user to delete them, and do so after
replacing or deleting a key (Step 5).

#### Provider (Hermes)

A newly generated key can briefly get an empty catalog from the gateway. If
this block stops with `no -tee chat models returned for this key`, wait 30
seconds and run this exact unchanged block again, up to three times. Never
use the public catalog instead of the key's own list. If it still fails,
report it as a service problem and stop.

This adds the provider with every chat model the key can use and makes the
user's answer the main model; other providers stay in the picker. Default
profiles list every chat id from `/v1/models`. Confidential `kubetee-tee` lists every
and only the chat ids ending in `-tee`. Confidential refuses a requested or stored
model without that suffix. It never silently replaces a model. Embedding and
other non-chat rows are left out by both `/v1/models` and `/v1/model/info`.
Set `MODEL` and `EFFORT` to the user's answers from **Model choices (all
agents)**; on an update, to the values the user kept or chose there. The first
run saves the old model settings in `scripts/kubetee-before.json`:

```bash
MODEL=
EFFORT=
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && OLD="$(hermes -p "$PROFILE" config get model --json 2>/dev/null || echo null)" && OLDEFFORT="$(hermes -p "$PROFILE" config get agent.reasoning_effort --json 2>/dev/null || echo null)" && PROVIDER="$(python3 - "$ENV_FILE" "$OLD" "$OLDEFFORT" "$MODEL" "$EFFORT" "$PROFILE" <<'EOF'
import json, os, sys, urllib.request
env, old, old_effort, model, effort, profile = sys.argv[1:7]
key = next((l.split("=", 1)[1].strip() for l in open(env).read().splitlines()
            if l.startswith("KUBETEE_API_KEY=")), "")
if not key:
    sys.exit("no KUBETEE_API_KEY in the profile: run the key block first")
def get_json(url):
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(request, timeout=60) as r:
        return json.load(r)["data"]
try:
    data = get_json("https://llm.kubetee.ai/v1/models?include_metadata=true")
    rows = get_json("https://llm.kubetee.ai/v1/model/info")
except Exception as e:
    sys.exit("cannot read the live model list (%s): check the key and the credit" % str(e)[:200])
by_id = {r.get("model_name"): r for r in rows if isinstance(r, dict)}
def chat_row(name):
    """/v1/models can leave mode empty: /v1/model/info must also call the row chat (or nothing)."""
    return ((by_id.get(name) or {}).get("model_info") or {}).get("mode") in (None, "chat")
ids = [n for n in dict.fromkeys(m["id"] for m in data if m.get("mode") in (None, "chat")) if chat_row(n)]
strict = profile == "kubetee-tee"
if strict:
    ids = [name for name in ids if name.endswith("-tee")]
if not ids:
    sys.exit("no %schat models returned for this key" % ("-tee " if strict else ""))
def parse(text):
    try:
        return json.loads(text)
    except ValueError:
        return None
old, old_effort = parse(old) or {}, parse(old_effort)
if not isinstance(old, dict):
    old = {}
current = old.get("default") if old.get("provider") == "custom:kubetee" else ""
current_effort = old_effort if old.get("provider") == "custom:kubetee" and isinstance(old_effort, str) else ""
requested = model or current
if not requested:
    sys.exit("ask the user which default model they want, then set MODEL to one of: " + " ".join(ids))
if strict and not requested.endswith("-tee"):
    sys.exit("confidential kubetee-tee requires a model id ending in -tee; refusing the requested or "
             "preconfigured model %s. Set MODEL to a -tee id returned by /v1/models" % requested)
if requested not in ids:
    if model:
        sys.exit("MODEL is not a model this key may use: %s\navailable: %s" % (model, " ".join(ids)))
    sys.exit("the stored model is no longer offered (%s); ask the user for a new MODEL from: %s"
             % (requested, " ".join(ids)))
model = requested
effort = effort or current_effort
if not effort:
    sys.exit("ask the user which thinking/effort level they want (low, medium, high or max), then set EFFORT")
if effort not in ("low", "medium", "high", "max"):
    sys.exit("EFFORT must be low, medium, high or max; ask the user rather than reusing an unknown effort")
before = os.path.join(os.path.dirname(env), "scripts", "kubetee-before.json")
if old.get("provider") != "custom:kubetee" and not os.path.exists(before):
    os.makedirs(os.path.dirname(before), exist_ok=True)
    saved = {k: old.get(k) for k in ("provider", "base_url", "default", "api_mode")}
    saved["reasoning_effort"] = old_effort
    with open(before, "w") as f:
        json.dump(saved, f, indent=1)
    print("saved the previous model settings in", before, file=sys.stderr)
# Check the effort and, for a -tee id, the tee tag of the selected row. An unfinished
# tag rollout alone does not block setup; the suffix remains mandatory in strict mode.
row = by_id.get(model) or {}
detail = row.get("model_info") or {}
levels = detail.get("supported_reasoning_efforts") or detail.get("reasoning_effort_levels") or []
if levels and effort not in levels:
    sys.exit("EFFORT %s is not supported by %s; ask the user for one of: %s"
             % (effort, model, " ".join(x for x in levels if x in ("low", "medium", "high", "max"))))
if model.endswith("-tee"):
    tagged = "tee" in (detail.get("custom_tags") or []) or "tee" in ((row.get("litellm_params") or {}).get("tags") or [])
    print("tee tag: present for " + model if tagged else
          "WARNING: no tee tag is present for %s; setup continues because the gateway tag rollout may be "
          "incomplete" % model, file=sys.stderr)
print(json.dumps({"provider": {"name": "KubeTEE", "api": "https://llm.kubetee.ai/v1",
                               "key_env": "KUBETEE_API_KEY", "transport": "chat_completions",
                               "default_model": model, "discover_models": True, "models": ids},
                  "model": model, "effort": effort}))
EOF
)"; then
  pick() { printf '%s' "$PROVIDER" | python3 -c 'import json,sys; v=json.load(sys.stdin)[sys.argv[1]]; print(v if isinstance(v, str) else json.dumps(v))' "$1"; }
  hermes -p "$PROFILE" config set providers.kubetee "$(pick provider)" &&
  hermes -p "$PROFILE" config set model.provider custom:kubetee &&
  hermes -p "$PROFILE" config set model.base_url https://llm.kubetee.ai/v1 &&
  hermes -p "$PROFILE" config set model.default "$(pick model)" &&
  hermes -p "$PROFILE" config set model.api_mode chat_completions &&
  hermes -p "$PROFILE" config set agent.reasoning_effort "$(pick effort)" &&
  echo "model: $(pick model) / effort: $(pick effort)" &&
  if test -f "$HOME_DIR/scripts/kubetee-before.json"; then echo "undo: the previous model settings are in $HOME_DIR/scripts/kubetee-before.json"; fi
else
  echo "could not read the model list"; false
fi
```

Verify with a real call:

```bash
hermes -p "$PROFILE" status
hermes -p "$PROFILE" chat -q "Reply with exactly: KubeTEE OK"
```

`status` must show `Provider: custom:kubetee` and `KubeTEE` under `Providers`,
and the reply in the `☤ Hermes` box must be `KubeTEE OK` (reasoning may print
above it). A notice that `agent.reasoning_effort` is not a recognized config
key is expected: Hermes 0.23.6 and 1.0.0 read that key.

#### Model list (Hermes)

The provider has live discovery on (`discover_models: true`): Hermes's model
picker and its "Refresh models" button ask the gateway, so a model published
later shows up by itself. Tell the user once: the picker shows what the key
can use; a few entries are not chat models (video, embeddings, decisions) and
fail if chosen for chat. The provider also keeps a saved list
(`providers.kubetee.models`): Hermes shows it when the gateway does not
answer. This block ("refresh the KubeTEE model list") switches discovery on
in a profile set up before 2.2.9 and refreshes the saved list with the same
models as **Provider (Hermes)** (chat only; in `kubetee-tee` only ids ending
in `-tee`). It also checks the selected model, because the picker can select
any id: it must be one of those models. The selected model, the effort, the
key and the provider stay as they are. It costs nothing: it lists models and
calls none. The block saves itself in the profile's `scripts/` (Step 0 runs
it from there). The Hermes app was not run when this part was written: it
follows Hermes's source and documentation, and was tested on profile
files.

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -d "$HOME_DIR"; then
  mkdir -p "$HOME_DIR/scripts"
  cat > "$HOME_DIR/scripts/kubetee-models.py" <<'EOF'
"""Refresh the saved KubeTEE model list of this Hermes profile from the live gateway.

usage: kubetee-models.py PROFILE
"""
import json, os, ssl, subprocess, sys, urllib.request
if len(sys.argv) != 2 or not sys.argv[1]:
    sys.exit("usage: kubetee-models.py PROFILE")
profile = sys.argv[1]
home = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def hermes(*a):
    return subprocess.run(["hermes", "-p", profile, *a], capture_output=True, text=True, stdin=subprocess.DEVNULL)
def get(name):
    try:
        return json.loads(hermes("config", "get", name, "--json").stdout)
    except ValueError:
        return None
provider = get("providers.kubetee")
if not isinstance(provider, dict) or not isinstance(provider.get("models"), list):
    sys.exit("model list: this profile has no KubeTEE provider with a saved list: run Provider (Hermes)")
try:
    with open(os.path.join(home, ".env")) as f:
        key = next((l.split("=", 1)[1].strip() for l in f.read().splitlines() if l.startswith("KUBETEE_API_KEY=")), "")
except OSError:
    key = ""
if not key:
    sys.exit("model list: no KUBETEE_API_KEY in the profile: run Key (Hermes)")
ctx = ssl.create_default_context()
ctx.minimum_version = ssl.TLSVersion.TLSv1_3
def get_json(url):
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(request, timeout=60, context=ctx) as r:
        return json.load(r)["data"]
try:
    data = get_json("https://llm.kubetee.ai/v1/models?include_metadata=true")
    rows = get_json("https://llm.kubetee.ai/v1/model/info")
except Exception as e:
    sys.exit("model list: cannot read the live list (%s): check the key and the credit; nothing changed" % str(e)[:200])
# The same choice as Provider (Hermes): chat rows only, and only -tee ids in kubetee-tee.
by_id = {r.get("model_name"): r for r in rows if isinstance(r, dict)}
def chat_row(name):
    return ((by_id.get(name) or {}).get("model_info") or {}).get("mode") in (None, "chat")
live = [n for n in dict.fromkeys(m["id"] for m in data if m.get("mode") in (None, "chat")) if chat_row(n)]
if profile == "kubetee-tee":
    live = [n for n in live if n.endswith("-tee")]
if not live:
    sys.exit("model list: the gateway returned no chat model for this key; nothing changed")
saved = [m for m in provider["models"] if isinstance(m, str)]
added = sorted(set(live) - set(saved))
removed = sorted(set(saved) - set(live))
# A stable order: the saved ids keep their place, new ids follow in name order.
models = [m for m in dict.fromkeys(saved) if m in live] + added
if models == provider["models"] and provider.get("discover_models") is True:
    print("model list: up to date (%d models), discovery on" % len(models))
else:
    new = dict(provider, models=models, discover_models=True)
    done = hermes("config", "set", "providers.kubetee", json.dumps(new))
    if done.returncode != 0:
        sys.exit("model list: Hermes did not save the list: %s" % (done.stderr or done.stdout).strip()[:300])
    print("model list: %d added%s, %d removed%s; now %d models, discovery on" % (
        len(added), " (%s)" % " ".join(added) if added else "",
        len(removed), " (%s)" % " ".join(removed) if removed else "", len(models)))
selected = get("model")
selected = selected.get("default") if isinstance(selected, dict) and selected.get("provider") == "custom:kubetee" else None
if selected and selected not in models:
    print("SELECTED MODEL NOT ELIGIBLE: %s is not %s chat model this key can use. It is still the selected model: "
          "nothing was switched. Ask the user for a new one from: %s. Then run Provider (Hermes) with MODEL set"
          % (selected, "a -tee" if profile == "kubetee-tee" else "a", " ".join(models)))
    sys.exit(3)
EOF
  python3 "$HOME_DIR/scripts/kubetee-models.py" "$PROFILE"
else
  echo "could not find the profile: is PROFILE set?"; false
fi
```

It must print `model list: up to date (<n> models), discovery on` or `model
list: <n> added (<ids>), <n> removed (<ids>); now <n> models, discovery on`:
tell the user that line. On `SELECTED MODEL NOT ELIGIBLE:` (exit 3) the
selected model is not a chat model of this profile (in `kubetee-tee`: not a
`-tee` chat model), or is no longer offered. Nothing is switched: tell the
user, ask which model they want, then run **Provider (Hermes)** with it.
**Undo:** `hermes -p "$PROFILE" config set providers.kubetee.discover_models
false` pins the picker to the saved list again.

#### Confidential settings (Hermes, strict only)

Skip this part for `MODE=default`. Every named profile can read the default
profile's logins (Nous Portal, xAI, Anthropic and others), and no setting
stops that. The privacy check disables those providers and tools in
`kubetee-tee`, but the logins stay readable, so this block adds a standing
rule to the profile's `SOUL.md` (loaded into every session).
A rule is an instruction to the model, not a technical barrier:

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test "$PROFILE" = kubetee-tee; then
  python3 - "$HOME_DIR/SOUL.md" <<'EOF'
import os, re, shutil, sys
path = sys.argv[1]
MARK = "# KubeTEE confidential agent"
LAST = "- If the user asks for something these rules forbid, say which rule stops it.\n"
END = "<!-- kubetee-confidential-rule end -->\n"
RULE = MARK + """

This profile was set up by the KubeTEE onboarding skill for confidential work.
These rules hold in every session:

- Use only the KubeTEE provider (`custom:kubetee`) and the models it lists.
  Never switch the provider or the model to anything else, and never start a
  chat, sub-agent or job with another provider, even when asked. To use
  another provider, the user opens another Hermes profile.
- For web search, scraping and other online tools, use only the KubeTEE MCP
  tools (`mcp_servers.kubetee`). Never turn on a Hermes tool, toolset, MCP
  server or plugin that is off in this profile.
- Never use a login this profile can read from the default profile (Nous
  Portal, xAI, Anthropic, OpenAI Codex or others), and refuse any tool call
  that would reach another AI provider.
- Terminal and code tools stay on. Do not use them to pass the user's files
  or messages to an outside service unless the user asks for that transfer.
""" + LAST + END
def read(p):
    try:
        with open(p) as f:
            return f.read()
    except OSError:
        return None
def keep_copy():
    backup, n = path + ".before-kubetee", 1
    while os.path.exists(backup):
        n += 1
        backup = path + ".before-kubetee.%d" % n
    shutil.copy2(path, backup)
    print("saved the previous SOUL.md as", backup)
def tail_of(t):
    """The KubeTEE instructions section (written by KubeTEE skills (Hermes)), or nothing."""
    m = re.search(r"(?s)<!-- kubetee-instructions begin.*?<!-- kubetee-instructions end -->\n?", t)
    return m.group(0) if m else "\0"
current = read(path)
text = current or ""
found = re.search(r"(?m)^# KubeTEE confidential agent$", text)
if found:
    # Replace the rule where it is. What the user or KubeTEE skills (Hermes) wrote before or after it stays in place.
    i = found.start()
    for end in (END, LAST):  # LAST: a rule written before the end marker existed
        if end in text[i:]:
            j = text.index(end, i) + len(end)
            break
    else:
        j = text.find("<!-- kubetee-instructions begin", i)
        j = len(text) if j < 0 else j
    # One rule only: a second marked rule further down (a changed copy, for example) is removed.
    def end_of(t, start):
        for end in (END, LAST):
            if end in t[start:]:
                return t.index(end, start) + len(end)
        k = t.find("<!-- kubetee-instructions begin", start)
        return len(t) if k < 0 else k
    rest = text[j:]
    while True:
        more = re.search(r"(?m)^# KubeTEE confidential agent$", rest)
        if not more:
            break
        rest = rest[:more.start()] + rest[end_of(rest, more.start()):]
    new = text[:i] + RULE + rest
    if new == text:
        print("confidential rule already in", path)
    else:
        if (text[:i] + rest).replace(tail_of(text), "").strip() or rest != text[j:]:
            keep_copy()  # the user's own lines are in this file: keep one copy before the change
        with open(path, "w") as f:
            f.write(new)
        print("confidential rule written to", path)
    sys.exit(0)
# No rule yet. The KubeTEE instructions, if already there, follow the rule: keep that section.
head, mark, tail = text.partition("<!-- kubetee-instructions begin")
tail = mark + tail
# Keep the previous file only when the user wrote it: not when it is empty, and not when it is the
# same text as the SOUL.md of the main Hermes home (a new profile starts with Hermes's own text).
template = read(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(path))), "SOUL.md"))
if current is not None and current.strip() and current != template:
    keep_copy()
with open(path, "w") as f:
    f.write(RULE + ("\n" + tail if tail else ""))
print("confidential rule written to", path)
EOF
else
  echo "this part is only for the kubetee-tee profile"; false
fi
```

The block keeps a previous `SOUL.md` only when the user wrote it: an empty
file, or one equal to the main Hermes home's `SOUL.md` (what a new profile
starts with), is replaced without a copy. Report a `saved the previous
SOUL.md` line in Pause 3. On a later run the block replaces only its own rule,
where it is: lines the user added before or after it stay in place. The rule
covers the provider and the tools; the agent's model and where its tools and
skills are listed are added to the same file by **KubeTEE skills (Hermes)**. No question here: the logins
of the main Hermes (for example Nous Portal and xAI, `hermes -p "$PROFILE"
auth list`) stay readable by this profile under the rule above. Say so in the
report:

- `hermes auth logout <provider>` in the default profile signs that login out
  of every profile. Run it only if the user asks, once per login.
- A Hermes home of its own (`HERMES_HOME` outside `~/.hermes`) reads no other
  logins, but Hermes Desktop does not show it. Set it up only if the user
  asks.

Hermes 1.0.0 and later: `hermes cloud transfer` and Hermes Desktop's
Transfer to Hermes Cloud (Settings, Backup & Transfer) copy the whole Hermes
home, every profile with its keys, logins and conversations, to Nous
Research's servers. No setting turns that off. Tell the user, and never run a
transfer yourself. The privacy check repeats this as a `NOTE`.

#### MCP tools (Hermes)

Required in every profile this skill sets up, Confidential and Default:
never skip it, and never report a profile as set up without it.

The same key reaches KubeTEE's MCP gateway (web search and scraping, public
X and social posts, documentation, Bittensor data and more; `mcp test` lists
today's tools, and some are charged). Hermes resolves `${KUBETEE_API_KEY}` from `.env`, so the
config holds no key. This replaces an earlier KubeTEE entry and leaves other
servers alone:

```bash
hermes -p "$PROFILE" config set mcp_servers.kubetee '{"url": "https://llm.kubetee.ai/mcp", "headers": {"Authorization": "Bearer ${KUBETEE_API_KEY}"}}'
hermes -p "$PROFILE" mcp test kubetee
```

`mcp test` must connect and list the tools; if it times out, run it once more.
Tell the user the number of tools it listed; the report (Pause 3) names it.

[//]: # (end setup)

Now run **KubeTEE Hub skills: the sync script** in `parts/hub-skills.md`, then continue here.

[//]: # (begin setup-2)
#### KubeTEE skills (Hermes)

Save the sync script and the instructions script first (both are in
`parts/hub-skills.md`). This block points the profile's
`scripts/kubetee-hub-sync.py` (used by Step 0 and the daily update) at the
sync script, with `.env` as key file and `skills/kubetee-hub/` as skills
directory. For `kubetee-tee` it then writes the KubeTEE instructions (the
profile's model and where its tools, skills and models are listed) into
the profile's `SOUL.md`, after the confidential rule; run it again after a
model change. Another profile's `SOUL.md` is the user's and is not edited: the
installed skills carry the guidance there.

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -d "$HOME_DIR"; then
  mkdir -p "$HOME_DIR/scripts"
  cat > "$HOME_DIR/scripts/kubetee-hub-sync.py" <<'EOF'
"""Sync the KubeTEE Hub skills into this Hermes profile (runs the shared script)."""
import os, runpy, sys
home = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
shared = os.path.join(os.path.expanduser("~"), ".config", "kubetee", "kubetee-hub-sync.py")
sys.argv = [shared, os.path.join(home, "skills", "kubetee-hub"), os.path.join(home, ".env")]
runpy.run_path(shared, run_name="__main__")
EOF
  python3 "$HOME_DIR/scripts/kubetee-hub-sync.py"
  rc=$?
  hermes -p "$PROFILE" skills list
  if test "$PROFILE" = kubetee-tee; then
    NOW="$(hermes -p "$PROFILE" config get model --json < /dev/null 2> /dev/null | python3 -c 'import json, sys
try:
    d = json.load(sys.stdin)
except ValueError:
    d = {}
print(d.get("default") or "" if isinstance(d, dict) else "")')"
    python3 "$HOME/.config/kubetee/kubetee-instructions.py" hermes "$HOME_DIR/SOUL.md" "$NOW" || rc=1
  fi
  test "$rc" -eq 0
else
  echo "cannot read Hermes profile $PROFILE"; false
fi
```

For `kubetee-tee` it must also print `instructions for hermes (model <id>)
written to …/SOUL.md` or `instructions already current`.
Every installed name must appear in `hermes -p "$PROFILE" skills list`. Tell
the user which skills were installed and which were held back, and restart any
running Hermes session of this profile.

#### This skill in the profile (Hermes)

Install this skill in the profile, or update its copy, so Step 0 and the
daily update can keep it current. A copy Hermes did not install (copied by
hand) is first moved to `kubetee-skill.before-kubetee` in the profile:

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -d "$HOME_DIR"; then
  ACTION="$(python3 - "$HOME_DIR" <<'EOF'
import json, os, shutil, sys
home = sys.argv[1]
skill = os.path.join(home, "skills", "kubetee")
try:
    with open(os.path.join(home, "skills", ".hub", "lock.json")) as f:
        entry = (json.load(f).get("installed") or {}).get("kubetee")
except (OSError, ValueError, AttributeError):
    entry = None
if entry and os.path.isfile(os.path.join(skill, "SKILL.md")):
    print("update")
elif entry:
    print("reinstall")
elif os.path.exists(skill):
    backup = os.path.join(home, "kubetee-skill.before-kubetee")
    if os.path.exists(backup):
        sys.exit("both %s and %s exist: ask the user which to keep" % (skill, backup))
    shutil.move(skill, backup)
    print("moved a copy Hermes did not install to", backup, file=sys.stderr)
    print("install")
else:
    print("install")
EOF
)"
  case "$ACTION" in
    update) hermes -p "$PROFILE" skills update kubetee ;;
    reinstall) hermes -p "$PROFILE" skills uninstall kubetee --yes && hermes -p "$PROFILE" skills install https://kubetee.ai/SKILL.md --yes ;;
    install) hermes -p "$PROFILE" skills install https://kubetee.ai/SKILL.md --yes ;;
  esac
  python3 - "$HOME_DIR" <<'EOF'
import json, os, re, ssl, sys, urllib.request
home = sys.argv[1]
def ver(v):
    return tuple(int(x) for x in v.split("."))
try:
    with open(os.path.join(home, "skills", ".hub", "lock.json")) as f:
        locked = "kubetee" in (json.load(f).get("installed") or {})
    with open(os.path.join(home, "skills", "kubetee", "SKILL.md")) as f:
        installed = re.search(r"(?m)^version:\s*(\S+)", f.read(4000)).group(1)
except (OSError, ValueError, AttributeError):
    locked, installed = False, None
if not (locked and installed):
    sys.exit("kubetee skill: not installed (see the Hermes messages above)")
try:
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    with urllib.request.urlopen("https://kubetee.ai/.well-known/skills/index.json", timeout=30, context=ctx) as r:
        published = next(s["version"] for s in json.load(r)["skills"] if s["name"] == "kubetee")
except Exception as e:
    sys.exit("kubetee skill: %s installed, but the published version is unreadable: %s" % (installed, e))
if ver(installed) < ver(published):
    sys.exit("kubetee skill: %s installed, older than the published %s (see the Hermes messages above)"
             % (installed, published))
print("kubetee skill: %s installed (published %s)" % (installed, published))
EOF
else
  echo "cannot read Hermes profile $PROFILE"; false
fi
```

It must end with `kubetee skill: <version> installed (published <version>)`.
Judge by that last line only: Hermes's lines before it (`Quarantined to …`,
the security scan with its MEDIUM and LOW notes, `Installed: kubetee`,
`Updated 1 skill(s).`, `No updates available.`) are normal. If it ends with
`not installed` or `older than the published`:

- `Decision: BLOCKED` or `Not updated: kubetee`: Hermes's scan refused this
  copy. Never use `--force`; tell the user and offer a GitHub issue (see
  "Issues and suggestions"; the setup works, but cannot update itself).
- `Skipping: kubetee — you have local edits`: the copy was changed by hand.
  Show the user `hermes -p "$PROFILE" skills diff kubetee`, and run
  `hermes -p "$PROFILE" skills update kubetee --force` only if they say yes.

#### Privacy check (Hermes)

KubeTEE keeps inference confidential, but some Hermes tools, side tasks and
add-ons send content to other services. This check reads the profile's
settings and saves itself in the profile's `scripts/`, so Step 0 and the
daily update re-run it when Hermes or the settings change. In `kubetee-tee`
it also checks the confidential settings, and `--apply` makes every fix:

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -d "$HOME_DIR"; then
  mkdir -p "$HOME_DIR/scripts"
  cat > "$HOME_DIR/scripts/kubetee-privacy-check.py" <<'EOF'
"""Report, and with --apply fix, where this Hermes profile can send content outside KubeTEE."""
import hashlib, json, os, re, shlex, subprocess, sys
RULE_SHA256 = "98e421cca847448adea808e1fcdc7818a59b3425a6fe520a327236533bf130fe"
home = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
args = sys.argv[1:]
quiet, apply = "--if-changed" in args, "--apply" in args
try:
    with open(os.path.join(home, "scripts", "kubetee-installed.json")) as f:
        record = json.load(f)
except (OSError, ValueError):
    record = {}
strict = "--strict" in args or (isinstance(record, dict) and record.get("policy") == "strict")
# Providers whose login or credentials a named profile can read (from the default profile or the
# user's home), with the other names Hermes accepts for them. Confidential mode disables each name; a
# name a Hermes version does not know is harmless.
LOGINS = ["nous", "nous-portal", "nousresearch", "xai-oauth", "x-ai-oauth", "grok-oauth",
          "xai-grok-oauth", "anthropic", "claude", "claude-code", "claude-oauth", "openai-codex",
          "codex", "openai_codex", "chatgpt", "chatgpt-codex", "qwen-oauth", "qwen", "qwen-portal",
          "qwen-cli", "minimax-oauth", "minimax_oauth", "minimax-portal", "minimax-global",
          "minimax-oauth-io", "solstice", "solstice-oauth", "bedrock", "aws", "aws-bedrock",
          "amazon-bedrock", "amazon", "vertex", "google-vertex", "vertex-ai", "gcp-vertex", "vertexai",
          "openrouter", "or", "auto"]
# Hermes 1.0.0 and later: the Google AI Ultra login (Google plugin) has two more names.
LOGINS_1 = ["google-ai-ultra", "google-account"]
# Plugins that ship with Hermes but reach an outside service once set up.
REACHING = {"google_chat-platform"}
LOCAL = {"terminal", "file", "code_execution", "skills", "todo", "memory", "session_search",
         "clarify", "delegation", "cronjob", "kanban", "computer_use", "vision"}
def hermes(*a, ok=(0,)):
    p = subprocess.run(["env", "HERMES_HOME=" + home, "hermes", *a], capture_output=True,
                       text=True, stdin=subprocess.DEVNULL)
    if p.returncode not in ok:
        sys.exit("hermes %s failed: %s" % (" ".join(a), (p.stderr or p.stdout)[-300:]))
    return re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", p.stdout)
def get(key):
    out = hermes("config", "get", key, "--json", ok=(0, 1)).strip()
    try:
        return json.loads(out)
    except ValueError:
        return None
def stamp():
    files = [hermes("config", "path").strip(), os.path.join(home, ".env")]
    return [version, strict] + [os.path.getmtime(f) if os.path.exists(f) else 0 for f in files]
out = hermes("--version")
version = next((l.strip() for l in out.splitlines() if l.startswith("Hermes Agent v")), out.strip()[:80])
m = re.match(r"Hermes Agent v(\d+)\.(\d+)\.(\d+)", version)
hermes_1 = not m or int(m.group(1)) >= 1        # an unreadable version counts as the newest
marker = os.path.join(home, "scripts", ".kubetee-privacy-check.json")
try:
    with open(marker) as f:
        last = json.load(f)
except (OSError, ValueError):
    last = {}
if quiet and last.get("stamp") == stamp():
    sys.exit(0)
seen = set(last.get("findings", [])) if quiet else set()
H = "HERMES_HOME=%s hermes" % shlex.quote(home)
found, todo = [], []
def show(text, fixes, ask):
    print("FINDING:", text)
    for fix in fixes:
        print("  fix:", H, " ".join(shlex.quote(x) for x in fix))
    if ask:
        print("  ask the user, then run:", ask)
    elif not fixes:
        print("  fix: none automatic; tell the user")
def finding(text, *fixes, ask=None):
    found.append(text)
    todo.append((text, fixes, ask))
    if text in seen or apply:
        return
    show(text, fixes, ask)
if get("model.provider") != "custom:kubetee":
    finding("the main model is not KubeTEE: repeat the provider block of Step 4")
if get("fallback_providers"):
    finding("fallback providers can receive the conversation", ("config", "set", "fallback_providers", "[]"))
aux = get("auxiliary") or {}
for task, cfg in sorted(aux.items()):
    if not isinstance(cfg, dict):
        continue
    provider = cfg.get("provider") or "auto"
    other = provider not in ("auto", "main") or cfg.get("base_url") or cfg.get("model")
    if strict and provider != "main":
        other = True
    if task == "vision" and provider == "auto":
        finding("images go to OpenRouter, Nous Portal or DeepInfra if KubeTEE cannot take them",
                ("config", "set", "auxiliary.vision.provider", "main"))
    elif other:
        fixes = [("config", "set", "auxiliary.%s.provider" % task, "main")]
        fixes += [("config", "unset", "auxiliary.%s.%s" % (task, k)) for k in ("model", "base_url") if cfg.get(k)]
        finding("side task %s can use another model or endpoint" % task, *fixes)
d = get("delegation") or {}
if d.get("provider") or d.get("base_url") or d.get("model"):
    finding("sub-agents use another model or endpoint",
            *[("config", "unset", "delegation." + k) for k in ("provider", "model", "base_url") if d.get(k)])
if get("memory.provider"):
    finding("memory is kept by an external provider: %s" % get("memory.provider"),
            ("config", "unset", "memory.provider"))
for name, cfg in sorted((get("mcp_servers") or {}).items()):
    off = isinstance(cfg, dict) and (cfg.get("enabled") in (False, "false") or cfg.get("disabled") in (True, "true"))
    if name != "kubetee" and not off:
        finding("MCP server %s receives tool arguments outside KubeTEE" % name,
                ("config", "set", "mcp_servers.%s.enabled" % name, "false"))
env_path = os.path.join(home, ".env")
keys = []
if os.path.exists(env_path):
    with open(env_path) as f:
        keys = [l.split("=", 1)[0] for l in f if "=" in l and not l.startswith("#")]
CHATS = r"(TELEGRAM|DISCORD|SLACK|WHATSAPP|SIGNAL|MATRIX|MATTERMOST|EMAIL|BLUEBUBBLES|GOOGLE_CHAT)_"
chats = sorted({re.match(CHATS, k).group(1).lower() for k in keys if re.match(CHATS, k)})
for platform in ["cli", "api_server", "cron"] + chats:
    listing = hermes("tools", "list", "--platform", platform)
    out = [t for t in re.findall(r"(?m)^\s*\u2713 enabled\s+(\S+)", listing) if t not in LOCAL]
    if out:
        finding("tools that reach other services are on for %s: %s" % (platform, " ".join(out)),
                ("tools", "disable", "--platform", platform, *out))
baks = sorted(f for f in os.listdir(home) if f.startswith(".env.bak-"))
if baks:
    finding("copies of .env left by a Hermes update hold the KubeTEE key: %s" % " ".join(baks),
            ask="rm " + " ".join(shlex.quote(os.path.join(home, f)) for f in baks))
try:
    plugins = json.loads(hermes("plugins", "list", "--json"))
except ValueError:
    plugins = []
for p in plugins if isinstance(plugins, list) else []:
    if (isinstance(p, dict) and p.get("status") == "enabled"
            and (p.get("source") != "bundled" or p.get("name") in REACHING)):
        finding("plugin %s (%s) is on: its code runs in this profile" % (p.get("name"), p.get("source")),
                ("plugins", "disable", str(p.get("name"))))
if strict:
    auth = get("auth") or {}
    if auth.get("adopt_external_logins") is not False:
        finding("Hermes may borrow the Codex CLI and Claude Code logins",
                ("config", "set", "auth.adopt_external_logins", "false"))
    if (get("nous") or {}).get("guest") is not False:
        finding("Hermes may set up a free Nous Portal identity", ("config", "set", "nous.guest", "false"))
    if (get("browser") or {}).get("cloud_provider") != "local":
        finding("the browser may run in a cloud service", ("config", "set", "browser.cloud_provider", "local"))
    if (get("security") or {}).get("allow_lazy_installs") is not False:
        finding("Hermes may install and turn on plugins in this profile by itself",
                ("config", "set", "security.allow_lazy_installs", "false"))
    if ((get("tools") or {}).get("connectors") or {}).get("enabled") is not False:
        finding("app connectors through Nous Portal can be turned on",
                ("config", "set", "tools.connectors.enabled", "false"))
    providers = get("providers") or {}
    on = [p for p in LOGINS + (LOGINS_1 if hermes_1 else [])
          if not (isinstance(providers.get(p), dict) and providers[p].get("enabled") is False)]
    if on:
        finding("these providers are not disabled in this profile: %s" % " ".join(on),
                *[("config", "set", "providers.%s.enabled" % p, "false") for p in on])
    if not os.path.exists(os.path.join(home, ".no-bundled-skills")):
        finding("Hermes's bundled skills are installed in this profile", ("skills", "opt-out", "--remove", "--yes"))
    # The rule may stand anywhere in SOUL.md (the user's own lines can be above or below it): it must be
    # there, whole and unchanged. RULE_SHA256 is the SHA-256 of the section the confidential block writes.
    try:
        with open(os.path.join(home, "SOUL.md"), encoding="utf-8") as f:
            soul = f.read()
    except (OSError, UnicodeDecodeError):
        soul = ""
    rule = re.search(r"(?ms)^# KubeTEE confidential agent\n.*?^<!-- kubetee-confidential-rule end -->\n", soul)
    if len(re.findall(r"(?m)^# KubeTEE confidential agent$", soul)) > 1:
        finding("SOUL.md holds more than one confidential rule: run the confidential settings block of Step 4 "
                "(it keeps one whole rule, removes the others and keeps one copy of the file)")
    elif not rule:
        finding("the confidential rule is missing from SOUL.md, or is an older one without its end line: run "
                "the confidential settings block of Step 4 (it writes the rule and keeps the user's own lines)")
    elif hashlib.sha256(rule.group(0).encode()).hexdigest() != RULE_SHA256:
        finding("the confidential rule in SOUL.md was changed: run the confidential settings block of Step 4 "
                "(it writes the rule again in place and keeps one copy of the file)")
if apply:
    failed = 0
    for text, fixes, ask in todo:
        if not fixes:
            show(text, fixes, ask)
            continue
        for fix in fixes:
            p = subprocess.run(["env", "HERMES_HOME=" + home, "hermes", *fix], capture_output=True,
                               text=True, stdin=subprocess.DEVNULL)
            if p.returncode:
                failed += 1
                print("FAILED:", " ".join(fix), (p.stderr or p.stdout)[-200:].strip())
        print("fixed:", text)
    sys.exit("%d fix(es) failed" % failed if failed else 0)
if quiet:
    new = [f for f in found if f not in seen]
    if new:
        print("privacy check: %d new finding(s) (%s)" % (len(new), version))
    with open(marker, "w") as f:
        json.dump({"stamp": stamp(), "findings": found}, f)
    sys.exit(0)
for platform in chats:
    print("NOTE: messages to this profile also pass through %s" % platform)
logins = sorted(set(re.findall(r"(?m)^(\S+) \(\d+ credentials?\):", hermes("auth", "list", ok=(0, 1)))))
if logins:
    print("NOTE: this profile can read these logins (most come from the default profile): %s." % ", ".join(logins))
    if strict:
        print("NOTE: their providers are disabled here and the tools that use them are off; "
              "the logins stay readable, so the SOUL.md rule tells the agent never to use them.")
status = re.search(r"Providers:\s*(.*)", hermes("status"))
usable = [p.strip() for p in (status.group(1).split(",") if status else []) if p.strip() not in ("KubeTEE", "none connected")]
if usable:
    print("NOTE: providers this profile can still use besides KubeTEE: %s" % ", ".join(usable))
print("NOTE: Hermes can also read provider keys from the shell it is started from.")
# Hermes 1.0.0 and later: Hermes Cloud transfer copies the whole Hermes home to Nous Research.
if hermes_1:
    print("NOTE: 'hermes cloud transfer' and Hermes Desktop's Transfer to Hermes Cloud copy every profile, "
          "with its keys, logins and conversations, to Nous Research's servers; never use them for KubeTEE work.")
print("NOTE: terminal and code tools can still reach the network when the agent runs them.")
with open(marker, "w") as f:
    json.dump({"stamp": stamp(), "findings": found}, f)
print("privacy check: %d finding(s) (%s)" % (len(found), version))
EOF
  if test "$PROFILE" = kubetee-tee; then
    # Hermes 1.0.0 and later: plugins can still be installing in the background, so --apply runs
    # again (up to 3 times, 15 s apart) until a pass fixes nothing.
    # Before Hermes 1.0.0: one pass.
    case "${HERMES_VERSION:-}" in 0.*) passes=1 ;; *) passes=3 ;; esac
    pass=0
    while test "$pass" -lt "$passes"; do
      pass=$((pass + 1))
      out="$(python3 "$HOME_DIR/scripts/kubetee-privacy-check.py" --strict --apply)"
      if test -n "$out"; then printf '%s\n' "$out"; fi
      case "$out" in *"fixed:"*) if test "$pass" -lt "$passes"; then sleep 15; fi ;; *) break ;; esac
    done
    python3 "$HOME_DIR/scripts/kubetee-privacy-check.py" --strict
  else
    python3 "$HOME_DIR/scripts/kubetee-privacy-check.py"
  fi
else
  echo "cannot read Hermes profile $PROFILE"; false
fi
```

In `kubetee-tee` the block applies every fix (`fixed:` lines), then checks
again, which must end with `privacy check: 0 finding(s)`. Tell the user what
was fixed and report any `FINDING` or `FAILED` left. Other MCP servers and
plugins are switched off, not removed: `hermes -p "$PROFILE" config set
mcp_servers.<name>.enabled true` or `hermes -p "$PROFILE" plugins enable
<name>` turns one back on. The check also stops Hermes from installing and
turning on plugins in this profile by itself (`security.allow_lazy_installs`)
and turns off app connectors through Nous Portal (`tools.connectors.enabled`).

In every profile the check reports each plugin that is on and does not ship
with Hermes (for example `hermes-mobile-app-connector`), and the Google Chat
plugin that does (`google_chat-platform`).

Hermes 1.0.0 and later: an update installs and turns on new plugins in every
profile whose `security.allow_lazy_installs` is not `false` (on 2026-12-09:
`google`, `qqbot` and `weixin`), sometimes in the background after the
command returns. The check reports each one. In `kubetee-tee` the block runs
`--apply` up to 3 times, 15 s apart, until a pass fixes nothing.

Before Hermes 1.0.0: Hermes installs only `hermes-mobile-app-connector` by
itself, and the block runs `--apply` once.

A finding with an `ask the user, then run:` line (the `.env.bak-<date>` key
copies) is never fixed by `--apply`. Ask the user, in any profile; on a yes,
run that line exactly as printed and run the block again.

In any other profile the block changes nothing: the Confidential profile is not
applied there. Keep its `FINDING` and `NOTE` lines for the report (Pause 3)
and list them, explained plainly, under the notice, as information. Apply a
fix only when the user asks for it, exactly as printed (a `tools disable`
line may be cut to the tools they want off), then run the block again and say
what is left. Later runs raise only new findings. A `NOTE` needs no action.

#### Daily update (Hermes, optional)

Only if the user said yes to the daily update in the form, add the job. It
runs a script, not the model, so it costs no credit. Every day it syncs the
Hub skills, updates this skill, shows what changed, re-runs the privacy check
when Hermes or the settings changed, and updates this skill's copies in the
coding CLIs set up by this skill (`~/.config/kubetee/kubetee-cli-update.py`,
saved by Step 0). It prints only a change or a failure; when a new version
needs settings only the agent can apply, it prints what changed. Running the
block again updates the script and keeps the one job:

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -d "$HOME_DIR"; then
  mkdir -p "$HOME_DIR/scripts"
  cat > "$HOME_DIR/scripts/kubetee-update.sh" <<'EOF'
#!/bin/sh
# Daily KubeTEE update: the Hub skills, then this onboarding skill, then what
# changed, then this skill's copies in the coding CLIs.
HERMES_HOME="$(cd "$(dirname "$0")/.." && pwd)"
export HERMES_HOME
if test -f "$HERMES_HOME/scripts/kubetee-hub-sync.py"; then
  python3 "$HERMES_HOME/scripts/kubetee-hub-sync.py"
fi
out="$(hermes skills update kubetee 2>&1)"
rc=$?
case "$out" in
  *Updated*|*Skipping*|*"Not updated"*) printf '%s\n' "$out" ;;
esac
if test -f "$HERMES_HOME/scripts/kubetee-changes.py"; then
  python3 "$HERMES_HOME/scripts/kubetee-changes.py" --daily
fi
if test -f "$HERMES_HOME/scripts/kubetee-privacy-check.py"; then
  python3 "$HERMES_HOME/scripts/kubetee-privacy-check.py" --if-changed
fi
if test -f "$HOME/.config/kubetee/kubetee-cli-update.py"; then
  python3 "$HOME/.config/kubetee/kubetee-cli-update.py" --daily
fi
test "$rc" -eq 0 || printf 'hermes skills update failed:\n%s\n' "$out"
EOF
  if hermes -p "$PROFILE" cron list | grep -q kubetee-update; then
    echo "daily job kubetee-update already exists: its script is updated"
  else
    hermes -p "$PROFILE" cron create "0 9 * * *" --name kubetee-update --script kubetee-update.sh --no-agent
  fi
  hermes -p "$PROFILE" cron status
else
  echo "cannot read Hermes profile $PROFILE"; false
fi
```

The job runs every day at 09:00 and prints only on a change or failure (`hermes
-p "$PROFILE" cron runs`). For `CHANGE` lines, tell the user to open Hermes in
this profile and use the `kubetee` skill (Step 0 applies them). Cron jobs fire
only while the Hermes gateway runs: if `cron status` says no scheduler serves
the profile, tell the user,
and install the gateway only if they ask. Remove the job with `hermes -p "$PROFILE" cron remove kubetee-update`.

#### Record the setup (Hermes)

This records the version, mode and passed parts for Step 0. Set `PARTS` to the
parts whose check passed in this run, from `profile key provider confidential
mcp hub skill privacy daily` (`confidential` only for `MODE=kubetee`,
`daily` only if the user wanted the job). An empty `MODE` keeps the recorded
mode; a later run adds its parts:

```bash
PARTS=
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -d "$HOME_DIR"; then
  mkdir -p "$HOME_DIR/scripts"
  python3 - "$HOME_DIR/scripts/kubetee-installed.json" "${MODE:-}" "$PARTS" <<'EOF'
import json, os, sys
VERSION = "2.2.14"
ALL = ["profile", "key", "provider", "confidential", "mcp", "hub", "skill", "privacy", "daily"]
path, mode, parts = sys.argv[1], sys.argv[2], sys.argv[3].split()
try:
    with open(path) as f:
        old = json.load(f)
except (OSError, ValueError):
    old = {}
if not isinstance(old, dict):
    old = {}
mode = mode or old.get("mode") or ""
if mode not in ("default", "kubetee"):
    sys.exit("MODE must be default or kubetee")
policy = "strict" if mode == "kubetee" else "relaxed"
if not parts or set(parts) - set(ALL) or (policy == "relaxed" and "confidential" in parts):
    sys.exit("PARTS is empty, holds an unknown part, or holds confidential with MODE=default")
if old.get("mode") == mode:
    parts = set(parts) | set(old.get("parts") or [])
record = {"version": VERSION, "mode": mode, "policy": policy,
          "parts": [p for p in ALL if p in parts]}
with open(path + ".tmp", "w") as f:
    json.dump(record, f, indent=1)
os.replace(path + ".tmp", path)
print("recorded:", json.dumps(record))
need = [p for p in ALL if p != "daily" and (p != "confidential" or policy == "strict")]
missing = [p for p in need if p not in record["parts"]]
if missing:
    print("NOT DONE: this profile still needs: " + " ".join(missing))
EOF
else
  echo "cannot read Hermes profile $PROFILE"; false
fi
```

A `NOT DONE` line names parts that have not passed in this profile (`mcp` is
**MCP tools (Hermes)**): go back and run each one, then record again. The
profile is set up only when the block prints no `NOT DONE` line.

Then run the Hermes block of Step 0 once for this profile: it saves the script
the daily update uses and must print `no changes since <this version>` (or
`changelog: unavailable`, which you report). Restart any running Hermes
session of this profile.

**Undo (Hermes).** `kubetee-tee`: revoke its key (Step 5; not a key another
agent still holds: **Key choice (all agents)** shows that), then `hermes
profile delete kubetee-tee`. Another profile: remove the daily job (`hermes
-p "$PROFILE" cron remove kubetee-update`), restore the settings file from
its `.before-kubetee` copy, or restore the values in
`scripts/kubetee-before.json` with `hermes -p "$PROFILE" config set
model.<name> <value>` (and `agent.reasoning_effort`), `config unset
providers.kubetee` and `mcp_servers.kubetee`, remove `KUBETEE_API_KEY` from
`.env` (the old file is `.env.before-kubetee`), and `skills uninstall
kubetee`.

[//]: # (end setup-2)
