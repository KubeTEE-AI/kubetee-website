# kubetee-website

The public KubeTEE website — [kubetee.ai](https://kubetee.ai). A simple, high-level front door for the project; depth lives in [kubetee-subnet](https://github.com/KubeTEE-AI/kubetee-subnet).

## Stack

- [Astro](https://astro.build) 5 — static output, zero client-side JavaScript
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
  -m unittest discover -s tests -p test_llms_integration.py -v
pnpm build
# Dist contains public/llms.txt as dist/llms.txt; no runtime endpoint is needed.
```

The guide is not a `SKILL.md`; ordinary Hermes/OpenCode/Kimi integration uses
its provider/MCP configuration. A separately published skill requires its own
code/content/security review and verification. Do not upload secrets to the
website or turn the llms.txt guide into an unattended transaction or deployment
instruction. Publishing to GitHub Pages is a separate approved operation.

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

## Brand assets

`public/brand/` contains the official logos and icons (SVG, PNG, PDF, high-res JPG) plus the brand guidelines PDF. Usage do's and don'ts: `public/brand/README.md`.
