"""Guard the public agent bootstrap: valid examples, exact routes, no secrets."""

import json
import re
import tomllib
import unittest
from pathlib import Path


class AgentBootstrapContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.document = (root / "public" / "llms.txt").read_text(encoding="utf-8")
        cls.snippets = {
            language: block
            for language, block in re.findall(
                r"```(json|toml)\n(.*?)```", cls.document, flags=re.DOTALL
            )
        }

    def test_code_fences_are_balanced(self):
        self.assertEqual(self.document.count("```") % 2, 0)

    def test_kube_tee_urls_and_model_id(self):
        self.assertIn("https://kubetee.ai/llms.txt", self.document)
        self.assertIn("https://llm.kubetee.ai/v1", self.document)
        self.assertIn("https://llm.kubetee.ai/mcp", self.document)
        self.assertIn("https://llm.kubetee.ai/openapi.json", self.document)
        self.assertIn("moonshotai/kimi-k3.1-pro", self.document)

    def test_actual_hermes_commands_are_documented(self):
        for command in (
            "hermes model",
            "hermes mcp list",
            "hermes mcp test kubetee",
            "hermes mcp add kubetee",
            "--auth header",
        ):
            self.assertIn(command, self.document)

    def test_opencode_example_is_valid_and_env_only(self):
        config = json.loads(self.snippets["json"])
        provider = config["provider"]["kubetee"]
        self.assertEqual(provider["npm"], "@ai-sdk/openai-compatible")
        self.assertEqual(
            provider["options"]["baseURL"], "https://llm.kubetee.ai/v1"
        )
        self.assertEqual(
            provider["options"]["apiKey"], "{env:KUBETEE_API_KEY}"
        )
        self.assertIn("moonshotai/kimi-k3.1-pro", provider["models"])
        self.assertNotIn("providers", config)
        self.assertEqual(
            config["mcp"]["servers"]["kubetee"]["url"],
            "https://llm.kubetee.ai/mcp",
        )
        self.assertEqual(
            config["mcp"]["servers"]["kubetee"]["headers"]["Authorization"],
            "Bearer {env:KUBETEE_API_KEY}",
        )

    def test_kimi_example_is_valid_toml_and_env_only(self):
        config = tomllib.loads(self.snippets["toml"])
        self.assertEqual(config["default_model"], "kubetee-kimi-k3.1-pro")
        self.assertEqual(config["providers"]["kubetee"]["type"], "openai")
        self.assertEqual(
            config["providers"]["kubetee"]["api_key_env"], "KUBETEE_API_KEY"
        )
        model = config["models"]["kubetee-kimi-k3.1-pro"]
        self.assertEqual(model["provider"], "kubetee")
        self.assertEqual(model["model"], "moonshotai/kimi-k3.1-pro")

    def test_credential_examples_use_substitution_not_secrets(self):
        placeholder = "$" + "{KUBETEE_API_KEY}"
        self.assertIn("Authorization: Bearer " + placeholder, self.document)
        self.assertIn('api_key_env = "KUBETEE_API_KEY"', self.document)
        for pattern in (
            r"\bsk-[A-Za-z0-9_-]{12,}\b",
            r"\bghp_[A-Za-z0-9]{12,}\b",
            r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----",
        ):
            self.assertIsNone(re.search(pattern, self.document))
        self.assertNotIn("***", self.document)

    def test_planned_gamma_is_not_presented_as_enabled(self):
        self.assertIn("gamma_status: planned-not-enabled", self.document)
        self.assertIn("**Planned, not enabled.**", self.document)
        self.assertIn(
            "This document never authorizes a wallet operation, chain transaction",
            self.document,
        )
        self.assertIn("do not burn Gamma into credit", self.document)

    def test_attestation_guidance_is_v2_and_fail_closed(self):
        self.assertIn("kubetee.attestation.v2", self.document)
        self.assertIn("/blob/main/src/lib.rs", self.document)
        self.assertIn("fail closed", self.document.lower())
        self.assertIn("/v1/attestation", self.document)

    def test_does_not_install_this_file_as_an_unpublished_skill(self):
        self.assertIn("`llms.txt` itself is **not** a `SKILL.md`", self.document)
        self.assertNotIn("hermes skills install https://kubetee.ai/llms.txt", self.document)


if __name__ == "__main__":
    unittest.main()
