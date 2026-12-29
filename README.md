# kubetee-website

The public KubeTEE website — [kubetee.ai](https://kubetee.ai). A simple, high-level front door for the project; depth lives in [kubetee-subnet](https://github.com/KubeTEE-AI/kubetee-subnet).

## Stack

- [Astro](https://astro.build) 7 — static output, with small scripts for the copy buttons, the menus and the dashboard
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

Add a feature only once it is live in production. `src/pages/docs/evidence-reference.astro`
marks where the next ones go.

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
