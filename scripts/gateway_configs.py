"""The gateway's attested configuration: chain check and signed index.

A KubeTEE gateway replica reports HOST_DATA in its AMD SEV-SNP report: the
first 32 bytes of the SHA-384 of its InitData TOML, exactly as served. The
Kata agent policy inside the TOML (``[data]."policy.rego"``, its single
``policy_data := <JSON>`` block) pins the gateway container's environment,
including ``KUBETEE_CONFIG_SHA256``, the SHA-256 of the exact ``config.yaml``
bytes the gateway starts with (its startup script, pinned as the container
argv by the same policy, refuses any other file).

This module checks that chain over exact bytes and maintains the signed index
``/.well-known/tee-gateway-configs.json`` that lists, per signed release
entry, where the two documents are published:

    /.well-known/tee-gateway-configs/<host_data>/initdata.toml
    /.well-known/tee-gateway-configs/<host_data>/config.yaml

The index is append-only: entries and artifacts are never removed, so every
release that was ever signed stays resolvable. It is signed with the existing
measurements key over RFC 8785 without the signature member, like
tee-measurements.json. The signature is publisher provenance; the hardware
report is the trust root, so a user can check the documents without it.
Standard library only, no I/O.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import tomllib

SCHEMA = "kubetee.tee-gateway-configs/1"
SUBJECT = "litellm-database"
INDEX_PATH = "/.well-known/tee-gateway-configs.json"
ARTIFACT_ROOT = "/.well-known/tee-gateway-configs"
CONFIG_DIGEST_ENV = "KUBETEE_CONFIG_SHA256"
CONTAINER = "litellm"
POLICY_DATA_MARKER = "\npolicy_data := "
ROLE_BY_ENVIRONMENT = {"production": "litellm", "staging": "staging-litellm"}
CHAIN = (
    "SNP report HOST_DATA = sha384(initdata.toml)[:32]; the agent policy in "
    "initdata.toml pins the litellm container env KUBETEE_CONFIG_SHA256 = "
    "sha256(config.yaml)"
)
MAX_INITDATA_BYTES = 1 << 20
MAX_CONFIG_BYTES = 1 << 20

_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEX96 = re.compile(r"[0-9a-f]{96}")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_IMAGE_REF = re.compile(
    r"ghcr\.io/kubetee-ai/litellm-database:[A-Za-z0-9._+-]+@sha256:[0-9a-f]{64}"
)
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_ENTRY_KEYS = {
    "environment", "role", "host_data", "image_ref", "initdata", "config",
    "fleet_commit", "pin_substituted", "website_run_id", "published_at",
}
_INDEX_KEYS = {
    "schema", "version", "subject", "chain", "key_id", "key_url", "configs", "signature",
}


class ChainError(ValueError):
    """The documents do not form the attested chain."""


def artifact_paths(host_data: str) -> tuple[str, str]:
    if _HEX64.fullmatch(host_data or "") is None:
        raise ChainError("host_data must be 64 lowercase hexadecimal characters")
    base = f"{ARTIFACT_ROOT}/{host_data}"
    return base + "/initdata.toml", base + "/config.yaml"


def parse_initdata(initdata: bytes) -> tuple[str, dict]:
    """(role, policy_data) of an InitData in the gateway's generated layout."""
    if len(initdata) > MAX_INITDATA_BYTES:
        raise ChainError("InitData is larger than 1 MiB")
    try:
        document = tomllib.loads(initdata.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ChainError(f"InitData is not UTF-8 TOML: {exc}") from exc
    if document.get("algorithm") != "sha384" or document.get("version") != "0.1.0":
        raise ChainError("InitData must declare algorithm sha384 and version 0.1.0")
    data = document.get("data")
    if not isinstance(data, dict) or set(data) != {"role", "aa.toml", "cdh.toml", "policy.rego"}:
        raise ChainError("InitData [data] must hold exactly role, aa.toml, cdh.toml and policy.rego")
    policy = data["policy.rego"]
    if not isinstance(policy, str) or policy.count(POLICY_DATA_MARKER) != 1:
        raise ChainError("the agent policy must contain exactly one policy_data block")
    try:
        policy_data = json.loads(policy.split(POLICY_DATA_MARKER, 1)[1])
    except json.JSONDecodeError as exc:
        raise ChainError("policy_data is not strict JSON") from exc
    if not isinstance(policy_data, dict) or not isinstance(policy_data.get("containers"), list):
        raise ChainError("policy_data has no containers list")
    return data["role"], policy_data


def pinned_identity(policy_data: dict) -> tuple[str, str]:
    """(image reference, pinned config SHA-256) of the single gateway container."""
    pinned = []
    for entry in policy_data["containers"]:
        oci = entry.get("OCI") if isinstance(entry, dict) else None
        annotations = oci.get("Annotations") if isinstance(oci, dict) else None
        if isinstance(annotations, dict) and annotations.get("io.kubernetes.cri.container-name") == CONTAINER:
            pinned.append(oci)
    if len(pinned) != 1:
        raise ChainError(f"policy_data must pin exactly one {CONTAINER} container")
    image = pinned[0]["Annotations"].get("io.kubernetes.cri.image-name")
    if not isinstance(image, str) or _IMAGE_REF.fullmatch(image) is None:
        raise ChainError("the gateway container is not pinned to a full image tag and digest")
    process = pinned[0].get("Process")
    env = process.get("Env") if isinstance(process, dict) else None
    if not isinstance(env, list):
        raise ChainError("the gateway container has no pinned environment")
    prefix = CONFIG_DIGEST_ENV + "="
    values = [item[len(prefix):] for item in env if isinstance(item, str) and item.startswith(prefix)]
    if len(values) != 1 or _HEX64.fullmatch(values[0]) is None:
        raise ChainError(f"the environment must pin exactly one 64-hex {CONFIG_DIGEST_ENV}")
    return image, values[0]


def verify_chain(initdata: bytes, config: bytes, *, host_data: str, environment: str,
                 image_ref: str | None = None) -> dict:
    """Check the chain from host_data to config.yaml; return the digests."""
    if environment not in ROLE_BY_ENVIRONMENT:
        raise ChainError(f"unknown environment {environment!r}")
    if _HEX64.fullmatch(host_data or "") is None:
        raise ChainError("host_data must be 64 lowercase hexadecimal characters")
    if len(config) > MAX_CONFIG_BYTES:
        raise ChainError("config.yaml is larger than 1 MiB")
    initdata_sha384 = hashlib.sha384(initdata).hexdigest()
    if initdata_sha384[:64] != host_data:
        raise ChainError(
            f"sha384(initdata.toml)[:32] is {initdata_sha384[:64]}, not host_data {host_data}"
        )
    role, policy_data = parse_initdata(initdata)
    if role != ROLE_BY_ENVIRONMENT[environment]:
        raise ChainError(f"InitData role {role!r} is not the {environment} gateway role")
    image, pinned = pinned_identity(policy_data)
    if image_ref is not None and image != image_ref:
        raise ChainError(f"InitData pins {image}, not {image_ref}")
    config_sha256 = hashlib.sha256(config).hexdigest()
    if config_sha256 != pinned:
        raise ChainError(f"sha256(config.yaml) is {config_sha256}, InitData pins {pinned}")
    try:
        config.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ChainError("config.yaml is not UTF-8") from exc
    return {
        "role": role,
        "image_ref": image,
        "host_data": host_data,
        "initdata_sha384": initdata_sha384,
        "initdata_bytes": len(initdata),
        "config_sha256": config_sha256,
        "config_bytes": len(config),
    }


def build_entry(chain: dict, *, environment: str, fleet_commit: str, pin_substituted: bool,
                website_run_id: int, published_at: str) -> dict:
    initdata_path, config_path = artifact_paths(chain["host_data"])
    entry = {
        "environment": environment,
        "role": chain["role"],
        "host_data": chain["host_data"],
        "image_ref": chain["image_ref"],
        "initdata": {"path": initdata_path, "sha384": chain["initdata_sha384"],
                     "bytes": chain["initdata_bytes"]},
        "config": {"path": config_path, "sha256": chain["config_sha256"],
                   "bytes": chain["config_bytes"]},
        "fleet_commit": fleet_commit,
        "pin_substituted": pin_substituted,
        "website_run_id": website_run_id,
        "published_at": published_at,
    }
    validate_entry(entry)
    return entry


def validate_entry(entry: dict) -> None:
    if not isinstance(entry, dict) or set(entry) != _ENTRY_KEYS:
        raise ValueError("a configuration entry has exactly the documented keys")
    environment = entry["environment"]
    if environment not in ROLE_BY_ENVIRONMENT or entry["role"] != ROLE_BY_ENVIRONMENT[environment]:
        raise ValueError("entry environment and role do not match")
    if _HEX64.fullmatch(entry["host_data"]) is None:
        raise ValueError("entry host_data must be 64 lowercase hex")
    if not isinstance(entry["image_ref"], str) or _IMAGE_REF.fullmatch(entry["image_ref"]) is None:
        raise ValueError("entry image_ref must be a full LiteLLM tag and digest")
    initdata_path, config_path = artifact_paths(entry["host_data"])
    for name, path, digest, pattern in (("initdata", initdata_path, "sha384", _HEX96),
                                        ("config", config_path, "sha256", _HEX64)):
        item = entry[name]
        if not isinstance(item, dict) or set(item) != {"path", digest, "bytes"}:
            raise ValueError(f"entry {name} must hold path, {digest} and bytes")
        if item["path"] != path or pattern.fullmatch(item[digest] or "") is None:
            raise ValueError(f"entry {name} path or digest is malformed")
        if not isinstance(item["bytes"], int) or isinstance(item["bytes"], bool) or item["bytes"] < 1:
            raise ValueError(f"entry {name} bytes must be a positive integer")
    if entry["initdata"]["sha384"][:64] != entry["host_data"]:
        raise ValueError("entry host_data is not the InitData SHA-384 prefix")
    if _COMMIT.fullmatch(entry["fleet_commit"]) is None:
        raise ValueError("entry fleet_commit must be a 40-hex commit")
    if not isinstance(entry["pin_substituted"], bool):
        raise ValueError("entry pin_substituted must be a boolean")
    run_id = entry["website_run_id"]
    if not isinstance(run_id, int) or isinstance(run_id, bool) or run_id < 1:
        raise ValueError("entry website_run_id must be a positive integer")
    if not isinstance(entry["published_at"], str) or _TIMESTAMP.fullmatch(entry["published_at"]) is None:
        raise ValueError("entry published_at must be an RFC 3339 UTC timestamp")


def validate_index(index: dict) -> None:
    if not isinstance(index, dict) or not set(index) <= _INDEX_KEYS or not (_INDEX_KEYS - {"signature"}) <= set(index):
        raise ValueError("the index has exactly the documented members")
    if index["schema"] != SCHEMA or index["subject"] != SUBJECT or index["chain"] != CHAIN:
        raise ValueError("unexpected index schema, subject or chain statement")
    version = index["version"]
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("index version must be a positive integer")
    configs = index["configs"]
    if not isinstance(configs, list):
        raise ValueError("index configs must be a list")
    seen = set()
    for entry in configs:
        validate_entry(entry)
        if entry["host_data"] in seen:
            raise ValueError(f"duplicate host_data {entry['host_data']}")
        seen.add(entry["host_data"])


def find(index: dict, host_data: str) -> dict | None:
    validate_index(index)
    matches = [entry for entry in index["configs"] if entry["host_data"] == host_data]
    return matches[0] if matches else None


def add_entry(index: dict | None, entry: dict, *, key_id: str, key_url: str) -> tuple[str, dict]:
    """Return ("already-published", index) or ("publish", unsigned next revision)."""
    validate_entry(entry)
    if index is None:
        index = {"schema": SCHEMA, "version": 0, "subject": SUBJECT, "chain": CHAIN,
                 "key_id": key_id, "key_url": key_url, "configs": []}
    else:
        validate_index(index)
        existing = find(index, entry["host_data"])
        if existing is not None:
            same = all(existing[name] == entry[name]
                       for name in ("environment", "role", "host_data", "image_ref", "initdata", "config"))
            if not same:
                raise ValueError("host_data is already published with different documents")
            return "already-published", index
    updated = copy.deepcopy(index)
    updated.pop("signature", None)
    updated["version"] = index["version"] + 1
    updated["key_id"], updated["key_url"] = key_id, key_url
    updated["configs"] = [copy.deepcopy(entry), *updated["configs"]]
    return "publish", updated
