#!/usr/bin/env python3
"""Capture fresh, nonce-bound TDX backend evidence through the public gateway.

Same method as kubetee-website#42 `tools/capture_backends.py` (the captures
revision 4 was built from), generalised to the request shapes of non-chat
backends: one normal client request per attempt, with a fresh
`X-KubeTEE-Nonce`; the gateway relays the routed backend's evidence in
`X-KubeTEE-Backend-Evidence`. No backend pod is contacted directly. The gateway
rate-limits fresh mints to one per minute per key, so requests are spaced 62 s.

  capture_v8.py <gateway-base-url> <ENV_NAME_OF_KEY> <out-dir> <spec.json> \
      [--max-attempts N] [--want-platforms N] [--want-model-id PREFIX] [--fillers N]

--want-model-id PREFIX: keep only evidence from a response whose
`x-litellm-model-id` starts with PREFIX (the gateway row of the backend to
capture); evidence from another row is logged and not saved. Least-busy routing
picks among the rows of one model, so with --fillers N each attempt first starts
N ordinary requests WITHOUT a nonce (no fresh mint; their responses are discarded)
to keep the other row busy, then sends the one nonce request.

<spec.json>: {"label": str, "method": "POST"|"GET", "path": "/v1/...",
              "json": {...}}                      (JSON body), or
             {"label": ..., "method": "POST", "path": ..., "multipart": {field: value}}

The API key is read from the environment variable <ENV_NAME_OF_KEY> (load it in
a subshell) and is never printed or written: response headers are saved,
request headers are not, and the response body is not saved. Account headers
are removed. Backends are told apart by the PIID in the quote's PCK
certificate, never by the endpoint name.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ARGS = sys.argv[1:]
BASE, ENV_NAME, OUT, SPEC = ARGS[0].rstrip("/"), ARGS[1], Path(ARGS[2]), json.loads(Path(ARGS[3]).read_text())
REST = ARGS[4:]
MAX_ATTEMPTS, WANT_PLATFORMS, WANT_MODEL_ID, FILLERS = 1, 1, "", 0
while REST:
    flag, value, REST = REST[0], REST[1], REST[2:]
    if flag == "--max-attempts":
        MAX_ATTEMPTS = int(value)
    elif flag == "--want-platforms":
        WANT_PLATFORMS = int(value)
    elif flag == "--want-model-id":
        WANT_MODEL_ID = value
    elif flag == "--fillers":
        FILLERS = int(value)
    else:
        raise SystemExit(f"unknown flag {flag}")
SPACING_S = 62
CTX = ssl.create_default_context()
CTX.minimum_version = ssl.TLSVersion.TLSv1_3
KEY = os.environ.get(ENV_NAME) or ""
if not KEY:
    raise SystemExit(f"{ENV_NAME} is not set in the environment")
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
    """(PIID, quote sha256, trailing zero bytes), read offline; identification only."""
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


def one_request(with_nonce: bool = True):
    body = SPEC.get("json")
    if not with_nonce and isinstance(body, dict) and "max_tokens" in body:
        body = dict(body, max_tokens=512)  # a filler stays busy for a few seconds
    nonce = secrets.token_hex(32) if with_nonce else ""
    headers = {"authorization": f"Bearer {KEY}"}
    if with_nonce:
        headers["x-kubetee-nonce"] = nonce
    data = None
    if "json" in SPEC:
        data = json.dumps(body).encode()
        headers["content-type"] = "application/json"
    elif "multipart" in SPEC:
        boundary = uuid.uuid4().hex
        parts = []
        for name, value in SPEC["multipart"].items():
            value = value if isinstance(value, str) else json.dumps(value)
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n')
        data = ("".join(parts) + f"--{boundary}--\r\n").encode()
        headers["content-type"] = f"multipart/form-data; boundary={boundary}"
    request = urllib.request.Request(f"{BASE}{SPEC['path']}", data=data, method=SPEC.get("method", "POST"),
                                     headers=headers)
    started = time.time()
    try:
        with urllib.request.urlopen(request, context=CTX, timeout=600) as response:
            status, rheaders, raw = response.status, dict(response.headers.items()), response.read()
    except urllib.error.HTTPError as error:
        status, rheaders, raw = error.code, dict(error.headers.items()), error.read()
    return nonce, status, rheaders, raw, started


def filler():
    """An ordinary request without a nonce: no fresh mint; only keeps a row busy."""
    try:
        one_request(with_nonce=False)
    except Exception:  # noqa: BLE001 - a filler's outcome does not matter
        pass


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    log = OUT / "capture-log.jsonl"
    seen: set[str] = set()
    attempts = 0
    while len(seen) < WANT_PLATFORMS and attempts < MAX_ATTEMPTS:
        attempts += 1
        threads = [threading.Thread(target=filler, daemon=True) for _ in range(FILLERS)]
        for t in threads:
            t.start()
        if threads:
            time.sleep(1.5)
        nonce, status, headers, raw, started = one_request()
        for t in threads:
            t.join(timeout=600)
        lower = {k.lower(): v for k, v in headers.items()}
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(started))
        entry = {"at": stamp, "label": SPEC["label"], "path": SPEC["path"], "status": status, "nonce": nonce,
                 "endpoint": lower.get("x-kubetee-backend-endpoint", ""),
                 "evidence_source": lower.get("x-kubetee-backend-evidence-source"),
                 "breaker_state": lower.get("x-kubetee-breaker-state"),
                 "breaker_trip": lower.get("x-kubetee-breaker-trip"),
                 "evidence_error": lower.get("x-kubetee-backend-evidence-error"),
                 "inline": "x-kubetee-backend-evidence" in lower,
                 "location_reason": lower.get("x-kubetee-backend-evidence-reason"),
                 "litellm_model_id": lower.get("x-litellm-model-id")}
        if status != 200:
            entry["body_head"] = scrub(raw[:300].decode("utf-8", "replace"))
        if status == 429:
            wait = int(lower.get("retry-after", SPACING_S)) + 2
            entry["retry_after"] = wait
            print(scrub(json.dumps(entry)), flush=True)
            with log.open("a") as handle:
                handle.write(scrub(json.dumps(entry)) + "\n")
            time.sleep(wait)
            continue
        row_ok = lower.get("x-litellm-model-id", "").startswith(WANT_MODEL_ID)
        entry["row_wanted"] = row_ok
        if status == 200 and "x-kubetee-backend-evidence" in lower and row_ok:
            envelope = b64url_json(lower["x-kubetee-backend-evidence"])
            piid, quote_digest, padding = platform_of(envelope)
            directory = OUT / f"{SPEC['label']}-{stamp}"
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "envelope.json").write_text(json.dumps(envelope, indent=1) + "\n")
            (directory / "headers.json").write_text(
                scrub(json.dumps({"request": {"label": SPEC["label"], "x-kubetee-nonce": nonce,
                                              "gateway": BASE, "path": SPEC["path"]},
                                  "status": status,
                                  "response_headers": {k: (ACCOUNT_DATA if k.lower() in ACCOUNT_HEADERS else v)
                                                       for k, v in headers.items()}}, indent=1)) + "\n")
            entry.update({"saved": directory.name, "piid": piid, "quote_sha256": quote_digest,
                          "trailing_zero_padding": padding})
            seen.add(piid)
        print(scrub(json.dumps(entry)), flush=True)
        with log.open("a") as handle:
            handle.write(scrub(json.dumps(entry)) + "\n")
        if len(seen) < WANT_PLATFORMS and attempts < MAX_ATTEMPTS:
            time.sleep(SPACING_S)
    print(json.dumps({"label": SPEC["label"], "platforms": sorted(seen)}))
    return 0 if len(seen) >= WANT_PLATFORMS else 1


if __name__ == "__main__":
    sys.exit(main())
