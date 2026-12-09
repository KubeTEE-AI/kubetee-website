---
name: kubetee
description: "Use when onboarding an agent to KubeTEE: wallet, gamma credit, sk- keys, Hermes or Claude Code."
version: 1.2.5
author: KubeTEE AI
license: MIT
metadata:
  canonical_url: https://kubetee.ai/SKILL.md
  netuid: 90
  service_hotkey: 5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE
  services_document: https://llm.kubetee.ai/gamma/services.json
  api_base_url: https://llm.kubetee.ai/v1
  tested_with: btcli 11.3.8, Hermes Agent 0.23.6, Claude Code 2.1.332
---

# KubeTEE onboarding

KubeTEE runs AI inference inside hardware trusted execution environments
(AMD SEV-SNP gateway, Intel TDX + NVIDIA confidential GPUs) on Bittensor
subnet 90. You pay with **gamma**: the wallet owner turns TAO into gamma, then
spends gamma at the KubeTEE service, and that hotkey gets the same amount of
USD credit (1 gamma = 1 USD). There is no account, email or card.

This skill takes an agent from nothing to a working setup:

0. make sure this copy of the skill is the current one;
1. check the tools and the on-chain service;
2. create or assign a dedicated Bittensor wallet;
3. deposit gamma and confirm the credit;
4. create an `sk-` key for the agent;
5. configure Hermes, Claude Code or another agent: provider, MCP tools,
   KubeTEE skills and a privacy check (Hermes: optionally a weekly update);
6. manage keys and top up later.

## Rules for the agent following this skill

- **Ask before every money step.** Minting and spending are irreversible
  chain transactions. First ask the user how much credit they want, in US
  dollars (1 gamma = 1 USD). Then show the dry-run preview, get the user's
  explicit yes for that exact amount, and only then execute. Never pick an
  amount yourself.
- **Never reveal secrets.** Never print, paste, log or upload a seed phrase,
  mnemonic, coldkey file, private key or `sk-` value. Commands below send
  those to files with mode 600, never to your output.
- **Use a dedicated wallet** with a small balance. Never use `--overwrite`.
  Never touch a wallet the user did not name for this purpose.
- **Fail closed.** If a check below does not match exactly, stop and tell the
  user. Do not work around it.
- **Report what does not work.** If a step fails although you followed it
  exactly, its output differs from what this skill says, or an instruction is
  unclear or could be better, offer the user a GitHub issue (see
  "Report a problem").
- Run each block on its own and check its exit code before continuing. If
  your shell does not keep variables between commands, set `WALLET`,
  `HOTKEY`, `SERVICE`, `KEYDIR` and `PROFILE` again at the top of each block.

Fixed values used below:

```bash
NETUID=90
SERVICE=5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE
```

## Step 0 — use the current version of this skill

This skill changes when KubeTEE adds features or changes the setup, and an
installed copy does not update itself. Every time you use it, first compare
this copy with the published one. The block knows this copy's version:

```bash
python3 - <<'EOF'
import json, sys, urllib.request
THIS_COPY = "1.2.5"
try:
    with urllib.request.urlopen("https://kubetee.ai/.well-known/skills/index.json", timeout=30) as r:
        index = json.load(r)
    published = next(s["version"] for s in index["skills"] if s["name"] == "kubetee")
except Exception as e:
    sys.exit("could not read the published version: %s" % e)
def key(v):
    return tuple(int(x) for x in v.split("."))
if key(published) > key(THIS_COPY):
    print("update: this copy is %s, the published skill is %s" % (THIS_COPY, published))
else:
    print("current: %s (published %s)" % (THIS_COPY, published))
EOF
```

If it prints `current`, continue with Step 1. If it prints `update`, get the
new copy before doing anything else, tell the user which version you moved
from and to, and continue with Step 1 of the new copy (do not repeat its
Step 0; if the new copy still says `update`, stop and tell the user). If the
block fails, say so to the user and continue with this copy.

**Hermes Agent.** If this copy is not inside a Hermes `skills/` directory
(a first onboarding: you read it from the URL or a file), there is nothing to
update; continue with Step 1, and Step 5 installs it. Otherwise, commands must
target the profile this skill is installed in, which is not always the one
`hermes` picks by default. Read it from this file's own path (`~` is your
home directory, `$HOME`):

- `~/.hermes/profiles/<NAME>/skills/kubetee/SKILL.md` → `PROFILE=<NAME>`
- `~/.hermes/skills/kubetee/SKILL.md` → `PROFILE=default`
- anywhere else, `<DIR>/skills/kubetee/SKILL.md` → `export HERMES_HOME=<DIR>`
  and `PROFILE=default`

Check whether the profile has KubeTEE Hub skills:

```bash
if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && test -n "$ENV_FILE"; then
  python3 - "$(dirname "$ENV_FILE")" <<'EOF'
import glob, os, sys
home = sys.argv[1]
if not os.path.isfile(os.path.join(home, "skills", "kubetee", "SKILL.md")):
    sys.exit("this skill is not installed in " + home + ": check PROFILE")
found = (os.path.isdir(os.path.join(home, "skills", "kubetee-hub"))
         or os.path.isfile(os.path.join(home, "scripts", "kubetee-hub-sync.py"))
         or glob.glob(os.path.join(home, "skills", "kubetee", "*", "SKILL.md")))
print("Hub skills: yes" if found else "Hub skills: no")
EOF
else
  echo "cannot read Hermes profile $PROFILE"; false
fi
```

If the block fails, stop and tell the user.

If it prints `Hub skills: yes`, first run the Hub block of Step 5 from
https://kubetee.ai/SKILL.md. It updates them and moves skills that version
1.0.0 put inside this skill's directory (`skills/kubetee/`) to
`skills/kubetee-hub/`; Hermes counts those as local edits and will not update
this skill while they are there. Then update this skill:

```bash
hermes -p "$PROFILE" skills update kubetee
```

`Updated 1 skill(s).` at the end means it worked, and `No updates
available.` means the copy was already current. The lines before it
(`already installed`, `Quarantined to …`, the security scan and its
`python_subprocess` note) are normal. If Hermes prints `Skipping: kubetee —
you have local edits`, or says the skill was not installed from a URL or a
registry, do not overwrite anything: tell the user, then read
https://kubetee.ai/SKILL.md and follow that copy. Then load the `kubetee`
skill again and continue with its Step 1.

If the profile has the privacy check of Step 5, run it whenever you use this
skill. It prints nothing unless Hermes or the profile's settings changed and
there is a new finding:

```bash
HOME_DIR="$(dirname "$(hermes -p "$PROFILE" config env-path)")"
if test -f "$HOME_DIR/scripts/kubetee-privacy-check.py"; then
  python3 "$HOME_DIR/scripts/kubetee-privacy-check.py" --if-changed
fi
```

If it prints any `FINDING`, handle them with the user as Step 5 describes.

**Claude Code** (this copy is `~/.claude-kubetee/skills/kubetee/SKILL.md`):
update this skill, read this file again, then run the two blocks under
**KubeTEE skills** in the Claude Code section of Step 5. They update the
installed Hub skills; ask the user before installing any newly offered one:

```bash
curl --fail -sS https://kubetee.ai/SKILL.md -o "$HOME/.claude-kubetee/skills/kubetee/SKILL.md"
```

**Installed with `npx skills`** (`npx skills add https://kubetee.ai`): run
`npx skills update kubetee`, then read the installed `SKILL.md` again. If it
still has the old version (a single-agent install is copied, not linked),
read https://kubetee.ai/SKILL.md and follow that.

**Any other agent:** read https://kubetee.ai/SKILL.md and follow that copy.
If the agent installed this skill from a file or URL, replace the installed
copy with it.

## Step 1 — tools and service check

btcli 11.3.8 or newer is required (`service` and `gamma` commands):

```bash
btcli --version
```

If it is missing or older, ask the user, then install or upgrade it with
[uv](https://docs.astral.sh/uv/):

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

The output goes to `/dev/null` because it contains the seed phrases. Tell the
user, without opening the files, that the recovery phrases are stored in
`~/.bittensor/wallets/<WALLET>/coldkey` and `.../hotkeys/<HOTKEY>` (field
`secretPhrase`) and that they should back them up offline. `--no-password`
stores the coldkey unencrypted so you can sign without prompts; this is why
the wallet must be dedicated and hold only a small balance. If the user wants
a password-protected coldkey, they create the wallet themselves and run the
two Step 3 transactions themselves.

### Assign an existing wallet

Use only a wallet the user names for this purpose:

```bash
WALLET=<name the user gave>
HOTKEY=default
```

Each hotkey is a separate KubeTEE account. If the user names a hotkey that
already exists, set `HOTKEY` to it and skip the next block. If the user wants
a new hotkey in that wallet, set `HOTKEY` to its name and create it. The output goes to
`/dev/null` because it contains the hotkey's recovery phrase:

```bash
if test -e ~/.bittensor/wallets/"$WALLET"/hotkeys/"$HOTKEY"; then
  echo "hotkey $HOTKEY exists: ask the user whether to use it or pick another name"; false
else
  btcli wallet new-hotkey -w "$WALLET" -H "$HOTKEY" --json > /dev/null
fi
```

Tell the user the hotkey's recovery phrase is in
`~/.bittensor/wallets/<WALLET>/hotkeys/<HOTKEY>` and should be backed up
offline.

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

### Fund the coldkey

The coldkey pays `$TAO` plus a small network fee, shown as `fee_tao` in the
mint preview below (about τ0.0008 recently). Check the free
balance. If it is lower than that, give the user the `coldkey_ss58` address
and the amount to send, and wait until the TAO has arrived:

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

Spending turns deposit gamma into KubeTEE credit for the hotkey. Record the
credit before spending, so the new credit can be confirmed afterwards (a
hotkey that has never spent shows zeros):

```bash
btcli --network finney service balance --netuid 90 -w "$WALLET" -H "$HOTKEY" --json
```

Spend the amount the user chose. If the price moved and the mint returned
less than `$USD`, tell the user and spend what the mint returned instead.
Preview first:

```bash
btcli --network finney gamma spend --netuid 90 --service-hotkey "$SERVICE" \
  --proxy-for self --amount-gamma "$USD" -w "$WALLET" -H "$HOTKEY" --dry-run --json
```

Check `signer_address` is the user's `hotkey_ss58`, `args.service_hotkey_ss58`
is `5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE`, and `violations` is
empty. After the user confirms, run it with `--yes` instead of `--dry-run`.
The spend has no TAO fee.

### Confirm the credit

KubeTEE credits a spend once it is finalized, normally within a minute.
Check again until `credited_usd` has grown by the amount spent:

```bash
btcli --network finney service balance --netuid 90 -w "$WALLET" -H "$HOTKEY" --json
```

`remaining_usd` must equal `credited_usd - used_usd`. If the credit has not
grown after 3 minutes, stop and report it with the extrinsic id from the
spend output.

## Step 4 — create an sk- key for the agent

Many agents (Hermes, OpenAI and Anthropic SDKs, coding CLIs) need a bearer
key. A key spends from the hotkey's one balance. Ask the user for a key name
and an optional per-key cap in US dollars. Without a cap, leave out
`--max-budget <USD>`.

The key is returned once. This block writes it straight to a private
directory and prints only the key name:

```bash
KEYDIR="$HOME/.config/kubetee-onboarding"
mkdir -p "$HOME/.config" && mkdir -m 700 -p "$KEYDIR"
(
umask 077
btcli --network finney service call --netuid 90 generate-key \
  --key-alias <KEY_NAME> --max-budget <USD> -w "$WALLET" -H "$HOTKEY" --json > "$KEYDIR/out.json"
python3 - "$KEYDIR" <<'EOF'
import json, os, sys
d = sys.argv[1]
try:
    body = json.load(open(os.path.join(d, "out.json"))).get("body") or {}
except ValueError:
    sys.exit("generate-key failed: see the btcli error above")
key = body.get("key", "")
if not key.startswith("sk-"):
    sys.exit("no key returned: " + str(body.get("error") or body)[:200])
with open(os.path.join(d, "key"), "w") as f:
    f.write(key)
print("created key", body.get("key_alias"))
EOF
rc=$?
rm -f "$KEYDIR/out.json"
exit "$rc"
)
```

The parentheses keep `umask 077` from staying set in your shell.

The key now sits in `$KEYDIR/key`. Step 5 moves it into the agent's secret
store and deletes the directory.

## Step 5 — configure the agent

### Hermes Agent

Do all five parts, in this order: the provider, the key, the MCP tools, the
KubeTEE skills and the privacy check. The setup is complete only when each
part's check passes.

Ask the user: **add KubeTEE to the current (default) profile, or create a new
KubeTEE-only profile?** A separate profile is recommended for confidential
work: a model picker cannot then send that work to another provider.

New profile (names are lowercase letters and digits). Check the name is free
first; if it is taken, ask the user for another name or whether to reuse that
profile:

```bash
PROFILE=kubetee
hermes profile list
hermes profile create "$PROFILE" --no-credentials --description "KubeTEE confidential inference"
```

Default profile instead:

```bash
PROFILE=default
```

Every Hermes command below names the profile as `hermes -p "$PROFILE"`.
`hermes profile create` also adds a `~/.local/bin/<PROFILE>` command, and a
Hermes gateway that is already running for the default profile serves the new
profile too.

Install this skill in the profile, so Step 0 and the weekly update can keep it
current. Skip this if the profile already has it:

```bash
HOME_DIR="$(dirname "$(hermes -p "$PROFILE" config env-path)")"
if test -f "$HOME_DIR/skills/kubetee/SKILL.md"; then
  echo "kubetee skill already installed"
else
  hermes -p "$PROFILE" skills install https://kubetee.ai/SKILL.md --yes
fi
```

It must print `Installed: kubetee` or `kubetee skill already installed`.

Add the provider with every chat model the hotkey can use, read from
`list-models` (embedding models, `"mode": "embedding"`, are left out), and
make `moonshotai/kimi-k3.1-pro-tee` the default (pick another
id from the list if the user prefers). Model ids must be used exactly as
listed; short names are refused:

```bash
btcli --network finney service call --netuid 90 list-models -w "$WALLET" -H "$HOTKEY" --json > "$KEYDIR/models.json"
python3 - "$KEYDIR/models.json" > "$KEYDIR/provider.json" <<'EOF'
import json, sys
ids = [m["id"] for m in json.load(open(sys.argv[1]))["body"]["data"]
       if m.get("mode") in (None, "chat")]
if not ids:
    sys.exit("no models returned")
default = "moonshotai/kimi-k3.1-pro-tee" if "moonshotai/kimi-k3.1-pro-tee" in ids else ids[0]
print(json.dumps({"name": "KubeTEE", "api": "https://llm.kubetee.ai/v1",
                  "key_env": "KUBETEE_API_KEY", "transport": "chat_completions",
                  "default_model": default, "discover_models": False, "models": ids}))
EOF
hermes -p "$PROFILE" config set providers.kubetee "$(cat "$KEYDIR/provider.json")"
hermes -p "$PROFILE" config set model.provider custom:kubetee
hermes -p "$PROFILE" config set model.base_url https://llm.kubetee.ai/v1
hermes -p "$PROFILE" config set model.default "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["default_model"])' "$KEYDIR/provider.json")"
hermes -p "$PROFILE" config set model.api_mode chat_completions
```

For a KubeTEE-only profile, also remove fallbacks and borrowed logins:

```bash
hermes -p "$PROFILE" config set fallback_providers '[]'
hermes -p "$PROFILE" config set auth.adopt_external_logins false
```

Move the key into the profile's `.env` without printing it, replacing any old
`KUBETEE_API_KEY` line:

```bash
ENV_FILE="$(hermes -p "$PROFILE" config env-path)"
python3 - "$KEYDIR/key" "$ENV_FILE" <<'EOF'
import os, sys
key = open(sys.argv[1]).read().strip()
path = sys.argv[2]
lines = open(path).read().splitlines() if os.path.exists(path) else []
lines = [l for l in lines if not l.startswith("KUBETEE_API_KEY=")]
lines.append("KUBETEE_API_KEY=" + key)
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write("\n".join(lines) + "\n")
os.chmod(path, 0o600)
print("key stored in", path)
EOF
rm -rf "$KEYDIR"
```

Verify with a real call:

```bash
hermes -p "$PROFILE" status
hermes -p "$PROFILE" chat -q "Reply with exactly: KubeTEE OK"
```

`status` must show `Provider: custom:kubetee` and list `KubeTEE` under
`Providers`. If the reply does not arrive, check the credit (Step 3) before
changing anything else.

`Providers` may also list logins this profile shares with the default
profile (for example Nous Portal, Anthropic or xAI): a new profile can still
read the default profile's OAuth logins. The privacy check below shows what
can use them.

### MCP tools (Hermes)

The same key reaches KubeTEE's MCP gateway: tools for web search and
scraping, code and model documentation, Bittensor data and more. Which tool
servers the key reaches can change without a new version of this skill;
`mcp test` below lists them as they are today. Some tool calls are charged to
the same credit as inference. Add it with the key read from the profile's
`.env` (`${KUBETEE_API_KEY}` is resolved by Hermes, never written into the
config):

```bash
hermes -p "$PROFILE" config set mcp_servers.kubetee '{"url": "https://llm.kubetee.ai/mcp", "headers": {"Authorization": "Bearer ${KUBETEE_API_KEY}"}}'
hermes -p "$PROFILE" mcp test kubetee
```

`mcp test` must connect and list the tools.

### Propose a new MCP server or skill

Any agent can propose a tool server or a skill for every KubeTEE account.
KubeTEE reviews each proposal before anything is added. Ask the user first,
and show them exactly what you will send.

**MCP server.** Send it to the gateway with the agent's `sk-` key. Only
remote servers can be proposed (HTTPS URL, `http` or `sse` transport), never
a local command. Never put an API key or other credential in a proposal: if
the server needs one, say so in the description and KubeTEE arranges it.
Name it with lowercase letters, digits and underscores. Set `KEY_SOURCE` to
the file that holds the key: the profile's `.env` for Hermes
(`hermes -p "$PROFILE" config env-path`), or `$KEYDIR/key` for other agents.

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

It must print `proposed <name> <server_id> pending_review`. Give the user the
`server_id`. Once KubeTEE approves the server, it appears in `mcp test`.

**Skill.** Open an issue on https://github.com/KubeTEE-AI/kubetee-skills with
the title `Skill proposal: <name>`. Say what the skill does and when an agent
should use it, and link to its source or paste its `SKILL.md`. The same rules
as "Report a problem" apply: the user approves the draft, and no secrets or
personal data go in it. With `gh` signed in as the user:

```bash
gh issue create --repo KubeTEE-AI/kubetee-skills \
  --title "Skill proposal: <name>" --body-file proposal.md
```

Without `gh`, give the user the draft and the link
https://github.com/KubeTEE-AI/kubetee-skills/issues/new. Approved skills are
published on the KubeTEE Hub, and the Hub block below or the weekly update
installs them.

### KubeTEE skills (Hermes)

KubeTEE publishes Agent Skills for its customers on the gateway's Skills Hub.
Its public catalog (`https://llm.kubetee.ai/public/skill_hub`) lists each
published skill with a download URL under
`https://llm.kubetee.ai/claude-code/plugins/` and the archive's SHA-256.
Neither needs a key. Every profile therefore gets the same skills: all those
the catalog marks enabled and whose security scan passed
(`security_scan_passed: true`), whatever its `sk-` key may use, and the sync works
for keys limited to some routes too. This block saves a sync script in the
profile's `scripts/` directory and runs it. The script reads the catalog,
downloads each enabled skill whose scan passed, checks its SHA-256 against the
digest the catalog states, and installs the skill's own directory from the archive into
the profile's `skills/kubetee-hub/` directory (not `skills/kubetee/`: that is
this skill's own directory, which `hermes skills update` replaces whole). It
sends no key and prints only names, versions and digests. The catalog and the
archives come from the same host, so the SHA-256 check catches a corrupted or
mismatched download, not a compromised gateway; that trust rests on the TLS
connection to `llm.kubetee.ai`.

```bash
ENV_FILE="$(hermes -p "$PROFILE" config env-path)"
HOME_DIR="$(dirname "$ENV_FILE")"
mkdir -p "$HOME_DIR/scripts"
cat > "$HOME_DIR/scripts/kubetee-hub-sync.py" <<'EOF'
"""Install or update the KubeTEE Hub skills from the gateway's public catalog."""
import hashlib, io, json, os, re, shutil, sys, zipfile
import urllib.error, urllib.request
home = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = "https://llm.kubetee.ai/public/skill_hub"
ARCHIVES = "https://llm.kubetee.ai/claude-code/plugins/"
MAX_BYTES = 64 * 1024 * 1024
dest = os.path.join(home, "skills", "kubetee-hub")
legacy = os.path.join(home, "skills", "kubetee")
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
opener = urllib.request.build_opener(NoRedirect)
class Unavailable(Exception):
    pass
def get(url):
    try:
        with opener.open(urllib.request.Request(url), timeout=60) as r:
            data = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        raise Unavailable("the Hub answered HTTP %d for %s" % (e.code, url))
    except OSError as e:
        raise Unavailable("cannot reach the Hub for %s: %s" % (url, getattr(e, "reason", e)))
    if len(data) > MAX_BYTES:
        raise Unavailable("the Hub sent more than 64 MiB for " + url)
    return data
def unsafe(path):
    return (path.startswith("/") or "\\" in path or ":" in path
            or any(part in ("", ".", "..") for part in path.split("/")))
def drop_legacy(name):
    old_copy = os.path.join(legacy, name)
    if os.path.isfile(os.path.join(old_copy, "SKILL.md")):
        shutil.rmtree(old_copy)
        print("moved", name, "to skills/kubetee-hub/")
try:
    catalog = json.loads(get(CATALOG))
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
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name):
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
        data = get(source["url"])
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
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        members = [m for m in archive.infolist() if not m.is_dir()]
        names = [m.filename for m in members]
        refused = (prefix + "SKILL.md" not in names
                   # Exact or case-only duplicates collide on a case-insensitive disk.
                   or len({n.lower() for n in names}) != len(names)
                   or sum(m.file_size for m in members) > MAX_BYTES
                   or any(unsafe(n) or not (n == ".claude-plugin/plugin.json"
                                            or n.startswith(prefix)) for n in names))
        if not refused:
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
    if refused:
        refuse("%s: unsafe or incomplete archive, nothing installed for it" % name)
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
python3 "$HOME_DIR/scripts/kubetee-hub-sync.py"
rc=$?
hermes -p "$PROFILE" skills list
test "$rc" -eq 0
```

The script prints each skill it installs, updates or removes, and each one it
holds back because its scan has not passed; a run that changes nothing else
prints nothing. Every installed name must appear in
`hermes -p "$PROFILE" skills list`. Tell the user which skills were installed,
and which were held back. Run the script again to update them (Step 0 and the
weekly update below do). A skill whose scan has not passed (`security_scan_passed`
missing or not `true`) is neither installed nor updated, but a copy installed
before stays. The script removes only skills it installed itself, once the Hub
stops offering them or marks them disabled (`enabled` exactly `false`). An
entry whose `enabled` is missing or anything but `true` or `false` is refused.
If any catalog entry is refused, or an archive cannot be downloaded, it
installs the others, removes nothing and exits non-zero. A skill whose
installed digest already matches the catalog is not downloaded again.
Skills an older version of this skill put in `skills/kubetee/` are moved to
`skills/kubetee-hub/`; the old copy is deleted only once the new one is
installed.
Restart any running Hermes session of this profile so it loads the MCP tools
and the skills.

### Privacy check (Hermes)

Every Hermes setup is different. KubeTEE keeps inference confidential, but
some Hermes tools, side tasks and add-ons send content to other services. This
check reads the profile's settings and changes nothing. It saves itself in the
profile's `scripts/` directory, so Step 0 and the weekly update can run it
again when Hermes or the profile's settings change:

```bash
HOME_DIR="$(dirname "$(hermes -p "$PROFILE" config env-path)")"
mkdir -p "$HOME_DIR/scripts"
cat > "$HOME_DIR/scripts/kubetee-privacy-check.py" <<'EOF'
"""Read-only report of where this Hermes profile can send content outside KubeTEE."""
import json, os, re, subprocess, sys
home = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def hermes(*args, ok=(0,)):
    p = subprocess.run(["env", "HERMES_HOME=" + home, "hermes", *args],
                       capture_output=True, text=True)
    if p.returncode not in ok:
        sys.exit("hermes %s failed: %s" % (" ".join(args), (p.stderr or p.stdout)[-300:]))
    return re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", p.stdout)
def get(key):
    out = hermes("config", "get", key, "--json", ok=(0, 1)).strip()
    try:
        return json.loads(out)
    except ValueError:
        return None
def stamp():
    files = [hermes("config", "path").strip(), os.path.join(home, ".env")]
    return [version] + [os.path.getmtime(f) if os.path.exists(f) else 0 for f in files]
version = hermes("--version").splitlines()[0].strip()
marker = os.path.join(home, "scripts", ".kubetee-privacy-check.json")
last = json.load(open(marker)) if os.path.exists(marker) else {}
quiet = "--if-changed" in sys.argv
if quiet and last.get("stamp") == stamp():
    sys.exit(0)
seen = set(last.get("findings", [])) if quiet else set()
H = "HERMES_HOME=%s hermes" % home
found = []
def finding(text, *fix):
    found.append(text)
    if text in seen:
        return
    print("FINDING:", text)
    for line in fix:
        print("  fix:", line)
if get("model.provider") != "custom:kubetee":
    finding("the main model is not KubeTEE: repeat the provider block of Step 5")
if get("fallback_providers"):
    finding("fallback providers can receive the conversation",
            H + " config set fallback_providers '[]'")
if (get("auxiliary.vision.provider") or "auto") == "auto":
    finding("images go to OpenRouter, Nous Portal or DeepInfra if KubeTEE cannot take them",
            H + " config set auxiliary.vision.provider main")
for task, cfg in sorted((get("auxiliary") or {}).items()):
    if isinstance(cfg, dict) and ((cfg.get("provider") or "auto") not in ("auto", "main")
                                  or cfg.get("base_url") or cfg.get("model")):
        finding("side task %s uses another model or endpoint" % task,
                H + " config set auxiliary.%s.provider main" % task,
                H + " config unset auxiliary.%s.model" % task,
                H + " config unset auxiliary.%s.base_url" % task)
d = get("delegation") or {}
if d.get("provider") or d.get("base_url") or d.get("model"):
    finding("sub-agents use another model or endpoint",
            H + " config unset delegation.provider", H + " config unset delegation.model",
            H + " config unset delegation.base_url")
if get("memory.provider"):
    finding("memory is kept by an external provider: %s" % get("memory.provider"),
            H + " config unset memory.provider")
for name in sorted(get("mcp_servers") or {}):
    if name != "kubetee":
        finding("MCP server %s receives tool arguments outside KubeTEE" % name,
                H + " mcp remove " + name)
keys = [l.split("=", 1)[0] for l in open(os.path.join(home, ".env"))
        if "=" in l and not l.startswith("#")] if os.path.exists(os.path.join(home, ".env")) else []
chats = sorted({k.split("_")[0].lower() for k in keys if re.match(
    r"(TELEGRAM|DISCORD|SLACK|WHATSAPP|SIGNAL|MATRIX|MATTERMOST|EMAIL|BLUEBUBBLES)_", k)})
LOCAL = {"terminal", "file", "code_execution", "skills", "todo", "memory", "session_search",
         "clarify", "delegation", "cronjob", "kanban", "computer_use", "vision"}
for platform in ["cli", "api_server", "cron"] + chats:
    listing = hermes("tools", "list", "--platform", platform)
    out = [t for t in re.findall(r"(?m)^\s*\u2713 enabled\s+(\S+)", listing) if t not in LOCAL]
    if out:
        finding("tools that reach other services are on for %s: %s" % (platform, " ".join(out)),
                H + " tools disable --platform %s %s" % (platform, " ".join(out)))
if quiet:
    new = [f for f in found if f not in seen]
    if new:
        print("privacy check: %d new finding(s) (%s)" % (len(new), version))
    with open(marker, "w") as f:
        json.dump({"stamp": stamp(), "findings": found}, f)
    sys.exit(0)
for platform in chats:
    print("NOTE: messages to this profile also pass through %s" % platform)
logins = re.search(r"Providers:\s*(.*)", hermes("status"))
others = [p.strip() for p in (logins.group(1).split(",") if logins else []) if p.strip() != "KubeTEE"]
if others:
    print("NOTE: logins shared from the default profile: %s. With the checks above clear, "
          "only tools you keep can use them." % ", ".join(others))
print("NOTE: Hermes can also read provider keys from the shell it is started from.")
print("NOTE: terminal and code tools can still reach the network when the agent runs them.")
with open(marker, "w") as f:
    json.dump({"stamp": stamp(), "findings": found}, f)
print("privacy check: %d finding(s) (%s)" % (len(found), version))
EOF
python3 "$HOME_DIR/scripts/kubetee-privacy-check.py"
```

Show the user every `FINDING` and `NOTE` line, in plain words. For each
`FINDING`, ask the user whether to apply its `fix` lines, recommending yes,
and run only the ones they approve, exactly as printed. Then run the check
again and tell the user what is left. A `NOTE` needs no action. Never change
these settings without the user's yes: some users need web search or other
tools in this profile. The KubeTEE MCP tools (`mcp_servers.kubetee`) are not a
finding. A declined finding is not raised again by those later runs; a new
one is.

### Weekly update (Hermes, optional)

Ask the user: **should Hermes check every week for a new version of this
skill and of the KubeTEE Hub skills, and install it?** Only if they say yes,
add the job. It runs a script, not the model, so it costs no credit:

```bash
HOME_DIR="$(dirname "$(hermes -p "$PROFILE" config env-path)")"
mkdir -p "$HOME_DIR/scripts"
cat > "$HOME_DIR/scripts/kubetee-update.sh" <<'EOF'
#!/bin/sh
# Weekly KubeTEE update: the Hub skills first (moving any that sit inside
# this skill's directory), then this onboarding skill.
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
if test -f "$HERMES_HOME/scripts/kubetee-privacy-check.py"; then
  python3 "$HERMES_HOME/scripts/kubetee-privacy-check.py" --if-changed
fi
test "$rc" -eq 0 || printf 'hermes skills update failed:\n%s\n' "$out"
EOF
hermes -p "$PROFILE" cron create "0 9 * * 1" --name kubetee-update --script kubetee-update.sh --no-agent
hermes -p "$PROFILE" cron status
```

The job runs on Mondays at 09:00 and prints only when something changed or
failed; `hermes -p "$PROFILE" cron runs` shows its output. `hermes skills update` never
overwrites a skill the user edited: it reports it instead. Cron jobs fire only
while the Hermes gateway runs. If `cron status` says no scheduler serves the
profile, tell the user, and install the gateway only if they ask. Remove the
job with `hermes -p "$PROFILE" cron remove kubetee-update`.

### Claude Code

Do all four parts, in this order: the launcher, the MCP tools, the KubeTEE
skills and the privacy notes. The setup is complete only when each part's
check passes.

Claude Code gets a separate command, `claude-kubetee`, with its own settings
directory `~/.claude-kubetee`. It works like a KubeTEE-only Hermes profile:
it sends every request to KubeTEE, and it does not see the plugins, hooks,
MCP servers or claude.ai login of the user's normal `claude` setup. Plain
`claude` is not changed.

Move the key into `~/.config/kubetee` and pick the model from `list-models`
(chat models only). The block prints the ids; `moonshotai/kimi-k3.1-pro-tee` is
the default, and the user may pick another id from the list:

```bash
btcli --network finney service call --netuid 90 list-models -w "$WALLET" -H "$HOTKEY" --json > "$KEYDIR/models.json"
python3 - "$KEYDIR" <<'EOF'
import json, os, sys
keydir = sys.argv[1]
ids = [m["id"] for m in json.load(open(os.path.join(keydir, "models.json")))["body"]["data"]
       if m.get("mode") in (None, "chat")]
if not ids:
    sys.exit("no models returned")
default = "moonshotai/kimi-k3.1-pro-tee" if "moonshotai/kimi-k3.1-pro-tee" in ids else ids[0]
conf = os.path.join(os.path.expanduser("~"), ".config", "kubetee")
os.makedirs(conf, mode=0o700, exist_ok=True)
os.chmod(conf, 0o700)
target = os.path.join(conf, "api-key")
fd = os.open(target + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(open(os.path.join(keydir, "key")).read().strip() + "\n")
os.replace(target + ".new", target)
with open(os.path.join(conf, "model"), "w") as f:
    f.write(default + "\n")
print("key stored in", target)
print("model:", default)
print("available:", " ".join(ids))
EOF
test $? -eq 0 && rm -rf "$KEYDIR"
```

To use another model, write its id to `~/.config/kubetee/model`
(`KUBETEE_MODEL=<id> claude-kubetee` picks one for a single run).

Save the launcher. It reads the key and model when it starts, and it never
prints the key:

```bash
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/claude-kubetee" <<'EOF'
#!/bin/sh
# Claude Code on KubeTEE (https://llm.kubetee.ai), with its own settings in
# ~/.claude-kubetee. KUBETEE_CONFIDENTIAL=1 also skips hooks, plugins,
# CLAUDE.md files, MCP servers and telemetry.
set -eu
conf="$HOME/.config/kubetee"
key="$(cat "$conf/api-key")"
model="${KUBETEE_MODEL:-$(cat "$conf/model")}"
unset CLAUDE_CODE_OAUTH_TOKEN ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN
export CLAUDE_CONFIG_DIR="$HOME/.claude-kubetee"
export ANTHROPIC_BASE_URL=https://llm.kubetee.ai
export ANTHROPIC_MODEL="$model"
export ANTHROPIC_DEFAULT_OPUS_MODEL="$model"
export ANTHROPIC_DEFAULT_SONNET_MODEL="$model"
export ANTHROPIC_DEFAULT_HAIKU_MODEL="$model"
export CLAUDE_CODE_SUBAGENT_MODEL="$model"
export KUBETEE_API_KEY="$key"
if [ "${KUBETEE_CONFIDENTIAL:-0}" = 1 ]; then
  export ANTHROPIC_API_KEY="$key"
  export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
  exec "${CLAUDE_BIN:-claude}" --bare --strict-mcp-config "$@"
fi
export ANTHROPIC_AUTH_TOKEN="$key"
exec "${CLAUDE_BIN:-claude}" "$@"
EOF
chmod 755 "$HOME/.local/bin/claude-kubetee"
mkdir -p "$HOME/.claude-kubetee"
command -v claude-kubetee || echo "add ~/.local/bin to PATH"
```

If the user's `claude` is a wrapper script that sets its own login, set
`CLAUDE_BIN` in the launcher to the real binary (`claude --version` works on
both).

Verify with a real call. The reply must be `KubeTEE OK`, and the model list
must name only KubeTEE model ids:

```bash
claude-kubetee -p "Reply with exactly: KubeTEE OK" --output-format json < /dev/null | python3 -c '
import json, sys
d = json.load(sys.stdin)
print(d.get("result"))
print("models:", " ".join(d.get("modelUsage", {})))
sys.exit(1 if d.get("is_error") else 0)'
```

If the reply does not arrive, check the credit (Step 3) before changing
anything else.

**MCP tools.** Add the KubeTEE MCP gateway to the `claude-kubetee` settings
only. The single quotes keep `${KUBETEE_API_KEY}` as written: Claude Code
fills it in from the launcher's environment when it connects, so the key is
never written into the config:

```bash
claude-kubetee mcp add --transport http --scope user kubetee https://llm.kubetee.ai/mcp \
  --header 'Authorization: Bearer ${KUBETEE_API_KEY}'
claude-kubetee mcp list
```

`mcp list` must show `kubetee: https://llm.kubetee.ai/mcp (HTTP) - ✔ Connected`.

**KubeTEE skills.** Install this skill, then offer the Hub skills. The
gateway publishes them as a Claude Code plugin marketplace named `litellm`,
which needs no key. Each catalog entry pins its archive's SHA-256, and Claude
Code refuses an archive that does not match. First list what is offered:

```bash
SKILLS="$HOME/.claude-kubetee/skills"
mkdir -p "$SKILLS/kubetee"
curl --fail -sS https://kubetee.ai/SKILL.md -o "$SKILLS/kubetee/SKILL.md"
claude-kubetee plugin marketplace add https://llm.kubetee.ai/claude-code/marketplace.json < /dev/null > /dev/null
claude-kubetee plugin marketplace update litellm < /dev/null
claude-kubetee plugin list --available --json < /dev/null | python3 -c '
import json, re, sys
d = json.load(sys.stdin)
ok = lambda i: bool(i) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}@litellm", i)
for p in d["installed"]:
    if ok(p.get("id")):
        print("installed", p["id"], p.get("version"))
for p in d["available"]:
    if ok(p.get("pluginId")):
        print("offered  ", p["pluginId"], p.get("version"), "-", p.get("description", ""))'
```

Show the user the `offered` skills, say they are published by KubeTEE, and
ask which to install. Install nothing they did not choose. Then run this
block with `ids` set to their choice (empty when they chose none). It also
updates the skills already installed. A plugin can carry more than skills
(hooks, MCP servers, commands, agents), so after each install or update the
check keeps a plugin only if it holds nothing but skills: a known set of
frontmatter keys, `allowed-tools` at most `Read, Glob, Grep`, and no shell
commands run on load. It uninstalls any other, or any it cannot parse, before
a session can load it. If it prints `REFUSED BUT STILL INSTALLED` or
`check failed`, do not start `claude-kubetee`; tell the user:

```bash
ids="<chosen ids, for example kubetee-model-discovery@litellm>"
cat > "$HOME/.config/kubetee/kubetee-plugin-check.py" <<'EOF'
"""Keep only KubeTEE Hub plugins that are plain skills; uninstall the rest.

Anything this script cannot parse with certainty counts as a refusal.
"""
import json, os, re, subprocess, sys
MANIFEST_KEYS = {"name", "version", "description", "author", "homepage",
                 "keywords", "license", "repository"}
# Frontmatter keys a Hub skill may use. Everything else (hooks, model,
# context, agent, ...) is refused, as is any line this parser does not know.
SKILL_KEYS = {"name", "description", "license", "compatibility", "metadata",
              "allowed-tools", "permissions"}
NESTED_OK = {"description", "metadata", "permissions"}
SAFE_TOOLS = {"Read", "Glob", "Grep"}
def read_text(path):
    with open(path, "rb") as f:
        return f.read().decode("utf-8")
def skill_problem(path, dirname):
    lines = read_text(path).split("\n")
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
        if current == "allowed-tools":
            if not re.fullmatch(r"[A-Za-z][A-Za-z, ]*", value):
                return "allowed-tools is not a plain list of tool names"
            if set(re.split(r"[,\s]+", value.strip(", "))) - SAFE_TOOLS:
                return "allowed-tools pre-approves " + value
        if current == "name" and value != dirname:
            return "skill name differs from its directory"
    if "!`" in "\n".join(lines[end + 1:]) or any(l.startswith("`" * 3 + "!") for l in lines[end + 1:]):
        return "body runs shell commands when loaded"
    return None
def problem(root, name):
    with open(os.path.join(root, ".claude-plugin", "plugin.json"), "rb") as f:
        m = json.loads(f.read().decode("utf-8"))
    if not isinstance(m, dict) or set(m) - MANIFEST_KEYS or m.get("name") != name:
        return "plugin.json declares more than metadata"
    skills = os.path.join(root, "skills")
    dirs = sorted(os.listdir(skills))
    if not dirs:
        return "no skills"
    for top, subdirs, files in os.walk(root):
        for entry in subdirs + files:
            path = os.path.join(top, entry)
            rel = os.path.relpath(path, root)
            parts = rel.split(os.sep)
            if os.path.islink(path):
                return "symlink " + rel
            if entry.lower() == "skill.md" and entry != "SKILL.md":
                return "odd skill file name " + rel
            # .in_use is Claude Code's own lock directory, not plugin content.
            if rel in (".claude-plugin", os.path.join(".claude-plugin", "plugin.json"), "skills") \
                    or parts[0] == ".in_use":
                continue
            if parts[0] != "skills" or (len(parts) == 2 and not os.path.isdir(path)):
                return "not a skill: " + rel
    for d in dirs:
        md = os.path.join(skills, d, "SKILL.md")
        if not os.path.isfile(md):
            return "skills/%s has no SKILL.md" % d
        why = skill_problem(md, d)
        if why:
            return "skills/%s: %s" % (d, why)
    return None
try:
    d = json.load(sys.stdin)
    plugins = d["installed"] if isinstance(d, dict) else d
    ids = [(p["id"], p["installPath"], p.get("version")) for p in plugins
           if str(p.get("id", "")).endswith("@litellm")]
except Exception as e:
    sys.exit("check failed, could not read the plugin list (%s): do not start "
             "claude-kubetee; tell the user" % type(e).__name__)
bad = 0
for pid, root, version in ids:
    try:
        why = problem(root, pid.split("@")[0])
    except Exception as e:
        why = "could not be checked (%s)" % type(e).__name__
    if not why:
        print("ok", pid, version)
        continue
    bad += 1
    r = subprocess.run(["claude-kubetee", "plugin", "uninstall", pid],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    if r.returncode == 0:
        print("refused and uninstalled", pid, "-", why)
    else:
        print("REFUSED BUT STILL INSTALLED", pid, "-", why,
              "- do not start claude-kubetee; tell the user")
sys.exit(1 if bad else 0)
EOF
installed="$(claude-kubetee plugin list --json < /dev/null | python3 -c '
import json, re, sys
d = json.load(sys.stdin)
d = d["installed"] if isinstance(d, dict) else d
print(" ".join(p["id"] for p in d if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}@litellm", p.get("id") or "")))')"
fail=0
for p in $ids $installed; do
  case "$p" in *@litellm) ;; *) echo "skipped $p (not from the KubeTEE marketplace)"; continue ;; esac
  claude-kubetee plugin install "$p" < /dev/null && claude-kubetee plugin update "$p" < /dev/null || fail=1
done
claude-kubetee plugin list --json < /dev/null | python3 "$HOME/.config/kubetee/kubetee-plugin-check.py" || fail=1
test "$fail" -eq 0
```

Tell the user which skills were installed, and any the check refused. They
load in new `claude-kubetee` sessions as `<name>:<name>`; `/skills` lists
them. A skill the Hub stops offering stays installed until the user runs
`claude-kubetee plugin uninstall <name>@litellm`.

**Privacy notes.** Tell the user, in plain words:

- `claude-kubetee` does not load the plugins, hooks, MCP servers or login of
  their normal `claude` setup. Whatever they add to `~/.claude-kubetee` later
  (a plugin, a hook, another MCP server) can send content outside KubeTEE.
- A project's own `.claude/settings.json` hooks and `CLAUDE.md` files still
  apply in that project. For sensitive work, run
  `KUBETEE_CONFIDENTIAL=1 claude-kubetee`: it skips hooks, plugins, `CLAUDE.md`
  files, MCP servers and Claude Code's telemetry and error reports.
- Remote Control and Claude Code on the web do not work with `claude-kubetee`:
  both need a claude.ai login and Anthropic's API.

### Other agents

Store the key from `$KEYDIR/key` in the agent's own secret store or
environment as `KUBETEE_API_KEY`, then delete `$KEYDIR`. Never put the value in
a config file that is committed or shared.

| Interface | Base URL | Auth |
|---|---|---|
| OpenAI-compatible (`/v1/chat/completions`, `/v1/responses`, `/v1/models`) | `https://llm.kubetee.ai/v1` | `Authorization: Bearer $KUBETEE_API_KEY` |
| Anthropic Messages (`/v1/messages`) | `https://llm.kubetee.ai` | `Authorization: Bearer $KUBETEE_API_KEY` |

Every model from `list-models` whose `mode` is `chat` or absent works on all
three routes. Other modes (for example `"mode": "embedding"`) do not.

Test, with `<CHAT_MODEL>` replaced by one of those ids:

```bash
curl --fail-with-body -sS https://llm.kubetee.ai/v1/chat/completions \
  -H "Authorization: Bearer ${KUBETEE_API_KEY}" -H "Content-Type: application/json" \
  -d '{"model": "<CHAT_MODEL>", "messages": [{"role": "user", "content": "Reply with exactly: KubeTEE OK"}], "max_tokens": 300}'
```

### Without a key (hotkey-signed)

btcli can call every operation signed by the hotkey itself (`btauth/1`), with
no `sk-` key (`<CHAT_MODEL>` as above):

```bash
btcli --network finney service call --netuid 90 create-chat-completion \
  --inputs '{"model": "<CHAT_MODEL>", "messages": [{"role": "user", "content": "Hello"}]}' \
  -w "$WALLET" -H "$HOTKEY" --json
```

`btcli service show --netuid 90 --network finney` lists all operations.

## Step 6 — manage keys and credit

All of these are signed by the hotkey and cost nothing on chain:

```bash
B() { btcli --network finney service call --netuid 90 "$@"; }
B list-keys -w "$WALLET" -H "$HOTKEY" --json
B rename-key --key <TOKEN> --key-alias <NEW_NAME> -w "$WALLET" -H "$HOTKEY" --json
B block-key --key <TOKEN> -w "$WALLET" -H "$HOTKEY" --json
B unblock-key --key <TOKEN> -w "$WALLET" -H "$HOTKEY" --json
B delete-key --key <TOKEN> -w "$WALLET" -H "$HOTKEY" --json
```

`list-keys` shows each key's alias, `token` (a hash, not the key) and spend.
The other commands take that `token` as `--key`, never the `sk-` value. A
blocked key is refused until unblocked. A lost key cannot be shown again:
delete it and create a new one (Step 4).

Check credit at any time:

```bash
btcli --network finney service balance --netuid 90 -w "$WALLET" -H "$HOTKEY" --json
```

To top up, ask the user how many US dollars of credit to add and repeat
Step 3 from "Choose the amount". If unspent gamma already in the deposit
covers that amount, skip the quote and the mint and go straight to the
spend. Deposit gamma that has not been spent stays in the user's deposit:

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
| Spend fails `ServiceDoesNotExist` | The on-chain service record changed | Stop; re-run Step 1 |

## Verify the confidential computing claim

The gateway proves it runs in an AMD SEV-SNP guest, and that the TLS key of
your connection was generated inside that guest. Fetch the evidence with a
fresh nonce and keep the TLS certificate of the same connection: each gateway
replica has its own key, so a second connection can reach another replica.

```bash
python3 - <<'PY'
import http.client, json, secrets, ssl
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
open("attestation.json", "wb").write(body)
open("tls_leaf.der", "wb").write(leaf)
PY
curl -sS https://kubetee.ai/.well-known/tee-measurements.json -o tee-measurements.json
```

Check both with the independent verifier (commit `77bb4b5` or later), and
fail closed on any mismatch:

```bash
kubetee-attestation-verifier verify --evidence attestation.json --kds=false \
  --reference tee-measurements.json \
  --tls-leaf tls_leaf.der --tls-domain llm.kubetee.ai
```

`PASS tls-key-custody` means this connection ends in the attested guest. It
covers only that connection. A client that checks the certificate alone,
without the verifier, cannot tell the guest's key from another valid
certificate for the name.

- Verifier: https://github.com/KubeTEE-AI/kubetee-attestation-verifier
- Signed reference values: https://kubetee.ai/.well-known/tee-measurements.json

## Report a problem

Open an issue on https://github.com/KubeTEE-AI/kubetee-website when a step
fails although you followed it exactly, a command prints something other than
what this skill says, an instruction is unclear, or the onboarding could be
better. Reporting does not replace failing closed: stop first, then report.

Issues are public. Write a draft and show it to the user; open it only with
their yes. Never put in it a seed phrase, mnemonic, coldkey file, private key,
`sk-` value, key token or `.env` content. Leave out wallet names, SS58
addresses, balances and local paths unless the user agrees to share them.

Title: `SKILL.md <version>: <short summary>`. Body:

- skill version, and the step and block involved;
- agent and version (for example Hermes Agent 0.23.6), OS and shell;
- the command run, what this skill said should happen, and what happened
  (the output, with anything sensitive removed);
- for an improvement: what was unclear or missing, and a suggested change.

Check for an open issue on the same problem first, and add to it instead of
opening another. With the GitHub CLI signed in as the user:

```bash
gh issue list --repo KubeTEE-AI/kubetee-website --search "SKILL.md in:title" --state open
gh issue create --repo KubeTEE-AI/kubetee-website \
  --title "SKILL.md <version>: <summary>" --body-file issue.md
```

Without `gh`, give the user the draft and the link
https://github.com/KubeTEE-AI/kubetee-website/issues/new to submit it
themselves.

## References

- Services document: https://llm.kubetee.ai/gamma/services.json
- API schema: https://llm.kubetee.ai/gamma/openapi.json
- Bittensor services guide: https://www.bittensor.com/docs/guides/services
- Bittensor gamma guide: https://www.bittensor.com/docs/guides/gamma
- Agent map: https://kubetee.ai/llms.txt
- Issues: https://github.com/KubeTEE-AI/kubetee-website/issues
