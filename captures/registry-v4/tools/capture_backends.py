#!/usr/bin/env python3
"""Capture fresh, nonce-bound TDX backend evidence through the public gateway.

Only the documented client path is used: POST /v1/chat/completions on the
gateway with X-KubeTEE-Nonce (CLIENT-FACING-ATTESTATION.md sections 3, 3A, 4).
No backend pod is contacted directly. The gateway rate-limits fresh mints to
one per minute per key, so requests are spaced 62 s apart.

  capture_backends.py <gateway-base-url> <dotenv-path> <ENV_NAME_OF_KEY> <out-dir> \
      [--max-attempts N] <model>=<distinct-platforms> [...]

Every 200 answer that carries inline evidence is saved (one directory per answer).
Backends are told apart by the evidence itself: the PIID in the quote's PCK
certificate (plus the quote digest and the serving x-litellm-model-id), never
by the endpoint name, which several rows can share.

The API key is read from the dotenv file inside this process and is never
printed or written: response headers are saved, request headers are not.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE, DOTENV, ENV_NAME, OUT = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3], Path(sys.argv[4])
REST = sys.argv[5:]
MAX_ATTEMPTS_PER_MODEL = 8
if REST[:1] == ["--max-attempts"]:
    MAX_ATTEMPTS_PER_MODEL, REST = int(REST[1]), REST[2:]
WANT = {arg.rsplit("=", 1)[0]: int(arg.rsplit("=", 1)[1]) for arg in REST}
SPACING_S = 62
CTX = ssl.create_default_context()
CTX.minimum_version = ssl.TLSVersion.TLSv1_3


def api_key() -> str:
    for line in open(DOTENV, encoding="utf-8"):
        name, separator, value = line.strip().partition("=")
        if separator and name.removeprefix("export ").strip() == ENV_NAME:
            value = value.strip().strip("'\"").split(";")[0].strip()
            if value:
                return value
    raise SystemExit(f"{ENV_NAME} is not set in the dotenv file")


KEY = api_key()
# Response headers that describe the caller's account, not the backend: never saved.
ACCOUNT_HEADERS = {"x-litellm-key-spend", "x-litellm-key-max-budget", "x-litellm-key-remaining-budget",
                   "x-ratelimit-remaining-requests", "x-ratelimit-remaining-tokens"}
ACCOUNT_DATA = "<removed: account data>"


def scrub(text: str) -> str:
    return text.replace(KEY, "<redacted>")


def _load_verifier():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "verify_tdx_capture", Path(__file__).resolve().parent / "verify_tdx_capture.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VERIFIER = _load_verifier()


def platform_of(envelope: dict) -> tuple[str, str, int | None]:
    """(PIID, quote sha256, trailing zero bytes) read offline from the quote's PCK leaf.

    Identification only, to tell pods apart; verification is verify_tdx_capture.py.
    A quote that does not parse is still saved, with PIID "unparsed: <reason>".
    """
    raw = base64.b64decode(envelope["quote"] + "=" * (-len(envelope["quote"]) % 4))
    digest = hashlib.sha256(raw).hexdigest()
    try:
        padding = len(raw) - 636 - int.from_bytes(raw[632:636], "little")
        quote = VERIFIER.parse_quote(raw, max(padding, 0))
        leaf = VERIFIER.pem_chain(quote["pck_chain_pem"])[0]
        return VERIFIER.sgx_extensions(leaf).get("6") or "no-piid", digest, padding
    except (ValueError, KeyError, IndexError) as error:
        return f"unparsed: {error}", digest, None


def b64url_json(value: str):
    return json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))


def one_request(model: str):
    nonce = secrets.token_hex(32)
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "Reply with OK."}],
        "max_tokens": 16,
        "temperature": 0,
    }).encode()
    request = urllib.request.Request(
        f"{BASE}/v1/chat/completions", data=body, method="POST",
        headers={"authorization": f"Bearer {KEY}", "content-type": "application/json",
                 "x-kubetee-nonce": nonce})
    started = time.time()
    try:
        with urllib.request.urlopen(request, context=CTX, timeout=180) as response:
            status, headers, raw = response.status, dict(response.headers.items()), response.read()
    except urllib.error.HTTPError as error:
        status, headers, raw = error.code, dict(error.headers.items()), error.read()
    return nonce, status, headers, raw, started


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    seen: dict[str, set[str]] = {model: set() for model in WANT}
    log = OUT / "capture-log.jsonl"
    for model, wanted in WANT.items():
        attempts = 0
        while len(seen[model]) < wanted and attempts < MAX_ATTEMPTS_PER_MODEL:
            attempts += 1
            nonce, status, headers, raw, started = one_request(model)
            lower = {k.lower(): v for k, v in headers.items()}
            endpoint = lower.get("x-kubetee-backend-endpoint", "")
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(started))
            entry = {"at": stamp, "model": model, "status": status, "nonce": nonce,
                     "endpoint": endpoint,
                     "evidence_source": lower.get("x-kubetee-backend-evidence-source"),
                     "breaker_state": lower.get("x-kubetee-breaker-state"),
                     "breaker_trip": lower.get("x-kubetee-breaker-trip"),
                     "evidence_error": lower.get("x-kubetee-backend-evidence-error"),
                     "inline": "x-kubetee-backend-evidence" in lower,
                     "location_reason": lower.get("x-kubetee-backend-evidence-reason")}
            if status == 429:
                wait = int(lower.get("retry-after", SPACING_S)) + 2
                entry["retry_after"] = wait
                print(scrub(json.dumps(entry)), flush=True)
                with log.open("a") as handle:
                    handle.write(scrub(json.dumps(entry)) + "\n")
                time.sleep(wait)
                continue
            entry["litellm_model_id"] = lower.get("x-litellm-model-id")
            if status == 200 and "x-kubetee-backend-evidence" in lower:
                envelope = b64url_json(lower["x-kubetee-backend-evidence"])
                piid, quote_digest, padding = platform_of(envelope)
                slug = endpoint.split("//", 1)[-1].split(".", 1)[0].split(":", 1)[0] or "unknown"
                directory = OUT / f"{slug}-{stamp}"
                directory.mkdir(parents=True, exist_ok=True)
                (directory / "envelope.json").write_text(json.dumps(envelope, indent=1) + "\n")
                (directory / "headers.json").write_text(
                    scrub(json.dumps({"request": {"model": model, "x-kubetee-nonce": nonce,
                                                  "gateway": BASE, "path": "/v1/chat/completions"},
                                      "status": status,
                                      "response_headers": {k: (ACCOUNT_DATA if k.lower() in ACCOUNT_HEADERS else v)
                                                           for k, v in headers.items()}}, indent=1)) + "\n")
                entry.update({"saved": directory.name, "piid": piid, "quote_sha256": quote_digest,
                              "trailing_zero_padding": padding})
                seen[model].add(piid)
            print(scrub(json.dumps(entry)), flush=True)
            with log.open("a") as handle:
                handle.write(scrub(json.dumps(entry)) + "\n")
            time.sleep(SPACING_S)
    print(json.dumps({model: sorted(piids) for model, piids in seen.items()}))
    missing = {m: w - len(seen[m]) for m, w in WANT.items() if len(seen[m]) < w}
    if missing:
        raise SystemExit(f"not all backends captured: {missing}")


if __name__ == "__main__":
    main()
