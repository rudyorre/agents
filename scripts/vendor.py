#!/usr/bin/env python3
"""Vendor third-party rules into rules/global.md, pinned to an upstream commit.

There's no portable "import" for rules: Antigravity and Claude Code support include
syntax but Codex doesn't, and rules/global.md is shared by all of them. So upstream
text is copied in between markers that record where it came from:

  <!-- BEGIN vendored: ponytail | DietrichGebert/ponytail@<sha> AGENTS.md | MIT | sha256:<hash> -->
  ...upstream text...
  <!-- END vendored: ponytail -->

The hash lets `check` (run by validate.sh and CI, offline) catch hand edits.
To change vendored text, update upstream or adjust the transform here.

Usage:
  scripts/vendor.py update <name> [--ref REF]   # fetch REF (default: upstream HEAD) and rewrite the block
  scripts/vendor.py check                       # verify every block is untouched (offline)
  scripts/vendor.py list
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
TARGET = REPO_DIR / "rules" / "global.md"

SOURCES = {
    "ponytail": {
        "repo": "DietrichGebert/ponytail",
        "path": "AGENTS.md",
        "license": "MIT",
        # Drop upstream lines that only make sense in their own repo.
        "drop": [r"^\(Yes, this file also applies to agents working on the ponytail repo"],
    },
}

BLOCK = re.compile(
    r"<!-- BEGIN vendored: (?P<name>[\w-]+) \| (?P<origin>\S+) (?P<path>\S+) \| (?P<license>[^|]+?) "
    r"\| sha256:(?P<hash>[0-9a-f]{64}) -->\n(?P<body>.*?)\n<!-- END vendored: (?P=name) -->",
    re.S,
)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def resolve_ref(repo: str, ref: str) -> str:
    if re.fullmatch(r"[0-9a-f]{40}", ref):
        return ref
    out = subprocess.run(["git", "ls-remote", f"https://github.com/{repo}.git", ref],
                         check=True, capture_output=True, text=True).stdout.split()
    if not out:
        sys.exit(f"Can't resolve '{ref}' in {repo}")
    return out[0]


def transform(text: str, src: dict) -> str:
    lines = [ln for ln in text.strip().splitlines()
             if not any(re.search(p, ln) for p in src.get("drop", []))]
    # Nest upstream headings one level under global.md's own "# Global rules".
    lines = ["#" + ln if re.match(r"#{1,5} ", ln) else ln for ln in lines]
    return "\n".join(lines).strip()


def render(name: str, src: dict, sha: str, body: str) -> str:
    return (f"<!-- BEGIN vendored: {name} | {src['repo']}@{sha} {src['path']} | {src['license']} "
            f"| sha256:{digest(body)} -->\n{body}\n<!-- END vendored: {name} -->")


def cmd_update(opts) -> int:
    src = SOURCES.get(opts.name)
    if not src:
        sys.exit(f"Unknown source '{opts.name}'. Known: {', '.join(SOURCES)}")
    sha = resolve_ref(src["repo"], opts.ref)
    url = f"https://raw.githubusercontent.com/{src['repo']}/{sha}/{src['path']}"
    with urllib.request.urlopen(url, timeout=20) as resp:
        body = transform(resp.read().decode(), src)
    block = render(opts.name, src, sha, body)

    text = TARGET.read_text()
    existing = [m for m in BLOCK.finditer(text) if m.group("name") == opts.name]
    if existing:
        m = existing[0]
        text = text[:m.start()] + block + text[m.end():]
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    TARGET.write_text(text)
    print(f"Vendored {opts.name} from {src['repo']}@{sha[:12]} into {TARGET.relative_to(REPO_DIR)}"
          f" (~{len(body) // 4} tokens)")
    return 0


def cmd_check(_opts) -> int:
    text = TARGET.read_text()
    status = 0
    blocks = BLOCK.findall(text)
    if text.count("<!-- BEGIN vendored:") != len(blocks) or text.count("<!-- END vendored:") != len(blocks):
        print("✗ rules/global.md: malformed vendored block markers", file=sys.stderr)
        status = 1
    for m in BLOCK.finditer(text):
        if digest(m.group("body")) != m.group("hash"):
            print(f"✗ vendored '{m.group('name')}' was edited by hand; re-run "
                  f"`scripts/vendor.py update {m.group('name')}` or change the transform", file=sys.stderr)
            status = 1
    if status == 0:
        print(f"✓ {len(BLOCK.findall(text))} vendored block(s) intact")
    return status


def cmd_list(_opts) -> int:
    pinned = {m.group("name"): m.group("origin") for m in BLOCK.finditer(TARGET.read_text())}
    for name, src in SOURCES.items():
        print(f"{name:<12} {src['repo']}/{src['path']}  {pinned.get(name, '(not vendored)')}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    up = sub.add_parser("update", help="fetch upstream and rewrite the block")
    up.add_argument("name")
    up.add_argument("--ref", default="HEAD", help="upstream ref or commit (default: HEAD)")
    up.set_defaults(func=cmd_update)
    sub.add_parser("check", help="verify vendored blocks are untouched").set_defaults(func=cmd_check)
    sub.add_parser("list", help="list sources and pinned commits").set_defaults(func=cmd_list)
    opts = parser.parse_args()
    return opts.func(opts)


if __name__ == "__main__":
    sys.exit(main())
