# KubeTEE onboarding skill: changelog

Generated from CHANGELOG.json by scripts/sync-skill-index.py. Newest first.

## 2.2.18 (2026-12-30)

claude-kubetee and kimi-kubetee now start their program by its name (claude, kimi), so that the scan of this skill, now SkillSpector 2.14.0, can read what starts. It is the same file as before, with the same arguments and environment. On Linux these two launchers now need bash.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.17 (2026-12-28)

The verifier of the confidential computing check is pinned to a newer commit. It has its own Cargo.lock, checks AMD's list of withdrawn certificates (the check fails when AMD cannot be reached) and compares the start-up file in the evidence with the signed report.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.16 (2026-12-28)

Corrections: model ids given with --model, or with /model in Claude Code, are not checked, so use only -tee ids there; OpenCode 2 is not supported yet; Claude Code installs on Node.js 18 or newer; Codex 0.180.0 prints three more warnings; error 429 on a paused model means wait and try once more.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.15 (2026-12-19)

The skill is now licensed under the PolyForm Shield License 1.0.0 and ends with its Required Notice. No step changed; the coding CLI launchers are written again only to carry the new version.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.14 (2026-12-14)

A fresh Hermes setup now runs Model list, so its first Step 0 refresh has the script and is not a silent no-op. The form does not ask about profiles twice and shows defaults without a funding message. Briefly empty catalogs get up to three documented retries.

- Run again for hermes: Model list (Hermes).
- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.13 (2026-12-14)

First credit on a new hotkey: the purchase preview no longer stops on btcli's 'there is no gamma deposit' line, which every hotkey has before its first mint. The agents question offers every AGENT OPTION line, and the mint text says the commands are written as previews.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.12 (2026-12-14)

The skill now also checks the published NVIDIA SkillSpector scan result: the downloaded skill file and each part must be the files that were scanned, and the result must be a pass for this version. A download that fails the check is not installed; an update keeps the installed copy and says why.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.11 (2026-12-14)

The skill is now scanned with NVIDIA SkillSpector on every change. Wording and a few shell lines were made plainer for the scan: temporary files are removed in their own step, the OpenCode launcher no longer uses eval, and the skills CLI commands name a version. What each part does is unchanged.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.10 (2026-12-12)

A first setup of Kimi Code now recommends a model for it: Kimi Code is built for the Kimi models, so the newest Kimi pro model of the live list is offered first. The user can choose another. An existing setup keeps its model; an update does not ask and changes nothing.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.9 (2026-12-12)

Existing setups now get models published after their setup. Hermes and claude-kubetee ask the gateway for the model list (a few listed entries are not chat models). Saved lists are refreshed as fallback, and for OpenCode and Kimi Code by the key and model part. Model and effort are kept.

- Run again for hermes: Model list (Hermes).
- Run again for claude-code: Key, model and effort (coding CLIs); claude-kubetee launcher (Claude Code); Default claude (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: Key, model and effort (coding CLIs); opencode-kubetee launcher (OpenCode); Default opencode (OpenCode).
- Run again for kimi-code: Key, model and effort (coding CLIs); kimi-kubetee launcher (Kimi Code); Default kimi (Kimi Code).

## 2.2.8 (2026-12-12)

Kimi Code can now call the KubeTEE MCP tools: the model gets every tool with each request, because tools loaded on demand did not reach it through the gateway. Requests are larger (about 33,000 more input tokens). The check now fails when the tools are listed but not given to the model.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: Default kimi (Kimi Code); kimi-kubetee launcher (Kimi Code); Check and record (Kimi Code).

## 2.2.7 (2026-12-12)

Kimi Code now waits for the KubeTEE tool list before a session starts, at most 90 seconds (it was 2): startup_wait_ms is set in the kimi-kubetee config, and in your own Kimi Code config only when you set none. Where the list is fast, the start is not slower.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: Default kimi (Kimi Code); kimi-kubetee launcher (Kimi Code); Check and record (Kimi Code).

## 2.2.6 (2026-12-11)

Kimi Code check: when Kimi Code has not listed the KubeTEE tools by the end of the short check call, the check asks once more and waits up to 90 seconds for them, instead of failing. It then says whether the tools were listed (and how slowly), failed with Kimi Code's reason, or did not finish.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code); Check and record (Kimi Code).

## 2.2.5 (2026-12-11)

With two or more agents, the setup asks: a key for each agent, or one key for all (simpler, but spend and cap count for all together). Coding CLIs are installed at their latest release; an older installed CLI or rustup stable Rust is updated only on your yes. Existing setups keep their keys.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.4 (2026-12-11)

The agent says in one sentence what a command does before asking to run it. The form asks one question at a time, and asks about every agent, one card each, when a card cannot hold them all (Kimi Code was left out). No setup changes.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.3 (2026-12-11)

The sentence to give an agent is now: Use https://kubetee.ai/SKILL.md and follow it. The model question offers each model as an answer to select, never as a list inside the question. No setup changes.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.2 (2026-12-11)

The sentence to give an agent is now: Install https://kubetee.ai/SKILL.md and follow it. The skill's first lines say more plainly that a copy from a web tool is shortened and must not be followed. No setup changes.

- Run again for claude-code: claude-kubetee launcher (Claude Code).
- Run again for codex: codex-kubetee launcher (Codex).
- Run again for opencode: opencode-kubetee launcher (OpenCode).
- Run again for kimi-code: kimi-kubetee launcher (Kimi Code).

## 2.2.1 (2026-12-11)

Codex: the KubeTEE tools are listed in exec and interactively; in exec a tool call is refused because approval cannot be asked there, so use the interactive codex-kubetee. Its check now tests what the model sees. Hermes: your own lines around the rule pass the privacy check. Small fixes.

- Run again for hermes: Confidential settings (Hermes, strict only); KubeTEE Hub skills: the sync script; KubeTEE skills (Hermes); Privacy check (Hermes).
- Run again for claude-code: KubeTEE Hub skills: the sync script; claude-kubetee launcher (Claude Code); KubeTEE instructions (coding CLIs); Check and record (Claude Code).
- Run again for codex: KubeTEE Hub skills: the sync script; codex-kubetee launcher (Codex); KubeTEE instructions (coding CLIs); Check and record (Codex).
- Run again for opencode: KubeTEE Hub skills: the sync script; opencode-kubetee launcher (OpenCode); KubeTEE instructions (coding CLIs); Check and record (OpenCode).
- Run again for kimi-code: KubeTEE Hub skills: the sync script; kimi-kubetee launcher (Kimi Code); KubeTEE instructions (coding CLIs); Check and record (Kimi Code).

## 2.2.0 (2026-12-11)

Each KubeTEE agent gets written instructions: its model and where its tools, skills and models are listed. No model, tool or skill name is copied. Key names carry a computer hash and the date. Fixed: Codex exec gets the MCP tools, a missing CLI, the cargo check, prices after credit.

- Run again for hermes: Confidential settings (Hermes, strict only); KubeTEE Hub skills: the sync script; KubeTEE skills (Hermes).
- Run again for claude-code: KubeTEE Hub skills: the sync script; KubeTEE instructions (coding CLIs); Check and record (Claude Code).
- Run again for codex: KubeTEE Hub skills: the sync script; codex-kubetee launcher (Codex); KubeTEE instructions (coding CLIs); Check and record (Codex).
- Run again for opencode: KubeTEE Hub skills: the sync script; opencode-kubetee launcher (OpenCode); KubeTEE instructions (coding CLIs); Check and record (OpenCode).
- Run again for kimi-code: KubeTEE Hub skills: the sync script; kimi-kubetee launcher (Kimi Code); KubeTEE instructions (coding CLIs); Check and record (Kimi Code).

## 2.1.0 (2026-12-11)

First card asks new or experienced; a new user gets wallet, TAO, alpha and gamma explained in plain words. Every onboarding now ends with After setup: the Skills Hub skills listed as what you can do now, and the attestation check always run. No setup part changed.

## 2.0.8 (2026-12-11)

The agents card offers to install Hermes Agent when it is missing: the official installer runs without questions, and only the kubetee-tee profile is created. No setup part changed.

## 2.0.7 (2026-12-11)

The agents card can no longer be skipped: Before the form prints one AGENT OPTION line per agent (create, or install and create), and the agent must ask every line, as one card or as one yes/no card per line. No setup part changed.

## 2.0.6 (2026-12-11)

Hermes: a card asks whether to set up KubeTEE in the new kubetee-tee profile only or in all profiles, default included. The record block prints NOT DONE with the parts a profile still needs, so MCP tools cannot be skipped unnoticed. No setup part changed.

## 2.0.5 (2026-12-11)

The Strict policy is now called the Confidential profile (the stored value stays strict). The agents card also offers to install Codex, OpenCode, Kimi Code or Claude Code when missing, each with its KubeTEE agent. No setup part changed.

## 2.0.4 (2026-12-10)

The first-time form is at most four question cards with selectable answers: wallet (a new one is created at once), credit ($5, $10, $25 or another amount), agents, and model with context size and price per 1M tokens. Everything else is a stated default. No setup part changed.

## 2.0.3 (2026-12-10)

A new wallet is created without a second question: Step 2 picks a free name when kubetee-agent is taken. New Fund the wallet message: the address, and how to send TAO or SN90 alpha or where TAO can be bought. No setup part changed.

## 2.0.2 (2026-12-10)

Ask, then run it yourself: the agent asks with its question card, shows the exact command and runs it on a yes, instead of handing the user a command. Step 0 installs an OpenSSL python3 this way when python3 has no TLS 1.3. No setup part changed.

## 2.0.1 (2026-12-10)

Step 0 now checks python3 for TLS 1.3 before anything else and says how to fix it (a Mac's own /usr/bin/python3 has none). The parts download and Quick check name the same fix when they stop. No setup part changed.

## 2.0.0 (2026-12-10)

The skill is now a short core (SKILL.md) plus part files: one per agent, the first onboarding (form, wallet, credit) and the Hub sync script. Step 0 downloads the parts and checks each SHA-256 against the index. No setup part changed. Quick check no longer picks a model: it lists them and stops.

## 1.7.0 (2026-12-10)

Start here: a table by what the user already has, and a Quick check block (models, one completion, MCP tool list, one tool call) with its expected output. Other agents: the MCP endpoint and where each server sends a query. Errors: real replies for an old model id, /mcp and Hub downloads.

## 1.6.0 (2026-12-10)

Every chosen agent gets a new KubeTEE agent under the Strict TEE policy (-tee models only). Adding KubeTEE to the user's existing agent is optional, never alone, with a notice that the Strict policy is not applied there. Missing coding CLIs can be installed with their KubeTEE agent.

## 1.5.2 (2026-12-10)

Coding CLIs: the saved record script now records the version of the skill copy the CLI actually has, so a later check no longer writes back an older version after an update.

- Run again for claude-code: KubeTEE skills (coding CLIs).
- Run again for codex: KubeTEE skills (coding CLIs).
- Run again for opencode: KubeTEE skills (coding CLIs).
- Run again for kimi-code: KubeTEE skills (coding CLIs).

## 1.5.1 (2026-12-10)

Issues and suggestions: technical issues (onboarding or the KubeTEE service) and constructive suggestions go to the kubetee-website repo as labelled GitHub issues, with the user's yes and no secrets. The MCP server and skill proposal section is removed.

## 1.5.0 (2026-12-09)

Simpler onboarding: one form up front (model from the public list), one money confirmation (TAO or SN90 alpha), then no questions; Default or Strict per agent, one model and effort for all agents, a key per agent, a daily update job; claude-kubetee is always confidential.

- Run again for hermes: Profile (Hermes); Daily update (Hermes, optional).
- Run again for claude-code: Key, model and effort (coding CLIs); claude-kubetee launcher (Claude Code); Default claude (Claude Code); KubeTEE skills (coding CLIs); Check and record (Claude Code).
- Run again for codex: KubeTEE skills (coding CLIs); Check and record (Codex).
- Run again for opencode: KubeTEE skills (coding CLIs); Check and record (OpenCode).
- Run again for kimi-code: KubeTEE skills (coding CLIs); Check and record (Kimi Code).
- New: A daily update job for coding CLIs without Hermes (launchd on macOS, crontab on Linux): Daily update (coding CLIs, optional)

## 1.4.1 (2026-12-09)

Fixes: qwen/qwen3.8-27b-tee is refused as main or fast model for Claude Code and Codex (not active yet); codex-kubetee needs a stored effort; the Hermes model list drops embedding rows; re-runs ask keep or change; the spend uses the minted gamma.

- Run again for hermes: Provider (Hermes); KubeTEE Hub skills: the sync script; KubeTEE skills (Hermes).
- Run again for claude-code: Key, model and effort (coding CLIs); KubeTEE skills (coding CLIs); Check and record (Claude Code).
- Run again for codex: Key, model and effort (coding CLIs); codex-kubetee launcher (Codex); KubeTEE skills (coding CLIs); Check and record (Codex).

## 1.4.0 (2026-12-09)

First release. Sets up Hermes Agent, Claude Code, Codex, OpenCode and Kimi Code on KubeTEE: per agent, KubeTEE in the default agent (relaxed) or a separate confidential agent (strict), with the user's models from the live catalog, the MCP tools, Hub skills and a setup record.
