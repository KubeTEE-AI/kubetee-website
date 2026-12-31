# kubetee-website

The public KubeTEE website — [kubetee.ai](https://kubetee.ai). A simple, high-level front door for the project; depth lives in [kubetee-subnet](https://github.com/KubeTEE-AI/kubetee-subnet).

## Stack

- [Astro](https://astro.build) 7 — static output, with small scripts for the copy buttons, the menus and the dashboard; the `/start` and `/stake` pages (below) have more
- No UI framework, no CSS framework — scoped styles in the components
- Brand assets in `public/brand/` (logos, icons, guidelines)

## Develop

```bash
pnpm install
pnpm dev        # http://localhost:4321
```

## Build

```bash
pnpm build      # static output in dist/
pnpm preview
```

## Deploy

GitHub Actions (`.github/workflows/deploy.yml`) builds on every push to `main` and deploys to GitHub Pages. The custom domain `kubetee.ai` is served from a `CNAME` file written into the build output; DNS is DNS-only (grey cloud) in Cloudflare.

The on-chain Bittensor subnet identity `logo_url` points at `https://kubetee.ai/logo.png` — served from `public/logo.png` (the brand icon PNG).

## `/start`: pay with a wallet, get an API key

A visitor connects a browser wallet, buys gamma credit with TAO in one confirmation and gets an
`sk-` key, with no agent and no `btcli`. The code is in `src/start/`, the tests in `tests/start/`.

The page is **not part of the site** unless `PUBLIC_START_PAGE` is set when it is built:

| Value | Gateway | Chain |
|---|---|---|
| unset | the page does not exist | |
| `staging` | `staging-llm.kubetee.ai` | Bittensor mainnet: **a payment is real** |
| `production` | `llm.kubetee.ai` | Bittensor mainnet |
| `local` | `127.0.0.1:8787` | a local test chain |

`deploy.yml` sets it to `production`. Without it, links to the page lead nowhere.

The gateway answers signed requests from the origin `https://kubetee.ai` only, so a staging or
production build served from anywhere else shows prices but cannot finish.

Rules the code keeps: it never asks for a seed phrase or a private key; the account it makes and the
`sk-` key stay in memory, apart from the encrypted file the visitor saves; nothing is written to
browser storage or logged; every dependency is bundled and pinned; the page's content security
policy allows requests to the Bittensor endpoint and the KubeTEE gateway only. A payment the page lost
sight of is looked up on the chain until it arrives or expires, so nobody is asked to pay twice.

For support: the account file finishes a stopped payment on the page. If the file or its password is
lost before the payment became credit, the gamma still belongs to the wallet that paid: `btcli gamma
withdraw`, signed by that wallet, takes it out of the account's deposit.

```bash
pnpm test                       # types and unit tests, no network

# The same code against a real Bittensor runtime on this machine, without a wallet or real TAO:
docker run --rm -d --name kubetee-localnet -p 127.0.0.1:9944:9944 \
  ghcr.io/raofoundation/subtensor-localnet:v603
START_LOCALNET=1 pnpm test
PUBLIC_START_PAGE=local pnpm build && node tests/start/try.ts   # open the address it prints
```

## `/stake`: stake SN90, pay with staking rewards, unstake

A visitor connects a browser wallet, sees the SN90 staked on each validator and the rewards received in
the last 30 days, and can stake, unstake, or pay for KubeTEE credit with staked SN90. The code is in
`src/stake/`, the tests in `tests/stake/`. Wallet, chain connection, signature check and payment steps
are those of `src/start/`.

`deploy.yml` sets `PUBLIC_STAKE_PAGE` to `production`, so the page is open. One link on `/start` leads to
it. It has `noindex`, and no menu, sitemap, `llms.txt` or `llms-full.txt` names it.

The page is **not part of the site** unless `PUBLIC_STAKE_PAGE` is set when it is built. It takes the
values of `PUBLIC_START_PAGE`, on its own: `staging` and `production` use real TAO and SN90. Without
it the site has no trace of the page, and `/start` has no link to it. A payment needs the
account file that `/start` makes, so `/stake` alone cannot open a new account.

Rules the code keeps, besides those of `/start`:

- No validator is chosen for the visitor, and there is no yearly rate.
- Rewards are read from the state of the chain (what one share of a validator's pool grew by), never
  estimated. On a day when the visitor staked or unstaked, only the smaller stake counts. With several
  transactions on such a day, or when it could not be read, nothing counts. Without an answer the page
  says "not available".
- A payment suggests what is left of the rewards of 30 days after everything that left this validator's
  stake, by payment or unstaking. It is read from the chain on every visit and kept nowhere. The chain
  tells one sum for each day, so when the visitor sent several transactions on a day with a change, the
  rewards until that day count as used. SN90 that comes in on the day of a payment without a transaction of
  its own (from another wallet, through a proxy, or in one batch with the payment) hides that payment, and
  the page says so. When too few days could be read, or the rest is less than the chain takes for a payment,
  no amount is suggested.
- Right before the wallet is asked to pay, the page reads the stake and the account again. When either has
  changed, as by a payment in another tab, it stops.
- Staking and unstaking carry a limit price and are all or nothing. A payment carries the least gamma.
- A payment never suggests all that is staked with a validator.

Old state comes from two places:

- `src/data/sn90-pools.json`: the last block of each of the last 31 UTC days, and the pool of every
  validator after it. `scripts/fetch-sn90-pools.mjs` adds a day each night
  (`.github/workflows/dashboard-data.yml`) and never reads a finished day again. The job fails when the
  newest block of the archive node is older than 6 hours. The file holds no wallet of a staker. It is a part
  of the script of `/stake`, so no other page loads it and a build without the page has no trace of it.
- Bittensor's public archive node, which the page's content security policy allows besides the hosts of
  `/start`. It limits how much old state one visitor may read.

With the file, the figures of the validators are for 7 and 30 whole UTC days up to the last finished one,
without a question to the archive node. For a wallet the page asks that node only for the wallet's own
shares: on one old day when the wallet has sent no transaction since, on four when it has, and on up to
15 when it bought or sold often. These 30 days begin at the end of a UTC day, so they are up to one day
short and never longer. The present always comes from the live node.

The page does not use a file that is not right in every part, is of another chain (genesis, and the hash
of its newest block) or older than 3 days, or that tells another pool or time than the archive node does
on the oldest day. Then it reads all of the past from the archive node: 2 days for the list of validators,
and as many for a wallet as above. Days are counted back from the newest block of the live node, so an archive
node that stands still makes them no longer. A page that stays open reads a wallet's rewards again when they
cover more than 30 days, once an hour at most.

```bash
# On the local chain of /start, with validators, stake and rewards added:
PUBLIC_STAKE_PAGE=local pnpm build && node tests/stake/try.ts   # open the address it prints
```

## Agent bootstrap — maintain `public/llms.txt` as integrations land

`public/llms.txt` is the canonical KubeTEE integration bootstrap. It must let an
agent chosen by the operator reach working inference/MCP configuration and
independently verify TEE evidence without embedded credentials. As supported
models, CLI schemas, MCP tools or Gamma functionality changes, update this file
with actual tested configuration and explicit readiness states—not a planned
feature presented as already enabled, an invented skill URL, or a guessed wallet
command. Keep proposed packages out of the published guide until reviewed.

Validate the configuration examples, client routes and secrets boundary, then
build the site before requesting publication:

```bash
# The TOML checks require Python >= 3.11; use the repo's Python 3.14 path.
uv run --python 3.14 --no-project python \
  -m unittest tests.test_agent_reference tests.test_agent_onboarding -v
pnpm build
# Dist contains public/llms.txt as dist/llms.txt; no runtime endpoint is needed.
```

`public/llms.txt` is the short map. `public/SKILL.md` is the onboarding skill,
described below; a change to it needs its own code, content and security review.
Do not upload secrets to the website or turn the llms.txt guide into an
unattended transaction or deployment instruction. Publishing to GitHub Pages is
a separate approved operation.

## Full reference for agents: `llms-full.txt`

`https://kubetee.ai/llms-full.txt` is built by `src/pages/llms-full.txt.ts` from
`src/data/agent-reference.ts`. Its models, tool services and skills come from
`src/data`, so a change there updates the page. Run every request in it against
the production gateway before you change one, and add a feature only once it is
live in production. No prices or per-model limits: the page links the live lists.

## Documentation for people: `/docs`

One page per service, for a reader who is not a specialist. What a page says
comes from data wherever it can:

- `src/data/docs.ts`: the pages, their menu, and which page explains each route.
- `src/data/api-routes.json`: the routes of the gateway's public schema, written
  by `python3 scripts/sync-api-routes.py` (`--check` only compares).
- `src/data/docs-examples.ts`: every code block. A page shows nothing else.
  `scripts/run-docs-examples.py` runs the same text a reader copies, against the
  production gateway with the key in `KUBETEE_API_KEY`. Requests are charged;
  image and video examples run only when you name them with `--only`.
- `src/data/api-facts.ts`: errors and proof coverage, shared with `llms-full.txt`.
- Models, prices, tool services and skills: `prices.ts` and `services.ts`.

Add a feature only once it is live in production.

`tests/test_docs.py` checks the data. `tests/test_docs_pages.py` checks the built
pages (links, anchors, copy buttons, and that nothing in the data is missing), so
build first:

```bash
pnpm build
python3 -m unittest tests.test_docs tests.test_docs_pages
```

## Onboarding skill: a core and its parts

`public/SKILL.md` is the short core an agent downloads first. The rest of the
procedure is in `public/.well-known/skills/kubetee/parts/*.md` (one file per
agent, the first onboarding, the Hub sync script). The core names each part
section with a `[//]: # (part parts/<file>.md <section>)` line; its Step 0
downloads the parts and checks each SHA-256 against
`public/.well-known/skills/index.json`. After any edit to the core or a part:
bump `version` in the core's frontmatter, add a `CHANGELOG.json` entry, run
`python3 scripts/sync-skill-index.py`, then the tests (they read the core and
parts assembled by `scripts/skill_parts.py`).

The skill is scanned with [NVIDIA SkillSpector](https://github.com/NVIDIA/SkillSpector)
on every change (`.github/workflows/skill-scan.yml`), with the gate the Skills
Hub uses: static analysis only, no active finding, complete analysis, 100 %
coverage. A change that fails it fails the pull request check. The result
is published as `public/.well-known/skills/skillspector.json` (scanner
version, date, every file's SHA-256), and the workflow checks that it matches
the scan. After the sync script, scan and publish the result (Python 3.13,
`pip install --require-hashes --no-deps -r requirements-skill-scan.txt`):

```bash
skillspector scan public/.well-known/skills/kubetee --no-llm \
  --fail-on-findings --fail-on-incomplete --min-coverage 100 \
  --baseline .skillspector-baseline.yaml --format json --output scan.json
python3 scripts/skill-scan-result.py scan.json
```

The skill itself reads that file: its first block, Step 0 and the update
script install a file only when `skillspector.json` is a pass for the
published version and lists the same SHA-256 (fields `version`,
`result.gate` and `files`; keep them). The order is fixed: edit, bump and
sync first, then scan, then publish the result. The result holds the hashes
of the skill files, and no skill file holds a hash of the result, so nothing
is circular; the workflow fails when the three (skill files, index, result)
are not in step. They are deployed together.

Fix a finding in the skill. `.skillspector-baseline.yaml` holds the few
findings accepted after review, each scoped to one rule, file and text, with
its reason: add a rule only for behaviour the skill states openly, never to
make the gate pass, and never by weakening the hash check or a step that asks
the user.

## Brand assets

`public/brand/` contains the official logos and icons (SVG, PNG, PDF, high-res JPG) plus the brand guidelines PDF. Usage do's and don'ts: `public/brand/README.md`.

## Licence

Copyright (c) 2026 KubeTEE AI LTD. This repository is source-available under the [PolyForm Shield License 1.0.0](LICENSE) from 2026-12-19: any purpose is permitted except providing a product that competes with it, as the licence defines. It is not an open-source licence. The KubeTEE name and logo are not licensed.
