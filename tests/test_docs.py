"""Guard the data behind https://kubetee.ai/docs: the page list, the routes and the examples.

These tests need no build. tests/test_docs_pages.py checks the built pages.
"""

import ast
import base64
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
RENDER = """
const root = process.argv[1] + '/src/data/';
const d = await import(root + 'docs.ts');
const e = await import(root + 'docs-examples.ts');
const p = await import(root + 'prices.ts');
const a = await import(root + 'agent-reference.ts');
console.log(JSON.stringify({ pages: d.docsPages, examples: e.examples, files: a.imageModels.map((m) => m.id),
  models: p.prices.map((m) => [m.id, m.status ?? '']) }));
"""
FILE = "<file>"


def load():
    """The page list, the examples and the models, as the site's own modules give them."""
    out = subprocess.run([NODE, "--input-type=module", "-e", RENDER, str(ROOT)],
                         capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise AssertionError(out.stderr[-1500:])
    data = json.loads(out.stdout)
    data["routes"] = json.loads((ROOT / "src/data/api-routes.json").read_text(encoding="utf-8"))
    return data


def curl_request(code):
    """(path, body) of the first request in a curl example; a form is read like a JSON body."""
    path = re.search(r"https://llm\.kubetee\.ai(/[^\s\"'?]*)", code).group(1)
    raw = re.search(r"-d '(.*?)'(?:\s|$)", code, re.S)
    if raw:
        return path, json.loads(raw.group(1))
    form = re.findall(r"-F \"?([a-z_]+)=([^\"\n]*?)\"?(?:\s\\)?(?:\n|$)", code)
    return path, {k: FILE if v.startswith("@") else v for k, v in form}


def python_request(code):
    """The body of the first client call that creates something, read from the source, not run."""
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and \
                node.func.attr in ("create", "generate", "edit", "post"):
            body = {}
            for kw in node.keywords:
                if kw.arg == "cast_to":  # an option of the client, not sent
                    continue
                value = FILE if kw.arg == "image" else ast.literal_eval(kw.value)
                body.update(value if kw.arg in ("extra_body", "body") else {kw.arg: value})
            return body
    raise AssertionError("no client call in:\n" + code)


@unittest.skipUnless(NODE, "node is not installed")
class DocsDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load()
        cls.pages = {p["slug"]: p for p in cls.data["pages"]}
        cls.examples = {e["id"]: e for e in cls.data["examples"]}

    def test_every_route_of_the_schema_has_one_page(self):
        for r in self.data["routes"]:
            name = "%s %s" % (r["method"], r["path"])
            owners = [p["slug"] for p in self.data["pages"] if name in p["routes"]]
            self.assertEqual(len(owners), 1, "%s is on %s" % (name, owners or "no page"))

    def test_no_page_names_a_route_the_schema_does_not_have(self):
        known = {"%s %s" % (r["method"], r["path"]) for r in self.data["routes"]}
        for p in self.data["pages"]:
            for name in p["routes"]:
                self.assertIn(name, known, p["slug"])

    def test_every_page_has_what_the_menu_and_the_front_page_show(self):
        self.assertEqual(len(self.pages), len(self.data["pages"]), "a slug is used twice")
        for p in self.data["pages"]:
            for field in ("title", "label", "group", "summary"):
                self.assertTrue(p[field].strip(), "%s has no %s" % (p["slug"], field))
        self.assertEqual(len({p["title"] for p in self.data["pages"]}), len(self.pages))

    def test_every_api_page_has_a_request_in_curl_and_in_python(self):
        for p in self.data["pages"]:
            if p["group"] == "APIs":
                langs = {e["lang"] for e in self.data["examples"] if e["page"] == p["slug"]}
                self.assertLessEqual({"bash", "python"}, langs, p["slug"])

    def test_curl_and_python_send_the_same_request(self):
        pairs = 0
        for name, e in self.examples.items():
            sends = " -d " in e["code"] or " -F " in e["code"]
            if name.endswith("-curl") and sends and name[:-5] + "-python" in self.examples:
                pairs += 1
                body = curl_request(e["code"])[1]
                self.assertEqual(body, python_request(self.examples[name[:-5] + "-python"]["code"]), name)
        self.assertGreaterEqual(pairs, 8)

    def test_a_request_has_the_fields_the_schema_asks_for(self):
        routes = {r["path"]: r for r in self.data["routes"] if r["method"] == "POST"}
        for name, e in self.examples.items():
            if name.endswith("-curl"):
                path, body = curl_request(e["code"])
                if path in routes:
                    self.assertLessEqual(set(routes[path]["required"]), set(body), name)

    def test_examples_use_only_models_that_answer(self):
        known = {m: status for m, status in self.data["models"]}
        known.update({m: "" for m in self.data["files"]})
        for name, e in self.examples.items():
            if name.startswith("error-"):  # shows a wrong name on purpose
                continue
            for model in re.findall(r"\"model\": \"([^\"]+)\"|model=\"([^\"]+)\"|-F model=(\S+)|\bmodel: \"([^\"]+)\"", e["code"]):
                model = next(filter(None, model))
                self.assertIn(model, known, name)
                self.assertEqual(known[model], "", "%s uses %s: %s" % (name, model, known.get(model)))

    def test_the_code_parses(self):
        for name, e in self.examples.items():
            if e["lang"] == "python":
                ast.parse(e["code"])
            elif e["lang"] == "bash":
                r = subprocess.run(["bash", "-n"], input=e["code"], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, "%s: %s" % (name, r.stderr))
            elif e["lang"] == "json":
                json.loads(e["code"])
            elif e["lang"] == "javascript":
                with tempfile.TemporaryDirectory() as d:
                    file = Path(d) / "example.mjs"
                    file.write_text(e["code"], encoding="utf-8")
                    r = subprocess.run([NODE, "--check", str(file)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, "%s: %s" % (name, r.stderr))

    def test_every_answer_is_filled_in(self):
        for name, e in self.examples.items():
            self.assertGreater(len(e["code"]), 5, name)

    def test_a_key_is_read_from_the_environment_and_never_written(self):
        for name, e in self.examples.items():
            self.assertNotRegex(e["code"], r"\bsk-[A-Za-z0-9_-]{6,}", name)
            if "Authorization: Bearer" in e["code"]:
                self.assertIn("$KUBETEE_API_KEY", e["code"], name)

    def test_a_client_that_buys_an_image_or_a_video_does_not_resend(self):
        # The OpenAI and Anthropic clients send a failed request again on their own: it can be charged twice.
        for name, e in self.examples.items():
            if e["page"] in ("images", "video") and "OpenAI(" in e["code"]:
                self.assertIn("max_retries=0", e["code"], name)

    def test_a_video_request_has_only_fields_the_provider_of_the_model_takes(self):
        # The gateway passes every field on, and the provider that runs the model decides. Its own published schema has
        # these six and allows no others. The schema of the gateway names more, for other video models.
        taken = {"model", "prompt", "seconds", "size", "seed", "image_reference"}
        for name, e in self.examples.items():
            if e["page"] == "video" and "/v1/videos \\" in e["code"]:
                self.assertLessEqual(set(curl_request(e["code"])[1]), taken, name)
            if e["page"] == "video" and "videos.create" in e["code"]:
                self.assertLessEqual(set(python_request(e["code"])), taken, name)
        body = re.search(r'client\.post\("/videos".*?body=\{(.*?)\n\}\)', self.examples["video-pictures"]["code"], re.S).group(1)
        self.assertEqual(set(re.findall(r'^    "(\w+)":', body, re.M)), taken - {"seed"})

    def test_a_video_is_downloaded_by_a_step_of_its_own_that_fails_on_an_error(self):
        for name, e in self.examples.items():
            if e["lang"] == "bash" and "/content" in e["code"]:
                self.assertIn("--fail", e["code"], name)
                self.assertEqual(e["code"].count("curl "), 1, name)

    def test_the_key_is_loaded_from_a_file_and_not_shown(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "key").write_text("not-a-real-key")
            code = re.sub(r"KEY_FILE=.*", 'KEY_FILE="%s/key"' % d, self.examples["key-env"]["code"], count=1)
            for shell in filter(shutil.which, ("bash", "zsh")):
                r = subprocess.run([shell, "-c", code + '\nprintenv KUBETEE_API_KEY | wc -c'],
                                   capture_output=True, text=True, timeout=20)
                self.assertEqual((r.stdout.strip(), r.stderr), ("15", ""), shell)

    def test_the_verifier_is_the_revision_the_onboarding_skill_pins(self):
        skill = (ROOT / "public/SKILL.md").read_text(encoding="utf-8")
        pinned = re.search(r"VERIFIER_REV=([0-9a-f]{40})", skill).group(1)
        build = self.examples["verify-build"]["code"]
        self.assertIn("--rev " + pinned, build)
        self.assertIn("--locked", build)

    def test_the_encryption_library_is_copied_from_one_fixed_commit(self):
        self.assertRegex(self.examples["e2ee-install"]["code"], r"checkout --quiet [0-9a-f]{40}\n")

    def test_the_evidence_check_never_uses_old_files(self):
        fetch = self.examples["verify-fetch"]["code"]
        run = self.examples["verify-run"]["code"]
        for name in re.findall(r"(\S+\.(?:json|der))", run):
            self.assertIn('"%s"' % name, fetch)
        self.assertLess(fetch.index("missing_ok=True"), fetch.index("urlopen"))
        # The verifier skips a reference it cannot read and still says VERDICT PASS.
        self.assertIn("json.loads(reference)", fetch)
        self.assertLess(fetch.rindex("assert "), fetch.index("write_bytes"))

    def test_a_program_that_checks_first_sends_nothing_before_the_verifier_passes(self):
        code = self.examples["attested-request"]["code"]
        steps = [code.index(s) for s in ('"GET", "/v1/attestation', '["nonce"] == nonce', "getpeercert", "auto_open = 0",
                                         "json.loads(reference)", "subprocess.run(", "returncode == 0", '"POST"', ".verify(",
                                         "response_digest", "print(")]
        self.assertEqual(steps, sorted(steps))
        self.assertEqual(code.count("HTTPSConnection("), 1)  # evidence and request use one connection
        self.assertNotIn("assert ", code)  # python -O would skip it

    def test_the_provider_lines_accept_only_evidence_the_gateway_signed_and_could_verify(self):
        program = self.examples["attested-request"]["code"]
        lines = self.examples["provider-read"]["code"]
        self.assertIn("# 5. ", program)
        self.assertTrue(lines.startswith("# 6. "))
        envelope = json.dumps({"schema": "kubetee.provider-evidence.v1", "kind": "chutes-e2ee/1", "provider": "chutes",
                               "exchanges": [{"instance_id": "made-up", "outcome": "admitted"}]}).encode()
        coded = base64.urlsafe_b64encode(envelope).decode().rstrip("=")
        good = {"X-KubeTEE-Backend-Attested": "provider-evidence (provider: chutes; made up)", "X-KubeTEE-Backend-Evidence": coded}
        must = program[program.index("def must("):program.index("# 1. ")]
        for change, digest, stop in (
                ({}, hashlib.sha256(envelope).hexdigest(), None),
                ({}, hashlib.sha256(b"other").hexdigest(), "not the evidence the gateway signed"),
                ({"X-KubeTEE-Backend-Evidence": None}, "", "no evidence from the provider"),
                ({"X-KubeTEE-Backend-Attested": "not available (provider: chutes; instance not admitted: made_up)"},
                 hashlib.sha256(envelope).hexdigest(), "could not verify it")):
            start = ("import base64, hashlib, json\nclass answer:\n    getheader = staticmethod(%r.get)\n"
                     "signed = %r\n%s\n" % ({**good, **change}, {"backend_evidence_digest": digest}, must))
            r = subprocess.run([sys.executable, "-c", start + lines], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 1 if stop else 0, r.stderr)
            self.assertIn(stop or "", r.stderr)
            self.assertEqual("made-up admitted" in r.stdout, not stop)

    def test_the_provider_check_uses_nothing_from_a_list_that_is_not_signed(self):
        # The script hands the reader's key to an image that the list names. The verifier, curl and docker are stand-ins.
        code = self.examples["provider-check"]["code"]
        self.assertTrue(code.startswith("set -euo pipefail\n"))
        self.assertNotIn("KUBETEE_API_KEY=", code)
        self.assertNotIn("tee-measurements.json", code)  # no second download of the list
        image = "ghcr.io/kubetee-ai/litellm-database:1.0.0-made.up@sha256:" + "a" * 64
        commit = "b" * 40
        signed = "PASS reference-signature ed25519"
        listed = "PASS reference-measurement signed release entry " + image
        runs = (
            ("good", image, commit, (signed, listed), 0, 0, None),
            ("verifier fails", image, commit, (signed, listed), 1, 0, "STOP: PASS reference-signature"),
            ("not signed", image, commit, ("FAIL reference-signature: made up", listed), 0, 0, "STOP: the signature of the list"),
            ("not authenticated", image, commit, (signed, listed.replace(" signed ", " unauthenticated reference ")), 0, 0,
             "STOP: the gateway runs no release"),
            ("other image", "ghcr.io/other/litellm-database:1@sha256:" + "a" * 64, commit, (signed, listed), 0, 0, "STOP: image: "),
            ("image without digest", image.split("@")[0], commit, (signed, listed), 0, 0, "STOP: image: "),
            ("second line in the image", image + "\n--privileged", commit, (signed, listed), 0, 0, "STOP: image: "),
            ("branch instead of commit", image, "main", (signed, listed), 0, 0, "STOP: commit: main"),
            ("no program", image, commit, (signed, listed), 0, 22, ""))
        for name, image_ref, source_commit, lines, verifier_exit, curl_exit, stop in runs:
            for shell in sorted({shutil.which("bash"), "/bin/bash"}):
                with self.subTest(name, shell=shell), tempfile.TemporaryDirectory() as made:
                    folder = Path(made)
                    (folder / "verifier/bin").mkdir(parents=True)
                    (folder / "stand-ins").mkdir()
                    old = folder / "provider-check.old"
                    old.mkdir()
                    (old / "check_provider_evidence.py").write_text("old")
                    (folder / "reference.json").write_text(json.dumps(
                        {"provenance": {"image_ref": image_ref, "source_commit": source_commit}}))
                    stand_ins = {
                        "verifier/bin/kubetee-attestation-verifier":
                            "printf '%%s\\n' %s\nexit %d" % (" ".join(map(shlex.quote, lines)), verifier_exit),
                        "stand-ins/curl": 'echo "curl $*" >> calls\n[ %d = 0 ] || exit %d\necho new > "$3"' % (curl_exit, curl_exit),
                        "stand-ins/docker": 'echo "docker $*" >> calls'}
                    for path, body in stand_ins.items():
                        (folder / path).write_text("#!/bin/sh\n" + body + "\n")
                        (folder / path).chmod(0o755)
                    r = subprocess.run([shell, "-c", code], cwd=folder, capture_output=True, text=True, timeout=30,
                                       env={**os.environ, "PATH": "%s:%s" % (folder / "stand-ins", os.environ["PATH"])})
                    calls = (folder / "calls").read_text().splitlines() if (folder / "calls").exists() else []
                    if stop is None:
                        self.assertEqual(r.returncode, 0, r.stderr)
                        self.assertEqual([c.split()[0] for c in calls], ["curl", "docker"])
                        self.assertIn("/litellm/%s/" % commit, calls[0])
                        self.assertIn(" %s /check/check_provider_evidence.py " % image, calls[1])
                        self.assertNotIn("provider-check.old", calls[1])
                    else:
                        self.assertNotEqual(r.returncode, 0)
                        self.assertIn(stop, r.stderr)
                        self.assertEqual([c.split()[0] for c in calls], ["curl"] if curl_exit else [])

    def test_the_configuration_check_accepts_the_published_files_and_refuses_changed_ones(self):
        folder = next(d for d in sorted((ROOT / "public/.well-known/tee-gateway-configs").iterdir()) if d.is_dir())
        good = {f: (folder / f).read_bytes() for f in ("initdata.toml", "config.yaml")}
        fake = ("import io, os, urllib.request\n"
                "def urlopen(url, timeout=None):\n"
                "    folder, name = url.split('/tee-gateway-configs/')[1].split('/')\n"
                "    assert folder == os.environ['FOLDER']\n"
                "    return io.BytesIO(open(os.path.join('served', name), 'rb').read())\n"
                "urllib.request.urlopen = urlopen\n")
        for changed in (None, "initdata.toml", "config.yaml"):
            with tempfile.TemporaryDirectory() as d:
                report = {"host_data": list(bytes.fromhex(folder.name))}
                (Path(d) / "evidence.json").write_text(json.dumps({"evidence": {"snp": {"attestation_report": report}}}))
                (Path(d) / "served").mkdir()
                for name, content in good.items():
                    (Path(d) / "served" / name).write_bytes(content + (b"\n# changed" if name == changed else b""))
                r = subprocess.run([sys.executable, "-c", fake + self.examples["config-check"]["code"]], cwd=d,
                                   env={**os.environ, "FOLDER": folder.name}, capture_output=True, text=True, timeout=30)
                self.assertEqual(r.returncode, 1 if changed else 0, r.stderr)
                self.assertEqual("STOP" in r.stderr, bool(changed), r.stderr)
                self.assertEqual((Path(d) / "config.yaml").exists(), not changed)


if __name__ == "__main__":
    unittest.main()
