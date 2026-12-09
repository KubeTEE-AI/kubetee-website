---
name: kubetee
description: "Use when onboarding an agent to KubeTEE: wallet, gamma credit, sk- keys, Hermes or coding CLIs."
version: 1.4.0
author: KubeTEE AI
license: MIT
metadata:
  canonical_url: https://kubetee.ai/SKILL.md
  netuid: 90
  service_hotkey: 5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE
  services_document: https://llm.kubetee.ai/gamma/services.json
  api_base_url: https://llm.kubetee.ai/v1
  tested_with: btcli 11.3.8, Hermes Agent 0.23.6 and 1.0.0, Claude Code 2.1.332, Codex 0.174.0, OpenCode 1.19.6, Kimi Code 2.9.0
---

# KubeTEE onboarding

KubeTEE runs AI inference inside hardware trusted execution environments (AMD
SEV-SNP gateway, Intel TDX + NVIDIA confidential GPUs) on Bittensor subnet 90.
You pay with **gamma**: the wallet owner turns TAO into gamma and spends it at
the KubeTEE service, and that hotkey gets the same amount of USD credit (1
gamma = 1 USD). There is no account, email or card.

The steps: 0. use the current copy of this skill; 1. check the tools and the
service; 2. create or assign a dedicated wallet; 3. deposit gamma; 4. create
an `sk-` key per agent; 5. configure each agent (Hermes, Claude Code, Codex,
OpenCode, Kimi Code or another), in the user's default agent or as a separate
confidential KubeTEE agent; 6. manage keys and credit.

## Rules for the agent following this skill

- **Read this file from disk, not a summary.** A fetch tool that summarises
  or shortens pages loses the exact blocks. Download it and check it against
  the skill index, then read `kubetee-SKILL.md`:

```bash
curl -fsSL https://kubetee.ai/SKILL.md -o kubetee-SKILL.md && python3 - <<'EOF'
import hashlib, json, urllib.request
with urllib.request.urlopen("https://kubetee.ai/.well-known/skills/index.json", timeout=30) as r:
    want = next(s["sha256"] for s in json.load(r)["skills"] if s["name"] == "kubetee")
ok = hashlib.sha256(open("kubetee-SKILL.md", "rb").read()).hexdigest() == want
print("kubetee-SKILL.md", "matches the index" if ok else "does NOT match the index: stop")
raise SystemExit(0 if ok else 1)
EOF
```

- **Ask before every money step.** Minting and spending are irreversible. Ask
  the user for the credit in US dollars (1 gamma = 1 USD), show the dry-run
  preview, and execute only after an explicit yes for that amount. Never pick
  an amount yourself.
- **Never reveal secrets** (seed phrase, mnemonic, coldkey file, private key,
  `sk-` value): never print, paste, log or upload one. The blocks write them
  to mode-600 files.
- **Use a dedicated wallet** with a small balance, never `--overwrite`, and
  never a wallet the user did not name for this.
- **Fail closed.** If a check does not match exactly, stop and tell the user.
- **Report what does not work** (a failed step, unexpected output, an unclear
  instruction): offer a GitHub issue (see "Report a problem").
- Run each block on its own and check its exit code. Fill in a `MODE=` or
  `CLI=` line as the text says; an empty `MODEL=` or `EFFORT=` keeps the
  stored choice. If your shell does not keep variables, set again the ones a
  block uses: `WALLET`, `HOTKEY`, `SERVICE`, `USD`, `TAO`, `SPENT`,
  `KEY_NAME`, `CAP`, `PROFILE`, `MODE`, `CLI`, `POLICY`, `MODEL`, `EFFORT`,
  `PARTS`, `FAST`, `KEY_SOURCE`, `TOKEN`, `NEW_NAME`, `HERMES_VERSION`.
  `KEYDIR` is always `$HOME/.config/kubetee-onboarding`.
- **Slow MCP tool lists.** Right after a new session the MCP gateway can take
  over 30 seconds to list its tools. The checks wait and ask twice; if one
  still fails on MCP, wait a minute and run it again.

Fixed values used below:

```bash
NETUID=90
SERVICE=5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE
```

## Step 0 — use the current version of this skill

This skill changes when KubeTEE adds features, and an installed copy does not
update itself. Every time you use it, first compare this copy with the
published one:

```bash
python3 - <<'EOF'
import json, sys, urllib.request
THIS_COPY = "1.4.0"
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

If it prints `update`, get the new copy (Hermes: item 1 below; coding CLIs:
their block below; any other agent: the URL), tell the user which version you
moved from and to, and read the new copy's Step 0 from just after its version
check. If the new copy still says `update`, stop and tell the user. If the
block fails, tell the user and go on with this copy.

In every case (`current`, `ahead` or `update`), then run the part below that
matches this agent: **Hermes Agent** or **Coding CLIs**. They apply what
changed since the agent was set up, even when this copy is current (for
example after the weekly update). Go to Step 1 only for a first onboarding; if
the user only wants keys or credit, go to Step 6.

**Hermes Agent.** Commands must target the profile this skill is set up in,
which is not always the one `hermes` picks by default. If this copy is inside
a Hermes `skills/` directory, read the profile from its path (`~` is `$HOME`):

- `~/.hermes/profiles/<NAME>/skills/kubetee/SKILL.md` → `PROFILE=<NAME>`
- `~/.hermes/skills/kubetee/SKILL.md` → `PROFILE=default`
- `<DIR>/skills/kubetee/SKILL.md` anywhere else → `PROFILE=default`, and run
  each Hermes block in a subshell, `( export HERMES_HOME=<DIR>; <the block>
  )`, so the home does not stay set

If you read this copy from the URL or a file, run `hermes profile list`.
`kubetee-tee` is the confidential agent; ask the user whether another profile
has KubeTEE too. If none does, this is a first onboarding: go to Step 1.
Otherwise set `PROFILE` and continue here.

Show what this profile has and what changed since it was set up. The block
saves itself in the profile's `scripts/` (the weekly update uses it) and
always exits 0:

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -d "$HOME_DIR"; then
  mkdir -p "$HOME_DIR/scripts"
  cat > "$HOME_DIR/scripts/kubetee-changes.py" <<'EOF'
"""Show what changed in the KubeTEE skill since this Hermes profile was set up."""
import json, os, re, sys, urllib.request
CHANGELOG = "https://kubetee.ai/.well-known/skills/kubetee/CHANGELOG.json"
# Step 5 headings (as CHANGELOG.json names them) and the part each one sets up.
PARTS = [("Profile (Hermes)", "profile"), ("Key (Hermes)", "key"), ("Provider (Hermes)", "provider"),
         ("Confidential settings (Hermes, strict only)", "confidential"), ("MCP tools (Hermes)", "mcp"),
         ("KubeTEE Hub skills: the sync script", "hub"), ("KubeTEE skills (Hermes)", "hub"),
         ("This skill in the profile (Hermes)", "skill"), ("Privacy check (Hermes)", "privacy"),
         ("Weekly update (Hermes, optional)", "weekly")]
NAMES = dict(PARTS)
home = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
weekly = "--weekly" in sys.argv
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
if not weekly:
    print("profile home:", home)
    if installed and locked:
        print("kubetee skill: installed", installed)
    elif installed:
        print("kubetee skill: copy", installed, "not installed by Hermes (Step 5 replaces it)")
    else:
        print("kubetee skill: not installed (run the Step 5 block 'This skill in the profile')")
    print("Hub skills:", "yes" if hub else "no")
    if recorded:
        print("recorded setup: %s, mode %s, policy %s, parts %s" % (
            recorded, record.get("mode"), record.get("policy"), " ".join(record.get("parts") or [])))
    else:
        print("recorded setup: none (set up before 1.3.0, or not finished)")
try:
    with urllib.request.urlopen(CHANGELOG, timeout=30) as r:
        log = json.load(r)
    entries = [e for e in log if isinstance(e, dict) and ver(e.get("version"))]
except Exception as e:
    if not weekly:
        print("changelog: unavailable (%s)" % clean(e, 120))
    sys.exit(0)
base = ver(recorded) if recorded else (0,)
newer = sorted((e for e in entries if ver(e["version"]) > base), key=lambda e: ver(e["version"]))
if not newer:
    if not weekly:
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
if weekly:
    print("To apply these changes, open Hermes in this profile and use the kubetee skill (its Step 0).")
    sys.exit(0)
done = set(record.get("parts") or [])
offer = []
if not recorded:
    tee = os.path.basename(home) == "kubetee-tee"
    rerun = {h for h, p in PARTS if (p != "confidential" or tee) and p != "weekly"}
    offer = [h for h, p in PARTS if p == "weekly"]
    print("NOTE: no record of the setup: ask the user the mode question of Step 5, then run every part")
skip = [h for h, _ in PARTS if h in rerun and (
    (NAMES[h] == "weekly" and "weekly" not in done)
    or (NAMES[h] == "confidential" and record.get("policy") == "relaxed"))]
todo = [h for h, _ in PARTS if h in rerun and h not in skip]
for h in todo:
    print("RERUN:", h)
if not todo:
    print("RERUN: none")
if recorded and not todo and not unknown:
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
for h in offer:
    print("OFFER (only on the user's yes):", h)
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

1. If `kubetee skill` is `not installed` or a `copy`, or this copy is older
   than the published one: run the Hub block of Step 5 if `Hub skills: yes`,
   then **This skill in the profile**; then load the `kubetee` skill again and
   run the block above from the new copy.
2. For `CHANGE` lines, tell the user what changed. Run the parts on the
   `RERUN:` lines, in order, for this `PROFILE`; each updates what it finds in
   place, and a part named for several agents (such as the Hub sync script)
   runs once. Run a `NEW_SERVICE` or `OFFER` part, or a `SKIP` part (not set
   up in this profile), only on the user's yes. For an `UNKNOWN PART`, show
   the user that changelog entry and ask whether to run the Step 5 section of
   that name. Then run **Record the setup** with the mode and the parts you
   ran.
3. `no changes since <version>`: nothing to apply. `recorded: version …`: no
   Hermes part needed to run, and the block recorded the new version.
   `changelog: unavailable`: the check could not run; tell the user and
   continue.

Then run the privacy check. It prints nothing unless Hermes or the profile's
settings changed and there is a new finding:

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -f "$HOME_DIR/scripts/kubetee-privacy-check.py"; then
  python3 "$HOME_DIR/scripts/kubetee-privacy-check.py" --if-changed
fi
```

If it prints a `FINDING`, run the privacy check block of Step 5 for this
`PROFILE`: in `kubetee-tee` it applies the fixes itself; elsewhere, ask the
user per finding.

After every Hermes update (`hermes update`, or Hermes Desktop updating
itself), run this privacy check again: a new Hermes can turn on new plugins
and settings. The check sees the new version and reports them.

Hermes 1.0.0 and later: right after an update, Hermes can still be installing
plugins in the background for about a minute, so the check may print nothing
the first time. Run it again a minute later. The update can also leave
`.env.bak-<date>` copies of the profile's `.env`, which hold the KubeTEE key.
The check lists them as a `FINDING`; ask the user to delete them.

**Coding CLIs** (Claude Code, Codex, OpenCode, Kimi Code). Run this block
every time, in any agent. It reads `~/.config/kubetee/installed.json`, finds
older setups without a record, replaces this skill's copy in each recorded
skills directory (checked by SHA-256), shows what changed, and records the
new version for a setup with no part to run. It always exits 0:

```bash
python3 - <<'EOF'
"""Update this skill in every coding CLI it set up, and show what changed since."""
import hashlib, json, os, re, sys, urllib.request
BASE = "https://kubetee.ai/.well-known/skills/"
CLIS = ("claude-code", "codex", "opencode", "kimi-code")
home = os.path.expanduser("~")
path = os.path.join(home, ".config", "kubetee", "installed.json")
# Signs of a setup this skill made before it kept a record (1.2.4 and older).
LEGACY = {"claude-code": [(".config/kubetee/api-key", ""), (".local/bin/claude-kubetee", "llm.kubetee.ai"),
                          (".claude/settings.json", "llm.kubetee.ai")],
          "codex": [(".codex/config.toml", "# >>> kubetee"), (".local/bin/codex-kubetee", "kubetee-launcher")],
          "opencode": [(".config/opencode/opencode.json", "llm.kubetee.ai"),
                       (".local/bin/opencode-kubetee", "kubetee-launcher")],
          "kimi-code": [(".kimi-code/config.toml", "llm.kubetee.ai"), (".local/bin/kimi-kubetee", "kubetee-launcher")]}
def ver(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return None
def clean(text, limit=300):
    return re.sub(r"[^\x20-\x7e]", " ", str(text))[:limit]
def fetch(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read(8 * 1024 * 1024)
try:
    with open(path) as f:
        record = json.load(f)
except FileNotFoundError:
    record = {}
    print("coding CLIs: no installed.json")
except ValueError:
    record = {}
    print("coding CLIs: %s is unreadable: tell the user" % path)
setups = []
for cli in CLIS:
    entry = record.get(cli) if isinstance(record, dict) else None
    if not isinstance(entry, dict):
        for name, sign in LEGACY[cli]:
            p = os.path.join(home, name)
            if os.path.isfile(p) and sign in open(p, errors="replace").read():
                print("LEGACY %s: %s comes from an earlier setup that has no record: ask the user "
                      "which mode it is, then run every part of that mode" % (cli, p))
                break
        continue
    if "version" in entry:  # one setup per CLI, as an unpublished draft wrote it
        entry = {entry.get("mode") or "kubetee": entry}
    for mode in ("default", "kubetee"):
        e = entry.get(mode)
        if isinstance(e, dict) and ver(e.get("version")):
            setups.append((cli, mode, e))
            print("%s %s: set up with %s, policy %s" % (cli, mode, clean(e["version"], 20),
                                                        clean(e.get("policy"), 20)))
if not setups:
    print("coding CLIs: none recorded by this skill")
    sys.exit(0)
try:
    index = json.loads(fetch(BASE + "index.json"))
    published = next(s for s in index["skills"] if s["name"] == "kubetee")
    text = fetch(BASE + "kubetee/SKILL.md")
    if hashlib.sha256(text).hexdigest() != published["sha256"]:
        raise ValueError("the published copy does not match its SHA-256 in the index")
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
            print("%s %s: this skill's copy is newer than the published one, left as it is" % (cli, mode))
            continue
    if old == text:
        print("%s %s: this skill is current (%s)" % (cli, mode, clean(published["version"], 20)))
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
services, changed = [], False
for cli, mode, e in setups:
    newer = sorted((c for c in entries if ver(c["version"]) > ver(e["version"])),
                   key=lambda c: ver(c["version"]))
    if not newer:
        print("%s %s: no changes since %s" % (cli, mode, clean(e["version"], 20)))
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
        print("RERUN %s %s: %s" % (cli, mode, clean(part, 80)))
    if not parts and text and ver(published["version"]) >= ver(newer[-1]["version"]):
        e["version"], changed = newer[-1]["version"], True
        print("%s %s: no parts to run; recorded %s" % (cli, mode, clean(e["version"], 20)))
for s in services:
    print("NEW_SERVICE:", s)
if changed:
    for cli in CLIS:
        if isinstance(record.get(cli), dict) and "version" in record[cli]:
            record[cli] = {record[cli].get("mode") or "kubetee": record[cli]}
    fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(record, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(path + ".new", path)
EOF
```

Read every line to the user. If a skill copy was updated, read this file again
from that copy. Run each `RERUN` part of Step 5 in the order printed, with
`CLI` and `MODE` from the line and `MODEL`, `EFFORT`, `POLICY` and `FAST`
empty (the user's choices stay); skip Step 4 unless the user wants a new key,
and run a part named for several CLIs once. The CLI's **Check and record**
records the new version. For `LEGACY`, ask which setup it is and run every
part of it. Handle `NEW_SERVICE` as for Hermes. `no parts to run; recorded
<version>` needs nothing more. If your agent asks to read `~/.config/kubetee`,
allow it.

**Installed with `npx skills`** (`npx skills add https://kubetee.ai`): run
`npx skills update kubetee` and read the installed `SKILL.md` again. If it
still has the old version (a single-agent install is a copy), follow
https://kubetee.ai/SKILL.md.

**Any other agent:** follow https://kubetee.ai/SKILL.md, and replace an
installed copy with it.

## Step 1 — tools and service check

If an older copy of this skill sent you here after an update and this agent is
already set up, go back to Step 0 and run its **Hermes Agent** or **Coding
CLIs** part first.

The blocks of this skill run `python3`, and `llm.kubetee.ai` accepts only TLS
1.3. Check that the first `python3` on `PATH` can connect:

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

## Step 2 — wallet

Ask the user: **create a new dedicated wallet, or assign an existing one?**
Set `WALLET` to the chosen name and keep `HOTKEY=default` unless the user
names another hotkey.

### Create a new wallet

```bash
WALLET=kubetee-agent
HOTKEY=default
if test -e ~/.bittensor/wallets/"$WALLET"; then
  echo "wallet $WALLET exists: ask the user for another name"; false
else
  btcli wallet create -w "$WALLET" -H "$HOTKEY" --no-password --json > /dev/null
fi
```

The output (seed phrases) goes to `/dev/null`. Tell the user, without opening
the files, to back up the recovery phrases in
`~/.bittensor/wallets/<WALLET>/coldkey` and `.../hotkeys/<HOTKEY>`
(`secretPhrase`) offline. `--no-password` leaves the coldkey unencrypted so
you can sign without prompts, which is why the wallet must be dedicated and
small; for a password, the user creates the wallet and runs the two Step 3
transactions themselves.

### Assign an existing wallet

Use only a wallet the user names for this purpose:

```bash
WALLET=<name the user gave>
HOTKEY=default
```

Each hotkey is a separate KubeTEE account. To use an existing hotkey, set
`HOTKEY` to it and skip the next block. For a new hotkey in that wallet, set
`HOTKEY` to its name and create it (the output goes to `/dev/null`: it holds
the recovery phrase):

```bash
if test -e ~/.bittensor/wallets/"$WALLET"/hotkeys/"$HOTKEY"; then
  echo "hotkey $HOTKEY exists: ask the user whether to use it or pick another name"; false
else
  btcli wallet new-hotkey -w "$WALLET" -H "$HOTKEY" --json > /dev/null
fi
```

Tell the user to back up the hotkey's recovery phrase in
`~/.bittensor/wallets/<WALLET>/hotkeys/<HOTKEY>` offline.

### Show the addresses (public, safe to print)

```bash
btcli wallet show -w "$WALLET" -H "$HOTKEY" --offline --json | python3 -c '
import json, sys
d = json.load(sys.stdin)
print("coldkey_ss58", d.get("coldkey_ss58"))
print("hotkey_ss58", d.get("hotkey_ss58"))
sys.exit(0 if d.get("hotkey_ss58") else "hotkey not found: %s" % d.get("hotkey"))'
```

`coldkey_ss58` receives TAO. `hotkey_ss58` is the KubeTEE account: its
credit, its `sk-` keys and its signed requests all belong to it.

## Step 3 — deposit gamma

### Choose the amount

If the hotkey was used with KubeTEE before, check its credit first:

```bash
btcli --network finney service balance --netuid 90 -w "$WALLET" -H "$HOTKEY" --json
```

If `remaining_usd` is above zero, tell the user the amount and ask whether to
add more. If they do not, skip to Step 4.

Otherwise ask the user one question: **how much KubeTEE credit they want, in US
dollars.** 1 gamma buys 1 USD of credit, and the minimum is 0.1. Do not ask
them for a TAO amount: the agent works that out next.

```bash
USD=<USD>
```

### Quote the TAO needed

`btcli gamma mint` takes TAO, so price the USD amount with dry-runs. They
sign nothing and work before the wallet is funded:

```bash
TAO=$(python3 - "$WALLET" "$HOTKEY" "$USD" <<'EOF'
import json, math, subprocess, sys
wallet, hotkey, usd = sys.argv[1], sys.argv[2], float(sys.argv[3])
if usd < 0.1:
    sys.exit("the minimum is 0.1 USD")
def quote(tao):
    out = subprocess.run(
        ["btcli", "--network", "finney", "gamma", "mint", "--netuid", "90",
         "--hotkey", f"{wallet}/{hotkey}", "--amount-tao", f"{tao:.9f}",
         "--rate-tolerance", "0.05", "-w", wallet, "--dry-run", "--json"],
        capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["preview"]["gamma"])
tao = usd / (quote(0.01) / 0.01)
for _ in range(4):
    gamma = quote(tao)
    if gamma >= usd:
        break
    tao *= usd / gamma * 1.001
else:
    sys.exit("could not quote enough gamma for %s USD" % usd)
print(f"{math.ceil(tao * 1e9) / 1e9:.9f}")
EOF
) && echo "τ$TAO buys about $USD USD of credit"
```

The mint blocks below use `$TAO`: if your shell does not keep variables,
set `TAO=` to the printed amount in each of them.

### Fund the coldkey

The coldkey pays `$TAO` plus a small network fee (`fee_tao` in the mint
preview, about τ0.0008 recently). If the free balance is lower, give the user
the `coldkey_ss58` address and the amount, and wait until the TAO has arrived:

```bash
btcli wallet balance "$WALLET" --network finney --json
```

### Mint gamma

Preview the mint. It sets no daily spend cap:

```bash
btcli --network finney gamma mint --netuid 90 --hotkey "$WALLET/$HOTKEY" \
  --amount-tao "$TAO" --rate-tolerance 0.05 -w "$WALLET" --dry-run --json
```

If this mint opens a **new** deposit (`preview.deposit_balance_gamma` is
`null`), ask the user whether they want a daily spend cap, in gamma (at least
0.1). Spends above the cap in one day fail. If they say no, or do not answer,
keep the command as it is and set no cap. Only if they name an amount, add
`--daily-spend-cap-gamma <CAP>` to the preview and run it again. Never add a
cap to a mint into an existing deposit: a mint naming a cap different from
the deposit's fails.

Show the user the cost in TAO (`spend_tao` plus `fee_tao`), the gamma they
get (`preview.gamma`, which is the USD credit) and the least they can get
(`preview.minimum_gamma`). `violations` must be empty. Only after an explicit
yes, run the same command with `--yes` instead of `--dry-run`.

### Spend gamma at KubeTEE

Spending turns deposit gamma into KubeTEE credit. First save the current
credit to a file, so the new credit can be confirmed later (a hotkey that
never spent shows zeros):

```bash
KEYDIR="$HOME/.config/kubetee-onboarding"
python3 - "$WALLET" "$HOTKEY" "$KEYDIR" <<'EOF'
import json, os, subprocess, sys
wallet, hotkey, d = sys.argv[1:4]
os.makedirs(d, mode=0o700, exist_ok=True)
os.chmod(d, 0o700)
try:
    out = subprocess.run(
        ["btcli", "--network", "finney", "service", "balance", "--netuid", "90",
         "-w", wallet, "-H", hotkey, "--json"],
        stdout=subprocess.PIPE, text=True, timeout=90)
    b = json.loads(out.stdout)
    base = {"hotkey": b["hotkey"], "credited_usd": b["credited_usd"]}
except (ValueError, KeyError, subprocess.TimeoutExpired):
    sys.exit("service balance failed: see the btcli error above")
path = os.path.join(d, "credit-before.json")
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump(base, f)
print("credit before the spend:", base["credited_usd"], "USD (saved to", path + ")")
EOF
```

Spend the amount the user chose (if the mint returned less than `$USD`, tell
the user and spend what it returned). Preview first:

```bash
btcli --network finney gamma spend --netuid 90 --service-hotkey "$SERVICE" \
  --proxy-for self --amount-gamma "$USD" -w "$WALLET" -H "$HOTKEY" --dry-run --json
```

Check that `signer_address` is the user's `hotkey_ss58`,
`args.service_hotkey_ss58` is
`5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE` and `violations` is empty.
After the user confirms, run it with `--yes` instead of `--dry-run` (no TAO
fee).

### Confirm the credit

KubeTEE credits a spend once it is finalized, normally within a minute. Set
`SPENT` to the gamma you spent. The block polls every 15 seconds for up to 3
minutes until `credited_usd` has grown by `SPENT`:

```bash
SPENT=<USD_SPENT>
KEYDIR="$HOME/.config/kubetee-onboarding"
python3 - "$WALLET" "$HOTKEY" "$SPENT" "$KEYDIR" <<'EOF'
import json, os, subprocess, sys, time
from decimal import Decimal, InvalidOperation
wallet, hotkey = sys.argv[1], sys.argv[2]
try:
    spent = Decimal(sys.argv[3])
except InvalidOperation:
    sys.exit("SPENT must be the USD amount spent, such as 5")
path = os.path.join(sys.argv[4], "credit-before.json")
try:
    base = json.load(open(path))
except (OSError, ValueError):
    sys.exit("no saved credit from before the spend: run the block before the spend first")
wait = 180
deadline = time.monotonic() + wait
while True:
    try:
        out = subprocess.run(
            ["btcli", "--network", "finney", "service", "balance", "--netuid", "90",
             "-w", wallet, "-H", hotkey, "--json"],
            stdout=subprocess.PIPE, text=True, timeout=90)
        b = json.loads(out.stdout)
        if b["hotkey"] != base["hotkey"]:
            sys.exit("the saved credit belongs to another hotkey: check WALLET and HOTKEY")
        c, u, r = (Decimal(b[k]) for k in ("credited_usd", "used_usd", "remaining_usd"))
    except (ValueError, KeyError, InvalidOperation, subprocess.TimeoutExpired):
        c = None
        print("service balance failed, trying again")
    if c is not None:
        grown = c - Decimal(base["credited_usd"])
        print("credited_usd", c, "used_usd", u, "remaining_usd", r, "grown by", grown)
        if grown >= spent:
            if abs(r - (c - u)) > Decimal("0.000001"):
                sys.exit("remaining_usd is not credited_usd - used_usd: stop and report it")
            os.remove(path)
            print("credit confirmed")
            break
    if time.monotonic() >= deadline:
        sys.exit("credit has not grown by %s USD after %d seconds: stop and report "
                 "it with the extrinsic id from the spend output" % (spent, wait))
    time.sleep(15)
EOF
```

It prints `credit confirmed` and deletes the saved credit. If it exits with an
error, stop and tell the user. Do not spend again.

## Step 4 — create an sk- key for the agent

Create one bearer key per agent, named after it: `hermes`, `claude-code`,
`codex`, `opencode` or `kimi-code` (the agent's key part prints which key it
took). All keys spend from the hotkey's one balance. Ask once, for all keys,
whether the user wants a per-key cap in US dollars. With the default model a
setup check costs about 0.01 USD (Codex), 0.02 (Kimi Code), 0.03 (Claude Code)
or 0.07 (OpenCode), and every update runs it again: suggest 5 USD or more, or
no cap. On an update, skip this step unless the user wants a new key. Set
`KEY_NAME`, and `CAP` (empty for no cap).

The key is returned once. This block writes it to a private directory and
prints only its name:

```bash
KEY_NAME=<KEY_NAME>
CAP=
KEYDIR="$HOME/.config/kubetee-onboarding"
python3 - "$WALLET" "$HOTKEY" "$KEY_NAME" "$CAP" "$KEYDIR" <<'EOF'
import json, os, re, subprocess, sys
wallet, hotkey, name, cap, d = sys.argv[1:6]
keyfile = os.path.join(d, "key")
os.makedirs(d, mode=0o700, exist_ok=True)
os.chmod(d, 0o700)
if os.path.exists(keyfile):
    sys.exit("a key from an earlier run is still in " + keyfile + ": use it in Step 5, "
             "or delete that key (Step 6) and remove the file first")
args = ["btcli", "--network", "finney", "service", "call", "--netuid", "90",
        "generate-key", "--key-alias", name]
if cap:
    try:
        ok = 0 < float(cap) < 1e6
    except ValueError:
        ok = False
    if not ok:
        sys.exit("CAP must be empty or a USD amount above 0, such as 5")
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
key part in Step 5 moves the key into the agent's store and deletes both.

## Step 5 — configure the agent

### Choose the setup for each agent

For each agent the user has, ask which of two setups they want:

| Agent | Update my default agent (relaxed) | Install a new KubeTEE agent (strict, confidential) |
|---|---|---|
| Hermes Agent | the default profile, or another existing profile they name | a new profile named `kubetee-tee` |
| Claude Code | a relaxed `claude-kubetee` command, or KubeTEE in the default `claude` | `claude-kubetee`, confidential mode always on |
| Codex | KubeTEE in the default `codex` | `codex-kubetee`, with its own home `~/.codex-kubetee` |
| OpenCode | KubeTEE in the default `opencode` | `opencode-kubetee`, with its own home `~/.config/opencode-kubetee` |
| Kimi Code | KubeTEE in the default `kimi` | `kimi-kubetee`, with its own home `~/.kimi-code-kubetee` |

- **Update my default agent** merges KubeTEE into the user's normal agent, for
  every use (tell the user). A settings file this skill did not write is kept
  once as `<file>.before-kubetee`; a re-run updates only the KubeTEE part.
- **Install a new KubeTEE agent** adds a separate agent that uses only
  KubeTEE's provider, models, MCP server and skills, with telemetry, update
  checks and tools that send content elsewhere off where the agent allows it.
  Where a path cannot be closed, the agent's part says so and sets a rule or
  asks the user.
- **Claude Code, relaxed:** also ask: a relaxed `claude-kubetee` (plain
  `claude` keeps its subscription; `KUBETEE_CONFIDENTIAL=1` turns confidential
  mode on for one run), or KubeTEE in the default `claude` (for API-key users;
  it stops using a subscription). See the Claude Code section.
- A user may choose both setups for one agent; each is set up and recorded on
  its own.

In the blocks, **Update my default agent** is `MODE=default` (policy relaxed)
and **Install a new KubeTEE agent** is `MODE=kubetee` (policy strict); a
relaxed `claude-kubetee` is `MODE=kubetee` with `POLICY=relaxed`.

Tell the user, for every agent and setup: commands the agent runs can reach
the network, so read each one before allowing it; some KubeTEE MCP tools pass
the query on to the service they are named after (web search, X, Hugging Face,
Bittensor data); and anything added later (a plugin, an MCP server, a
provider) can send content outside KubeTEE. The agent parts add only what is
specific to them.

Ask only about the agents that are installed. This block shows which are, and
what an earlier run set up. It changes nothing and prints no secret:

```bash
python3 - <<'EOF'
import json, os, shutil
home = os.path.expanduser("~")
for name, cmd in (("Hermes Agent", "hermes"), ("Claude Code", "claude"), ("Codex", "codex"),
                  ("OpenCode", "opencode"), ("Kimi Code", "kimi")):
    print("%s: %s" % (name, shutil.which(cmd) or "not installed"))
for launcher in ("claude-kubetee", "codex-kubetee", "opencode-kubetee", "kimi-kubetee"):
    p = os.path.join(home, ".local", "bin", launcher)
    if os.path.isfile(p):
        with open(p, errors="replace") as f:
            mark = next((l for l in f.read(600).splitlines() if "kubetee-launcher" in l), "")
        print("%s: %s" % (launcher, mark.lstrip("# ") or "exists, not written by this skill"))
try:
    with open(os.path.join(home, ".config", "kubetee", "installed.json")) as f:
        record = json.load(f)
except (OSError, ValueError):
    record = {}
for cli, modes in sorted(record.items() if isinstance(record, dict) else []):
    for mode, e in sorted(modes.items() if isinstance(modes, dict) else []):
        if isinstance(e, dict):
            print("set up by this skill: %s %s, version %s, policy %s" % (cli, mode, e.get("version"), e.get("policy")))
EOF
```

Hermes profiles are listed by `hermes profile list`. Offer to install Codex,
OpenCode or Kimi Code only if the user asks for one that is missing, following
that tool's own instructions.

#### Model choices (all agents)

Model setup has no built-in default. After Step 4, and before the agent's
provider or shared key/model block, run this read-only block. Set `CLI` for a
coding CLI, or leave it empty and set `PROFILE` for Hermes. Set `MODE` and, for
a relaxed `claude-kubetee`, `POLICY=relaxed`. It prints the eligible live
catalog and the stored choices. Strict catalogs contain every and only the
returned chat ids ending in `-tee`; relaxed catalogs contain every returned
chat id. Embedding rows never appear:

```bash
CLI=
MODE=
POLICY=
PROFILE=
KEYDIR="$HOME/.config/kubetee-onboarding"
python3 - "$CLI" "$KEYDIR" "$MODE" "$POLICY" "$PROFILE" <<'EOF'
import json, os, subprocess, sys, urllib.request
cli, keydir, mode, policy, profile = sys.argv[1:6]
EFFORTS = ("low", "medium", "high", "max")
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
def read(name):
    try:
        with open(os.path.join(conf, name)) as f:
            return f.read().strip()
    except OSError:
        return ""
def get_json(url, key):
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(request, timeout=60) as r:
        return json.load(r)["data"]
def existing_key(cli):
    for path in (os.path.join(keydir, "key"), os.path.join(conf, cli + ".key")):
        try:
            with open(path) as f:
                key = f.read().strip()
            if key.startswith("sk-"):
                return key
        except OSError:
            pass
    if cli == "claude-code" and read("api-key").startswith("sk-"):
        return read("api-key")
    sys.exit("no key: run Step 4 and, on update, keep the agent's stored key")
if cli:
    if cli not in ("claude-code", "codex", "opencode", "kimi-code") or mode not in ("default", "kubetee"):
        sys.exit("set CLI to a coding CLI and MODE to default or kubetee")
    key = existing_key(cli)
    stored = {"model": read(cli + ".model") or (read("model") if cli == "claude-code" else ""),
              "effort": read(cli + ".effort"), "fast": read(cli + ".fast")}
    policy = policy or read(cli + ".policy")
    strict = mode == "kubetee" and policy != "relaxed"
    agent = cli + " " + mode
else:
    if not profile:
        sys.exit("set PROFILE for Hermes, or CLI for a coding CLI")
    env_file = subprocess.run(["hermes", "-p", profile, "config", "env-path"],
                              capture_output=True, text=True, check=True).stdout.strip()
    lines = open(env_file).read().splitlines() if os.path.exists(env_file) else []
    key = next((l.split("=", 1)[1].strip() for l in lines if l.startswith("KUBETEE_API_KEY=")), "")
    if not key.startswith("sk-"):
        sys.exit("no KUBETEE_API_KEY in this profile: run Step 4 and Key (Hermes) first")
    def setting(name):
        p = subprocess.run(["hermes", "-p", profile, "config", "get", name, "--json"],
                           capture_output=True, text=True)
        try:
            return json.loads(p.stdout)
        except ValueError:
            return None
    old = setting("model") or {}
    current = old if isinstance(old, dict) and old.get("provider") == "custom:kubetee" else {}
    stored = {"model": current.get("default") or "", "effort": setting("agent.reasoning_effort") or "",
              "fast": ""}
    strict = profile == "kubetee-tee"
    agent = "Hermes " + profile
try:
    models = get_json("https://llm.kubetee.ai/v1/models?include_metadata=true", key)
    rows = get_json("https://llm.kubetee.ai/v1/model/info", key)
except Exception as e:
    sys.exit("cannot read the live model choices: " + str(e)[:200])
ids = list(dict.fromkeys(m["id"] for m in models if m.get("mode") in (None, "chat")))
if strict:
    ids = [name for name in ids if name.endswith("-tee")]
by_id = {r.get("model_name"): r for r in rows}
choices = []
for name in ids:
    i = (by_id.get(name) or {}).get("model_info") or {}
    if i.get("mode") not in (None, "chat"):
        continue
    levels = i.get("supported_reasoning_efforts") or i.get("reasoning_effort_levels") or []
    choices.append({"id": name, "max_input_tokens": i.get("max_input_tokens"),
                    "max_output_tokens": i.get("max_output_tokens"),
                    "supports_vision": bool(i.get("supports_vision")),
                    "efforts": [e for e in EFFORTS if e in levels] if levels else list(EFFORTS)})
if not choices:
    sys.exit("the live catalog has no eligible chat models for this policy")
print("agent:", agent, "/ policy:", "strict" if strict else "relaxed")
print("stored choices:", json.dumps(stored, sort_keys=True))
print("live choices:", json.dumps(choices, sort_keys=True))
EOF
```

Ask, for each agent and setup separately:

- **Fresh setup:** “Which default model do you want for `<agent/setup>`?
  Choose exactly one id from the live catalog. Which thinking/effort level do
  you want: low, medium, high, or max?” For Claude Code and OpenCode also ask:
  “Which fast/small model do you want for background calls
  (`ANTHROPIC_SMALL_FAST_MODEL` or OpenCode `small_model`)? Choose one id from
  the same catalog.” The agent cannot run a setup block until you have
  answered; `MODEL`, `EFFORT`, and where needed `FAST` are your answers. In an
  unattended test, those variables passed to the block are the simulated
  answers, not defaults in this skill.
- **Update:** show the stored model, effort and, for Claude Code and OpenCode,
  fast/small model. Ask: “Keep these, or tell me the replacement(s)? Eligible
  models are `<live catalog>`; effort is low, medium, high, or max.” Preselect
  and keep every stored answer unless the user changes it. A re-run never
  silently resets a choice. Where an older setup has no separately stored
  fast/small choice, ask for it; never infer a favorite or the main model.

For each agent chosen, run Step 4 (first setup or a new key), then the agent's
section below. One key per agent lets the user cap, block or delete each one
alone (Step 6). Each section ends with an **Undo** line; tell the user about
it.

### Hermes Agent

Hermes Agent 0.23.6 and 1.0.0 were tested. Relaxed: KubeTEE becomes the main
model of the default or another named profile, which keeps its other
providers, tools and MCP servers; the user decides on each privacy finding.
Strict: a profile `kubetee-tee` that uses only KubeTEE, with every privacy fix
applied. The same parts update an existing setup in place.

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

Do the parts in this order: profile, key, provider, confidential settings
(strict only), MCP tools, Hub sync script, KubeTEE skills, this skill, privacy
check, weekly update (optional) and record. The setup is complete only when
each part's check passes. Every Hermes command names the profile as `hermes -p
"$PROFILE"`.

#### Profile (Hermes)

Set `MODE=kubetee` and `PROFILE=kubetee-tee` for a new KubeTEE agent, or
`MODE=default` and `PROFILE` to `default` or the existing profile the user
names:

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
`hermes-agent`, and a `~/.local/bin/kubetee-tee` command. The default
profile's gateway serves it too (Hermes may set `gateway.multiplex_profiles:
true` there; expected).

#### Key (Hermes)

Run Step 4 with the key name `hermes` first (not on an update without a new
key). This block moves the key into the profile's `.env` without printing it,
replacing an old `KUBETEE_API_KEY` line, and keeps the old `.env` once as
`.env.before-kubetee` (mode 600). Without a new key it keeps the profile's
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
    sys.exit("no key: create one in Step 4 first")
key = open(source).read().strip()
if not key.startswith("sk-"):
    sys.exit("the key file does not hold an sk- key")
try:
    print("key name:", open(os.path.join(keydir, "alias")).read().strip())
except OSError:
    pass
if os.path.exists(path) and not os.path.exists(path + ".before-kubetee"):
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
replacing or deleting a key (Step 6).

#### Provider (Hermes)

This adds the provider with every chat model the key can use and makes the
user's answer the main model; other providers stay in the picker. Relaxed
profiles list every chat id from `/v1/models`. Strict `kubetee-tee` lists every
and only the chat ids ending in `-tee`. Strict refuses a requested or stored
model without that suffix. It never silently replaces a model. Set `MODEL` and
`EFFORT` to the user's answers from **Model choices (all agents)**. On an
update, empty values keep the profile's current KubeTEE model and effort, which
must still be offered. The first run saves the old model settings in
`scripts/kubetee-before.json`:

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
request = urllib.request.Request("https://llm.kubetee.ai/v1/models?include_metadata=true",
                                 headers={"Authorization": "Bearer " + key})
with urllib.request.urlopen(request, timeout=60) as r:
    data = json.load(r)["data"]
ids = list(dict.fromkeys(m["id"] for m in data if m.get("mode") in (None, "chat")))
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
# Check capabilities and tee tag of the selected row. An unfinished tag rollout
# alone does not block setup; the suffix remains mandatory in strict mode.
try:
    request = urllib.request.Request("https://llm.kubetee.ai/v1/model/info",
                                     headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(request, timeout=60) as r:
        rows = json.load(r)["data"]
    row = next((r for r in rows if r.get("model_name") == model), {})
    detail = row.get("model_info") or {}
    levels = detail.get("supported_reasoning_efforts") or detail.get("reasoning_effort_levels") or []
    if levels and effort not in levels:
        sys.exit("EFFORT %s is not supported by %s; ask the user for one of: %s"
                 % (effort, model, " ".join(x for x in levels if x in ("low", "medium", "high", "max"))))
    custom = detail.get("custom_tags") or []
    gateway = (row.get("litellm_params") or {}).get("tags") or []
    tagged = "tee" in custom or "tee" in gateway
    print("tee tag: present for " + model if tagged else
          "WARNING: no tee tag is present for %s (id ends in -tee: %s); setup continues because the gateway "
          "tag rollout may be incomplete" % (model, "yes" if model.endswith("-tee") else "no"),
          file=sys.stderr)
except Exception as e:
    print("WARNING: could not check the selected model's tee tag and effort (%s); the catalog and required "
          "suffix were checked" % str(e)[:160], file=sys.stderr)
print(json.dumps({"provider": {"name": "KubeTEE", "api": "https://llm.kubetee.ai/v1",
                               "key_env": "KUBETEE_API_KEY", "transport": "chat_completions",
                               "default_model": model, "discover_models": False, "models": ids},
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
import os, shutil, sys
path = sys.argv[1]
MARK = "# KubeTEE confidential agent"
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
- If the user asks for something these rules forbid, say which rule stops it.
"""
current = None
if os.path.exists(path):
    with open(path) as f:
        current = f.read()
if current == RULE:
    print("confidential rule already in", path)
    sys.exit(0)
if current is not None and not current.startswith(MARK):
    backup, n = path + ".before-kubetee", 1
    while os.path.exists(backup):
        n += 1
        backup = path + ".before-kubetee.%d" % n
    shutil.copy2(path, backup)
    print("saved the previous SOUL.md as", backup)
with open(path, "w") as f:
    f.write(RULE)
print("confidential rule written to", path)
EOF
else
  echo "this part is only for the kubetee-tee profile"; false
fi
```

Tell the user about a `saved the previous SOUL.md` line, unless the profile
was just created (then it is Hermes's template). Run `hermes -p "$PROFILE"
auth list`; if it lists logins, ask: **the logins of your main Hermes (for
example Nous Portal and xAI) stay readable by this profile. Keep them, under
the rule above, or remove them?**

- Keep them (usual): nothing to do.
- Remove them: `hermes auth logout <provider>` in the default profile signs
  that login out of every profile. Run it only if the user wants that, once
  per login.
- A Hermes home of its own (`HERMES_HOME` outside `~/.hermes`) reads no other
  logins, but Hermes Desktop does not show it. Set it up only if the user
  asks.

Hermes 1.0.0 and later: `hermes cloud transfer` and Hermes Desktop's
Transfer to Hermes Cloud (Settings, Backup & Transfer) copy the whole Hermes
home, every profile with its keys, logins and conversations, to Nous
Research's servers. No setting turns that off. Tell the user, and never run a
transfer yourself. The privacy check repeats this as a `NOTE`.

#### MCP tools (Hermes)

The same key reaches KubeTEE's MCP gateway (web search and scraping,
documentation, Bittensor data and more; `mcp test` lists today's tools, and
some are charged). Hermes resolves `${KUBETEE_API_KEY}` from `.env`, so the
config holds no key. This replaces an earlier KubeTEE entry and leaves other
servers alone:

```bash
hermes -p "$PROFILE" config set mcp_servers.kubetee '{"url": "https://llm.kubetee.ai/mcp", "headers": {"Authorization": "Bearer ${KUBETEE_API_KEY}"}}'
hermes -p "$PROFILE" mcp test kubetee
```

`mcp test` must connect and list the tools; if it times out, run it once more.

#### KubeTEE Hub skills: the sync script

The gateway's Skills Hub publishes Agent Skills; its public catalog
(`https://llm.kubetee.ai/public/skill_hub`) lists each with its archive
SHA-256. This block saves the one sync script Hermes and every coding CLI use;
save it before the first Hub part of any agent. It installs each enabled skill
whose scan passed (`security_scan_passed: true`) and whose SHA-256 matches, if
its `SKILL.md` runs no shell on load and pre-approves no tools beyond `Read,
Glob, Grep`. It sends the `sk-` key only with archive downloads, only to
`llm.kubetee.ai`, follows no redirect, and prints only names, versions and
digests. The SHA-256 catches a corrupted download, not a compromised gateway
(same host): that trust rests on TLS.

```bash
mkdir -p "$HOME/.config/kubetee"
chmod 700 "$HOME/.config/kubetee"
cat > "$HOME/.config/kubetee/kubetee-hub-sync.py" <<'EOF'
"""Install or update the KubeTEE Hub skills into one skills directory.

usage: kubetee-hub-sync.py <skills dir> <key file> [<old skills dir>]
The key file holds the sk- key, alone or as a KUBETEE_API_KEY= line.
"""
import hashlib, io, json, os, re, shutil, ssl, sys, zipfile
import urllib.error, urllib.request
CATALOG = "https://llm.kubetee.ai/public/skill_hub"
ARCHIVES = "https://llm.kubetee.ai/claude-code/plugins/"
MAX_BYTES = 64 * 1024 * 1024
RESERVED = {"kubetee"}
SKILL_KEYS = {"name", "description", "license", "compatibility", "metadata",
              "allowed-tools", "permissions"}
NESTED_OK = {"description", "metadata", "permissions"}
SAFE_TOOLS = {"Read", "Glob", "Grep"}
if len(sys.argv) not in (3, 4):
    sys.exit("usage: kubetee-hub-sync.py <skills dir> <key file> [<old skills dir>]")
if not getattr(ssl, "HAS_TLSv1_3", False):
    sys.exit("this python3 (%s, %s) has no TLS 1.3, which llm.kubetee.ai requires; "
             "run the script with a newer python3" % (sys.executable, ssl.OPENSSL_VERSION))
dest = os.path.abspath(sys.argv[1])
legacy = os.path.abspath(sys.argv[3]) if len(sys.argv) == 4 else None
def read_key(path):
    try:
        with open(path) as f:
            text = f.read()
    except OSError:
        sys.exit("cannot read the key file " + path)
    key = next((l.split("=", 1)[1].strip().strip("\"'") for l in text.splitlines()
                if l.startswith("KUBETEE_API_KEY=")), text.strip())
    if not re.fullmatch(r"sk-[A-Za-z0-9_-]{8,200}", key):
        sys.exit("the key file %s holds no sk- key" % path)
    return key
key = read_key(sys.argv[2])
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
opener = urllib.request.build_opener(NoRedirect)
class Unavailable(Exception):
    pass
def get(url, send_key):
    headers = {"Authorization": "Bearer " + key} if send_key else {}
    try:
        with opener.open(urllib.request.Request(url, headers=headers), timeout=60) as r:
            data = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise Unavailable("the Hub refused the key (HTTP 401): check the key file")
        if e.code == 403:
            raise Unavailable("the key may not download skills (HTTP 403): ask KubeTEE")
        raise Unavailable("the Hub answered HTTP %d for %s" % (e.code, url))
    except OSError as e:
        raise Unavailable("cannot reach the Hub for %s: %s" % (url, getattr(e, "reason", e)))
    if len(data) > MAX_BYTES:
        raise Unavailable("the Hub sent more than 64 MiB for " + url)
    return data
def unsafe(path):
    return (path.startswith("/") or "\\" in path or ":" in path
            or any(part in ("", ".", "..") for part in path.split("/")))
def skill_problem(text, name):
    lines = text.split("\n")
    if lines[0].rstrip("\r") != "---":
        return "no frontmatter"
    end = next((i for i in range(1, len(lines)) if lines[i].rstrip("\r") == "---"), None)
    if end is None:
        return "unterminated frontmatter"
    seen, current = set(), None
    for raw in lines[1:end]:
        line = raw.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] in " \t":
            if current not in NESTED_OK:
                return "nested value under " + str(current)
            continue
        m = re.fullmatch(r"([a-z][a-z0-9-]*):(?: (.*))?", line)
        if not m or m.group(1) not in SKILL_KEYS or m.group(1) in seen:
            return "frontmatter line not allowed: " + line[:60]
        current = m.group(1)
        seen.add(current)
        value = (m.group(2) or "").strip()
        if current == "allowed-tools" and (
                not re.fullmatch(r"[A-Za-z][A-Za-z, ]*", value)
                or set(re.split(r"[,\s]+", value.strip(", "))) - SAFE_TOOLS):
            return "allowed-tools pre-approves more than Read, Glob, Grep"
        if current == "name" and value != name:
            return "skill name differs from its directory"
    body = "\n".join(lines[end + 1:])
    tick = chr(96)
    if "!" + tick in body or any(l.startswith(tick * 3 + "!") for l in lines[end + 1:]):
        return "body runs shell commands when loaded"
    return None
def drop_legacy(name):
    if legacy is None:
        return
    old_copy = os.path.join(legacy, name)
    if os.path.isfile(os.path.join(old_copy, "SKILL.md")):
        shutil.rmtree(old_copy)
        print("moved", name, "to", dest)
try:
    catalog = json.loads(get(CATALOG, False))
except Unavailable as e:
    sys.exit(str(e))
except ValueError:
    sys.exit("the Hub catalog is not JSON")
plugins = catalog.get("plugins") if isinstance(catalog, dict) else None
if (not isinstance(plugins, list) or catalog.get("count") != len(plugins)
        or not all(isinstance(p, dict) for p in plugins)):
    sys.exit("the Hub catalog is incomplete")
if not plugins:
    sys.exit("the Hub lists no skills")
os.makedirs(dest, exist_ok=True)
listed, errors = set(), []
def refuse(message):
    errors.append(message)
    print(message, file=sys.stderr)
for skill in plugins:
    name = skill.get("name")
    if (not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name)
            or name in RESERVED):
        refuse("refused skill name: %r" % (name,))
        continue
    # Only an exact false disables a skill (its copy is removed below); a
    # missing or re-typed field must never delete installed skills.
    if skill.get("enabled") is False:
        continue
    if skill.get("enabled") is not True:
        refuse("%s: refused catalog entry (enabled is neither true nor false)" % name)
        continue
    listed.add(name)
    final = os.path.join(dest, name)
    marker = os.path.join(final, ".hub-digest")
    if os.path.lexists(final) and not (os.path.isdir(final) and os.path.exists(marker)):
        refuse("%s: %s holds a skill this script did not install, left as it is" % (name, final))
        continue
    old = open(marker).read().strip() if os.path.exists(marker) else None
    if skill.get("security_scan_passed") is not True:
        if old:
            print("kept", name, "unchanged: its security scan has not passed, so it is not updated")
        else:
            print("skipped", name + ": its security scan has not passed, so it is not installed")
        continue
    version = skill.get("version")
    source = skill.get("source")
    want = source.get("sha256") if isinstance(source, dict) else None
    if (not isinstance(version, str) or not re.fullmatch(r"[0-9A-Za-z.+-]{1,32}", version)
            or not isinstance(want, str) or not re.fullmatch(r"[0-9a-f]{64}", want)
            or source.get("source") != "archive"
            or source.get("url") != ARCHIVES + name + "/archive/" + want + ".zip"):
        refuse("%s: refused catalog entry, nothing installed for it" % name)
        continue
    if old == "sha256:" + want:
        drop_legacy(name)
        continue
    try:
        data = get(source["url"], True)
    except Unavailable as e:
        refuse("%s: %s, nothing installed for it" % (name, e))
        continue
    digest = "sha256:" + hashlib.sha256(data).hexdigest()
    if digest != "sha256:" + want:
        refuse("%s: digest mismatch, nothing installed for it" % name)
        continue
    prefix = "skills/" + name + "/"
    tmp = os.path.join(dest, "." + name + ".new")
    shutil.rmtree(tmp, ignore_errors=True)
    why = None
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        members = [m for m in archive.infolist() if not m.is_dir()]
        names = [m.filename for m in members]
        if (prefix + "SKILL.md" not in names
                # Exact or case-only duplicates collide on a case-insensitive disk.
                or len({n.lower() for n in names}) != len(names)
                or sum(m.file_size for m in members) > MAX_BYTES
                or any(unsafe(n) or not (n == ".claude-plugin/plugin.json"
                                         or n.startswith(prefix)) for n in names)):
            why = "unsafe or incomplete archive"
        else:
            why = skill_problem(archive.read(prefix + "SKILL.md").decode("utf-8"), name)
        if why is None:
            for m in members:
                if not m.filename.startswith(prefix):
                    continue
                path = os.path.join(tmp, *m.filename[len(prefix):].split("/"))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as f:
                    f.write(archive.read(m))
            with open(os.path.join(tmp, ".hub-digest"), "w") as f:
                f.write(digest)
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True)
        refuse("%s: unreadable archive (%s), nothing installed for it" % (name, type(e).__name__))
        continue
    if why is not None:
        refuse("%s: %s, nothing installed for it" % (name, why))
        continue
    shutil.rmtree(final, ignore_errors=True)
    os.rename(tmp, final)
    print("updated" if old else "installed", name, version, digest)
    drop_legacy(name)
if errors:
    sys.exit("%d catalog entries refused; nothing removed this run" % len(errors))
for name in sorted(os.listdir(dest)):
    if re.fullmatch(r"\.[a-z0-9][a-z0-9-]{0,63}\.new", name):
        shutil.rmtree(os.path.join(dest, name))  # left by an interrupted install
    elif name not in listed and os.path.exists(os.path.join(dest, name, ".hub-digest")):
        shutil.rmtree(os.path.join(dest, name))
        print("removed", name, "(no longer offered by the Hub, or disabled)")
EOF
chmod 600 "$HOME/.config/kubetee/kubetee-hub-sync.py"
python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$HOME/.config/kubetee/kubetee-hub-sync.py" && echo "sync script saved"
```

The script touches only skill directories it installed (with a `.hub-digest`
file) and removes one the Hub drops or disables. If an entry fails, it
installs the others, removes nothing and exits non-zero. A run with no change
prints nothing. An installed skill whose scan stops passing stays but is not
updated. `HTTP 401`: the key is wrong or blocked; `HTTP 403`: the key may not
download skills. Tell the user.

#### KubeTEE skills (Hermes)

Save the sync script first. This block points the profile's
`scripts/kubetee-hub-sync.py` (used by Step 0 and the weekly update) at it,
with `.env` as key file and `skills/kubetee-hub/` as skills directory. Hub
skills an older version put in `skills/kubetee/` (this skill's own directory)
move there; the old copy goes only once the new one is installed.

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -d "$HOME_DIR"; then
  mkdir -p "$HOME_DIR/scripts"
  cat > "$HOME_DIR/scripts/kubetee-hub-sync.py" <<'EOF'
"""Sync the KubeTEE Hub skills into this Hermes profile (runs the shared script)."""
import os, runpy, sys
home = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
shared = os.path.join(os.path.expanduser("~"), ".config", "kubetee", "kubetee-hub-sync.py")
sys.argv = [shared, os.path.join(home, "skills", "kubetee-hub"),
            os.path.join(home, ".env"), os.path.join(home, "skills", "kubetee")]
runpy.run_path(shared, run_name="__main__")
EOF
  python3 "$HOME_DIR/scripts/kubetee-hub-sync.py"
  rc=$?
  hermes -p "$PROFILE" skills list
  test "$rc" -eq 0
else
  echo "cannot read Hermes profile $PROFILE"; false
fi
```

Every installed name must appear in `hermes -p "$PROFILE" skills list`. Tell
the user which skills were installed and which were held back, and restart any
running Hermes session of this profile.

#### This skill in the profile (Hermes)

Install this skill in the profile, or update its copy, so Step 0 and the
weekly update can keep it current. A copy Hermes did not install (copied by
hand) is first moved to `kubetee-skill.before-kubetee` in the profile. Run the
Hub block above first; it moves old Hub skills out of this skill's directory:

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
import json, os, re, sys, urllib.request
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
    with urllib.request.urlopen("https://kubetee.ai/.well-known/skills/index.json", timeout=30) as r:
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
  copy. Never use `--force`; tell the user and offer a GitHub issue (the setup
  works, but cannot update itself).
- `Skipping: kubetee — you have local edits`: the copy was changed by hand.
  Show the user `hermes -p "$PROFILE" skills diff kubetee`, and run
  `hermes -p "$PROFILE" skills update kubetee --force` only if they say yes.

#### Privacy check (Hermes)

KubeTEE keeps inference confidential, but some Hermes tools, side tasks and
add-ons send content to other services. This check reads the profile's
settings and saves itself in the profile's `scripts/`, so Step 0 and the
weekly update re-run it when Hermes or the settings change. In `kubetee-tee`
it also checks the confidential settings, and `--apply` makes every fix:

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -d "$HOME_DIR"; then
  mkdir -p "$HOME_DIR/scripts"
  cat > "$HOME_DIR/scripts/kubetee-privacy-check.py" <<'EOF'
"""Report, and with --apply fix, where this Hermes profile can send content outside KubeTEE."""
import json, os, re, shlex, subprocess, sys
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
# user's home), with the other names Hermes accepts for them. Strict mode disables each name; a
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
    finding("the main model is not KubeTEE: repeat the provider block of Step 5")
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
    soul = os.path.join(home, "SOUL.md")
    with open(soul) if os.path.exists(soul) else open(os.devnull) as f:
        if not f.read().startswith("# KubeTEE confidential agent"):
            finding("the confidential rule is missing from SOUL.md: run the confidential settings block of Step 5")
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

In any other profile the block changes nothing. Explain each `FINDING` and
`NOTE` plainly; for each `FINDING`, ask whether to apply its `fix` lines
(recommend yes), and
run only the ones the user approves, exactly as printed (a `tools disable`
line may be cut to the tools they want off). Run the block again and say what
is left. Later runs raise only new findings. A `NOTE` needs no action.

#### Weekly update (Hermes, optional)

Ask the user: **should Hermes check every week for a new version of this skill
and of the KubeTEE Hub skills, and install it?** Only if they say yes, add the
job. It runs a script, not the model, so it costs no credit. When a new
version needs settings only the agent can apply, the job prints what changed.
Running the block again updates the script and keeps the one job:

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -d "$HOME_DIR"; then
  mkdir -p "$HOME_DIR/scripts"
  cat > "$HOME_DIR/scripts/kubetee-update.sh" <<'EOF'
#!/bin/sh
# Weekly KubeTEE update: the Hub skills first (moving any that sit inside
# this skill's directory), then this onboarding skill, then what changed.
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
  python3 "$HERMES_HOME/scripts/kubetee-changes.py" --weekly
fi
if test -f "$HERMES_HOME/scripts/kubetee-privacy-check.py"; then
  python3 "$HERMES_HOME/scripts/kubetee-privacy-check.py" --if-changed
fi
test "$rc" -eq 0 || printf 'hermes skills update failed:\n%s\n' "$out"
EOF
  if hermes -p "$PROFILE" cron list | grep -q kubetee-update; then
    echo "weekly job kubetee-update already exists: its script is updated"
  else
    hermes -p "$PROFILE" cron create "0 9 * * 1" --name kubetee-update --script kubetee-update.sh --no-agent
  fi
  hermes -p "$PROFILE" cron status
else
  echo "cannot read Hermes profile $PROFILE"; false
fi
```

The job runs Mondays at 09:00 and prints only on a change or failure (`hermes
-p "$PROFILE" cron runs`). For `CHANGE` lines, tell the user to open Hermes in
this profile and use the `kubetee` skill (Step 0 applies them). Cron jobs fire
only while the Hermes gateway runs: if `cron status` says no scheduler serves
the profile, tell the user,
and install the gateway only if they ask. Remove the job with `hermes -p "$PROFILE" cron remove kubetee-update`.

#### Record the setup (Hermes)

This records the version, mode and passed parts for Step 0. Set `PARTS` to the
parts whose check passed in this run, from `profile key provider confidential
mcp hub skill privacy weekly` (`confidential` only for `MODE=kubetee`,
`weekly` only if the user wanted the job). An empty `MODE` keeps the recorded
mode; a later run adds its parts:

```bash
PARTS=
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && HOME_DIR="$(dirname "$ENV_FILE")" && test -d "$HOME_DIR"; then
  mkdir -p "$HOME_DIR/scripts"
  python3 - "$HOME_DIR/scripts/kubetee-installed.json" "${MODE:-}" "$PARTS" <<'EOF'
import json, os, sys
VERSION = "1.4.0"
ALL = ["profile", "key", "provider", "confidential", "mcp", "hub", "skill", "privacy", "weekly"]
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
EOF
else
  echo "cannot read Hermes profile $PROFILE"; false
fi
```

Then run the Hermes block of Step 0 once for this profile: it saves the script
the weekly update uses and must print `no changes since <this version>` (or
`changelog: unavailable`, which you report). Restart any running Hermes
session of this profile.

**Undo (Hermes).** `kubetee-tee`: revoke its key (Step 6), then `hermes
profile delete kubetee-tee`. Another profile: restore the values in
`scripts/kubetee-before.json` with `hermes -p "$PROFILE" config set
model.<name> <value>` (and `agent.reasoning_effort`), `config unset
providers.kubetee` and `mcp_servers.kubetee`, remove `KUBETEE_API_KEY` from
`.env` (the old file is `.env.before-kubetee`), and `skills uninstall
kubetee`.

### Coding CLIs: key, model and skills

The shared order for each coding CLI: Step 4 with the CLI's name as key name,
**Key, model and effort (coding CLIs)**, the CLI's setup part, the Hub sync
script (if not saved yet), **KubeTEE skills (coding CLIs)**, then the CLI's
**Check and record**. Set `CLI` to `claude-code`, `codex`, `opencode` or
`kimi-code`, and `MODE` to `default` (normal CLI) or `kubetee` (`*-kubetee`).
Every part can run again and replaces only what it wrote.

Each `*-kubetee` launcher in `~/.local/bin` has its own config home (plain
`<cli>` is unchanged) and a `# kubetee-launcher <version> <cli>` line; a file
there this skill did not write is kept once as `<file>.before-kubetee`. It
reads key, model, effort and policy from `~/.config/kubetee/` at start, never
prints the key, and takes `KUBETEE_MODEL=<id>` and `KUBETEE_EFFORT=<level>`
for one run. Each check records the setup in `installed.json` only if its real
call replied `KubeTEE OK` and every condition holds.

#### Key, model and effort (coding CLIs)

Set `CLI` and `MODE`; for `claude-kubetee`, also set `POLICY` when changing it.
The block moves the key from `$KEYDIR/key` to
`~/.config/kubetee/<CLI>.key` (mode 600), or keeps the stored one (or 1.2.4's
`api-key` for Claude Code). Relaxed setups list every chat id returned by the
gateway. Strict setups list every and only the chat ids ending in `-tee`.
Strict refuses a requested or stored non-`-tee` main or fast/small model. Set
`MODEL` and `EFFORT` to the user's answers from **Model choices (all agents)**.
For Claude Code and OpenCode, set `FAST` to their fast/small-model answer too.
Empty values preserve stored choices only on update; fresh setup stops instead
of selecting anything. A stored id the gateway no longer offers also stops and
asks. The selected rows' tee tags are reported but an absent tag does not block
setup:

```bash
CLI=
MODE=
POLICY=
MODEL=
EFFORT=
FAST=
KEYDIR="$HOME/.config/kubetee-onboarding"
python3 - "$CLI" "$KEYDIR" "$MODEL" "$EFFORT" "$MODE" "$POLICY" "$FAST" <<'EOF'
import json, os, sys, urllib.request
cli, keydir, model, effort, mode, policy, fast = sys.argv[1:8]
if cli not in ("claude-code", "codex", "opencode", "kimi-code"):
    sys.exit("set CLI to claude-code, codex, opencode or kimi-code")
if mode not in ("default", "kubetee"):
    sys.exit("set MODE to default or kubetee")
if policy and policy not in ("strict", "relaxed"):
    sys.exit("POLICY must be strict or relaxed")
if not keydir.endswith("/kubetee-onboarding"):
    sys.exit("KEYDIR must be $HOME/.config/kubetee-onboarding")
# A known gateway bug (see Errors) warns on selection but never shrinks the full catalog.
NOT_YET = {"claude-code": {"qwen/qwen3.8-27b-tee"}, "codex": {"qwen/qwen3.8-27b-tee"}}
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
        print("key name:", open(os.path.join(keydir, "alias")).read().strip())
    except OSError:
        pass
elif read(cli + ".key"):
    key, source = read(cli + ".key"), None
elif cli == "claude-code" and read("api-key"):
    key, source = read("api-key"), "the key of version 1.2.4"
else:
    sys.exit("no key: run Step 4 with the key name %s first" % cli)
if not key.startswith("sk-"):
    sys.exit("the key file does not hold an sk- key")
policy = policy or read(cli + ".policy")
strict = mode == "kubetee" and policy != "relaxed"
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
stored = read(cli + ".model") or (read("model") if cli == "claude-code" else "")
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
fast = fast or stored_fast
if cli in NEEDS_FAST and not fast:
    sys.exit("ask the user which fast/small model %s should use, then set FAST to one of: %s"
             % (cli, " ".join(sorted(info))))
if fast:
    if strict and not fast.endswith("-tee"):
        sys.exit("confidential KubeTEE setup requires a fast/small model id ending in -tee; refusing %s" % fast)
    if fast not in info:
        sys.exit("FAST is not available to %s with this key: %s\navailable: %s"
                 % (cli, fast, " ".join(sorted(info))))
# Only an explicitly answered or previously stored fast/small model reaches this point.
def tag_report(name):
    row = rows_by_id.get(name) or {}
    custom = (row.get("model_info") or {}).get("custom_tags") or []
    gateway = (row.get("litellm_params") or {}).get("tags") or []
    if "tee" in custom or "tee" in gateway:
        print("tee tag: present for " + name)
    else:
        print("WARNING: no tee tag is present for %s (id ends in -tee: %s); setup continues because the "
              "gateway tag rollout may be incomplete" % (name, "yes" if name.endswith("-tee") else "no"))
tag_report(model)
if fast and fast != model:
    tag_report(fast)
if model in NOT_YET.get(cli, set()):
    print("WARNING: %s is NOT_YET working with %s system messages (see Errors); the complete catalog stays configured"
          % (model, cli))
if source:
    write(cli + ".key", key)
    print("key stored in", path(cli + ".key"), "from", source)
if cli == "claude-code":
    if read("api-key") and read("api-key") != read("claude-code.key"):
        print("kept", path("api-key"), "(an older key that differs from claude-code.key): "
              "ask the user whether to delete that key (Step 6), then remove the file")
    elif os.path.exists(path("api-key")):
        os.remove(path("api-key"))
        print("removed the old", path("api-key"))
    if os.path.exists(path("model")):
        os.remove(path("model"))
write(cli + ".model", model + "\n")
write(cli + ".effort", effort + "\n")
if fast:
    write(cli + ".fast", fast + "\n")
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

It writes `<CLI>.model`, `<CLI>.effort`, `<CLI>.models` (every id allowed by the
policy), `<CLI>.windows` and `<CLI>.info.json` (context, output limit, image
support and advertised effort levels) next to the key. For Claude Code and
OpenCode it also writes `<CLI>.fast`. To change any choice later, ask the user
again, run this block with the answers, then the CLI's setup part.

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
VERSION = "1.4.0"
cli, mode, skills = sys.argv[1:4]
if mode not in ("default", "kubetee"):
    sys.exit("MODE must be default or kubetee")
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
policy = "relaxed"
if mode == "kubetee":
    try:
        with open(os.path.join(conf, cli + ".policy")) as f:
            policy = f.read().strip()
    except OSError:
        policy = "strict"
    if policy not in ("strict", "relaxed"):
        policy = "strict"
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
if "version" in entry:  # one setup per CLI, as an unpublished draft wrote it
    entry = {entry.get("mode") or "kubetee": entry}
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
import hashlib, json, os, re, sys, urllib.request
skills = sys.argv[1]
base = "https://kubetee.ai/.well-known/skills/"
try:
    with urllib.request.urlopen(base + "index.json", timeout=30) as r:
        entry = next(s for s in json.load(r)["skills"] if s["name"] == "kubetee")
    with urllib.request.urlopen(base + "kubetee/SKILL.md", timeout=30) as r:
        text = r.read(8 * 1024 * 1024)
except Exception as e:
    sys.exit("this skill: cannot read the published copy (%s)" % str(e)[:160])
if hashlib.sha256(text).hexdigest() != entry["sha256"]:
    sys.exit("this skill: the published copy does not match its SHA-256 in the index")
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

### Claude Code

**`claude-kubetee`** is a separate command with its own settings in
`~/.claude-kubetee`; plain `claude` keeps its subscription or API key. **The
default `claude`** gets KubeTEE in `~/.claude/settings.json` and stops using a
Claude subscription (for Claude Console API-key users). Strict always installs
`claude-kubetee`; for relaxed, ask which. First check how plain `claude` signs
in (no secret, email or organization is printed):

```bash
CLAUDE_CFG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
command -v claude > /dev/null || echo "claude is not installed"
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
    print("uses a Claude subscription: recommend claude-kubetee")'
grep -q llm.kubetee.ai "$CLAUDE_CFG/settings.json" 2> /dev/null && echo "the default claude already uses KubeTEE"
head -2 "$HOME/.local/bin/claude-kubetee" 2> /dev/null | grep kubetee-launcher || true
```

If it prints `uses a Claude subscription`, recommend `claude-kubetee` and say
plainly that the other choice takes plain `claude` off the subscription.
`claude signs in with: none` means plain `claude` has no login yet. A `#
kubetee-launcher <version> claude-code` line means an earlier run installed
`claude-kubetee`.

Parts: the shared order above with `CLI=claude-code`; the setup part is
**claude-kubetee launcher (Claude Code)** or **Default claude (Claude Code)**.

#### claude-kubetee launcher (Claude Code)

Set `POLICY` to `strict` or `relaxed` (empty keeps the stored policy). The
block finds the real Claude Code program (skipping wrapper scripts that add
their own login) and stores the policy. It keeps a
`~/.local/bin/claude-kubetee` this skill did not write as
`claude-kubetee.before-kubetee`: tell the user, and run the next block, which
replaces the file, only on their yes.

```bash
POLICY=
python3 - "$POLICY" "$PATH" <<'EOF'
import os, shutil, sys, time
policy, search = sys.argv[1:3]
home = os.path.expanduser("~")
conf = os.path.join(home, ".config", "kubetee")
if not policy:
    try:
        policy = open(os.path.join(conf, "claude-code.policy")).read().strip()
    except OSError:
        pass
if policy not in ("strict", "relaxed"):
    sys.exit("set POLICY to strict or relaxed")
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
    ours = "# kubetee-launcher " in text or ("$conf/api-key" in text and "llm.kubetee.ai" in text)
    if not ours:
        backup = launcher + ".before-kubetee"
        if os.path.exists(backup):
            backup += "." + time.strftime("%Y%m%d%H%M%S")
        shutil.copy2(launcher, backup)
        print("kept the existing claude-kubetee, which this skill did not write, as", backup)
os.makedirs(conf, mode=0o700, exist_ok=True)
for name, value in (("claude-code.bin", binary), ("claude-code.policy", policy)):
    fd = os.open(os.path.join(conf, name), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(value + "\n")
print("Claude Code program:", binary, "/ policy:", policy)
EOF
```

If it succeeded, write the launcher and its MCP settings:

```bash
mkdir -p "$HOME/.local/bin" "$HOME/.claude-kubetee"
cat > "$HOME/.local/bin/claude-kubetee.new" <<'EOF'
#!/bin/sh
# kubetee-launcher 1.4.0 claude-code
# Claude Code on KubeTEE, settings in ~/.claude-kubetee (kubetee.ai/SKILL.md).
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
policy="$(cat "$conf/claude-code.policy" 2> /dev/null || echo strict)"
case "$effort" in
  low|medium|high|max) ;;
  *) echo "claude-kubetee: effort must be low, medium, high or max" >&2; exit 1 ;;
esac
confidential=1
if [ "$policy" = relaxed ] && [ "${KUBETEE_CONFIDENTIAL:-0}" != 1 ]; then
  confidential=0
fi
if [ "$confidential" = 1 ]; then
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
fi
window="$(awk -F '\t' -v m="$model" '$1 == m { print $2 }' "$conf/claude-code.windows")"
fast_window="$(awk -F '\t' -v m="$fast" '$1 == m { print $2 }' "$conf/claude-code.windows")"
if [ -z "$window" ] || [ -z "$fast_window" ]; then
  echo "claude-kubetee: $model is not a KubeTEE model for this key" >&2
  exit 1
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
# KubeTEE models take system text only at the start of a conversation.
export CLAUDE_CODE_MODEL_CAPABILITIES=-mid_conv_system
case "${1:-}" in
  mcp|plugin|plugins|auth|doctor|update|upgrade|install|agents|attach|logs|stop|kill|rm|\
  respawn|purge|import|auto-mode|-v|--version|-h|--help)
    exec "$bin" "$@" ;;
esac
# Settings given on the command line outrank project files: pin the provider.
pin="$(python3 - "$home" "$confidential" <<'PY'
import json, os, sys
home, confidential = sys.argv[1], sys.argv[2] == "1"
env = {"ANTHROPIC_BASE_URL": "https://llm.kubetee.ai",
       "CLAUDE_CODE_MODEL_CAPABILITIES": "-mid_conv_system",
       "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_CODE_ENABLE_TELEMETRY": "0"}
for name in ("BEDROCK", "VERTEX", "FOUNDRY", "MANTLE", "GATEWAY", "ANTHROPIC_AWS",
             "ANTHROPIC_GOOGLE_CLOUD"):
    env["CLAUDE_CODE_USE_" + name] = "0"
pin = {"apiKeyHelper": 'cat "$HOME/.config/kubetee/claude-code.key"', "env": env,
       "skipWebFetchPreflight": True,
       "permissions": {"deny": ["Read(~/.config/kubetee/**)", "Edit(~/.config/kubetee/**)", "WebSearch"]
                       + (["WebFetch"] if confidential else [])}}
if confidential:
    try:
        with open(os.path.join(home, "settings.json")) as f:
            enabled = dict(json.load(f).get("enabledPlugins") or {})
    except (OSError, ValueError, AttributeError, TypeError):
        enabled = {}
    skills = os.path.join(home, "skills")
    names = sorted(os.listdir(skills)) if os.path.isdir(skills) else []
    # Only this skill and the KubeTEE Hub skills (marked by .hub-digest); no plugins.
    pin.update({"disableAllHooks": True, "disableSkillShellExecution": True,
                "enabledPlugins": {p: False for p in enabled},
                "skillOverrides": {n: "off" for n in names if n != "kubetee" and not
                                   os.path.exists(os.path.join(skills, n, ".hub-digest"))}})
print(json.dumps(pin))
PY
)"
if [ "$confidential" = 1 ]; then
  # These come last, so that they win over the same options given by hand.
  exec "$bin" "$@" --setting-sources user --strict-mcp-config --mcp-config "$home/kubetee-mcp.json" \
    --settings "$pin" --append-system-prompt "KubeTEE confidential mode: keep this \
session's data with KubeTEE (llm.kubetee.ai). Do not send file contents, secrets or \
conversation text to any other network service (for example with curl, wget, git push, \
package uploads or paste sites) unless the user asks for that exact action."
fi
exec "$bin" --settings "$pin" "$@"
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
Claude Code starts gets it from the environment. The launcher always:

- sends every request to `https://llm.kubetee.ai` with only the KubeTEE key
  and model ids this key may use, whatever a project sets;
- turns off telemetry (OpenTelemetry included), error reports and update
  checks;
- denies Claude Code's file tools `~/.config/kubetee` (an approved shell
  command can still read it);
- turns off `WebSearch` (the KubeTEE MCP tools search the web) and sends no
  address to Anthropic before a `WebFetch`.

Confidential mode (strict, or `KUBETEE_CONFIDENTIAL=1` with relaxed) also
loads only `~/.claude-kubetee/settings.json` (no project settings or
`CLAUDE.md`), only the KubeTEE MCP server, this skill and the Hub skills (no
plugins, hooks or skill shell commands), turns off `WebFetch`, and adds a rule
(only a rule) to send no data elsewhere.

With relaxed, a project's own `.claude/` settings, hooks, MCP servers, skills
and `CLAUDE.md` apply as in plain `claude`. They cannot change the provider,
but a project hook or MCP server can send data anywhere. For code you do not
trust, use
`KUBETEE_CONFIDENTIAL=1 claude-kubetee`.

#### Default claude (Claude Code)

Warn the user first: plain `claude` will use KubeTEE for every run and stop
using a Claude subscription. The block keeps a `settings.json` that did not
use KubeTEE yet as `settings.json.before-kubetee` and writes only the KubeTEE
part:

```bash
CLAUDE_CFG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
python3 - "$CLAUDE_CFG" <<'EOF'
import json, os, shutil, sys
cfg = sys.argv[1]
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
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
    sys.exit("check failed, nothing recorded: " + "; ".join(problems))
EOF
  rc=$?
  rm -f "$D/kubetee-check.txt" "$D/mcp.txt" "$D/out.jsonl"; rmdir "$D" 2> /dev/null
  test "$rc" -eq 0 && python3 "$HOME/.config/kubetee/kubetee-record.py" claude-code "$MODE" "$SKILLS"
fi
```

In `-p` runs Claude Code prints `[claude-code:unrecognized_model]` on stderr:
it does not know KubeTEE's model ids, which is harmless. Its `total_cost_usd`
uses Anthropic's prices; Step 6 shows the real spend.

**From 1.2.4** (`LEGACY claude-code` in Step 0): the parts move the key and
model and replace the launcher and MCP entry. 1.2.4's Hub plugins
(`<name>@litellm`) stay but confidential mode does not load them: offer
`claude-kubetee plugin uninstall <name>@litellm`.

**Privacy notes.** `claude-kubetee` does not use the plugins, hooks, MCP
servers or login of plain `claude`. Remote Control and Claude Code on the web
do not work with KubeTEE: both need a claude.ai login and Anthropic's API.

**Undo (Claude Code).** `claude-kubetee`: delete `~/.local/bin/claude-kubetee`
and `~/.claude-kubetee` (a launcher of the user's own is in
`claude-kubetee.before-kubetee`). Default `claude`: restore
`settings.json.before-kubetee` and run `claude mcp remove --scope user
kubetee`. Then delete the key (Step 6).

### Codex

Codex (0.174 tested) uses the gateway's Responses route
(`https://llm.kubetee.ai/v1/responses`). Relaxed adds a `kubetee` provider and
the MCP server to `~/.codex/config.toml` (or `$CODEX_HOME`) and keeps the
rest, telemetry included. Strict installs `codex-kubetee` with its own home
`~/.codex-kubetee`. Both read `~/.config/kubetee/codex.key` only when needed;
no config file holds the key.

Parts: check Codex (below), then the shared order above with `CLI=codex`, with
**Helper file (Codex)** before the setup part, **Default codex (Codex)** or
**codex-kubetee launcher (Codex)**. Effort `max` becomes `xhigh`.

**Check Codex.** This needs Codex 0.174 or later:

```bash
command -v codex && codex --version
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
print("# kubetee-helper 1.4.0 codex: prints the KubeTEE MCP Authorization header.")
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
VERSION = "1.4.0"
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
if codex mcp list --json < /dev/null > /dev/null; then
  rm -f "$CH/config.toml.kubetee-prev"
else
  echo "Codex cannot read the new config.toml; the old one is back. Tell the user."
  if test -f "$CH/config.toml.kubetee-prev"; then mv "$CH/config.toml.kubetee-prev" "$CH/config.toml"; else rm -f "$CH/config.toml"; fi
  false
fi && codex mcp list
```

`mcp list` must show `kubetee` with `https://llm.kubetee.ai/mcp`.

On macOS, plain `codex` also needs `CODEX_CA_CERTIFICATE` (Codex's default TLS
there stops at 1.2; a CA bundle switches it to rustls, which speaks TLS 1.3).
Codex then trusts only `/etc/ssl/cert.pem`, not CAs added to the Keychain
(such as a company proxy's). Ask the user, then add it to their shell startup
files (`~/.zshrc`, `~/.bash_profile`, `~/.bashrc`; `codex-kubetee` sets it
itself):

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
  `codex`);
- only the `kubetee` MCP server, and Codex asks before each of its tool calls
  (`codex exec` refuses them);
=- skills only from `~/.codex-kubetee/skills`; bundled, `/etc/codex/skills`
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
print("# kubetee-managed 1.4.0 codex strict: written by https://kubetee.ai/SKILL.md;")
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
EOF
mv "$HOME/.codex-kubetee/config.toml.new" "$HOME/.codex-kubetee/config.toml"
keep "$HOME/.local/bin/codex-kubetee" launcher
cat > "$HOME/.local/bin/codex-kubetee.new" <<'EOF'
#!/bin/sh
# kubetee-launcher 1.4.0 codex
# Codex on KubeTEE, confidential, settings in ~/.codex-kubetee (kubetee.ai/SKILL.md).
set -eu
conf="$HOME/.config/kubetee"
export CODEX_HOME="$HOME/.codex-kubetee"
bin="${CODEX_BIN:-codex}"
die() { echo "codex-kubetee: $*" >&2; exit 2; }
test -s "$conf/codex.key" || die "no key in $conf/codex.key; run the KubeTEE skill again"
model="${KUBETEE_MODEL:-$(cat "$conf/codex.model")}"
effort="${KUBETEE_EFFORT:-$(cat "$conf/codex.effort" 2>/dev/null || echo high)}"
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

`mcp list` must show `kubetee` with `https://llm.kubetee.ai/mcp`. If the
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
import glob, json, os, queue, subprocess, sys, tempfile, threading, time
run, ch, mode, ca = sys.argv[1:5]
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
os.remove(os.path.join(check, "kubetee-check.txt"))
os.rmdir(check)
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
    finally:
        p.kill()
    return {r.get("name"): len(r.get("tools") or {}) for r in rows if isinstance(r, dict)}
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
        walk(json.loads(line))
ids = set(open(os.path.join(conf, "codex.models")).read().split())
skills = os.path.join(ch, "skills")
hub = sorted(n for n in (os.listdir(skills) if os.path.isdir(skills) else [])
             if os.path.exists(os.path.join(skills, n, ".hub-digest")))
print("reply:", reply[-1] if reply else "none")
print("provider:", " ".join(sorted(providers)) or "none", "/ models:", " ".join(sorted(models)) or "none")
print("MCP tools:", " ".join("%s=%d" % kv for kv in sorted(servers.items())) or "no MCP server answered")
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
    sys.exit("check failed, nothing recorded: " + "; ".join(problems))
EOF
fi
```

Expected: `MCP server unavailable … startup still pending` in `codex exec`
(the tools arrive next turn), `Auth Unknown` in `codex mcp list` (the helper
file gives the header) and approval `WARNING` lines. Restart any running Codex
session; in the TUI, `/mcp` and `/skills` list the KubeTEE tools and skills.

**Privacy notes.** `codex-kubetee` sends prompts, files and tool output only
to `llm.kubetee.ai`; its sandbox blocks network access for commands unless
approved. Plain `codex` still loads the user's plugins, MCP servers, hooks and
skills and sends analytics to OpenAI. Codex Cloud and ChatGPT sign-in do not
work with KubeTEE.

**Undo (Codex).** `codex-kubetee`: delete `~/.local/bin/codex-kubetee` and
`~/.codex-kubetee`. Default `codex`: delete the two `# >>> kubetee` sections
from `config.toml` and the `# kubetee-replaced: ` prefixes from the user's
lines (or restore `config.toml.before-kubetee`), and the `kubetee-codex-tls`
lines from the shell startup files. Then delete the key (Step 6).

### OpenCode

OpenCode 1.19.6 was tested. Parts: the shared order above with `CLI=opencode`;
the setup part is **Default opencode (OpenCode)** or **opencode-kubetee
launcher (OpenCode)**.

#### Default opencode (OpenCode)

This adds a `kubetee` provider and the MCP server to
`~/.config/opencode/opencode.json` and makes the saved model the default; the
rest stays, and the old file is kept once as `opencode.json.before-kubetee`.
OpenCode reads the key file itself (`{file:...}`). `FAST` is the user's answer
for `small_model`, used for background calls such as titles. Empty preserves
the shared stored choice or the current `small_model`; it never falls back to
a favorite or the main model. The block stops if settings are in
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
before = str(cfg.get("small_model") or "")
fast = fast or saved_or_empty("fast") or (before[len("kubetee/"):] if before.startswith("kubetee/") else "")
if not fast:
    sys.exit("ask the user which fast/small model OpenCode should use, then run the shared model block with FAST")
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
try:
    before = json.load(open(os.path.join(cfgdir, "opencode.json"))).get("small_model") or ""
except (OSError, ValueError, AttributeError):
    before = ""
fast = fast or saved_or_empty("fast") or (before[len("kubetee/"):] if before.startswith("kubetee/") else "")
if not fast:
    sys.exit("ask the user which fast/small model OpenCode should use, then run the shared model block with FAST")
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
            "# kubetee-launcher 1.4.0 opencode shell: commands the agent runs get the\n"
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
# kubetee-launcher 1.4.0 opencode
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
for v in CONFIG DATA STATE CACHE; do
  if eval "test -n \"\${XDG_${v}_HOME+set}\""; then
    eval "export KUBETEE_USER_XDG_${v}_HOME=\"\$XDG_${v}_HOME\""
  else
    unset "KUBETEE_USER_XDG_${v}_HOME"
  fi
done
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
exec "${OPENCODE_BIN:-opencode}" "$@"
EOF
chmod 755 "$L.new" && mv "$L.new" "$L"
chmod 555 "$HOME/.config/opencode-kubetee/config/opencode"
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
    sys.exit("check failed, nothing recorded: " + "; ".join(problems))
EOF
  ok=$?
  for f in kubetee-check.txt out.json models.txt mcp.txt skills.json; do rm -f "$D/$f"; done
  rmdir "$D" 2> /dev/null
  test "$ok" -eq 0 && python3 "$HOME/.config/kubetee/kubetee-record.py" opencode "$MODE" "$SKILLS"
fi
```

`✗ kubetee failed` in `mcp list` means the gateway did not list its tools in
time: wait a minute and run the check again. Tell the user that
`opencode-kubetee` does not read the project's `opencode.json`, `.opencode/`
or `AGENTS.md`, does not start in a project with OpenCode plugins (use plain
`opencode` there, or remove the plugins), and asks before each shell command.

**Undo (OpenCode).** `opencode-kubetee`: `chmod -R u+w
~/.config/opencode-kubetee`, then delete it and `~/.local/bin/opencode-kubetee`.
Default `opencode`: restore `opencode.json.before-kubetee` (or remove the
`kubetee` provider and MCP entry and set `model` back). Then delete the key
(Step 6).

### Kimi Code

Kimi Code 2.9.0 was tested. Parts: the shared order above with
`CLI=kimi-code`; the setup part is **Default kimi (Kimi Code)** or
**kimi-kubetee launcher (Kimi Code)**. Model aliases are `kubetee/<model id>`.

#### Default kimi (Kimi Code)

This adds a `kubetee` provider, its models and the MCP server to
`~/.kimi-code` (or `$KIMI_CODE_HOME`), makes the saved model the default and
sets `telemetry = false`; the rest stays, and old files are kept once as
`*.before-kubetee`. Like Kimi's own login, it writes the key into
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
# Drop the tables an earlier run wrote (provider kubetee, models kubetee/... or
# kubetee-...), keep everything else as it is.
ours = re.compile(r'\[(providers\.kubetee|models\."kubetee[/-][^"]*")(\]|\.)')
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
out += ["[providers.kubetee]", 'type = "openai"', 'base_url = "https://llm.kubetee.ai/v1"',
        "api_key = " + json.dumps(key), ""]
for name, i in sorted(info.items()):
    caps = ["thinking", "tool_use", "dynamically_loaded_tools"] + (["image_in"] if i["vision"] else [])
    out += ["[models.%s]" % alias(name), 'provider = "kubetee"', "model = " + json.dumps(name),
            "max_context_size = %d" % i["context"],
            "capabilities = " + json.dumps(caps),
            "support_efforts = " + json.dumps(i["efforts"]),
            "default_effort = " + json.dumps(effort), ""]
write(path, "\n".join(out))
print("Kimi Code settings written to", path)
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
       "[tools]",
       "enabled = " + json.dumps(["Agent", "AgentSwarm", "AskUserQuestion", "Bash", "CreateGoal", "CronCreate", "CronDelete", "CronList", "Edit", "ExitPlanMode", "GetGoal", "Glob", "Grep", "NotifyUser", "Read", "ReadMediaFile", "SetGoalBudget", "Skill", "TaskList", "TaskOutput", "TaskStop", "TodoList", "UpdateGoal", "WaitFor", "Write", "select_tools", "mcp__kubetee__*"]),
       'disabled = ["WebSearch", "FetchURL"]', ""]
for name, i in sorted(info.items()):
    caps = ["thinking", "tool_use", "dynamically_loaded_tools"] + (["image_in"] if i["vision"] else [])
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
# kubetee-launcher 1.4.0 kimi-code
# Kimi Code on KubeTEE, confidential, home ~/.kimi-code-kubetee.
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
# Kimi's own service (banners, client settings) is unused here: point it at a
# closed local port so nothing is sent to api.kimi.com or api.kimi.ai.
export KIMI_CODE_BASE_URL=http://127.0.0.1:9 KIMI_CODE_OAUTH_HOST=http://127.0.0.1:9
unset KIMI_CODE_TRUST_WORKSPACE KIMI_MODEL_NAME KIMI_MODEL_API_KEY KIMI_MODEL_BASE_URL
unset KIMI_API_KEY KIMI_BASE_URL KIMI_OAUTH_HOST
unset KIMI_WEB_SEARCH_BASE_URL KIMI_WEB_SEARCH_API_KEY KIMI_WEB_FETCH_BASE_URL KIMI_WEB_FETCH_API_KEY
unset KIMI_CODE_CUSTOM_HEADERS
unset $(awk 'BEGIN { for (k in ENVIRON) if (k ~ /^OTEL_/) print k }')
case "${1:-}" in
  provider)
    if test "${2:-}" != list; then
      echo "kimi-kubetee: only 'kimi provider list' is available in confidential mode; use plain kimi" >&2
      exit 1
    fi
    exec "${KIMI_BIN:-kimi}" "$@" ;;
  export|fork|session|doctor|help) exec "${KIMI_BIN:-kimi}" "$@" ;;
esac
exec "${KIMI_BIN:-kimi}" -m "kubetee/$model:$effort" --skills-dir "$home/skills" "$@"
EOF
chmod 755 "$L.new" && mv "$L.new" "$L"
command -v kimi-kubetee || echo "add ~/.local/bin to PATH"
fi
```

Then run **KubeTEE skills (coding CLIs)** and the check with `MODE=kubetee`.

#### Check and record (Kimi Code)

The call must use Kimi Code's `Read` tool and answer `KubeTEE OK`. The saved
session must name only KubeTEE models, show the MCP tools
(`mcp.tools_discovered`) and offer this skill and the Hub skills;
`kimi-kubetee`'s `provider list` must show only `kubetee`.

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
  (cd "$D" && "$KIMI" -p "Use your Read tool on the file kubetee-check.txt and reply with exactly its content." < /dev/null > "$D/out.txt" 2> /dev/null)
  "$KIMI" provider list < /dev/null > "$D/providers.txt" 2>&1
  python3 - "$D" "$KH" "$MODE" <<'EOF'
import glob, json, os, re, sys
d, kh, mode = sys.argv[1:4]
reply = open(os.path.join(d, "out.txt")).read().strip()
wires = glob.glob(os.path.join(kh, "sessions", "*", "session_*", "agents", "main", "wire.jsonl"))
if not wires:
    sys.exit("check failed, nothing recorded: no Kimi Code session found in " + kh)
tools, models, servers, skills = [], set(), set(), []
for line in open(max(wires, key=os.path.getmtime)):
    e = json.loads(line)
    t, ev = e.get("type"), e.get("event") or {}
    if t == "context.append_loop_event" and ev.get("type") == "tool.call":
        tools.append(ev.get("name"))
    elif t == "usage.record":  # the alias: kubetee/<id> or kubetee/<id>:<effort>
        models.add(re.sub(r"^kubetee/|:(low|medium|high|max)$", "", str(e.get("model"))))
    elif t == "mcp.tools_discovered":
        servers.add(e.get("serverName"))
    elif t == "profile.bind":
        listing = e.get("systemPrompt", "").split("Current available skills:")[-1]
        skills = re.findall(r"(?m)^- ([a-z0-9][a-z0-9-]*):", listing.split("### Built-in")[0])
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
ids = set(open(os.path.join(conf, "kimi-code.models")).read().split())
providers = re.findall(r"(?m)^(\S+)\s+type=", open(os.path.join(d, "providers.txt")).read())
print("reply:", reply.splitlines()[-1] if reply else "none", "/ tools used:", " ".join(tools) or "none")
print("models:", " ".join(sorted(models)) or "none", "/ MCP servers with tools:", " ".join(sorted(servers)) or "none")
print("skills:", " ".join(skills) or "none")
problems = []
if "Read" not in tools or not reply.endswith("KubeTEE OK"):
    problems.append("the Read tool or the reply KubeTEE OK is missing")
if not models or not models <= ids:
    problems.append("a model that is not a KubeTEE model answered")
if "kubetee" not in servers:
    problems.append("the KubeTEE MCP server listed no tools (a slow gateway: run the check again)")
if mode == "kubetee" and servers - {"kubetee"}:
    problems.append("another MCP server is on in kimi-kubetee")
if "kubetee" not in skills or len(skills) < 2:
    problems.append("this skill or the Hub skills are missing: run KubeTEE skills (coding CLIs)")
if mode == "kubetee" and providers != ["kubetee"]:
    problems.append("kimi-kubetee has providers other than kubetee: " + " ".join(providers))
if problems:
    sys.exit("check failed, nothing recorded: " + "; ".join(problems))
EOF
  ok=$?
  for f in kubetee-check.txt out.txt providers.txt; do rm -f "$D/$f"; done
  rmdir "$D" 2> /dev/null
  test "$ok" -eq 0 && python3 "$HOME/.config/kubetee/kubetee-record.py" kimi-code "$MODE" "$KH/skills"
fi
```

Tell the user, for `kimi-kubetee`:

- It still reads `AGENTS.md` (project and `~/.agents/`) as instructions.
- In `kimi-kubetee -p` every tool runs without asking: do not use `-p` on
  files you do not trust. Interactively, shell commands ask first.
- Kimi Code's tools can read the key in its home's `config.toml` and
  `mcp.json`: do not ask it to print its settings; block the key (Step 6) if
  you suspect a leak.
- When Kimi Code asks whether to trust a project, choose **Trust and
  continue**: the launcher already refused projects with their own MCP servers
  or rules.

**Undo (Kimi Code).** `kimi-kubetee`: delete `~/.local/bin/kimi-kubetee` and
`~/.kimi-code-kubetee`. Default `kimi`: restore `config.toml.before-kubetee`
and `mcp.json.before-kubetee` (or remove the `kubetee` provider, models and
MCP entry). Then delete the key (Step 6).

### Other agents

Store the key from `$KEYDIR/key` in the agent's secret store or environment as
`KUBETEE_API_KEY`, then delete `key` and `alias` in `$KEYDIR`. Never put it in
a committed or shared config file.

| Interface | Base URL | Auth |
|---|---|---|
| OpenAI-compatible (`/v1/chat/completions`, `/v1/responses`, `/v1/models`) | `https://llm.kubetee.ai/v1` | `Authorization: Bearer $KUBETEE_API_KEY` |
| Anthropic Messages (`/v1/messages`) | `https://llm.kubetee.ai` | `Authorization: Bearer $KUBETEE_API_KEY` |

Every model from `list-models` whose `mode` is `chat` or absent works on all
three routes, with one known exception listed under Errors. Other modes (for
example `"mode": "embedding"`) do not.

Set `MODEL` to the chat id the user chose from that live reply, then test it:

```bash
MODEL=
BODY="$(python3 - "$MODEL" <<'EOF'
import json, sys
if not sys.argv[1]:
    sys.exit("set MODEL to the chat id the user chose from the live /v1/models reply")
print(json.dumps({"model": sys.argv[1], "messages": [{"role": "user", "content": "Reply with exactly: KubeTEE OK"}],
                  "max_tokens": 300}))
EOF
)" && curl --fail-with-body -sS https://llm.kubetee.ai/v1/chat/completions \
  -H "Authorization: Bearer ${KUBETEE_API_KEY}" -H "Content-Type: application/json" -d "$BODY"
```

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

### Propose a new MCP server or skill

Any agent can propose a tool server or a skill for every KubeTEE account;
KubeTEE reviews each proposal before anything is added. Ask the user first,
and show them exactly what you will send.

**MCP server.** Send it to the gateway with the agent's `sk-` key. Only remote
servers (HTTPS URL, `http` or `sse` transport), never a local command.
Never put an API key or other credential in a proposal: if the server needs
one, say so in the description and KubeTEE arranges it. Name it with lowercase
letters, digits and underscores. Set `KEY_SOURCE` to the file that holds the
key: the profile's `.env` for Hermes (`hermes -p "$PROFILE" config env-path`),
`~/.config/kubetee/<CLI>.key` for a coding CLI, or `$KEYDIR/key` for other
agents.

```bash
python3 - "$KEY_SOURCE" <<'EOF'
import json, sys, urllib.error, urllib.request
text = open(sys.argv[1]).read()
key = next((l.split("=", 1)[1].strip() for l in text.splitlines()
            if l.startswith("KUBETEE_API_KEY=")), text.strip())
proposal = {
    "server_name": "<name>",
    "alias": "<name>",
    "url": "<https URL of the MCP endpoint>",
    "transport": "http",
    "description": "<what it does, who runs it, why KubeTEE users need it>",
}
request = urllib.request.Request(
    "https://llm.kubetee.ai/v1/mcp/server/register", data=json.dumps(proposal).encode(),
    method="POST", headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
try:
    with urllib.request.urlopen(request, timeout=60) as r:
        body = json.load(r)
    print("proposed", body["server_name"], body["server_id"], body.get("approval_status"))
except urllib.error.HTTPError as e:
    sys.exit("refused: %s %s" % (e.code, e.read().decode()[:300]))
EOF
```

It must print `proposed <name> <server_id> pending_review`; give the user the
`server_id`. Once KubeTEE approves the server, it appears in `mcp test`.

**Skill.** Open an issue on https://github.com/KubeTEE-AI/kubetee-skills
titled `Skill proposal: <name>`: what the skill does, when an agent should use
it, and a link to its source or its `SKILL.md`. As in "Report a problem", the
user approves the draft, and no secrets or personal data go in it. With `gh`
signed in as the user:

```bash
gh issue create --repo KubeTEE-AI/kubetee-skills \
  --title "Skill proposal: <name>" --body-file proposal.md
```

Without `gh`, give the user the draft and
https://github.com/KubeTEE-AI/kubetee-skills/issues/new. Approved skills
appear on the Hub, and the Hub parts of Step 5 or the weekly update install
them.

## Step 6 — manage keys and credit

Each block does one thing, is signed by the hotkey and costs nothing on chain.
Run only the one you need. List the keys (it changes nothing; use it to find a
key's `token`):

```bash
B() { btcli --network finney service call --netuid 90 "$@"; }
B list-keys -w "$WALLET" -H "$HOTKEY" --json
```

`list-keys` shows each key's alias, `token` (a hash, not the key), spend,
`max_budget` and `blocked`. The other blocks take that `token`, never the
`sk-` value.

Rename a key when the user asks (only the alias changes; the key keeps
working):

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

Unblock a key the user blocked earlier, when they ask for it back:

```bash
TOKEN=<TOKEN>
B() { btcli --network finney service call --netuid 90 "$@"; }
B unblock-key --key "$TOKEN" -w "$WALLET" -H "$HOTKEY" --json
```

Delete a key only when the user asks: it cannot be undone, and every agent
that uses it stops working. A lost key cannot be shown again: create a new key
(Step 4), then delete the old one. Show the user the key's alias from
`list-keys` and run this only after an explicit yes:

```bash
TOKEN=<TOKEN>
B() { btcli --network finney service call --netuid 90 "$@"; }
B delete-key --key "$TOKEN" -w "$WALLET" -H "$HOTKEY" --json
```

What a deleted key spent stays counted on the balance. Then remove the agent's
local copy, never printing it: for a coding CLI, on the user's yes, delete
`~/.config/kubetee/<CLI>.key` (Kimi Code's settings hold a copy too: run its
setup part with the new key, or remove its `kubetee` provider and MCP entry);
for Hermes, remove the `KUBETEE_API_KEY` line from the profile's `.env`, and
delete any `.env.bak-<date>` copies next to it (a Hermes update made them).

Check credit at any time:

```bash
btcli --network finney service balance --netuid 90 -w "$WALLET" -H "$HOTKEY" --json
```

To top up, ask how many US dollars of credit to add and repeat Step 3 from
"Choose the amount"; if unspent gamma in the deposit covers it, go straight to
the spend. The deposit:

```bash
btcli --network finney gamma show --netuid 90 --hotkey "$WALLET/$HOTKEY" --json
```

`daily_spend_cap_gamma` in that output is the deposit's cap (`null` means
none). Change or remove it only when the user asks, with a dry-run first:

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
| `401` `Key is blocked` | The `sk-` key was blocked | `unblock-key`, or use another key (Step 6) |
| `401` on a signed request | Wrong receiver, stale or reused nonce, or changed body | Use btcli; do not hand-build signatures |
| `400`/`403` on a model | Model id shortened or not offered | Use an id from `list-models` |
| `403` on an old id such as `moonshotai/kimi-k3.1-pro` | Public model ids were renamed with a `-tee` suffix; old ids have no alias | Use `moonshotai/kimi-k3.1-pro-tee`, or another exact id from the current `/v1/models` reply |
| Spend fails `ServiceDoesNotExist` | The on-chain service record changed | Stop; re-run Step 1 |
| `400` `Unexpected message role` with `qwen/qwen3.8-27b-tee` in Claude Code or Codex | The model is not active yet: it is listed, but it does not accept Claude Code's system prompt or Codex's `developer` messages | Use another model; selecting this one prints a `NOT_YET` warning, but it stays in the complete catalog |
| `TLSV1_ALERT_PROTOCOL_VERSION`, or `no TLS 1.3`, from `python3` | This `python3` cannot do TLS 1.3, which the gateway requires | Put a `python3` built with OpenSSL first on `PATH` (Step 1) |
| MCP tools time out or are not listed | Right after a new session the gateway can take more than 30 s to list its tools | Wait a minute and run the check again |
| Codex on macOS: `error sending request` | Codex's default TLS library stops at TLS 1.2 | Set `CODEX_CA_CERTIFICATE` (Default codex (Codex)); `codex-kubetee` sets it |
| Privacy check after a Hermes update: `FINDING: plugin google (catalog:…) is on` (or `qqbot`, `weixin`) | Hermes 1.0.0 and later: the update installed and turned on new plugins in a profile that allows it | Run the privacy check block of Step 5: `kubetee-tee` switches them off; elsewhere ask per finding |
| `FINDING: copies of .env left by a Hermes update hold the KubeTEE key` | Hermes 1.0.0 and later: the update migrated the profile's settings and kept `.env.bak-<date>` copies (mode 600) | Ask the user; on a yes, run the printed `rm` line |
| `Waiting for the default plugin install to finish…` | Hermes 1.0.0 and later: `plugins disable` waits (up to 2 minutes) for Hermes's background plugin install | Wait; the privacy check block runs `--apply` again until nothing is left to fix |
| `provider '<name>' is disabled in config`, or `installed but disabled`, in `kubetee-tee` | The strict privacy check disabled that provider or its plugin | Expected: `kubetee-tee` uses only KubeTEE |

## Verify the confidential computing claim

The gateway proves it runs in an AMD SEV-SNP guest and that the TLS key of
your connection was generated inside it. Fetch the evidence with a fresh nonce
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
VERIFIER_REV=a91c52f11e38e06113ec723d10282d4e845c8eb5
VERIFIER_HOME="$HOME/.local/share/kubetee-attestation-verifier"
command -v cargo >/dev/null 2>&1 \
  || { echo "cargo not found: install Rust from https://rustup.rs, then run this block again"; false; } \
  && cargo install --locked --quiet --root "$VERIFIER_HOME" \
    --git https://github.com/KubeTEE-AI/kubetee-attestation-verifier \
    --rev "$VERIFIER_REV" kubetee-attestation-verifier \
  && cargo install --list --root "$VERIFIER_HOME" | grep -F "rev=$VERIFIER_REV#"
```

It must print one line with `rev=a91c52f11e38e06113ec723d10282d4e845c8eb5` and
exit 0; if not, stop and tell the user. A re-run keeps that copy or replaces
an older one. The commit pins the source and `--locked` pins every dependency
to its `Cargo.lock`.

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

## Report a problem

Open an issue on https://github.com/KubeTEE-AI/kubetee-website when a step
fails although you followed it, output differs from this skill, or an
instruction is unclear or could be better. Stop first (fail closed), then
report.

Issues are public. Write a draft and show it to the user; open it only with
their yes. Never put in it a seed phrase, mnemonic, coldkey file, private key,
`sk-` value, key token or `.env` content. Leave out wallet names, SS58
addresses, balances and local paths unless the user agrees to share them.

Title: `SKILL.md <version>: <short summary>`. Body: the skill version, step
and block; the agent and its version, OS and shell; the command, what this
skill said should happen and what happened (output with anything sensitive
removed); for an improvement, what was unclear and a suggested change. Add to
an open issue on the same problem instead of opening another. With the GitHub
CLI signed in as the user:

```bash
gh issue list --repo KubeTEE-AI/kubetee-website --search "SKILL.md in:title" --state open
gh issue create --repo KubeTEE-AI/kubetee-website \
  --title "SKILL.md <version>: <summary>" --body-file issue.md
```

Without `gh`, give the user the draft and
https://github.com/KubeTEE-AI/kubetee-website/issues/new.

## References

- Services document: https://llm.kubetee.ai/gamma/services.json
- API schema: https://llm.kubetee.ai/gamma/openapi.json
- Bittensor services guide: https://www.bittensor.com/docs/guides/services
- Bittensor gamma guide: https://www.bittensor.com/docs/guides/gamma
- Agent map: https://kubetee.ai/llms.txt
- Issues: https://github.com/KubeTEE-AI/kubetee-website/issues
