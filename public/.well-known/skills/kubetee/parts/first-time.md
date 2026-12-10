# KubeTEE onboarding: first onboarding (the form, wallet and credit)

Part of the KubeTEE onboarding skill, version 2.0.3 (https://kubetee.ai/SKILL.md).
Do not start here. Start at `SKILL.md`: its Step 0 downloaded this file and
checked its SHA-256, and its **Rules for the agent following this skill**
apply to every block below. A section named here that is not in this file is
in `SKILL.md` (Steps 0, 1, 4 and 5, **Agent key (all agents)**, **Model
choices (all agents)**, **Other agents**, Errors) or in another part:
`parts/first-time.md` (the form, the three pauses, Steps 2 and 3),
`parts/hub-skills.md` (the Hub sync script), `parts/coding-clis.md` (what the
four coding CLIs share) and one file per agent.

## The form and the three pauses

[//]: # (begin form)
### Before the form

Run this read-only block after Step 1. It prints which agents are installed,
how plain `claude` signs in, which launchers in `~/.local/bin` exist and
whether this skill wrote them, what this skill set up before, the Hermes
profiles, and the local wallets with their subnet 90 (SN90) stake (public
chain data; nothing is signed). It changes nothing and prints no secret:

```bash
python3 - <<'EOF'
import json, os, shutil, subprocess
home = os.path.expanduser("~")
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
for name, cmd in (("Hermes Agent", "hermes"), ("Claude Code", "claude"), ("Codex", "codex"),
                  ("OpenCode", "opencode"), ("Kimi Code", "kimi")):
    print("%s: %s" % (name, shutil.which(cmd) or "not installed"))
node = run(["node", "-v"], 60).strip() if shutil.which("node") else ""
print("Node.js:", node or "not installed", "| npm:", "yes" if shutil.which("npm") else "no",
      "(installing a missing coding CLI needs npm and Node.js 22.19 or newer for Kimi Code, 22 for Claude Code, "
      "18 for Codex and OpenCode)")
if shutil.which("hermes"):
    profiles = [l.strip() for l in run(["hermes", "profile", "list"], 60).splitlines() if l.strip()]
    print("Hermes profiles:", " | ".join(profiles) or "unreadable")
if shutil.which("claude"):
    status = load(run(["claude", "auth", "status", "--json"], 60))
    how = status.get("authMethod", "unknown") if isinstance(status, dict) else "unknown"
    print("claude signs in with:", how)
    if how in ("claude.ai", "oauth_token"):
        print("claude uses a Claude subscription: offer only Strict claude-kubetee for Claude Code "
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

Send the user ONE message (or one form, such as a `clarify` call) with every
item below that applies, in this order. Say the plain sentence before each
question, and offer only the agents the block above found installed. Never
pick an answer yourself; in an unattended test, the answers passed to the
blocks are simulated answers, not defaults of this skill.

1. **Wallet.** *KubeTEE bills a Bittensor hotkey, and the agent signs for it
   without prompts, so use a small wallet kept for this.* Ask: **"Create a new
   dedicated wallet without a password, or use an existing wallet (which
   one)? For an existing wallet: which hotkey, or a new hotkey in it?"**
   A new wallet needs no name from the user and no second question: Step 2
   picks a free name, creates it and shows its address and how to fund it.
2. **Credit.** *Credit is in US dollars (1 gamma = 1 USD), bought once now and
   shared by every agent's key.* Ask: **"How much credit, in USD (at least
   0.1)? Say 0 to add none if this hotkey already has credit."**
3. **Payment** (only if Before the form printed `SN90 stake` for that
   wallet). *You can pay with free TAO, or by burning some of your SN90 alpha
   stake, valued like a TAO purchase (the stake is destroyed, not moved; a
   small TAO network fee still applies).* Ask: **"Pay with TAO, or with SN90
   alpha stake on validator `<validator hotkey>`?"**
4. **Daily spend cap** (a new deposit only). *A cap makes spends above that
   amount in one day fail; most users set none.* Ask: **"Daily spend cap:
   none, or how many USD per day (at least 0.1)?"**
5. **Agents**, one line per installed agent. *KubeTEE creates a new,
   separate KubeTEE agent under the Strict Confidential Computing (TEE)
   policy: it uses only KubeTEE, `-tee` models and KubeTEE's tools. You can
   also add KubeTEE to the agent you already use (its old settings are kept
   once as `.before-kubetee`), but the Strict policy is not applied there:
   its other providers, plugins, telemetry, memory and tools stay as they are
   and can send content outside KubeTEE.* Ask for each:
   - Hermes Agent: **"A new profile `kubetee-tee` only, `kubetee-tee` and
     your profile `<default, or the profile you name>`, or Skip?"**
   - Claude Code, when plain `claude` has no login or an API key: **"A new
     command `claude-kubetee` only, `claude-kubetee` and your plain `claude`
     (it stops using any Anthropic login), or Skip?"** When Before the form
     printed `claude uses a Claude subscription`, offer only: **"A new
     command `claude-kubetee` (plain `claude` keeps your subscription), or
     Skip?"**
   - Codex: **"A new command `codex-kubetee` only, `codex-kubetee` and your
     plain `codex` (on macOS one line is added to your shell startup files),
     or Skip?"**
   - OpenCode: **"A new command `opencode-kubetee` only, `opencode-kubetee`
     and your plain `opencode` (KubeTEE becomes its default model), or
     Skip?"**
   - Kimi Code: **"A new command `kimi-kubetee` only, `kimi-kubetee` and your
     plain `kimi` (its config files hold the key, mode 600), or Skip?"**
   - Claude Code, Codex, OpenCode and Kimi Code that Before the form printed
     as `not installed`: *this skill can install them with npm, only with
     their KubeTEE agent (Strict); the plain command it installs is left
     unconfigured.* Ask once: **"Install `<missing CLIs>` with their KubeTEE
     agents (`<their -kubetee commands>`): all, which ones, or none?"** If
     Node.js or npm is missing or older than that CLI needs (Before the form
     prints both), say so in the question: the user installs Node.js first
     (https://nodejs.org or their package manager), or skips that CLI.
   - For each launcher Before the form printed as `not written by this
     skill`: **"`~/.local/bin/<name>` is yours: keep it once as
     `<name>.before-kubetee` and replace it, or skip that agent?"**
   Never offer the agent the user already uses on its own: it comes only
   with the new KubeTEE agent.
6. **Model and effort.** *One model and one effort level for every agent you
   chose; Claude Code and OpenCode use the same model for their quick
   background calls unless you name another. The KubeTEE agents take only
   models whose id ends in `-tee`; an agent you already use may also take
   KubeTEE models without that suffix, when the list has any.* Show the chat models **Model choices (all
   agents)** printed, then ask: **"Which model for all your agents? Choose one
   id from this live list. Effort for
   all agents: low, medium, high or max? Do you want a different fast/small
   model, or a different model for one agent?"**
7. **Key cap.** *Each agent gets its own `sk-` key; a cap stops a key once it
   has spent that much.* Ask once for all keys: **"Cap per key: no cap, $100,
   or another amount?"**
8. **Daily update.** *A daily job (no model, no credit) installs new versions
   of this skill and the KubeTEE Hub skills, and says when a change needs the
   agent.* Ask: **"Daily update job: yes or no?"** With Hermes it is a Hermes
   job; without Hermes, a user crontab (Linux) or launchd agent (macOS).

The answers set the variables of the blocks: `WALLET`, `HOTKEY` (wallet),
`USD` (credit), `PAY` (`tao`, `alpha` or `deposit`) and `ORIGIN` (the
validator, for alpha), `DAILY_CAP` (empty for none), `SETUPS` and `PROFILE`
(agents: `<agent>:strict` for each new KubeTEE agent, plus `<agent>:default`
when the user also chose the agent they already use; a CLI to install gets
`<agent>:strict` only), `MODEL`,
`EFFORT` and `FAST` (model and effort; `FAST` empty means the same model), `CAP`
(empty for no cap, `100`, or the amount) and the daily job.

A re-run (Step 0 or a top-up) asks only what changes: the stored model,
effort and fast/small choices are shown with keep or change, and a top-up
asks only the credit question and Pause 2.

### Pause 2: the money confirmation

**Preview the purchase** (Step 3) prints one summary of both transactions:
the total cost (TAO plus the network fee, or the alpha burned plus the fee),
the credit (`preview.gamma` USD, at least `preview.minimum_gamma`) and the
daily cap. Ask exactly: **"Pay `<cost>` for about `<gamma>` USD of KubeTEE
credit: mint, then spend exactly what the mint returns. Yes?"** One explicit
yes for that exact purchase covers both transactions: then run the mint and
the spend of exactly `data.minted.gamma`, without asking again. If the coldkey
is short of TAO, send the **Fund the wallet** message (Step 2) with the
address and the amount, and wait before asking. Anything other than a clear yes: stop and report the state.

### Pause 3: exceptions and the report

Ask only about what needs a decision, in one message:

- **Anything that could not be done safely**: a file this skill did not write
  where it would write, a check that failed, a `.env.bak-<date>` key copy
  left by a Hermes update (ask before deleting it).

Then the report, per agent: what was set up (command, model, effort, key
name and cap, MCP tools, Hub skills, daily job), its **Undo** line, and where
the wallet's recovery phrases are (the files, never their content). For each
agent the user already used (Default), add this notice: **"On your
`<agent>`, the Strict Confidential Computing (TEE) policy is not applied: its
other providers, plugins, telemetry, memory and tools stay as they are and can
send content outside KubeTEE. Use `<KubeTEE agent>` for work that needs the
Strict policy."** For a default Hermes profile, list the privacy check's
`FINDING` lines under it as information, without asking; apply a fix only
when the user asks for it later. Tell
every user: commands an agent runs can reach the network, so read each one
before allowing it; every KubeTEE MCP tool sends its query to the service it
is named after, outside the model's confidential path (web search and pages,
public X and social posts, Hugging Face, Bittensor data), so keep
confidential content out of tool queries; anything
added later (a plugin, an MCP server, a provider) can send content outside
KubeTEE. For Strict Hermes, add: the main profile's logins stay readable by
`kubetee-tee` under its rule (`hermes auth logout <provider>` in the default
profile removes one from every profile).

[//]: # (end form)

## Wallet and credit (Step 2 and Step 3)

[//]: # (begin wallet-credit)
## Step 2 — wallet

No question here: use the wallet answer of the form (Pause 1). Set `WALLET`
to the chosen name and keep `HOTKEY=default` unless the user named another
hotkey.

### Create a new wallet

```bash
WALLET=kubetee-agent
HOTKEY=default
n=2
while test -e ~/.bittensor/wallets/"$WALLET"; do WALLET=kubetee-agent-$n; n=$((n + 1)); done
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
0.1. Never ask the user for a TAO or alpha amount: the blocks work it out.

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
# Before the mint the deposit cannot cover the spend yet: that one violation is expected.
other = [v for v in spend.get("violations") or [] if not (mint and str(v).startswith("the deposit can spend"))]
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

After the one yes, mint with the command that matches `PAY`, with `--yes`
instead of `--dry-run`. `PAY=tao`:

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
same command with `--yes` instead of `--dry-run` (no TAO fee) without asking
again. If `SPEND` is less than `USD`, say so in the report.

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
