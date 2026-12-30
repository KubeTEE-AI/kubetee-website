#!/usr/bin/env python3
"""Run the examples of https://kubetee.ai/docs, exactly as the pages show them, on the production gateway.

    KUBETEE_API_KEY=... python3 scripts/run-docs-examples.py             # every example but images and video
    KUBETEE_API_KEY=... python3 scripts/run-docs-examples.py --only chat-curl images-python

Each run is charged to the key. Images and video run only when they are named. The Python examples
need the `openai` and `anthropic` packages in the Python that runs this script. The examples run in
the current directory, four at a time; the ones that read a file another one writes run after it.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# They read a file: cube.jpg is made by images-python, photo.jpg is yours, evidence.json comes from verify-fetch.
# verify-run, provider-check and attested-request also need the verifier in verifier/bin: see verify-build.
# provider-check needs Docker and jq too. chat-video reads clip.mp4, which is yours, and e2ee-ask needs the folder
# kubetee-e2ee: see e2ee-install.
SECOND = ("images-edit-curl", "images-edit-python", "chat-image", "chat-video", "verify-run", "config-check", "provider-check")
READ = "const e = await import(process.argv[1]); console.log(JSON.stringify(e.examples));"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="+", default=[], metavar="ID")
    parser.add_argument("--chars", type=int, default=400, help="how much of each answer to print")
    args = parser.parse_args()
    key = os.environ.get("KUBETEE_API_KEY") or sys.exit("set KUBETEE_API_KEY")
    examples = json.loads(subprocess.check_output(
        ["node", "--input-type=module", "-e", READ, str(ROOT / "src/data/docs-examples.ts")], text=True))
    unknown = set(args.only) - {e["id"] for e in examples}
    if unknown:
        sys.exit("no such example: %s" % ", ".join(sorted(unknown)))
    chosen = [e for e in examples if (e["id"] in args.only if args.only else e["kind"] == "request")]

    def run(e):
        command = [sys.executable, "-c", e["code"]] if e["lang"] == "python" else \
            ["bash", "-o", "pipefail", "-c", e["code"].replace("curl ", "curl --fail-with-body ")]
        if e["lang"] == "javascript":
            Path(e["id"] + ".mjs").write_text(e["code"], encoding="utf-8")
            command = ["node", e["id"] + ".mjs"]
        if e["id"].startswith("error-"):  # shows an error on purpose
            command = ["bash", "-c", e["code"]]
        start = time.monotonic()
        done = subprocess.run(command, capture_output=True, text=True, timeout=900)
        good = done.returncode == 0
        text = (done.stdout if good else done.stderr + done.stdout).replace(key, "<key>").strip()[:args.chars]
        print("%s %s (%.1f s)\n    %s" % ("ok    " if good else "FAILED", e["id"], time.monotonic() - start,
                                         text.replace("\n", "\n    ")), flush=True)
        return None if good else e["id"]

    failed = []
    for second in (False, True):
        with ThreadPoolExecutor(4) as pool:
            failed += filter(None, pool.map(run, [e for e in chosen if (e["id"] in SECOND) == second]))
    sys.exit("failed: %s" % ", ".join(failed) if failed else 0)


if __name__ == "__main__":
    main()
