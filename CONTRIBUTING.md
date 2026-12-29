# Contributing

Thank you for helping with [kubetee.ai](https://kubetee.ai). Changes come in as pull requests from a fork.

## Set up

You need [Node.js](https://nodejs.org) 24 and [pnpm](https://pnpm.io) 10.

1. Fork this repository and clone your fork.
2. Create a branch from `main`:

   ```bash
   git switch -c design/my-change
   ```

3. Install the dependencies and start the site at <http://localhost:4321>:

   ```bash
   pnpm install
   pnpm dev
   ```

## Where things are

| Path | Content |
|---|---|
| `src/pages/` | The pages |
| `src/components/`, `src/layouts/` | Shared parts and page layouts, with their styles |
| `src/data/` | The text and data the pages show |
| `public/brand/` | Logos, icons and the brand guidelines |

## Open a pull request

1. Build the site, then check the documentation pages (Python 3.11 or later):

   ```bash
   pnpm build
   python3 -m unittest tests.test_docs tests.test_docs_pages
   ```

2. Push your branch to your fork and open a pull request to `main`. Say what changes, and add screenshots (desktop and phone) for a visual change.
3. Leave **Allow edits by maintainers** on.

The `test` and `build` checks must pass. On a first contribution they start after a maintainer approves the run. A maintainer reviews every pull request, and a new push after an approval needs a new review. A merge into `main` publishes the site.

If a test fails because your design moves or renames something, say so in the pull request instead of changing the test.

Release records are committed to `main` automatically, often several times a day. You only need to update your branch when GitHub reports a conflict.

## Protected paths

The site also serves signed release records and the setup instructions that agents follow. These paths need a review by the owner, listed in [`.github/CODEOWNERS`](.github/CODEOWNERS):

- `public/.well-known/`, `public/SKILL.md`, `public/llms.txt`, `public/CNAME`
- `src/pages/llms-full.txt.ts`, `src/data/agent-reference.ts`
- `entries/`, `measurements-entries/`, `captures/`
- `scripts/`, `tests/`, `.github/`
- the files at the root, such as `package.json`, `pnpm-lock.yaml` and `astro.config.mjs`

A design change should not touch them. If it needs a new dependency, open an issue or ask in the pull request first.

## Before you push

- Everything here is public, including the history. Never commit a key, a token, a seed phrase or an `.env` file.
- Add only images, fonts and text that you have the right to publish.
- Keep external scripts, trackers and remote fonts out of the pages.
