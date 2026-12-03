---
name: kubetee
description: "Use when onboarding an agent to KubeTEE: wallet, gamma credit, sk- keys, Hermes setup."
version: 1.0.0
author: KubeTEE AI
license: MIT
metadata:
  canonical_url: https://kubetee.ai/SKILL.md
  netuid: 90
  service_hotkey: 5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE
  services_document: https://llm.kubetee.ai/gamma/services.json
  api_base_url: https://llm.kubetee.ai/v1
  tested_with: btcli 11.3.8, Hermes Agent 0.23.6
---

# KubeTEE onboarding

KubeTEE runs AI inference inside hardware trusted execution environments
(AMD SEV-SNP gateway, Intel TDX + NVIDIA confidential GPUs) on Bittensor
subnet 90. You pay with **gamma**: the wallet owner turns TAO into gamma, then
spends gamma at the KubeTEE service, and that hotkey gets the same amount of
USD credit (1 gamma = 1 USD). There is no account, email or card.

This skill takes an agent from nothing to a working setup:

1. check the tools and the on-chain service;
2. create or assign a dedicated Bittensor wallet;
3. deposit gamma and confirm the credit;
4. create an `sk-` key for the agent;
5. configure Hermes (or another agent) to use KubeTEE;
6. manage keys and top up later.

## Rules for the agent following this skill

- **Ask before every money step.** Minting and spending are irreversible
  chain transactions. Show the dry-run preview, get the user's explicit yes
  for that exact amount, then execute. Never pick an amount yourself.
- **Never reveal secrets.** Never print, paste, log or upload a seed phrase,
  mnemonic, coldkey file, private key or `sk-` value. Commands below send
  those to files with mode 600, never to your output.
- **Use a dedicated wallet** with a small balance. Never use `--overwrite`.
  Never touch a wallet the user did not name for this purpose.
- **Fail closed.** If a check below does not match exactly, stop and tell the
  user. Do not work around it.
- Run each block on its own and check its exit code before continuing. If
  your shell does not keep variables between commands, set `WALLET`,
  `HOTKEY`, `SERVICE`, `KEYDIR` and `P` again at the top of each block.

Fixed values used below:

```bash
NETUID=90
SERVICE=5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE
```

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

### Show the addresses (public, safe to print)

```bash
btcli wallet show -w "$WALLET" -H "$HOTKEY" --offline --json
```

`coldkey_ss58` receives TAO. `hotkey_ss58` is the KubeTEE account: its
credit, its `sk-` keys and its signed requests all belong to it.

## Step 3 — deposit gamma

### Fund the coldkey

The coldkey pays for the mint in TAO plus a small fee (about τ0.0008). Check
the balance; if it is too low, give the user the `coldkey_ss58` address and
wait until they have sent TAO.

```bash
btcli wallet balance "$WALLET" --network finney --json
```

### Mint gamma

Ask the user how much TAO to convert. Preview first. For a **new** deposit,
the user may also choose a daily spend cap in gamma:

```bash
btcli --network finney gamma mint --netuid 90 --hotkey "$WALLET/$HOTKEY" \
  --amount-tao <TAO> --rate-tolerance 0.05 --daily-spend-cap-gamma <CAP> \
  -w "$WALLET" --dry-run --json
```

For a deposit that **already exists** (`gamma show` in Step 6 returns it),
leave the cap out; a mint naming a different cap fails:

```bash
btcli --network finney gamma mint --netuid 90 --hotkey "$WALLET/$HOTKEY" \
  --amount-tao <TAO> --rate-tolerance 0.05 -w "$WALLET" --dry-run --json
```

Read `preview.gamma` (expected gamma = USD), `preview.minimum_gamma`,
`fee_tao` and `violations` (must be empty). Show them to the user. Only after
the user confirms, run the same command with `--yes` instead of `--dry-run`.

### Spend gamma at KubeTEE

Spending turns deposit gamma into KubeTEE credit for the hotkey. The minimum
is 0.1 gamma. Record the credit before spending, so the new credit can be
confirmed afterwards (a hotkey that has never spent shows zeros):

```bash
btcli --network finney service balance --netuid 90 -w "$WALLET" -H "$HOTKEY" --json
```

Ask the user how much to spend, then preview:

```bash
btcli --network finney gamma spend --netuid 90 --service-hotkey "$SERVICE" \
  --proxy-for self --amount-gamma <GAMMA> -w "$WALLET" -H "$HOTKEY" --dry-run --json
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
and an optional per-key USD cap (`--max-budget`).

The key is returned once. This block writes it straight to a private
directory and prints only the key name:

```bash
KEYDIR="$HOME/.config/kubetee-onboarding"
mkdir -p "$HOME/.config" && mkdir -m 700 -p "$KEYDIR"
umask 077
btcli --network finney service call --netuid 90 generate-key \
  --key-alias <KEY_NAME> -w "$WALLET" -H "$HOTKEY" --json > "$KEYDIR/out.json"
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
test "$rc" -eq 0
```

The key now sits in `$KEYDIR/key`. Step 5 moves it into the agent's secret
store and deletes the directory.

## Step 5 — configure the agent

### Hermes Agent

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
P="-p $PROFILE"
```

Default profile instead:

```bash
P=""
```

Add the provider with every model the hotkey can use, read from
`list-models`, and make `moonshotai/kimi-k3.1-pro` the default (pick another
id from the list if the user prefers). Model ids must be used exactly as
listed; short names are refused:

```bash
btcli --network finney service call --netuid 90 list-models -w "$WALLET" -H "$HOTKEY" --json > "$KEYDIR/models.json"
python3 - "$KEYDIR/models.json" > "$KEYDIR/provider.json" <<'EOF'
import json, sys
ids = [m["id"] for m in json.load(open(sys.argv[1]))["body"]["data"]]
if not ids:
    sys.exit("no models returned")
default = "moonshotai/kimi-k3.1-pro" if "moonshotai/kimi-k3.1-pro" in ids else ids[0]
print(json.dumps({"name": "KubeTEE", "api": "https://llm.kubetee.ai/v1",
                  "key_env": "KUBETEE_API_KEY", "transport": "chat_completions",
                  "default_model": default, "discover_models": False, "models": ids}))
EOF
hermes $P config set providers.kubetee "$(cat "$KEYDIR/provider.json")"
hermes $P config set model.provider custom:kubetee
hermes $P config set model.base_url https://llm.kubetee.ai/v1
hermes $P config set model.default "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["default_model"])' "$KEYDIR/provider.json")"
hermes $P config set model.api_mode chat_completions
```

For a KubeTEE-only profile, also remove fallbacks and borrowed logins:

```bash
hermes $P config set fallback_providers '[]'
hermes $P config set auth.adopt_external_logins false
```

Move the key into the profile's `.env` without printing it, replacing any old
`KUBETEE_API_KEY` line:

```bash
ENV_FILE="$(hermes $P config env-path)"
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
hermes $P status
hermes $P chat -q "Reply with exactly: KubeTEE OK"
```

`status` must show `Provider: custom:kubetee` and list `KubeTEE` under
`Providers`. If the reply does not arrive, check the credit (Step 3) before
changing anything else.

`Providers` may also list logins this profile shares with the default
profile (for example Nous Portal, Anthropic or xAI): a new profile can still
read the default profile's OAuth logins. Tell the user the profile is
provider-restricted, not sealed, and show them `hermes $P auth list`.

### Other agents

Store the key from `$KEYDIR/key` in the agent's own secret store or
environment as `KUBETEE_API_KEY`, then delete `$KEYDIR`. Never put the value in
a config file that is committed or shared.

| Interface | Base URL | Auth |
|---|---|---|
| OpenAI-compatible (`/v1/chat/completions`, `/v1/models`) | `https://llm.kubetee.ai/v1` | `Authorization: Bearer $KUBETEE_API_KEY` |
| Anthropic Messages (`/v1/messages`) | `https://llm.kubetee.ai` | `Authorization: Bearer $KUBETEE_API_KEY` |

The Anthropic route currently works for the `moonshotai/*` models; use the
OpenAI route for the others.

Test:

```bash
curl --fail-with-body -sS https://llm.kubetee.ai/v1/chat/completions \
  -H "Authorization: Bearer ${KUBETEE_API_KEY}" -H "Content-Type: application/json" \
  -d '{"model": "z-ai/glm-5.3-flash", "messages": [{"role": "user", "content": "Reply with exactly: KubeTEE OK"}], "max_tokens": 300}'
```

### Without a key (hotkey-signed)

btcli can call every operation signed by the hotkey itself (`btauth/1`), with
no `sk-` key:

```bash
btcli --network finney service call --netuid 90 create-chat-completion \
  --inputs '{"model": "z-ai/glm-5.3-flash", "messages": [{"role": "user", "content": "Hello"}]}' \
  -w "$WALLET" -H "$HOTKEY" --json
```

`btcli service show --netuid 90 --network finney` lists all operations.

## Step 6 — manage keys and credit

All of these are signed by the hotkey and cost nothing on chain:

```bash
B="btcli --network finney service call --netuid 90"
$B list-keys -w "$WALLET" -H "$HOTKEY" --json
$B rename-key --key <TOKEN> --key-alias <NEW_NAME> -w "$WALLET" -H "$HOTKEY" --json
$B block-key --key <TOKEN> -w "$WALLET" -H "$HOTKEY" --json
$B unblock-key --key <TOKEN> -w "$WALLET" -H "$HOTKEY" --json
$B delete-key --key <TOKEN> -w "$WALLET" -H "$HOTKEY" --json
```

`list-keys` shows each key's alias, `token` (a hash, not the key) and spend.
The other commands take that `token` as `--key`, never the `sk-` value. A
blocked key is refused until unblocked. A lost key cannot be shown again:
delete it and create a new one (Step 4).

Check credit at any time:

```bash
btcli --network finney service balance --netuid 90 -w "$WALLET" -H "$HOTKEY" --json
```

Top up by repeating the mint (if the deposit is empty) and the spend in
Step 3, with the user's approval of each amount. Deposit gamma that has not
been spent stays in the user's deposit:

```bash
btcli --network finney gamma show --netuid 90 --hotkey "$WALLET/$HOTKEY" --json
btcli --network finney gamma set-cap --help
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

The gateway proves it runs in an AMD SEV-SNP guest. Fetch evidence with a
fresh nonce and check it with the independent verifier, failing closed on any
mismatch:

```bash
curl -sS --get https://llm.kubetee.ai/v1/attestation \
  --data-urlencode "nonce=$(openssl rand -hex 32)" -o attestation.json
```

- Verifier: https://github.com/KubeTEE-AI/kubetee-attestation-verifier
- Signed reference values: https://kubetee.ai/.well-known/tee-measurements.json

## References

- Services document: https://llm.kubetee.ai/gamma/services.json
- API schema: https://llm.kubetee.ai/gamma/openapi.json
- Bittensor services guide: https://www.bittensor.com/docs/guides/services
- Bittensor gamma guide: https://www.bittensor.com/docs/guides/gamma
- Agent map: https://kubetee.ai/llms.txt
