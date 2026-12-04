"""Guard the public agent onboarding: llms.txt map + SKILL.md procedure."""

import re
import unittest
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

    def test_names_the_mcp_gateway_and_the_skills_hub(self):
        self.assertIn("https://llm.kubetee.ai/mcp", self.doc)
        self.assertIn("https://llm.kubetee.ai/skill-hub/skills", self.doc)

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
        self.assertIn("hermes $P mcp test kubetee", block)
        self.assertNotIn("--auth header", self.doc)

    def test_hermes_setup_always_includes_mcp_and_skills(self):
        self.assertIn("Do all four parts", self.doc)
        hermes = self.doc.split("### Hermes Agent", 1)[1].split("### Other agents", 1)[0]
        self.assertIn("### MCP tools (Hermes)", hermes)
        self.assertIn("### KubeTEE skills (Hermes)", hermes)
        self.assertNotRegex(hermes, r"hermes[^\n]*--force")

    def test_hub_skills_install_is_authenticated_and_digest_checked(self):
        block = next(b for b in self.blocks if "skill-hub/skills" in b and "python3" in b)
        self.assertIn('ENV_FILE="$(hermes $P config env-path)"', block)
        self.assertIn('"Authorization": "Bearer " + key', block)
        self.assertIn("KUBETEE_API_KEY=", block)
        self.assertIn('headers.get("ETag"', block)
        self.assertIn("hashlib.sha256", block)
        self.assertIn('"skills", "kubetee"', block)
        self.assertIn("redirect_request", block)
        self.assertNotRegex(block, r"print\([^)]*\bkey\b")
        self.assertNotIn("extractall", block)
        self.assertIn("hermes $P skills list", self.doc)

    def test_key_management_uses_token_not_value(self):
        for op in ("rename-key", "block-key", "unblock-key", "delete-key"):
            self.assertRegex(self.doc, op + r" --key <TOKEN>")

    def test_service_check_is_fail_closed(self):
        self.assertIn("btcli service show --netuid 90 --network finney", self.doc)
        self.assertIn("document  https://llm.kubetee.ai/gamma/services.json", self.doc)
        self.assertIn("publisher  the subnet owner", self.doc)


if __name__ == "__main__":
    unittest.main()
