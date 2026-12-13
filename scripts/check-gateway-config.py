#!/usr/bin/env python3
"""Read back a published gateway configuration and verify it.

Fetches the signed index (default https://kubetee.ai/.well-known/tee-gateway-configs.json),
verifies its Ed25519 signature with the pinned measurements key, finds the
entry for the host_data, fetches both documents and checks the chain:
sha384(initdata.toml)[:32] = host_data, InitData role = the environment's,
gateway container pinned to image_ref, and sha256(config.yaml) = the pinned
KUBETEE_CONFIG_SHA256. Exit 0: published and verified. Exit 2: no index or no
entry for this host_data (not published yet). Exit 1: anything else.
No key or credential is read.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import ssl
import sys
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gateway_configs  # noqa: E402

DEFAULT_BASE = "https://kubetee.ai"
MAX_INDEX_BYTES = 4 << 20


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load("gateway_config_read_back", "check-release-publication.py")


class NotPublished(Exception):
    pass


def fetch(base: str, path: str, limit: int) -> bytes:
    """Bytes at base+path: HTTPS (TLS 1.3, no redirects) or a local directory."""
    if not base.startswith("https://"):
        target = Path(base) / path.lstrip("/")
        if not target.is_file():
            raise NotPublished(path)
        data = target.read_bytes()
    else:
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_3

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), NoRedirect)
        request = urllib.request.Request(base + path, headers={
            "Cache-Control": "no-cache", "User-Agent": "kubetee-gateway-config-check/1"})
        try:
            with opener.open(request, timeout=30) as response:
                if response.status != 200:
                    raise ValueError(f"{path} returned {response.status}")
                data = response.read(limit + 1)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise NotPublished(path) from exc
            raise ValueError(f"{path} returned {exc.code}") from exc
    if len(data) > limit:
        raise ValueError(f"{path} is larger than allowed")
    return data


def verify_published(*, base: str, environment: str, host_data: str, image_ref: str | None,
                     key_document: dict) -> dict:
    index = json.loads(fetch(base, gateway_configs.INDEX_PATH, MAX_INDEX_BYTES))
    checker.verify_document_signature(index, key_document)
    entry = gateway_configs.find(index, host_data)
    if entry is None:
        raise NotPublished(f"no configuration entry for host_data={host_data}")
    if entry["environment"] != environment:
        raise ValueError(f"host_data {host_data} is published for {entry['environment']}, not {environment}")
    initdata = fetch(base, entry["initdata"]["path"], gateway_configs.MAX_INITDATA_BYTES)
    config = fetch(base, entry["config"]["path"], gateway_configs.MAX_CONFIG_BYTES)
    chain = gateway_configs.verify_chain(initdata, config, host_data=host_data,
                                         environment=environment, image_ref=image_ref)
    if (chain["initdata_sha384"], chain["config_sha256"], chain["image_ref"]) != (
            entry["initdata"]["sha384"], entry["config"]["sha256"], entry["image_ref"]):
        raise ValueError("the published documents do not match the signed index entry")
    return {**chain, "index_version": index["version"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--environment", required=True, choices=sorted(gateway_configs.ROLE_BY_ENVIRONMENT))
    parser.add_argument("--host-data", required=True)
    parser.add_argument("--image-ref")
    parser.add_argument("--base", default=DEFAULT_BASE, help="https origin or a local public/ directory")
    parser.add_argument("--signing-key", type=Path, default=checker.DEFAULT_KEY)
    args = parser.parse_args()
    try:
        result = verify_published(base=args.base.rstrip("/"), environment=args.environment,
                                  host_data=args.host_data, image_ref=args.image_ref,
                                  key_document=json.loads(args.signing_key.read_text()))
    except NotPublished as exc:
        print(f"NOT PUBLISHED: {exc}")
        return 2
    except Exception as exc:
        print(f"NOT VERIFIED: {exc}")
        return 1
    print("PUBLISHED: " + json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
