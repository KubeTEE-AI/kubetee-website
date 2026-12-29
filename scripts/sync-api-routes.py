#!/usr/bin/env python3
"""Write src/data/api-routes.json, the routes shown on /docs, from the gateway's public schema.

    python3 scripts/sync-api-routes.py            # read the live schema, write the file
    python3 scripts/sync-api-routes.py --check    # exit 1 when the file differs from the live schema

The schema is public: no key is sent.
"""

import json
import sys
import urllib.request
from pathlib import Path

SCHEMA = "https://llm.kubetee.ai/gamma/openapi.json"
TARGET = Path(__file__).resolve().parent.parent / "src/data/api-routes.json"


def routes(schema):
    named = schema.get("components", {}).get("schemas", {})
    found = []
    for path, methods in schema["paths"].items():
        for method, op in methods.items():
            required = []
            content = (op.get("requestBody") or {}).get("content") or {}
            if content:
                body = next(iter(content.values()))["schema"]
                body = named[body["$ref"].rsplit("/", 1)[-1]] if "$ref" in body else body
                required = sorted(body.get("required", []))
            found.append({"method": method.upper(), "path": path, "summary": op["summary"], "required": required})
    return found


def main():
    with urllib.request.urlopen(SCHEMA, timeout=60) as r:
        text = json.dumps(routes(json.load(r)), indent=2) + "\n"
    if "--check" in sys.argv[1:]:
        if TARGET.read_text(encoding="utf-8") != text:
            sys.exit("src/data/api-routes.json differs from the live schema: run scripts/sync-api-routes.py")
        print("src/data/api-routes.json matches the live schema")
        return
    TARGET.write_text(text, encoding="utf-8")
    print("wrote %s" % TARGET)


if __name__ == "__main__":
    main()
