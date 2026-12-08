"""Guard the public agent onboarding: llms.txt map + SKILL.md procedure."""

import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "public"
SERVICE = "5EKtGWqskt8qBqdAZ78pSWRCYRuYmDc5XbwJPDqH1EpiSTEE"
SECRET_PATTERNS = (
    r"\bsk-[A-Za-z0-9_-]{12,}\b",
    r"\bghp_[A-Za-z0-9]{12,}\b",
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    r"\b0x[0-9a-f]{64}\b",
)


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

    def test_points_to_the_skill_index(self):
        self.assertIn("https://kubetee.ai/.well-known/skills/index.json", self.doc)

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


class OnboardingSkillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        cls.blocks = re.findall(r"```bash\n(.*?)```", cls.doc, flags=re.DOTALL)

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
            self.assertNotIn("--daily-spend-cap-gamma", block)
        self.assertIn("ask the user whether they want a daily spend cap", self.doc)
        self.assertIn("If they say no, or do not answer", self.doc)

    def test_asks_for_credit_in_usd_not_tao(self):
        self.assertIn("how much KubeTEE credit they want, in US", self.doc)
        self.assertIn("Do not ask\nthem for a TAO amount", self.doc)
        self.assertNotRegex(self.doc, r"(?i)how much TAO")
        self.assertNotIn("<TAO>", self.doc)
        quote = next(b for b in self.blocks if "TAO=$(python3" in b)
        self.assertIn('"--dry-run"', quote)
        self.assertNotIn("--yes", quote)
        spend = next(b for b in self.blocks if "gamma spend" in b)
        self.assertIn('--amount-gamma "$USD"', spend)

    def test_spend_targets_only_the_published_service(self):
        for block in self.blocks:
            if "gamma spend" in block:
                self.assertIn('--service-hotkey "$SERVICE"', block)
        self.assertIn("SERVICE=" + SERVICE, self.doc)

    def test_secrets_never_reach_output(self):
        create = next(b for b in self.blocks if "wallet create" in b)
        self.assertIn("> /dev/null", create)
        self.assertNotIn("--overwrite", create)
        genkey = next(b for b in self.blocks if "generate-key" in b)
        self.assertIn("umask 077", genkey)
        self.assertIn('> "$KEYDIR/out.json"', genkey)
        self.assertNotRegex(genkey, r"print\([^)]*\bkey\)")
        store = next(b for b in self.blocks if "KUBETEE_API_KEY=" in b)
        self.assertIn("0o600", store)
        self.assertIn('rm -rf "$KEYDIR"', store)
        for block in self.blocks:
            self.assertNotRegex(block, r"cat [^|\n]*(coldkey|hotkeys/|/key\b)")
        for pattern in SECRET_PATTERNS:
            self.assertIsNone(re.search(pattern, self.doc))

    def test_hermes_config_uses_cli_and_env_reference(self):
        self.assertIn("hermes profile create \"$PROFILE\" --no-credentials", self.doc)
        self.assertIn('"key_env": "KUBETEE_API_KEY"', self.doc)
        self.assertIn("model.provider custom:kubetee", self.doc)
        self.assertIn("config env-path", self.doc)
        self.assertNotIn("config.yaml", "".join(self.blocks))

    def test_mcp_uses_the_env_placeholder(self):
        block = next(b for b in self.blocks if "mcp_servers.kubetee" in b)
        self.assertIn('"Authorization": "Bearer ${KUBETEE_API_KEY}"', block)
        self.assertIn('"url": "https://llm.kubetee.ai/mcp"', block)
        self.assertIn('hermes -p "$PROFILE" mcp test kubetee', block)
        self.assertNotIn("--auth header", self.doc)

    def test_hermes_setup_always_includes_mcp_and_skills(self):
        self.assertIn("Do all five parts", self.doc)
        hermes = self.doc.split("### Hermes Agent", 1)[1].split("### Other agents", 1)[0]
        self.assertIn("### MCP tools (Hermes)", hermes)
        self.assertIn("### KubeTEE skills (Hermes)", hermes)
        self.assertNotRegex(hermes, r"hermes[^\n]*--force")

    def test_hub_skills_install_uses_the_public_catalog_and_is_digest_checked(self):
        block = next(b for b in self.blocks if "kubetee-hub-sync.py\" <<'EOF'" in b)
        self.assertIn('ENV_FILE="$(hermes -p "$PROFILE" config env-path)"', block)
        self.assertIn('CATALOG = "https://llm.kubetee.ai/public/skill_hub"', block)
        self.assertIn('ARCHIVES = "https://llm.kubetee.ai/claude-code/plugins/"', block)
        # Public paths only: the script sends no key, so a route-limited key cannot break it.
        self.assertNotIn("Authorization", block)
        self.assertNotIn("KUBETEE_API_KEY", block)
        self.assertNotIn("/skill-hub/", self.doc)
        self.assertIn("hashlib.sha256", block)
        self.assertIn('"skills", "kubetee-hub"', block)
        self.assertIn("redirect_request", block)
        self.assertNotIn("extractall", block)
        self.assertIn('hermes -p "$PROFILE" skills list', self.doc)

    def test_checks_for_a_newer_version_before_use(self):
        step0 = self.doc.split("## Step 0", 1)[1].split("## Step 1", 1)[0]
        self.assertIn("https://kubetee.ai/.well-known/skills/index.json", step0)
        self.assertIn('hermes -p "$PROFILE" skills update kubetee', step0)
        self.assertNotRegex(step0, r"(?m)^hermes skills")
        version = re.search(r"(?m)^version: (.*)$", frontmatter(self.doc)).group(1)
        self.assertIn('THIS_COPY = "%s"' % version, step0)
        self.assertIn("if key(published) > key(THIS_COPY):", step0)
        self.assertIn("PROFILE=<NAME>", step0)
        self.assertIn("PROFILE=default", step0)
        self.assertIn("Updated 1 skill(s).", step0)
        self.assertIn("do not repeat its\nStep 0", step0)
        self.assertIn('print("Hub skills: yes" if found else "Hub skills: no")', step0)
        self.assertNotIn("ls -d", step0)
        self.assertIn("https://kubetee.ai/SKILL.md", step0)
        self.assertIn("first run the Hub block of Step 5", step0)
        self.assertLess(step0.index("first run the Hub block"), step0.index('hermes -p "$PROFILE" skills update kubetee'))
        self.assertIn("npx skills update kubetee", step0)
        self.assertIn("do not overwrite anything", step0)
        self.assertNotIn("--force", step0)
        self.assertLess(self.doc.index("## Step 0"), self.doc.index("## Step 1"))

    def test_problems_are_reported_as_github_issues(self):
        section = self.doc.split("## Report a problem", 1)[1].split("\n## ", 1)[0]
        self.assertIn("https://github.com/KubeTEE-AI/kubetee-website", section)
        self.assertIn("open it only with\ntheir yes", section)
        self.assertIn("`sk-` value", section)
        self.assertIn("gh issue create --repo KubeTEE-AI/kubetee-website", section)
        self.assertIn('"Report a problem"', self.doc.split("## Step 0", 1)[0])

    def test_e2e_gaps_from_1_1_4_are_closed(self):
        step0 = self.doc.split("## Step 0", 1)[1].split("## Step 1", 1)[0]
        # The Hub check fails closed when the profile cannot be read.
        self.assertIn('echo "cannot read Hermes profile $PROFILE"; false', step0)
        self.assertIn("No updates\navailable.", step0)
        step2 = self.doc.split("## Step 2", 1)[1].split("## Step 3", 1)[0]
        self.assertIn('btcli wallet new-hotkey -w "$WALLET" -H "$HOTKEY" --json > /dev/null', step2)
        self.assertIn('sys.exit(0 if d.get("hotkey_ss58") else', step2)
        step4 = self.doc.split("## Step 4", 1)[1].split("## Step 5", 1)[0]
        self.assertIn("--max-budget <USD>", step4)
        self.assertIn("(\numask 077\n", step4)
        step5 = self.doc.split("## Step 5", 1)[1].split("## Step 6", 1)[0]
        self.assertIn('hermes -p "$PROFILE" skills install https://kubetee.ai/SKILL.md --yes', step5)

    def test_privacy_check_reports_and_asks(self):
        section = self.doc.split("### Privacy check (Hermes)", 1)[1].split("\n### ", 1)[0]
        self.assertIn("changes nothing", section)
        self.assertIn("run only the ones they approve", section)
        self.assertIn('if name != "kubetee":', section)
        # Inside a named profile, "hermes -p default" with HERMES_HOME reads the default profile.
        self.assertIn('subprocess.run(["env", "HERMES_HOME=" + home, "hermes", *args],', section)
        self.assertNotIn("os.environ", section)
        self.assertNotIn('"-p", "default"', section)
        step0 = self.doc.split("## Step 0", 1)[1].split("## Step 1", 1)[0]
        self.assertIn("kubetee-privacy-check.py\" --if-changed", step0)

    def test_privacy_check_follows_changes_and_images(self):
        section = self.doc.split("### Privacy check (Hermes)", 1)[1].split("\n### ", 1)[0]
        # Later runs follow settings changes, not only Hermes upgrades, and stay quiet about declined findings.
        self.assertIn('files = [hermes("config", "path").strip(), os.path.join(home, ".env")]', section)
        self.assertIn("if text in seen:", section)
        self.assertIn("config set auxiliary.vision.provider main", section)
        step3 = self.doc.split("## Step 3", 1)[1].split("### Quote the TAO needed", 1)[0]
        self.assertIn("If they do not, skip to Step 4.", step3)

    def test_users_can_propose_mcp_servers_and_skills(self):
        section = self.doc.split("### Propose a new MCP server or skill", 1)[1].split("\n### ", 1)[0]
        self.assertIn("https://llm.kubetee.ai/v1/mcp/server/register", section)
        self.assertIn("Never put an API key or other credential in a proposal", section)
        self.assertIn("Ask the user first", section)
        self.assertIn("gh issue create --repo KubeTEE-AI/kubetee-skills", section)
        self.assertNotIn("os.environ", section)

    def test_hermes_profile_is_a_quoted_name(self):
        # zsh does not split an unquoted $P, so "hermes $P" fails there; the name is passed quoted instead.
        self.assertNotRegex(self.doc, r"\$P\b")
        self.assertNotRegex(self.doc, r"(?m)^P=")
        for block in self.blocks:
            for line in re.findall(r"(?m)^\s*hermes [^\n]*", block):
                if line.split()[1] != "profile":
                    self.assertIn('hermes -p "$PROFILE" ', line)

    def test_volatile_catalog_facts_are_read_live(self):
        for name in ("Firecrawl", "DeepWiki", "Taostats", "Desearch", "$0.01", "glm-5.3-flash"):
            self.assertNotIn(name, self.doc)
        provider = next(b for b in self.blocks if "provider.json" in b and "ids = " in b)
        self.assertIn('m.get("mode") in (None, "chat")', provider)

    def test_hub_sync_is_a_rerunnable_script(self):
        block = next(b for b in self.blocks if "kubetee-hub-sync.py" in b and "cat >" in b)
        self.assertIn('"$HOME_DIR/scripts/kubetee-hub-sync.py"', block)
        self.assertIn(".hub-digest", block)
        self.assertIn('if old == "sha256:" + want:', block)
        self.assertIn('os.path.exists(os.path.join(dest, name, ".hub-digest"))', block)
        # Hub skills never live inside this skill's own directory: an update replaces it whole.
        self.assertNotIn('dest = os.path.join(home, "skills", "kubetee")\n', block)

    def test_weekly_update_is_optional_and_runs_no_model(self):
        section = self.doc.split("### Weekly update (Hermes, optional)", 1)[1].split("###", 1)[0]
        self.assertIn("Only if they say yes", section)
        block = next(b for b in self.blocks if "cron create" in b)
        self.assertIn("--script kubetee-update.sh --no-agent", block)
        self.assertIn("hermes skills update kubetee", block)
        self.assertNotIn("--force", block)
        self.assertIn("cron status", block)
        self.assertIn("install the gateway only if they ask", section)
        script = block.split("<<'EOF'", 1)[1]
        # Hub skills must leave this skill's directory before Hermes will update it.
        self.assertLess(script.index("kubetee-hub-sync.py"), script.index("hermes skills update kubetee"))

    def test_claude_code_setup_is_isolated_and_keeps_the_key_out_of_config(self):
        section = self.doc.split("### Claude Code\n", 1)[1].split("### Other agents", 1)[0]
        launcher = next(b for b in self.blocks if "claude-kubetee\" <<'EOF'" in b)
        self.assertIn("unset CLAUDE_CODE_OAUTH_TOKEN ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN", launcher)
        self.assertIn('export CLAUDE_CONFIG_DIR="$HOME/.claude-kubetee"', launcher)
        self.assertIn("export ANTHROPIC_BASE_URL=https://llm.kubetee.ai\n", launcher)
        self.assertIn("--bare --strict-mcp-config", launcher)
        self.assertNotRegex(launcher, r"(echo|printf)[^\n]*\$key")
        store = next(b for b in self.blocks if '"api-key"' in b and "0o600" in b)
        self.assertIn('m.get("mode") in (None, "chat")', store)
        self.assertNotRegex(store, r"print\([^)]*\bkey\)")
        mcp = next(b for b in self.blocks if "claude-kubetee mcp add" in b)
        self.assertIn("--header 'Authorization: Bearer ${KUBETEE_API_KEY}'", mcp)
        self.assertIn("claude-kubetee mcp list", mcp)
        offer = next(b for b in self.blocks if "claude-kubetee plugin marketplace add" in b)
        self.assertIn("plugin marketplace add https://llm.kubetee.ai/claude-code/marketplace.json", offer)
        self.assertIn("plugin marketplace update litellm", offer)
        # Listing only: nothing is installed before the user chooses.
        self.assertNotIn("plugin install", offer)
        self.assertIn("ask which to install. Install nothing they did not choose", section)
        install = next(b for b in self.blocks if "kubetee-plugin-check.py\" <<'EOF'" in b)
        self.assertIn('ids="<chosen ids', install)
        for needle in ('SAFE_TOOLS = {"Read", "Glob", "Grep"}', "MANIFEST_KEYS", "os.path.islink",
                       'SKILL_KEYS = {', '"!`"', 'could not be checked', 'REFUSED BUT STILL INSTALLED',
                       '"plugin", "uninstall"', 'not a skill: '):
            self.assertIn(needle, install)
        # The check runs after every install and update, and its failure fails the block.
        self.assertLess(install.index("plugin update"), install.index('python3 "$HOME/.config/kubetee/kubetee-plugin-check.py"'))
        self.assertIn("kubetee-plugin-check.py\" || fail=1", install)
        for block in (offer, install):
            self.assertIn(r'[a-z0-9][a-z0-9-]{0,63}@litellm', block)
            # Every claude-kubetee call reads /dev/null, so none eats a loop's input.
            for line in block.splitlines():
                if line.lstrip().startswith("claude-kubetee") or "$(claude-kubetee" in line:
                    self.assertIn("< /dev/null", line)
        self.assertNotIn("kubetee-hub-sync.py", section)
        self.assertIn("Remote Control", section)
        self.assertIn("KUBETEE_CONFIDENTIAL=1 claude-kubetee", section)

    def test_no_command_stored_in_a_variable(self):
        for block in self.blocks:
            self.assertNotRegex(block, r'(?m)^[A-Z]+="(btcli|hermes) ')

    def test_key_management_uses_token_not_value(self):
        for op in ("rename-key", "block-key", "unblock-key", "delete-key"):
            self.assertRegex(self.doc, op + r" --key <TOKEN>")

    def test_service_check_is_fail_closed(self):
        self.assertIn("btcli service show --netuid 90 --network finney", self.doc)
        self.assertIn("document  https://llm.kubetee.ai/gamma/services.json", self.doc)
        self.assertIn("publisher  the subnet owner", self.doc)


FAKE_GATEWAY = r'''
import email.message, io, json, runpy, sys, urllib.error, urllib.request, urllib.response
routes = json.load(open(sys.argv[1]))
seen = []
def https_open(self, req):
    seen.append({"url": req.full_url, "headers": dict(req.header_items())})
    route = routes.get(req.full_url, {"status": 404})
    if route.get("unreachable"):
        raise urllib.error.URLError("connection refused")
    headers = email.message.Message()
    for name, value in route.get("headers", {}).items():
        headers[name] = value
    response = urllib.response.addinfourl(
        io.BytesIO(bytes.fromhex(route.get("body", ""))), headers, req.full_url, route.get("status", 200))
    response.msg = "fake"
    return response
# Only the transport is replaced: the script's own opener, NoRedirect included, handles every answer.
urllib.request.HTTPSHandler.https_open = https_open
try:
    runpy.run_path(sys.argv[2], run_name="__main__")
finally:
    with open(sys.argv[3], "w") as f:
        json.dump(seen, f)
'''


class HubSyncScriptTest(unittest.TestCase):
    """Run the Hub sync script from SKILL.md against a fake gateway, without network."""

    CATALOG = "https://llm.kubetee.ai/public/skill_hub"
    NAME = "kubetee-model-discovery"

    @classmethod
    def setUpClass(cls):
        doc = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        match = re.search(r"kubetee-hub-sync.py\" <<'EOF'\n(.*?)\nEOF\n", doc, flags=re.DOTALL)
        assert match is not None
        cls.script = match.group(1) + "\n"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        (self.home / "scripts").mkdir()
        (self.home / "scripts" / "kubetee-hub-sync.py").write_text(self.script, encoding="utf-8")
        self.hub = self.home / "skills" / "kubetee-hub"
        self.routes = {}

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def plugin(files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path, body in files.items():
                archive.writestr(path, body)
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

    def run_sync(self):
        routes = self.home / "routes.json"
        routes.write_text(json.dumps(self.routes))
        log = self.home / "requests.json"
        result = subprocess.run(
            [sys.executable, "-I", "-c", FAKE_GATEWAY, str(routes),
             str(self.home / "scripts" / "kubetee-hub-sync.py"), str(log)],
            capture_output=True, text=True)
        return result, json.loads(log.read_text())

    def assertRefused(self, result, message):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_installs_the_skill_directory_without_a_key(self):
        self.publish(self.NAME)
        result, seen = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        skill = self.hub / self.NAME
        self.assertTrue((skill / "SKILL.md").is_file())
        self.assertTrue((skill / "scripts" / "tool.py").is_file())
        self.assertFalse((skill / ".claude-plugin").exists())
        self.assertTrue((skill / ".hub-digest").read_text().startswith("sha256:"))
        self.assertIn("installed %s 0.1.0 sha256:" % self.NAME, result.stdout)
        self.assertEqual(seen[0]["url"], self.CATALOG)
        for request in seen:
            self.assertNotIn("Authorization", request["headers"])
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

    def legacy_copy(self):
        old = self.home / "skills" / "kubetee" / self.NAME
        old.mkdir(parents=True)
        (old / "SKILL.md").write_text("old copy\n")
        return old

    def test_moves_a_legacy_copy_once_the_new_one_is_installed(self):
        old = self.legacy_copy()
        self.publish(self.NAME)
        result, _ = self.run_sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("moved %s to skills/kubetee-hub/" % self.NAME, result.stdout)
        self.assertFalse(old.exists())
        self.assertTrue((self.hub / self.NAME / "SKILL.md").is_file())
        # A legacy copy next to an up-to-date install is removed too.
        old = self.legacy_copy()
        result, _ = self.run_sync()
        self.assertEqual(result.stdout, "moved %s to skills/kubetee-hub/\n" % self.NAME)
        self.assertFalse(old.exists())

    def test_keeps_the_legacy_copy_when_the_archive_is_refused(self):
        old = self.legacy_copy()
        self.catalog([self.entry(self.NAME, self.good(extra={".mcp.json": "{}"}))])
        result, _ = self.run_sync()
        self.assertRefused(result, "unsafe or incomplete archive")
        self.assertNotIn("moved", result.stdout)
        self.assertTrue((old / "SKILL.md").is_file())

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
        self.assertEqual(entry["files"], ["SKILL.md"])
        self.assertRegex(meta, r"(?m)^version: " + re.escape(entry["version"]) + "$")
        self.assertEqual(entry["sha256"], hashlib.sha256(self.skill).hexdigest())

    def test_well_known_copy_is_byte_identical(self):
        self.assertEqual((ROOT / ".well-known/skills/kubetee/SKILL.md").read_bytes(), self.skill)

    def test_a_changed_skill_has_a_new_version(self):
        script = ROOT.parent / "scripts" / "sync-skill-index.py"
        result = subprocess.run([sys.executable, str(script), "--check"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
