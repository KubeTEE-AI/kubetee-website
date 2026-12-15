# KubeTEE onboarding: first onboarding (the form, wallet and credit)

Part of the KubeTEE onboarding skill, version 2.2.14 (https://kubetee.ai/SKILL.md).
Do not start here. Start at `SKILL.md`: its Step 0 downloaded this file and
checked its SHA-256, and its **Rules for the agent following this skill**
apply to every block below. A section named here that is not in this file is
in `SKILL.md` (Steps 0, 1, 4 and 5, **Agent key (all agents)**, **Model
choices (all agents)**, **Other agents**, Errors) or in another part:
`parts/first-time.md` (the form, the three pauses, Steps 2 and 3),
`parts/hub-skills.md` (the Hub sync script, the key choice), `parts/coding-clis.md` (what the
four coding CLIs share) and one file per agent.

## The form and the three pauses

[//]: # (begin form)
### Before the form

Run this read-only block after Step 1. It prints which agents are installed,
how plain `claude` signs in, which launchers in `~/.local/bin` exist and
whether this skill wrote them, what this skill set up before, the Hermes
profiles, and the local wallets with their subnet 90 (SN90) stake (public
chain data; nothing is signed). It writes no file and prints no secret. An
agent that was never started on this computer creates its home the first
time one of its commands runs, so the block looks for the program and for its
home first, and asks an agent for its profiles or its login only when that
home already exists:

```bash
python3 - "${HERMES_HOME:-$HOME/.hermes}" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}" <<'EOF'
import json, os, shutil, subprocess, sys
home = os.path.expanduser("~")
hermes_home, claude_home = sys.argv[1:3]
def run(args, timeout=120):
    try:
        return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
def load(text):
    try:
        return json.loads(text or "null")
    except ValueError:
        return None
AGENTS = (("Hermes Agent", "hermes", "profile kubetee-tee"), ("Claude Code", "claude", "claude-kubetee"),
          ("Codex", "codex", "codex-kubetee"), ("OpenCode", "opencode", "opencode-kubetee"),
          ("Kimi Code", "kimi", "kimi-kubetee"))
for name, cmd, _ in AGENTS:
    print("%s: %s" % (name, shutil.which(cmd) or "not installed"))
# The answers of the Agents card (form item 3): ask every line, never fewer.
for name, cmd, made in AGENTS:
    if shutil.which(cmd):
        print("AGENT OPTION: %s: create its KubeTEE agent (%s)" % (name, made))
    elif cmd == "hermes":
        print("AGENT OPTION: %s: install it with its official installer and create its KubeTEE agent (%s)"
              % (name, made))
    else:
        print("AGENT OPTION: %s: install it with npm and create its KubeTEE agent (%s)" % (name, made))
node = run(["node", "-v"], 60).strip() if shutil.which("node") else ""
print("Node.js:", node or "not installed", "| npm:", "yes" if shutil.which("npm") else "no",
      "(installing a missing coding CLI needs npm and Node.js 22.19 or newer for Kimi Code, 22 for Claude Code, "
      "18 for Codex and OpenCode)")
if shutil.which("hermes") and not os.path.isdir(hermes_home):
    print("Hermes profiles: none yet (Hermes has no home on this computer; not started, so that none is created)")
elif shutil.which("hermes"):
    profiles = [l.rstrip() for l in run(["hermes", "profile", "list"], 60).splitlines() if l.strip()]
    print("Hermes profiles:" + ("" if profiles else " unreadable"))
    for line in profiles:
        print("  " + line)
if shutil.which("claude") and not (os.path.isdir(claude_home) or os.path.exists(os.path.join(home, ".claude.json"))):
    print("claude signs in with: none (Claude Code has no settings on this computer; not started, so that none are created)")
elif shutil.which("claude"):
    status = load(run(["claude", "auth", "status", "--json"], 60))
    how = status.get("authMethod", "unknown") if isinstance(status, dict) else "unknown"
    print("claude signs in with:", how)
    if how in ("claude.ai", "oauth_token"):
        print("claude uses a Claude subscription: offer only Confidential claude-kubetee for Claude Code "
              "(Default would take plain claude off the subscription)")
for launcher in ("claude-kubetee", "codex-kubetee", "opencode-kubetee", "kimi-kubetee"):
    p = os.path.join(home, ".local", "bin", launcher)
    if os.path.lexists(p):
        text = open(p, errors="replace").read(600) if os.path.isfile(p) else ""
        mark = next((l for l in text.splitlines() if "kubetee-launcher" in l), "")
        print("%s: %s" % (launcher, mark.lstrip("# ") or
              "exists, not written by this skill: ask in the form whether to keep it once as "
              "%s.before-kubetee and replace it" % launcher))
try:
    with open(os.path.join(home, ".config", "kubetee", "installed.json")) as f:
        record = json.load(f)
except (OSError, ValueError):
    record = {}
for cli, modes in sorted(record.items() if isinstance(record, dict) else []):
    for mode, e in sorted(modes.items() if isinstance(modes, dict) else []):
        if isinstance(e, dict):
            print("set up by this skill: %s %s, version %s, policy %s" % (cli, mode, e.get("version"), e.get("policy")))
wallets = load(run(["btcli", "wallet", "list", "--json"], 60))
wallets = wallets.get("coldkeys") if isinstance(wallets, dict) else None
for w in wallets if isinstance(wallets, list) else []:
    if isinstance(w, dict):
        hotkeys = [h.get("name") for h in w.get("hotkeys") or [] if isinstance(h, dict)]
        print("wallet %s: hotkeys %s" % (w.get("coldkey"), " ".join(str(h) for h in hotkeys) or "none"))
if not wallets:
    print("wallets: none found")
stake = load(run(["btcli", "stake", "list", "--all", "--network", "finney", "--json"], 180))
rows = [r for r in stake if isinstance(r, dict)] if isinstance(stake, list) else []
for r in rows:
    if r.get("netuid") == 90 and (r.get("available_amount") or 0) > 0:
        print("SN90 stake: wallet %s, validator %s: %s alpha available (about tau %s)" % (
            r.get("wallet"), r.get("hotkey"), r.get("available_amount"), r.get("value_tao")))
if not any(r.get("netuid") == 90 for r in rows):
    print("SN90 stake: none (offer only TAO)")
if any(r.get("netuid") != 90 for r in rows):
    print("stake on other subnets: it cannot pay KubeTEE (it would mint gamma on that subnet)")
EOF
```

Then run **Model choices (all agents)** with `SETUPS` and `MODEL` empty: it
reads the public model list (no key, no credit) and prints the chat models
the form offers.

### Pause 1: the form

Ask every item below that applies, in this order, as question cards with
answers the user can select (Hermes: `clarify`; Claude Code:
`AskUserQuestion`; an agent with no cards: ONE message with numbered
choices). Ask one question at a time, and wait for its answer before the
next: never put two questions in one card or one message. Wherever this form or a block gives a list, the list is the set of
answers: never turn it into an open question. Say the plain sentence before
each question, and offer exactly the agents the block above printed as `AGENT OPTION:` lines.
Never pick an answer yourself; in an unattended test, the answers passed to the
blocks are simulated answers, not defaults of this skill.

0. **New or experienced.** *Your answer decides how much I explain.*
   Always the first card. Ask: **"Are you new to
   Bittensor, or do you already have a wallet with TAO?"** Offer: **I'm
   new**; **I have a wallet**.
   - **I'm new:** tell the user this, in these words, then skip the Wallet
     card and use a new dedicated wallet:
     *"Four words you will see. **Wallet:** a pair of keys kept on this
     computer; I create one used only for KubeTEE, and you keep its recovery
     phrase. **TAO:** the coin of the Bittensor network; you buy it in the
     TAO.com app or on an exchange and send it to your wallet's address.
     **Alpha:** each Bittensor subnet has its own token, called alpha;
     KubeTEE is subnet 90 (SN90). You do not need alpha: it is only another
     way to pay if you already hold some. **Gamma:** prepaid credit for one
     service. Your wallet turns TAO into gamma for KubeTEE, and 1 gamma is 1
     US dollar of use. You confirm the exact amount before anything is
     paid, and a purchase cannot be undone."*
   - **I have a wallet:** no explanation; go on with the Wallet card.
1. **Wallet.** *KubeTEE bills a Bittensor hotkey, and the agent signs for it
   without prompts, so use a small wallet kept for this.* Ask: **"Create a new
   dedicated wallet without a password, or use an existing wallet (which
   one)? For an existing wallet: which hotkey, or a new hotkey in it?"**
   Offer: **New dedicated wallet**, or each existing wallet by name. A new
   wallet needs no name from the user and no second question: on that
   answer run **Create a new wallet** and **Show the addresses** (Step 2)
   right away, tell the user in one line the wallet's name and its
   `coldkey_ss58` address, and go on with the form. The funding message
   comes after the credit question, when the amount is known.
2. **Credit.** *KubeTEE is prepaid: you buy credit in US dollars now, and
   every agent's key spends from it as it uses models and tools. Nothing is
   paid until you confirm the exact purchase later.* Ask: **"How much KubeTEE
   credit do you want to buy now?"** Offer: **$5**, **$10**, **$25**,
   **another amount** (at least 0.1), and, only when this hotkey already has
   credit, **none for now**. Do not call it a transfer: the user sends TAO
   (or SN90 alpha) to their own wallet, and the wallet buys the credit.
3. **Agents.** *Each agent you choose gets a new, separate KubeTEE agent
   under the Confidential profile (Confidential Computing, TEE): it uses only
   KubeTEE, `-tee` models and KubeTEE's tools. The agent you already use is
   not changed.* Ask: **"Which KubeTEE agents do you want?"** Offer one
   selectable answer per agent, several can be chosen:
   - each installed agent, as **Create**: Hermes Agent (profile
     `kubetee-tee`), Claude Code (`claude-kubetee`), Codex
     (`codex-kubetee`), OpenCode (`opencode-kubetee`), Kimi Code
     (`kimi-kubetee`);
   - each of Claude Code, Codex, OpenCode and Kimi Code that Before the form
     printed as `not installed`, as **Install and create**: this skill
     installs the CLI with npm, only with its KubeTEE agent; the plain
     command it installs is left unconfigured. If Node.js or npm is missing
     or older than that CLI needs (Before the form prints both), say so in
     the answer's text: the user installs Node.js first (https://nodejs.org
     or their package manager), or leaves that CLI out;
   - Hermes Agent, when Before the form printed it as `not installed`, as
     **Install and create**: this skill runs Nous Research's official
     installer (macOS, Linux and WSL2; the latest stable release) and
     creates only the `kubetee-tee` profile. Hermes's own default profile is
     left without a model or login.
   The answers are exactly the `AGENT OPTION:` lines that Before the form
   printed, one answer per line: never fewer, and never only the agent you
   are running in. Count the lines first: if your question card takes one
   answer only, or fewer answers than there are `AGENT OPTION:` lines (five
   agents do not fit a card of four), ask one yes/no card per `AGENT
   OPTION:` line instead, in the printed order, and never drop a line to
   make the rest fit. Always ask, even with one
   agent installed. Do not go on to Step 2 until the user has answered for
   every line. Every agent runs
   the model of the next card. If Kimi Code is among the answers, run
   **Recommended model (Kimi Code)** (`parts/kimi-code.md`) before the next
   card and follow that part: it recommends a model for Kimi Code.
4. **Model.** *One model for every agent you chose.* Show the lines of
   `model options` that **Model choices (all agents)** printed and ask:
   **"Which model for your KubeTEE agents?"** The answers the user selects
   are the model ids themselves: one answer per line that ends in `-tee`,
   named by its exact id, with its context size and its price in USD per 1M
   tokens (in / out) exactly as printed. Never put the list in the question's
   text and ask the user to type or name one. If your card takes fewer
   answers than there are lines, go through the lines in the printed order
   over more than one card: the last answer of a card is **More models**,
   which opens the next card (this counts as the same question). Never ask
   for a model as an open question, and never leave the prices out.

**Asked only when it applies** (one extra card each, never otherwise):

- **Payment**, only if Before the form printed `SN90 stake` for the chosen
  wallet: **"Pay with TAO, or by burning SN90 alpha stake on validator
  `<validator hotkey>`?"** (the stake is destroyed, not moved; a small TAO
  network fee still applies). Without SN90 stake the payment is TAO.
- **Keys**, only when the user chose two or more agents; ask it right after
  the Agents card. *Each agent needs a KubeTEE API key. With a separate key
  for each agent, you can see what each agent spent, and block or delete one
  agent's key without stopping the others. One key for all your agents is
  simpler to manage, but spend and any cap are then counted for all of them
  together, and blocking or deleting the key stops them all.* Ask: **"A
  separate key for each agent, or one key for all your agents?"** Offer, in
  this order: **A separate key for each agent**; **One key for all my
  agents**. Never pick for the user and name no default. The answer sets
  `KEYS` (`separate` or `shared`); with one agent, ask nothing and use
  `KEYS=separate`.
- **Hermes profiles**, only when Hermes Agent was chosen. *The new
  `kubetee-tee` profile works under the Confidential profile. KubeTEE (its
  models, MCP tools and skills) can also be added to the Hermes profiles you
  already have; the Confidential profile is not applied there: their other
  providers, plugins, memory and tools stay as they are and can send content
  outside KubeTEE.* Ask: **"Set up KubeTEE in the new `kubetee-tee` profile
  only, or in all your Hermes profiles, `default` included?"** Offer:
  **`kubetee-tee` only**; **`kubetee-tee` and all my profiles**; and, when
  `hermes profile list` shows more than one, **`kubetee-tee` and the
  profiles I pick**. For each existing profile chosen, run the Hermes parts
  once more with `MODE=default` and `PROFILE` set to it, MCP tools included.
- **A file of the user's in the way**, for each launcher Before the form
  printed as `not written by this skill`: **"`~/.local/bin/<name>` is yours:
  keep it once as `<name>.before-kubetee` and replace it, or skip that
  agent?"**

**Defaults, not asked.** Use these, and show them to the user once, in the
after the model question (and in the same message as **Fund the wallet** when that
message must be sent), ending with *"Tell me if you want any of
these changed."* Change one only when the user says so:

| Setting | Default | Variable |
|---|---|---|
| Daily spend cap on the deposit | none | `DAILY_CAP` empty |
| Cap per `sk-` key | none (the prepaid credit is the limit) | `CAP` empty |
| Effort | `medium`; if a block says the model does not support it, ask | `EFFORT=medium` |
| Fast/small model | the same model | `FAST` empty |
| Daily update job (no model, no credit) | on | |
| The coding CLI the user already uses (plain `claude`, `codex`, `opencode`, `kimi`) | left as it is | `<agent>:strict` only (`strict` is the stored name of the Confidential profile) |

On request only (the user asks, or says "change"): adding KubeTEE to the
coding CLI they already use (`<agent>:default`; its old settings are kept once as
`.before-kubetee`, and the Confidential profile is not applied there: its other
providers, plugins, telemetry, memory and tools stay as they are and can
send content outside KubeTEE; for Claude Code with a Claude subscription
only the new command is offered), a
different model or effort for one agent, a cap, or no daily update job. Never
offer the agent the user already uses on its own: it comes only with the new
KubeTEE agent.

Say this once when you offer the daily update job: the job keeps this skill
and the Hub skills current. The model list each agent stores is a snapshot
from its last setup: it is refreshed when the setup is run again, so a model
the gateway removed disappears then, not with the daily job.

The answers set the variables of the blocks: `WALLET`, `HOTKEY` (wallet),
`USD` (credit), `PAY` (`tao`, `alpha` or `deposit`) and `ORIGIN` (the
validator, for alpha), `DAILY_CAP` (empty for none), `SETUPS` and `PROFILE`
(agents: `<agent>:strict` for each new KubeTEE agent, plus `<agent>:default`
when the user also chose the agent they already use; a CLI to install gets
`<agent>:strict` only), `MODEL`,
`EFFORT` and `FAST` (model and effort; `FAST` empty means the same model), `CAP`
(empty for no cap, `100`, or the amount; with `KEYS=shared` it is one cap
for all the agents), `KEYS` (**Key choice (all agents)**, Step 4) and the
daily job.

A re-run (Step 0 or a top-up) asks only what changes: the stored model,
effort and fast/small choices are shown with keep or change, and a top-up
asks only the credit question and Pause 2. The key choice is not asked again:
an existing setup keeps the keys it has. Show the stored choice (**Key choice
(all agents)** with `KEYS` empty), and ask keep or change only when the user
asks to change it.

### Pause 2: the money confirmation

**Preview the purchase** (Step 3) prints one summary of both transactions:
the total cost (TAO plus the network fee, or the alpha burned plus the fee),
the credit (`preview.gamma` USD, at least `preview.minimum_gamma`) and the
daily cap. Ask exactly: **"Pay `<cost>` for about `<gamma>` USD of KubeTEE
credit: mint, then spend exactly what the mint returns. Yes?"** One explicit
yes for that exact purchase covers both transactions: then run the mint and
the spend of exactly `data.minted.gamma`; that yes is the only one needed. If the coldkey
is short of TAO, send the **Fund the wallet** message (Step 2) with the
address and the amount, and wait before asking. Anything other than a clear yes: stop and report the state.

### Pause 3: exceptions and the report

Ask only about what needs a decision, in one message:

- **Anything that could not be done safely**: a file this skill did not write
  where it would write, a check that failed, a `.env.bak-<date>` key copy
  left by a Hermes update (ask before deleting it).

Then the report. First what **After setup** (Step 4) printed: the `HUB
SKILL:` lines, said as "what you can do now", and the attestation result
(`VERDICT PASS`, or **not verified** with the reason). Then per agent: what was set up (command, model, effort, key
name and cap, MCP tools, Hub skills, daily job), its **Undo** line, and where
the wallet's recovery phrases are (the files, never their content). For each
agent the user already used (Default), add this notice: **"On your
`<agent>`, the Confidential profile (Confidential Computing, TEE) is not applied: its
other providers, plugins, telemetry, memory and tools stay as they are and can
send content outside KubeTEE. Use `<KubeTEE agent>` for work that needs the
Confidential profile."** For a default Hermes profile, list the privacy check's
`FINDING` lines under it as information, not as questions; apply a fix only
when the user asks for it later. Tell
every user: commands an agent runs can reach the network, so read each one
before allowing it; every KubeTEE MCP tool sends its query to the service it
is named after, outside the model's confidential path, so keep
confidential content out of tool queries; anything
added later (a plugin, an MCP server, a provider) can send content outside
KubeTEE. For Confidential Hermes, add: the main profile's logins stay readable by
`kubetee-tee` under its rule (`hermes auth logout <provider>` in the default
profile removes one from every profile).

[//]: # (end form)

## Wallet and credit (Step 2 and Step 3)

[//]: # (begin wallet-credit)
## Step 2 — wallet

No question here: use the wallet answer of the form (Pause 1). Set `WALLET`
to the chosen name and keep `HOTKEY=default` unless the user named another
hotkey. btcli looks for wallets in `~/.bittensor/wallets`. A wallet kept in
another folder works too: set `BT_WALLET_PATH` to that folder (`export
BT_WALLET_PATH=<folder>`) in the shell that runs the blocks, and every btcli
command of this skill uses it.

### Create a new wallet

```bash
WALLET=kubetee-agent
HOTKEY=default
n=2
while test -e "${BT_WALLET_PATH:-$HOME/.bittensor/wallets}/$WALLET"; do WALLET=kubetee-agent-$n; n=$((n + 1)); done
btcli wallet create -w "$WALLET" -H "$HOTKEY" --no-password --json > /dev/null && echo "created wallet $WALLET"
```

The user chose a new wallet in the form, so do not ask again when
`kubetee-agent` is taken: the block takes the next free name
(`kubetee-agent-2`, ...) and never touches an existing wallet. Use the name
it prints as `WALLET` from here on.

The output (seed phrases) goes to `/dev/null`. Tell the user, without opening
the files, to back up the recovery phrases in
`~/.bittensor/wallets/<WALLET>/coldkey` and `.../hotkeys/<HOTKEY>`
(`secretPhrase`) offline. `--no-password` leaves the coldkey unencrypted so
you can sign without prompts, which is why the wallet must be dedicated and
small; for a password, the user creates the wallet and runs the two Step 3
transactions (the mint and the spend) themselves.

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
if test -e "${BT_WALLET_PATH:-$HOME/.bittensor/wallets}/$WALLET/hotkeys/$HOTKEY"; then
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

### Fund the wallet

A new wallet is empty. Right after creating it, and whenever **Preview the
purchase** stops with `FUND:`, give the user ONE message with the
`coldkey_ss58` address, the amount of TAO to send when the preview has
printed it, and these ways to fund it. Then wait for the user to say it is
done; only the user moves funds.

- **Send TAO** to that address from a wallet or an exchange account they
  already have.
- **Send SN90 alpha** they already hold to that address (a stake transfer
  from their wallet, or "send" in a wallet app that supports alpha). The
  credit is then paid by burning that alpha; a small amount of TAO is still
  needed at the same address for the network fee. When it has arrived, run
  the stake check of **Before the form** again and ask the Payment question.
- **No TAO yet:** buy some and withdraw it to that address. The TAO.com app
  (https://www.tao.com) sells TAO by card in the countries it serves and can
  send it to any address. TAO is also listed on exchanges such as Binance,
  Coinbase, Kraken, KuCoin, OKX, Gate, Bitget and Bitvavo: buy it there and
  withdraw to the address on the **Bittensor** network. Availability depends
  on the user's country; this skill recommends none of them and never signs
  in to one.

Never ask for the address of a wallet the user did not name, and never offer
to buy for the user.

## Step 3 — credit

No questions here: the amount (`USD`), the payment (`PAY`, `ORIGIN`) and the
daily cap (`DAILY_CAP`) come from the form. **Preview the purchase** below is
Pause 2, the one money question. 1 gamma buys 1 USD of credit; the minimum is
0.1. The user is not asked for a TAO or alpha amount: the blocks work it out.

### Credit already on the hotkey

If the hotkey was used with KubeTEE before, read its credit:

```bash
btcli --network finney service balance --netuid 90 -w "$WALLET" -H "$HOTKEY" --json
```

If the user asked for no new credit (`USD` 0) and `remaining_usd` is above
zero, skip to **Model choices (all agents)** (with `CATALOG=hotkey`). If they asked for credit and the
deposit already holds unspent gamma that covers it (`gamma show` in Step 5),
set `PAY=deposit`: Pause 2 then names only the spend.

### Quote the price

`btcli gamma mint` takes TAO, so price the USD amount with dry-runs. They
sign nothing and work before the wallet is funded. For `PAY=tao`:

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

For `PAY=alpha`, set `ORIGIN` to the validator hotkey that holds the stake
(from Before the form). `btcli gamma mint-with-stake` burns that much of the
stake and values it like a TAO mint. Only SN90 stake works: stake on another
subnet would mint gamma on that subnet, which KubeTEE cannot spend.

```bash
ORIGIN=
ALPHA=$(python3 - "$WALLET" "$HOTKEY" "$USD" "$ORIGIN" <<'EOF'
import json, math, subprocess, sys
wallet, hotkey, usd, origin = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
if usd < 0.1:
    sys.exit("the minimum is 0.1 USD")
if not origin:
    sys.exit("set ORIGIN to the validator hotkey that holds the SN90 stake (see Before the form)")
def quote(alpha):
    out = subprocess.run(
        ["btcli", "--network", "finney", "gamma", "mint-with-stake", "--netuid", "90",
         "--hotkey", f"{wallet}/{hotkey}", "--origin-hotkey", origin, "--amount-alpha", f"{alpha:.9f}",
         "--rate-tolerance", "0.05", "-w", wallet, "--dry-run", "--json"],
        stdout=subprocess.PIPE, text=True).stdout
    try:
        plan = json.loads(out)
    except ValueError:
        sys.exit("the stake quote failed: see the btcli error above")
    if plan.get("error") or plan.get("violations") or plan.get("warnings"):
        sys.exit("cannot pay with this stake: %s" % str(plan.get("error") or plan.get("violations")
                                                        or plan.get("warnings"))[:300])
    return float(plan["preview"]["gamma"])
alpha = usd / (quote(0.1) / 0.1)
for _ in range(4):
    gamma = quote(alpha)
    if gamma >= usd:
        break
    alpha *= usd / gamma * 1.001
else:
    sys.exit("could not quote enough gamma for %s USD" % usd)
print(f"{math.ceil(alpha * 1e9) / 1e9:.9f}")
EOF
) && echo "$ALPHA alpha of SN90 stake buys about $USD USD of credit"
```

The blocks below use `$TAO` or `$ALPHA`: if your shell does not keep
variables, set the printed amount again in each of them.

### Preview the purchase

This is Pause 2. Set `PAY` (`tao`, `alpha` or `deposit`) and `DAILY_CAP`
(empty for none; it applies only to a new deposit). The block previews the
mint and the spend together, checks the coldkey's free TAO, saves the current
credit so the new credit can be confirmed later, and prints one summary. It
signs nothing:

```bash
PAY=
DAILY_CAP=
KEYDIR="$HOME/.config/kubetee-onboarding"
python3 - "$WALLET" "$HOTKEY" "$PAY" "${TAO:-}" "${ALPHA:-}" "${ORIGIN:-}" "$DAILY_CAP" "$SERVICE" "${USD:-}" "$KEYDIR" <<'EOF'
import json, os, subprocess, sys
from decimal import Decimal, InvalidOperation
wallet, hotkey, pay, tao, alpha, origin, cap, service, usd, d = sys.argv[1:11]
def btcli(*args):
    out = subprocess.run(["btcli", "--network", "finney", *args, "--json"], stdout=subprocess.PIPE,
                         text=True, timeout=180).stdout
    try:
        return json.loads(out)
    except ValueError:
        sys.exit("btcli %s failed: see the btcli error above" % args[0])
def dry(*args):
    plan = btcli("gamma", *args, "--dry-run")
    if not isinstance(plan, dict) or plan.get("error"):
        sys.exit("the %s preview failed: %s" % (args[0], str(plan.get("error") if isinstance(plan, dict) else plan)[:300]))
    return plan
if cap:
    try:
        ok = Decimal(cap) >= Decimal("0.1")
    except InvalidOperation:
        ok = False
    if not ok:
        sys.exit("DAILY_CAP must be empty (no cap) or at least 0.1")
mint, fee, cost = None, Decimal(0), Decimal(0)
if pay == "tao":
    if not tao:
        sys.exit("set TAO from Quote the price")
    mint = ["mint", "--netuid", "90", "--hotkey", f"{wallet}/{hotkey}", "--amount-tao", tao,
            "--rate-tolerance", "0.05", "-w", wallet]
elif pay == "alpha":
    if not (alpha and origin):
        sys.exit("set ALPHA and ORIGIN from Quote the price")
    mint = ["mint-with-stake", "--netuid", "90", "--hotkey", f"{wallet}/{hotkey}", "--origin-hotkey", origin,
            "--amount-alpha", alpha, "--rate-tolerance", "0.05", "-w", wallet]
elif pay != "deposit":
    sys.exit("set PAY to tao, alpha or deposit")
if mint:
    plan = dry(*mint)
    new = (plan.get("preview") or {}).get("deposit_balance_gamma") is None
    if cap and new:
        mint += ["--daily-spend-cap-gamma", cap]
        plan = dry(*mint)
    elif cap:
        print("NOTE: the deposit exists, so its daily cap stays as it is (Step 5 changes it)")
        cap = ""
    if plan.get("violations") or plan.get("warnings") or not plan.get("ok"):
        sys.exit("the mint preview is not clean: %s" % str(plan.get("violations") or plan.get("warnings"))[:300])
    p = plan["preview"]
    gamma, least = Decimal(p["gamma"]), Decimal(p["minimum_gamma"])
    fee, cost = Decimal(str(plan.get("fee_tao") or 0)), Decimal(str(plan.get("spend_tao") or 0))
    coldkey, target = plan["signer_address"], plan["args"]["hotkey_ss58"]
else:
    try:
        gamma = least = Decimal(usd)
    except InvalidOperation:
        sys.exit("set USD to the credit the user asked for")
    coldkey, target = None, None
spend = dry("spend", "--netuid", "90", "--service-hotkey", service, "--proxy-for", "self",
            "--amount-gamma", str(gamma), "-w", wallet, "-H", hotkey)
if spend.get("args", {}).get("service_hotkey_ss58") != service or (target and spend.get("signer_address") != target):
    sys.exit("the spend preview names another service or hotkey: stop")
# Before the mint the deposit cannot cover the spend yet: that one violation is expected. A new
# hotkey has no deposit at all until the mint creates it: btcli says so in exactly these words.
expected = ("the deposit can spend", "there is no gamma deposit at %s on this subnet" % target)
other = [v for v in spend.get("violations") or []
         if not (mint and (str(v).startswith(expected[0]) or str(v) == expected[1]))]
if other:
    sys.exit("the spend preview is not clean: %s" % str(other)[:300])
if coldkey:
    bal = btcli("wallet", "balance", wallet)
    free = Decimal(str(bal.get("free_tao") or 0)) if isinstance(bal, dict) else Decimal(0)
    if free < cost + fee:
        sys.exit("FUND: the coldkey has τ%s free and needs τ%s: ask the user to send at least τ%s to %s, "
                 "then run this block again" % (free, cost + fee, cost + fee - free, coldkey))
b = btcli("service", "balance", "--netuid", "90", "-w", wallet, "-H", hotkey)
if not isinstance(b, dict) or "credited_usd" not in b:
    sys.exit("service balance failed: see the btcli error above")
os.makedirs(d, mode=0o700, exist_ok=True)
os.chmod(d, 0o700)
path = os.path.join(d, "credit-before.json")
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump({"hotkey": b["hotkey"], "credited_usd": b["credited_usd"]}, f)
if pay == "tao":
    print("PAY: τ%s for the mint + network fee τ%s = τ%s in total" % (cost, fee, cost + fee))
elif pay == "alpha":
    print("PAY: burn %s alpha of SN90 stake on %s + network fee τ%s" % (alpha, origin, fee))
else:
    print("PAY: nothing new; spend %s gamma already in the deposit" % gamma)
print("CREDIT: about %s USD (at least %s), spent at KubeTEE right after the mint" % (gamma, least))
print("DAILY CAP:", (cap + " gamma") if cap else "none")
print("MINT:", "btcli --network finney gamma " + " ".join(mint) if mint else "none")
print("funds: ok; credit before the spend saved to", path)
EOF
```

It must end with `funds: ok`. A `FUND:` line: send the **Fund the wallet** message (Step 2); it gives the user the address and
the amount, wait until the TAO has arrived, and run the block again. Then
ask the Pause 2 question with the `PAY` and `CREDIT` lines. If `MINT` shows
`--daily-spend-cap-gamma`, add the same option to the mint below.

### Mint and spend

After the one yes, mint with the command that matches `PAY`. Each command
below is written as a preview (`--dry-run`), so that a copy never pays: run it
with `--yes` in place of `--dry-run`. `PAY=tao`:

```bash
btcli --network finney gamma mint --netuid 90 --hotkey "$WALLET/$HOTKEY" \
  --amount-tao "$TAO" --rate-tolerance 0.05 -w "$WALLET" --dry-run --json
```

`PAY=alpha`:

```bash
btcli --network finney gamma mint-with-stake --netuid 90 --hotkey "$WALLET/$HOTKEY" \
  --origin-hotkey "$ORIGIN" --amount-alpha "$ALPHA" --rate-tolerance 0.05 -w "$WALLET" --dry-run --json
```

Set `SPEND` to exactly the gamma this mint returned (`data.minted.gamma` in
the mint's `--yes` output); with `PAY=deposit`, to the USD amount the user
asked for. Spending turns deposit gamma into KubeTEE credit:

```bash
SPEND=<GAMMA>
btcli --network finney gamma spend --netuid 90 --service-hotkey "$SERVICE" \
  --proxy-for self --amount-gamma "$SPEND" -w "$WALLET" -H "$HOTKEY" --dry-run --json
```

Check that `signer_address` is the user's `hotkey_ss58`,
`args.service_hotkey_ss58` is
`5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE` and `violations` is empty.
The yes of Pause 2 covered spending exactly what the mint returned: run the
same command with `--yes` instead of `--dry-run` (no TAO fee); that yes already
covers it. If `SPEND` is less than `USD`, say so in the report.

### Confirm the credit

KubeTEE credits a spend once it is finalized, normally within a minute. Set
`SPENT` to `$SPEND`, the gamma you spent. The block polls every 15 seconds for
up to 3 minutes until `credited_usd` has grown by `SPENT`:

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
    sys.exit("no saved credit from before the spend: run Preview the purchase first")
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
error, stop and tell the user. Do not spend again. Then run **Model choices
(all agents)** again with `CATALOG=hotkey` and the chosen `MODEL`.

[//]: # (end wallet-credit)
