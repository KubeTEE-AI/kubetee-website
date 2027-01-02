"""Check the built documentation pages: complete, linked, copyable, and saying only what is true.

Needs `pnpm build`. The build job of tests.yml sets DOCS_DIST, which turns a missing build into a failure.
"""

import html
import json
import os
import re
import subprocess
import unittest
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urldefrag, urljoin

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_docs import NODE, ROOT, load  # noqa: E402

DIST = Path(os.environ.get("DOCS_DIST") or ROOT / "dist").resolve()
SITE = "https://kubetee.ai"
CLIP = r"(\d+) seconds \$(\d+\.\d+)"
FACTS = """
const root = process.argv[1] + '/src/data/';
const s = await import(root + 'services.ts');
const p = await import(root + 'prices.ts');
const a = await import(root + 'agent-reference.ts');
console.log(JSON.stringify({
  prices: p.prices.map((m) => ({ id: m.id, name: m.name, status: m.status ?? '', use: m.use, unit: m.unit,
    figures: m.oursText ? [m.oursText] : m.ours.map(p.usd) })),
  images: a.imageModels.map((m) => m.id),
  cached: Object.entries(p.cachedInput).map(([id, n]) => [id, p.usd(n)]),
  tools: s.mcpServices.map((t) => [t.name, t.does, t.confidentiality]),
  skills: s.skills.map((k) => [k.name, k.does]),
  auto: s.models.find((m) => m.kind === 'Auto routing').versus }));
"""


class Page(HTMLParser):
    """The parts of a page the tests look at: text, links, ids, code blocks, copy buttons, headings."""

    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.links, self.ids, self.code, self.headings, self.current = [], [], [], [], []
        self.copies, self.text, self.scopes = 0, "", {"menu": [], "header": [], "footer": []}
        self._skip, self._pre, self._head, self._stack = 0, False, None, []
        self.feed(source)
        self.flat = " ".join(self.text.split())

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.append(a["id"])
        if tag in ("script", "style"):
            self._skip += 1
        if tag == "pre":
            self._pre = True
            self.code.append("")
        if tag in ("h1", "h2", "h3"):
            self._head = [tag, a.get("id"), ""]
        if tag in ("nav", "header", "footer", "details"):
            self._stack.append((tag, "data-docs-menu" in a))
        if "data-copy" in a:
            self.copies += 1
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
            if a.get("aria-current") == "page":
                self.current.append(a["href"])
            for name, menu in self._stack:
                if menu:
                    self.scopes["menu"].append(a["href"])
                elif name in self.scopes:
                    self.scopes[name].append(a["href"])

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip -= 1
        if tag == "pre":
            self._pre = False
        if self._head and tag == self._head[0]:
            self.headings.append(tuple(self._head))
            self._head = None
        if self._stack and tag == self._stack[-1][0]:
            self._stack.pop()
        if tag in ("p", "li", "td", "th", "div", "h1", "h2", "h3", "dt", "dd", "section"):
            self.text += " "

    def handle_data(self, data):
        if self._skip:
            return
        self.text += data
        if self._pre:
            self.code[-1] += data
        if self._head:
            self._head[2] += data


def file_of(path):
    """The built file a site path is served from, as GitHub Pages does."""
    p = DIST / unquote(path).lstrip("/")
    for candidate in (p, p / "index.html", p.with_name(p.name + ".html")):
        if candidate.is_file():
            return candidate
    return None


@unittest.skipUnless(NODE, "node is not installed")
@unittest.skipUnless(os.environ.get("DOCS_DIST") or (DIST / "index.html").is_file(), "the site is not built")
class DocsPagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load()
        out = subprocess.run([NODE, "--input-type=module", "-e", FACTS, str(ROOT)],
                             capture_output=True, text=True, timeout=60)
        if out.returncode:
            raise AssertionError(out.stderr[-1500:])
        cls.facts = json.loads(out.stdout)
        cls.urls = {p["slug"]: "/docs/" + p["slug"] if p["slug"] else "/docs" for p in cls.data["pages"]}
        cls.pages = {}
        for slug, url in cls.urls.items():
            built = file_of(url)
            if built is None:
                raise AssertionError("%s is not built" % url)
            cls.pages[slug] = Page(built.read_text(encoding="utf-8"))
        cls.site = {f: Page(f.read_text(encoding="utf-8")) for f in DIST.rglob("*.html")}

    # Finding things

    def test_the_front_page_reaches_every_page_in_one_click(self):
        for slug, url in self.urls.items():
            if slug:
                self.assertIn(url, self.pages[""].links)

    def test_every_page_has_the_whole_menu_and_marks_where_you_are(self):
        for slug, page in self.pages.items():
            for url in self.urls.values():
                self.assertIn(url, page.scopes["menu"], "%s misses %s" % (slug, url))
            self.assertIn(self.urls[slug], page.current, slug)

    def test_every_page_has_one_title_of_its_own(self):
        titles = []
        for p in self.data["pages"]:
            h1 = [h[2].strip() for h in self.pages[p["slug"]].headings if h[0] == "h1"]
            self.assertEqual(h1, [p["title"]])
            titles += h1
        self.assertEqual(len(set(titles)), len(titles))

    def test_the_site_links_the_documentation_from_its_header_and_footer(self):
        for f, page in self.site.items():
            if f in (DIST / "start" / "index.html", DIST / "stake" / "index.html"):
                continue  # no menu: a click must not leave a payment
            for scope in ("header", "footer"):
                self.assertIn("/docs", page.scopes[scope], "%s: %s" % (f.relative_to(DIST), scope))

    def test_the_sitemap_lists_every_page(self):
        sitemap = "".join(f.read_text() for f in DIST.glob("sitemap-*.xml"))
        for url in self.urls.values():
            self.assertRegex(sitemap, r"<loc>%s%s/?</loc>" % (re.escape(SITE), re.escape(url)))

    # Links and code

    def test_every_internal_link_and_anchor_works(self):
        broken = []
        for f, page in self.site.items():
            here = "/" + str(f.relative_to(DIST).parent).replace(".", "", 1)
            for href in page.links:
                full, anchor = urldefrag(urljoin(SITE + here.rstrip("/") + "/", href) if not href.startswith("#")
                                         else SITE + here.rstrip("/") + href)
                if not full.startswith(SITE):
                    continue
                target = file_of(full[len(SITE):] or "/")
                if target is None:
                    broken.append("%s -> %s" % (here, href))
                elif anchor and target.suffix == ".html" and anchor not in self.site[target].ids:
                    broken.append("%s -> %s (no such anchor)" % (here, href))
        self.assertEqual(broken, [])

    def test_every_section_can_be_linked(self):
        for slug, page in self.pages.items():
            self.assertEqual(len(page.ids), len(set(page.ids)), "%s repeats an id" % slug)
            for tag, anchor, text in page.headings:
                if tag == "h2":
                    self.assertTrue(anchor, "%s: '%s' has no id" % (slug, text))
                    self.assertIn("#" + anchor, page.links, "%s: '%s' has no link" % (slug, text))

    def test_every_code_block_can_be_copied(self):
        for slug, page in self.pages.items():
            self.assertGreaterEqual(page.copies, len(page.code), slug)

    def test_a_page_shows_the_examples_that_were_run(self):
        for e in self.data["examples"]:
            shown = [c.strip() for c in self.pages[e["page"]].code]
            self.assertIn(e["code"].strip(), shown, e["id"])
        listed = {e["code"].strip() for e in self.data["examples"]}
        for slug, page in self.pages.items():
            for code in page.code:
                self.assertIn(code.strip(), listed, "%s shows code that is not in docs-examples.ts" % slug)

    # Complete against the data

    def test_every_route_of_the_schema_is_shown_on_its_page_and_on_the_front_page(self):
        for r in self.data["routes"]:
            name = "%s %s" % (r["method"], r["path"])
            owner = next(p["slug"] for p in self.data["pages"] if name in p["routes"])
            self.assertIn(r["path"], self.pages[owner].flat, owner)
            self.assertIn(name, self.pages[""].flat)

    def test_every_model_is_listed_with_its_price_and_its_place(self):
        flat = self.pages["models"].flat
        rows = re.split(r"(?<![\w-])(?=[a-z0-9-]+/[a-z0-9][A-Za-z0-9.-]+ )", flat)
        for m in self.facts["prices"]:
            row = next((r for r in rows if r.startswith(m["id"] + " ")), None)
            self.assertIsNotNone(row, m["id"])
            for part in [m["use"], m["status"], *m["figures"]]:
                self.assertIn(part, row)
            self.assertEqual("Not in a TEE" in row, not m["id"].endswith("-tee"), row[:300])
        for model in self.facts["images"]:
            self.assertIn(model, flat)
        self.assertIn(" ".join(self.facts["auto"].split()), flat)

    def test_every_tool_service_says_who_sees_a_call_and_every_skill_is_listed(self):
        for part in [x for t in self.facts["tools"] for x in t]:
            self.assertIn(part, self.pages["tools"].flat)
        for part in [x for s in self.facts["skills"] for x in s]:
            self.assertIn(part, self.pages["skills"].flat)

    def test_every_price_comes_from_the_price_data(self):
        known = {f for m in self.facts["prices"] for f in m["figures"]} | {f for _, f in self.facts["cached"]}
        for slug, page in self.pages.items():
            # The video guide also shows what whole clips cost: the next test checks those sums.
            flat = re.sub(CLIP, " ", page.flat) if slug == "video" else page.flat
            for figure in re.findall(r"\$\d[\d.,]*\d", flat):
                self.assertIn(figure, known, slug)

    def test_the_cost_of_a_clip_is_its_length_times_the_price(self):
        price = next(m["figures"][0] for m in self.facts["prices"] if m["unit"] == "per second of video")
        clips = re.findall(CLIP, self.pages["video"].flat)
        self.assertGreaterEqual(len(clips), 3)
        for seconds, cost in clips:
            self.assertEqual(Decimal(cost), int(seconds) * Decimal(price.lstrip("$")), seconds)

    # True, and only what is live

    def test_a_customer_reads_what_a_check_proves_and_what_it_does_not(self):
        flat = self.pages["evidence"].flat
        self.assertLess(flat.index("What a check proves"), flat.rindex("Run the check"))
        for needle in ("does not prove which model answered", "The check covers one connection", "We publish the measurements",
                       "runs in a TEE", "has withdrawn", "your own random number"):
            self.assertIn(needle, flat)
        self.assertIn("/docs/evidence-reference", self.pages["evidence"].links)

    def test_each_line_a_customer_reads_is_a_line_the_verifier_prints(self):
        # The lines of a good run of the pinned verifier on the production gateway, 28 December 2026.
        printed = {"protocol-label", "amd-chain", "amd-signing-key", "amd-revocation", "trustee-ear", "request-binding", "deployment-config", "reference-signature",
                   "reference-anti-rollback", "reference-measurement", "snp-machine-identity", "snp-guest-policy", "snp-vmpl",
                   "snp-tcb-minimum", "key-possession", "tls-key-custody"}
        source = file_of("/docs/evidence").read_text(encoding="utf-8")
        named = set(re.findall(r'<th scope="row"[^>]*><code[^>]*>([a-z-]+)</code>', source))
        self.assertGreaterEqual(len(named), 8)
        self.assertLessEqual(named, printed)

    def test_the_reference_says_what_the_usage_records_keep(self):
        kept = self.pages["evidence-reference"].flat.split("The usage records do keep", 1)
        self.assertEqual(len(kept), 2)
        for word in ("model", "cost", "User-Agent", "user", "session", "tools"):
            self.assertIn(word, kept[1][:260])

    def test_the_reference_says_what_the_pinned_verifier_covers(self):
        # Tried with the pinned verifier on production evidence, 28 December 2026: a changed start-up file fails, also when
        # the digest beside it is changed to fit; the headers pass in both forms with exit code 3.
        flat = self.pages["evidence-reference"].flat
        self.assertIn("A pass also covers the text of initdata_toml", flat)
        self.assertIn("PASS deployment-config", flat)
        self.assertIn("verify-headers of the verifier checks both forms", flat)
        self.assertIn("ends with exit code 3", flat)
        self.assertNotIn("neither form", flat)
        self.assertIn("FAIL amd-revocation: no AMD CRL", self.pages["evidence"].flat)

    def test_the_reference_says_what_is_signed_and_what_is_not(self):
        flat = self.pages["evidence-reference"].flat
        for needle in ("X-KubeTEE-Nonce", "64 hex", "once a minute", "X-KubeTEE-Proof: 1", "X-KubeTEE-Proof-Mode",
                       "response-bound", "request-bound", "X-KubeTEE-Proof-Error",
                       "not tool calls or reasoning", "only a tool call", "GET /v1/attestation", "not evidence",
                       "phase6_key_attestation", "--min-reference-version", "Retry-After", "422", "502"):
            self.assertIn(needle, flat)
        self.assertIn("https://github.com/KubeTEE-AI/kubetee-subnet/blob/main/docs/ATTESTATION-SPEC-v2.md",
                      self.pages["evidence-reference"].links)

    def test_the_reference_names_only_headers_the_gateway_sends(self):
        # Read from production answers on 27 and 28 December 2026. X-KubeTEE-Attestation-Error and the stream code are in its source.
        sent = {"X-KubeTEE-" + h for h in (
            "Provider", "Nonce", "Attestation-Tee", "Runtime-Class", "Report-Data-Input", "Attestation-Report-Data",
            "Attestation-SNP", "Attestation-SNP-Encoding", "Evidence-Format", "Attestation-SNP-Report",
            "Attestation-SNP-Certs", "Attestation-SNP-Cert-1", "Binding-Version", "Binding-Statement", "Binding-Keyset-Digest",
            "Key-Possession-Input", "Key-Possession-Alg", "Key-Possession-Signature", "Backend", "Proof", "Proof-Spec",
            "Proof-Mode", "Proof-Response-Input", "Proof-Response-Digest", "Proof-Anchor-Kind", "Proof-Anchor-Value",
            "Proof-Keyset-Digest", "Proof-Issued-At", "Proof-Statement", "Proof-Signature", "Proof-Signature-Alg",
            "Proof-Error", "Attestation-Error", "RateLimit-Alternative", "Backend-Endpoint", "Backend-Attested",
            # Read on 29 December 2026. Stream-Evidence is in its source.
            "Backend-Evidence", "Backend-Evidence-Digest", "Backend-Evidence-Schema", "Backend-Evidence-Subject",
            "Backend-Evidence-Tee", "Backend-Evidence-Source", "Stream-Evidence")}
        for slug in ("evidence", "evidence-reference"):
            named = {h.rstrip("-") for h in re.findall(r"X-KubeTEE-[A-Za-z0-9-]+(?!\w)", self.pages[slug].flat)}
            self.assertLessEqual({h.lower() for h in named} - {"x-kubetee-proof"}, {h.lower() for h in sent}, slug)

    def test_the_reference_says_how_to_check_a_provider_and_what_that_does_not_prove(self):
        flat = self.pages["evidence-reference"].flat
        for needle in ("X-KubeTEE-Backend-Evidence", "backend_evidence_digest", "X-KubeTEE-Stream-Evidence: 1", "kubetee_evidence",
                       "/v1/aci/attestation?nonce=", "/v1/aci/sessions/", "api.chutes.ai/chutes/", "asserted:hardware_proven",
                       "admitted_platform_only", "--upstream-scope model_instance", "the signed word of the gateway",
                       "This checks only the answer to that one request.", "It stops unless our signature on the list of releases is good",
                       "Nothing in the evidence measures the weights", "That nobody can log your request", "on to a third provider",
                       "The receipt then covers only their gateway", "instance not admitted", "when an answer has no evidence",
                       "the request has been sent by then"):
            self.assertIn(needle, flat)
        self.assertIn("/docs/evidence-reference#provider-evidence", self.pages["evidence"].links)
        self.assertIn("/docs/evidence-reference#provider-evidence", self.pages["models"].links)

    def test_the_sentences_for_users_are_the_approved_ones_and_each_has_its_condition(self):
        # Approved word for word on 29 December 2026. A change here needs a new approval.
        flat = self.pages["evidence-reference"].flat.split("Use a sentence only for an answer", 1)
        self.assertEqual(len(flat), 2)
        text = flat[1]
        self.assertIn("your own server has done these checks, and only if every one passed", text[:200])
        self.assertIn("KubeTEE has not done the checks for you", text[:400])
        allowed = (
            ("Phala or RedPill, points 1 to 4 passed:",
             "Your request was processed by KubeTEE's gateway inside an AMD SEV-SNP TEE, sent to an inference gateway inside an Intel "
             "TDX TEE, and forwarded to a provider that the attested inference gateway verified. The model weights are not part of "
             "what the hardware measures."),
            ("Chutes, points 1 to 3 passed and every server in the evidence was admitted:",
             "Your request was processed by KubeTEE's gateway inside an AMD SEV-SNP TEE and sent encrypted to a model server inside "
             "an Intel TDX TEE at Chutes, whose hardware evidence and published measurements we verified. Chutes' own API layer "
             "could not read it."),
            ("Any other answer, when the gateway passed its check on the same connection:",
             "Your request was processed by KubeTEE's gateway inside a TEE."))
        for condition, sentence in allowed:
            self.assertIn('%s "%s"' % (condition, sentence), text)
        self.assertEqual(text.count('"Your request was'), len(allowed))
        self.assertIn("This says less than the sentence for Chutes, and you should say so", text)

    def test_no_history_and_no_internal_name_on_the_evidence_pages(self):
        for slug in ("evidence", "evidence-reference"):
            for old in (r"nim-terminator", r"X-KubeTEE-Backend-(?:Epoch|GPU|Mrconfigid)", r"X-KubeTEE-(?:TLS|Breaker)",
                        r"(?i)watermark", r"\bKBS\b|Trustee|\bEAR\b", r"\b1\.1\d\d\.\d", r"(?i)\bPR #|pull request",
                        r"(?i)\bplanned\b|not live|coming soon", r"\b20\d\d-\d\d-\d\d\b(?!T)", r"tee-measurements-registry"):
                self.assertNotRegex(self.pages[slug].flat, old, slug)

    def test_the_evidence_page_names_both_lines_a_good_check_has(self):
        # An unreadable reference file is skipped, and the verifier then still says VERDICT PASS.
        text = self.pages["evidence"].flat.split("You must see both", 1)
        self.assertEqual(len(text), 2, "the page does not say which lines must be there")
        for line in ("VERDICT PASS", "PASS reference-measurement", "FAIL"):
            self.assertIn(line, text[1][:260])
        answer = next(e["code"] for e in self.data["examples"] if e["id"] == "verify-answer")
        self.assertTrue(answer.splitlines()[-1].startswith("keyset_digest "), "a real run ends with this line")

    def test_the_video_page_names_no_field_the_model_does_not_take(self):
        for field in ("aspect_ratio", "input_reference", "video_reference", "audio_reference", "extra_params"):
            self.assertNotIn(field, self.pages["video"].flat)

    def test_the_video_guide_says_what_a_buyer_must_know_before_the_first_job(self):
        flat = self.pages["video"].flat
        for needle in ("Not in a TEE", "cannot be listed", "cannot be cancelled", "expires_at", "one hour",
                       "when the job is accepted", "can still be charged", "you may pay for two videos",
                       "X-KubeTEE-Proof-Error"):
            self.assertIn(needle, flat)
        self.assertIn("/docs/evidence", self.pages["video"].links)
        self.assertIn("/docs/errors", self.pages["video"].links)

    def test_the_video_guide_lists_the_sizes_that_a_clip_was_made_with(self):
        # Each one was asked for and measured in the file on 27 December 2026.
        sizes = {"1344x768", "1536x672", "1024x768", "768x768", "768x1024", "768x1344"}
        self.assertEqual(set(re.findall(r"\b\d{3,4}x\d{3,4}\b", self.pages["video"].flat)), sizes)

    def test_the_video_guide_says_how_to_send_a_first_and_a_last_picture(self):
        flat = self.pages["video"].flat
        for needle in ("image_reference", "first_frame", "last_frame", "PNG, JPEG or WebP", "2 MB", "750 KB",
                       "A last picture without a first one is refused", "go to the outside service too"):
            self.assertIn(needle, flat)
        code = next(e["code"] for e in self.data["examples"] if e["id"] == "video-pictures")
        # As form fields the pictures may be 1 MB of text in total, so the example sends JSON.
        self.assertIn('client.post("/videos"', code)
        self.assertIn('"image_reference": json.dumps(', code)
        self.assertIn("max_retries=0", code)

    def test_the_video_guide_claims_nothing_of_the_server_we_no_longer_run(self):
        flat = self.pages["video"].flat
        for old in (r"minimax-h3-tee", r"0\.056", r"(?i)\b2K\b", r"2560", r"long.video", r"(?i)encrypted memory",
                    r"(?i)frame grid|24 fps", r"(?i)X-KubeTEE-Backend"):
            self.assertNotRegex(flat, old)

    def test_the_two_decision_routes_keep_their_own_type_names(self):
        flat = self.pages["decisions"].flat
        for needle in ("predicate", "choices", "levels", "noul", "criteria", "/v1/systemone"):
            self.assertIn(needle, flat)

    def test_the_errors_page_separates_the_two_kinds_of_402(self):
        flat = self.pages["errors"].flat
        for needle in ("budget_exceeded", "insufficient_balance", "charged twice", "400", "401", "403", "429"):
            self.assertIn(needle, flat)

    def test_the_keys_page_says_what_needs_the_hotkey(self):
        flat = self.pages["keys"].flat
        self.assertIn("signature_required", flat)
        self.assertRegex(flat, r"1 gamma (?:is|=) 1 US dollar")
        for needle in ("TAO", "cannot be undone", "recovery phrase"):
            self.assertIn(needle, flat)

    def test_a_tool_call_leaves_the_tee_and_its_answer_is_not_trusted(self):
        flat = self.pages["tools"].flat
        self.assertIn("leaves the TEE", flat)
        self.assertIn("untrusted", flat)

    def test_the_tools_page_says_what_the_check_before_a_call_does_and_what_it_cannot_do(self):
        check = self.pages["tools"].flat.split("The check can be wrong.", 1)
        self.assertEqual(len(check), 2)
        for kind in ("secret:", "personal:", "business:"):
            self.assertIn(kind, check[0])
        for needle in ("It can miss private content", "what a tool returns", "keep private content out of tool calls"):
            self.assertIn(needle, check[1][:400])
        answer = next(e["code"] for e in self.data["examples"] if e["id"] == "tools-stopped")
        said = json.loads(answer)["result"]["content"][0]["text"]
        self.assertTrue(said.startswith("Error: MCP tool call stopped"))
        self.assertIn("MCP tool call stopped", self.pages["errors"].flat)
        self.assertIn("/docs/tools#check", self.pages["errors"].links)

    def test_the_key_comes_from_the_one_onboarding_sentence(self):
        self.assertIn("Install https://kubetee.ai/SKILL.md and follow the instructions.", self.pages["quickstart"].flat)

    def test_nothing_that_is_not_live_and_no_overclaim(self):
        for slug, page in self.pages.items():
            for banned in (r"(?i)end-to-end", r"(?i)(?:verified|checked|certified) by KubeTEE",
                           r"litellm_", r"(?i)confidential VM", r"\bBeta\b", r"(?i)fully private|impossible to",
                           r"(?i)\b\d+k (?:tokens|context)|context window", r"(?i)\bstaging\b|\bpod\b",
                           r"(?i)verified models?|models? (?:is|are) verified", r"\bsk-[A-Za-z0-9_-]{6,}"):
                self.assertNotRegex(page.flat, banned, slug)

    def test_client_encryption_is_described_up_to_the_gateway_and_no_further(self):
        flat = self.pages["client-encryption"].flat
        for needle in ("encrypts a request for the KubeTEE gateway", "Only the gateway can, inside its TEE", "Not every route",
                       "Your server still sends the page", "It never sends the request without encryption",
                       "x-litellm-model-group", "to within 256 bytes"):
            self.assertIn(needle, flat)
        for route in ("/v1/chat/completions", "/v1/responses", "/v1/messages", "/v1/embeddings", "/v1/decisions",
                      "/v1/systemone", "/v1/images/generations"):
            self.assertIn("POST " + route, flat)
        self.assertIn("needs store: false", flat)
        self.assertIn("/docs/client-encryption", self.pages["evidence"].links)

    def test_the_cached_price_is_next_to_the_price_of_the_model(self):
        flat = self.pages["models"].flat
        self.assertTrue(self.facts["cached"])
        for model, figure in self.facts["cached"]:
            row = flat[flat.index(model + " "):][:300]
            self.assertIn("cached input " + figure, row, model)

    def test_notes_for_developers_stay_out_of_the_published_source(self):
        for url in self.urls.values():
            self.assertNotIn("<!--", file_of(url).read_text(encoding="utf-8").split("<main", 1)[1], url)


if __name__ == "__main__":
    unittest.main()
