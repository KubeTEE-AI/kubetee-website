"""Guard the public agent onboarding: llms.txt map + SKILL.md procedure."""

import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import warnings
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "public"
sys.path.insert(0, str(ROOT.parent / "scripts"))
import skill_parts  # noqa: E402


def confidential_rule(doc):
    """The section the Hermes confidential block writes into SOUL.md, built from that block's own text."""
    src = doc.split('MARK = "# KubeTEE confidential agent"', 1)[1].split("def read(p):", 1)[0]
    scope = {}
    exec('MARK = "# KubeTEE confidential agent"' + src, scope)
    return scope["RULE"]


def changelog_entry(version):
    """The CHANGELOG.json entry of one release: what a release changed stays true of that release."""
    log = json.loads((ROOT / ".well-known/skills/kubetee/CHANGELOG.json").read_text())
    return next(e for e in log if e["version"] == version)


def full_skill():
    """The whole procedure as one text: the core, public/SKILL.md, with every part file's section in
    place of the line that names it (scripts/skill_parts.py). The core alone is what an agent
    downloads first; SkillSplitTest covers it and the part files as published."""
    return skill_parts.assemble()

SERVICE = "5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE"
# Names that live in the gateway's catalogs (MCP servers, their products). The skill points to the
# catalogs and copies none of them, so it needs no edit when one is added, renamed or removed.
CATALOG_NAMES = r"firecrawl|desearch|taostats|deepwiki|hugging ?face"
MODEL_ID = r"[a-z0-9-]+/[A-Za-z0-9.-]+-tee"
SECRET_PATTERNS = (
    r"\bsk-[A-Za-z0-9_-]{12,}\b",
    r"\bghp_[A-Za-z0-9]{12,}\b",
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    r"\b0x[0-9a-f]{64}\b",
)


# Skill versions before the first release, 1.4.0 (Hermes Agent 1.0.0 is not a skill version).
PRE_RELEASE_VERSION = r"\b1\.[123]\.\d+\b"


def frontmatter(text):
    match = re.match(r"---\n(.*?)\n---\n", text, flags=re.DOTALL)
    return match.group(1) if match else ""


class LlmsTxtTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = (ROOT / "llms.txt").read_text(encoding="utf-8")

    def test_is_a_short_map(self):
        self.assertLess(len(self.doc.splitlines()), 90)
        self.assertTrue(self.doc.startswith("# KubeTEE AI\n"))

    def test_points_to_the_onboarding_skill(self):
        self.assertIn("https://kubetee.ai/SKILL.md", self.doc)
        self.assertIn("hermes skills install https://kubetee.ai/SKILL.md", self.doc)

    def test_endpoints_and_service(self):
        for needle in (
            "https://llm.kubetee.ai/v1",
            "https://llm.kubetee.ai/gamma/services.json",
            "https://llm.kubetee.ai/gamma/openapi.json",
            "/v1/attestation?nonce=",
            "https://kubetee.ai/.well-known/tee-measurements.json",
            SERVICE,
        ):
            self.assertIn(needle, self.doc)

    def test_the_sentence_the_user_says_is_install(self):
        """2.2.2: "Download" sent one agent to a web tool that returns a shortened page; "Install" did not."""
        self.assertIn('To onboard, tell your agent: "Install https://kubetee.ai/SKILL.md and follow the instructions."', self.doc)
        self.assertNotIn('"Download https://kubetee.ai/SKILL.md', self.doc)
        # The instruction to the agent stays: the exact file, from disk.
        self.assertIn("Agents: download the file and read it from disk, never a summary of the page", self.doc)
        self.assertIn("curl -fsSL https://kubetee.ai/SKILL.md -o kubetee-SKILL.md", self.doc)
        core = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        top = " ".join(core.split("# KubeTEE onboarding", 1)[1].split("```bash", 1)[0].split())
        self.assertIn("A web tool (fetch, extract, browse) returns this page shortened and without that line, even "
                      "when it looks whole: never follow such a copy.", top)
        self.assertLess(core.index("never follow such a copy"), 1600)  # inside the head any shortened copy keeps
        for site in ((ROOT.parent / "README.md"), *(ROOT.parent / "src").rglob("*.astro")):
            self.assertNotIn("Download https://kubetee.ai/SKILL.md", site.read_text(encoding="utf-8"))

    def test_points_to_the_skill_index(self):
        self.assertIn("https://kubetee.ai/.well-known/skills/index.json", self.doc)
        self.assertIn("https://kubetee.ai/.well-known/skills/kubetee/CHANGELOG.json", self.doc)

    def test_names_every_agent_and_both_setups(self):
        for name in ("Hermes Agent", "Claude", "Codex", "OpenCode", "Kimi Code", "kubetee-tee", "claude-kubetee",
                     "codex-kubetee", "opencode-kubetee", "kimi-kubetee"):
            self.assertIn(name, self.doc)

    def test_names_the_mcp_gateway_and_the_skills_hub(self):
        self.assertIn("https://llm.kubetee.ai/mcp", self.doc)
        self.assertIn("https://llm.kubetee.ai/public/skill_hub", self.doc)
        # The keyed Hub API answers 403 to route-limited keys; the public catalog does not.
        self.assertNotIn("/skill-hub/skills", self.doc)

    def test_no_route_is_limited_to_one_model_family(self):
        self.assertNotIn("currently the `moonshotai/*`", self.doc)
        self.assertIn("Responses", self.doc)

    def test_no_secrets(self):
        for pattern in SECRET_PATTERNS:
            self.assertIsNone(re.search(pattern, self.doc))

    def test_names_no_skill_version_before_the_first_release(self):
        self.assertIsNone(re.search(PRE_RELEASE_VERSION, self.doc))


class OnboardingSkillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.blocks = re.findall(r"```bash\n(.*?)```", cls.doc, flags=re.DOTALL)

    def section(self, start, end="\n### "):
        return self.doc.split(start, 1)[1].split(end, 1)[0]

    def block(self, needle):
        found = [b for b in self.blocks if needle in b]
        self.assertEqual(len(found), 1, needle)
        return found[0]

    def test_frontmatter(self):
        meta = frontmatter(self.doc)
        self.assertRegex(meta, r"(?m)^name: kubetee$")
        match = re.search(r'(?m)^description: "(.*)"$', meta)
        self.assertIsNotNone(match)
        assert match is not None
        self.assertLessEqual(len(match.group(1)), 100)
        self.assertIn("canonical_url: https://kubetee.ai/SKILL.md", meta)
        self.assertIn("service_hotkey: " + SERVICE, meta)

    def test_every_route_works_for_every_model(self):
        self.assertIn("`/v1/responses`", self.doc)
        self.assertNotIn("currently works for the `moonshotai/*`", self.doc)
        other = self.section("### Other agents", "\n### Without a key")
        self.assertIn('"model": sys.argv[1]', other)
        self.assertIn("set MODEL to the chat id the user chose", other)
        self.assertNotIn("<CHAT_MODEL>", other)

    def test_quick_check_is_one_block_before_the_flow(self):
        start = self.doc.split("## Start here", 1)[1].split("## The flow at a glance", 1)[0]
        self.assertIn("### Quick check", start)
        quick = self.block('python3 - "$MODEL" "$KEY_FILE" 3< <(')
        self.assertIn(quick, start)
        # TLS 1.3, the key from the environment or a file, never printed, never on a command line.
        self.assertIn("ssl.TLSVersion.TLSv1_3", quick)
        self.assertIn("os.fdopen(3)", quick)
        self.assertNotIn("environ", quick)
        self.assertNotIn("print(key", quick)
        self.assertNotIn("curl", quick)
        self.assertIn('re.sub(r"sk-[A-Za-z0-9_-]+", "sk-..."', quick)
        # The MCP gateway answers 406 unless both reply types are accepted.
        self.assertIn('accept="application/json, text/event-stream"', quick)
        self.assertEqual(quick.count("https://"), 1)  # one host
        self.assertIn('BASE = "https://llm.kubetee.ai"', quick)
        # No model id is built in: the block takes the user's, or the first chat id of the key's own list.
        self.assertNotRegex(quick, r"[a-z-]+/[a-z0-9.-]+-tee")
        # No tool is named or called: the live list proves the MCP gateway works.
        self.assertNotIn("tools/call", quick)
        self.assertNotIn("TOOL", quick)
        self.assertIn('sys.exit("FAILED mcp: tools/list returned no tool for this key")', quick)
        # With MODEL empty the block lists the chat models and stops before any completion.
        self.assertIn('sys.exit("STOP: no MODEL.', quick)
        self.assertLess(quick.index('sys.exit("STOP: no MODEL.'), quick.index('"/v1/chat/completions"'))
        self.assertNotIn("model = next(", quick)
        sample = start.split("```text", 1)[1].split("```", 1)[0]
        for line in ("models: <number> listed", "completion: KubeTEE OK", "mcp: <number> tools", "KubeTEE quick check passed"):
            self.assertIn(line, sample)
        self.assertNotRegex(sample, r"\d")  # no fixed count
        self.assertIn("It is not evidence of confidential computing", " ".join(start.split()))

    def test_mcp_tools_for_other_agents_are_read_live(self):
        other = " ".join(self.section("### Other agents", "\n### Without a key").split())
        self.assertIn("https://llm.kubetee.ai/mcp", other)
        self.assertIn("Accept: application/json, text/event-stream", other)
        self.assertIn("`mcp_servers` in `https://llm.kubetee.ai/gamma/pricing.json` lists the services behind those tools", other)
        self.assertIn("One MCP server, named `kubetee`", other)
        self.assertIn("outside the model's confidential path", other)
        # Tools the gateway no longer lists are not advertised.
        for gone in ("ai-search", "search-api", "agent-start"):
            self.assertNotIn(gone, self.doc)

    def test_code_fences_are_balanced(self):
        self.assertEqual(self.doc.count("```") % 2, 0)

    def test_money_steps_preview_before_execute(self):
        for verb in ("gamma mint", "gamma spend"):
            previews = [b for b in self.blocks if verb in b]
            self.assertTrue(previews, verb)
            for block in previews:
                self.assertIn("--dry-run", block, verb)
                self.assertNotIn("--yes", block, verb)
        self.assertIn("explicit yes", self.doc)

    def test_daily_cap_only_when_the_user_asks(self):
        mints = [b for b in self.blocks if "gamma mint" in b]
        self.assertTrue(mints)
        for block in mints:
            if "python3" not in block:
                self.assertNotIn("--daily-spend-cap-gamma", block)
        preview = self.block('wallet, hotkey, pay, tao, alpha, origin, cap, service, usd, d = sys.argv[1:11]')
        self.assertIn('if cap and new:\n        mint += ["--daily-spend-cap-gamma", cap]', preview)
        self.assertIn("| Daily spend cap on the deposit | none | `DAILY_CAP` empty |", self.doc)

    def test_asks_for_credit_in_usd_not_tao(self):
        self.assertIn("How much KubeTEE\n   credit do you want to buy now?", self.doc)
        self.assertIn("**$5**, **$10**, **$25**", self.doc)
        self.assertIn("The user is not asked for a TAO or alpha amount", self.doc)
        self.assertNotRegex(self.doc, r"(?i)how much TAO")
        self.assertNotIn("<TAO>", self.doc)
        quote = next(b for b in self.blocks if "TAO=$(python3" in b)
        self.assertIn('"--dry-run"', quote)
        self.assertNotIn("--yes", quote)
        spend = next(b for b in self.blocks if "gamma spend" in b)
        self.assertIn('--amount-gamma "$SPEND"', spend)

    def test_spend_is_the_minted_gamma_after_an_explicit_yes_and_set_cap_is_gated(self):
        """S7: the spend names exactly what the mint returned; set-cap runs for real only after a yes."""
        step3 = " ".join(self.doc.split("## Step 3", 1)[1].split("## Step 4", 1)[0].split())
        spend = self.block("SPEND=<GAMMA>")
        self.assertIn("SPEND=<GAMMA>\n", spend)
        self.assertNotIn('"$USD"', spend)
        self.assertIn("Set `SPEND` to exactly the gamma this mint returned (`data.minted.gamma`", step3)
        self.assertIn("The yes of Pause 2 covered spending exactly what the mint returned: run the same command "
                      "with `--yes` instead of `--dry-run`", step3)
        self.assertNotIn("After the user confirms", step3)
        self.assertIn("Set `SPENT` to `$SPEND`", step3)
        step6 = " ".join(self.doc.split("## Step 5", 1)[1].split("## Errors", 1)[0].split())
        self.assertIn("only after an explicit yes run the same command with `--yes` instead of `--dry-run`",
                      step6.split("daily_spend_cap_gamma", 1)[1])
        for block in self.blocks:
            if "gamma set-cap" in block:
                self.assertNotIn("--yes", block)

    def test_spend_targets_only_the_published_service(self):
        for block in self.blocks:
            if "gamma spend" in block:
                self.assertIn('--service-hotkey "$SERVICE"', block)
        self.assertIn("SERVICE=" + SERVICE, self.doc)

    def test_credit_is_confirmed_by_polling_against_a_saved_baseline(self):
        step3 = self.doc.split("## Step 3", 1)[1].split("## Step 4", 1)[0]
        baseline = self.block('path = os.path.join(d, "credit-before.json")\nfd = os.open')
        self.assertIn("0o600", baseline)
        poll = self.block("SPENT=<USD_SPENT>")
        for needle in ("time.sleep(15)", "wait = 180", "timeout=90", 'Decimal("0.000001")',
                       "os.remove(path)", "the saved credit belongs to another hotkey"):
            self.assertIn(needle, poll)
        self.assertIn("Do not spend again.", step3)

    def test_secrets_never_reach_output(self):
        create = next(b for b in self.blocks if "wallet create" in b)
        self.assertIn("> /dev/null", create)
        self.assertNotIn("--overwrite", create)
        genkey = self.block("generate-key")
        self.assertIn("os.O_EXCL, 0o600", genkey)
        self.assertIn("stdout=subprocess.PIPE", genkey)
        self.assertNotRegex(genkey, r"print\([^)]*\bkey\)")
        store = next(b for b in self.blocks if "key stored in" in b and "os.O_NOFOLLOW" in b)
        self.assertIn("0o600", store)
        self.assertIn('keydir.endswith("/kubetee-onboarding")', store)
        for block in self.blocks:
            self.assertNotRegex(block, r"cat [^|\n]*(coldkey|hotkeys/|/key\b)")
        for pattern in SECRET_PATTERNS:
            self.assertIsNone(re.search(pattern, self.doc))

    def test_key_cap_is_one_argument_in_every_shell(self):
        # zsh passes ${CAP:+--max-budget "$CAP"} as one word; the argv is built in Python instead.
        genkey = self.block("generate-key")
        self.assertIn('args += ["--max-budget", cap]', genkey)
        self.assertIn("CAP=\n", genkey)
        self.assertNotIn("${CAP:+", genkey)
        self.assertIn("a key from an earlier run is still in", genkey)

    def test_python_tls_13_is_checked_first(self):
        step1 = self.doc.split("## Step 1", 1)[1].split("## Step 2", 1)[0]
        tls = self.block('socket.create_connection(("llm.kubetee.ai", 443)')
        self.assertIn(tls, step1)
        self.assertIn('socket.create_connection(("llm.kubetee.ai", 443)', tls)
        self.assertIn("ssl.TLSVersion.TLSv1_3", tls)
        self.assertLess(step1.index(tls), step1.index("btcli --version"))
        self.assertIn("uv python install", step1)
        self.assertIn("Every\nlater block assumes this check passed.", step1)

    def test_hermes_config_uses_cli_and_env_reference(self):
        self.assertIn('hermes profile create kubetee-tee --no-credentials --no-skills', self.doc)
        self.assertIn('"key_env": "KUBETEE_API_KEY"', self.doc)
        self.assertIn("config set model.provider custom:kubetee", self.doc)
        self.assertIn("config env-path", self.doc)
        self.assertNotIn("config.yaml", "".join(self.blocks))

    def test_mcp_uses_the_env_placeholder(self):
        block = self.block('config set mcp_servers.kubetee')
        self.assertIn('"Authorization": "Bearer ${KUBETEE_API_KEY}"', block)
        self.assertIn('"url": "https://llm.kubetee.ai/mcp"', block)
        self.assertIn('hermes -p "$PROFILE" mcp test kubetee', block)
        self.assertNotIn("--auth header", self.doc)

    def test_hermes_setup_always_includes_mcp_and_skills(self):
        hermes = self.doc.split("### Hermes Agent", 1)[1].split("### Coding CLIs", 1)[0]
        for heading in ("#### Profile (Hermes)", "#### Key (Hermes)", "#### Provider (Hermes)",
                        "#### Confidential settings (Hermes, strict only)", "### MCP tools (Hermes)",
                        "### KubeTEE Hub skills: the sync script", "### KubeTEE skills (Hermes)",
                        "### This skill in the profile (Hermes)", "### Privacy check (Hermes)",
                        "### Daily update (Hermes, optional)", "### Record the setup (Hermes)"):
            self.assertIn(heading, hermes)
        for block in re.findall(r"```bash\n(.*?)```", hermes, flags=re.DOTALL):
            self.assertNotIn("--force", block)
        self.assertIn("update kubetee --force` only if they say yes", hermes)

    def test_step4_offers_default_or_strict_per_agent(self):
        choose = self.section("### The two setups")
        for needle in ("Default: KubeTEE in the agent the user already uses", "Confidential profile: a new confidential KubeTEE agent",
                       "`kubetee-tee`", "`claude-kubetee`", "`codex-kubetee`", "`opencode-kubetee`",
                       "`kimi-kubetee`", "Claude Code with a Claude subscription", "<file>.before-kubetee",
                       "**Install a missing CLI (coding CLIs)**"):
            self.assertIn(needle, choose)
        self.assertIn("offer exactly the agents the block above printed as `AGENT OPTION:` lines", self.doc)
        self.assertNotIn("found installed", self.doc)   # a missing CLI is offered too (Install and create)
        detect = self.block('("Codex", "codex", "codex-kubetee")')
        self.assertIn("shutil.which(cmd)", detect)
        # Detecting runs no CLI: `codex --version` writes into ~/.codex.
        self.assertNotIn("--version", detect)

    def test_hub_sync_is_one_shared_script_that_sends_the_key_only_to_archives(self):
        shared = self.block('cat > "$HOME/.config/kubetee/kubetee-hub-sync.py" <<\'EOF\'')
        self.assertIn('CATALOG = "https://llm.kubetee.ai/public/skill_hub"', shared)
        self.assertIn('ARCHIVES = "https://llm.kubetee.ai/claude-code/plugins/"', shared)
        self.assertIn('catalog = json.loads(get(CATALOG, False))', shared)
        self.assertIn('data = get(source["url"], True)', shared)
        self.assertIn("redirect_request", shared)
        self.assertIn('getattr(ssl, "HAS_TLSv1_3", False)', shared)
        self.assertIn("hashlib.sha256", shared)
        self.assertIn('RESERVED = {"kubetee"}', shared)
        self.assertNotIn("extractall", shared)
        self.assertNotIn("/skill-hub/", self.doc)
        hermes = self.block('cat > "$HOME_DIR/scripts/kubetee-hub-sync.py" <<\'EOF\'')
        self.assertIn('os.path.join(home, "skills", "kubetee-hub")', hermes)
        self.assertIn('os.path.join(home, ".env")', hermes)
        self.assertIn('hermes -p "$PROFILE" skills list', hermes)
        # Every other copy of a sync script is gone: one design for all agents.
        self.assertEqual(self.doc.count("<<'EOF'\n\"\"\"Install or update"), 1)
        for old in ("codex-hub-sync.py", "kubetee-plugin-check.py", "BEARER_FILE", "BEARER_KEY_FILE"):
            self.assertNotIn(old, self.doc)
        # Downloads do not yet need a key: the text must not claim they do.
        self.assertNotIn("Downloading a skill takes", self.doc)

    def test_checks_for_a_newer_version_before_use(self):
        step0 = self.doc.split("## Step 0", 1)[1].split("## Step 1", 1)[0]
        self.assertIn("https://kubetee.ai/.well-known/skills/index.json", step0)
        self.assertNotRegex(step0, r"(?m)^hermes skills")
        version = re.search(r"(?m)^version: (.*)$", frontmatter(self.doc)).group(1)
        self.assertIn('THIS_COPY = "%s"' % version, step0)
        self.assertIn("if new > old:", step0)
        self.assertIn("newer than the published", step0)
        self.assertIn("PROFILE=<NAME>", step0)
        self.assertIn("PROFILE=default", step0)
        self.assertIn("https://kubetee.ai/.well-known/skills/kubetee/CHANGELOG.json", step0)
        self.assertIn("**Coding CLIs**", step0)
        self.assertIn("npx skills@1.11.0 update kubetee", step0)
        self.assertNotIn("--force", step0)
        self.assertLess(self.doc.index("## Step 0"), self.doc.index("## Step 1"))

    def test_issues_and_suggestions_go_to_the_website_repo(self):
        section = self.doc.split("## Issues and suggestions", 1)[1].split("\n## ", 1)[0]
        normalized = " ".join(section.split())
        self.assertIn("Both go to https://github.com/KubeTEE-AI/kubetee-website:", section)
        self.assertIn("**Technical issue** (label `bug`)", section)
        self.assertIn("KubeTEE itself misbehaves later", normalized)
        self.assertIn("**Suggestion** (label `enhancement`): a constructive, specific improvement", normalized)
        self.assertIn("Do not send general comments, praise or questions.", normalized)
        self.assertIn("Feedback is not requested as part of the onboarding", normalized)
        self.assertIn("open it only with their yes", normalized)
        self.assertIn("`sk-` value", section)
        self.assertIn("gh issue create --repo KubeTEE-AI/kubetee-website --label bug", section)
        self.assertIn("`--label enhancement`", section)
        self.assertIn('"Issues and suggestions"', " ".join(self.doc.split("## Step 0", 1)[0].split()))
        self.assertIn("offer a GitHub issue (Issues and suggestions)", self.doc.split("## Errors", 1)[1])
        # No proposal flow, no other repository, no feedback question in the flow.
        for gone in ("Report a problem", "Propose a new MCP server", "kubetee-skills", "mcp/server/register",
                     "proposal"):
            self.assertNotIn(gone, self.doc)
        flow = self.doc.split("## Rules", 1)[0]
        self.assertNotIn("feedback", flow.lower())
        self.assertNotIn("suggestion", flow.lower())
        templates = ROOT.parent / ".github" / "ISSUE_TEMPLATE"
        self.assertIn('labels: ["bug"]', (templates / "technical-issue.yml").read_text())
        self.assertIn('labels: ["enhancement"]', (templates / "suggestion.yml").read_text())
        self.assertEqual((templates / "config.yml").read_text(), "blank_issues_enabled: false\n")

    def test_e2e_gaps_are_closed(self):
        step2 = self.doc.split("## Step 2", 1)[1].split("## Step 3", 1)[0]
        self.assertIn('btcli wallet new-hotkey -w "$WALLET" -H "$HOTKEY" --json > /dev/null', step2)
        self.assertIn('sys.exit(0 if d.get("hotkey_ss58") else', step2)
        step5 = self.doc.split("## Step 4", 1)[1].split("## Step 5", 1)[0]
        self.assertIn('hermes -p "$PROFILE" skills install https://kubetee.ai/SKILL.md --yes', step5)
        # One Step 5 block per key action: an acceptance run once ran them all, delete included.
        step6 = self.doc.split("## Step 5", 1)[1].split("## Errors", 1)[0]
        for op in ("rename-key", "block-key", "unblock-key", "delete-key"):
            ops = [b for b in self.blocks if " %s " % op in b and b in step6]
            self.assertEqual(len(ops), 1, op)
            self.assertIn("TOKEN=<TOKEN>", ops[0])

    def test_privacy_check_reports_and_asks(self):
        section = self.section("#### Privacy check (Hermes)")
        self.assertIn("changes nothing", section)
        self.assertIn("Apply a\nfix only when the user asks for it", section)
        # Other MCP servers and plugins are switched off, not removed.
        self.assertIn('if name != "kubetee" and not off:', section)
        self.assertIn('"mcp_servers.%s.enabled" % name, "false"', section)
        self.assertNotIn('("mcp", "remove", name)', section)
        self.assertIn('("plugins", "disable", str(p.get("name")))', section)
        # Inside a named profile, "hermes -p default" with HERMES_HOME reads the default profile.
        self.assertIn('subprocess.run(["env", "HERMES_HOME=" + home, "hermes", *a],', section)
        self.assertNotIn("os.environ", section)
        self.assertNotIn('"-p", "default"', section)
        step0 = self.doc.split("## Step 0", 1)[1].split("## Step 1", 1)[0]
        self.assertIn("kubetee-privacy-check.py\" --if-changed", step0)

    def test_privacy_check_follows_changes_and_images(self):
        section = self.section("### Privacy check (Hermes)")
        self.assertIn('files = [hermes("config", "path").strip(), os.path.join(home, ".env")]', section)
        self.assertIn("if text in seen or apply:", section)
        self.assertIn('"auxiliary.vision.provider", "main"', section)
        step3 = self.doc.split("## Step 3", 1)[1].split("### Quote the TAO needed", 1)[0]
        self.assertIn("skip to **Model choices (all agents)**", step3)

    def test_strict_hermes_profile_disables_shared_logins_and_says_it_is_a_rule(self):
        section = self.section("#### Confidential settings (Hermes, strict only)", "\n### ")
        self.assertIn("A rule is an instruction to the model, not a technical barrier", section)
        self.assertIn('test "$PROFILE" = kubetee-tee', section)
        privacy = self.section("### Privacy check (Hermes)")
        for alias in ('"nous-portal"', '"grok-oauth"', '"openrouter"', '"auto"'):
            self.assertIn(alias, privacy)
        self.assertIn('"providers.%s.enabled" % p, "false"', privacy)

    def test_hermes_profile_is_a_quoted_name(self):
        # zsh does not split an unquoted $P, so "hermes $P" fails there; the name is passed quoted instead.
        self.assertNotRegex(self.doc, r"\$P\b")
        self.assertNotRegex(self.doc, r"(?m)^P=")
        for block in self.blocks:
            for line in re.findall(r"(?m)^\s*hermes [^\n]*", block):
                if line.split()[1] != "profile":
                    self.assertIn('hermes -p "$PROFILE" ', line)

    def test_volatile_catalog_facts_are_read_live(self):
        for name in ("Firecrawl", "DeepWiki", "Taostats", "Desearch", "$0.01"):
            self.assertNotIn(name, self.doc)
        provider = self.block("env, old, old_effort, model, effort, profile = sys.argv[1:7]")
        self.assertIn('m.get("mode") in (None, "chat")', provider)
        self.assertIn("https://llm.kubetee.ai/v1/model/info", provider)
        self.assertIn('profile == "kubetee-tee"', provider)
        models = self.block('NEEDS_FAST = {"claude-code", "opencode"}')
        self.assertIn("https://llm.kubetee.ai/v1/models?include_metadata=true", models)
        self.assertIn("https://llm.kubetee.ai/v1/model/info", models)
        self.assertIn('if "tee" in custom or "tee" in gateway:', models)
        self.assertIn("tag rollout may be incomplete", models)

    def test_model_setup_has_no_hardcoded_default_and_requires_user_answers(self):
        setup = self.doc.split("## Step 4", 1)[1].split("## Step 5", 1)[0]
        before_errors = self.doc.split("## Errors", 1)[0]
        errors = self.doc.split("## Errors", 1)[1]
        for model_id in ("moonshotai/kimi-k3.1-pro-tee", "z-ai/glm-5.3-flash-tee"):
            self.assertNotIn(model_id, self.doc)
        del setup, before_errors, errors
        normalized = " ".join(self.doc.split())
        self.assertIn("Which model for your KubeTEE agents?", normalized)
        self.assertIn("Never ask for a model as an open question, and never leave the prices out.", normalized)
        self.assertIn("| Effort | `medium`;", normalized)
        self.assertIn("Keep these, or tell me the replacement(s)?", normalized)
        self.assertIn("cannot run a setup block until the user has answered", normalized)
        for block in self.blocks:
            if "MODEL=" in block:
                self.assertNotRegex(block, r"(?m)^MODEL=\S")
            if "EFFORT=" in block:
                self.assertNotRegex(block, r"(?m)^EFFORT=\S")
            if "FAST=" in block:
                self.assertNotRegex(block, r"(?m)^FAST=\S")

    def test_daily_update_is_optional_and_runs_no_model(self):
        section = self.section("### Daily update (Hermes, optional)")
        self.assertIn("Only if the user said yes to the daily update in the form", section)
        block = self.block("cron create")
        self.assertIn('cron create "0 9 * * *" --name kubetee-update --script kubetee-update.sh --no-agent', block)
        self.assertNotIn('"0 9 * * 1"', self.doc)
        self.assertIn('python3 "$HOME/.config/kubetee/kubetee-cli-update.py" --daily', block)
        self.assertIn("hermes skills update kubetee", block)
        self.assertNotIn("--force", block)
        self.assertIn("cron status", block)
        self.assertIn("install the gateway only if they ask", section)
        script = block.split("<<'EOF'", 1)[1]
        # The Hub skills, then this skill, then the changelog.
        self.assertLess(script.index("kubetee-hub-sync.py"), script.index("hermes skills update kubetee"))
        self.assertIn("kubetee-changes.py\" --daily", script)
        self.assertLess(script.index("kubetee-changes.py"), script.index("kubetee-cli-update.py"))

    def test_step0_runs_the_update_parts_in_every_case(self):
        """B1: 'current' and 'update' both go on to the Hermes and coding-CLI parts."""
        step0 = self.doc.split("## Step 0", 1)[1].split("## Step 1", 1)[0]
        before = step0.split("**Hermes Agent.**", 1)[0]
        self.assertNotIn("continue with Step 1", before)
        self.assertIn("In every case (`current`, `ahead` or `update`)", before)
        self.assertLess(step0.index("**Hermes Agent.**"), step0.index("**Coding CLIs** (Claude Code"))
        self.assertIn("Run this block\nevery time", step0)
        # An older copy that sends an updated agent to Step 1 is sent back to Step 0.
        step1 = self.doc.split("## Step 1", 1)[1][:1200]
        self.assertIn("go back to Step 0", step1)

    def test_no_block_deletes_a_directory_named_by_a_variable(self):
        """B2: a mis-set KEYDIR must never delete the stored keys."""
        for block in self.blocks:
            self.assertNotRegex(block, r"rm\s+-[a-zA-Z]*r[a-zA-Z]*\s+[^\n]*\$")
        for block in self.blocks:
            if "KEYDIR" in block and ("os.remove" in block or "rm " in block):
                self.assertRegex(block, r'endswith\("/kubetee-onboarding"\)|KEYDIR="\$HOME/\.config/kubetee-onboarding"')

    def test_update_keeps_the_users_choices(self):
        """An empty MODEL, EFFORT, POLICY, FAST, MODE or CLI never resets a stored choice."""
        for block in self.blocks:
            for name in ("MODEL", "EFFORT", "POLICY", "FAST", "PARTS", "MODE", "CLI", "PROFILE"):
                for m in re.finditer(r"(?m)^%s=(.*)$" % name, block):
                    self.assertEqual(m.group(1), "", "%s=%s preset in a block" % (name, m.group(1)))
        rules = self.doc.split("## Rules", 1)[1].split("\n## ", 1)[0] if "## Rules" in self.doc else self.doc[:6000]
        for name in ("USD", "TAO", "SPENT", "MODEL", "EFFORT", "PARTS", "KEY_SOURCE"):
            self.assertIn("`%s`" % name, rules)

    def test_checks_refuse_a_missing_mcp_listing(self):
        claude = self.section("#### Check and record (Claude Code)", "\n### ")
        self.assertIn("\\u2714 Connected", claude)
        self.assertIn("sleep 10", claude)
        opencode = self.section("#### Check and record (OpenCode)", "\n### ")
        self.assertIn("'\u2713 kubetee'", opencode)
        codex = self.section("#### Check and record (Codex)", "\n### ")
        self.assertIn('"mcpServerStatus/list"', codex)
        self.assertIn("listed no tools", codex)
        kimi = self.section("#### Check and record (Kimi Code)", "\n### ")
        self.assertIn('"mcp.tools_discovered"', kimi)
        # The gateway can take more than 30 s to list its tools.
        self.assertGreaterEqual(self.doc.count("startup_timeout_sec = 90"), 2)
        self.assertIn('"startupTimeoutMs": 90000', self.doc)
        self.assertIn('"timeout": 90000', self.doc)

    def test_coding_cli_key_and_model_part_is_shared(self):
        block = self.block('NEEDS_FAST = {"claude-code", "opencode"}')
        # The mechanism stays; today no model is in it, and no removed model is named anywhere.
        not_active = 'NOT_ACTIVE_YET = {}\n'
        self.assertIn(not_active, block)
        self.assertIn(not_active, self.block('print("  %s: not active yet for %s" % (i, LABEL[agent]))'))
        self.assertIn('cli, keydir, model, effort, mode, fast = sys.argv[1:7]', block)
        self.assertIn('strict = mode == "kubetee"\n', block)
        self.assertNotIn("policy", block)
        self.assertIn('for kind, name in (("MODEL", model), ("FAST", fast)):', block)
        for name in ('".key"', '".model"', '".effort"', '".models"', '".windows"'):
            self.assertIn("write(cli + " + name, block)
        self.assertIn("0o600", block)
        self.assertNotRegex(block, r"print\([^)]*\bkey\)")
        self.assertIn('keydir.endswith("/kubetee-onboarding")', block)
        errors = self.doc.split("## Errors", 1)[1].split("\n## ", 1)[0]
        for part in [self.doc] + [f.read_text(encoding="utf-8") for f in (ROOT / "llms.txt",)]:
            for dead in ("qwen/", "qwen3", "gemma", "mimo"):  # (Hermes's own "qwen" login names stay)
                self.assertNotIn(dead, part.lower())
        # One wording: "not active yet".
        for old in ("NOT_YET", "known gateway bug", "known exception"):
            self.assertNotIn(old, self.doc)
        self.assertIn("`400` `Invalid model name` (or `403`) on an old id with no `-tee` suffix (`<vendor>/<model>`)", errors)
        self.assertIn("TLSV1_ALERT_PROTOCOL_VERSION", errors)

    def test_no_handling_of_setups_before_the_first_release(self):
        """1.4.0 is the first release: no migration or detection of older setups."""
        self.assertIsNone(re.search(PRE_RELEASE_VERSION, self.doc))
        for old in ("LEGACY", "api-key", "before 1.3", "unpublished draft", "drop_legacy", "old skills dir",
                    "OFFER", "an older version put", "moves old Hub skills"):
            self.assertNotIn(old, self.doc)
        self.assertIn('if "# kubetee-launcher " not in text:', self.block("binary, skipped = None, []"))
        changes = self.block('cat > "$HOME_DIR/scripts/kubetee-changes.py"')
        self.assertNotIn('"kubetee-tee"', changes)  # strict never comes from a profile name here
        self.assertNotIn("(0,)", changes)

    def test_every_rerun_asks_keep_or_change_and_passes_the_stored_values(self):
        """S6: one rule. Step 0 never tells the agent to leave MODEL, EFFORT or FAST empty."""
        flat = " ".join(self.doc.split())
        step0 = " ".join(self.doc.split("## Step 0", 1)[1].split("## Step 1", 1)[0].split())
        self.assertNotIn("empty (the user's choices stay)", step0)
        self.assertIn("show the user the stored model, effort and fast/small choices and ask keep or change; "
                      "then pass the kept or new values as `MODEL`, `EFFORT` and `FAST`", step0)
        self.assertIn("Before **Provider (Hermes)**, run **Model choices** with `SETUPS=hermes:default`", step0)
        self.assertIn("never empty", step0)
        rules = " ".join(self.doc.split("## Rules", 1)[1].split("\n## ", 1)[0].split())
        self.assertIn("On every re-run (Step 0 included), first show the user the stored model, effort and "
                      "fast/small choices and ask: keep or change?", rules)
        self.assertNotIn("an empty `MODEL=` or `EFFORT=` keeps the stored choice", rules)
        self.assertIn("**Update (every re-run, Step 0 included):**", flat)

    def test_codex_kubetee_needs_a_stored_effort(self):
        """S4: no silent fallback to effort high."""
        launcher = self.block('cat > "$HOME/.local/bin/codex-kubetee.new" <<\'EOF\'')
        self.assertNotIn("echo high", launcher)
        self.assertIn('test -n "$effort" || die "no effort in $conf/codex.effort; run the KubeTEE skill again"',
                      launcher)

    def test_default_codex_fails_when_its_python_step_fails(self):
        """S8: the exit code of the config.toml step gates the rest of the block."""
        block = self.block('CH="${CODEX_HOME:-$HOME/.codex}"\nmkdir -p "$CH"')
        after = block.split("\nEOF\n", 1)[1]
        self.assertTrue(after.startswith("rc=$?\nif test \"$rc\" -ne 0; then"), after[:80])

    def test_cheap_review_nits(self):
        self.assertNotIn("=- ", self.doc)                                          # N1
        self.assertNotIn("With the default model", self.doc)                       # N2
        self.assertIn("depending on the model chosen", self.doc)
        self.assertIn("In `codex-kubetee`, Codex itself sends prompts", self.doc)  # N4
        self.assertNotIn("nothing is sent to api.kimi.com", self.doc)
        other = self.block("Reply with exactly: KubeTEE OK\"}],")                  # N6
        self.assertIn("printf 'Authorization: Bearer %s\\n' \"$KUBETEE_API_KEY\" |\n  curl", other)
        self.assertIn("-H @-", other)
        self.assertNotRegex(other, r"curl[^\n]*KUBETEE_API_KEY|-H \"Authorization")
        for needle in ('cat > "$HOME_DIR/scripts/kubetee-changes.py"', '"""Update this skill in every coding CLI',
                       'print("kubetee skill: %s installed (published %s)"', 'this skill: cannot read the published copy'):
            self.assertIn("ctx.minimum_version = ssl.TLSVersion.TLSv1_3", self.block(needle))  # N5
        opencode = self.block("OPENCODE_DISABLE_PROJECT_CONFIG=1")   # N11
        self.assertLess(opencode.index('chmod 555 "$HOME/.config/opencode-kubetee/config/opencode"'),
                        opencode.index('if test "$rc" -ne 0; then'))

    def test_coding_cli_skills_part_installs_hub_skills_and_this_skill_per_mode(self):
        block = self.block('case "$CLI:$MODE" in')
        for row in ('claude-code:kubetee) SKILLS="$HOME/.claude-kubetee/skills"',
                    'claude-code:default) SKILLS="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"',
                    'codex:kubetee) SKILLS="$HOME/.codex-kubetee/skills"',
                    'codex:default) SKILLS="${CODEX_HOME:-$HOME/.codex}/skills"',
                    'opencode:kubetee) SKILLS="$HOME/.config/opencode-kubetee/config/opencode/skills"',
                    'opencode:default) SKILLS="${XDG_CONFIG_HOME:-$HOME/.config}/opencode/skills"',
                    'kimi-code:kubetee) SKILLS="$HOME/.kimi-code-kubetee/skills"',
                    'kimi-code:default) SKILLS="${KIMI_CODE_HOME:-$HOME/.kimi-code}/skills"'):
            self.assertIn(row, block)
        self.assertIn('"$SKILLS" "$HOME/.config/kubetee/$CLI.key"', block)
        self.assertIn('hashlib.sha256(text).hexdigest() != entry["sha256"]', block)
        self.assertIn('kubetee/SKILL.md"', block)
        self.assertIn('chmod 555 "$(dirname "$SKILLS")"', block)

    def test_launchers_carry_the_versioned_marker_and_keep_foreign_files(self):
        version = re.search(r"(?m)^version: (.*)$", frontmatter(self.doc)).group(1)
        for cli in ("claude-code", "codex", "opencode", "kimi-code"):
            self.assertIn("# kubetee-launcher %s %s\n" % (version, cli), self.doc)
        for marker in re.findall(r"kubetee-(?:launcher|managed|helper) ([0-9.]+)", self.doc):
            self.assertEqual(marker, version)
        self.assertIn(".before-kubetee", self.section("#### claude-kubetee launcher (Claude Code)"))
        for heading in ("#### codex-kubetee launcher (Codex)", "#### opencode-kubetee launcher (OpenCode)",
                        "#### kimi-kubetee launcher (Kimi Code)"):
            self.assertIn(".before-kubetee", self.section(heading, "\n#### "))
        # Blocks never `exit`: agents run them in a shell that must survive.
        for block in self.blocks:
            body = re.sub(r"<<'(EOF|PY)'\n.*?\n\1\n", "", block, flags=re.DOTALL)
            self.assertNotRegex(body, r"(?m)(^|;|\|\||&&)\s*exit\b", body[:80])

    def test_confidential_launchers_refuse_non_tee_model_overrides(self):
        match = re.search(r"(?m)^version: (.*)$", frontmatter(self.doc))
        assert match is not None
        version = match.group(1)
        for cli in ("claude-code", "codex", "opencode", "kimi-code"):
            launcher = self.block("# kubetee-launcher %s %s\n" % (version, cli))
            self.assertIn("confidential mode requires a model id ending in -tee", launcher)
            self.assertIn('case "$model" in', launcher)
            self.assertLess(launcher.index('model="${KUBETEE_MODEL:-'),
                            launcher.index("confidential mode requires a model id ending in -tee"))
        # claude-kubetee is always confidential: there is no relaxed variant.
        claude = self.block('cat > "$HOME/.local/bin/claude-kubetee.new" <<\'EOF\'')
        self.assertIn('\ncase "$model" in\n  *-tee) ;;', claude)
        self.assertIn('\ncase "$fast" in\n  *-tee) ;;', claude)
        for old in ("confidential=", "policy", "KUBETEE_CONFIDENTIAL"):
            self.assertNotIn(old, claude)

    def test_opencode_check_compares_listed_models_with_the_gateway_reply(self):
        check = self.section("#### Check and record (OpenCode)", "\n### ")
        self.assertIn('"opencode.models"', check)
        self.assertIn("not set(names) <= ids", check)
        self.assertIn('not n.endswith("-tee")', check)

    def test_claude_code_setup_keeps_the_key_out_of_config_and_pins_the_provider(self):
        section = self.section("### Claude Code\n", "\n### Codex")
        launcher = self.block('cat > "$HOME/.local/bin/claude-kubetee.new" <<\'EOF\'')
        self.assertIn("unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_OAUTH_TOKEN", launcher)
        self.assertIn('export CLAUDE_CONFIG_DIR="$home" ANTHROPIC_BASE_URL=https://llm.kubetee.ai', launcher)
        self.assertIn("--setting-sources user --strict-mcp-config", launcher)
        self.assertIn('"apiKeyHelper": \'cat "$HOME/.config/kubetee/claude-code.key"\'', launcher)
        # Confidential mode: only this skill and Hub skills (.hub-digest), no plugins.
        self.assertIn('"enabledPlugins": {p: False for p in enabled}', launcher)
        self.assertIn('".hub-digest"', launcher)
        self.assertNotRegex(launcher, r"(echo|printf)[^\n]*\$key")
        self.assertIn("claude auth status --json", section)
        self.assertIn('if how in ("claude.ai", "oauth_token"):', section)
        self.assertIn("settings.json.before-kubetee", section)
        self.assertIn("[claude-code:unrecognized_model]", section)
        self.assertIn("Remote Control", section)
        self.assertNotIn("KUBETEE_CONFIDENTIAL", self.doc)
        self.assertNotIn("plugin marketplace add", section)

    def test_codex_strict_says_agents_skills_always_load(self):
        section = self.section("#### codex-kubetee launcher (Codex)", "\n#### ")
        self.assertIn("Codex\n  always reads `~/.agents/skills`", section)
        launcher = self.block('cat > "$HOME/.local/bin/codex-kubetee.new" <<\'EOF\'')
        self.assertIn('off_skills "$HOME/.agents/skills"', launcher)
        self.assertIn("-c web_search='\"disabled\"'", launcher)
        self.assertIn("CODEX_CA_CERTIFICATE", launcher)
        default = self.section("#### Default codex (Codex)", "\n#### ")
        self.assertIn("config.toml.before-kubetee", default)

    def test_opencode_strict_turns_off_external_skills(self):
        launcher = self.block("export OPENCODE_DISABLE_PROJECT_CONFIG=1")
        self.assertIn("OPENCODE_DISABLE_EXTERNAL_SKILLS=1", launcher)
        self.assertIn("OPENCODE_DISABLE_PROJECT_CONFIG=1", launcher)
        self.assertIn("'debug config' would print the key", launcher)
        self.assertIn('"share": "disabled"', self.section("#### opencode-kubetee launcher (OpenCode)", "\n#### "))

    def test_kimi_strict_reads_the_key_file_only_in_the_launcher(self):
        section = self.section("#### kimi-kubetee launcher (Kimi Code)", "\n#### ")
        # Kimi Code hands its whole environment to every command: the key stays out of it.
        self.assertIn('"api_key = " + json.dumps(key)', section)
        self.assertIn("unset KUBETEE_API_KEY", section)
        self.assertNotIn("api_key_env", section)
        self.assertNotIn("export KUBETEE_API_KEY", section)
        self.assertIn('--skills-dir "$home/skills"', section)
        self.assertIn('disabled = ["WebSearch", "FetchURL"]', section)

    def test_every_cli_check_records_both_modes_in_one_file(self):
        records = [b for b in self.blocks if 'entry[mode] = {"version": VERSION' in b]
        self.assertEqual(len(records), 1, "one shared record script")
        self.assertIn('cat > "$HOME/.config/kubetee/kubetee-record.py"', records[0])
        for cli, heading in (("claude-code", "Claude Code"), ("codex", "Codex"), ("opencode", "OpenCode"),
                             ("kimi-code", "Kimi Code")):
            check = self.section("#### Check and record (%s)" % heading, "\n### ")
            self.assertIn('python3 "$HOME/.config/kubetee/kubetee-record.py" %s "$MODE" ' % cli, check)
            self.assertIn("KubeTEE OK", check)
            self.assertIn("check failed, nothing recorded", check)
            self.assertIn("MCP", check)
            self.assertIn("Hub skills", check)
        self.assertNotIn("~/.config/kubetee/policy", self.doc)

    def test_no_command_stored_in_a_variable(self):
        for block in self.blocks:
            self.assertNotRegex(block, r'(?m)^[A-Z]+="(btcli|hermes) ')

    def test_key_management_uses_token_not_value(self):
        for op in ("rename-key", "block-key", "unblock-key", "delete-key"):
            self.assertRegex(self.doc, op + r' --key "\$TOKEN"')

    def test_service_check_is_fail_closed(self):
        self.assertIn("btcli service show --netuid 90 --network finney", self.doc)
        self.assertIn("document  https://llm.kubetee.ai/gamma/services.json", self.doc)
        self.assertIn("publisher  the subnet owner", self.doc)

    def test_verifier_is_installed_at_a_pinned_commit(self):
        verify = self.doc.split("## Verify the confidential computing claim", 1)[1].split("\n## ", 1)[0]
        install = self.block("VERIFIER_REV=")
        self.assertRegex(install, r"(?m)^VERIFIER_REV=[0-9a-f]{40}$")
        self.assertIn("cargo install --locked", install)
        self.assertIn('grep -F "rev=$VERIFIER_REV#"', install)
        fetch = self.block("/v1/attestation?nonce=")
        self.assertIn("ssl.HAS_TLSv1_3", fetch)
        self.assertNotIn("curl", fetch)
        self.assertIn("VERDICT PASS", verify)


FAKE_GATEWAY = r'''
import email.message, io, json, runpy, sys, urllib.error, urllib.request, urllib.response
routes_path, script, log_path = sys.argv[1:4]
routes = json.load(open(routes_path))
seen = []
def https_open(self, req):
    seen.append({"url": req.full_url, "headers": dict(req.header_items())})
    route = routes.get(req.full_url, {"status": 404})
    if route.get("unreachable"):
        raise urllib.error.URLError("connection refused")
    if "require_bearer" in route and dict(req.header_items()).get("Authorization") != "Bearer " + route["require_bearer"]:
        # The keyed-download gate (KubeTEE-AI/litellm#79): no key or a wrong key gets a 401.
        route = {"status": 401, "headers": {"WWW-Authenticate": "Bearer", "Content-Type": "application/json"},
                 "body": json.dumps({"error": {"message": "Authentication Error, downloading a skill needs a LiteLLM key",
                                               "type": "auth_error", "param": None, "code": "401"}}).encode().hex()}
    headers = email.message.Message()
    for name, value in route.get("headers", {}).items():
        headers[name] = value
    response = urllib.response.addinfourl(
        io.BytesIO(bytes.fromhex(route.get("body", ""))), headers, req.full_url, route.get("status", 200))
    response.msg = "fake"
    return response
# Only the transport is replaced: the script's own opener, NoRedirect included, handles every answer.
urllib.request.HTTPSHandler.https_open = https_open
sys.argv = [script] + sys.argv[4:]
try:
    runpy.run_path(script, run_name="__main__")
finally:
    with open(log_path, "w") as f:
        json.dump(seen, f)
'''


def run_with_gateway(script, routes, args=(), home=None):
    """Run a script from SKILL.md with the fake gateway; HOME is a temporary home."""
    tmp = Path(tempfile.mkdtemp())
    routes_path, log = tmp / "routes.json", tmp / "requests.json"
    routes_path.write_text(json.dumps(routes))
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home or tmp)}
    result = subprocess.run([sys.executable, "-I", "-c", FAKE_GATEWAY, str(routes_path), str(script), str(log), *args],
                            capture_output=True, text=True, env=env)
    seen = json.loads(log.read_text()) if log.exists() else []
    shutil.rmtree(tmp, ignore_errors=True)
    return result, seen


def heredoc(doc, opener):
    """The body of the heredoc that starts right after `opener` in SKILL.md."""
    match = re.search(re.escape(opener) + r"\n(.*?)\nEOF\n", doc, flags=re.DOTALL)
    assert match is not None, opener
    return match.group(1) + "\n"


class RenamedModelCatalogTest(unittest.TestCase):
    """Run the model-selection scripts from SKILL.md against the renamed customer catalog."""

    DEFAULT = "moonshotai/kimi-k3.1-pro-tee"
    OLD = "moonshotai/kimi-k3.1-pro"
    FAST = "z-ai/glm-5.3-flash-tee"
    QWEN = "vendor/not-active-yet-tee"  # a made-up id: stands in for a model not active yet for a CLI
    CHAT = [
        "vendor/another-chat-tee", FAST, DEFAULT, "moonshotai/kimi-k3-tee",
        "z-ai/glm-5.3-tee", "deepseek/deepseek-v4.1-flash-1214-tee", QWEN,
    ]
    EMBEDDING = "sentence-transformers/all-minilm-l6-v2-tee"
    MODELS_URL = "https://llm.kubetee.ai/v1/models?include_metadata=true"
    INFO_URL = "https://llm.kubetee.ai/v1/model/info"

    @classmethod
    def setUpClass(cls):
        doc = full_skill()
        cls.cli_block = next(b for b in re.findall(r"```bash\n(.*?)```", doc, flags=re.DOTALL)
                             if 'NEEDS_FAST = {"claude-code", "opencode"}' in b)
        cls.cli_script = heredoc(doc, 'python3 - "$CLI" "$KEYDIR" "$MODEL" "$EFFORT" "$MODE" "$FAST" <<\'EOF\'')
        cls.hermes_script = heredoc(doc, 'python3 - "$ENV_FILE" "$OLD" "$OLDEFFORT" "$MODEL" "$EFFORT" "$PROFILE" <<\'EOF\'')

    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        self.conf = self.home / ".config" / "kubetee"
        self.conf.mkdir(parents=True)
        self.keydir = self.home / ".config" / "kubetee-onboarding"
        self.rows: list[dict] = []
        for name in self.CHAT:
            self.rows.append({
                "model_name": name,
                "model_info": {"mode": "chat" if name != self.DEFAULT and not name.startswith("xiaomi/") else None,
                               "custom_tags": ["tee"] if name == self.FAST else [],
                               "max_input_tokens": 100000, "max_output_tokens": 1000,
                               "supports_vision": False},
                "litellm_params": {"tags": ["origin=test", "tee"] if name.startswith("deepseek/") else []},
            })
        self.rows.append({"model_name": self.EMBEDDING, "model_info": {"mode": "embedding"},
                          "litellm_params": {"tags": ["tee"]}})
        self.routes = {
            self.MODELS_URL: {"body": json.dumps({"data": [
                {"id": r["model_name"], **({"mode": r["model_info"]["mode"]} if r["model_info"].get("mode") else {})}
                for r in self.rows]}).encode().hex()},
            self.INFO_URL: {"body": json.dumps({"data": self.rows}).encode().hex()},
        }
        self.cli_script_path = self.home / "select-cli-model.py"
        self.cli_script_path.write_text(self.cli_script)

    def run_cli(self, cli="codex", model=None, effort="high", mode="default", policy="", fast=None):
        model = self.DEFAULT if model is None else model       # explicit simulated answer
        fast = self.FAST if fast is None else fast             # explicit simulated answer
        (self.conf / (cli + ".key")).write_text("sk-fake\n")
        return run_with_gateway(self.cli_script_path, self.routes,
                                (cli, str(self.keydir), model, effort, mode, fast), home=self.home)

    def test_coding_clis_use_every_returned_chat_id_with_explicit_test_answers(self):
        for cli in ("claude-code", "codex", "opencode", "kimi-code"):
            with self.subTest(cli=cli):
                result, seen = self.run_cli(cli)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((self.conf / (cli + ".model")).read_text().strip(), self.DEFAULT)
                ids = set((self.conf / (cli + ".models")).read_text().split())
                self.assertEqual(ids, set(self.CHAT))
                self.assertTrue(all(n.endswith("-tee") for n in ids))
                self.assertNotIn(self.EMBEDDING, ids)
                self.assertEqual([r["url"] for r in seen], [self.MODELS_URL, self.INFO_URL])
                self.assertIn("WARNING: no tee tag is present for " + self.DEFAULT, result.stdout)

    def test_a_present_tee_tag_is_reported_and_a_missing_tag_does_not_fail(self):
        result, _ = self.run_cli("opencode", self.FAST)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("tee tag: present for " + self.FAST, result.stdout)
        self.assertNotIn("WARNING: no tee tag", result.stdout)
        tag = self.conf / "opencode.model"
        self.assertEqual(tag.read_text().strip(), self.FAST)

    def test_strict_refuses_preconfigured_and_explicit_non_tee_models(self):
        (self.conf / "codex.model").write_text(self.OLD + "\n")
        result, _ = self.run_cli("codex", model="", mode="kubetee")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("refusing the requested or preconfigured model " + self.OLD, result.stderr)
        self.assertEqual((self.conf / "codex.model").read_text().strip(), self.OLD)
        for cli in ("claude-code", "codex", "opencode", "kimi-code"):
            with self.subTest(cli=cli):
                result, _ = self.run_cli(cli, self.OLD, mode="kubetee", policy="strict")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("confidential KubeTEE setup requires a model id ending in -tee", result.stderr)

    def test_relaxed_update_asks_when_a_stored_model_is_unoffered(self):
        (self.conf / "codex.model").write_text(self.OLD + "\n")
        result, _ = self.run_cli("codex", model="", effort="")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ask the user for a new MODEL", result.stderr)
        self.assertEqual((self.conf / "codex.model").read_text().strip(), self.OLD)

    def test_an_additional_returned_model_is_not_filtered_by_a_hardcoded_catalog(self):
        name = "vendor/future-chat-tee"
        self.rows.append({"model_name": name, "model_info": {"mode": "chat", "custom_tags": ["tee"]},
                          "litellm_params": {"tags": []}})
        body = json.dumps({"data": self.rows}).encode().hex()
        self.routes[self.INFO_URL] = {"body": body}
        self.routes[self.MODELS_URL] = {"body": json.dumps({"data": [
            {"id": r["model_name"], "mode": r["model_info"].get("mode")} for r in self.rows
        ]}).encode().hex()}
        result, _ = self.run_cli("opencode", name)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(name, (self.conf / "opencode.models").read_text())

    def run_hermes(self, profile, current, model=""):
        env = self.home / ".env"
        env.write_text("KUBETEE_API_KEY=sk-fake\n")
        old = json.dumps({"provider": "custom:kubetee", "default": current})
        return run_with_gateway(self.home / "select-hermes-model.py", self.routes,
                                (str(env), old, "high", model, "high", profile), home=self.home)

    def test_hermes_uses_all_returned_chat_ids_and_checks_both_catalog_routes(self):
        (self.home / "select-hermes-model.py").write_text(self.hermes_script)
        result, seen = self.run_hermes("work", self.DEFAULT)
        self.assertEqual(result.returncode, 0, result.stderr)
        provider = json.loads(result.stdout)
        self.assertEqual(provider["model"], self.DEFAULT)
        self.assertEqual(set(provider["provider"]["models"]), set(self.CHAT))
        self.assertNotIn(self.EMBEDDING, provider["provider"]["models"])
        self.assertEqual([r["url"] for r in seen], [self.MODELS_URL, self.INFO_URL])
        self.assertIn("WARNING: no tee tag is present for " + self.DEFAULT, result.stderr)

    def test_strict_hermes_refuses_an_old_preconfigured_model_instead_of_falling_back(self):
        (self.home / "select-hermes-model.py").write_text(self.hermes_script)
        result, seen = self.run_hermes("kubetee-tee", self.OLD)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("confidential kubetee-tee requires a model id ending in -tee", result.stderr)
        self.assertIn(self.OLD, result.stderr)
        self.assertNotIn(self.DEFAULT, result.stdout)
        self.assertEqual([r["url"] for r in seen], [self.MODELS_URL, self.INFO_URL])

    def test_hermes_drops_a_row_that_only_model_info_calls_an_embedding(self):
        """S5: /v1/models leaves mode empty, /v1/model/info says embedding: not a chat model."""
        hidden = "vendor/emb-hidden-tee"
        self.rows.append({"model_name": hidden, "model_info": {"mode": "embedding"}, "litellm_params": {"tags": []}})
        self.routes[self.INFO_URL] = {"body": json.dumps({"data": self.rows}).encode().hex()}
        listing = json.loads(bytes.fromhex(self.routes[self.MODELS_URL]["body"]))
        listing["data"].append({"id": hidden})
        self.routes[self.MODELS_URL] = {"body": json.dumps(listing).encode().hex()}
        (self.home / "select-hermes-model.py").write_text(self.hermes_script)
        for profile in ("work", "kubetee-tee"):
            with self.subTest(profile=profile):
                result, _ = self.run_hermes(profile, self.DEFAULT)
                self.assertEqual(result.returncode, 0, result.stderr)
                models = json.loads(result.stdout)["provider"]["models"]
                self.assertNotIn(hidden, models)
                self.assertIn(self.DEFAULT, models)
        result, _ = self.run_cli("opencode")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(hidden, (self.conf / "opencode.models").read_text())

    def test_hermes_provider_block_parses_under_bash_and_zsh(self):
        block = next(b for b in re.findall(r"```bash\n(.*?)```", full_skill(), flags=re.DOTALL)
                     if 'env, old, old_effort, model, effort, profile' in b)
        for shell in ("/bin/bash", "/bin/zsh"):
            with self.subTest(shell=shell):
                result = subprocess.run([shell, "-n"], input=block, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_coding_cli_replacement_block_runs_under_bash_and_zsh_on_fresh_and_update_paths(self):
        shells = [s for s in ("/bin/bash", "/bin/zsh") if Path(s).exists()]
        self.assertEqual(shells, ["/bin/bash", "/bin/zsh"])
        public = "vendor/public-chat"
        self.rows.append({"model_name": public, "model_info": {"mode": "chat"},
                          "litellm_params": {"tags": []}})
        self.routes[self.INFO_URL] = {"body": json.dumps({"data": self.rows}).encode().hex()}
        self.routes[self.MODELS_URL] = {"body": json.dumps({"data": [
            {"id": r["model_name"], "mode": r["model_info"].get("mode")} for r in self.rows
        ]}).encode().hex()}
        routes_path = self.home / "routes.json"
        routes_path.write_text(json.dumps(self.routes))
        requests_path = self.home / "requests.json"
        wrapper = self.home / "python3"
        # Only urllib HTTPS is replaced; the final block and both shells stay unchanged.
        wrapper.write_text("#!" + sys.executable + "\n" + """import os, sys
code = sys.stdin.read()
path = %r
open(path, 'w').write(code)
args = sys.argv[1:]
if args and args[0] == '-':
    args = args[1:]
os.execv(sys.executable, [sys.executable, '-I', '-c', %r, %r, path, %r] + args)
""" % (str(self.home / "stdin-model-block.py"), FAKE_GATEWAY, str(routes_path), str(requests_path)))
        wrapper.chmod(0o755)
        base = self.cli_block.replace("CLI=\n", "CLI=codex\n", 1).replace("MODE=\n", "MODE=default\n", 1)
        (self.conf / "codex.key").write_text("sk-fake\n")
        for shell in shells:
            for case in ("missing", "tee", "non-tee", "update"):
                with self.subTest(shell=shell, case=case):
                    block = base
                    if case == "update":
                        (self.conf / "codex.model").write_text("z-ai/glm-5.3-tee\n")
                        (self.conf / "codex.effort").write_text("medium\n")
                        expected_model, expected_effort = "z-ai/glm-5.3-tee", "medium"
                    else:
                        (self.conf / "codex.model").unlink(missing_ok=True)
                        (self.conf / "codex.effort").unlink(missing_ok=True)
                        expected_model = public if case == "non-tee" else self.DEFAULT
                        expected_effort = "max" if case == "non-tee" else "high"
                        if case != "missing":
                            block = block.replace("MODEL=\n", "MODEL=" + expected_model + "\n", 1)
                            block = block.replace("EFFORT=\n", "EFFORT=" + expected_effort + "\n", 1)
                    result = subprocess.run([shell, "-c", block], capture_output=True, text=True,
                                            env={"HOME": str(self.home), "PATH": str(self.home) + ":/usr/bin:/bin"})
                    if case == "missing":
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("ask the user", result.stderr)
                        continue
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("codex model: " + expected_model, result.stdout)
                    self.assertEqual((self.conf / "codex.model").read_text().strip(), expected_model)
                    self.assertEqual((self.conf / "codex.effort").read_text().strip(), expected_effort)


class UserSelectedModelCatalogTest(unittest.TestCase):
    """Model choice comes only from explicit answers and stored choices, with live catalogs."""

    TEE = "moonshotai/kimi-k3.1-pro-tee"
    TEE_ALT = "moonshotai/kimi-k3-tee"
    TEE_FAST = "z-ai/glm-5.3-flash-tee"
    NON_TEE = "openai/gpt-public-chat"
    NON_TEE_ALT = "community/small-public-chat"
    QWEN = "vendor/not-active-yet-tee"  # a made-up id: stands in for a model not active yet for a CLI
    EMBEDDING = "sentence-transformers/all-minilm-l6-v2-tee"
    TEE_ROWS = [TEE, TEE_ALT, TEE_FAST, QWEN, "vendor/another-chat-tee"]
    CHAT = TEE_ROWS + [NON_TEE, NON_TEE_ALT]
    MODELS_URL = "https://llm.kubetee.ai/v1/models?include_metadata=true"
    INFO_URL = "https://llm.kubetee.ai/v1/model/info"

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.cli_block = next(b for b in re.findall(r"```bash\n(.*?)```", cls.doc, flags=re.DOTALL)
                             if 'NEEDS_FAST = {"claude-code", "opencode"}' in b)
        match = re.search(r"python3 - .*?<<'EOF'\n(.*?)\nEOF\n", cls.cli_block, flags=re.DOTALL)
        assert match is not None
        cls.cli_script = (match.group(1) + "\n").replace("NOT_ACTIVE_YET = {}", NOT_ACTIVE_FIXTURE % (cls.QWEN, cls.QWEN))
        assert cls.QWEN in cls.cli_script
        cls.hermes_script = heredoc(
            cls.doc, 'python3 - "$ENV_FILE" "$OLD" "$OLDEFFORT" "$MODEL" "$EFFORT" "$PROFILE" <<\'EOF\'')

    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        self.conf = self.home / ".config" / "kubetee"
        self.conf.mkdir(parents=True)
        self.keydir = self.home / ".config" / "kubetee-onboarding"
        self.rows = []
        for name in self.CHAT:
            self.rows.append({
                "model_name": name,
                "model_info": {"mode": None if name == self.TEE else "chat",
                               "custom_tags": ["tee"] if name.endswith("-tee") else [],
                               "max_input_tokens": 100000, "max_output_tokens": 1000,
                               "supports_vision": False,
                               "supported_reasoning_efforts": ["low", "medium", "high", "max"]},
                "litellm_params": {"tags": []},
            })
        self.rows.append({"model_name": self.EMBEDDING,
                          "model_info": {"mode": "embedding", "custom_tags": ["tee"]},
                          "litellm_params": {"tags": ["tee"]}})
        self.refresh_routes()
        self.cli_script_path = self.home / "select-cli-model.py"
        self.cli_script_path.write_text(self.cli_script)
        self.hermes_script_path = self.home / "select-hermes-model.py"
        self.hermes_script_path.write_text(self.hermes_script)

    def refresh_routes(self):
        self.routes = {
            self.MODELS_URL: {"body": json.dumps({"data": [
                {"id": r["model_name"], "mode": r["model_info"].get("mode")} for r in self.rows
            ]}).encode().hex()},
            self.INFO_URL: {"body": json.dumps({"data": self.rows}).encode().hex()},
        }

    def run_cli(self, cli="codex", model="", effort="", mode="default", policy="", fast=""):
        (self.conf / (cli + ".key")).write_text("sk-fake\n")
        return run_with_gateway(self.cli_script_path, self.routes,
                                (cli, str(self.keydir), model, effort, mode, fast), home=self.home)

    def test_fresh_setup_rejects_missing_user_answers_without_writing_a_choice(self):
        for cli in ("claude-code", "codex", "opencode", "kimi-code"):
            with self.subTest(cli=cli, missing="model and effort"):
                result, _ = self.run_cli(cli)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ask the user", result.stderr.lower())
                self.assertFalse((self.conf / (cli + ".model")).exists())
            with self.subTest(cli=cli, missing="effort"):
                result, _ = self.run_cli(cli, self.TEE)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("EFFORT", result.stderr)
        for cli in ("claude-code", "opencode"):
            with self.subTest(cli=cli, missing="fast"):
                # No fast/small answer: the same model as the main model (the form says so).
                result, _ = self.run_cli(cli, self.TEE, "high")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((self.conf / (cli + ".fast")).read_text().strip(), self.TEE)

    def test_relaxed_catalog_is_every_and_only_chat_row_and_accepts_non_tee_answers(self):
        for cli in ("claude-code", "codex", "opencode", "kimi-code"):
            with self.subTest(cli=cli):
                result, seen = self.run_cli(cli, self.NON_TEE, "medium", fast=self.NON_TEE_ALT)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(set((self.conf / (cli + ".models")).read_text().split()), set(self.CHAT))
                self.assertNotIn(self.EMBEDDING, (self.conf / (cli + ".models")).read_text())
                self.assertEqual((self.conf / (cli + ".model")).read_text().strip(), self.NON_TEE)
                self.assertEqual([r["url"] for r in seen], [self.MODELS_URL, self.INFO_URL])
                if cli in ("claude-code", "opencode"):
                    self.assertEqual((self.conf / (cli + ".fast")).read_text().strip(), self.NON_TEE_ALT)

    def test_strict_catalog_is_every_and_only_tee_chat_row(self):
        for cli in ("claude-code", "codex", "opencode", "kimi-code"):
            with self.subTest(cli=cli):
                result, _ = self.run_cli(cli, self.TEE, "max", mode="kubetee", policy="strict",
                                         fast=self.TEE_FAST)
                self.assertEqual(result.returncode, 0, result.stderr)
                ids = set((self.conf / (cli + ".models")).read_text().split())
                self.assertEqual(ids, set(self.TEE_ROWS))
                self.assertIn(self.QWEN, ids)  # not active yet for two CLIs: still in the catalog
                self.assertNotIn(self.NON_TEE, ids)
                self.assertNotIn(self.EMBEDDING, ids)

    def test_strict_rejects_non_tee_main_fast_and_stored_models(self):
        for field, main, fast in (("main", self.NON_TEE, self.TEE_FAST),
                                  ("fast", self.TEE, self.NON_TEE)):
            with self.subTest(field=field):
                result, _ = self.run_cli("opencode", main, "high", mode="kubetee", fast=fast)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ending in -tee", result.stderr)
        (self.conf / "codex.model").write_text(self.NON_TEE + "\n")
        (self.conf / "codex.effort").write_text("high\n")
        result, _ = self.run_cli("codex", mode="kubetee", policy="strict")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.conf / "codex.model").read_text().strip(), self.NON_TEE)

    def test_the_model_not_active_yet_is_refused_for_claude_code_and_codex(self):
        """S3: refused as main and as fast/small model, stored or answered; kept in the catalog."""
        for cli, field, main, fast in (("claude-code", "MODEL", self.QWEN, self.TEE_FAST),
                                       ("claude-code", "FAST", self.TEE, self.QWEN),
                                       ("codex", "MODEL", self.QWEN, ""),
                                       ("codex", "FAST", self.TEE, self.QWEN)):
            with self.subTest(cli=cli, field=field):
                result, _ = self.run_cli(cli, main, "high", mode="kubetee", policy="strict", fast=fast)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("%s %s is not active yet for %s" % (field, self.QWEN, cli), result.stderr)
                self.assertFalse((self.conf / (cli + ".model")).exists())
        (self.conf / "codex.model").write_text(self.QWEN + "\n")
        (self.conf / "codex.effort").write_text("high\n")
        stored, _ = self.run_cli("codex")
        self.assertNotEqual(stored.returncode, 0)
        self.assertIn("not active yet for codex", stored.stderr)
        ok, _ = self.run_cli("codex", self.TEE, "high")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn(self.QWEN, (self.conf / "codex.models").read_text().split())
        for cli in ("opencode", "kimi-code"):
            with self.subTest(cli=cli, field="other CLIs"):
                result, _ = self.run_cli(cli, self.QWEN, "high", fast=self.QWEN)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_model_choices_mark_the_model_not_active_yet(self):
        """S3: the list the user picks from says which model is not active yet for this CLI."""
        result = run_model_choices(self.home, self.CHAT + [self.EMBEDDING],
                                   "codex:strict claude-code:default opencode:strict kimi-code:default hermes:strict",
                                   self.QWEN, not_active=self.QWEN)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        for agent, marked in (("codex strict", True), ("claude-code default", True), ("opencode strict", False),
                              ("kimi-code default", False), ("hermes strict", False)):
            with self.subTest(agent=agent):
                i = next(n for n, l in enumerate(lines) if l.startswith(agent + ": "))
                listed = lines[i].split(": ", 1)[1].split()
                notes = []
                for l in lines[i + 1:]:
                    if not l.startswith("  "):
                        break
                    notes.append(l)
                self.assertEqual(self.QWEN in listed, not marked)
                self.assertEqual(any("%s: not active yet for " % self.QWEN in l for l in notes), marked)
                self.assertTrue(any(("MODEL %s: NOT eligible" % self.QWEN if marked else
                                     "MODEL %s: eligible" % self.QWEN) in l for l in notes), notes)

    def test_relaxed_non_tee_models_get_no_tee_tag_warning(self):
        """N3: the tee-tag report is only for -tee ids."""
        result, _ = self.run_cli("codex", self.NON_TEE, "high")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("tee tag", result.stdout)
        hermes, _ = self.run_hermes(model=self.NON_TEE, effort="high")
        self.assertEqual(hermes.returncode, 0, hermes.stderr)
        self.assertNotIn("tee tag", hermes.stderr)

    def test_update_preserves_answers_and_refuses_a_disappeared_stored_model(self):
        first, _ = self.run_cli("opencode", self.NON_TEE, "medium", fast=self.NON_TEE_ALT)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.rows.append({"model_name": "vendor/future-public-chat",
                          "model_info": {"mode": "chat"}, "litellm_params": {"tags": []}})
        self.refresh_routes()
        second, _ = self.run_cli("opencode")
        self.assertEqual(second.returncode, 0, second.stderr)
        for suffix, expected in (("model", self.NON_TEE), ("effort", "medium"), ("fast", self.NON_TEE_ALT)):
            self.assertEqual((self.conf / ("opencode." + suffix)).read_text().strip(), expected)
        self.assertIn("vendor/future-public-chat", (self.conf / "opencode.models").read_text())
        self.rows = [r for r in self.rows if r["model_name"] != self.NON_TEE]
        self.refresh_routes()
        third, _ = self.run_cli("opencode")
        self.assertNotEqual(third.returncode, 0)
        self.assertIn("ask the user for a new MODEL", third.stderr)
        self.assertEqual((self.conf / "opencode.model").read_text().strip(), self.NON_TEE)

    def run_hermes(self, profile="work", current=None, old_effort=None, model="", effort=""):
        env = self.home / ".env"
        env.write_text("KUBETEE_API_KEY=sk-fake\n")
        old = ({"provider": "custom:kubetee", "default": current} if current is not None
               else {"provider": "openrouter", "default": "openai/old"})
        args = (str(env), json.dumps(old), json.dumps(old_effort), model, effort, profile)
        return run_with_gateway(self.hermes_script_path, self.routes, args, home=self.home)

    def test_hermes_fresh_answers_and_strict_relaxed_catalog_split(self):
        for profile, selected, expected in (("work", self.NON_TEE, self.CHAT),
                                            ("kubetee-tee", self.TEE, self.TEE_ROWS)):
            with self.subTest(profile=profile):
                result, seen = self.run_hermes(profile, model=selected, effort="high")
                self.assertEqual(result.returncode, 0, result.stderr)
                provider = json.loads(result.stdout)
                self.assertEqual(provider["model"], selected)
                self.assertEqual(provider["effort"], "high")
                self.assertEqual(set(provider["provider"]["models"]), set(expected))
                self.assertNotIn(self.EMBEDDING, provider["provider"]["models"])
                self.assertEqual([r["url"] for r in seen], [self.MODELS_URL, self.INFO_URL])
        missing, _ = self.run_hermes()
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("ask the user", missing.stderr.lower())
        no_effort, _ = self.run_hermes(model=self.TEE)
        self.assertNotEqual(no_effort.returncode, 0)
        self.assertIn("EFFORT", no_effort.stderr)

    def test_hermes_update_keeps_choice_and_explicit_override_wins(self):
        kept, _ = self.run_hermes(current=self.NON_TEE, old_effort="medium")
        self.assertEqual(kept.returncode, 0, kept.stderr)
        provider = json.loads(kept.stdout)
        self.assertEqual((provider["model"], provider["effort"]), (self.NON_TEE, "medium")
                         )
        changed, _ = self.run_hermes(current=self.TEE, old_effort="high",
                                    model=self.NON_TEE_ALT, effort="max")
        self.assertEqual(changed.returncode, 0, changed.stderr)
        provider = json.loads(changed.stdout)
        self.assertEqual((provider["model"], provider["effort"]), (self.NON_TEE_ALT, "max"))
        refused, _ = self.run_hermes("kubetee-tee", current=self.NON_TEE, old_effort="high")
        self.assertNotEqual(refused.returncode, 0)


class HubSyncScriptTest(unittest.TestCase):
    """Run the shared Hub sync script from SKILL.md against a fake gateway, without network."""

    CATALOG = "https://llm.kubetee.ai/public/skill_hub"
    NAME = "kubetee-model-discovery"
    KEY = "sk-testonly0123456789"

    @classmethod
    def setUpClass(cls):
        doc = full_skill()
        cls.script = heredoc(doc, 'cat > "$HOME/.config/kubetee/kubetee-hub-sync.py" <<\'EOF\'')

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        (self.home / "scripts").mkdir()
        (self.home / "scripts" / "kubetee-hub-sync.py").write_text(self.script, encoding="utf-8")
        self.hub = self.home / "skills" / "kubetee-hub"
        # A Hermes profile .env holds the key as a line; a coding CLI key file holds it alone.
        self.keyfile = self.home / ".env"
        self.keyfile.write_text("OTHER=1\nKUBETEE_API_KEY=%s\n" % self.KEY)
        self.routes = {}

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def plugin(files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path, body in files.items():
                # A fixed timestamp: the same files must give the same archive digest.
                info = zipfile.ZipInfo(path, date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, body)
        return buf.getvalue()

    def good(self, name=NAME, extra=None):
        files = {
            ".claude-plugin/plugin.json": '{"name": "%s"}' % name,
            "skills/%s/SKILL.md" % name: "---\nname: %s\n---\n" % name,
            "skills/%s/scripts/tool.py" % name: "print(1)\n",
        }
        files.update(extra or {})
        return self.plugin(files)

    def entry(self, name, data, enabled=True, scanned=True):
        digest = hashlib.sha256(data).hexdigest()
        url = "https://llm.kubetee.ai/claude-code/plugins/%s/archive/%s.zip" % (name, digest)
        self.routes[url] = {"body": data.hex()}
        return {"name": name, "version": "0.1.0", "enabled": enabled, "security_scan_passed": scanned,
                "source": {"source": "archive", "url": url, "sha256": digest}}

    def catalog(self, entries, count=None):
        body = {"plugins": entries, "count": len(entries) if count is None else count}
        self.routes[self.CATALOG] = {"body": json.dumps(body).encode().hex()}

    def publish(self, *names, disabled=()):
        self.catalog([self.entry(n, self.good(n)) for n in names]
                     + [self.entry(n, self.good(n), enabled=False) for n in disabled])

    def run_sync(self, keyfile=None, *extra):
        return run_with_gateway(self.home / "scripts" / "kubetee-hub-sync.py", self.routes,
                                (str(self.hub), str(keyfile or self.keyfile), *extra))

    def assertRefused(self, result, message):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_installs_the_skill_directory_and_sends_the_key_only_with_archives(self):
        self.publish(self.NAME)
        result, seen = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        skill = self.hub / self.NAME
        self.assertTrue((skill / "SKILL.md").is_file())
        self.assertTrue((skill / "scripts" / "tool.py").is_file())
        self.assertFalse((skill / ".claude-plugin").exists())
        self.assertTrue((skill / ".hub-digest").read_text().startswith("sha256:"))
        self.assertIn("installed %s 0.1.0 sha256:" % self.NAME, result.stdout)
        self.assertNotIn(self.KEY, result.stdout + result.stderr)
        self.assertEqual(seen[0]["url"], self.CATALOG)
        self.assertNotIn("Authorization", seen[0]["headers"])
        self.assertEqual([r["headers"].get("Authorization") for r in seen[1:]], ["Bearer " + self.KEY])
        # A second run with nothing new changes nothing and prints nothing.
        again, _ = self.run_sync()
        self.assertEqual((again.returncode, again.stdout), (0, ""))

    def test_a_digest_mismatch_installs_nothing(self):
        entry = self.entry(self.NAME, self.good())
        self.routes[entry["source"]["url"]] = {"body": (self.good() + b"tampered").hex()}
        self.catalog([entry])
        result, _ = self.run_sync()
        self.assertRefused(result, "digest mismatch")
        self.assertFalse((self.hub / self.NAME).exists())

    def test_refuses_archives_with_other_or_unsafe_members(self):
        n = self.NAME
        cases = {
            # Outside the skill's own directory: the allowlist refuses these.
            "hooks/hooks.json", "skills/other/SKILL.md", ".mcp.json",
            # Inside it, so only the path checks refuse these.
            "skills/%s/../../evil" % n, "skills/%s/a\\b" % n, "skills/%s/C:/x" % n,
        }
        for extra in sorted(cases):
            with self.subTest(extra=extra):
                self.routes.clear()
                self.catalog([self.entry(n, self.good(extra={extra: "x"}))])
                result, _ = self.run_sync()
                self.assertRefused(result, "unsafe or incomplete archive")
                self.assertFalse((self.hub / n).exists())
                self.assertFalse((self.home / "evil").exists())

    def test_refuses_an_archive_that_expands_past_64_mib(self):
        self.catalog([self.entry(self.NAME, self.good(extra={
            "skills/%s/big.bin" % self.NAME: b"\0" * (64 * 1024 * 1024 + 1)}))])
        result, _ = self.run_sync()
        self.assertRefused(result, "unsafe or incomplete archive")
        self.assertFalse((self.hub / self.NAME).exists())

    def test_refuses_bad_skill_names(self):
        for name in ("../x", "a/b", "Upper", "-x", 5, None):
            with self.subTest(name=name):
                self.routes.clear()
                entry = self.entry(str(name), self.good(str(name)))
                entry["name"] = name
                self.catalog([entry])
                result, seen = self.run_sync()
                self.assertRefused(result, "refused skill name")
                self.assertEqual([r["url"] for r in seen], [self.CATALOG])

    def test_refuses_malformed_catalog_entries_before_downloading(self):
        def bad_digest(e):
            e["source"]["sha256"] = e["source"]["sha256"].upper()
            e["source"]["url"] = e["source"]["url"].rsplit("/", 1)[0] + "/" + e["source"]["sha256"] + ".zip"
            self.routes[e["source"]["url"]] = {"body": self.good().hex()}
        mutations = {
            "uppercase digest": bad_digest,
            "null digest": lambda e: e["source"].update(sha256=None),
            "no source": lambda e: e.pop("source"),
            "not an archive": lambda e: e["source"].update(source="github"),
            "url off the public path": lambda e: e["source"].update(
                url="https://example.com/" + e["source"]["sha256"] + ".zip"),
            # The version is printed: a newline or an escape would forge output lines.
            "version with a newline": lambda e: e.update(version="0.1.0\ninstalled evil 9 sha256:0"),
            "version with an ANSI escape": lambda e: e.update(version="0.1.0\x1b[2K"),
            "empty version": lambda e: e.update(version=""),
            "overlong version": lambda e: e.update(version="1" * 33),
            "null version": lambda e: e.update(version=None),
            "numeric version": lambda e: e.update(version=1),
        }
        for label, mutate in mutations.items():
            with self.subTest(label):
                self.routes.clear()
                entry = self.entry(self.NAME, self.good())
                mutate(entry)
                self.catalog([entry])
                result, seen = self.run_sync()
                self.assertRefused(result, "refused catalog entry")
                self.assertEqual([r["url"] for r in seen], [self.CATALOG])

    def test_a_broken_archive_fails_cleanly_and_keeps_the_installed_copy(self):
        n = self.NAME
        self.publish(n)
        self.assertEqual(self.run_sync()[0].returncode, 0)
        installed = (self.hub / n / ".hub-digest").read_text()

        def corrupt_deflate():
            data = bytearray(self.good(extra={"skills/%s/notes.md" % n: "kubetee " * 4096}))
            info = zipfile.ZipFile(io.BytesIO(bytes(data))).getinfo("skills/%s/notes.md" % n)
            start = info.header_offset + 30 + len(info.filename.encode())
            for i in range(start + 8, start + 24):
                data[i] ^= 0xFF
            return bytes(data)

        cases = {
            # A file, then a file below it: makedirs raises FileExistsError.
            "file then path below it": self.good(extra={
                "skills/%s/a" % n: "x", "skills/%s/a/b" % n: "y"}),
            # A file below a path, then that path as a file: IsADirectoryError.
            "path below then file": self.good(extra={
                "skills/%s/a/b" % n: "y", "skills/%s/a" % n: "x"}),
            "corrupt deflate stream": corrupt_deflate(),
        }
        for label, data in cases.items():
            with self.subTest(label):
                self.routes.clear()
                self.catalog([self.entry(n, data)])
                result, _ = self.run_sync()
                self.assertRefused(result, "unreadable archive")
                self.assertEqual(sorted(p.name for p in self.hub.iterdir()), [n])
                self.assertEqual((self.hub / n / ".hub-digest").read_text(), installed)

    def test_refuses_an_archive_with_duplicate_members(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive, warnings.catch_warnings():
            warnings.simplefilter("ignore")  # zipfile warns on the duplicate name we want
            archive.writestr("skills/%s/SKILL.md" % self.NAME, "---\nname: x\n---\n")
            archive.writestr("skills/%s/SKILL.md" % self.NAME, "second")
        self.catalog([self.entry(self.NAME, buf.getvalue())])
        result, _ = self.run_sync()
        self.assertRefused(result, "unsafe or incomplete archive")
        self.assertFalse(self.hub.joinpath(self.NAME).exists())

    def test_refuses_a_malformed_catalog(self):
        bodies = {
            "the Hub catalog is incomplete": [json.dumps({"plugins": [], "count": 1}),
                                              json.dumps({"plugins": ["x"], "count": 1}),
                                              json.dumps([])],
            "the Hub catalog is not JSON": ["<html>"],
            "the Hub lists no skills": [json.dumps({"plugins": [], "count": 0})],
        }
        for message, variants in bodies.items():
            for body in variants:
                with self.subTest(body=body):
                    self.routes = {self.CATALOG: {"body": body.encode().hex()}}
                    result, _ = self.run_sync()
                    self.assertRefused(result, message)

    def test_disabled_skills_are_not_installed_and_are_removed(self):
        self.publish(self.NAME, disabled=("kubetee-gateway-quickstart",))
        result, seen = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.hub / "kubetee-gateway-quickstart").exists())
        self.assertNotIn("kubetee-gateway-quickstart", "".join(r["url"] for r in seen))
        self.routes.clear()
        self.publish(disabled=(self.NAME,))
        result, _ = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("removed %s" % self.NAME, result.stdout)
        self.assertFalse((self.hub / self.NAME).exists())

    OTHER = "kubetee-gateway-quickstart"
    # Not exactly true: the key absent, false, null, a string, a number.
    UNSCANNED = ("absent", False, None, "true", 1)

    def unscanned(self, name, data, scanned):
        entry = self.entry(name, data, scanned=scanned)
        if scanned == "absent":
            del entry["security_scan_passed"]
        return entry

    def test_unscanned_skills_are_not_installed(self):
        for scanned in self.UNSCANNED:
            with self.subTest(scanned=scanned):
                self.routes.clear()
                shutil.rmtree(self.hub, ignore_errors=True)
                self.catalog([self.unscanned(self.NAME, self.good(), scanned)])
                result, seen = self.run_sync()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse((self.hub / self.NAME).exists())
                self.assertEqual([r["url"] for r in seen], [self.CATALOG])
                self.assertEqual(result.stdout, "skipped %s: its security scan has not passed, "
                                 "so it is not installed\n" % self.NAME)

    def test_a_mixed_catalog_installs_only_the_scanned_skill(self):
        self.catalog([self.entry(self.NAME, self.good()),
                      self.unscanned(self.OTHER, self.good(self.OTHER), False)])
        result, seen = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.hub / self.NAME / "SKILL.md").is_file())
        self.assertFalse((self.hub / self.OTHER).exists())
        self.assertIn("installed %s 0.1.0" % self.NAME, result.stdout)
        self.assertIn("skipped %s:" % self.OTHER, result.stdout)
        self.assertNotIn(self.OTHER, "".join(r["url"] for r in seen))

    def test_an_installed_skill_that_loses_its_scan_stays_and_is_not_updated(self):
        self.publish(self.NAME)
        self.assertEqual(self.run_sync()[0].returncode, 0)
        installed = (self.hub / self.NAME / ".hub-digest").read_text()
        newer = self.good(extra={"skills/%s/new.md" % self.NAME: "newer"})
        for scanned in self.UNSCANNED:
            with self.subTest(scanned=scanned):
                self.routes.clear()
                self.catalog([self.unscanned(self.NAME, newer, scanned)])
                result, seen = self.run_sync()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((self.hub / self.NAME / ".hub-digest").read_text(), installed)
                self.assertFalse((self.hub / self.NAME / "new.md").exists())
                self.assertEqual([r["url"] for r in seen], [self.CATALOG])
                self.assertEqual(result.stdout, "kept %s unchanged: its security scan has not "
                                 "passed, so it is not updated\n" % self.NAME)
                self.assertNotIn("no longer offered", result.stdout)

    def test_errors_keep_an_installed_unscanned_skill(self):
        self.publish(self.NAME, self.OTHER)
        self.assertEqual(self.run_sync()[0].returncode, 0)
        kept = {n: (self.hub / n / ".hub-digest").read_text() for n in (self.NAME, self.OTHER)}
        broken = self.entry(self.OTHER, self.good(self.OTHER, extra={"skills/%s/x" % self.OTHER: "1"}))
        self.routes[broken["source"]["url"]] = {"body": b"not a zip".hex()}
        cases = {
            "catalog not JSON": lambda: self.routes.__setitem__(
                self.CATALOG, {"body": b"<html>".hex()}),
            "catalog unreachable": lambda: self.routes.__setitem__(
                self.CATALOG, {"unreachable": True}),
            "another skill's archive is broken": lambda: self.catalog(
                [self.unscanned(self.NAME, self.good(), False), broken]),
        }
        for label, setup in cases.items():
            with self.subTest(label):
                setup()
                result, _ = self.run_sync()
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("removed", result.stdout)
                for n, digest in kept.items():
                    self.assertEqual((self.hub / n / ".hub-digest").read_text(), digest)

    def test_one_refused_entry_does_not_stop_the_others_and_removes_nothing(self):
        self.publish(self.NAME, "kubetee-model-discovery")
        self.assertEqual(self.run_sync()[0].returncode, 0)
        self.routes.clear()
        bad = self.entry(self.OTHER, self.good(self.OTHER))
        bad["version"] = "0.1.0\ninstalled evil"
        # model-discovery is dropped from the catalog, but this run refuses an entry.
        self.catalog([bad, self.entry(self.NAME, self.good(extra={"skills/%s/n.md" % self.NAME: "n"}))])
        result, _ = self.run_sync()
        self.assertRefused(result, "%s: refused catalog entry" % self.OTHER)
        self.assertIn("nothing removed", result.stderr)
        self.assertIn("updated %s 0.1.0" % self.NAME, result.stdout)
        self.assertNotIn("evil", result.stdout)
        self.assertTrue((self.hub / "kubetee-model-discovery" / "SKILL.md").is_file())
        self.assertFalse((self.hub / self.OTHER).exists())

    def test_refuses_case_colliding_members_and_clears_a_stale_temp_dir(self):
        n = self.NAME
        stale = self.hub / ("." + n + ".new")
        stale.mkdir(parents=True)
        (stale / "leftover").write_text("x")
        self.catalog([self.entry(n, self.good(extra={
            "skills/%s/Notes.md" % n: "a", "skills/%s/notes.md" % n: "b"}))])
        result, _ = self.run_sync()
        self.assertRefused(result, "unsafe or incomplete archive")
        self.assertFalse(stale.exists())
        self.assertFalse((self.hub / n).exists())

    DROPPED = "kubetee-attestation-verification"

    def test_enabled_must_be_exactly_true_or_false(self):
        # Each value of "enabled" for a skill that is installed and one that is not.
        for value in ("absent", None, 0, 1, "true", "false", True, False):
            for installed in (True, False):
                with self.subTest(enabled=value, installed=installed):
                    self.routes.clear()
                    shutil.rmtree(self.hub, ignore_errors=True)
                    # A skill dropped from the catalog: removed only on a clean run.
                    if installed:
                        self.publish(self.NAME, self.DROPPED)
                    else:
                        self.publish(self.DROPPED)
                    self.assertEqual(self.run_sync()[0].returncode, 0)
                    before = {p.name: (p / ".hub-digest").read_text() for p in self.hub.iterdir()}
                    self.routes.clear()
                    entry = self.entry(self.NAME, self.good(extra={"skills/%s/n.md" % self.NAME: "n"}))
                    if value == "absent":
                        del entry["enabled"]
                    else:
                        entry["enabled"] = value
                    self.catalog([entry])
                    result, seen = self.run_sync()
                    self.assertNotIn("Traceback", result.stderr)
                    after = {p.name: (p / ".hub-digest").read_text() for p in self.hub.iterdir()}
                    # Identity, not ==: 1 == True and 0 == False, and both must be refused.
                    if value is not True and value is not False:
                        self.assertRefused(result, "%s: refused catalog entry (enabled is neither "
                                           "true nor false)" % self.NAME)
                        self.assertIn("nothing removed", result.stderr)
                        self.assertEqual(after, before)  # nothing installed, updated or removed
                        self.assertEqual([r["url"] for r in seen], [self.CATALOG])
                    elif value is True:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertIn(("updated %s" if installed else "installed %s") % self.NAME,
                                      result.stdout)
                        self.assertEqual(sorted(after), [self.NAME])
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(after, {})
                        if installed:
                            self.assertIn("removed %s" % self.NAME, result.stdout)
                        self.assertEqual([r["url"] for r in seen], [self.CATALOG])

    def test_an_unreachable_archive_refuses_that_entry_only(self):
        self.publish(self.DROPPED)
        self.assertEqual(self.run_sync()[0].returncode, 0)
        self.routes.clear()
        down = self.entry(self.OTHER, self.good(self.OTHER))
        self.routes[down["source"]["url"]] = {"unreachable": True}
        gone = self.entry(self.NAME, self.good())
        self.routes[gone["source"]["url"]] = {"status": 503}
        fine = self.entry("kubetee-request-troubleshooting", self.good("kubetee-request-troubleshooting"))
        self.catalog([down, gone, fine])
        result, _ = self.run_sync()
        self.assertRefused(result, "%s: cannot reach the Hub" % self.OTHER)
        self.assertIn("%s: the Hub answered HTTP 503" % self.NAME, result.stderr)
        self.assertIn("2 catalog entries refused; nothing removed", result.stderr)
        self.assertIn("installed kubetee-request-troubleshooting", result.stdout)
        # DROPPED left the catalog, but this run had errors.
        self.assertTrue((self.hub / self.DROPPED / "SKILL.md").is_file())

    def test_a_current_skill_is_not_downloaded_again(self):
        self.publish(self.NAME, self.OTHER)
        result, seen = self.run_sync()
        self.assertEqual(len(seen), 3, seen)
        again, seen = self.run_sync()
        self.assertEqual((again.returncode, again.stdout), (0, ""))
        self.assertEqual([r["url"] for r in seen], [self.CATALOG])

    def test_an_interrupted_install_is_cleaned_up_silently(self):
        self.publish(self.NAME)
        self.assertEqual(self.run_sync()[0].returncode, 0)
        stale = self.hub / ("." + self.NAME + ".new")
        stale.mkdir()
        (stale / ".hub-digest").write_text("sha256:" + "0" * 64)
        result, _ = self.run_sync()
        self.assertEqual((result.returncode, result.stdout), (0, ""))
        self.assertFalse(stale.exists())
        self.assertTrue((self.hub / self.NAME / "SKILL.md").is_file())

    def test_removes_only_its_own_skills_the_hub_drops(self):
        self.publish(self.NAME, "kubetee-gateway-quickstart")
        self.assertEqual(self.run_sync()[0].returncode, 0)
        mine = self.hub / "my-own-skill"
        mine.mkdir()
        (mine / "SKILL.md").write_text("---\nname: my-own-skill\n---\n")
        self.routes.clear()
        self.publish(self.NAME)
        result, _ = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "removed kubetee-gateway-quickstart (no longer offered by the Hub, or disabled)\n")
        self.assertFalse((self.hub / "kubetee-gateway-quickstart").exists())
        self.assertTrue((mine / "SKILL.md").is_file())
        self.assertTrue((self.hub / self.NAME / "SKILL.md").is_file())

    def test_touches_only_its_skills_directory_and_ignores_a_third_argument(self):
        """No move of Hub skills out of skills/kubetee/ (a layout before the first release). A 1.4.0
        Hermes profile script still passes a third directory: it is ignored, never touched."""
        other = self.home / "skills" / "kubetee" / self.NAME
        other.mkdir(parents=True)
        (other / "SKILL.md").write_text("not the Hub's\n")
        self.publish(self.NAME)
        for extra in ((), (str(self.home / "skills" / "kubetee"),)):
            with self.subTest(extra=extra):
                result, _ = self.run_sync(None, *extra)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("moved", result.stdout)
                self.assertTrue((self.hub / self.NAME / "SKILL.md").is_file())
                self.assertEqual((other / "SKILL.md").read_text(), "not the Hub's\n")
        result, _ = run_with_gateway(self.home / "scripts" / "kubetee-hub-sync.py", self.routes, (str(self.hub),))
        self.assertRefused(result, "usage: kubetee-hub-sync.py <skills dir> <key file>")

    def test_does_not_follow_redirects(self):
        self.publish(self.NAME)
        elsewhere = "https://llm.kubetee.ai/elsewhere"
        self.routes[elsewhere] = self.routes[self.CATALOG]
        self.routes[self.CATALOG] = {"status": 302, "headers": {"Location": elsewhere}}
        result, seen = self.run_sync()
        self.assertRefused(result, "the Hub answered HTTP 302")
        self.assertEqual([r["url"] for r in seen], [self.CATALOG])

    def test_reports_an_unreachable_hub_cleanly(self):
        self.routes[self.CATALOG] = {"unreachable": True}
        result, _ = self.run_sync()
        self.assertRefused(result, "cannot reach the Hub")

    def test_reads_a_plain_key_file_and_refuses_a_file_without_a_key(self):
        self.publish(self.NAME)
        plain = self.home / "codex.key"
        plain.write_text(self.KEY + "\n")
        result, seen = self.run_sync(plain)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(seen[1]["headers"].get("Authorization"), "Bearer " + self.KEY)
        for text, message in (("KUBETEE_API_KEY=\n", "holds no sk- key"), ("not a key\n", "holds no sk- key")):
            with self.subTest(text=text):
                plain.write_text(text)
                result, seen = self.run_sync(plain)
                self.assertRefused(result, message)
                self.assertEqual(seen, [])
        result, seen = self.run_sync(self.home / "missing.key")
        self.assertRefused(result, "cannot read the key file")

    def test_a_refused_key_installs_and_removes_nothing(self):
        self.publish(self.NAME, self.OTHER)
        self.assertEqual(self.run_sync()[0].returncode, 0)
        before = sorted(p.name for p in self.hub.iterdir())
        self.routes.clear()
        entries = [self.entry(n, self.good(n, extra={"skills/%s/x.md" % n: "x"})) for n in (self.NAME,)]
        for e in entries:
            self.routes[e["source"]["url"]] = {"status": 401}
        self.catalog(entries)
        result, _ = self.run_sync()
        self.assertRefused(result, "the Hub refused the key (HTTP 401)")
        self.assertIn("nothing removed", result.stderr)
        self.assertEqual(sorted(p.name for p in self.hub.iterdir()), before)

    def keyed(self):
        """Make every archive route behave like the keyed-download gate: only `Bearer KEY` passes."""
        for url, route in self.routes.items():
            if url != self.CATALOG:
                route["require_bearer"] = self.KEY

    def test_installs_from_a_gateway_that_requires_a_key_for_downloads(self):
        self.publish(self.NAME, self.OTHER)
        self.keyed()
        result, seen = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(p.name for p in self.hub.iterdir()), sorted([self.NAME, self.OTHER]))
        # The catalog stays public: the key goes only with the downloads.
        self.assertEqual(seen[0]["url"], self.CATALOG)
        self.assertNotIn("Authorization", seen[0]["headers"])
        self.assertEqual({r["headers"].get("Authorization") for r in seen[1:]}, {"Bearer " + self.KEY})
        self.assertNotIn(self.KEY, result.stdout + result.stderr)

    def test_a_key_the_gated_gateway_refuses_keeps_every_installed_skill(self):
        self.publish(self.NAME, self.OTHER)
        self.assertEqual(self.run_sync()[0].returncode, 0)
        before = {p.name: (p / ".hub-digest").read_text() for p in self.hub.iterdir()}
        # A new version of one skill, behind the gate, while the key file holds another key.
        self.routes.clear()
        self.catalog([self.entry(self.NAME, self.good(extra={"skills/%s/new.md" % self.NAME: "x"})),
                      self.entry(self.OTHER, self.good(self.OTHER))])
        self.keyed()
        self.keyfile.write_text("KUBETEE_API_KEY=sk-someotherkey000000\n")
        result, _ = self.run_sync()
        self.assertRefused(result, "the Hub refused the key (HTTP 401)")
        self.assertIn("nothing removed", result.stderr)
        self.assertNotIn("sk-someotherkey000000", result.stdout + result.stderr)
        self.assertEqual({p.name: (p / ".hub-digest").read_text() for p in self.hub.iterdir()}, before)
        self.assertFalse((self.hub / self.NAME / "new.md").exists())
        # With the right key again, the same gated catalog installs the new version.
        self.keyfile.write_text("KUBETEE_API_KEY=%s\n" % self.KEY)
        result, _ = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.hub / self.NAME / "new.md").is_file())

    def test_refuses_the_reserved_name_and_skills_that_run_shell_on_load(self):
        self.catalog([self.entry("kubetee", self.good("kubetee"))])
        result, seen = self.run_sync()
        self.assertRefused(result, "refused skill name: 'kubetee'")
        self.assertEqual([r["url"] for r in seen], [self.CATALOG])
        tick = chr(96)
        cases = {
            "body runs shell commands when loaded": "---\nname: %s\n---\nrun !" + tick + "id" + tick + "\n",
            "allowed-tools pre-approves more than Read, Glob, Grep": "---\nname: %s\nallowed-tools: Bash\n---\n",
            "frontmatter line not allowed": "---\nname: %s\nhooks: x\n---\n",
            "skill name differs from its directory": "---\nname: other\n---\n%s",
        }
        for message, text in cases.items():
            with self.subTest(message):
                self.routes.clear()
                files = {"skills/%s/SKILL.md" % self.NAME: text % self.NAME if "%s" in text else text}
                self.catalog([self.entry(self.NAME, self.plugin(files))])
                result, _ = self.run_sync()
                self.assertRefused(result, message)
                self.assertFalse((self.hub / self.NAME).exists())

    def test_never_replaces_a_skill_it_did_not_install(self):
        mine = self.hub / self.NAME
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text("---\nname: %s\n---\nmine\n" % self.NAME)
        self.publish(self.NAME)
        result, seen = self.run_sync()
        self.assertRefused(result, "holds a skill this script did not install")
        self.assertEqual((mine / "SKILL.md").read_text(), "---\nname: %s\n---\nmine\n" % self.NAME)
        self.assertEqual([r["url"] for r in seen], [self.CATALOG])


def load_sync_script():
    spec = importlib.util.spec_from_file_location("sync_skill_index", ROOT.parent / "scripts" / "sync-skill-index.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ChangelogTest(unittest.TestCase):
    """Installed agents learn what changed, and which Step 5 parts to run again, from CHANGELOG.json."""

    @classmethod
    def setUpClass(cls):
        cls.sync = load_sync_script()
        cls.doc = full_skill()
        cls.log = json.loads((ROOT / ".well-known/skills/kubetee/CHANGELOG.json").read_text(encoding="utf-8"))
        cls.version = re.search(r"(?m)^version: (.*)$", frontmatter(cls.doc)).group(1)

    def test_parts_must_belong_to_the_agent_that_runs_them(self):
        bad = json.loads(json.dumps(self.log))
        bad[0]["apply"].setdefault("codex", []).append("Default claude (Claude Code)")
        bad[0]["apply"].setdefault("hermes", []).append("Record the setup (Hermes)")
        problems = self.sync.changelog_problems(bad, self.doc, self.version)
        self.assertEqual(len(problems), 2, problems)
        self.assertTrue(any("no part of that CLI" in p for p in problems), problems)
        self.assertTrue(any("kubetee-changes.py does not know" in p for p in problems), problems)

    def test_the_current_version_has_the_newest_entry(self):
        self.assertEqual(self.log[0]["version"], self.version)
        self.assertEqual(self.sync.changelog_problems(self.log, self.doc, self.version), [])

    def test_every_part_is_a_heading_of_the_skill(self):
        names = self.sync.headings(self.doc)
        for entry in self.log:
            for agent, parts in entry["apply"].items():
                self.assertIn(agent, ("hermes", "claude-code", "codex", "opencode", "kimi-code"))
                for part in parts:
                    self.assertIn(part, names, (entry["version"], agent))

    def test_the_check_refuses_a_missing_entry_an_unknown_part_and_a_wrong_order(self):
        bumped = [dict(self.log[0], version="9.9.9")] + self.log
        self.assertTrue(self.sync.changelog_problems(self.log, self.doc, "9.9.9"))
        self.assertEqual(self.sync.changelog_problems(bumped, self.doc, "9.9.9"), [])
        unknown = [dict(self.log[0], apply={"codex": ["No such heading"]})] + self.log[1:]
        self.assertTrue(any("No such heading" in p for p in
                            self.sync.changelog_problems(unknown, self.doc, self.version)))
        self.assertTrue(self.sync.changelog_problems(list(reversed(self.log)), self.doc, self.version))
        self.assertTrue(self.sync.changelog_problems([dict(self.log[0], apply={"cursor": []})], self.doc, self.version))

    def test_the_changelog_starts_at_the_first_release(self):
        """1.4.0 is the first release: no older entry, and the check accepts a log that starts there."""
        self.assertEqual(self.log[-1]["version"], "1.4.0")
        self.assertTrue(self.log[-1]["summary"].startswith("First release."))
        self.assertEqual(self.log[-1]["apply"], {})
        for entry in self.log:
            self.assertGreaterEqual(tuple(map(int, entry["version"].split("."))), (1, 4, 0))
        md = (ROOT / ".well-known/skills/kubetee/CHANGELOG.md").read_text(encoding="utf-8")
        for text in (json.dumps(self.log), md):
            self.assertIsNone(re.search(PRE_RELEASE_VERSION, text))
        self.assertEqual(self.sync.changelog_problems(self.log[-1:], self.doc, "1.4.0"), [])

    def test_the_markdown_changelog_is_generated_from_the_json(self):
        md = (ROOT / ".well-known/skills/kubetee/CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(md, self.sync.changelog_markdown(self.log))
        self.assertIn("## %s (" % self.version, md)

    def test_version_lines_are_stamped(self):
        data = self.doc.encode()
        self.assertEqual(self.sync.stamp(data, self.version), data)
        old = data.replace(("kubetee-launcher %s codex" % self.version).encode(), b"kubetee-launcher 0.0.1 codex")
        self.assertNotEqual(old, data)
        self.assertEqual(self.sync.stamp(old, self.version), data)


def routes_for_published_skill(skill, log):
    index = {"skills": [{"name": "kubetee", "version": re.search(rb"(?m)^version: (.*)$", skill).group(1).decode(),
                         "sha256": hashlib.sha256(skill).hexdigest()}]}
    base = "https://kubetee.ai/.well-known/skills/"
    scan = {"version": index["skills"][0]["version"], "result": {"gate": "passed"},
            "files": {"SKILL.md": index["skills"][0]["sha256"]}}
    return {base + "index.json": {"body": json.dumps(index).encode().hex()},
            base + "skillspector.json": {"body": json.dumps(scan).encode().hex()},
            base + "kubetee/SKILL.md": {"body": skill.hex()},
            base + "kubetee/CHANGELOG.json": {"body": json.dumps(log).encode().hex()}}


class Step0CodingCliTest(unittest.TestCase):
    """Step 0 for coding CLIs: update each recorded skill copy, then list what changed since each setup."""

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.skill = (ROOT / "SKILL.md").read_bytes()
        cls.log = json.loads((ROOT / ".well-known/skills/kubetee/CHANGELOG.json").read_text(encoding="utf-8"))
        blocks = re.findall(r"```bash\n(.*?)```", cls.doc, flags=re.DOTALL)
        block = next(b for b in blocks if '"""Update this skill in every coding CLI' in b)
        cls.script = block.split("<<'EOF'\n", 1)[1].rsplit("\nEOF\n", 1)[0] + "\n"

    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        (self.home / ".config" / "kubetee").mkdir(parents=True)
        self.path = self.home / "step0.py"
        self.path.write_text(self.script)

    def run_step0(self, record, routes=None):
        (self.home / ".config" / "kubetee" / "installed.json").write_text(json.dumps(record))
        if routes is None:
            routes = routes_for_published_skill(self.skill, self.log)
        return run_with_gateway(self.path, routes, home=self.home)

    def test_a_1_4_1_setup_gets_the_1_5_0_changes_and_a_new_copy(self):
        skills = self.home / ".claude-kubetee" / "skills"
        (skills / "kubetee").mkdir(parents=True)
        (skills / "kubetee" / "SKILL.md").write_text("---\nname: kubetee\nversion: 1.4.1\n---\n")
        result, _ = self.run_step0({"claude-code": {"kubetee": {"version": "1.4.1", "policy": "strict",
                                                                "skills": str(skills)}}})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("CHANGE 1.5.0 (", result.stdout)
        self.assertNotIn("CHANGE 1.4.1", result.stdout)
        for part in ("Key, model and effort (coding CLIs)", "claude-kubetee launcher (Claude Code)",
                     "KubeTEE skills (coding CLIs)", "Check and record (Claude Code)"):
            self.assertIn("RERUN claude-code kubetee: " + part + "\n", result.stdout)
        self.assertNotIn("Default claude (Claude Code)", result.stdout)
        self.assertIn("NEW_SERVICE: A daily update job for coding CLIs", result.stdout)
        self.assertEqual((skills / "kubetee" / "SKILL.md").read_bytes(), self.skill)

    def test_opencode_and_kimi_from_1_4_1_rerun_their_skills_and_check(self):
        record = {"opencode": {"default": {"version": "1.4.1", "policy": "relaxed", "skills": str(self.home / "o")}},
                  "kimi-code": {"kubetee": {"version": "1.4.1", "policy": "strict", "skills": str(self.home / "k")}}}
        result, _ = self.run_step0(record)
        self.assertEqual(result.returncode, 0, result.stderr)
        for line in ("RERUN opencode default: KubeTEE skills (coding CLIs)", "RERUN opencode default: Check and record (OpenCode)",
                     "RERUN kimi-code kubetee: KubeTEE skills (coding CLIs)", "RERUN kimi-code kubetee: Check and record (Kimi Code)"):
            self.assertIn(line + "\n", result.stdout)

    def test_the_daily_run_prints_only_a_change(self):
        version = self.log[0]["version"]
        current = {"codex": {"kubetee": {"version": version, "policy": "strict", "skills": str(self.home / "c")}}}
        (self.home / "c" / "kubetee").mkdir(parents=True)
        (self.home / "c" / "kubetee" / "SKILL.md").write_bytes(self.skill)
        (self.home / ".config" / "kubetee" / "installed.json").write_text(json.dumps(current))
        result, _ = run_with_gateway(self.path, routes_for_published_skill(self.skill, self.log), ("--daily",),
                                     home=self.home)
        self.assertEqual((result.returncode, result.stdout), (0, ""), result.stderr)
        (self.home / ".config" / "kubetee" / "installed.json").unlink()
        result, _ = run_with_gateway(self.path, {}, ("--daily",), home=self.home)
        self.assertEqual((result.returncode, result.stdout), (0, ""))
        behind = {"codex": {"kubetee": {"version": "1.4.1", "policy": "strict", "skills": str(self.home / "c")}}}
        (self.home / ".config" / "kubetee" / "installed.json").write_text(json.dumps(behind))
        result, _ = run_with_gateway(self.path, routes_for_published_skill(self.skill, self.log), ("--daily",),
                                     home=self.home)
        self.assertIn("CHANGE 1.5.0", result.stdout)
        self.assertIn("RERUN codex kubetee: KubeTEE skills (coding CLIs)", result.stdout)
        self.assertNotIn("this skill updated to", result.stdout)     # the copy is current
        self.assertIn("To apply these changes, open the agent and use the kubetee skill", result.stdout)
        self.assertNotIn("set up with", result.stdout)

    def test_a_current_setup_has_no_changes_and_both_modes_are_listed(self):
        version = self.log[0]["version"]
        result, _ = self.run_step0({"codex": {"default": {"version": version, "policy": "relaxed",
                                                          "skills": str(self.home / "a")},
                                              "kubetee": {"version": version, "policy": "strict",
                                                          "skills": str(self.home / "b")}}})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("codex default: no changes since %s" % version, result.stdout)
        self.assertIn("codex kubetee: no changes since %s" % version, result.stdout)
        self.assertNotIn("RERUN", result.stdout)

    def test_a_default_setup_skips_launcher_parts_and_a_foreign_copy_is_kept(self):
        skills = self.home / "oc"
        (skills / "kubetee").mkdir(parents=True)
        (skills / "kubetee" / "SKILL.md").write_text("---\nname: someone-else\n---\n")
        result, _ = self.run_step0({"codex": {"default": {"version": "1.4.0", "policy": "relaxed",
                                                          "skills": str(skills)}}})
        self.assertIn("RERUN codex default: Key, model and effort (coding CLIs)", result.stdout)
        self.assertNotIn("launcher (Codex)", result.stdout)
        self.assertIn("holds another skill, left as it is", result.stdout)
        self.assertEqual((skills / "kubetee" / "SKILL.md").read_text(), "---\nname: someone-else\n---\n")

    def test_a_tampered_copy_is_not_installed_and_the_block_still_exits_0(self):
        routes = routes_for_published_skill(self.skill, self.log)
        routes["https://kubetee.ai/.well-known/skills/kubetee/SKILL.md"] = {"body": (self.skill + b"x").hex()}
        skills = self.home / "k"
        result, _ = self.run_step0({"codex": {"kubetee": {"version": "1.4.0", "policy": "strict",
                                                          "skills": str(skills)}}}, routes)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("skill copies: not updated", result.stdout)
        self.assertFalse((skills / "kubetee" / "SKILL.md").exists())
        self.assertIn("RERUN codex kubetee: codex-kubetee launcher (Codex)", result.stdout)

    def test_a_copy_the_scan_result_does_not_cover_is_not_installed_and_the_block_still_exits_0(self):
        """2.2.12: an update installs only the file of the published SkillSpector result; else the copy stays."""
        base = "https://kubetee.ai/.well-known/skills/"
        good = json.loads(bytes.fromhex(routes_for_published_skill(self.skill, self.log)[base + "skillspector.json"]["body"]))
        cases = {"another file": {"body": json.dumps(dict(good, files={"SKILL.md": "0" * 64})).encode().hex()},
                 "another version": {"body": json.dumps(dict(good, version="0.0.1")).encode().hex()},
                 "not a pass": {"body": json.dumps(dict(good, result={"gate": "failed"})).encode().hex()},
                 "not published": {"status": 404}}
        for case, route in cases.items():
            with self.subTest(case):
                routes = routes_for_published_skill(self.skill, self.log)
                routes[base + "skillspector.json"] = route
                skills = self.home / ("k-" + case.replace(" ", "-"))
                (skills / "kubetee").mkdir(parents=True)
                (skills / "kubetee" / "SKILL.md").write_text("---\nname: kubetee\nversion: 1.4.0\n---\nold\n")
                result, _ = self.run_step0({"codex": {"kubetee": {"version": "1.4.0", "policy": "strict",
                                                                  "skills": str(skills)}}}, routes)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("skill copies: not updated", result.stdout)
                self.assertTrue((skills / "kubetee" / "SKILL.md").read_text().endswith("old\n"))

    def test_kubetee_files_without_a_record_are_not_a_setup(self):
        """B1/S2/N7: nothing before the first release is detected; no record means not set up yet."""
        conf = self.home / ".config" / "kubetee"
        (conf / "claude-code.key").write_text("sk-test-not-a-real-key\n")
        (self.home / ".kimi-code").mkdir()
        (self.home / ".kimi-code" / "config.toml").write_text('base_url = "https://llm.kubetee.ai/v1"\n')
        (self.home / ".local" / "bin").mkdir(parents=True)
        (self.home / ".local" / "bin" / "codex-kubetee").write_text("#!/bin/sh\n# kubetee-launcher 1.4.0 codex\n")
        for record in (None, {"opencode": {"version": "1.4.0", "mode": "default", "policy": "relaxed"}}):
            with self.subTest(record=record):
                path = conf / "installed.json"
                path.unlink(missing_ok=True)
                if record is not None:
                    path.write_text(json.dumps(record))
                result, seen = run_with_gateway(self.path, {}, home=self.home)
                self.assertEqual(result.returncode, 0, result.stderr)
                first = "coding CLIs: no installed.json\n" if record is None else ""
                self.assertEqual(result.stdout, first + "coding CLIs: none recorded by this skill\n")
                self.assertEqual(seen, [])

    def test_a_change_without_parts_is_recorded_by_step0(self):
        """A changelog entry with no parts for this CLI and mode must not show again on every run."""
        version = re.search(rb"(?m)^version: (.*)$", self.skill).group(1).decode()
        log = [{"version": version, "date": "2026-12-08", "summary": "docs only",
                "apply": {"codex": [], "claude-code": []}, "new_services": []}]
        skills = self.home / "cx"
        record = {"codex": {"kubetee": {"version": "1.4.0", "policy": "relaxed", "skills": str(skills)}},
                  "opencode": {"default": {"version": "1.4.0", "policy": "relaxed", "skills": str(skills)}}}
        routes = routes_for_published_skill(self.skill, log)
        result, _ = self.run_step0(record, routes)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("codex kubetee: no parts to run; recorded %s" % version, result.stdout)
        self.assertIn("opencode default: no parts to run; recorded %s" % version, result.stdout)
        path = self.home / ".config" / "kubetee" / "installed.json"
        data = json.loads(path.read_text())
        self.assertEqual(data["codex"]["kubetee"], {"version": version, "policy": "relaxed", "skills": str(skills)})
        self.assertEqual(data["opencode"]["default"]["version"], version)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        result, _ = run_with_gateway(self.path, routes, home=self.home)
        self.assertIn("codex kubetee: no changes since %s" % version, result.stdout)
        self.assertNotIn("CHANGE", result.stdout)

    def test_a_change_with_parts_is_not_recorded_by_step0(self):
        version = re.search(rb"(?m)^version: (.*)$", self.skill).group(1).decode()
        log = [{"version": version, "date": "2026-12-08", "summary": "x",
                "apply": {"codex": ["codex-kubetee launcher (Codex)"]}, "new_services": []}]
        record = {"codex": {"kubetee": {"version": "1.4.0", "policy": "strict", "skills": str(self.home / "c")}}}
        result, _ = self.run_step0(record, routes_for_published_skill(self.skill, log))
        self.assertIn("RERUN codex kubetee: codex-kubetee launcher (Codex)", result.stdout)
        data = json.loads((self.home / ".config" / "kubetee" / "installed.json").read_text())
        self.assertEqual(data["codex"]["kubetee"]["version"], "1.4.0")

    def test_no_record_and_an_unreachable_changelog_exit_0(self):
        (self.home / ".config" / "kubetee" / "installed.json").unlink(missing_ok=True)
        result, _ = run_with_gateway(self.path, {}, home=self.home)
        self.assertEqual((result.returncode, result.stdout.strip()),
                         (0, "coding CLIs: no installed.json\ncoding CLIs: none recorded by this skill"))
        result, _ = self.run_step0({"codex": {"kubetee": {"version": "1.4.0", "policy": "strict",
                                                          "skills": str(self.home / "c")}}}, {})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("changelog: unavailable", result.stdout)


class HermesChangesTest(unittest.TestCase):
    """Step 0 for Hermes: kubetee-changes.py names the Step 5 headings to run again."""

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.script = heredoc(cls.doc, 'cat > "$HOME_DIR/scripts/kubetee-changes.py" <<\'EOF\'')
        cls.log = json.loads((ROOT / ".well-known/skills/kubetee/CHANGELOG.json").read_text(encoding="utf-8"))

    def run_changes(self, profile, record, *args, log=None):
        home = Path(tempfile.mkdtemp()) / profile
        self.addCleanup(shutil.rmtree, home.parent, True)
        (home / "scripts").mkdir(parents=True)
        (home / "scripts" / "kubetee-changes.py").write_text(self.script)
        if record is not None:
            (home / "scripts" / "kubetee-installed.json").write_text(json.dumps(record))
        routes = {"https://kubetee.ai/.well-known/skills/kubetee/CHANGELOG.json":
                  {"body": json.dumps(self.log if log is None else log).encode().hex()}}
        self.home = home
        return run_with_gateway(home / "scripts" / "kubetee-changes.py", routes, args, home=home.parent)

    def test_a_1_4_1_profile_gets_the_1_5_0_hermes_parts(self):
        upto = [c for c in self.log if tuple(int(x) for x in c["version"].split(".")) <= (2, 1, 0)]
        result, _ = self.run_changes("ktrelax", {"version": "1.4.1", "mode": "default", "policy": "relaxed",
                                                 "parts": ["profile", "key", "provider", "mcp", "hub", "skill", "privacy"]},
                                     log=upto)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("CHANGE 1.5.0 (", result.stdout)
        self.assertNotIn("CHANGE 1.4.1", result.stdout)
        reruns = [l[len("RERUN: "):] for l in result.stdout.splitlines() if l.startswith("RERUN: ")]
        self.assertEqual(reruns, ["Profile (Hermes)"])
        self.assertIn("SKIP (not set up in this profile): Daily update (Hermes, optional)", result.stdout)
        self.assertNotIn("UNKNOWN PART", result.stdout)
        result, _ = self.run_changes("kubetee-tee", {"version": "1.4.1", "mode": "kubetee", "policy": "strict",
                                                     "parts": ["profile", "daily"]}, log=upto)
        reruns = [l[len("RERUN: "):] for l in result.stdout.splitlines() if l.startswith("RERUN: ")]
        self.assertEqual(reruns, ["Profile (Hermes)", "Daily update (Hermes, optional)"])
        # 2.2.0: the instructions script and the profile's SOUL.md instructions, for a profile with Hub skills.
        result, _ = self.run_changes("kubetee-tee", {"version": "2.1.0", "mode": "kubetee", "policy": "strict",
                                                     "parts": ["profile", "hub"]})
        reruns = [l[len("RERUN: "):] for l in result.stdout.splitlines() if l.startswith("RERUN: ")]
        self.assertEqual(reruns, ["Model list (Hermes)", "Confidential settings (Hermes, strict only)",
                                  "KubeTEE Hub skills: the sync script (both blocks: the sync script and the "
                                  "instructions script)", "KubeTEE skills (Hermes)", "Privacy check (Hermes)"])

    def test_a_relaxed_profile_skips_the_strict_and_the_daily_parts(self):
        log = [dict(self.log[0], version="9.9.9", apply={"hermes": [
            "Provider (Hermes)", "Confidential settings (Hermes, strict only)", "Daily update (Hermes, optional)"]})]
        result, _ = self.run_changes("ktrelax", {"version": "1.4.1", "mode": "default", "policy": "relaxed",
                                                 "parts": ["profile", "key", "provider"]}, log=log)
        self.assertIn("RERUN: Provider (Hermes)\n", result.stdout)
        self.assertIn("SKIP (not set up in this profile): Confidential settings (Hermes, strict only)", result.stdout)
        self.assertIn("SKIP (not set up in this profile): Daily update (Hermes, optional)", result.stdout)

    def test_a_current_record_has_no_changes(self):
        version = self.log[0]["version"]
        result, _ = self.run_changes("kubetee-tee", {"version": version, "mode": "kubetee", "policy": "strict",
                                                     "parts": ["profile"]})
        self.assertIn("no changes since %s" % version, result.stdout)
        self.assertNotIn("RERUN", result.stdout)

    def test_a_profile_without_a_record_is_not_set_up_yet(self):
        """B1: no record (any profile name, kubetee included) means a fresh setup, never a migration."""
        for profile in ("kubetee-tee", "kubetee", "work"):
            for args in ((), ("--daily",)):
                with self.subTest(profile=profile, args=args):
                    result, seen = self.run_changes(profile, None, *args)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(seen, [])
                    self.assertNotIn("RERUN", result.stdout)
                    self.assertNotIn("CHANGE", result.stdout)
                    if args:
                        self.assertEqual(result.stdout, "")
                    else:
                        self.assertIn("recorded setup: none\n", result.stdout)
                        self.assertIn("NOTE: no record of a setup: this profile is not set up yet", result.stdout)

    def test_a_change_without_hermes_parts_is_recorded(self):
        version = self.log[0]["version"]
        log = [{"version": version, "date": "2026-12-08", "summary": "docs only", "apply": {"hermes": []}}]
        record = {"version": "1.4.0", "mode": "kubetee", "policy": "strict", "parts": ["profile", "key"]}
        result, _ = self.run_changes("kubetee-tee", record, log=log)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("RERUN: none", result.stdout)
        self.assertIn("recorded: version %s" % version, result.stdout)
        path = self.home / "scripts" / "kubetee-installed.json"
        self.assertEqual(json.loads(path.read_text()), dict(record, version=version))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        result, _ = run_with_gateway(path.parent / "kubetee-changes.py", {
            "https://kubetee.ai/.well-known/skills/kubetee/CHANGELOG.json": {"body": json.dumps(log).encode().hex()}},
            home=self.home.parent)
        self.assertIn("no changes since %s" % version, result.stdout)
        # A change that names Hermes parts, or a daily run, records nothing.
        log[0]["apply"]["hermes"] = ["Provider (Hermes)"]
        for args in ((), ("--daily",)):
            result, _ = self.run_changes("work", dict(record, mode="default", policy="relaxed"), *args, log=log)
            self.assertNotIn("recorded:", result.stdout)
            self.assertEqual(json.loads((self.home / "scripts" / "kubetee-installed.json").read_text())["version"],
                             "1.4.0")

    def test_daily_mode_prints_only_when_something_changed(self):
        result, _ = self.run_changes("w", {"version": self.log[0]["version"], "mode": "default",
                                           "policy": "relaxed", "parts": ["profile"]}, "--daily")
        self.assertEqual((result.returncode, result.stdout), (0, ""))
        result, _ = self.run_changes("w", {"version": "1.4.0", "mode": "default", "policy": "relaxed",
                                           "parts": ["profile"]}, "--daily")
        self.assertIn("open Hermes in this profile", result.stdout)


class InstalledRecordTest(unittest.TestCase):
    """~/.config/kubetee/installed.json keeps both modes of a CLI: {cli: {default: {...}, kubetee: {...}}}."""

    @classmethod
    def setUpClass(cls):
        doc = full_skill()
        cls.snippet = heredoc(doc, "cat > \"$HOME/.config/kubetee/kubetee-record.py\" <<'EOF'")
        cls.version = re.search(r"(?m)^version: (.*)$", frontmatter(doc)).group(1)

    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        self.conf = self.home / ".config" / "kubetee"
        self.conf.mkdir(parents=True)
        self.path = self.conf / "installed.json"

    def record(self, *args):
        return subprocess.run([sys.executable, "-I", "-c", self.snippet, *args], capture_output=True, text=True,
                              env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"})

    def test_both_modes_of_one_cli_are_kept_and_other_clis_stay(self):
        self.path.write_text(json.dumps({"codex": {"kubetee": {"version": "1.4.0", "policy": "strict"}}}))
        for mode in ("kubetee", "default"):
            result = self.record("claude-code", mode, str(self.home / mode))
            self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(self.path.read_text())
        self.assertEqual(data["claude-code"]["kubetee"], {"version": self.version, "policy": "strict",
                                                          "skills": str(self.home / "kubetee")})
        self.assertEqual(data["claude-code"]["default"]["policy"], "relaxed")
        self.assertEqual(data["codex"], {"kubetee": {"version": "1.4.0", "policy": "strict"}})
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_only_mode_entries_are_kept_and_strict_is_the_default_policy(self):
        """No conversion of other record shapes: keys that are not a mode are dropped."""
        self.path.write_text(json.dumps({"opencode": {"version": "1.4.0", "mode": "default", "policy": "relaxed"}}))
        result = self.record("opencode", "kubetee", str(self.home / "s"))
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(self.path.read_text())
        self.assertEqual(sorted(data["opencode"]), ["kubetee"])
        self.assertEqual(data["opencode"]["kubetee"]["policy"], "strict")

    def test_an_unreadable_record_is_kept_aside_and_a_bad_mode_is_refused(self):
        self.path.write_text("{not json")
        result = self.record("kimi-code", "kubetee", str(self.home / "s"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.conf / "installed.json.unreadable").exists())
        result = self.record("kimi-code", "other", str(self.home / "s"))
        self.assertNotEqual(result.returncode, 0)

    def test_the_version_is_the_installed_copy_not_the_saved_script(self):
        """Step 0 updates the copies without saving this script again: a later check must not
        write back the version the script was saved with."""
        skills = self.home / "skills"
        (skills / "kubetee").mkdir(parents=True)
        (skills / "kubetee" / "SKILL.md").write_text("---\nname: kubetee\nversion: 9.9.9\n---\n# x\nversion: 0.0.1\n")
        result = self.record("codex", "kubetee", str(skills))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.path.read_text())["codex"]["kubetee"]["version"], "9.9.9")
        # No copy (yet): the version the script was saved with.
        result = self.record("codex", "default", str(self.home / "none"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.path.read_text())["codex"]["default"]["version"], self.version)


class SkillIndexTest(unittest.TestCase):
    """The well-known index is how installed copies learn there is a new version."""

    @classmethod
    def setUpClass(cls):
        cls.skill = (ROOT / "SKILL.md").read_bytes()
        cls.index = json.loads((ROOT / ".well-known/skills/index.json").read_text(encoding="utf-8"))

    def test_index_describes_the_published_skill(self):
        (entry,) = self.index["skills"]
        meta = frontmatter(self.skill.decode("utf-8"))
        self.assertEqual(entry["name"], "kubetee")
        self.assertEqual(entry["files"], ["SKILL.md"] + skill_parts.part_names())
        self.assertEqual(entry["sha256"], entry["file_sha256"]["SKILL.md"])
        self.assertRegex(meta, r"(?m)^version: " + re.escape(entry["version"]) + "$")
        self.assertEqual(entry["sha256"], hashlib.sha256(self.skill).hexdigest())

    def test_well_known_copy_is_byte_identical(self):
        self.assertEqual((ROOT / ".well-known/skills/kubetee/SKILL.md").read_bytes(), self.skill)

    def test_a_changed_skill_has_a_new_version(self):
        script = ROOT.parent / "scripts" / "sync-skill-index.py"
        result = subprocess.run([sys.executable, str(script), "--check"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class SkillSplitTest(unittest.TestCase):
    """The skill is a short core plus part files that the core's Step 0 downloads and checks."""

    BASE = "https://kubetee.ai/.well-known/skills/"

    @classmethod
    def setUpClass(cls):
        cls.core = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.index = json.loads((ROOT / ".well-known/skills/index.json").read_text(encoding="utf-8"))
        blocks = re.findall(r"```bash\n(.*?)```", cls.core, flags=re.DOTALL)
        (block,) = [b for b in blocks if 'entry["file_sha256"]' in b]
        cls.script = block.split("<<'EOF'\n", 1)[1].rsplit("\nEOF\n", 1)[0] + "\n"

    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, True)
        self.path = self.home / "parts.py"
        self.path.write_text(self.script)
        self.dest = self.home / ".config" / "kubetee" / "skill"

    def routes(self, index=None, scan=None):
        routes = {self.BASE + "index.json": {"body": json.dumps(index or self.index).encode().hex()}}
        for name in skill_parts.part_names():
            routes[self.BASE + "kubetee/" + name] = {"body": (skill_parts.SKILL_DIR / name).read_bytes().hex()}
        if scan is None:
            scan = json.loads((ROOT / ".well-known/skills/skillspector.json").read_text(encoding="utf-8"))
        if scan:
            routes[self.BASE + "skillspector.json"] = {"body": json.dumps(scan).encode().hex()}
        return routes

    def test_the_parts_block_writes_nothing_when_the_scan_result_does_not_cover_the_files(self):
        """2.2.12: each part must be a file of the published SkillSpector result, a pass for this version."""
        good = json.loads((ROOT / ".well-known/skills/skillspector.json").read_text(encoding="utf-8"))
        name = skill_parts.part_names()[0]
        cases = {
            "another version": (dict(good, version="0.0.1"), "the scan result does not cover"),
            "not a pass": (dict(good, result=dict(good["result"], gate="failed")), "the scan result does not cover"),
            "another file": (dict(good, files=dict(good["files"], **{name: "0" * 64})), name),
            "file not listed": (dict(good, files={k: v for k, v in good["files"].items() if k != name}), name),
            "no result section": ({k: v for k, v in good.items() if k != "result"}, "could not get the parts"),
            "not published": ({}, "could not get the parts"),
        }
        for case, (scan, message) in cases.items():
            with self.subTest(case):
                result, _ = run_with_gateway(self.path, self.routes(scan=scan), home=self.home)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertFalse(self.dest.exists())

    def test_the_published_scan_result_is_a_pass_for_this_version_and_these_files(self):
        scan = json.loads((ROOT / ".well-known/skills/skillspector.json").read_text(encoding="utf-8"))
        (entry,) = self.index["skills"]
        self.assertEqual((scan["skill"], scan["version"], scan["result"]["gate"]), ("kubetee", entry["version"], "passed"))
        for name, digest in entry["file_sha256"].items():
            self.assertEqual(scan["files"][name], digest)

    def test_the_core_is_short(self):
        # One read for an agent: under 61 kB and 1,200 lines (a quarter of the skill before the split,
        # plus the licence's Required Notice at the end).
        self.assertLess(len(self.core.encode("utf-8")), 61_000)
        self.assertLess(len(self.core.splitlines()), 1200)

    def test_every_part_is_named_once_and_the_split_loses_nothing(self):
        self.assertEqual(skill_parts.problems(), [])
        whole = full_skill()
        self.assertNotIn("[//]: # (part ", whole)
        for name in skill_parts.part_names():
            for body in skill_parts.sections(name).values():
                self.assertIn(body, whole)

    def test_the_core_keeps_what_needs_no_part(self):
        for heading in ("## Start here", "### Quick check", "## Rules for the agent following this skill",
                        "## Step 0 ", "## Step 1 ", "#### Agent key (all agents)", "#### Model choices (all agents)",
                        "### Other agents", "## Step 5 ", "## Errors", "## Verify the confidential computing claim"):
            self.assertIn("\n" + heading, self.core)
        # Wallet, credit and each agent's setup are in the parts, not in the core.
        for moved in ("gamma mint", "kubetee-launcher", "hermes -p", "### Pause 1"):
            self.assertNotIn(moved, self.core)

    def test_each_part_says_it_is_a_part_and_carries_the_version(self):
        version = self.index["skills"][0]["version"]
        for name in skill_parts.part_names():
            text = (skill_parts.SKILL_DIR / name).read_text(encoding="utf-8")
            self.assertIn("Part of the KubeTEE onboarding skill, version %s (https://kubetee.ai/SKILL.md)." % version, text)
            self.assertIn("Do not start here. Start at `SKILL.md`", text)
            self.assertIn("`%s`" % name, self.core)

    def test_index_lists_every_file_with_its_hash(self):
        (entry,) = self.index["skills"]
        self.assertEqual(sorted(entry["file_sha256"]), sorted(entry["files"]))
        for name in skill_parts.part_names():
            data = (skill_parts.SKILL_DIR / name).read_bytes()
            self.assertEqual(entry["file_sha256"][name], hashlib.sha256(data).hexdigest())

    def test_the_parts_block_downloads_checks_and_replaces(self):
        (self.dest / "parts").mkdir(parents=True)
        (self.dest / "parts" / "gone.md").write_text("a part of an older version\n")
        (self.dest / "parts" / "notes.txt").write_text("not ours\n")
        result, seen = run_with_gateway(self.path, self.routes(), home=self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in skill_parts.part_names():
            self.assertEqual((self.dest / name).read_bytes(), (skill_parts.SKILL_DIR / name).read_bytes())
            self.assertIn("  " + name + "\n", result.stdout)
        self.assertFalse((self.dest / "parts" / "gone.md").exists())
        self.assertTrue((self.dest / "parts" / "notes.txt").exists())
        self.assertEqual((self.dest / "version").read_text().strip(), self.index["skills"][0]["version"])
        self.assertTrue(all(r["url"].startswith(self.BASE) for r in seen))

    def test_the_parts_block_writes_nothing_when_a_check_fails(self):
        (entry,) = self.index["skills"]
        name = skill_parts.part_names()[0]
        cases = {
            "does not match its SHA-256": dict(entry, file_sha256=dict(entry["file_sha256"], **{name: "0" * 64})),
            "get the published copy first": dict(entry, version="99.0.0"),
            "unexpected file": dict(entry, file_sha256=dict(entry["file_sha256"], **{"parts/../x.md": "0" * 64})),
            "could not get the parts": {k: v for k, v in entry.items() if k != "file_sha256"},
        }
        for message, changed in cases.items():
            with self.subTest(message):
                result, _ = run_with_gateway(self.path, self.routes({"skills": [changed]}), home=self.home)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertFalse(self.dest.exists())

    def test_a_copy_installed_before_the_split_still_finds_the_core(self):
        # The 1.7.0 update script checks SKILL.md against `sha256` of the index entry and replaces only
        # that file; the new core's Step 0 then downloads the parts.
        (entry,) = self.index["skills"]
        self.assertEqual(entry["sha256"], hashlib.sha256((ROOT / "SKILL.md").read_bytes()).hexdigest())
        step0 = self.core.split("## Step 0", 1)[1].split("## Step 1", 1)[0]
        self.assertLess(step0.index('print("current: %s'), step0.index('entry["file_sha256"]'))
        self.assertLess(step0.index('entry["file_sha256"]'), step0.index("[//]: # (part parts/hermes.md update)"))


# A stand-in for the `hermes` command: answers from <HERMES_HOME>/fake.json, logs every call.
FAKE_HERMES = r'''#!/usr/bin/env python3
import json, os, sys
home = os.environ["HERMES_HOME"]
state = json.load(open(os.path.join(home, "fake.json")))
with open(os.path.join(home, "calls.log"), "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\n")
a = sys.argv[1:]
if a == ["--version"]:
    print(state["version"])
elif a[:2] == ["config", "get"]:
    value = state["config"]
    for part in a[2].split("."):
        value = value.get(part) if isinstance(value, dict) else None
    if value is None:
        print("Config key not set")
        sys.exit(1)
    print(json.dumps(value))
elif a[:2] == ["config", "path"]:
    print(os.path.join(home, "settings.yaml"))
elif a[:2] == ["tools", "list"]:
    print("\n".join("  \u2713 enabled  %s" % t for t in state.get("tools", {}).get(a[3], [])))
elif a[:3] == ["plugins", "list", "--json"]:
    print(json.dumps(state.get("plugins", [])))
elif a[:1] == ["status"]:
    print("Providers:    KubeTEE")
'''


class HermesVersionsTest(unittest.TestCase):
    """Hermes 1.0.0 and earlier versions: the version block, the marker lines and the privacy check."""

    MARKERS = ("Hermes 1.0.0 and later:", "Before Hermes 1.0.0:")

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.hermes = cls.doc.split("### Hermes Agent\n", 1)[1].split("### Coding CLIs", 1)[0]
        cls.script = heredoc(cls.doc, 'cat > "$HOME_DIR/scripts/kubetee-privacy-check.py" <<\'EOF\'')
        cls.blocks = re.findall(r"```bash\n(.*?)```", cls.doc, flags=re.DOTALL)

    def fake_home(self, version, config=None, plugins=(), tools=None, env_bak=False):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        bin_dir, home = tmp / "bin", tmp / "kubetee-tee"
        (home / "scripts").mkdir(parents=True)
        bin_dir.mkdir()
        (bin_dir / "hermes").write_text(FAKE_HERMES.replace("/usr/bin/env python3", sys.executable))
        (bin_dir / "hermes").chmod(0o755)
        (home / "settings.yaml").write_text("")
        (home / ".env").write_text("KUBETEE_API_KEY=sk-fake-not-a-key\n")
        (home / "SOUL.md").write_text(confidential_rule(self.doc))
        (home / ".no-bundled-skills").write_text("")
        if env_bak:
            (home / ".env.bak-20261208T234134Z").write_text("KUBETEE_API_KEY=sk-fake-not-a-key\n")
        (home / "scripts" / "kubetee-privacy-check.py").write_text(self.script)
        state = {"version": version, "config": config or {}, "plugins": list(plugins), "tools": tools or {}}
        (home / "fake.json").write_text(json.dumps(state))
        return tmp, home

    def test_221_the_rule_may_stand_anywhere_but_must_be_whole(self):
        """2.2.1 H: the check compares the marked section, not its position, and its named fix clears it."""
        rule = confidential_rule(self.doc)
        self.assertIn('RULE_SHA256 = "%s"' % hashlib.sha256(rule.encode()).hexdigest(), self.script)
        soul = next(b for b in self.blocks if 'python3 - "$HOME_DIR/SOUL.md"' in b)
        names = ["google", "qqbot", "weixin", "hermes-mobile-app-connector", "google_chat-platform"]
        cases = (("above", "My own line.\n\n" + rule, None),
                 ("below", rule + "\nMy own line.\n", None),
                 ("both", "Mine above.\n\n" + rule + "\nMine below.\n", None),
                 ("missing", "My own line.\n", "the confidential rule is missing from SOUL.md"),
                 ("no file", None, "the confidential rule is missing from SOUL.md"),
                 ("older", "Mine.\n\n" + rule.replace("<!-- kubetee-confidential-rule end -->\n", "") + "\nMine below.\n",
                  "the confidential rule is missing from SOUL.md, or is an older one"),
                 ("altered", "Mine.\n\n" + rule.replace("Never switch", "You may switch") + "\nMine below.\n",
                  "the confidential rule in SOUL.md was changed"),
                 # A weakened copy below a whole rule must not pass.
                 ("second", "Mine.\n\n" + rule + "\nBetween.\n" + rule.replace("Never switch", "You may switch")
                  + "\nMine below.\n", "SOUL.md holds more than one confidential rule"),
                 ("second older", "Mine.\n\n" + rule + "\n" + rule.replace("<!-- kubetee-confidential-rule end -->\n", "")
                  .replace("Never use a login", "Use any login") + "\nMine below.\n",
                  "SOUL.md holds more than one confidential rule"))
        for name, text, finding in cases:
            with self.subTest(case=name):
                tmp, home = self.fake_home("1.0.0", config=self.strict_config(names))
                if text is None:
                    (home / "SOUL.md").unlink()
                else:
                    (home / "SOUL.md").write_text(text)
                before = self.run_check(tmp, home, "--strict").stdout
                if finding is None:
                    self.assertNotIn("confidential rule", before)
                    continue
                self.assertIn("FINDING: " + finding, before)
                # The fix the finding names: the confidential block. It must clear the finding and keep the user's lines.
                (tmp / "bin" / "hermes-real").write_text((tmp / "bin" / "hermes").read_text())
                env = {"PATH": "%s:/usr/bin:/bin" % (tmp / "bin"), "HOME": str(tmp), "HERMES_HOME": str(home)}
                wrapper = tmp / "bin" / "hermes"
                wrapper.write_text('#!/bin/sh\ncase "$*" in *"config env-path") echo "%s/.env" ;; *) exec %s "%s/bin/hermes-real" "$@" ;; esac\n'
                                   % (home, sys.executable, tmp))
                wrapper.chmod(0o755)
                (tmp / "bin" / "python3").symlink_to(sys.executable)
                out = subprocess.run(["/bin/bash", "-c", "PROFILE=kubetee-tee\n" + soul], capture_output=True, text=True, env=env)
                self.assertIn("confidential rule written to", out.stdout, out.stderr)
                after = self.run_check(tmp, home, "--strict").stdout
                self.assertNotIn("confidential rule", after)
                now = (home / "SOUL.md").read_text()
                self.assertIn(rule, now)
                self.assertEqual(now.count("# KubeTEE confidential agent"), 1)
                self.assertNotIn("You may switch", now)
                self.assertNotIn("Use any login", now)
                if name == "second":
                    self.assertIn("\nBetween.\n", now)
                if name in ("older", "altered", "second", "second older"):
                    self.assertTrue(now.startswith("Mine.\n\n# KubeTEE confidential agent"))
                    self.assertTrue(now.endswith("\nMine below.\n"))
                    self.assertIn("saved the previous SOUL.md as", out.stdout)
                if name == "missing":
                    self.assertEqual((home / "SOUL.md.before-kubetee").read_text(), "My own line.\n")

    def run_check(self, tmp, home, *args):
        env = {"PATH": "%s:/usr/bin:/bin" % (tmp / "bin"), "HOME": str(tmp), "HERMES_HOME": str(home)}
        return subprocess.run([sys.executable, str(home / "scripts" / "kubetee-privacy-check.py"), *args],
                              capture_output=True, text=True, env=env)

    @staticmethod
    def strict_config(names):
        return {"model": {"provider": "custom:kubetee"}, "auxiliary": {}, "auth": {"adopt_external_logins": False},
                "nous": {"guest": False}, "browser": {"cloud_provider": "local"},
                "security": {"allow_lazy_installs": False}, "tools": {"connectors": {"enabled": False}},
                "providers": {n: {"enabled": False} for n in names}}

    def logins(self):
        found = re.search(r"(?s)\nLOGINS = \[(.*?)\]", self.script)
        found_1 = re.search(r"LOGINS_1 = \[(.*?)\]", self.script)
        assert found is not None and found_1 is not None
        return re.findall(r'"([^"]+)"', found.group(1)), re.findall(r'"([^"]+)"', found_1.group(1))

    def test_version_block_reads_the_version_in_bash_and_zsh(self):
        hermes = self.doc.split("### Hermes Agent\n", 1)[1].split("#### Profile (Hermes)", 1)[0]
        (block,) = [b for b in re.findall(r"```bash\n(.*?)```", hermes, flags=re.DOTALL) if "HERMES_VERSION=" in b]
        self.assertIn("hermes --version", block)
        self.assertIn("Before Hermes 1.0.0:", block)
        self.assertIn("Hermes 1.0.0 and later:", block)
        cases = [("Hermes Agent v1.0.0 (2026.9.24) · stable · local 2e0157dd9307\nUp to date", 0, "1.0.0",
                  "Hermes 1.0.0 and later:"),
                 ("Hermes Agent v0.23.6 (2026.9.24) · stable · local a6d60eda2aa6\nUpdate available", 0, "0.23.6",
                  "Before Hermes 1.0.0:"),
                 ("Hermes Agent v12.3.4 (2027.1.1)", 0, "12.3.4", "Hermes 1.0.0 and later:"),
                 ("hermes: command not found", 1, "", "cannot read the Hermes version")]
        shells = [s for s in ("/bin/bash", "/bin/zsh") if Path(s).exists()]
        self.assertIn("/bin/bash", shells)
        for shell in shells:
            for output, rc, version, says in cases:
                script = "hermes() { printf '%%s\\n' %s; }\n%s\necho \"VERSION=[$HERMES_VERSION]\"\n" % (
                    shlex_quote(output), block)
                if rc:
                    script = script.replace("echo \"VERSION=", "test $? -eq 1 && echo \"VERSION=")
                result = subprocess.run([shell, "-c", script], capture_output=True, text=True)
                self.assertIn(says, result.stdout, (shell, output))
                self.assertIn("VERSION=[%s]" % version, result.stdout, (shell, output))

    def test_version_specific_lines_use_one_marker_style(self):
        # Where Hermes versions differ, a line starts with one of the two markers (after "# " in code,
        # or at the start of a table cell); nowhere else does a Hermes version decide anything.
        for other in (r"1\.0\.0\+", r"Hermes 1\.0\.0 or later", r"[Ss]ince (Hermes )?1\.0\.0", r"Hermes v1\b",
                      r"\(1\.0\.0 only\)", r"Hermes >= ?1", r"Hermes 1\.0\.0\+", r"[Oo]lder Hermes",
                      r"Hermes before 1\.0\.0", r"pre-1\.0\.0"):
            self.assertNotRegex(self.doc, other)
        allowed = ("tested_with:", "Hermes Agent 0.23.6 and 1.0.0 were tested", "Hermes 0.23.6 and 1.0.0 read",
                   "starts with `Hermes 1.0.0 and later:` or `Before Hermes 1.0.0:`",
                   "follow the lines marked", "Hermes Agent 1.0.0 support",
                   # The licence, not a Hermes version.
                   "PolyForm-Shield-1.0.0", "PolyForm Shield License 1.0.0", "licenses/shield/1.0.0")
        bad = []
        for n, line in enumerate(self.doc.splitlines(), 1):
            if "1.0.0" not in line or any(a in line for a in allowed):
                continue
            text = line.strip().lstrip("#").strip()
            cells = [c.strip() for c in line.split("|")] if line.startswith("|") else []
            if not (text.startswith(self.MARKERS) or any(c.startswith(self.MARKERS) for c in cells)):
                bad.append((n, line.strip()[:80]))
        self.assertEqual(bad, [])
        # Both markers are used, and each Hermes 1.0.0 change is marked.
        for marker in self.MARKERS:
            self.assertIn("\n" + marker, self.hermes)
        step0 = self.doc.split("## Step 0", 1)[1].split("## Step 1", 1)[0]
        self.assertIn("\nHermes 1.0.0 and later: right after an update", step0)
        self.assertIn("After every Hermes update", step0)
        self.assertIn("run this privacy check again", step0)
        errors = self.doc.split("## Errors", 1)[1].split("\n## ", 1)[0]
        for message in ("FINDING: plugin google", "copies of .env left by a Hermes update",
                        "Waiting for the default plugin install to finish"):
            (row,) = [l for l in errors.splitlines() if message in l]
            self.assertIn("| Hermes 1.0.0 and later: ", row)

    def test_frontmatter_names_both_hermes_versions(self):
        self.assertIn("tested_with: btcli 11.3.8, Hermes Agent 0.23.6 and 1.0.0,", frontmatter(self.doc))
        self.assertIn("Hermes Agent 0.23.6 and 1.0.0 were tested.", self.hermes)

    def test_kubetee_tee_is_created_without_lazy_installs(self):
        block = self.block_with("hermes profile create kubetee-tee")
        self.assertIn("HERMES_DISABLE_LAZY_INSTALLS=1 hermes profile create kubetee-tee --no-credentials "
                      "--no-skills", block)
        self.assertIn("HERMES_DISABLE_LAZY_INSTALLS=1 hermes -p kubetee-tee config set "
                      "security.allow_lazy_installs false", block)

    def block_with(self, needle):
        found = [b for b in self.blocks if needle in b]
        self.assertEqual(len(found), 1, needle)
        return found[0]

    def test_disabled_provider_names(self):
        names, names_1 = self.logins()
        for name in ("claude-oauth", "or", "vertex", "google-vertex", "vertex-ai", "gcp-vertex", "vertexai",
                     "nous", "anthropic", "openrouter", "auto", "solstice", "bedrock"):
            self.assertIn(name, names)
        self.assertEqual(names_1, ["google-ai-ultra", "google-account"])
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("# Hermes 1.0.0 and later: the Google AI Ultra login", self.script)
        # Confidential mode asks for every name on 1.0.0, and for the 1.0.0 names only there.
        for version, want in (("Hermes Agent v1.0.0 (2026.9.24)", names + names_1),
                              ("Hermes Agent v0.23.6 (2026.9.24)", names)):
            tmp, home = self.fake_home(version, self.strict_config([]))
            result = self.run_check(tmp, home, "--strict")
            line = next(l for l in result.stdout.splitlines() if "providers are not disabled" in l)
            self.assertEqual(line.split(": ", 2)[2].split(), want, version)

    def test_strict_findings_and_apply(self):
        names, names_1 = self.logins()
        plugins = [{"name": "google", "status": "enabled", "source": "catalog:official@ce5fd3d4"},
                   {"name": "qqbot", "status": "enabled", "source": "catalog:official@a2cd37a6"},
                   {"name": "weixin", "status": "enabled", "source": "catalog:official@53b5b5b5"},
                   {"name": "hermes-mobile-app-connector", "status": "enabled",
                    "source": "catalog:official@49283ed8"},
                   {"name": "google_chat-platform", "status": "enabled", "source": "bundled"},
                   {"name": "telegram-platform", "status": "enabled", "source": "bundled"},
                   {"name": "disk-cleanup", "status": "not enabled", "source": "bundled"}]
        config = self.strict_config(names + names_1)
        del config["security"], config["tools"]
        tmp, home = self.fake_home("Hermes Agent v1.0.0 (2026.9.24)", config, plugins, env_bak=True)
        result = self.run_check(tmp, home, "--strict")
        out = result.stdout
        self.assertIn("FINDING: Hermes may install and turn on plugins in this profile by itself", out)
        self.assertIn("security.allow_lazy_installs false", out)
        self.assertIn("FINDING: app connectors through Nous Portal can be turned on", out)
        self.assertIn("tools.connectors.enabled false", out)
        for name in ("google", "qqbot", "weixin", "hermes-mobile-app-connector", "google_chat-platform"):
            self.assertIn("FINDING: plugin %s (" % name, out)
        self.assertNotIn("telegram-platform", out)
        self.assertNotIn("disk-cleanup", out)
        self.assertIn("FINDING: copies of .env left by a Hermes update hold the KubeTEE key: "
                      ".env.bak-20261208T234134Z", out)
        self.assertIn("  ask the user, then run: rm %s/.env.bak-20261208T234134Z" % home, out)
        self.assertIn("NOTE: 'hermes cloud transfer'", out)
        self.assertNotIn("sk-fake", out)
        self.assertIn("privacy check: 8 finding(s) (Hermes Agent v1.0.0 (2026.9.24))", out)
        # --apply runs every fix but never deletes the key copies: it asks.
        result = self.run_check(tmp, home, "--strict", "--apply")
        calls = (home / "calls.log").read_text()
        for fix in ("config set security.allow_lazy_installs false", "config set tools.connectors.enabled false",
                    "plugins disable google\n", "plugins disable google_chat-platform"):
            self.assertIn(fix, calls)
        self.assertNotIn("plugins disable telegram-platform", calls)
        self.assertTrue((home / ".env.bak-20261208T234134Z").exists())
        self.assertIn("ask the user, then run: rm", result.stdout)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_relaxed_profiles_report_plugins_and_key_copies(self):
        plugins = [{"name": "google", "status": "enabled", "source": "catalog:official@ce5fd3d4"},
                   {"name": "google_chat-platform", "status": "enabled", "source": "bundled"}]
        tmp, home = self.fake_home("Hermes Agent v1.0.0 (2026.9.24)", {"model": {"provider": "custom:kubetee"}},
                                   plugins, env_bak=True)
        out = self.run_check(tmp, home).stdout
        self.assertIn("FINDING: plugin google (catalog:official@ce5fd3d4) is on", out)
        self.assertIn("FINDING: plugin google_chat-platform (bundled) is on", out)
        self.assertIn("FINDING: copies of .env left by a Hermes update", out)
        self.assertNotIn("allow_lazy_installs", out)          # strict only
        self.assertNotIn("providers are not disabled", out)
        # Before Hermes 1.0.0 there is no Hermes Cloud: no transfer note.
        tmp, home = self.fake_home("Hermes Agent v0.23.6 (2026.9.24)", {"model": {"provider": "custom:kubetee"}})
        out = self.run_check(tmp, home).stdout
        self.assertNotIn("hermes cloud transfer", out)
        self.assertIn("privacy check: 0 finding(s) (Hermes Agent v0.23.6 (2026.9.24))", out)

    def test_google_chat_messages_are_a_chat_platform(self):
        tmp, home = self.fake_home("Hermes Agent v1.0.0 (2026.9.24)", {"model": {"provider": "custom:kubetee"}},
                                   tools={"google_chat": ["web"]})
        (home / ".env").write_text("KUBETEE_API_KEY=sk-fake-not-a-key\nGOOGLE_CHAT_PROJECT_ID=p\n")
        out = self.run_check(tmp, home).stdout
        self.assertIn("tools that reach other services are on for google_chat: web", out)
        self.assertIn("NOTE: messages to this profile also pass through google_chat", out)

    def test_strict_apply_repeats_on_1_0_0_and_runs_once_before(self):
        block = self.block_with("--strict --apply")
        self.assertIn('case "${HERMES_VERSION:-}" in 0.*) passes=1 ;; *) passes=3 ;; esac', block)
        loop = block.split('if test "$PROFILE" = kubetee-tee; then\n', 1)[1].split("  else\n", 1)[0]
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "scripts").mkdir()
        # A stand-in check: prints "fixed:" on its first two --apply runs, then nothing to fix.
        (tmp / "scripts" / "kubetee-privacy-check.py").write_text(
            "import os, sys\nn = os.path.join(os.path.dirname(__file__), 'n')\n"
            "k = int(open(n).read()) if os.path.exists(n) else 0\n"
            "if '--apply' in sys.argv:\n    open(n, 'w').write(str(k + 1))\n"
            "    print('fixed: x' if k < 2 else 'nothing')\nelse:\n    print('privacy check: 0 finding(s)')\n")
        shells = [s for s in ("/bin/bash", "/bin/zsh") if Path(s).exists()]
        for shell in shells:
            for version, runs in (("1.0.0", 3), ("0.23.6", 1), ("", 3)):
                (tmp / "scripts" / "n").unlink(missing_ok=True)
                script = "sleep() { :; }\npython3() { %s \"$@\"; }\nHOME_DIR=%s\nHERMES_VERSION=%s\n%s" % (
                    sys.executable, shlex_quote(str(tmp)), version, loop)
                result = subprocess.run([shell, "-c", script], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, (shell, version, result.stderr))
                self.assertEqual(int((tmp / "scripts" / "n").read_text()), runs, (shell, version))
                self.assertTrue(result.stdout.endswith("privacy check: 0 finding(s)\n"), result.stdout)


def shlex_quote(text):
    import shlex
    return shlex.quote(text)


class ReviewFixtureTest(unittest.TestCase):
    """Fixture runs of the blocks the 1.4.1 review fixes changed, from the published bytes, in bash and zsh."""

    SHELLS = ("/bin/bash", "/bin/zsh")

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.blocks = re.findall(r"```bash\n(.*?)```", cls.doc, flags=re.DOTALL)

    def block(self, needle):
        found = [b for b in self.blocks if needle in b]
        self.assertEqual(len(found), 1, needle)
        return found[0]

    def home(self):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["chmod", "-R", "u+w", str(home)])
        self.addCleanup(shutil.rmtree, home, True)
        (home / ".config" / "kubetee").mkdir(parents=True)
        (home / "bin").mkdir()
        (home / "bin" / "python3").symlink_to(sys.executable)
        return home

    @staticmethod
    def fake(path, script):
        path.write_text("#!/bin/sh\n" + script)
        path.chmod(0o755)

    def run_block(self, shell, block, home, **env):
        return subprocess.run([shell, "-c", block], capture_output=True, text=True, cwd=str(home),
                              env={"HOME": str(home), "PATH": "%s/bin:/usr/bin:/bin" % home, **env})

    def test_codex_kubetee_refuses_a_missing_effort(self):
        """S4: no stored effort and no KUBETEE_EFFORT stops the launcher; it never falls back to high."""
        launcher = heredoc(self.doc, 'cat > "$HOME/.local/bin/codex-kubetee.new" <<\'EOF\'')
        home = self.home()
        conf = home / ".config" / "kubetee"
        (conf / "codex.key").write_text("sk-test-not-a-real-key\n")
        (conf / "codex.model").write_text("vendor/model-tee\n")
        path = home / "codex-kubetee"
        path.write_text(launcher)
        self.fake(home / "bin" / "codex", 'printf "%s\\n" "$@" > "$HOME/codex-args"\n')
        env = {"HOME": str(home), "PATH": "%s/bin:/usr/bin:/bin" % home}
        result = subprocess.run(["/bin/sh", str(path), "exec", "x"], capture_output=True, text=True,
                                cwd=str(home), env=env)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("no effort in %s/codex.effort; run the KubeTEE skill again" % conf, result.stderr)
        self.assertFalse((home / "codex-args").exists())
        for stored, override, expected in (("max\n", None, "xhigh"), (None, "low", "low")):
            with self.subTest(stored=stored, override=override):
                (conf / "codex.effort").unlink(missing_ok=True)
                if stored:
                    (conf / "codex.effort").write_text(stored)
                run_env = dict(env, **({"KUBETEE_EFFORT": override} if override else {}))
                result = subprocess.run(["/bin/sh", str(path), "exec", "x"], capture_output=True, text=True,
                                        cwd=str(home), env=run_env)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('model_reasoning_effort="%s"' % expected, (home / "codex-args").read_text())

    def test_default_codex_block_fails_when_its_python_step_fails(self):
        """S8: a failed config.toml step must fail the block, not end with exit 0 after `codex mcp list`."""
        block = self.block('CH="${CODEX_HOME:-$HOME/.codex}"\nmkdir -p "$CH"')
        for shell in self.SHELLS:
            with self.subTest(shell=shell, case="no codex.model"):
                home = self.home()
                (home / ".codex").mkdir()
                (home / ".codex" / "config.toml").write_text('model = "gpt-5"\n')
                self.fake(home / "bin" / "codex", 'echo "$*" >> "$HOME/codex-calls"\n')
                result = self.run_block(shell, block, home)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("config.toml was not updated", result.stdout)
                self.assertFalse((home / "codex-calls").exists())
                self.assertEqual((home / ".codex" / "config.toml").read_text(), 'model = "gpt-5"\n')
            with self.subTest(shell=shell, case="success"):
                conf = home / ".config" / "kubetee"
                (conf / "codex.model").write_text("vendor/model-tee\n")
                (conf / "codex.effort").write_text("max\n")
                result = self.run_block(shell, block, home)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('model_reasoning_effort = "xhigh"', (home / ".codex" / "config.toml").read_text())
                self.assertEqual((home / "codex-calls").read_text(), "mcp list --json\nmcp list\n")

    def test_opencode_settings_stay_read_only_when_the_setup_step_fails(self):
        """N11: the settings directory goes back to 0555 on the failure path too."""
        block = self.block("OPENCODE_DISABLE_PROJECT_CONFIG=1").replace("FAST=\n", "FAST=vendor/plain\n", 1)
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                home = self.home()
                conf = home / ".config" / "kubetee"
                (conf / "opencode.model").write_text("vendor/model-tee\n")
                (conf / "opencode.info.json").write_text(json.dumps({"vendor/model-tee": {"context": 1, "output": 1}}))
                result = self.run_block(shell, block, home)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("refusing vendor/plain", result.stderr)
                cfg = home / ".config" / "opencode-kubetee" / "config" / "opencode"
                self.assertEqual(cfg.stat().st_mode & 0o777, 0o555)
                self.assertFalse((home / ".local" / "bin" / "opencode-kubetee").exists())

    def test_other_agents_curl_gets_the_key_on_stdin_not_argv(self):
        """N6: the key is not on curl's command line (visible in ps)."""
        block = self.block('Reply with exactly: KubeTEE OK"}],').replace("MODEL=\n", "MODEL=vendor/model-tee\n", 1)
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                home = self.home()
                self.fake(home / "bin" / "curl", 'printf "%s\\n" "$@" > "$HOME/curl-args"\ncat > "$HOME/curl-stdin"\n')
                result = self.run_block(shell, block, home, KUBETEE_API_KEY="sk-test-not-a-real-key")
                self.assertEqual(result.returncode, 0, result.stderr)
                args = (home / "curl-args").read_text()
                self.assertNotIn("sk-test-not-a-real-key", args)
                self.assertIn("-H\n@-\n", args)
                self.assertEqual((home / "curl-stdin").read_text(), "Authorization: Bearer sk-test-not-a-real-key\n")


# --------------------------------------------------------------------------- 1.5.0: the simpler flow

# A stand-in for `btcli`: answers from $HOME/btcli.json (key: the command words), logs every call.
FAKE_BTCLI = r'''#!/usr/bin/env python3
import json, os, sys
home = os.path.expanduser("~")
state = json.load(open(os.path.join(home, "btcli.json")))
a = sys.argv[1:]
with open(os.path.join(home, "btcli-calls"), "a") as f:
    f.write(" ".join(a) + "\n")
key = None
for i, word in enumerate(a):
    if word == "list-models":
        key = "list-models"
    elif word in ("gamma", "wallet", "service", "stake") and key is None and i + 1 < len(a):
        key = word + " " + a[i + 1]
answer = state.get(key, {"exit": 2, "stderr": "fake btcli: no answer for %s" % key})
if isinstance(answer, dict) and "exit" in answer:
    sys.stderr.write(answer.get("stderr", "") + "\n")
    sys.exit(answer["exit"])
print(json.dumps(answer))
'''


def fake_tools(home, btcli=None, claude_auth=None):
    """bin/ with a fake btcli (answers in btcli.json) and, if asked, a fake claude for `auth status`."""
    b = Path(home) / "bin"
    b.mkdir(parents=True, exist_ok=True)
    if not (b / "python3").exists():
        (b / "python3").symlink_to(sys.executable)
    if btcli is not None:
        (b / "btcli").write_text(FAKE_BTCLI.replace("/usr/bin/env python3", sys.executable))
        (b / "btcli").chmod(0o755)
        (Path(home) / "btcli.json").write_text(json.dumps(btcli))
    if claude_auth is not None:
        (b / "claude").write_text("#!/bin/sh\nprintf '%%s\\n' '%s'\n" % json.dumps(claude_auth))
        (b / "claude").chmod(0o755)
    return {"HOME": str(home), "PATH": "%s:/usr/bin:/bin" % b}


def catalog(ids):
    return {"status": 200, "signed": True, "body": {"object": "list", "data": [
        {"id": i, "mode": "embedding" if "minilm" in i else "chat", "max_input_tokens": 1000} for i in ids]}}


NOT_ACTIVE_FIXTURE = 'NOT_ACTIVE_YET = {"claude-code": {"%s"}, "codex": {"%s"}}'


def run_model_choices(home, ids, setups, model, not_active=None, public="http://127.0.0.1:9/public/model_hub", rows=None):
    """The Model choices block with CATALOG=hotkey. The public list (prices) is unreachable unless given."""
    doc = full_skill()
    script = heredoc(doc, MODEL_CHOICES).replace("https://llm.kubetee.ai/public/model_hub", public)
    if not_active:
        script = script.replace("NOT_ACTIVE_YET = {}", NOT_ACTIVE_FIXTURE % (not_active, not_active))
        assert not_active in script
    env = fake_tools(home, {"list-models": rows or catalog(ids)})
    return subprocess.run([sys.executable, "-I", "-c", script, "w", "h", setups, model, "", "hotkey"],
                          capture_output=True, text=True, env=env)


MODEL_CHOICES = 'python3 - "$WALLET" "$HOTKEY" "$SETUPS" "$MODEL" "${PROFILE:-}" "$CATALOG" <<\'EOF\''


class SimpleFlowTest(unittest.TestCase):
    """1.5.0: three pauses, one form up front, one money confirmation, Default or Confidential per agent."""

    SHELLS = ("/bin/bash", "/bin/zsh")
    FORM = (
        "Create a new\n   dedicated wallet without a password, or use an existing wallet (which\n   one)?",
        "How much KubeTEE\n   credit do you want to buy now?",
        "Which KubeTEE agents do you want?",
        "Which model for your KubeTEE agents?",
        "Pay with TAO, or by burning SN90 alpha stake on validator\n  `<validator hotkey>`?",
        "keep it once as `<name>.before-kubetee` and replace it, or skip that\n  agent?",
        "Tell me if you want any of\nthese changed.",
        "Set up KubeTEE in the new `kubetee-tee` profile\n  only, or in all your Hermes profiles, `default` included?",
    )

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.blocks = re.findall(r"```bash\n(.*?)```", cls.doc, flags=re.DOTALL)

    def block(self, needle):
        found = [b for b in self.blocks if needle in b]
        self.assertEqual(len(found), 1, needle)
        return found[0]

    def home(self):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        (home / ".config" / "kubetee").mkdir(parents=True)
        return home

    def test_the_kubetee_agent_is_always_strict_and_the_users_agent_gets_a_notice(self):
        form = self.doc.split("### Pause 1: the form", 1)[1].split("### Pause 2", 1)[0]
        flat = " ".join(form.split())
        self.assertIn("gets a new, separate KubeTEE agent under the Confidential profile (Confidential Computing, TEE)",
                      flat)
        self.assertIn("the Confidential profile is not applied there", flat)
        self.assertIn("Never offer the agent the user already uses on its own", flat)
        self.assertNotIn("Default: add KubeTEE", form)
        pause3 = " ".join(self.doc.split("### Pause 3", 1)[1].split("## Rules", 1)[0].split())
        self.assertIn("the Confidential profile (Confidential Computing, TEE) is not applied", pause3)
        self.assertIn("list the privacy check's `FINDING` lines under it as information, not as questions", pause3)
        self.assertNotIn("Apply all", self.doc)
        self.assertNotIn("which ones?", self.doc)
        setups = " ".join(self.doc.split("### The two setups", 1)[1].split("#### Agent key", 1)[0].split())
        self.assertIn("every setup block refuses any other id", setups)
        # The launchers pass --model through, and Claude Code's /model lists every id of the key.
        self.assertIn("are not checked: use only `-tee` ids there", setups)
        self.assertNotIn("a hard rule", setups)
        self.assertIn("only together with the KubeTEE agent, never on its own", setups)
        self.assertIn("It may use every KubeTEE chat model, `-tee` or not.", setups)
        # User-facing text no longer names a "relaxed" policy (the record keeps the value).
        prose = re.sub(r"```.*?```", "", self.doc, flags=re.DOTALL)
        self.assertNotRegex(prose, r"(?i)\brelaxed\b")

    PACKAGES = {"claude-code": ("claude", "@anthropic-ai/claude-code"), "codex": ("codex", "@openai/codex"),
                "opencode": ("opencode", "opencode-ai"), "kimi-code": ("kimi", "@moonshot-ai/kimi-code")}

    def install_cli(self, cli, node="v22.22.3", npm_fails=False, on_path=True, have_npm=True, binary=None,
                    latest="1.2.3", engines="", installed=None, with_npm=True, update=""):
        """Run Install a missing CLI with fake node and npm: npm 'installs' by writing the command.
        installed: the version of a CLI already there (with_npm: npm ls knows it)."""
        home = self.home()
        bin_dir, prefix = home / "bin", home / "npm-global"
        bin_dir.mkdir()
        (prefix / "bin").mkdir(parents=True)
        cmd, name = self.PACKAGES.get(cli, ("x", "x"))
        (bin_dir / "node").write_text("#!/bin/sh\necho %s\n" % node)
        target = (bin_dir if on_path else prefix / "bin") / cmd
        if installed:
            target.write_text("#!/bin/sh\necho %s\n" % installed)
        listed = json.dumps({"dependencies": {name: {"version": installed}}} if installed and with_npm else {})
        if have_npm:
            (bin_dir / "npm").write_text(
                "#!/bin/sh\necho \"$@\" >> %s/npm-calls\n"
                "case \"$1\" in prefix) echo %s;; ls) echo '%s';;\n"
                " view) case \"$3\" in dist-tags.latest) echo '%s';; engines.node) echo '%s';; esac;;\n"
                " install) %s;; esac\n"
                % (home, prefix, listed, latest, engines, "exit 1" if npm_fails else
                   "printf '%s' > %s; chmod +x %s" % (binary or "#!/bin/sh\\necho %s\\n" % latest, target, target)))
        for f in bin_dir.iterdir():
            f.chmod(0o755)
        script = heredoc(self.doc, 'python3 - "$CLI" "$UPDATE" <<\'EOF\'')
        env = {"HOME": str(home), "PATH": "%s:/usr/bin:/bin" % bin_dir}
        result = subprocess.run([sys.executable, "-I", "-c", script, cli, update], capture_output=True, text=True, env=env)
        calls = (home / "npm-calls").read_text() if (home / "npm-calls").exists() else ""
        result.home, result.target = home, target
        return result, calls

    def test_a_missing_cli_is_installed_with_npm_at_the_latest_release(self):
        script = heredoc(self.doc, 'python3 - "$CLI" "$UPDATE" <<\'EOF\'')
        for cli, (cmd, name) in self.PACKAGES.items():
            with self.subTest(cli=cli):
                result, calls = self.install_cli(cli)
                self.assertEqual(result.returncode, 0, result.stderr)
                # The package is named with the latest tag and no version.
                self.assertIn("install --global --no-fund --no-audit --engine-strict=false --allow-scripts=%s %s@latest\n" % (name, name),
                              calls)
                self.assertNotRegex(calls, re.escape(name) + r"@\d")
                self.assertNotRegex(script, r"@\d+\.\d+")          # no version after any package name
                self.assertIn("installed %s:" % name, result.stdout)
                self.assertIn("(1.2.3)", result.stdout)
                self.assertIn("this skill was tested with %s " % cmd, result.stdout)
                tested = (result.home / ".config" / "kubetee" / (cli + ".cli-version")).read_text().split()
                self.assertEqual(tested[0], "1.2.3")
                self.assertIn(" %s" % tested[1], self.doc.split("tested_with:", 1)[1].split("\n", 1)[0])
        for word in ("canary", "@next", "@beta", "--tag=next"):
            self.assertNotIn(word, script)
        with self.subTest(case="a pre-release is never taken as the latest"):
            result, calls = self.install_cli("codex", latest="1.3.0-beta.1")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("npm did not return the latest release", result.stderr)
            self.assertNotIn("install", calls)
        with self.subTest(case="below the floor: refused, whatever the release asks for"):
            for engines in ("", ">=24.15.0", ">=16"):
                result, calls = self.install_cli("kimi-code", node="v22.18.0", engines=engines)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Node.js v22.18.0 is too old for kimi: Node.js 22.19 or newer with npm is needed", result.stderr)
                self.assertNotIn("install", calls)
        with self.subTest(case="between the floor and what the release asks for: installed, with the warning"):
            result, calls = self.install_cli("kimi-code", node="v22.22.3", engines=">=24.15.0")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("--engine-strict=false", calls)
            line = ("NODE WARNING: kimi 1.2.3 asks for Node.js 24.15 or newer; this computer has 22.22.3. It was "
                    "installed; if its check fails, update Node.js and run this again.")
            self.assertEqual(result.stdout.count("NODE WARNING:"), 1)
            self.assertIn(line + "\n", result.stdout)
            self.assertIn("installed @moonshot-ai/kimi-code:", result.stdout)
            stored = (result.home / ".config" / "kubetee" / "kimi-code.cli-version").read_text().splitlines()
            self.assertEqual(stored[1], line)
            # A second run finds the CLI installed and keeps the warning for the check's message.
            npm = result.home / "bin" / "npm"
            npm.write_text(npm.read_text().replace("ls) echo '{}'", "ls) echo '%s'" % json.dumps(
                {"dependencies": {"@moonshot-ai/kimi-code": {"version": "1.2.3"}}})))
            script = heredoc(self.doc, 'python3 - "$CLI" "$UPDATE" <<\'EOF\'')
            again = subprocess.run([sys.executable, "-I", "-c", script, "kimi-code", ""], capture_output=True, text=True,
                                   env={"HOME": str(result.home), "PATH": "%s:/usr/bin:/bin" % (result.home / "bin")})
            self.assertIn("kimi 1.2.3 is already installed", again.stdout)
            self.assertEqual((result.home / ".config" / "kubetee" / "kimi-code.cli-version").read_text().splitlines(),
                             ["1.2.3 2.9.0", line])
        with self.subTest(case="at or above what the release asks for: installed, no warning"):
            for node, engines in (("v24.15.0", ">=24.15.0"), ("v25.1.0", ">=24.15.0"), ("v22.22.3", ">=16"), ("v22.22.3", "")):
                result, calls = self.install_cli("kimi-code", node=node, engines=engines)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("NODE WARNING", result.stdout + result.stderr)
                stored = (result.home / ".config" / "kubetee" / "kimi-code.cli-version").read_text().splitlines()
                self.assertEqual(len(stored), 1)
        with self.subTest(case="no npm"):
            result, _ = self.install_cli("codex", have_npm=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("install it from https://nodejs.org", result.stderr)
        with self.subTest(case="npm fails"):
            result, _ = self.install_cli("opencode", npm_fails=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("never run npm as root", result.stderr)
        with self.subTest(case="not on PATH"):
            result, _ = self.install_cli("codex", on_path=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("which is not on PATH", result.stderr)
        with self.subTest(case="installed but no binary"):
            result, _ = self.install_cli("claude-code", binary="not a program\n")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("does not run", result.stderr)
        with self.subTest(case="bad CLI"):
            result, _ = self.install_cli("cursor")
            self.assertNotEqual(result.returncode, 0)
        form = " ".join(self.doc.split("### Pause 1: the form", 1)[1].split("### Pause 2", 1)[0].split())
        self.assertIn("as **Install and create**: this skill installs the CLI with npm, only with its KubeTEE agent", form)
        text = " ".join(self.doc.split("#### Install a missing CLI (coding CLIs)", 1)[1].split("```bash", 1)[0].split())
        for needle in ("at its latest release (npm's `latest` tag: never a beta, canary or `next` release)",
                       "No version is pinned: the versions in `tested_with`, at the top of `SKILL.md`, are the ones "
                       "this skill was tested with",
                       "is never updated without a yes, and never replaced by an older release",
                       "ask the user once with a question card. Say first",
                       "Answers: **Update it**; **Keep the installed version**.",
                       "On a yes run the block again with `UPDATE=yes`; on a no go on"):
            self.assertIn(needle, text)
        after = " ".join(self.doc.split("#### Install a missing CLI (coding CLIs)", 1)[1].split("#### Key, model", 1)[0].split())
        self.assertIn("The daily update job never installs or updates a CLI.", after)
        for b in self.blocks:
            if "kubetee-cli-update" in b or "kubetee-update.sh" in b:
                self.assertNotIn("npm install", b)

    def test_an_installed_cli_that_is_behind_is_updated_only_on_a_yes_and_never_downgraded(self):
        # Behind: the question, and nothing installed. A no is simply not running it again.
        result, calls = self.install_cli("codex", installed="1.0.0", latest="1.2.3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("UPDATE AVAILABLE: codex 1.0.0 is installed and the latest release is 1.2.3. Ask the user; "
                      "a no keeps 1.0.0", result.stdout)
        self.assertNotIn("install ", calls)
        self.assertIn("echo 1.0.0", result.target.read_text())
        self.assertEqual((result.home / ".config" / "kubetee" / "codex.cli-version").read_text().split()[0], "1.0.0")
        # The yes.
        result, calls = self.install_cli("codex", installed="1.0.0", latest="1.2.3", update="yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--engine-strict=false --allow-scripts=@openai/codex @openai/codex@latest\n", calls)
        self.assertIn("installed @openai/codex:", result.stdout)
        self.assertIn("echo 1.2.3", result.target.read_text())
        # Current, or newer than the latest tag: nothing, with or without a yes. Never a downgrade.
        for have in ("1.2.3", "1.10.0", "2.0.0"):
            for update in ("", "yes"):
                with self.subTest(have=have, update=update):
                    result, calls = self.install_cli("codex", installed=have, latest="1.2.3", update=update)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("codex %s is already installed" % have, result.stdout)
                    self.assertIn("The latest release is 1.2.3: nothing to do", result.stdout)
                    self.assertNotIn("UPDATE AVAILABLE", result.stdout)
                    self.assertNotIn("install ", calls)
                    self.assertIn("echo %s" % have, result.target.read_text())
        # Not installed with npm: left to its own updater, even on a yes.
        result, calls = self.install_cli("claude-code", installed="1.0.0", with_npm=False, update="yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("so this skill does not update it. The latest release is 1.2.3", result.stdout)
        self.assertNotIn("install ", calls)
        # The latest release cannot be read: nothing compared, nothing changed.
        result, calls = self.install_cli("codex", installed="1.0.0", latest="", update="yes")
        self.assertIn("nothing was compared or changed", result.stdout)
        self.assertNotIn("install ", calls)
        # No npm at all: an installed CLI is still reported, and nothing fails.
        result, _ = self.install_cli("codex", installed="1.0.0", have_npm=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not with npm", result.stdout)
        bad, _ = self.install_cli("codex", update="maybe")
        self.assertIn("UPDATE must be empty or yes", bad.stderr)

    def test_a_failed_check_names_the_installed_and_the_tested_version(self):
        for cli, label in (("claude-code", "Claude Code"), ("codex", "Codex"), ("opencode", "OpenCode"),
                           ("kimi-code", "Kimi Code")):
            hits = [b for b in self.blocks if '"~/.config/kubetee/%s.cli-version"' % cli in b]
            self.assertEqual(len(hits), 1, cli)
            self.assertIn('" (this is %s " + seen + "; this skill was tested with " + tested' % label, hits[0])
            self.assertIn('"check failed, nothing recorded: " + "; ".join(problems) + note)', hits[0])
            self.assertIn('note += "".join(". " + l for l in lines[1:2] if l.startswith("NODE WARNING:"))', hits[0])

    def test_the_first_lines_say_to_download_the_exact_file(self):
        head = self.doc.split("# KubeTEE onboarding\n", 1)[1][:700]
        for needle in ("**Use the exact file, never a summary.**", "a copy whose frontmatter has no `version:`",
                       "download it with the block below"):
            self.assertIn(needle, head)
        first = self.blocks[0]
        self.assertIn("curl -fsSL https://kubetee.ai/SKILL.md -o kubetee-SKILL.md", first)
        self.assertIn('"matches the " + n', first)
        self.assertIn('ok = {"index": got == e["sha256"], "scan result": scan["version"] == e["version"]', first)
        self.assertIn('scan["result"]["gate"] == "passed" and scan["files"]["SKILL.md"] == got', first)

    def test_the_first_block_checks_the_index_and_the_scan_result(self):
        """2.2.12: the downloaded file must match the index and be the file of the published scan result."""
        body = heredoc(self.blocks[0], "python3 - <<'EOF'")
        skill = (ROOT / "SKILL.md").read_bytes()
        digest, version = hashlib.sha256(skill).hexdigest(), re.search(rb"(?m)^version: (.*)$", skill).group(1).decode()
        base = "https://kubetee.ai/.well-known/skills/"
        index = {"skills": [{"name": "kubetee", "version": version, "sha256": digest}]}
        good = {"version": version, "result": {"gate": "passed"}, "files": {"SKILL.md": digest}}
        cases = {
            "all good": (index, good, 0, ["matches the index", "matches the scan result"]),
            "index differs": (dict(skills=[dict(index["skills"][0], sha256="0" * 64)]), good, 1,
                              ["does NOT match the index: stop", "matches the scan result"]),
            "another file scanned": (index, dict(good, files={"SKILL.md": "0" * 64}), 1,
                                     ["matches the index", "does NOT match the scan result: stop"]),
            "another version scanned": (index, dict(good, version="0.0.1"), 1, ["does NOT match the scan result: stop"]),
            "scan did not pass": (index, dict(good, result={"gate": "failed"}), 1, ["does NOT match the scan result: stop"]),
            "scan result not published": (index, None, 1, []),
        }
        for case, (idx, scan, code, lines) in cases.items():
            with self.subTest(case):
                work = Path(tempfile.mkdtemp())
                self.addCleanup(shutil.rmtree, work, True)
                (work / "kubetee-SKILL.md").write_bytes(skill)
                script = work / "first.py"
                script.write_text("import os\nos.chdir(%r)\n" % str(work) + body)
                routes = {base + "index.json": {"body": json.dumps(idx).encode().hex()}}
                routes[base + "skillspector.json"] = {"body": json.dumps(scan).encode().hex()} if scan else {"status": 404}
                result, _ = run_with_gateway(script, routes)
                self.assertEqual(result.returncode, code, result.stderr)
                for line in lines:
                    self.assertIn("kubetee-SKILL.md " + line, result.stdout)

    def test_the_agent_says_what_a_command_does_before_asking_to_run_it(self):
        """2.2.4: a user got three approval prompts before the agent had said what it was doing."""
        head = " ".join(self.doc.split("# KubeTEE onboarding\n", 1)[1].split("```bash", 1)[0].split())
        self.assertIn("**Say it first**, before running the block:", head)
        self.assertIn("Nothing is installed yet.", head)
        rules = " ".join(self.doc.split("## Rules for the agent", 1)[1].split("## Step 0", 1)[0].split())
        self.assertIn("**Say it first.** Before any command, tell the user in one plain sentence what it does and changes",
                      rules)
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        self.assertIn("Agents: before each command, tell the user in one sentence what it does", llms)
        form = " ".join((skill_parts.SKILL_DIR / "parts/first-time.md").read_text(encoding="utf-8").split())
        self.assertIn("Ask one question at a time, and wait for its answer before the next", form)
        self.assertIn("or fewer answers than there are `AGENT OPTION:` lines (five agents do not fit a card of four), "
                      "ask one yes/no card per `AGENT OPTION:` line instead, in the printed order, and never drop a line", form)

    def test_the_flow_and_every_question_come_first(self):
        order = [self.doc.index(h) for h in ("## The flow at a glance", "### Before the form", "### Pause 1: the form",
                                             "### Pause 2: the money confirmation",
                                             "### Pause 3: exceptions and the report",
                                             "## Rules for the agent", "## Step 0")]
        self.assertEqual(order, sorted(order))
        form = self.doc.split("### Pause 1: the form", 1)[1].split("### Pause 2", 1)[0]
        for question in self.FORM:
            self.assertIn(question, form)
        for item in ("1. **Wallet.**", "2. **Credit.**", "3. **Agents.**", "4. **Model.**",
                     "**Asked only when it applies**", "**Defaults, not asked.**"):
            self.assertIn(item, form)
        # Every item is explained in one sentence before it is asked.
        for item in re.findall(r"(?m)^\d\. \*\*[^*]+\*\*(.*?)Ask", form, flags=re.DOTALL):
            self.assertRegex(item, r"\*[A-Z][^*]+\.\*")
        pause2 = " ".join(self.doc.split("### Pause 2: the money confirmation", 1)[1].split("###", 1)[0].split())
        self.assertIn("credit: mint, then spend exactly what the mint returns. Yes?", pause2)
        self.assertIn("One explicit yes for that exact purchase covers both transactions", pause2)
        rules = " ".join(self.doc.split("## Rules", 1)[1].split("\n## ", 1)[0].split())
        self.assertIn("**One yes for the exact purchase.**", rules)
        self.assertNotIn("Ask before every money step", self.doc)
        self.assertNotIn("every money step", rules)

    def test_there_is_no_separate_key_step(self):
        heads = re.findall(r"(?m)^## (Step \d) — (.*)$", self.doc)
        self.assertEqual([h[0] for h in heads], ["Step 0", "Step 1", "Step 2", "Step 3", "Step 4", "Step 5"])
        self.assertEqual(dict(heads)["Step 4"], "set up the agents")
        self.assertNotIn("create an sk- key for the agent", self.doc)
        self.assertNotIn("Step 6", self.doc)
        step4 = self.doc.split("## Step 4", 1)[1].split("## Step 5", 1)[0]
        self.assertIn("#### Agent key (all agents)", step4)
        self.assertIn(self.block("generate-key"), step4)
        for needle in ("Run **Agent key (all agents)** with the key name `hermes` first",
                       "**Agent key (all agents)** with the CLI's\nname as key name"):
            self.assertIn(needle, step4)

    def test_claude_subscription_users_get_only_strict(self):
        form = self.doc.split("### Pause 1: the form", 1)[1].split("### Pause 2", 1)[0]
        self.assertIn("for Claude Code with a Claude subscription\nonly the new command is offered", form)
        before = self.block('print("claude uses a Claude subscription: offer only Confidential claude-kubetee')
        self.assertIn('if how in ("claude.ai", "oauth_token"):', before)
        claude = self.doc.split("### Claude Code\n", 1)[1].split("#### claude-kubetee launcher", 1)[0]
        self.assertIn("uses a Claude subscription: only Confidential claude-kubetee; Default is not offered", claude)
        block = self.block('CLAUDE_CFG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"\npython3 - "$CLAUDE_CFG"')
        for shell in self.SHELLS:
            for how, refused in (("oauth_token", True), ("claude.ai", True), ("none", False), ("api_key", False)):
                with self.subTest(shell=shell, how=how):
                    home = self.home()
                    env = fake_tools(home, claude_auth={"loggedIn": how != "none", "authMethod": how})
                    conf = home / ".config" / "kubetee"
                    (conf / "claude-code.key").write_text("sk-test-dummy\n")
                    for name, value in (("model", "vendor/m-tee"), ("effort", "high"), ("fast", "vendor/m-tee"),
                                        ("windows", "vendor/m-tee\t1000")):
                        (conf / ("claude-code." + name)).write_text(value + "\n")
                    (home / ".claude").mkdir()
                    (home / ".claude" / "settings.json").write_text('{"theme": "dark"}\n')
                    result = subprocess.run([shell, "-c", block], capture_output=True, text=True, env=env,
                                            cwd=str(home))
                    settings = (home / ".claude" / "settings.json").read_text()
                    if refused:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("signs in with a Claude subscription", result.stderr)
                        self.assertEqual(settings, '{"theme": "dark"}\n')
                        self.assertFalse((home / ".claude" / "settings.json.before-kubetee").exists())
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertIn("llm.kubetee.ai", settings)

    def test_the_relaxed_claude_kubetee_and_the_1_4_names_are_gone(self):
        for old in ("KUBETEE_CONFIDENTIAL", "claude-code.policy", "POLICY", "Claude Code, relaxed", "relaxed `claude-kubetee`",
                    "Update my default agent", "Install a new KubeTEE agent", "weekly", "Weekly", "every week",
                    "## Step 4 — create", "1.4.0", "1.4.1", "Mondays"):
            self.assertNotIn(old, self.doc, old)

    def test_daily_update_for_coding_clis_without_hermes(self):
        block = self.block("ai.kubetee.update.plist")
        self.assertIn("kubetee-cli-update.py --daily", self.doc.split("### Daily update (coding CLIs, optional)", 1)[1][:600])
        for shell in self.SHELLS:
            with self.subTest(shell=shell, os="missing script"):
                home = self.home()
                env = fake_tools(home)
                result = subprocess.run([shell, "-c", block], capture_output=True, text=True, env=env, cwd=str(home))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("run the Coding CLIs block of Step 0 first", result.stdout)
            for system in ("Darwin", "Linux"):
                with self.subTest(shell=shell, os=system):
                    home = self.home()
                    env = fake_tools(home)
                    b = home / "bin"
                    (home / ".config" / "kubetee" / "kubetee-cli-update.py").write_text("print('x')\n")
                    for name, script in (("uname", "echo %s\n" % system),
                                         ("id", "echo 501\n"),
                                         ("launchctl", 'echo "$*" >> "$HOME/launchctl-calls"\n'),
                                         # Like crontab, read all of stdin before installing it.
                                         ("crontab", 'if [ "$1" = -l ]; then cat "$HOME/crontab" 2>/dev/null; '
                                                     'else t="$(cat)"; printf "%s\\n" "$t" > "$HOME/crontab"; fi\n')):
                        (b / name).write_text("#!/bin/sh\n" + script)
                        (b / name).chmod(0o755)
                    (home / "crontab").write_text("5 4 * * * /usr/bin/true # mine\n")
                    for _ in range(2):          # a second run replaces the one job
                        result = subprocess.run([shell, "-c", block], capture_output=True, text=True, env=env,
                                                cwd=str(home))
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    if system == "Darwin":
                        import plistlib
                        plist = plistlib.loads((home / "Library/LaunchAgents/ai.kubetee.update.plist").read_bytes())
                        self.assertEqual(plist["ProgramArguments"][1:],
                                         [str(home / ".config/kubetee/kubetee-cli-update.py"), "--daily"])
                        self.assertEqual(plist["StartCalendarInterval"], {"Hour": 9, "Minute": 0})
                        calls = (home / "launchctl-calls").read_text()
                        self.assertIn("bootstrap gui/501 ", calls)
                        self.assertIn("bootout gui/501/ai.kubetee.update", calls)
                    else:
                        tab = (home / "crontab").read_text().splitlines()
                        self.assertEqual(tab[0], "5 4 * * * /usr/bin/true # mine")
                        self.assertEqual(len([l for l in tab if "kubetee-cli-update.py" in l]), 1)
                        self.assertRegex(tab[1], r'^0 9 \* \* \* ".*python.*" ".*kubetee-cli-update.py" --daily$')

    def test_step0_saves_the_coding_cli_update_script(self):
        block = self.block('"""Update this skill in every coding CLI')
        self.assertTrue(block.startswith('mkdir -p "$HOME/.config/kubetee" && chmod 700 "$HOME/.config/kubetee" &&\n'
                                         'cat > "$HOME/.config/kubetee/kubetee-cli-update.py" <<\'EOF\'\n'))
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                home = self.home()
                result = subprocess.run([shell, "-c", block], capture_output=True, text=True, env=fake_tools(home))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "coding CLIs: no installed.json\ncoding CLIs: none recorded by this skill\n")
                self.assertTrue((home / ".config/kubetee/kubetee-cli-update.py").is_file())

    def test_alpha_stake_is_a_payment_option_and_never_executed_by_a_block(self):
        stake = [b for b in self.blocks if "mint-with-stake" in b]
        self.assertEqual(len(stake), 3)        # the quote, the preview and the mint command
        for b in stake:
            self.assertIn("--dry-run", b)
            self.assertNotIn("--yes", b)
        step3 = " ".join(self.doc.split("## Step 3", 1)[1].split("## Step 4", 1)[0].split())
        self.assertIn("Only SN90 stake works: stake on another subnet would mint gamma on that subnet", step3)
        before = self.block('print("SN90 stake: none (offer only TAO)")')
        self.assertIn('r.get("netuid") == 90', before)

    def test_before_the_form_reports_agents_launchers_wallets_and_stake(self):
        block = self.block('print("SN90 stake: none (offer only TAO)")')
        home = self.home()
        env = fake_tools(home, {
            "wallet list": {"coldkeys": [{"coldkey": "kubetee-agent", "hotkeys": [{"name": "default"}]}]},
            "stake list": [{"wallet": "kubetee-agent", "netuid": 90, "hotkey": "5Validator", "available_amount": 12.5,
                            "value_tao": 0.14},
                           {"wallet": "kubetee-agent", "netuid": 28, "hotkey": "5Other", "available_amount": 3.0}]},
            claude_auth={"loggedIn": True, "authMethod": "claude.ai"})
        (home / ".local" / "bin").mkdir(parents=True)
        (home / ".local" / "bin" / "codex-kubetee").write_text("#!/bin/sh\nexec mine\n")
        # An agent that never ran here is not started (its first command would create its home).
        for name in ("claude", "hermes"):
            (home / "bin" / name).write_text("#!/bin/sh\necho started > \"$HOME/%s-was-started\"\necho '{}'\n" % name)
            (home / "bin" / name).chmod(0o755)
        before = sorted(str(f.relative_to(home)) for f in home.rglob("*"))
        fresh = subprocess.run(["/bin/bash", "-c", block], capture_output=True, text=True, env=env, cwd=str(home))
        self.assertEqual(fresh.returncode, 0, fresh.stderr)
        self.assertIn("claude signs in with: none (Claude Code has no settings on this computer", fresh.stdout)
        self.assertIn("Hermes profiles: none yet", fresh.stdout)
        self.assertEqual(sorted(str(f.relative_to(home)) for f in home.rglob("*") if f.name != "btcli-calls"), before)
        fake_tools(home, claude_auth={"loggedIn": True, "authMethod": "claude.ai"})
        (home / "bin" / "hermes").write_text("#!/bin/sh\nprintf ' Profile   Model\\n default   m1\\n work      m2\\n'\n")
        (home / ".claude.json").write_text("{}")
        (home / ".hermes").mkdir()
        for shell in self.SHELLS:
            with self.subTest(shell=shell):
                result = subprocess.run([shell, "-c", block], capture_output=True, text=True, env=env, cwd=str(home))
                self.assertEqual(result.returncode, 0, result.stderr)
                out = result.stdout
                self.assertIn("Hermes profiles:\n   Profile   Model\n   default   m1\n   work      m2\n", out)
                self.assertIn("Claude Code: %s/bin/claude" % home, out)
                self.assertIn("Codex: not installed", out)
                self.assertIn("claude uses a Claude subscription: offer only Confidential claude-kubetee", out)
                self.assertIn("codex-kubetee: exists, not written by this skill", out)
                self.assertIn("wallet kubetee-agent: hotkeys default", out)
                self.assertIn("SN90 stake: wallet kubetee-agent, validator 5Validator: 12.5 alpha available", out)
                self.assertIn("stake on other subnets: it cannot pay KubeTEE", out)
                calls = (home / "btcli-calls").read_text()
                self.assertNotIn("--yes", calls)
                self.assertNotIn("-w ", calls)          # nothing is signed

    def preview(self, home, pay, state, cap="", tao="0.0066", alpha="1.2", usd="1"):
        block = self.block('wallet, hotkey, pay, tao, alpha, origin, cap, service, usd, d = sys.argv[1:11]')
        block = block.replace("PAY=\n", "PAY=%s\n" % pay, 1).replace("DAILY_CAP=\n", "DAILY_CAP=%s\n" % cap, 1)
        pre = "WALLET=w\nHOTKEY=h\nSERVICE=%s\nTAO=%s\nALPHA=%s\nORIGIN=5Validator\nUSD=%s\n" % (SERVICE, tao, alpha, usd)
        env = fake_tools(home, state)
        return subprocess.run(["/bin/zsh" if pay == "alpha" else "/bin/bash", "-c", pre + block],
                              capture_output=True, text=True, env=env, cwd=str(home))

    def state(self, deposit=None, free=1.0, spend_violations=("the deposit can spend 0 gamma now",)):
        mint = {"ok": True, "signer_address": "5Cold", "args": {"hotkey_ss58": "5Hot"}, "fee_tao": 0.0008,
                "spend_tao": 0.0066, "violations": [], "warnings": [],
                "preview": {"gamma": "1.01", "minimum_gamma": "0.96", "deposit_balance_gamma": deposit}}
        stake = dict(mint, spend_tao=None, fee_tao=0.0006)
        return {"gamma mint": mint, "gamma mint-with-stake": stake,
                "gamma spend": {"ok": False, "signer_address": "5Hot", "args": {"service_hotkey_ss58": SERVICE},
                                "violations": list(spend_violations)},
                "wallet balance": {"free_tao": free},
                "service balance": {"hotkey": "5Hot", "credited_usd": "2", "used_usd": "1", "remaining_usd": "1"}}

    def test_preview_the_purchase_is_one_summary_of_both_transactions(self):
        home = self.home()
        result = self.preview(home, "tao", self.state())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PAY: τ0.0066 for the mint + network fee τ0.0008 = τ0.0074 in total", result.stdout)
        self.assertIn("CREDIT: about 1.01 USD (at least 0.96)", result.stdout)
        self.assertIn("DAILY CAP: none", result.stdout)
        self.assertTrue(result.stdout.rstrip().endswith("credit-before.json"), result.stdout)
        saved = home / ".config" / "kubetee-onboarding" / "credit-before.json"
        self.assertEqual(json.loads(saved.read_text()), {"hotkey": "5Hot", "credited_usd": "2"})
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        calls = (home / "btcli-calls").read_text()
        self.assertIn("gamma spend --netuid 90 --service-hotkey %s --proxy-for self --amount-gamma 1.01" % SERVICE, calls)
        self.assertNotIn("--yes", calls)
        self.assertNotIn("--daily-spend-cap-gamma", calls)
        with self.subTest(case="alpha"):
            home = self.home()
            result = self.preview(home, "alpha", self.state())
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("PAY: burn 1.2 alpha of SN90 stake on 5Validator + network fee τ0.0006", result.stdout)
            self.assertIn("gamma mint-with-stake --netuid 90 --hotkey w/h --origin-hotkey 5Validator --amount-alpha 1.2",
                          (home / "btcli-calls").read_text())
        with self.subTest(case="daily cap on a new deposit"):
            home = self.home()
            result = self.preview(home, "tao", self.state(), cap="5")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("--daily-spend-cap-gamma 5", (home / "btcli-calls").read_text())
            self.assertIn("DAILY CAP: 5 gamma", result.stdout)
        with self.subTest(case="no cap on an existing deposit"):
            home = self.home()
            result = self.preview(home, "tao", self.state(deposit="3"), cap="5")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("--daily-spend-cap-gamma", (home / "btcli-calls").read_text())
        with self.subTest(case="fund first"):
            home = self.home()
            result = self.preview(home, "tao", self.state(free=0.001))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("FUND: the coldkey has τ0.001 free and needs τ0.0074", result.stderr)
            self.assertIn("to 5Cold", result.stderr)
            self.assertFalse((home / ".config" / "kubetee-onboarding" / "credit-before.json").exists())
        with self.subTest(case="another spend violation"):
            home = self.home()
            result = self.preview(home, "tao", self.state(spend_violations=("the service is paused",)))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("the spend preview is not clean", result.stderr)
        with self.subTest(case="a new hotkey has no deposit before its first mint"):
            home = self.home()
            new = "there is no gamma deposit at 5Hot on this subnet"   # btcli 11.3.8 and 11.3.11, word for word
            result = self.preview(home, "tao", self.state(spend_violations=(new,)))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("funds: ok", result.stdout)
            result = self.preview(self.home(), "alpha", self.state(spend_violations=(new,)))
            self.assertEqual(result.returncode, 0, result.stderr)
        with self.subTest(case="no deposit at another hotkey"):
            other = "there is no gamma deposit at 5Other on this subnet"
            result = self.preview(self.home(), "tao", self.state(spend_violations=(other,)))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("the spend preview is not clean", result.stderr)
        with self.subTest(case="no deposit when paying from the deposit"):
            new = "there is no gamma deposit at 5Hot on this subnet"
            result = self.preview(self.home(), "deposit", self.state(spend_violations=(new,)), usd="2")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("the spend preview is not clean", result.stderr)
        with self.subTest(case="deposit only"):
            home = self.home()
            result = self.preview(home, "deposit", self.state(spend_violations=()), usd="2")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("PAY: nothing new; spend 2 gamma already in the deposit", result.stdout)
            self.assertNotIn("gamma mint", (home / "btcli-calls").read_text())
        with self.subTest(case="no PAY"):
            result = self.preview(self.home(), "", self.state())
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("set PAY to tao, alpha or deposit", result.stderr)

    def test_model_choices_read_the_catalog_with_the_hotkey_and_no_key(self):
        block = self.block('"list-models",\n                          "-w", wallet, "-H", hotkey, "--json"]')
        self.assertNotIn("Bearer", block)
        self.assertNotIn("sk-", block)
        ids = ["vendor/a-tee", "vendor/b", "sentence-transformers/all-minilm-l6-v2-tee", "vendor/c-tee"]
        home = self.home()
        result = run_model_choices(home, ids, "hermes:strict codex:default", "vendor/b")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("hermes strict: vendor/a-tee vendor/c-tee\n", result.stdout)
        self.assertIn("  vendor/a-tee | 1000 tokens | ? / ?", result.stdout)   # the public list is unreachable here
        self.assertIn("codex default: vendor/a-tee vendor/b vendor/c-tee\n", result.stdout)
        self.assertIn("  MODEL vendor/b: NOT eligible: ask for this agent's model", result.stdout)
        self.assertIn("ask the user for a model for: hermes:strict", result.stdout)
        self.assertNotIn("minilm", result.stdout.split("chat models (hotkey list):", 1)[1])
        calls = (home / "btcli-calls").read_text()
        self.assertIn("service call --netuid 90 list-models -w w -H h --json", calls)
        for setups in ("cursor:strict", "hermes:relaxed"):
            with self.subTest(setups=setups):
                bad = run_model_choices(self.home(), ids, setups, "")
                self.assertNotEqual(bad.returncode, 0)
                self.assertIn("set SETUPS to the chosen agents", bad.stderr)
        bad = run_model_choices(self.home(), ids, "", "")
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("set SETUPS to the chosen agents before the check with CATALOG=hotkey", bad.stderr)
        # A hotkey without credit: btcli answers 402 and prints nothing on stdout.
        home = self.home()
        script = heredoc(self.doc, MODEL_CHOICES).replace("https://llm.kubetee.ai/", "http://127.0.0.1:9/")
        env = fake_tools(home, {"list-models": {"exit": 1, "stderr": '{"error": "HTTP 402 from KubeTEE"}'}})
        result = subprocess.run([sys.executable, "-I", "-c", script, "w", "h", "hermes:strict", "", "", "hotkey"],
                                capture_output=True, text=True, env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("it needs credit on the hotkey", result.stderr)

    def test_model_choices_before_the_form_read_the_public_list_without_key_or_credit(self):
        """The model question is in the form: the public list needs no key and no credit."""
        import http.server
        import threading
        rows = [{"model_group": "vendor/a-tee", "mode": "chat", "max_input_tokens": 1000},
                {"model_group": "vendor/b", "mode": "chat"},
                {"model_group": "sentence-transformers/all-minilm-l6-v2-tee", "mode": "embedding"},
                {"model_group": "vendor/c-tee", "mode": "chat", "max_input_tokens": 2000.0,
                 "input_cost_per_token": 1.24e-06, "output_cost_per_token": 6e-06}]
        body = json.dumps(rows).encode()
        seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        script = heredoc(self.doc, MODEL_CHOICES)
        self.assertIn('urlopen("https://llm.kubetee.ai/public/model_hub"', script)
        self.assertIn("ctx.minimum_version = ssl.TLSVersion.TLSv1_3", script)
        public = "http://127.0.0.1:%d/public/model_hub" % server.server_port
        script = script.replace("https://llm.kubetee.ai/public/model_hub", public)
        script = script.replace("NOT_ACTIVE_YET = {}", NOT_ACTIVE_FIXTURE % ("vendor/c-tee", "vendor/c-tee"))
        home = self.home()
        env = fake_tools(home, {})

        def run(setups, model, source):
            return subprocess.run([sys.executable, "-I", "-c", script, "", "", setups, model, "", source],
                                  capture_output=True, text=True, env=env)
        form = run("", "", "public")
        self.assertEqual(form.returncode, 0, form.stderr)
        self.assertIn("chat models (public list): vendor/a-tee (1000 tokens) vendor/b (? tokens) "
                      "vendor/c-tee (2000 tokens)", form.stdout)
        self.assertIn("  vendor/c-tee | 2000 tokens | $1.24 / $6", form.stdout)
        self.assertIn("KubeTEE agents (Confidential): only the ids ending in -tee.", form.stdout)
        self.assertIn("vendor/c-tee: not active yet for Claude Code", form.stdout)
        self.assertNotIn("minilm", form.stdout)
        self.assertFalse((home / "btcli-calls").exists())
        self.assertEqual(seen, [("/public/model_hub", None)])
        chosen = run("claude-code:strict", "vendor/b", "public")
        self.assertEqual(chosen.returncode, 0, chosen.stderr)
        self.assertIn("claude-code strict: vendor/a-tee\n", chosen.stdout)
        self.assertIn("ask the user for a model for: claude-code:strict", chosen.stdout)
        bad = run("", "", "other")
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("set CATALOG to public or hotkey", bad.stderr)
        form_text = self.doc.split("### Pause 1: the form", 1)[1].split("### Pause 2", 1)[0]
        self.assertIn("Which model for your KubeTEE agents?", form_text)
        self.assertIn("  vendor/a-tee | 1000 tokens | ? / ?", form.stdout)
        # After the credit: the hotkey's catalog has no prices, so they come from the public list by id.
        seen.clear()
        ids = ["vendor/a-tee", "vendor/c-tee", "vendor/only-for-this-hotkey-tee"]
        hot = run_model_choices(self.home(), ids, "hermes:strict", "vendor/c-tee", public=public,
                                rows={"status": 200, "body": {"data": [{"id": i, "object": "model"} for i in ids]}})
        self.assertEqual(hot.returncode, 0, hot.stderr)
        self.assertIn("  vendor/c-tee | 2000 tokens | $1.24 / $6", hot.stdout)
        self.assertIn("  vendor/a-tee | 1000 tokens | ? / ?", hot.stdout)
        self.assertIn("  vendor/only-for-this-hotkey-tee | ? tokens | ? / ?", hot.stdout)
        self.assertIn("  MODEL vendor/c-tee: eligible", hot.stdout)
        self.assertEqual(seen, [("/public/model_hub", None)])
        self.assertNotIn("right after the credit is confirmed", self.doc.split("## Rules", 1)[0])

    def test_one_model_and_effort_for_every_agent_and_no_hardcoded_model(self):
        form = self.doc.split("### Pause 1: the form", 1)[1].split("### Pause 2", 1)[0]
        self.assertIn("*One model for every agent you chose.*", form)
        self.assertIn("| Fast/small model | the same model | `FAST` empty |", form)
        cli = self.block('NEEDS_FAST = {"claude-code", "opencode"}')
        self.assertIn("fast = (fast or stored_fast or model) if cli in NEEDS_FAST else fast", cli)
        before_errors = self.doc.split("## Errors", 1)[0]
        # 2.2.10: one maker prefix is a rule (never a full model id), in the Kimi Code recommendation only.
        rule = before_errors[before_errors.index("#### Recommended model (Kimi Code)"):
                             before_errors.index("#### Default kimi (Kimi Code)")]
        self.assertEqual(rule.count("moonshotai/"), 2)
        before_errors = before_errors.replace(rule, "")
        for model_id in ("moonshotai/", "z-ai/", "deepseek/", "xiaomi/", "openai/gpt"):
            self.assertNotIn(model_id, before_errors, model_id)


if __name__ == "__main__":
    unittest.main()


class Onboarding220Test(unittest.TestCase):
    """2.2.0: the agent's instructions, key names, and the defects four end-to-end runs found."""

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.blocks = re.findall(r"```bash\n(.*?)```", cls.doc, flags=re.DOTALL)

    def block(self, needle):
        hits = [b for b in self.blocks if needle in b]
        self.assertEqual(len(hits), 1, needle)
        return hits[0]

    def home(self):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        (home / "bin").mkdir()
        (home / "bin" / "python3").symlink_to(sys.executable)
        return home, {"HOME": str(home), "PATH": "%s/bin:/usr/bin:/bin" % home}

    def sh(self, script, env, shell="/bin/bash"):
        return subprocess.run([shell, "-c", script], capture_output=True, text=True, env=env, cwd=env["HOME"])

    def test_one_instruction_text_is_written_per_confidential_agent(self):
        save = self.block('cat > "$HOME/.config/kubetee/kubetee-instructions.py" <<')
        write = self.block('FILE="$HOME/.claude-kubetee/CLAUDE.md"')
        text = heredoc(self.doc, 'cat > "$HOME/.config/kubetee/kubetee-instructions.py" <<\'EOF\'')
        guide = text.split('TEXT = """', 1)[1].split('"""', 1)[0]
        self.assertLessEqual(len(guide.splitlines()), 45)
        self.assertLessEqual(len(guide.splitlines()), 30)
        for needle in ("{model}", "{skills}", "`GET https://llm.kubetee.ai/v1/models`",
                       "https://llm.kubetee.ai/gamma/pricing.json", "You have one KubeTEE MCP server, `kubetee`.",
                       "each tool's name starts with the name of the service behind it",
                       "{absent}", "updates of this setup: the `kubetee` skill",
                       "built into this agent, not provided by\nKubeTEE"):
            self.assertIn(needle, guide)
        self.assertIn("They may load on demand", text.split("ABSENT = ", 1)[1].split("BEGIN = ", 1)[0])
        # It copies no list: no Hub skill name, no MCP server or tool name, no product name.
        self.assertNotRegex(guide, r"kubetee-[a-z]|`[a-z]+-[A-Za-z_]+`")
        self.assertNotRegex(guide.lower(), CATALOG_NAMES)
        # Generic: no model id, no price and no limit in the text itself.
        self.assertNotRegex(guide, r"[a-z0-9.-]+/[a-z0-9.-]+-tee\b|\$\s?\d|\d+ ?(tokens|rpm|tpm)")
        files = {"claude-code": ".claude-kubetee/CLAUDE.md", "codex": ".codex-kubetee/AGENTS.md",
                 "opencode": ".config/opencode-kubetee/config/opencode/AGENTS.md", "kimi-code": ".kimi-code-kubetee/AGENTS.md"}
        # Each agent is told its own skills directory: the one the Hub sync installs into.
        dirs = self.block('claude-code:kubetee) SKILLS=')
        for cli, rel in files.items():
            folder = "~/%s/skills" % rel.rsplit("/", 1)[0]
            self.assertIn('"%s": "`%s`"' % (cli, folder), text)
            self.assertIn('%s:kubetee) SKILLS="$HOME/%s"' % (cli, folder[2:]), dirs)
        for shell in ("/bin/bash", "/bin/zsh"):
            home, env = self.home()
            self.assertIn("instructions script saved", self.sh(save, env, shell).stdout)
            script = home / ".config/kubetee/kubetee-instructions.py"
            self.assertEqual(script.stat().st_mode & 0o777, 0o600)
            for cli, rel in files.items():
                with self.subTest(shell=shell, cli=cli):
                    run = write.replace("CLI=\n", "CLI=%s\n" % cli, 1)
                    none = self.sh(run.replace("MODE=\n", "MODE=kubetee\n", 1), env, shell)
                    self.assertNotEqual(none.returncode, 0)
                    self.assertIn("no stored model", none.stdout)
                    (home / ".config/kubetee" / (cli + ".model")).write_text("vendor/first-tee\n")
                    default = self.sh(run.replace("MODE=\n", "MODE=default\n", 1), env, shell)
                    self.assertEqual(default.returncode, 0, default.stderr)
                    self.assertIn("no instruction file written", default.stdout)
                    self.assertFalse((home / rel).exists())
                    (home / rel).parent.mkdir(parents=True, exist_ok=True)
                    (home / rel).write_text("The user's own line.\n")
                    for model in ("vendor/first-tee", "vendor/second-tee"):
                        (home / ".config/kubetee" / (cli + ".model")).write_text(model + "\n")
                        done = self.sh(run.replace("MODE=\n", "MODE=kubetee\n", 1), env, shell)
                        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                        self.assertIn("instructions for %s (model %s) written to" % (cli, model), done.stdout)
                    body = (home / rel).read_text()
                    self.assertTrue(body.startswith("The user's own line.\n"))
                    self.assertIn("Your KubeTEE skills are the folders in `~/%s/skills`" % rel.rsplit("/", 1)[0], body)
                    self.assertEqual((home / (rel + ".before-kubetee")).read_text(), "The user's own line.\n")
                    self.assertEqual(body.count("kubetee-instructions begin"), 1)
                    self.assertIn("Your model is `vendor/second-tee`", body)
                    self.assertNotIn("vendor/first-tee", body)
                    again = self.sh(run.replace("MODE=\n", "MODE=kubetee\n", 1), env, shell)
                    self.assertIn("instructions already current", again.stdout)
            self.assertEqual((home / ".config/opencode-kubetee/config/opencode").stat().st_mode & 0o777, 0o555)
            (home / ".config/opencode-kubetee/config/opencode").chmod(0o755)
        # Every part that sets up a Confidential agent names the file; the order runs the block before the check.
        order = self.doc.split("### Coding CLIs: key, model and skills", 1)[1].split("Set `CLI`", 1)[0]
        self.assertLess(order.index("**KubeTEE skills (coding CLIs)**"), order.index("instructions (coding CLIs)**"))
        self.assertIn("`~/.claude-kubetee/CLAUDE.md`, which tells the agent its model, that only the", self.doc)
        self.assertIn("this skill never edits the user's own instruction file", self.doc)
        newest = changelog_entry("2.2.1")
        for cli in files:
            self.assertIn("KubeTEE instructions (coding CLIs)", newest["apply"][cli])

    def test_hermes_soul_gets_the_same_text_and_no_copy_of_an_untouched_template(self):
        soul = self.block('python3 - "$HOME_DIR/SOUL.md"')
        skills = self.block('kubetee-instructions.py" hermes "$HOME_DIR/SOUL.md"')
        key = self.block('python3 - "$KEYDIR" "$ENV_FILE"')
        save = self.block('cat > "$HOME/.config/kubetee/kubetee-instructions.py" <<')
        home, env = self.home()
        (home / "bin" / "hermes").write_text(
            '#!/bin/sh\ncase "$*" in\n  *"config env-path") echo "$HOME/.hermes/profiles/kubetee-tee/.env" ;;\n'
            '  *"config get model --json") echo \'{"default": "vendor/h-tee", "provider": "custom:kubetee"}\' ;;\nesac\n')
        (home / "bin" / "hermes").chmod(0o755)
        root = home / ".hermes"
        profile = root / "profiles" / "kubetee-tee"
        profile.mkdir(parents=True)
        (root / "SOUL.md").write_text("You are Hermes Agent.\n")
        (profile / "SOUL.md").write_text("You are Hermes Agent.\n")
        (profile / ".env").write_text("# Hermes template\n\n# EXAMPLE=1\n")
        keydir = home / ".config" / "kubetee-onboarding"
        keydir.mkdir(parents=True)
        (keydir / "key").write_text("sk-fake")
        (keydir / "alias").write_text("hermes-0a1b2c-261211")
        (home / ".config" / "kubetee" ).mkdir()
        (home / ".config" / "kubetee" / "kubetee-hub-sync.py").write_text("")
        pre = "PROFILE=kubetee-tee\n"
        out = self.sh(pre + key, env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("sk-fake", out.stdout)
        self.assertFalse((profile / ".env.before-kubetee").exists())
        self.assertEqual((profile / "scripts" / "kubetee-key-alias").read_text(), "hermes-0a1b2c-261211\n")
        self.assertEqual((profile / "scripts" / "kubetee-key-alias").stat().st_mode & 0o777, 0o600)
        out = self.sh(pre + soul, env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertFalse((profile / "SOUL.md.before-kubetee").exists())
        self.sh(save, env)
        out = self.sh(pre + skills, env, "/bin/zsh")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        text = (profile / "SOUL.md").read_text()
        self.assertTrue(text.startswith("# KubeTEE confidential agent"))   # what the privacy check looks for
        self.assertIn("# Using KubeTEE", text)
        self.assertIn("Your model is `vendor/h-tee`", text)
        # Hermes's own skills share `skills/`: the text names only where the Hub sync and this skill install.
        self.assertIn("Your KubeTEE skills are the folders in `skills/kubetee-hub` of this Hermes profile, plus the "
                      "`kubetee` skill in `skills/kubetee`.", " ".join(text.split()))
        self.assertNotIn("the `skills` directory of this Hermes profile", text)
        self.assertIn('os.path.join(home, "skills", "kubetee-hub")', skills)
        self.assertIn("`~/.hermes/profiles/<NAME>/skills/kubetee/SKILL.md`", self.doc)
        self.assertFalse((profile / "SOUL.md.before-kubetee").exists())
        self.assertIn("confidential rule already in", self.sh(pre + soul, env).stdout)
        self.assertEqual((profile / "SOUL.md").read_text(), text)
        # Files with the user's own content are kept once.
        (profile / "SOUL.md").write_text("My own soul.\n")
        (profile / ".env").write_text("OTHER=1\n")
        keydir.mkdir()
        (keydir / "key").write_text("sk-fake2")
        self.assertIn("kept the old .env as", self.sh(pre + key, env).stdout)
        self.assertIn("saved the previous SOUL.md as", self.sh(pre + soul, env).stdout)
        self.assertEqual((profile / "SOUL.md.before-kubetee").read_text(), "My own soul.\n")
        self.assertEqual((profile / ".env.before-kubetee").read_text(), "OTHER=1\n")

    def test_key_names_tell_computers_and_days_apart_without_personal_data(self):
        script = heredoc(self.doc, 'python3 - "$WALLET" "$HOTKEY" "$KEY_NAME" "$CAP" "$KEYDIR" <<\'EOF\'')
        home, env = self.home()
        fake_tools(home, {"service call": {"status": 200, "body": {"key": "sk-fake"}}})
        keydir = home / ".config" / "kubetee-onboarding"
        out = subprocess.run([sys.executable, "-I", "-c", script, "w", "h", "claude-code", "", str(keydir)],
                             capture_output=True, text=True, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        alias = (keydir / "alias").read_text()
        self.assertRegex(alias, r"^claude-code-[0-9a-f]{6}-\d{6}-[0-9a-f]{4}$")
        # D: a second setup of the same agent on the same computer and day gets another name.
        shutil.rmtree(keydir)
        subprocess.run([sys.executable, "-I", "-c", script, "w", "h", "claude-code", "", str(keydir)],
                       capture_output=True, text=True, env=env)
        second = (keydir / "alias").read_text()
        self.assertEqual(second[:-4], alias[:-4])
        self.assertNotEqual(second, alias)
        alias = second
        import socket
        self.assertNotIn(socket.gethostname().split(".")[0].lower() or "-", alias.replace("claude-code", ""))
        self.assertIn("--key-alias %s " % alias, (home / "btcli-calls").read_text())
        bad = subprocess.run([sys.executable, "-I", "-c", script, "w", "h", "My Agent", "", str(keydir)],
                             capture_output=True, text=True, env=env)
        self.assertIn("set KEY_NAME to the agent's name", bad.stderr)
        # A re-run uses the stored key file, never a lookup by name; Step 5 says where the name is kept.
        cli = self.block('NEEDS_FAST = {"claude-code", "opencode"}')
        self.assertIn('write(cli + ".alias", alias + "\\n")', cli)
        self.assertNotIn("list-keys", cli)
        step5 = self.doc.split("## Step 5 ", 1)[1].split("## Errors", 1)[0]
        self.assertIn("`~/.config/kubetee/<CLI>.alias`", step5)
        self.assertIn("a key created before version 2.2.0 is named plainly after its agent", " ".join(step5.split()))

    def test_a_missing_cli_is_said_in_one_line(self):
        setup_order = self.doc.split("Do the parts in this order",1)[1].split("#### Profile (Hermes)",1)[0]
        self.assertLess(setup_order.index("provider"), setup_order.index("model list"))
        self.assertLess(setup_order.index("model list"), setup_order.index("confidential settings"))
        self.assertIn("up to three times", self.doc.split("#### Provider (Hermes)", 1)[1].split("#### Model list (Hermes)", 1)[0])
        update = (skill_parts.PARTS_DIR / "hermes.md").read_text()
        # A heredoc terminator repeated on the next line runs as a command
        # (`EOF: command not found`, exit 127) after the block's own output.
        self.assertIsNone(re.search(r"(?m)^(EOF|PY)\n\1\n", self.doc), "a heredoc terminator is repeated")
        self.assertIn("On a first onboarding this is answered by the form's Hermes profiles card later", update)
        self.assertIn("after the model question (and in the same message as **Fund the wallet**", self.doc)

        for cli, marker, word in (("codex", "kubetee-launcher 2.2.18 codex", "Codex is not installed"),
                                  ("opencode", "kubetee-launcher 2.2.18 opencode\n", "OpenCode is not installed"),
                                  ("kimi-code", "kubetee-launcher 2.2.18 kimi-code", "Kimi Code is not installed")):
            with self.subTest(cli=cli):
                block = self.block("# " + marker)
                launcher = re.search(r"<<'EOF'\n(#!/bin/sh\n# %s.*?)\nEOF\n" % re.escape(marker), block, flags=re.DOTALL).group(1)
                home, env = self.home()
                conf = home / ".config" / "kubetee"
                conf.mkdir(parents=True)
                for name, value in (("key", "sk-fake"), ("model", "vendor/a-tee"), ("effort", "low")):
                    (conf / ("%s.%s" % (cli, name))).write_text(value + "\n")
                (home / "launcher").write_text(launcher + "\n")
                out = subprocess.run(["/bin/sh", str(home / "launcher"), "hi"], capture_output=True, text=True, env=env,
                                     cwd=str(home))
                self.assertNotEqual(out.returncode, 0)
                self.assertEqual(len(out.stderr.strip().splitlines()), 1, out.stderr)
                self.assertIn(word, out.stderr)
        # The Codex check says so too, without a traceback.
        check = self.block("mcpServerStatus/list").replace("MODE=\n", "MODE=default\n", 1)
        home, env = self.home()
        (home / ".config" / "kubetee").mkdir(parents=True)
        (home / ".config" / "kubetee" / "kubetee-record.py").write_text("raise SystemExit('must not record')\n")
        out = self.sh(check, env)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("check failed, nothing recorded: codex is not installed", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertNotIn("must not record", out.stderr)

    def test_codex_waits_for_the_kubetee_mcp_server_in_codex_kubetee_only(self):
        """`codex exec` omits a server that is still starting unless the server is required. A required
        server that cannot start stops Codex, so the user's own config never gets the line (R1)."""
        launcher = self.block("kubetee-launcher 2.2.18 codex")
        self.assertEqual(launcher.count('print("required = true")'), 1)
        default = self.block("# >>> kubetee tables")
        self.assertNotIn("required", default)
        self.assertNotIn("codex-kubetee/config.toml", default)
        part = self.doc.split("#### codex-kubetee launcher (Codex)", 1)[1].split("#### Check and record (Codex)", 1)[0]
        flat = " ".join(part.split())
        self.assertIn("never in the user's own `~/.codex/config.toml`", flat)
        self.assertIn("The launcher therefore does not start while the gateway cannot be reached", flat)
        codex = self.doc.split("#### Check and record (Codex)", 1)[1].split("**Undo (Codex).**", 1)[0]
        self.assertNotIn("the tools arrive next turn", codex)
        newest = changelog_entry("2.2.1")
        self.assertNotIn("Default codex (Codex)", newest["apply"]["codex"])
        self.assertIn("codex-kubetee launcher (Codex)", newest["apply"]["codex"])

    def test_codex_check_tests_what_the_model_sees(self):
        """2.2.1 A: Codex sends MCP tools as one `namespace` tool group. The count Codex itself lists says
        nothing about what the model was given, so the check asks the model and reports both."""
        codex = " ".join(self.doc.split("#### Check and record (Codex)", 1)[1].split("**Undo (Codex).**", 1)[0].split())
        for gone in ("lists its tools from the first turn", "the tools are listed but a call is refused",
                     "`/mcp` and `/skills` list the KubeTEE tools"):
            self.assertNotIn(gone, codex)
        for gone in ("gateway limitation", "gateway release", "does not receive", "not in the interactive session"):
            self.assertNotIn(gone, codex)
        self.assertNotRegex(codex, r"\$\s?\d|USD")
        for needle in ("inside one tool group of the type `namespace`",
                       "`MCP tools the model sees in codex exec`", "The expected answer is `yes`",
                       "`MCP tool call cancelled: interactive approval is unavailable in exec mode`",
                       "Use the interactive `codex-kubetee` for work that needs KubeTEE tools",
                       "Do not turn the approval off", "about 390,000 input tokens, two thirds of them cached",
                       "a claim without such a name counts as `no`"):
            self.assertIn(needle, codex)
        check = self.block("mcpServerStatus/list")
        self.assertIn("KUBETEE-TOOL: followed by the full name of one such tool", check)
        self.assertNotIn('print("MCP tools:"', check)
        self.assertNotIn("approve", self.block("kubetee-launcher 2.2.18 codex").split("default_tools_approval_mode", 1)[1][:20])
        # Run the check with a fake codex: the server lists 41 tools either way; only the model's answer differs.
        fake = r'''#!%s
import json, os, sys
args = sys.argv[1:]
if "app-server" in args:
    for line in sys.stdin:
        m = json.loads(line)
        if m.get("method") == "mcpServerStatus/list":
            print(json.dumps({"id": m["id"], "result": {"data": [{"name": "kubetee", "tools": {"svc-tool" + str(i): {} for i in range(41)}}]}}), flush=True)
        elif "id" in m:
            print(json.dumps({"id": m["id"], "result": {}}), flush=True)
elif "debug" in args:
    print("- kubetee: x\n- hub-one: y")
elif "exec" in args:
    home = os.path.join(os.path.expanduser("~"), ".codex-kubetee")
    if "KUBETEE-TOOLS-MISSING" in args[-1]:
        print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": open(os.path.join(os.path.expanduser("~"), "answer")).read()}}))
    else:
        d = os.path.join(home, "sessions", "2026", "12", "11"); os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "rollout-x-T1.jsonl"), "w").write(json.dumps({"model": "vendor/a-tee", "model_provider": "kubetee"}) + "\n")
        print(json.dumps({"type": "thread.started", "thread_id": "T1"}))
        print(json.dumps({"type": "item.completed", "item": {"type": "command_execution", "exit_code": 0}}))
        print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "KubeTEE OK"}}))
''' % sys.executable
        # A claim counts only with the name of a tool the server really has.
        for answer, sees, note in (("KUBETEE-TOOL: mcp__kubetee.svc_tool7", "yes", False),
                                   ("KUBETEE-TOOL: mcp__kubetee__svc-tool40", "yes", False),
                                   ("KUBETEE-TOOL: list_mcp_resources", "no", True),
                                   ("KUBETEE-TOOL: mcp__kubetee", "no", True),
                                   ("KUBETEE-TOOLS-VISIBLE", "unclear", True),
                                   ("KUBETEE-TOOLS-MISSING", "no", True),
                                   ("I see list_mcp_resources only.", "unclear", True)):
            with self.subTest(answer=answer):
                home, env = self.home()
                (home / ".local" / "bin").mkdir(parents=True)
                (home / ".local" / "bin" / "codex-kubetee").write_text(fake)
                (home / ".local" / "bin" / "codex-kubetee").chmod(0o755)
                (home / "answer").write_text(answer)
                conf = home / ".config" / "kubetee"
                conf.mkdir(parents=True)
                (conf / "codex.models").write_text("vendor/a-tee\n")
                (conf / "kubetee-record.py").write_text("print('recorded')\n")
                skills = home / ".codex-kubetee" / "skills" / "hub-one"
                skills.mkdir(parents=True)
                (skills / ".hub-digest").write_text("x")
                out = self.sh(check.replace("MODE=\n", "MODE=kubetee\n", 1), env)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                self.assertIn("MCP server, as Codex lists it (no model call): kubetee=41 tools", out.stdout)
                self.assertIn("MCP tools the model sees in codex exec (the model's own answer): " + sees, out.stdout)
                self.assertEqual("NOTE: Codex is connected to the kubetee MCP server, but the model did not confirm"
                                 in out.stdout, note)
                self.assertIn("recorded", out.stdout)

    def instructions(self, home, path, model="vendor/a-tee", agent="codex"):
        script = heredoc(self.doc, 'cat > "$HOME/.config/kubetee/kubetee-instructions.py" <<\'EOF\'')
        return subprocess.run([sys.executable, "-I", "-c", script, agent, str(path), model],
                              capture_output=True, text=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})

    def test_instructions_never_delete_text_between_damaged_markers(self):
        """R2: a section is replaced only when both markers are there, once, in order."""
        home, _ = self.home()
        path = home / "AGENTS.md"
        self.assertEqual(self.instructions(home, path).returncode, 0)
        self.assertFalse((home / "AGENTS.md.before-kubetee").exists())  # nothing of the user's was there
        good = path.read_text()
        begin = good.splitlines()[0]
        end = "<!-- kubetee-instructions end -->"
        notes = "\nMy notes, written below.\n"
        damaged = (good.replace(end + "\n", "") + notes,                      # end marker removed, notes below
                   good.replace(end + "\n", "") + notes + good,               # then a second section
                   notes + end + "\n" + begin + "\n",                         # out of order
                   good.replace(begin + "\n", "") + notes,                    # begin marker removed
                   good + notes + end + "\n")                                 # two end markers
        for text in damaged:
            with self.subTest(text=text[-60:]):
                path.write_text(text)
                out = self.instructions(home, path, "vendor/b-tee")
                self.assertNotEqual(out.returncode, 0)
                self.assertIn("check failed: the kubetee-instructions markers in %s are damaged" % path, out.stderr)
                self.assertEqual(len(out.stderr.strip().splitlines()), 1)
                self.assertEqual(path.read_text(), text)
                self.assertFalse((home / "AGENTS.md.before-kubetee").exists())
                self.assertFalse((home / "AGENTS.md.kubetee-new").exists())
        # With the user's own text around a whole section: replaced in place, one copy kept, never overwritten.
        path.write_text("Above.\n\n" + good + "\nBelow.\n")
        out = self.instructions(home, path, "vendor/b-tee")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("kept the previous file as %s.before-kubetee" % path, out.stdout)
        self.assertEqual(path.read_text(), "Above.\n\n" + good.replace("vendor/a-tee", "vendor/b-tee") + "\nBelow.\n")
        backup = home / "AGENTS.md.before-kubetee"
        self.assertEqual(backup.read_text(), "Above.\n\n" + good + "\nBelow.\n")
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        out = self.instructions(home, path, "vendor/c-tee")
        self.assertNotIn("kept the previous file", out.stdout)
        self.assertIn("vendor/a-tee", backup.read_text())
        self.assertIn("Your model is `vendor/c-tee`", path.read_text())
        self.assertTrue(path.read_text().endswith("\nBelow.\n"))

    def test_instructions_write_path_is_careful(self):
        """R3: no symlink is replaced or followed, the file's mode is kept, and a bad target is one line."""
        home, _ = self.home()
        real = home / "real.md"
        real.write_text("Mine.\n")
        link = home / "AGENTS.md"
        link.symlink_to(real)
        out = self.instructions(home, link)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("check failed: %s is a symbolic link" % link, out.stderr)
        self.assertTrue(link.is_symlink())
        self.assertEqual(real.read_text(), "Mine.\n")
        folder = home / "folder.md"
        folder.mkdir()
        binary = home / "binary.md"
        binary.write_bytes(b"\xff\xfe\x00 not text")
        for bad in (folder, binary):
            out = self.instructions(home, bad)
            self.assertNotEqual(out.returncode, 0)
            self.assertTrue(out.stderr.startswith("check failed: "), out.stderr)
            self.assertNotIn("Traceback", out.stderr)
            self.assertEqual(len(out.stderr.strip().splitlines()), 1)
        self.assertEqual(binary.read_bytes(), b"\xff\xfe\x00 not text")
        # A new file is 600; an existing file keeps its mode.
        new = home / "new" / "AGENTS.md"
        self.assertEqual(self.instructions(home, new).returncode, 0)
        self.assertEqual(new.stat().st_mode & 0o777, 0o600)
        shared = home / "shared.md"
        shared.write_text("Mine.\n")
        shared.chmod(0o644)
        self.assertEqual(self.instructions(home, shared).returncode, 0)
        self.assertEqual(shared.stat().st_mode & 0o777, 0o644)
        self.assertEqual((home / "shared.md.before-kubetee").stat().st_mode & 0o777, 0o600)
        # A link left where the temporary file goes is removed, not written through.
        victim = home / "victim"
        victim.write_text("untouched\n")
        (home / "shared.md.kubetee-new").symlink_to(victim)
        self.assertEqual(self.instructions(home, shared, "vendor/b-tee").returncode, 0)
        self.assertEqual(victim.read_text(), "untouched\n")
        self.assertFalse(shared.is_symlink())
        self.assertIn("vendor/b-tee", shared.read_text())
        text = heredoc(self.doc, 'cat > "$HOME/.config/kubetee/kubetee-instructions.py" <<\'EOF\'')
        self.assertEqual(text.count("os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW"), 2)
        self.assertNotIn("O_TRUNC", text)

    def test_hermes_soul_keeps_the_users_lines_in_place(self):
        """R4: neither writer moves or drops a line the user added around the two sections."""
        soul = self.block('python3 - "$HOME_DIR/SOUL.md"')
        skills = self.block('kubetee-instructions.py" hermes "$HOME_DIR/SOUL.md"')
        save = self.block('cat > "$HOME/.config/kubetee/kubetee-instructions.py" <<')
        home, env = self.home()
        model = home / "model"
        model.write_text("vendor/h-tee")
        (home / "bin" / "hermes").write_text(
            '#!/bin/sh\ncase "$*" in\n  *"config env-path") echo "$HOME/.hermes/profiles/kubetee-tee/.env" ;;\n'
            '  *"config get model --json") printf \'{"default": "%s", "provider": "custom:kubetee"}\\n\' "$(cat "$HOME/model")" ;;\nesac\n')
        (home / "bin" / "hermes").chmod(0o755)
        profile = home / ".hermes" / "profiles" / "kubetee-tee"
        profile.mkdir(parents=True)
        (home / ".config" / "kubetee").mkdir(parents=True)
        (home / ".config" / "kubetee" / "kubetee-hub-sync.py").write_text("")
        pre = "PROFILE=kubetee-tee\n"
        self.sh(save, env)
        self.assertEqual(self.sh(pre + soul, env).returncode, 0)
        out = self.sh(pre + skills, env)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        path = profile / "SOUL.md"
        first = path.read_text()
        rule, rest = first.split("<!-- kubetee-confidential-rule end -->\n", 1)
        rule += "<!-- kubetee-confidential-rule end -->\n"
        self.assertTrue(rest.startswith("\n<!-- kubetee-instructions begin"))
        mine = "Top line of mine.\n\n" + rule + "\nBetween: mine too.\n" + rest + "\nLast line of mine.\n"
        path.write_text(mine)
        # Same model: nothing changes. A new model: only the model line changes, every line stays in place.
        self.assertIn("confidential rule already in", self.sh(pre + soul, env).stdout)
        self.sh(pre + skills, env)
        self.assertEqual(path.read_text(), mine)
        model.write_text("vendor/i-tee")
        out = self.sh(pre + skills, env)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("confidential rule already in", self.sh(pre + soul, env).stdout)
        self.assertEqual(path.read_text(), mine.replace("vendor/h-tee", "vendor/i-tee"))
        self.assertEqual((profile / "SOUL.md.before-kubetee").read_text(), mine)
        # A rule written before the end marker existed is replaced in place too, with what follows it kept.
        old_rule = rule.replace("<!-- kubetee-confidential-rule end -->\n", "").replace("Never switch", "Do not switch")
        path.write_text(old_rule + "\nA line of mine after the old rule.\n")
        out = self.sh(pre + soul, env)
        self.assertIn("confidential rule written to", out.stdout)
        self.assertIn("saved the previous SOUL.md", out.stdout)  # the user's line is there: one copy kept
        self.assertEqual(path.read_text(), rule + "\nA line of mine after the old rule.\n")

    def test_verification_tests_that_cargo_runs(self):
        install = self.block("cargo install --locked")
        self.assertNotIn("command -v cargo", install)
        home, env = self.home()
        (home / "bin" / "cargo").write_text("#!/bin/sh\necho 'error: rustup could not choose a version of cargo' >&2\nexit 1\n")
        (home / "bin" / "cargo").chmod(0o755)
        out = self.sh(install, env)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("cargo does not work here", out.stdout)
        fix = self.block("rustup default stable")
        self.assertIn('sh "$F" -y --profile minimal', fix)
        # R5: `rustup default stable` only when rustup has no default toolchain; else the cargo error and a stop.
        log = home / "rustup-calls"
        for answer, changed in (('echo "error: no default toolchain is configured" >&2; exit 1', True),
                                ('echo "no default toolchain configured"', True),
                                ('echo "1.90.0-aarch64-apple-darwin (default)"', False),
                                ('echo "nightly-x86_64-unknown-linux-gnu (default)"', False)):
            with self.subTest(answer=answer):
                (home / "bin" / "rustup").write_text(
                    '#!/bin/sh\necho "$*" >> "$HOME/rustup-calls"\ntest "$*" = default && { %s; }\nexit 0\n' % answer)
                (home / "bin" / "rustup").chmod(0o755)
                log.write_text("")
                out = self.sh(fix, env)
                self.assertEqual("default stable" in log.read_text().splitlines(), changed)
                self.assertNotEqual(out.returncode, 0)  # the fake cargo still fails
                if not changed:
                    self.assertIn("rustup already has a default toolchain, so nothing was changed", out.stdout)
                    self.assertIn("rustup could not choose a version of cargo", out.stderr)
                self.assertNotIn("sh.rustup.rs", out.stdout + out.stderr)

    def test_221_no_agent_command_runs_in_a_home_never_used(self):
        """2.2.1 B, E, I: status blocks start no agent that has no home yet."""
        home, env = self.home()
        for name in ("claude", "codex", "hermes"):
            (home / "bin" / name).write_text('#!/bin/sh\necho "$0 $*" >> "$HOME/calls"\nmkdir -p "$HOME/.made-by-%s"\n'
                                             'test -w "${CODEX_HOME:-/}" && touch "$CODEX_HOME/tmpfile"\necho "v1"\n' % name)
            (home / "bin" / name).chmod(0o755)
        claude = self.block('CLAUDE_CFG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"\nif ! command -v claude')
        out = self.sh(claude, env)
        self.assertIn("claude is installed but was never started here", out.stdout)
        hermes = self.block('HH="${HERMES_HOME:-$HOME/.hermes}"\nif ! command -v hermes')
        out = self.sh(hermes, env)
        self.assertIn("was never started here", out.stdout)
        self.assertIn("first onboarding, go to Step 1", out.stdout)
        self.assertFalse((home / "calls").exists())
        codex = self.block('CODEX_HOME="$T" codex --version')
        self.assertNotRegex(codex, r"rm\s+-")
        out = self.sh(codex, env)
        self.assertIn("v1", out.stdout)
        self.assertEqual((home / "calls").read_text().count("--version"), 1)
        self.assertFalse((home / ".codex").exists())
        # With a home, each is asked.
        (home / ".claude").mkdir()
        (home / ".hermes").mkdir()
        (home / ".codex").mkdir()
        self.sh(claude, env); self.sh(hermes, env); self.sh(codex, env)
        calls = (home / "calls").read_text()
        for needle in ("claude --version", "claude auth status", "hermes profile list"):
            self.assertIn(needle, calls)
        update = " ".join(self.doc.split())
        self.assertNotIn("from the URL or a file, run `hermes profile list`", update)
        self.assertIn("its first command creates the Hermes home (`~/.hermes`), installs several hundred MB", update)
        self.assertIn("Run no Hermes command before the user chose Hermes Agent in the form", update)
        bullets = " ".join(self.doc.split("#### claude-kubetee launcher (Claude Code)", 1)[1].split("#### Default claude", 1)[0].split())
        self.assertNotIn("loads only `~/.claude-kubetee/settings.json`", bullets)
        self.assertIn("the KubeTEE instruction file there (`~/.claude-kubetee/CLAUDE.md`)", bullets)
        self.assertIn("a project's instruction files (`CLAUDE.md`) are not loaded", bullets)

    def test_221_update_path_and_small_fixes(self):
        """2.2.1 C, E, F."""
        log = json.loads((ROOT / ".well-known/skills/kubetee/CHANGELOG.json").read_text())
        self.assertEqual(log[0]["version"], frontmatter(self.doc).split("version: ", 1)[1].split("\n", 1)[0])
        # Every launcher carries the version, so every release from 2.2.1 on runs each launcher part again.
        for entry in log:
            if tuple(int(x) for x in entry["version"].split(".")) < (2, 2, 1):
                break
            for cli, part in (("claude-code", "claude-kubetee launcher (Claude Code)"), ("codex", "codex-kubetee launcher (Codex)"),
                              ("opencode", "opencode-kubetee launcher (OpenCode)"), ("kimi-code", "kimi-kubetee launcher (Kimi Code)")):
                self.assertIn(part, entry["apply"][cli], entry["version"])
        for script in (heredoc(self.doc, 'cat > "$HOME/.config/kubetee/kubetee-cli-update.py" <<\'EOF\''),
                       heredoc(self.doc, 'cat > "$HOME_DIR/scripts/kubetee-changes.py" <<\'EOF\'')):
            self.assertIn("(both blocks: the sync script and the instructions script)", script)
        step5 = " ".join(self.doc.split("## Step 5 ", 1)[1].split("## Errors", 1)[0].split())
        self.assertIn("its alias is exactly the agent's name", step5)
        self.assertIn("an update does not rename it", step5)
        self.assertNotIn("If one key has that alias, that is the agent's key", step5)
        self.assertIn("never pick a key to block or delete by its alias alone", step5)
        self.assertLess(len((ROOT / "SKILL.md").read_bytes()), 61000)  # with the licence's Required Notice
        # The stored key is matched to the listing by its SHA-256, never printed; no match: the user chooses.
        find = heredoc(self.doc, 'python3 - "$KEY_FILE" 3< <(B list-keys -w "$WALLET" -H "$HOTKEY" --json) <<\'EOF\'')
        home, env = self.home()
        (home / "k").write_text("# note\nKUBETEE_API_KEY=sk-fake-one\n")
        digest = hashlib.sha256(b"sk-fake-one").hexdigest()
        (home / "find.py").write_text(find)
        def listing(rows):
            (home / "listing.json").write_text(json.dumps({"status": 200, "body": {"keys": rows}}))
            return subprocess.run(["/bin/bash", "-c", 'exec "$0" -I "$1" "$2" 3< "$3"', sys.executable,
                                   str(home / "find.py"), str(home / "k"), str(home / "listing.json")],
                                  capture_output=True, text=True, env=env)
        out = listing([{"key_alias": "codex", "token": "f" * 64}, {"key_alias": "codex", "token": digest}])
        self.assertEqual(out.stdout.strip(), "this agent's key: alias codex token " + digest)
        out = listing([{"key_alias": "codex", "token": "f" * 64, "spend": 1.5}])
        self.assertIn("no listed key could be matched to the stored key", out.stdout)
        self.assertIn("never by the alias alone", out.stdout)
        self.assertIn("alias codex / created None / spend 1.5", out.stdout)
        self.assertNotIn("sk-fake", out.stdout + out.stderr)
        # 3: the Codex exception is said where it matters, and Codex is not told to keep searching.
        log0 = changelog_entry("2.2.1")["summary"]
        self.assertIn("in exec a tool call is refused because approval cannot be asked there", log0)
        self.assertIn("in `codex exec` they are listed but a call is refused", (ROOT / "llms.txt").read_text())
        for text in (log0, (ROOT / "llms.txt").read_text(), self.doc):
            self.assertNotRegex(text, r"(?i)gateway limitation|does not receive the|gateway update is coming")
        for agent, rel in (("codex", "c.md"), ("claude-code", "d.md")):
            self.assertEqual(self.instructions(home, home / rel, agent=agent).returncode, 0)
        codex, claude = (home / "c.md").read_text(), (home / "d.md").read_text()
        self.assertIn("In `codex exec` a call of one of them is", codex)
        self.assertIn("Do not try to turn the approval off", codex)
        self.assertNotIn("gateway", codex.split("llm.kubetee.ai")[-1].split("- Keys")[0].lower().replace("gamma", ""))
        self.assertIn("search or list your tools again", claude)
        self.assertNotIn("Codex", claude)
        kimi = self.block("kubetee-launcher 2.2.18 kimi-code")
        self.assertIn("help) exec kimi --help ;;", kimi)
        self.assertNotIn("doctor|help)", kimi)
        self.assertIn('lstrip("\\u2022 ")', self.block('"$KIMI" provider list < /dev/null'))
        self.assertNotRegex(self.doc, r"0\.0\d \((Codex|Kimi Code|Claude Code|OpenCode)\)")
        self.assertIn("A setup check costs a few cents at most", " ".join(self.doc.split()))
        self.assertIn("Codex 0.177.1", frontmatter(self.doc))
        text = heredoc(self.doc, 'cat > "$HOME/.config/kubetee/kubetee-instructions.py" <<\'EOF\'')
        self.assertIn("Its `mcp_servers` entries are the services behind the\n  tools of your one `kubetee` server", text)
        other = " ".join(self.doc.split("### Other agents", 1)[1].split("### Without a key", 1)[0].split())
        self.assertIn("The entries of that `mcp_servers` field are those services, not MCP servers to add", other)

    def test_small_fixes(self):
        update = self.block('cat > "$HOME/.config/kubetee/kubetee-cli-update.py"')
        self.assertIn('chmod 600 "$HOME/.config/kubetee/kubetee-cli-update.py"', update)
        start = self.doc.split("## Start here", 1)[1].split("### Quick check", 1)[0]
        row = next(l for l in start.splitlines() if l.startswith("| A Bittensor hotkey that already has KubeTEE credit"))
        for needle in ("Step 0", "Step 1", "Step 4", "the agent's part file", "**Where each agent's setup is**"):
            self.assertIn(needle, row)
        other = self.doc.split("### Other agents", 1)[1].split("### Without a key", 1)[0]
        for needle in ("| Base URL | `https://llm.kubetee.ai/v1`", "| MCP server URL | `https://llm.kubetee.ai/mcp`",
                       "| MCP header | `Authorization: Bearer", "| Model id |", "cannot use the gateway",
                       "One key per agent means"):
            self.assertIn(needle, other)
        wallet = self.doc.split("## Step 2 — wallet", 1)[1].split("### Create a new wallet", 1)[0]
        self.assertIn("`BT_WALLET_PATH`", wallet)
        kimi = self.doc.split("#### Check and record (Kimi Code)", 1)[1].split("**Undo (Kimi Code).**", 1)[0]
        self.assertIn("resume with `kimi-kubetee -r <id>`", kimi)
        self.assertIn("reasoning on standard error", kimi)
        before = self.doc.split("### Before the form", 1)[1].split("```bash", 1)[0]
        self.assertNotIn("It changes nothing", before)
        self.assertIn("It writes no file", before)


class CatalogDrivenTest(unittest.TestCase):
    """The onboarding and llms.txt say where the live lists are and copy none: adding, renaming or
    removing a model, an MCP server or tool, or a Hub skill needs no edit here."""

    @classmethod
    def setUpClass(cls):
        parts = sorted((ROOT / ".well-known/skills/kubetee/parts").glob("*.md"))
        cls.files = [ROOT / "SKILL.md", ROOT / "llms.txt"] + parts
        cls.doc = full_skill()

    def hits(self, pattern, flags=0):
        found = []
        for path in self.files:
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for m in re.finditer(pattern, line, flags):
                    found.append("%s:%d:%s" % (path.name, n, m.group(0)))
        return found

    def test_no_mcp_server_tool_or_product_is_named(self):
        self.assertGreater(len(self.files), 6)
        self.assertEqual(self.hits(CATALOG_NAMES, re.IGNORECASE), [])

    def test_no_model_id_is_written(self):
        # Placeholders such as <vendor>/<model> or <model id from the list> do not match.
        self.assertEqual(self.hits(MODEL_ID), [])
        self.assertEqual(self.hits(r"minimax h\d|reax-\d|kimi-k\d|glm-\d", re.IGNORECASE), [])

    def test_no_hub_skill_is_named(self):
        # The onboarding skill itself is `kubetee`; the Hub skills (kubetee-<topic>) are read from the Hub.
        own = ("kubetee-hub", "kubetee-tee", "kubetee-onboarding", "kubetee-attestation-verifier", "kubetee-instructions",
               "kubetee-cli-update", "kubetee-update", "kubetee-changes", "kubetee-privacy-check", "kubetee-key-alias",
               "kubetee-record", "kubetee-helper", "kubetee-launcher", "kubetee-managed", "kubetee-new", "kubetee-SKILL",
               "kubetee-confidential-rule", "kubetee-ai", "kubetee-skills", "kubetee-model-choices")
        text = "\n".join(p.read_text(encoding="utf-8") for p in self.files)
        names = set(re.findall(r"(?<![\w./-])kubetee-(?:model-discovery|gateway-quickstart|request-troubleshooting|"
                               r"attestation-verification|image-generation|video-generation|decisions)\b", text))
        self.assertEqual(names, set())
        del own

    def test_no_fixed_count_of_models_or_tools(self):
        self.assertEqual(self.hits(r"\b\d+ (?:tools|models|skills)\b(?! apart)"), [])
        self.assertEqual(self.hits(r"models: \d+ listed"), [])

    def test_the_customer_has_one_mcp_server(self):
        """The agent sees one MCP server, `kubetee`, and its tools: never several KubeTEE servers."""
        self.assertEqual(self.hits(r"MCP servers of this key|tools from <|<server>-<tool>|"
                                   r"prices, MCP servers|server is named after|servers change", re.IGNORECASE), [])
        self.assertIn("mcp: <number> tools from the kubetee MCP server", self.doc)
        self.assertIn("named `kubetee`", (ROOT / "llms.txt").read_text(encoding="utf-8"))
        # "MCP servers" (plural) is only ever said of servers that are not KubeTEE's: the user's own or a project's.
        for hit in self.hits(r".*MCP servers.*"):
            line = hit.split(":", 2)[2].lower()
            self.assertRegex(line, r"other mcp servers|own mcp servers|user's|no hooks, mcp servers|sets mcp servers|not mcp servers|not more mcp servers|"
                                   r"with tools:", hit)

    def test_the_live_lists_are_named(self):
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        self.assertIn("https://llm.kubetee.ai/gamma/pricing.json", llms)
        self.assertIn("chat, embeddings, image, video, decisions", llms)
        for needle in ("https://llm.kubetee.ai/gamma/pricing.json", "https://llm.kubetee.ai/public/model_hub",
                       "https://llm.kubetee.ai/public/skill_hub", "/v1/models"):
            self.assertIn(needle, self.doc)
        # The per-agent exception table stays, empty, and says where the list comes from.
        for needle in ('NOT_ACTIVE_YET = {}\ndef public_rows', 'NOT_ACTIVE_YET = {}\nNEEDS_FAST'):
            block = self.doc.split(needle, 1)[0].rsplit("\n", 4)
            self.assertIn("The list of models comes only from the gateway", "\n".join(block[-4:]))
        # The stored model list is a snapshot: said where the daily job is offered.
        form = " ".join(self.doc.split("### The onboarding form", 1)[-1].split())
        self.assertIn("The model list each agent stores is a snapshot from its last setup: it is refreshed when the "
                      "setup is run again, so a model the gateway removed disappears then, not with the daily job.", form)



class KeyChoiceTest(unittest.TestCase):
    """2.2.5: one key shared by the agents chosen, or a key for each agent. The user chooses."""

    AGENT_KEY = 'python3 - "$WALLET" "$HOTKEY" "$KEY_NAME" "$CAP" "$KEYDIR" <<\'EOF\''
    CLI_KEY = 'python3 - "$CLI" "$KEYDIR" "$MODEL" "$EFFORT" "$MODE" "$FAST" <<\'EOF\''
    HERMES_KEY = 'if ENV_FILE="$(hermes -p "$PROFILE" config env-path)" && python3 - "$KEYDIR" "$ENV_FILE" <<\'EOF\''

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.flat = " ".join(cls.doc.split())
        cls.choice = heredoc(cls.doc, 'python3 - "$KEYS" <<\'EOF\'')
        cls.remove = heredoc(cls.doc, 'python3 - "$REMOVE" <<\'EOF\'')

    def setUp(self):
        RenamedModelCatalogTest.setUpClass()
        self.gw = RenamedModelCatalogTest("run_cli")
        self.gw.setUp()
        self.addCleanup(self.gw.doCleanups)
        self.home = self.gw.home
        self.conf, self.keydir = self.gw.conf, self.gw.keydir
        self.minted = 0

    def run_py(self, script, *args, env=None):
        return subprocess.run([sys.executable, "-I", "-c", script, *args], capture_output=True, text=True,
                              env=env or {"HOME": str(self.home), "PATH": "/usr/bin:/bin"})

    def mint(self, name):
        """Agent key (all agents) with a fake btcli that returns a new key each time."""
        self.minted += 1
        env = fake_tools(self.home, {"service call": {"body": {"key": "sk-fake-%d" % self.minted}}})
        result = self.run_py(heredoc(self.doc, self.AGENT_KEY), "w", "h", name, "", str(self.keydir), env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("sk-fake", result.stdout)
        return result

    def keys(self, mode):
        return self.run_py(self.choice, mode)

    def cli_key(self, cli):
        result, _ = run_with_gateway(self.gw.cli_script_path, self.gw.routes,
                                     (cli, str(self.keydir), self.gw.DEFAULT, "high", "default", self.gw.FAST),
                                     home=self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def hermes_key(self):
        env_file = self.home / ".hermes" / "profiles" / "kubetee-tee" / ".env"
        env_file.parent.mkdir(parents=True, exist_ok=True)
        result = self.run_py(heredoc(self.doc, self.HERMES_KEY), str(self.keydir), str(env_file))
        self.assertEqual(result.returncode, 0, result.stderr)
        return env_file

    def minted_calls(self):
        calls = (self.home / "btcli-calls").read_text().splitlines()
        return [c for c in calls if "generate-key" in c]

    def test_the_form_asks_only_with_two_or_more_agents_and_offers_two_answers(self):
        form = " ".join(self.doc.split("**Asked only when it applies**", 1)[1].split("**Defaults, not asked", 1)[0].split())
        card = form.split("- **Keys**", 1)[1].split("- **Hermes profiles**", 1)[0]
        self.assertTrue(card.startswith(", only when the user chose two or more agents; ask it right after the Agents card."))
        for needle in ("you can see what each agent spent, and block or delete one agent's key without stopping the others",
                       "One key for all your agents is simpler to manage",
                       "spend and any cap are then counted for all of them together",
                       "Offer, in this order: **A separate key for each agent**; **One key for all my agents**.",
                       "Never pick for the user and name no default.",
                       "with one agent, ask nothing and use `KEYS=separate`"):
            self.assertIn(needle, card)
        self.assertEqual(card.count("**A separate key for each agent**"), 1)
        self.assertEqual(card.count("**One key for all my agents**"), 1)
        # The plain sentence comes before the question, and the question before the answers.
        self.assertLess(card.index("simpler to manage"), card.index("Ask: **"))
        self.assertLess(card.index("Ask: **"), card.index("Offer, in this order"))
        # The flow line of the core still counts five cards: this one is conditional.
        self.assertIn("at most five question cards", self.flat)

    def test_the_limits_and_the_rerun_rule_are_said(self):
        for needle in ("the gateway counts its spend for all the agents together, so what one agent spent cannot be read",
                       "a cap (`CAP`) on it is one cap for all of them",
                       "blocking, deleting or replacing it stops every agent that uses it",
                       "The daily update job never creates, changes or deletes a key, with either choice.",
                       "A setup made before version 2.2.5 has no such file and has a key for each agent: it keeps what it has.",
                       "The key choice is not asked again: an existing setup keeps the keys it has.",
                       "ask keep or change only when the user asks to change it",
                       "This key is shared by `<agents>`. Blocking or deleting it stops all of them",
                       "To remove one agent, never delete a key another agent still holds.",
                       "with `KEYS=shared` it is one cap for all the agents"):
            self.assertIn(needle, self.flat)
        for cli in ("Claude Code", "Codex", "OpenCode", "Kimi Code"):
            undo = self.flat.split("**Undo (%s).**" % cli, 1)[1][:900]
            self.assertIn("unless another agent still holds it", undo, cli)
        self.assertIn("not a key another agent still holds", self.flat.split("**Undo (Hermes).**", 1)[1][:200])
        entry = changelog_entry("2.2.5")
        self.assertIn("one key for all", entry["summary"])
        self.assertIn("installed at their latest release", entry["summary"])
        self.assertLessEqual(len(entry["summary"]), 300)

    def test_a_shared_key_is_created_once_and_every_agent_points_at_it(self):
        self.mint("shared")
        alias = (self.keydir / "alias").read_text()
        self.assertRegex(alias, r"^shared-[0-9a-f]{6}-\d{6}-[0-9a-f]{4}$")
        for cli in ("claude-code", "codex", "opencode", "kimi-code"):
            staged = self.keys("shared")
            self.assertEqual(staged.returncode, 0, staged.stderr)
            self.assertNotIn("sk-fake", staged.stdout + staged.stderr)
            self.cli_key(cli)
            self.assertEqual((self.conf / (cli + ".key")).read_text().strip(), "sk-fake-1")
            self.assertEqual((self.conf / (cli + ".alias")).read_text().strip(), alias)
            self.assertEqual((self.conf / (cli + ".key")).stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.keys("shared").returncode, 0)
        env_file = self.hermes_key()
        self.assertIn("KUBETEE_API_KEY=sk-fake-1", env_file.read_text().splitlines())
        self.assertEqual((env_file.parent / "scripts" / "kubetee-key-alias").read_text().strip(), alias)
        self.assertEqual(len(self.minted_calls()), 1)                 # one key, never one per agent
        self.assertFalse((self.keydir / "key").exists())              # nothing left waiting
        self.assertEqual((self.conf / "key-mode").read_text(), "shared\n")
        self.assertEqual((self.conf / "shared.key").stat().st_mode & 0o777, 0o600)
        shown = self.keys("")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("key choice: shared", shown.stdout)
        self.assertIn("held by claude-code, codex, kimi-code, opencode, hermes:kubetee-tee", shown.stdout)
        self.assertIn(hashlib.sha256(b"sk-fake-1").hexdigest(), shown.stdout)
        self.assertNotIn("sk-fake", shown.stdout)

    def test_the_shared_block_refuses_what_it_cannot_do_safely(self):
        none = self.keys("shared")
        self.assertNotEqual(none.returncode, 0)
        self.assertIn("no shared key yet: run Agent key (all agents) with KEY_NAME=shared", none.stderr)
        self.mint("codex")                                            # an agent's own key is waiting
        wrong = self.keys("shared")
        self.assertNotEqual(wrong.returncode, 0)
        self.assertIn("not shared-...", wrong.stderr)
        self.assertFalse((self.conf / "shared.key").exists())
        self.assertFalse((self.conf / "key-mode").exists())
        self.assertEqual((self.keydir / "key").read_text(), "sk-fake-1")
        bad = self.keys("both")
        self.assertIn("KEYS must be empty (show), separate or shared", bad.stderr)
        self.assertNotIn("Traceback", none.stderr + wrong.stderr + bad.stderr)

    def test_separate_keys_are_unchanged(self):
        self.assertEqual(self.keys("separate").returncode, 0)
        for cli in ("claude-code", "codex"):
            self.mint(cli)
            self.assertRegex((self.keydir / "alias").read_text(), r"^%s-[0-9a-f]{6}-\d{6}-[0-9a-f]{4}$" % cli)
            self.cli_key(cli)
        self.assertEqual((self.conf / "claude-code.key").read_text().strip(), "sk-fake-1")
        self.assertEqual((self.conf / "codex.key").read_text().strip(), "sk-fake-2")
        self.assertEqual(len(self.minted_calls()), 2)
        self.assertFalse((self.conf / "shared.key").exists())
        self.assertEqual((self.conf / "key-mode").read_text(), "separate\n")
        shown = self.keys("").stdout
        self.assertIn("key choice: separate", shown)
        self.assertEqual(shown.count("held by"), 2)
        # An install from before 2.2.5 has no stored choice: shown as separate, and nothing is written.
        (self.conf / "key-mode").unlink()
        before = sorted(p.name for p in self.conf.iterdir())
        self.assertIn("key choice: separate (none stored", self.keys("").stdout)
        self.assertEqual(sorted(p.name for p in self.conf.iterdir()), before)
        # The Agent key block is the one every earlier version ran, apart from its text.
        self.assertIn('"generate-key", "--key-alias", name]', heredoc(self.doc, self.AGENT_KEY))

    def test_removing_one_agent_keeps_a_shared_key(self):
        self.mint("shared")
        for cli in ("claude-code", "codex"):
            self.assertEqual(self.keys("shared").returncode, 0)
            self.cli_key(cli)
        calls = len((self.home / "btcli-calls").read_text().splitlines())
        gone = self.run_py(self.remove, "codex")
        self.assertEqual(gone.returncode, 0, gone.stderr)
        self.assertIn("is still held by claude-code: do NOT block or delete it", gone.stdout)
        self.assertNotIn("sk-fake", gone.stdout)
        self.assertFalse((self.conf / "codex.key").exists())
        self.assertFalse((self.conf / "codex.alias").exists())
        self.assertEqual((self.conf / "claude-code.key").read_text().strip(), "sk-fake-1")
        self.assertEqual((self.conf / "shared.key").read_text().strip(), "sk-fake-1")
        # The block never calls btcli: it cannot block or delete a key.
        self.assertEqual(len((self.home / "btcli-calls").read_text().splitlines()), calls)
        self.assertNotIn("btcli", self.remove)
        self.assertNotIn("subprocess", self.remove)
        # The last holder: only now may the key be deleted, and only on the user's yes.
        last = self.run_py(self.remove, "claude-code")
        self.assertIn("No other agent on this computer holds key", last.stdout)
        self.assertIn("only on the user's yes, then delete shared.key and shared.alias", last.stdout)
        again = self.run_py(self.remove, "claude-code")
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("nothing removed", again.stderr)
        self.assertIn("set REMOVE to", self.run_py(self.remove, "shared").stderr)

    def test_removing_an_agent_with_its_own_key_says_it_may_be_deleted(self):
        for cli in ("claude-code", "codex"):
            self.mint(cli)
            self.cli_key(cli)
        gone = self.run_py(self.remove, "codex")
        self.assertIn("No other agent on this computer holds key codex-", gone.stdout)
        self.assertNotIn("shared.key", gone.stdout)
        self.assertEqual((self.conf / "claude-code.key").read_text().strip(), "sk-fake-1")


class RustToolchainTest(unittest.TestCase):
    """2.2.5: a rustup stable toolchain that is behind is updated only on the user's yes."""

    UP = "stable-aarch64-apple-darwin - Up to date : 1.100.1 (20ddd0171 2026-11-25)"
    BEHIND = ("stable-aarch64-apple-darwin - Update available : 1.97.1 (8bab26f4f 2026-07-14) -> "
              "1.100.1 (20ddd0171 2026-11-25)")

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.flat = " ".join(cls.doc.split())
        blocks = [b for b in re.findall(r"```bash\n(.*?)```", cls.doc, flags=re.DOTALL) if "RUST UPDATE: offer" in b]
        assert len(blocks) == 1
        cls.status = blocks[0]

    def run_status(self, rustc="rustup", default="stable-aarch64-apple-darwin (default)", check=None, rustup=True):
        """rustc: "rustup" (a proxy in ~/.cargo/bin), "other" (elsewhere on PATH) or None."""
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        cargo_bin, other = home / ".cargo" / "bin", home / "brew"
        cargo_bin.mkdir(parents=True)
        other.mkdir()
        def tool(path, body):
            path.write_text("#!/bin/sh\n" + body)
            path.chmod(0o755)
        if rustc:
            tool((cargo_bin if rustc == "rustup" else other) / "rustc", "echo 'rustc 1.97.1 (8bab26f4f 2026-07-14)'\n")
        if rustup:
            tool(cargo_bin / "rustup",
                 'echo "$*" >> "$HOME/rustup-calls"\ncase "$*" in\n default) echo "%s" ;;\n'
                 ' check) %s ;;\n *) exit 0 ;;\nesac\n'
                 % (default, 'printf "%%s\\n" "%s" "rustup - Up to date : 1.29.3"; exit 100' % check if check else "exit 1"))
        env = {"HOME": str(home), "PATH": "%s:%s:/usr/bin:/bin" % (other, cargo_bin)}
        out = subprocess.run(["bash", "-c", self.status], capture_output=True, text=True, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        calls = (home / "rustup-calls").read_text().splitlines() if (home / "rustup-calls").exists() else []
        # The status block only reads: it never updates and never sets a default.
        self.assertTrue(all(c in ("default", "check") for c in calls), calls)
        return out.stdout, calls

    def test_the_update_is_offered_only_when_rustups_stable_is_behind(self):
        out, _ = self.run_status(check=self.BEHIND)
        self.assertIn("RUST UPDATE: offer (stable-aarch64-apple-darwin - Update available : 1.97.1", out)
        self.assertIn("-> 1.100.1", out)
        out, _ = self.run_status(check=self.UP)
        self.assertIn("RUST UPDATE: none (stable is the latest release)", out)
        out, _ = self.run_status(check=None)                           # offline: the check gave nothing
        self.assertIn("RUST UPDATE: none (could not check for a newer stable)", out)
        # Another toolchain that is behind is not a reason to ask.
        out, _ = self.run_status(check=self.UP + '" "1.95-aarch64-apple-darwin - Update available : 1.95.0 -> 1.95.1')
        self.assertIn("RUST UPDATE: none (stable is the latest release)", out)
        for text in (out,):
            self.assertEqual(text.count("RUST UPDATE:"), 1)

    def test_a_rust_not_from_rustup_and_a_default_that_is_not_stable_are_left_alone(self):
        out, calls = self.run_status(rustc="other", check=self.BEHIND)  # Homebrew's rustc is first on PATH
        self.assertIn("/brew/rustc, rustc 1.97.1 (8bab26f4f 2026-07-14), not installed by rustup: used as it is", out)
        self.assertIn("RUST UPDATE: none", out)
        self.assertEqual(calls, [])
        out, calls = self.run_status(rustc="other", rustup=False)
        self.assertIn("not installed by rustup: used as it is", out)
        for default in ("nightly-x86_64-unknown-linux-gnu (default)", "1.89-aarch64-apple-darwin (default)"):
            out, calls = self.run_status(default=default, check=self.BEHIND)
            self.assertIn("RUST UPDATE: none (the default toolchain is not stable: left as it is)", out)
            self.assertEqual(calls, ["default"])                       # not even a check
        out, _ = self.run_status(rustc=None, rustup=False)
        self.assertEqual(out, "RUST: none found\nRUST UPDATE: none\n")

    def test_the_user_is_asked_first_and_a_no_keeps_the_installed_toolchain(self):
        part = self.flat.split("#### Rust for the verifier", 1)[1].split("The build block in `SKILL.md` tests", 1)[0]
        for needle in ("ask the user with a question card before you change anything",
                       "Updating it changes the Rust stable toolchain in `~/.rustup` to the latest release, and changes "
                       "nothing else.",
                       "Answers: **Update Rust stable**; **Keep the installed version**.",
                       "On a yes run `rustup update --no-self-update stable`, then build.",
                       "On a no, build with the installed version, and say in the report that Rust was not updated",
                       "A Rust that rustup did not install (Homebrew, a system package) is never updated here.",
                       "A default toolchain that is not stable (nightly, a pinned version) is never changed and never "
                       "updated",
                       "the verifier's commit (`VERIFIER_REV`) and `--locked` stay exactly as they are",
                       "The daily update job never checks or updates Rust: it asks nothing."):
            self.assertIn(needle, part)
        # The update command is in the text for the yes only: no block runs it, so a no changes nothing.
        blocks = re.findall(r"```bash\n(.*?)```", self.doc, flags=re.DOTALL)
        self.assertFalse([b for b in blocks if "rustup update" in b])
        self.assertNotIn("rustup update", self.status)
        self.assertNotIn("rustup default stable", self.status)
        # The daily jobs do not touch Rust.
        for opener in ("kubetee-update.sh", "kubetee-cli-update"):
            for b in blocks:
                if opener in b and "cargo install --locked" not in b:
                    self.assertNotIn("rustup", b, opener)
        # The pinned commit holds its own Cargo.lock: --locked pins nothing without one.
        install = next(b for b in blocks if "cargo install --locked" in b)
        self.assertIn("VERIFIER_REV=4475bc780d5f5aa047d53ebb069c8810acb864d8", install)
        self.assertIn('--rev "$VERIFIER_REV" kubetee-attestation-verifier', install)
        self.assertNotIn("rustup", install.replace("rustup has no default toolchain", ""))
        self.assertNotIn("a91c52f", self.doc)
        self.assertIn("It must print one line with `rev=4475bc780d5f5aa047d53ebb069c8810acb864d8`", self.flat)
        self.assertIn("fetches AMD's list of withdrawn certificates from `kdsintf.amd.com`; without that list the check "
                      "fails", self.flat)
        core = " ".join((ROOT / "SKILL.md").read_text().split())
        self.assertIn("follow **Rust for the verifier** in `parts/hub-skills.md`: it asks the user before it installs "
                      "or updates Rust, and never changes the pin above.", core)
        self.assertIn("rustup stable Rust is updated only on your yes", changelog_entry("2.2.5")["summary"])


class ProductionCheckCorrectionsTest(unittest.TestCase):
    """2.2.16: sentences that did not match what the launchers, the CLIs and the gateway do."""

    @staticmethod
    def part(name):
        return " ".join((skill_parts.PARTS_DIR / name).read_text().split())

    def test_the_launcher_texts_name_the_model_options_that_are_not_checked(self):
        claude, codex = self.part("claude-code.md"), self.part("codex.md")
        self.assertIn("`--model` and `/model` are not checked, so choose only an id that ends in `-tee` there", claude)
        self.assertIn("The list can hold ids without `-tee`: do not choose those here.", claude)
        self.assertIn("`-m` and `--model` are not checked, so give them only an id that ends in `-tee`", codex)
        for text in (claude, codex):
            self.assertIn("KubeTEE makes no TEE claim for any other id", text)

    def test_opencode_2_is_not_supported_yet(self):
        text = self.part("opencode.md")
        self.assertIn("OpenCode 2 (npm package `@opencode/cli`) is not supported yet", text)
        self.assertIn("If `opencode --version` prints 2 or higher, stop and tell the user.", text)

    def test_a_paused_model_is_not_reported_as_a_fault(self):
        core = (ROOT / "SKILL.md").read_text()
        paused, other = core.index("| `429` `all_deployments_in_cooldown` |"), core.index("| Any other error from KubeTEE")
        self.assertLess(paused, other)
        self.assertEqual(core[paused:other].count("\n"), 1, "the 429 row must stand right above the row it names")

    def test_claude_code_installs_on_node_18(self):
        text = (skill_parts.PARTS_DIR / "coding-clis.md").read_text()
        self.assertRegex(text, r'"@anthropic-ai/claude-code", "[0-9.]+", \(18, 0\)\)')
        self.assertIn("Claude Code also asks the gateway for its `/model` list; the other CLIs do not.",
                      " ".join(text.split()))


class KimiCheckWaitsForMcpTest(unittest.TestCase):
    """2.2.6: the Kimi Code check does not depend on the model turn outlasting MCP tool discovery."""

    FAKE_KIMI = r'''#!PYTHON
import json, os, sys, time
home = os.path.expanduser("~")
plan = json.load(open(os.path.join(home, "kimi-plan.json")))
waited = os.getenv("KIMI_MCP_STARTUP_WAIT_MS", "")
with open(os.path.join(home, "kimi-calls"), "a") as f:
    f.write("%s wait=%s\n" % (" ".join(sys.argv[1:3]), waited))
if sys.argv[1:3] == ["provider", "list"]:
    print("kubetee  type=openai-compatible")
    raise SystemExit(0)
mcp = plan["waited" if waited else "first"]
n = len(os.listdir(home)) + int(time.time() * 1000)
d = os.path.join(home, ".kimi-code-kubetee", "sessions", "p", "session_%d" % n, "agents", "main")
os.makedirs(d)
t0 = 1797025083926
rows = [{"type": "metadata"}, {"type": "environment.set_binding", "time": t0},
        {"type": "profile.bind", "time": t0 + 13,
         "systemPrompt": "x\nCurrent available skills:\n- kubetee: a\n- kubetee-gateway-quickstart: b\n### Built-in\n- other: c"}]
rows += [dict(r, serverName=r.get("serverName", "kubetee"), time=t0 + r.pop("after_ms", 400)) for r in mcp]
given = plan.get("given", 41) if any(r.get("type") == "mcp.tools_discovered" for r in mcp) else 0
rows += [{"type": "llm.tools_snapshot", "time": t0 + 450, "tools": [{"name": "Read"}, {"name": "mcp__other__x"}]
          + [{"name": "mcp__kubetee__tool-%d" % i} for i in range(given)]},
         # a later snapshot does not count: only the first request's tools do
         {"type": "llm.tools_snapshot", "time": t0 + 480, "tools": [{"name": "mcp__kubetee__late"}]}]
rows += [{"type": "context.append_loop_event", "time": t0 + 500, "event": {"type": "tool.call", "name": "Read"}},
         {"type": "usage.record", "time": t0 + 600, "model": "kubetee/vendor/some-model:high"}]
with open(os.path.join(d, "wire.jsonl"), "w") as f:
    f.write("".join(json.dumps(r) + "\n" for r in rows))
print("\u2022 KubeTEE OK")
'''

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        blocks = [b for b in re.findall(r"```bash\n(.*?)```", cls.doc, flags=re.DOTALL) if "KIMI_MCP_STARTUP_WAIT_MS" in b]
        assert len(blocks) == 1
        cls.block = blocks[0].replace("MODE=\n", "MODE=kubetee\n", 1)

    def check(self, first, waited=(), given=41):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        conf, b = home / ".config" / "kubetee", home / "bin"
        conf.mkdir(parents=True)
        b.mkdir()
        (b / "python3").symlink_to(sys.executable)
        (b / "kimi-kubetee").write_text(self.FAKE_KIMI.replace("PYTHON", sys.executable))
        (b / "kimi-kubetee").chmod(0o755)
        (home / "kimi-plan.json").write_text(json.dumps({"first": list(first), "waited": list(waited), "given": given}))
        (conf / "kimi-code.models").write_text("vendor/some-model\n")
        (conf / "kubetee-record.py").write_text("import sys\nprint('recorded', *sys.argv[1:3])\n")
        out = subprocess.run(["bash", "-c", self.block], capture_output=True, text=True,
                             env={"HOME": str(home), "PATH": "%s:/usr/bin:/bin" % b})
        calls = [c for c in (home / "kimi-calls").read_text().splitlines() if c.startswith("-p ")]
        slow = conf / "kimi-code.mcp-slow"
        return out, calls, (slow.read_text().strip() if slow.exists() else None)

    LISTED = {"type": "mcp.tools_discovered"}

    def test_tools_listed_in_the_first_call_pass_at_once(self):
        out, calls, slow = self.check([self.LISTED])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(len(calls), 1)                         # the fast path is one call, as before
        self.assertTrue(calls[0].endswith("wait="))
        self.assertIn("MCP servers with tools: kubetee", out.stdout)
        self.assertIn("recorded kimi-code kubetee", out.stdout)
        self.assertNotIn("MCP TOOLS SLOW", out.stdout)
        self.assertIsNone(slow)

    def test_tools_listed_only_after_the_wait_pass_and_are_said_to_be_slow(self):
        out, calls, slow = self.check([], [dict(self.LISTED, after_ms=30962)])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual([c.split("wait=")[1] for c in calls], ["", "90000"])
        self.assertIn("asking once more, waiting up to 90 seconds", out.stdout)
        self.assertIn("MCP TOOLS SLOW: Kimi Code needed 31 seconds to list the KubeTEE tools on this computer", out.stdout)
        self.assertIn("recorded kimi-code kubetee", out.stdout)
        self.assertEqual(slow, "31")
        # A later check that is fast again forgets the slow record.
        self.assertNotIn("check failed", out.stdout + out.stderr)

    def test_a_slow_list_in_a_first_call_that_waited_by_its_config_is_said_too(self):
        out, calls, slow = self.check([dict(self.LISTED, after_ms=30962)])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(len(calls), 1)
        self.assertIn("MCP TOOLS SLOW: Kimi Code needed 31 seconds to list the KubeTEE tools on this computer. A new "
                      "session waits for them, so it starts that much later", out.stdout)
        self.assertEqual(slow, "31")
        out, calls, slow = self.check([dict(self.LISTED, after_ms=9000)])
        self.assertNotIn("MCP TOOLS SLOW", out.stdout)
        self.assertIsNone(slow)

    def test_a_failed_server_fails_with_kimi_codes_reason(self):
        out, calls, slow = self.check([{"type": "mcp.server_failed", "error": "Streamable HTTP error: 401 sk-abc_DEF-123"}])
        self.assertNotEqual(out.returncode, 0)
        self.assertEqual(len(calls), 1)                         # a failure is a result: no second call
        self.assertIn("check failed, nothing recorded: Kimi Code could not use the KubeTEE MCP server: "
                      "Streamable HTTP error: 401 sk-...", out.stderr)
        self.assertNotIn("sk-abc", out.stdout + out.stderr)
        self.assertNotIn("recorded", out.stdout)
        # A timeout inside the wait is Kimi Code's reason, with what to try.
        out, calls, slow = self.check([], [{"type": "mcp.server_failed", "error": "Timed out after 90000ms"}])
        self.assertNotEqual(out.returncode, 0)
        self.assertEqual(len(calls), 2)
        self.assertIn("could not use the KubeTEE MCP server: Timed out after 90000ms. The gateway answers a direct "
                      "tool list in a few seconds", out.stderr)
        self.assertIn("update Node.js or Kimi Code, then run this check again", out.stderr)

    def test_still_pending_after_the_wait_fails_and_says_so(self):
        out, calls, slow = self.check([], [])
        self.assertNotEqual(out.returncode, 0)
        self.assertEqual(len(calls), 2)                         # one waiting call, never a loop
        self.assertIn("Kimi Code did not finish listing the KubeTEE MCP tools in 90 seconds, and reported no failure. "
                      "The gateway answers a direct tool list in a few seconds, so the wait is in Kimi Code on this "
                      "computer: update Node.js or Kimi Code, then run this check again", out.stderr)
        self.assertNotIn("recorded", out.stdout)
        self.assertIsNone(slow)
        # Another server's tools are not the KubeTEE server's.
        out, calls, _ = self.check([dict(self.LISTED, serverName="other")], [dict(self.LISTED, serverName="other")])
        self.assertIn("did not finish listing the KubeTEE MCP tools", out.stderr)

    def test_the_text_says_what_the_check_does(self):
        flat = " ".join(self.doc.split())
        self.assertNotIn("slow gateway", self.doc)
        for needle in ("with Kimi Code's own setting `KIMI_MCP_STARTUP_WAIT_MS=90000`, for that run only",
                       "listed (and it says how long that took when it was slow), failed (with Kimi Code's reason), or "
                       "not finished in 90 seconds",
                       "If the block printed `MCP TOOLS SLOW:`, the check passed.",
                       "so a session starts later, or KubeTEE tools may appear some seconds after a session starts"):
            self.assertIn(needle, flat)
        entry = changelog_entry("2.2.6")
        self.assertIn("Check and record (Kimi Code)", entry["apply"]["kimi-code"])
        self.assertLessEqual(len(entry["summary"]), 300)


class KimiStartupWaitTest(unittest.TestCase):
    """2.2.7: Kimi Code waits for the MCP tool list before a session starts (`[mcp] startup_wait_ms`)."""

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.default = heredoc(cls.doc, 'python3 - "${KIMI_CODE_HOME:-$HOME/.kimi-code}" <<\'EOF\'')
        block = next(b for b in re.findall(r"```bash\n(.*?)```", cls.doc, flags=re.DOTALL)
                     if "kimi-kubetee settings written to" in b)
        cls.kubetee = re.search(r"python3 - <<'EOF'\n(.*?)\nEOF\n", block, flags=re.DOTALL).group(1)

    def home(self):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        conf = home / ".config" / "kubetee"
        conf.mkdir(parents=True)
        (conf / "kimi-code.key").write_text("sk-fake\n")
        (conf / "kimi-code.model").write_text("vendor/some-model\n")
        (conf / "kimi-code.effort").write_text("high\n")
        (conf / "kimi-code.info.json").write_text(json.dumps(
            {"vendor/some-model": {"vision": False, "context": 1000, "efforts": ["low", "high"]}}))
        return home

    def run_default(self, home):
        out = subprocess.run([sys.executable, "-I", "-c", self.default, str(home / ".kimi-code")], capture_output=True,
                             text=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})
        self.assertEqual(out.returncode, 0, out.stderr)
        text = (home / ".kimi-code" / "config.toml").read_text()
        import tomllib
        return out.stdout, text, tomllib.loads(text)

    def test_kimi_kubetee_config_has_the_wait(self):
        home = self.home()
        out = subprocess.run([sys.executable, "-I", "-c", self.kubetee], capture_output=True, text=True,
                             env={"HOME": str(home), "PATH": "/usr/bin:/bin"})
        self.assertEqual(out.returncode, 0, out.stderr)
        import tomllib
        conf = tomllib.loads((home / ".kimi-code-kubetee" / "config.toml").read_text())
        self.assertEqual(conf["mcp"], {"startup_wait_ms": 90000})
        mcp = json.loads((home / ".kimi-code-kubetee" / "mcp.json").read_text())
        self.assertEqual(mcp["mcpServers"]["kubetee"]["startupTimeoutMs"], 90000)   # the wait equals the timeout

    def test_default_mode_sets_the_wait_only_when_the_user_set_none(self):
        line = "MCP wait: set startup_wait_ms = 90000 under [mcp]: a session now waits for the MCP tool lists, at most 90 s"
        with self.subTest(case="no config at all"):
            home = self.home()
            out, text, conf = self.run_default(home)
            self.assertIn(line, out)
            self.assertEqual(conf["mcp"], {"startup_wait_ms": 90000})
            self.assertIn("startup_wait_ms = 90000  # set by the KubeTEE skill", text)
        with self.subTest(case="a config with other tables and no [mcp]"):
            home = self.home()
            (home / ".kimi-code").mkdir()
            (home / ".kimi-code" / "config.toml").write_text('theme = "dark"\n\n[thinking]\nenabled = true\n')
            out, text, conf = self.run_default(home)
            self.assertIn(line, out)
            self.assertEqual(conf["mcp"], {"startup_wait_ms": 90000})
            self.assertEqual(conf["thinking"], {"enabled": True})
            self.assertEqual(conf["theme"], "dark")
        with self.subTest(case="the user's [mcp] table without the key: the key is added, the rest kept"):
            home = self.home()
            (home / ".kimi-code").mkdir()
            (home / ".kimi-code" / "config.toml").write_text(
                '[mcp]  # mine\ntool_timeout_ms = 5000\n\n[thinking]\nenabled = true\n')
            out, text, conf = self.run_default(home)
            self.assertIn(line, out)
            self.assertEqual(conf["mcp"], {"startup_wait_ms": 90000, "tool_timeout_ms": 5000})
            self.assertEqual(conf["thinking"], {"enabled": True})

    def test_default_mode_never_changes_the_users_value(self):
        for value in ("0", "500", "2000", "300000"):
            with self.subTest(value=value):
                home = self.home()
                (home / ".kimi-code").mkdir()
                (home / ".kimi-code" / "config.toml").write_text(
                    '[mcp]\ntool_timeout_ms = 5000\nstartup_wait_ms = %s # mine\n\n[thinking]\nenabled = true\n' % value)
                out, text, conf = self.run_default(home)
                self.assertIn("MCP wait: startup_wait_ms is already %s in this config: left as it is" % value, out)
                self.assertEqual(conf["mcp"], {"startup_wait_ms": int(value), "tool_timeout_ms": 5000})
                self.assertNotIn("set by the KubeTEE skill", text)
        with self.subTest(case="dotted key at the top"):
            home = self.home()
            (home / ".kimi-code").mkdir()
            (home / ".kimi-code" / "config.toml").write_text('mcp.startup_wait_ms = 1500\n')
            out, text, conf = self.run_default(home)
            self.assertIn("startup_wait_ms is already 1500", out)
            self.assertEqual(conf["mcp"], {"startup_wait_ms": 1500})
        with self.subTest(case="an inline table is not edited"):
            home = self.home()
            (home / ".kimi-code").mkdir()
            (home / ".kimi-code" / "config.toml").write_text('mcp = { tool_timeout_ms = 5000 }\n')
            out, text, conf = self.run_default(home)
            self.assertIn("in a form this skill does not edit: startup_wait_ms was not set", out)
            self.assertEqual(conf["mcp"], {"tool_timeout_ms": 5000})

    def test_a_second_run_changes_nothing(self):
        home = self.home()
        (home / ".kimi-code").mkdir()
        (home / ".kimi-code" / "config.toml").write_text('[mcp]\ntool_timeout_ms = 5000\n\n[thinking]\nenabled = true\n')
        _, first, conf1 = self.run_default(home)
        out, second, conf2 = self.run_default(home)
        self.assertEqual(first, second)
        self.assertEqual(conf1, conf2)
        self.assertEqual(second.count("startup_wait_ms"), 1)
        self.assertEqual(second.count("[mcp]"), 1)
        self.assertIn("startup_wait_ms is already 90000 in this config: left as it is", out)
        home = self.home()
        _, first, _ = self.run_default(home)
        _, second, _ = self.run_default(home)
        self.assertEqual(first, second)

    def test_the_text_the_undo_and_the_slow_line(self):
        flat = " ".join(self.doc.split())
        for needle in ("It also sets `startup_wait_ms = 90000` under `[mcp]`, only when the user's config sets no "
                       "`startup_wait_ms`",
                       "a value the user set is never changed",
                       "and the `startup_wait_ms` line marked `set by the KubeTEE skill` under `[mcp]`",
                       "Where the list is fast the start is not slower",
                       "the session starts after 90 seconds without the KubeTEE tools",
                       "A new session waits for them, so it starts that much later"):
            self.assertIn(needle, flat)
        entry = changelog_entry("2.2.7")
        for part in ("Default kimi (Kimi Code)", "kimi-kubetee launcher (Kimi Code)", "Check and record (Kimi Code)"):
            self.assertIn(part, entry["apply"]["kimi-code"])
        self.assertLessEqual(len(entry["summary"]), 300)


class KimiToolsCallableTest(unittest.TestCase):
    """2.2.8: the model gets the KubeTEE MCP tools with each request, and the check proves it."""

    def test_no_model_entry_claims_tools_loaded_on_demand(self):
        t = KimiStartupWaitTest("home")
        KimiStartupWaitTest.setUpClass()
        self.addCleanup(t.doCleanups)
        import tomllib
        home = t.home()
        _, text, conf = t.run_default(home)
        self.assertEqual(conf["models"]["kubetee/vendor/some-model"]["capabilities"], ["thinking", "tool_use"])
        out = subprocess.run([sys.executable, "-I", "-c", t.kubetee], capture_output=True, text=True,
                             env={"HOME": str(home), "PATH": "/usr/bin:/bin"})
        self.assertEqual(out.returncode, 0, out.stderr)
        kubetee = (home / ".kimi-code-kubetee" / "config.toml").read_text()
        conf = tomllib.loads(kubetee)
        self.assertEqual(len(conf["models"]), 2)                 # one entry for each effort
        for entry in conf["models"].values():
            self.assertEqual(entry["capabilities"], ["thinking", "tool_use"])
        self.assertNotIn("select_tools", conf["tools"]["enabled"])
        self.assertIn("mcp__kubetee__*", conf["tools"]["enabled"])
        for written in (text, kubetee):
            self.assertNotIn("dynamically_loaded_tools", written)
        self.assertNotIn('"deferred"', full_skill())

    def test_the_check_fails_when_the_tools_are_listed_but_not_given_to_the_model(self):
        t = KimiCheckWaitsForMcpTest("check")
        KimiCheckWaitsForMcpTest.setUpClass()
        self.addCleanup(t.doCleanups)
        out, calls, _ = t.check([t.LISTED], given=0)
        self.assertNotEqual(out.returncode, 0)
        self.assertEqual(len(calls), 1)
        self.assertIn("KubeTEE tools given to the model with its first request: 0", out.stdout)
        self.assertIn("check failed, nothing recorded: the KubeTEE tools were listed but not given to the model, which "
                      "cannot call them", out.stderr)
        self.assertNotIn("recorded kimi-code", out.stdout)
        out, calls, _ = t.check([t.LISTED], given=41)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("KubeTEE tools given to the model with its first request: 41", out.stdout)
        self.assertIn("recorded kimi-code kubetee", out.stdout)
        # Listed only in the waiting call: that call's first request is the one that counts.
        out, calls, _ = t.check([], [dict(t.LISTED, after_ms=30962)], given=3)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("with its first request: 3", out.stdout)

    def test_the_text_says_the_cost(self):
        flat = " ".join(full_skill().split())
        for needle in ("every request carries the definitions of all KubeTEE tools, about 33,000 more input tokens when "
                       "measured",
                       "through the gateway a definition loaded that way does not reach the model",
                       "give them to the model with its first request (`llm.tools_snapshot`)"):
            self.assertIn(needle, flat)
        entry = changelog_entry("2.2.8")
        for part in ("Default kimi (Kimi Code)", "kimi-kubetee launcher (Kimi Code)", "Check and record (Kimi Code)"):
            self.assertIn(part, entry["apply"]["kimi-code"])
        self.assertLessEqual(len(entry["summary"]), 300)


FAKE_HERMES_CONFIG = r"""#!/usr/bin/env python3
import json, os, sys
path = os.environ["FAKE_HERMES_STATE"]
state = json.load(open(path))
a = sys.argv[1:]
assert a[:2] == ["-p", state["profile"]], a
a = a[2:]
state["calls"].append(a[:3])
if a[:2] == ["config", "get"]:
    value = state["config"]
    for part in a[2].split("."):
        value = value.get(part) if isinstance(value, dict) else None
    json.dump(state, open(path, "w"))
    if value is None:
        print("Config key not set")
        sys.exit(1)
    print(json.dumps(value))
elif a[:3] == ["config", "set", "providers.kubetee"]:
    state["config"]["providers"]["kubetee"] = json.loads(a[3])
    json.dump(state, open(path, "w"))
    print("set providers.kubetee")
else:
    sys.exit("fake hermes: unexpected " + " ".join(a))
"""


class HermesModelListRefreshTest(unittest.TestCase):
    """2.2.9: a Hermes profile set up earlier gets the chat models published since, and nothing else changes."""

    OLD = ["vendor/a-tee", "vendor/selected-tee", "vendor/b-tee", "vendor/c-tee", "vendor/d-tee"]
    NEW = ["vendor/z-new-tee", "vendor/m-new-tee", "vendor/e-new-tee", "vendor/k-new-tee"]
    OTHER = {"vendor/image-tee": "image_generation", "vendor/video-tee": "video_generation",
             "vendor/decide-tee": "decisions", "vendor/embed-tee": "embedding"}
    MODELS_URL = "https://llm.kubetee.ai/v1/models?include_metadata=true"
    INFO_URL = "https://llm.kubetee.ai/v1/model/info"

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.script = heredoc(cls.doc, 'cat > "$HOME_DIR/scripts/kubetee-models.py" <<\'EOF\'')

    def profile(self, name="kubetee-tee", selected="vendor/selected-tee", saved=None, discover=False):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        hermes_home = home / "profiles" / name
        (hermes_home / "scripts").mkdir(parents=True)
        (hermes_home / "scripts" / "kubetee-models.py").write_text(self.script)
        (hermes_home / ".env").write_text("OTHER=1\nKUBETEE_API_KEY=sk-fake\n")
        (home / "bin").mkdir()
        (home / "bin" / "hermes").write_text(FAKE_HERMES_CONFIG.replace("/usr/bin/env python3", sys.executable))
        (home / "bin" / "hermes").chmod(0o755)
        state = {"profile": name, "calls": [], "config": {
            "model": {"provider": "custom:kubetee", "default": selected, "base_url": "https://llm.kubetee.ai/v1",
                      "api_mode": "chat_completions"},
            "agent": {"reasoning_effort": "high"},
            "providers": {"kubetee": {"name": "KubeTEE", "api": "https://llm.kubetee.ai/v1",
                                      "key_env": "KUBETEE_API_KEY", "transport": "chat_completions",
                                      "default_model": selected, "discover_models": discover,
                                      "models": list(self.OLD if saved is None else saved)},
                          "other": {"name": "Other", "models": ["x"]}}}}
        (home / "state.json").write_text(json.dumps(state))
        return home, hermes_home

    def routes(self, chat, tee_only_extra=()):
        # The live list in another order than the saved one, the mode left out for one chat row, and four
        # rows that are not chat models.
        ids = list(reversed(chat)) + list(self.OTHER) + list(tee_only_extra)
        rows = [{"model_name": n, "model_info": {"mode": self.OTHER.get(n, "chat")}} for n in ids]
        listed = [{"id": n, **({} if n == chat[0] else {"mode": self.OTHER.get(n, "chat")})} for n in ids]
        return {self.MODELS_URL: {"body": json.dumps({"data": listed}).encode().hex()},
                self.INFO_URL: {"body": json.dumps({"data": rows}).encode().hex()}}

    def refresh(self, home, hermes_home, routes, name="kubetee-tee"):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "routes.json").write_text(json.dumps(routes))
        env = {"PATH": "%s:/usr/bin:/bin" % (home / "bin"), "HOME": str(home),
               "FAKE_HERMES_STATE": str(home / "state.json")}
        out = subprocess.run([sys.executable, "-I", "-c", FAKE_GATEWAY, str(tmp / "routes.json"),
                              str(hermes_home / "scripts" / "kubetee-models.py"), str(tmp / "log.json"), name],
                             capture_output=True, text=True, env=env)
        return out, json.loads((home / "state.json").read_text()), json.loads((tmp / "log.json").read_text())

    def test_an_old_five_model_list_gets_the_nine_chat_models_and_nothing_else_changes(self):
        home, hermes_home = self.profile()
        before = json.loads((home / "state.json").read_text())["config"]
        routes = self.routes(self.OLD + self.NEW)
        out, state, seen = self.refresh(home, hermes_home, routes)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        provider = state["config"]["providers"]["kubetee"]
        # A stable order: the saved ids keep their place, the new ones follow by name.
        self.assertEqual(provider["models"], self.OLD + sorted(self.NEW))
        self.assertEqual(len(provider["models"]), 9)
        self.assertFalse(set(provider["models"]) & set(self.OTHER))
        self.assertIs(provider["discover_models"], True)  # discovery on; the saved list is the fallback
        self.assertEqual(out.stdout.strip(),
                         "model list: 4 added (%s), 0 removed; now 9 models, discovery on" % " ".join(sorted(self.NEW)))
        # Only the list changed: the selection, the effort, the key and the other provider are as before.
        after = json.loads(json.dumps(state["config"]))
        after["providers"]["kubetee"]["models"] = before["providers"]["kubetee"]["models"]
        after["providers"]["kubetee"]["discover_models"] = False
        self.assertEqual(after, before)
        self.assertEqual((hermes_home / ".env").read_text(), "OTHER=1\nKUBETEE_API_KEY=sk-fake\n")
        self.assertEqual([c[:3] for c in state["calls"] if c[1] == "set"], [["config", "set", "providers.kubetee"]])
        self.assertEqual([r["url"] for r in seen], [self.MODELS_URL, self.INFO_URL])
        self.assertTrue(all(r["headers"].get("Authorization") == "Bearer sk-fake" for r in seen))
        self.assertNotIn("sk-fake", out.stdout + out.stderr)
        # A second run changes nothing and writes nothing.
        state["calls"] = []
        (home / "state.json").write_text(json.dumps(state))
        out, again, _ = self.refresh(home, hermes_home, routes)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(out.stdout.strip(), "model list: up to date (9 models), discovery on")
        self.assertEqual(again["config"], state["config"])
        self.assertFalse([c for c in again["calls"] if c[1] == "set"])

    def test_a_selected_model_that_disappeared_is_reported_and_not_replaced(self):
        home, hermes_home = self.profile()
        left = [m for m in self.OLD if m != "vendor/selected-tee"]
        out, state, _ = self.refresh(home, hermes_home, self.routes(left + self.NEW))
        self.assertEqual(out.returncode, 3, out.stdout + out.stderr)
        self.assertIn("model list: 4 added (%s), 1 removed (vendor/selected-tee); now 8 models" % " ".join(sorted(self.NEW)),
                      out.stdout)
        self.assertIn("SELECTED MODEL NOT ELIGIBLE: vendor/selected-tee is not a -tee chat model this key can use. It is "
                      "still the selected model: nothing was switched. Ask the user", out.stdout)
        config = state["config"]
        self.assertEqual(config["model"]["default"], "vendor/selected-tee")
        self.assertEqual(config["providers"]["kubetee"]["default_model"], "vendor/selected-tee")
        self.assertEqual(config["agent"]["reasoning_effort"], "high")
        self.assertEqual(config["providers"]["kubetee"]["models"], left + sorted(self.NEW))

    def test_a_model_picked_in_the_picker_that_is_not_a_tee_chat_model_is_reported(self):
        # With discovery on the picker can select any id the key sees: the guard does not depend on names.
        chat = self.OLD + ["vendor/plain-chat"]
        for picked, strict in (("vendor/video-tee", True), ("vendor/embed-tee", True), ("vendor/plain-chat", True),
                               ("vendor/decide-tee", False)):
            with self.subTest(picked=picked, strict=strict):
                name = "kubetee-tee" if strict else "work"
                home, hermes_home = self.profile(name=name, selected=picked, discover=True)
                out, state, _ = self.refresh(home, hermes_home, self.routes(chat), name=name)
                self.assertEqual(out.returncode, 3, out.stdout + out.stderr)
                self.assertIn("SELECTED MODEL NOT ELIGIBLE: %s is not %s chat model this key can use"
                              % (picked, "a -tee" if strict else "a"), out.stdout)
                self.assertEqual(state["config"]["model"]["default"], picked)   # reported, never switched
                self.assertNotIn(picked, state["config"]["providers"]["kubetee"]["models"])
        home, hermes_home = self.profile(name="work", selected="vendor/plain-chat", discover=True)
        out, _, _ = self.refresh(home, hermes_home, self.routes(chat), name="work")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_the_confidential_profile_keeps_only_tee_ids_and_another_profile_keeps_every_chat_id(self):
        chat = self.OLD + ["vendor/plain-chat"]
        home, hermes_home = self.profile(discover=True)
        out, state, _ = self.refresh(home, hermes_home, self.routes(chat))
        self.assertEqual(out.stdout.strip(), "model list: up to date (5 models), discovery on")
        home, hermes_home = self.profile(name="work")
        out, state, _ = self.refresh(home, hermes_home, self.routes(chat), name="work")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(state["config"]["providers"]["kubetee"]["models"], chat)

    def test_discovery_is_switched_on_and_a_failed_read_changes_nothing(self):
        home, hermes_home = self.profile(discover=False)
        out, state, _ = self.refresh(home, hermes_home, self.routes(self.OLD))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIs(state["config"]["providers"]["kubetee"]["discover_models"], True)
        self.assertEqual(state["config"]["providers"]["kubetee"]["models"], self.OLD)
        home, hermes_home = self.profile()
        before = json.loads((home / "state.json").read_text())["config"]
        for routes in ({self.MODELS_URL: {"status": 401, "body": b"{}".hex()}},
                       {self.MODELS_URL: {"body": json.dumps({"data": []}).encode().hex()},
                        self.INFO_URL: {"body": json.dumps({"data": []}).encode().hex()}}):
            out, state, _ = self.refresh(home, hermes_home, routes)
            self.assertNotEqual(out.returncode, 0)
            self.assertIn("nothing changed", out.stderr)
            self.assertEqual(state["config"], before)

    def test_the_same_models_as_the_provider_part(self):
        # The provider part and the refresh must agree on the list for one gateway answer.
        provider_script = heredoc(self.doc, 'python3 - "$ENV_FILE" "$OLD" "$OLDEFFORT" "$MODEL" "$EFFORT" "$PROFILE" <<\'EOF\'')
        chat = self.OLD + self.NEW + ["vendor/plain-chat"]
        for name in ("kubetee-tee", "work"):
            with self.subTest(profile=name):
                home, hermes_home = self.profile(name=name, saved=[])
                path = home / "provider.py"
                path.write_text(provider_script)
                result, _ = run_with_gateway(path, self.routes(chat), (
                    str(hermes_home / ".env"), "null", "null", "vendor/selected-tee", "high", name), home=home)
                self.assertEqual(result.returncode, 0, result.stderr)
                provider = json.loads(result.stdout.strip().splitlines()[-1])["provider"]
                self.assertIs(provider["discover_models"], True)
                written = provider["models"]
                out, state, _ = self.refresh(home, hermes_home, self.routes(chat), name=name)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                self.assertEqual(set(state["config"]["providers"]["kubetee"]["models"]), set(written))

    def test_the_text_and_the_changelog(self):
        flat = " ".join(self.doc.split())
        for needle in ("the picker shows what the key can use; a few entries are not chat models (video, embeddings, "
                       "decisions) and fail if chosen for chat",
                       "The Hermes app was not run when this part was written",
                       "export CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1",
                       'test -f "$HOME_DIR/scripts/kubetee-models.py"; then python3 "$HOME_DIR/scripts/kubetee-models.py" '
                       '"$PROFILE"',
                       '("Model list (Hermes)", "provider")',
                       "**Refresh the model list.** The saved list is a copy made by this block"):
            self.assertIn(needle, flat)
        self.assertNotIn('"discover_models": False', self.doc)
        entry = changelog_entry("2.2.9")
        self.assertEqual(entry["apply"]["hermes"], ["Model list (Hermes)"])
        for cli, parts in entry["apply"].items():
            if cli == "codex":       # Codex reads the gateway's list itself: only its launcher stamp
                self.assertEqual(parts, ["codex-kubetee launcher (Codex)"])
            elif cli != "hermes":
                self.assertEqual(parts[0], "Key, model and effort (coding CLIs)")
                self.assertEqual(len(parts), 3)
        self.assertLessEqual(len(entry["summary"]), 300)


class CliModelListRefreshTest(RenamedModelCatalogTest):
    """2.2.9: the key and model block refreshes a coding CLI's saved list and says what changed."""

    def test_empty_answers_keep_the_choice_and_report_the_new_models(self):
        for cli in ("claude-code", "codex", "opencode", "kimi-code"):
            with self.subTest(cli=cli):
                old = [n for n in self.CHAT if n not in (self.QWEN, "vendor/another-chat-tee")] + ["vendor/gone-tee"]
                (self.conf / (cli + ".key")).write_text("sk-fake\n")
                (self.conf / (cli + ".model")).write_text(self.DEFAULT + "\n")
                (self.conf / (cli + ".effort")).write_text("medium\n")
                (self.conf / (cli + ".fast")).write_text(self.FAST + "\n")
                (self.conf / (cli + ".models")).write_text("".join(n + "\n" for n in old))
                args = (cli, str(self.keydir), "", "", "kubetee", "")
                result, _ = run_with_gateway(self.cli_script_path, self.routes, args, home=self.home)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("model list: 2 added (%s vendor/not-active-yet-tee), 1 removed (vendor/gone-tee); now 7 models"
                              % "vendor/another-chat-tee", result.stdout)
                self.assertEqual((self.conf / (cli + ".model")).read_text().strip(), self.DEFAULT)
                self.assertEqual((self.conf / (cli + ".effort")).read_text().strip(), "medium")
                self.assertEqual((self.conf / (cli + ".key")).read_text(), "sk-fake\n")
                self.assertEqual(set((self.conf / (cli + ".models")).read_text().split()), set(self.CHAT))
                self.assertNotIn(self.EMBEDDING, (self.conf / (cli + ".info.json")).read_text())
                result, _ = run_with_gateway(self.cli_script_path, self.routes, args, home=self.home)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("model list:", result.stdout)

    def test_a_stored_model_that_disappeared_stops_and_keeps_the_files(self):
        (self.conf / "codex.key").write_text("sk-fake\n")
        (self.conf / "codex.model").write_text("vendor/gone-tee\n")
        (self.conf / "codex.effort").write_text("high\n")
        (self.conf / "codex.models").write_text("vendor/gone-tee\n")
        result, _ = run_with_gateway(self.cli_script_path, self.routes,
                                     ("codex", str(self.keydir), "", "", "kubetee", ""), home=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("vendor/gone-tee", result.stderr)
        self.assertEqual((self.conf / "codex.model").read_text(), "vendor/gone-tee\n")
        self.assertEqual((self.conf / "codex.models").read_text(), "vendor/gone-tee\n")


class ClaudeLauncherLiveModelTest(unittest.TestCase):
    """2.2.9: claude-kubetee starts on a model published after the setup, when the gateway calls it a -tee chat model."""

    MODELS_URL = "https://llm.kubetee.ai/v1/models?include_metadata=true"

    @classmethod
    def setUpClass(cls):
        doc = full_skill()
        cls.launcher = next(b for b in re.findall(r"```bash\n(.*?)```", doc, flags=re.DOTALL)
                            if 'cat > "$HOME/.local/bin/claude-kubetee.new" <<\'EOF\'' in b)
        match = re.search(r'live="\$\(python3 - "\$conf/claude-code\.key" "\$model" "\$fast" <<\'PY\'\n(.*?)\nPY\n', cls.launcher,
                          flags=re.DOTALL)
        assert match is not None
        cls.lookup = match.group(1) + "\n"

    def look(self, model, fast):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        (home / "key").write_text("sk-fake\n")
        (home / "lookup.py").write_text(self.lookup)
        rows = [{"id": "vendor/new-tee", "mode": "chat", "max_input_tokens": 262144},
                {"id": "vendor/no-mode-tee"}, {"id": "vendor/plain", "mode": "chat", "max_input_tokens": 1000},
                {"id": "vendor/video-tee", "mode": "video_generation"}, {"id": "vendor/embed-tee", "mode": "embedding"}]
        routes = {self.MODELS_URL: {"body": json.dumps({"data": rows}).encode().hex()}}
        return run_with_gateway(home / "lookup.py", routes, (str(home / "key"), model, fast), home=home)

    def test_an_unsaved_tee_chat_model_gets_its_context_size_from_the_gateway(self):
        result, seen = self.look("vendor/new-tee", "vendor/no-mode-tee")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split(), ["262144", "131072"])
        self.assertEqual(seen[0]["headers"].get("Authorization"), "Bearer sk-fake")
        self.assertNotIn("sk-fake", result.stdout)

    def test_a_model_that_is_not_a_tee_chat_model_is_refused(self):
        for model in ("vendor/video-tee", "vendor/embed-tee", "vendor/plain", "vendor/unknown-tee"):
            with self.subTest(model=model):
                result, _ = self.look(model, "vendor/new-tee")
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout.strip(), "")
                result, _ = self.look("vendor/new-tee", model)
                self.assertNotEqual(result.returncode, 0)

    def test_the_launcher_asks_only_when_the_saved_list_does_not_know_the_model(self):
        launcher = self.launcher
        self.assertLess(launcher.index('if [ -z "$window" ] || [ -z "$fast_window" ]; then'), launcher.index("<<'PY'\nimport json, ssl"))
        self.assertIn("is not a -tee chat model this key can use, or the gateway did not answer", launcher)
        self.assertIn("export CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1", launcher)
        # The suffix rule still comes first and needs no network.
        self.assertLess(launcher.index("confidential mode requires a model id ending in -tee"),
                        launcher.index('if [ -z "$window" ]'))


class LauncherProgramTest(unittest.TestCase):
    """2.2.18: claude-kubetee and kimi-kubetee name the program they start, and start exactly the one they
    started before. The launchers are written by the skill's own blocks into a home of their own and run
    with stand-in programs; no real CLI, key or gateway is used."""

    MODEL = "vendor/a-tee"
    # As an npm install has it: a script for node. (The setup block skips shell and Python wrappers.)
    STANDIN = """#!/usr/bin/env node
import json, os, sys, time
with open(%r, "a") as f:
    f.write(json.dumps({"name": %r, "path": sys.argv[0], "args": sys.argv[1:], "pid": os.getpid(),
                        "cwd": os.getcwd(), "env": dict(os.environ)}) + "\\n")
if os.environ.get("STANDIN_WAIT"):
    time.sleep(60)
sys.exit(int(os.environ.get("STANDIN_EXIT", "0")))
"""
    ARGUMENTS = ([], [""], ["a b", "", "it's", '"quoted"', "$HOME", "$(exit 9)", "`x`", "*", "back\\slash", "two\nlines", "-c", "--"])

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.blocks = re.findall(r"```bash\n(.*?)```", cls.doc, flags=re.DOTALL)

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, True)
        self.home = self.base / "home of a user"
        self.conf = self.home / ".config" / "kubetee"
        self.conf.mkdir(parents=True)
        self.record = self.base / "started.jsonl"
        self.tools = self.base / "tools"
        self.work = self.base / "work"
        self.work.mkdir()
        for name in ("node", "python3"):
            self.executable(self.tools / name, '#!/bin/sh\nexec "%s" "$@"\n' % sys.executable)

    @staticmethod
    def executable(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755)
        return path

    def program(self, path, name):
        return self.executable(path, self.STANDIN % (str(self.record), name))

    def env(self, *dirs, **more):
        path = os.pathsep.join([str(d) for d in dirs] + [str(self.tools), "/usr/bin", "/bin"])
        env = {"HOME": str(self.home), "PATH": path, "SHLVL": "1", "LANG": "C.UTF-8", "TMPDIR": str(self.base)}
        for name in ("CONFIG", "DATA", "STATE", "CACHE"):
            env["XDG_%s_HOME" % name] = str(self.home / ("xdg-" + name.lower()))
        env.update(more)
        return env

    def run_block(self, needle, env):
        found = [b for b in self.blocks if needle in b]
        self.assertEqual(len(found), 1, needle)
        out = subprocess.run(["/bin/bash", "-c", found[0]], capture_output=True, text=True, env=env, cwd=str(self.work),
                             timeout=60)   # a launcher that comes back to itself never ends
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def started(self):
        """What the stand-ins recorded since the last call."""
        if not self.record.exists():
            return []
        rows = [json.loads(line) for line in self.record.read_text().splitlines()]
        self.record.unlink()
        return rows

    def start(self, launcher, args, env, shell=None):
        out = subprocess.run(([shell] if shell else []) + [str(launcher), *args], capture_output=True, text=True,
                             env=env, cwd=str(self.work), stdin=subprocess.DEVNULL, timeout=60)
        return out, self.started()

    def start_one(self, launcher, args, env, shell=None):
        out, rows = self.start(launcher, args, env, shell)
        self.assertEqual((out.returncode, out.stderr, len(rows)), (0, "", 1), out)
        return rows[0]

    def shells(self):
        """/bin/sh is bash on macOS and dash on Debian and Ubuntu; dash runs here where it is installed."""
        return [s for s in ("/bin/sh", "/bin/bash", "/bin/dash") if Path(s).exists()]

    def claude(self, *dirs, **more):
        """Set up claude-kubetee with the skill's two blocks; the PATH of the setup is `dirs`."""
        for name, value in (("key", "sk-fake"), ("model", self.MODEL), ("fast", self.MODEL), ("effort", "high"),
                            ("windows", self.MODEL + "\t1000")):
            (self.conf / ("claude-code." + name)).write_text(value + "\n")
        env = self.env(*dirs, **more)
        self.run_block("binary, skipped = None, []", env)
        self.run_block('cat > "$HOME/.local/bin/claude-kubetee.new" <<\'EOF\'', env)
        self.assertEqual([r["args"][:2] for r in self.started()], [["mcp", "remove"], ["mcp", "add-json"]])
        return self.home / ".local" / "bin" / "claude-kubetee"

    def claude_options(self, args):
        """The options the launcher adds after the user's own arguments."""
        at = len(args) - args[::-1].index("--setting-sources") - 1
        self.assertEqual(args[at:at + 5], ["--setting-sources", "user", "--strict-mcp-config", "--mcp-config",
                                           str(self.home / ".claude-kubetee" / "kubetee-mcp.json")])
        self.assertEqual(args[at + 5], "--settings")
        self.assertEqual(args[at + 7], "--append-system-prompt")
        self.assertEqual(len(args), at + 9)
        return args[:at]

    def claude_commands(self, launcher):
        text = launcher.read_text()
        arm = re.search(r'(?s)case "\$\{1:-\}" in\n((?:(?!esac).)*?)\)\n\s*exec claude "\$@" ;;', text)
        assert arm is not None
        commands = re.sub(r"[\s\\]", "", arm.group(1)).split("|")
        self.assertLessEqual({"mcp", "auth", "update", "doctor", "-v", "--version", "-h", "--help"}, set(commands))
        self.assertGreaterEqual(len(commands), 22)
        return commands

    def kimi(self, *dirs):
        for name, value in (("key", "sk-fake"), ("model", self.MODEL), ("effort", "high"),
                            ("info.json", json.dumps({self.MODEL: {"vision": False, "context": 1000, "efforts": ["high"]}}))):
            (self.conf / ("kimi-code." + name)).write_text(value + "\n")
        self.run_block("# kubetee-launcher %s kimi-code\n" % self.version(), self.env(*dirs))
        self.assertEqual(self.started(), [])
        return self.home / ".local" / "bin" / "kimi-kubetee"

    def kimi_options(self):
        return ["-m", "kubetee/%s:high" % self.MODEL, "--skills-dir", str(self.home / ".kimi-code-kubetee" / "skills")]

    def version(self):
        return re.search(r"(?m)^version: ([0-9.]+)$", frontmatter(self.doc)).group(1)

    def as_before(self, launcher, name, start):
        """The same launcher with the start lines it had up to version 2.2.17."""
        text = launcher.read_text()
        old = re.sub(r"(?m)^(?:if \[ -z \"\$\{BASH_VERSION:-\}\" \].*|set \+o posix|hash -p .*)\n", "", text)
        old = old.replace('bin="$(type -P "${KIMI_BIN:-kimi}")"', 'command -v "${KIMI_BIN:-kimi}" > /dev/null 2>&1')
        old = re.sub(r"\bexec %s " % name, lambda m: "exec %s " % start, old)
        self.assertNotIn("hash -p", old)
        self.assertNotRegex(old, r"bash -p|type -P")
        self.assertGreaterEqual(old.count("exec " + start), 2)
        return self.executable(self.base / ("before-" + launcher.name), old)

    def test_the_launchers_name_the_program_they_start(self):
        for cli, name in (("claude-code", "claude"), ("kimi-code", "kimi")):
            text = re.search(r"(?s)<<'EOF'\n(#!/bin/sh\n# kubetee-launcher [0-9.]+ %s\n.*?)\nEOF\n" % cli, self.doc).group(1)
            code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
            words = re.findall(r"\bexec\s+(\S+)", code)
            self.assertEqual(set(words), {"bash", name}, "a scanner and a reader must see which program starts")

    def test_claude_kept_program_starts_whatever_path_holds(self):
        kept = self.program(self.base / "npm" / "bin" / "claude", "kept")
        launcher = self.claude(kept.parent)
        self.assertEqual((self.conf / "claude-code.bin").read_text(), str(kept) + "\n")
        other = self.program(self.base / "earlier" / "claude", "other")
        # A second program earlier in PATH, and a PATH that does not hold the kept one at all.
        for env in (self.env(kept.parent), self.env(other.parent, kept.parent), self.env(other.parent), self.env()):
            for shell in [None] + self.shells():
                for args in (["mcp", "list"], ["-p", "hi"]):
                    with self.subTest(path=env["PATH"], shell=shell, args=args):
                        row = self.start_one(launcher, args, env, shell)
                        self.assertEqual((row["name"], row["path"]), ("kept", str(kept)))
                        self.assertEqual(row["env"]["PATH"], env["PATH"])
                        self.assertEqual(row["cwd"], str(self.work.resolve()))

    def test_claude_setup_skips_a_wrapper_and_the_launcher_does_not_come_back_to_it(self):
        wrapper = self.executable(self.base / "wrap" / "claude", '#!/bin/sh\nexec claude-kubetee "$@"\n')
        kept = self.program(self.base / "real" / "claude", "kept")
        env = self.env(wrapper.parent, self.home / ".local" / "bin", kept.parent)
        launcher = self.claude(wrapper.parent, self.home / ".local" / "bin", kept.parent)
        self.assertEqual(self.start_one(launcher, ["--version"], env)["path"], str(kept))

    def test_claude_path_with_spaces_and_a_renamed_program(self):
        kept = self.program(self.base / "with a  space" / "claude", "kept")
        launcher = self.claude(kept.parent)
        self.program(self.base / "earlier" / "claude", "other")
        renamed = self.program(self.base / "it's $HOME: 100%" / "claude 2.1.x", "renamed")
        for path, name in ((kept, "kept"), (renamed, "renamed")):
            (self.conf / "claude-code.bin").write_text(str(path) + "\n")   # the user gave this path
            for args in (["doctor"], ["hi"]):
                with self.subTest(name=name, args=args):
                    row = self.start_one(launcher, args, self.env(self.base / "earlier"))
                    self.assertEqual((row["name"], row["path"]), (name, str(path)))

    def test_claude_symlink_of_the_native_installer(self):
        versions = self.home / ".local" / "share" / "claude" / "versions"
        self.program(versions / "2.1.0", "2.1.0")
        self.program(versions / "2.2.0", "2.2.0")
        link = self.home / ".local" / "bin" / "claude"
        link.parent.mkdir(parents=True)
        link.symlink_to(versions / "2.1.0")
        launcher = self.claude(link.parent)
        self.assertEqual((self.conf / "claude-code.bin").read_text(), str(link) + "\n")
        self.program(self.base / "earlier" / "claude", "other")
        env = self.env(self.base / "earlier", link.parent)
        self.assertEqual(self.start_one(launcher, ["hi"], env)["name"], "2.1.0")
        # An update of Claude Code moves the link: the launcher follows it, as before.
        link.unlink()
        link.symlink_to(versions / "2.2.0")
        for args in (["hi"], ["--version"]):
            row = self.start_one(launcher, args, env)
            self.assertEqual((row["name"], row["path"]), ("2.2.0", str(link)))

    def test_claude_program_that_is_gone_is_not_replaced_by_another_one(self):
        kept = self.program(self.base / "real" / "claude", "kept")
        launcher = self.claude(kept.parent)
        env = self.env(self.program(self.base / "earlier" / "claude", "other").parent, kept.parent)
        kept.rename(kept.with_name("moved"))
        for shell in [None] + self.shells():
            for args in ([], ["mcp", "list"], ["hi"]):
                with self.subTest(shell=shell, args=args):
                    out, rows = self.start(launcher, args, env, shell)
                    self.assertEqual((out.returncode, rows), (1, []))
                    self.assertEqual(out.stderr, "claude-kubetee: setup incomplete; run the KubeTEE skill again\n")
        # Gone after the launcher looked, for example during an update of Claude Code: it fails too.
        python = self.executable(self.base / "late" / "python3", '#!/bin/sh\nrm -f "%s"\nexec "%s" "$@"\n'
                                 % (kept, sys.executable))
        env["PATH"] = str(python.parent) + os.pathsep + env["PATH"]
        for shell in [None] + self.shells():
            with self.subTest(shell=shell):
                shutil.copy2(kept.with_name("moved"), kept)
                out, rows = self.start(launcher, ["hi"], env, shell)
                self.assertFalse(kept.exists())
                self.assertEqual(rows, [])
                self.assertNotEqual(out.returncode, 0)

    def test_claude_every_subcommand_and_every_argument_arrives_unchanged(self):
        kept = self.program(self.base / "real" / "claude", "kept")
        launcher = self.claude(kept.parent)
        env = self.env(kept.parent)
        for command in self.claude_commands(launcher):
            with self.subTest(command=command):
                args = [command] + self.ARGUMENTS[2]
                self.assertEqual(self.start_one(launcher, args, env)["args"], args)
        for shell in [None] + self.shells():
            for args in self.ARGUMENTS:
                with self.subTest(shell=shell, args=args):
                    row = self.start_one(launcher, args, env, shell)
                    self.assertEqual(self.claude_options(row["args"]), args)

    def test_exit_code_and_signals_come_back(self):
        kept = self.program(self.base / "real" / "claude", "claude").parent
        self.program(kept / "kimi", "kimi")
        for launcher in (self.claude(kept), self.kimi(kept)):
            for shell in [None] + self.shells():
                with self.subTest(launcher=launcher.name, shell=shell):
                    out, rows = self.start(launcher, ["doctor"], self.env(kept, STANDIN_EXIT="7"), shell)
                    self.assertEqual((out.returncode, len(rows)), (7, 1))
                    run = subprocess.Popen(([shell] if shell else []) + [str(launcher), "hi"], cwd=str(self.work),
                                           env=self.env(kept, STANDIN_WAIT="1"), stdin=subprocess.DEVNULL)
                    self.addCleanup(run.kill)
                    for _ in range(600):
                        if self.record.exists() and self.record.read_text().endswith("\n"):
                            break
                        time.sleep(0.05)
                    self.assertEqual([r["pid"] for r in self.started()], [run.pid])   # the launcher became the program
                    run.send_signal(signal.SIGTERM)
                    self.assertEqual(run.wait(30), -signal.SIGTERM)

    def test_the_environment_is_the_one_of_the_launcher_before(self):
        dirs = (self.program(self.base / "real" / "claude", "claude").parent,)
        self.program(self.base / "real" / "kimi", "kimi")
        ran = self.base / "startup-file-ran"
        startup = self.base / "startup"
        startup.write_text('echo ran >> "%s"\n' % ran)
        extra = {"BASH_ENV": str(startup), "ENV": str(startup), "CDPATH": "/tmp", "EMPTY": "", "WITH_SPACE": "a  b\nc",
                 "BASH_FUNC_claude%%": '() { echo function >> "%s"; }' % ran,
                 "BASH_FUNC_kimi%%": '() { echo function >> "%s"; }' % ran,
                 "ANTHROPIC_API_KEY": "sk-other", "KIMI_API_KEY": "sk-other", "OTEL_EXPORTER": "x"}
        for launcher, name, start in ((self.claude(*dirs), "claude", '"$bin"'), (self.kimi(*dirs), "kimi", '"${KIMI_BIN:-kimi}"')):
            before = self.as_before(launcher, name, start)
            for shell in [None] + [s for s in self.shells() if s != "/bin/bash"]:   # bash itself reads BASH_ENV
                for args in (["doctor"], ["hi"]):
                    with self.subTest(launcher=launcher.name, shell=shell, args=args):
                        now = self.start_one(launcher, args, self.env(*dirs, **extra), shell)
                        self.assertFalse(ran.exists(), "a startup file or an exported function ran")
                        then = self.start_one(before, args, self.env(*dirs, **extra), shell)
                        for row in (now, then):
                            row["env"].pop("_", None)   # the shell's own note of the last command
                            del row["pid"]
                        self.assertEqual(now, then)

    def test_kimi_starts_the_first_kimi_on_path_with_its_options(self):
        kept = self.program(self.base / "npm of a user" / "kimi", "first")
        self.program(self.base / "later" / "kimi", "later")
        launcher = self.kimi(kept.parent)
        env = self.env(kept.parent, self.base / "later")
        for shell in [None] + self.shells():
            for args in self.ARGUMENTS:
                with self.subTest(shell=shell, args=args):
                    row = self.start_one(launcher, args, env, shell)
                    self.assertEqual((row["name"], row["path"]), ("first", str(kept)))
                    self.assertEqual(row["args"], self.kimi_options() + args)
                    self.assertEqual(row["env"]["PATH"], env["PATH"])
        for args in (["provider", "list"], ["export", "a b", ""], ["fork", "it's"], ["session", "list"], ["doctor"]):
            with self.subTest(args=args):
                self.assertEqual(self.start_one(launcher, args, env)["args"], args)
        self.assertEqual(self.start_one(launcher, ["help", "me"], env)["args"], ["--help"])
        out, rows = self.start(launcher, ["provider", "add"], env)
        self.assertEqual((out.returncode, rows), (1, []))

    def test_kimi_bin_still_selects_another_program(self):
        """KIMI_BIN is in every launcher since 1.4.0: a name on PATH, a path, or a path from here."""
        self.program(self.base / "bin" / "kimi", "kimi")
        launcher = self.kimi(self.base / "bin")
        named = self.program(self.base / "bin" / "kimi-next", "next")
        spaced = self.program(self.base / "it's a folder" / "kimi 2", "spaced")
        here = self.program(self.work / "bin" / "kimi", "here")
        link = self.base / "bin" / "kimi-link"
        link.symlink_to(spaced)
        env = self.env(self.base / "bin")
        for value, name, path in (("kimi-next", "next", named), (str(spaced), "spaced", spaced), ("./bin/kimi", "here", here),
                                  ("bin/kimi", "here", here), ("kimi-link", "spaced", link), (str(link), "spaced", link),
                                  ("", "kimi", self.base / "bin" / "kimi")):
            for shell in [None] + self.shells():
                for args, seen in ((["doctor"], ["doctor"]), (["help"], ["--help"]), (["hi"], self.kimi_options() + ["hi"])):
                    with self.subTest(value=value, shell=shell, args=args):
                        row = self.start_one(launcher, args, dict(env, KIMI_BIN=value), shell)
                        self.assertEqual((row["name"], row["args"]), (name, seen))
                        self.assertTrue(os.path.samefile(self.work / row["path"], path), row["path"])
        for value in ("kimi-gone", str(self.base / "gone" / "kimi"), "bin"):
            with self.subTest(value=value):
                out, rows = self.start(launcher, ["hi"], dict(env, KIMI_BIN=value))
                self.assertEqual((out.returncode, rows), (1, []))
                self.assertEqual(len(out.stderr.splitlines()), 1, out.stderr)
                self.assertIn("Kimi Code is not installed (no '%s' on PATH)" % value, out.stderr)


class KimiRecommendedModelTest(unittest.TestCase):
    """2.2.10: a first setup of Kimi Code recommends, by rule, the newest Kimi pro model of the live list."""

    HUB = "https://llm.kubetee.ai/public/model_hub"

    @classmethod
    def setUpClass(cls):
        cls.doc = full_skill()
        cls.part = cls.doc[cls.doc.index("#### Recommended model (Kimi Code)"):cls.doc.index("#### Default kimi (Kimi Code)")]
        cls.script = re.search(r"```bash\npython3 - <<'EOF'\n(.*?)\nEOF\n```", cls.part, flags=re.DOTALL).group(1) + "\n"

    def recommend(self, rows, route=None):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        (home / "recommend.py").write_text(self.script)
        routes = {self.HUB: route or {"body": json.dumps(rows).encode().hex()}}
        result, _ = run_with_gateway(home / "recommend.py", routes, home=home)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip().splitlines()[-1]

    @staticmethod
    def rows(*ids, **modes):
        return [{"model_group": i, "mode": modes.get(i, "chat")} for i in ids]

    def test_the_newest_pro_model_of_the_maker_is_recommended_by_rule(self):
        maker = "moonshotai/"
        live = self.rows("vendor/other-pro-tee", maker + "name-k3-tee", maker + "name-k3.1-pro-tee", "vendor/z-tee")
        self.assertEqual(self.recommend(live), "KIMI RECOMMENDED: " + maker + "name-k3.1-pro-tee")
        # A later version is picked up with no change to the skill, whatever the order of the list.
        newer = self.rows(maker + "name-k3.2-pro-tee", maker + "name-k3.1-pro-tee", maker + "name-k3.10-pro-tee",
                          maker + "name-k4-tee")
        self.assertEqual(self.recommend(newer), "KIMI RECOMMENDED: " + maker + "name-k3.10-pro-tee")
        self.assertEqual(self.recommend(list(reversed(newer))), "KIMI RECOMMENDED: " + maker + "name-k3.10-pro-tee")

    def test_nothing_is_recommended_when_no_model_matches(self):
        maker = "moonshotai/"
        for live in (self.rows("vendor/a-pro-tee", maker + "name-k3-tee"),            # no pro model of the maker
                     self.rows(maker + "name-k3.1-pro"),                             # not a -tee id
                     self.rows(maker + "name-k3.1-profile-tee", maker + "improve-2-tee"),  # "pro" must be a whole word
                     [{"model_group": maker + "name-k3.1-pro-tee", "mode": "embedding"}],  # not a chat model
                     []):
            with self.subTest(live=live):
                self.assertEqual(self.recommend(live), "KIMI RECOMMENDED: none")
        self.assertEqual(self.recommend(None, route={"status": 503}), "KIMI RECOMMENDED: none")
        self.assertEqual(self.recommend({"not": "a list"}), "KIMI RECOMMENDED: none")

    def test_no_model_id_is_written_in_the_part_and_the_rule_is_only_for_kimi_code(self):
        self.assertFalse(re.findall(r"[a-z0-9-]+/[A-Za-z0-9.-]+-tee", self.part))
        self.assertEqual(self.doc.count("KIMI RECOMMENDED:"), self.part.count("KIMI RECOMMENDED:"))
        self.assertEqual(self.doc.count('startswith("moonshotai/")'), 1)
        # The model question of the other agents, and the block that lists the models, recommend nothing.
        choices = self.doc[self.doc.index("#### Model choices (all agents)"):self.doc.index("### Where each agent's setup is")]
        self.assertNotIn("recommend", choices.lower())
        for other in ("claude-code.md", "codex.md", "opencode.md", "hermes.md"):
            text = (ROOT / ".well-known/skills/kubetee/parts" / other).read_text(encoding="utf-8")
            self.assertNotIn("is recommended", text)

    def test_the_sentences_the_user_sees_and_the_rules_around_them(self):
        flat = " ".join(self.part.split())
        for needle in ('**"Kimi Code is built for the Kimi models: `<id>` is recommended."**',
                       '**"Kimi Code is built for the Kimi models: `<id>` is recommended. Which model for Kimi Code?"**',
                       '**"Kimi Code works best with `<id>`. I will set it up with `<chosen id>` as you asked."**',
                       "The recommended id is the first answer",
                       "The first answer is the recommended id, the second the model the user just chose",
                       "The answers stay the model ids themselves",
                       "never override it",
                       "Keep the stored model. Do not ask this question and do not change the selection",
                       "`KIMI RECOMMENDED: none`: ask the Model card as usual and recommend nothing"):
            self.assertIn(needle, flat)
        form = " ".join(self.doc[self.doc.index("### Pause 1: the form"):].split())
        self.assertIn("If Kimi Code is among the answers, run **Recommended model (Kimi Code)**", form)
        self.assertIn("Which model for your KubeTEE agents?", form)

    def test_an_existing_selection_survives_an_update(self):
        # The key and model part with empty answers keeps the stored model, whatever would be recommended.
        t = RenamedModelCatalogTest("setUp")
        RenamedModelCatalogTest.setUpClass()
        t.setUp()
        self.addCleanup(t.doCleanups)
        (t.conf / "kimi-code.key").write_text("sk-fake\n")
        (t.conf / "kimi-code.model").write_text(t.FAST + "\n")          # not the model the rule would recommend
        (t.conf / "kimi-code.effort").write_text("medium\n")
        result, _ = run_with_gateway(t.cli_script_path, t.routes,
                                     ("kimi-code", str(t.keydir), "", "", "kubetee", ""), home=t.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((t.conf / "kimi-code.model").read_text().strip(), t.FAST)
        self.assertEqual((t.conf / "kimi-code.effort").read_text().strip(), "medium")
        entry = changelog_entry("2.2.10")
        self.assertNotIn("Key, model and effort (coding CLIs)", entry["apply"]["kimi-code"])
        self.assertLessEqual(len(entry["summary"]), 300)
