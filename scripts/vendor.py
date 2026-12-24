#!/usr/bin/env python3
"""Vendor third-party rules (into rules/global.md) and skills (into skills/<name>/),
pinned to an upstream commit.

Rules: copied into rules/global.md between markers that record origin, license, and hash:

  <!-- BEGIN vendored: ponytail | DietrichGebert/ponytail@<sha> AGENTS.md | MIT | sha256:<hash> -->
  ...upstream text...
  <!-- END vendored: ponytail -->

Skills: extracted into skills/<name>/ with a .vendor.json manifest recording repo, 40-char
commit SHA, upstream path, license, and per-file sha256 digests. Local evals/ stay untouched.

The hashes let `check` (run by validate.sh and CI, offline) catch hand edits or drift.

Usage:
  scripts/vendor.py pin <name> --repo OWNER/REPO --path PATH --license SPDX [--ref REF]
  scripts/vendor.py update <name> [--ref REF]   # re-pin a vendored rule or skill
  scripts/vendor.py check                       # verify all vendored rules and skills (offline)
  scripts/vendor.py list
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
TARGET = REPO_DIR / "rules" / "global.md"
SKILLS_DIR = REPO_DIR / "skills"
MANIFEST_NAME = ".vendor.json"
IGNORED_LOCAL_DIRS = {"evals", "__pycache__"}

SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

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


def digest(data: str | bytes) -> str:
    raw = data.encode() if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def resolve_ref(repo: str, ref: str) -> str:
    if SHA_RE.fullmatch(ref):
        return ref
    out = subprocess.run(["git", "ls-remote", f"https://github.com/{repo}.git", ref],
                         check=True, capture_output=True, text=True).stdout.split()
    if not out:
        sys.exit(f"Can't resolve '{ref}' in {repo}")
    return out[0]


def normalize_subpath(path: str) -> str:
    clean = path.strip().strip("/")
    if clean in ("", "."):
        return "."
    if ".." in clean.split("/"):
        sys.exit(f"Invalid upstream path '{path}'")
    return clean


def extract_skill_tarball(tar_bytes: bytes, upstream_path: str) -> dict[str, tuple[bytes, bool]]:
    """Extract regular files under <root>/<upstream_path>/ from a GitHub archive tarball.

    Returns {rel_path: (content_bytes, is_executable)}.
    """
    prefix = normalize_subpath(upstream_path)
    extracted: dict[str, tuple[bytes, bool]] = {}
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tf:
        for member in tf.getmembers():
            parts = posixpath.normpath(member.name).split("/", 1)
            if len(parts) < 2:
                continue
            rel_in_repo = parts[1]
            if prefix == ".":
                rel = rel_in_repo
            elif rel_in_repo == prefix:
                rel = ""
            elif rel_in_repo.startswith(prefix + "/"):
                rel = rel_in_repo[len(prefix) + 1:]
            else:
                continue
            if not rel or member.isdir():
                continue
            if member.issym() or member.islnk() or not member.isfile():
                sys.exit(f"Refusing non-regular tar member '{member.name}' in upstream archive")
            norm = posixpath.normpath(rel)
            if norm.startswith(("/", "..")) or "/../" in f"/{norm}/":
                sys.exit(f"Refusing unsafe path '{rel}' in upstream archive")
            if norm == MANIFEST_NAME or norm.split("/", 1)[0] in IGNORED_LOCAL_DIRS:
                continue
            f = tf.extractfile(member)
            if f is None:
                sys.exit(f"Could not read '{member.name}' from upstream archive")
            extracted[norm] = (f.read(), bool(member.mode & 0o111))
    if "SKILL.md" not in extracted:
        sys.exit(f"Upstream path '{prefix}' does not contain SKILL.md")
    return extracted


def write_vendored_skill(name: str, repo: str, sha: str, upstream_path: str,
                         license_id: str, files: dict[str, tuple[bytes, bool]],
                         skills_dir: Path = SKILLS_DIR) -> dict:
    """Atomically write vendored skill files + manifest, preserving local evals/."""
    dest = skills_dir / name
    saved_evals = None
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / name
        stage.mkdir()
        manifest_files: dict[str, str] = {}
        for rel, (content, is_exec) in sorted(files.items()):
            out_path = stage / rel
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(content)
            if is_exec:
                out_path.chmod(out_path.stat().st_mode | 0o111)
            manifest_files[rel] = digest(content)
        manifest = {
            "repo": repo,
            "commit": sha,
            "path": upstream_path,
            "license": license_id,
            "files": manifest_files,
        }
        (stage / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2) + "\n")

        if (dest / "evals").is_dir():
            saved_evals = Path(tmp) / "evals"
            shutil.copytree(dest / "evals", saved_evals)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(stage, dest)
        if saved_evals is not None:
            shutil.copytree(saved_evals, dest / "evals")
    return manifest


def check_vendored_skill(skill_dir: Path) -> list[str]:
    """Verify one vendored skill directory offline against its .vendor.json manifest."""
    name = skill_dir.name
    manifest_path = skill_dir / MANIFEST_NAME
    errors: list[str] = []
    try:
        data = json.loads(manifest_path.read_text())
    except (OSError, json.JSONDecodeError) as e:
        return [f"vendored skill '{name}': unreadable {MANIFEST_NAME}: {e}"]

    if not isinstance(data, dict):
        return [f"vendored skill '{name}': {MANIFEST_NAME} must be a JSON object"]
    if not REPO_RE.fullmatch(str(data.get("repo", ""))):
        errors.append(f"vendored skill '{name}': invalid repo in {MANIFEST_NAME}")
    if not SHA_RE.fullmatch(str(data.get("commit", ""))):
        errors.append(f"vendored skill '{name}': commit must be a 40-char hex SHA")
    if not str(data.get("path", "")).strip():
        errors.append(f"vendored skill '{name}': missing upstream path")
    if not str(data.get("license", "")).strip():
        errors.append(f"vendored skill '{name}': missing license")
    files = data.get("files")
    if not isinstance(files, dict) or "SKILL.md" not in files:
        return errors + [f"vendored skill '{name}': files map must include SKILL.md"]

    expected: set[str] = set()
    for rel, want_hash in files.items():
        if rel.startswith("/") or ".." in rel.split("/"):
            errors.append(f"vendored skill '{name}': unsafe path '{rel}' in {MANIFEST_NAME}")
            continue
        if not SHA256_RE.fullmatch(str(want_hash)):
            errors.append(f"vendored skill '{name}': invalid sha256 for '{rel}'")
            continue
        p = skill_dir / rel
        if p.is_symlink() or not p.is_file():
            errors.append(f"vendored skill '{name}': missing or symlinked file '{rel}'")
            continue
        if digest(p.read_bytes()) != want_hash:
            errors.append(f"vendored skill '{name}': '{rel}' was edited by hand; "
                          f"re-run `scripts/vendor.py update {name}` or convert to an adapted skill")
        expected.add(rel)

    for p in skill_dir.rglob("*"):
        if p.is_dir():
            continue
        rel = p.relative_to(skill_dir).as_posix()
        if rel == MANIFEST_NAME or rel.split("/", 1)[0] in IGNORED_LOCAL_DIRS:
            continue
        if rel not in expected:
            errors.append(f"vendored skill '{name}': unexpected untracked file '{rel}'")
    return errors


def pin_skill(name: str, repo: str, upstream_path: str, license_id: str, ref: str) -> int:
    if not SKILL_NAME_RE.fullmatch(name):
        sys.exit(f"Invalid skill name '{name}' (must be lowercase-hyphenated)")
    if not REPO_RE.fullmatch(repo):
        sys.exit(f"Invalid repo '{repo}' (expected owner/repo)")
    clean_path = normalize_subpath(upstream_path)
    sha = resolve_ref(repo, ref)
    url = f"https://github.com/{repo}/archive/{sha}.tar.gz"
    with urllib.request.urlopen(url, timeout=30) as resp:
        tar_bytes = resp.read()
    files = extract_skill_tarball(tar_bytes, clean_path)
    write_vendored_skill(name, repo, sha, clean_path, license_id.strip(), files)
    print(f"Vendored skill {name} from {repo}@{sha[:12]} ({clean_path}, {len(files)} file(s), {license_id})")
    return 0


def transform(text: str, src: dict) -> str:
    lines = [ln for ln in text.strip().splitlines()
             if not any(re.search(p, ln) for p in src.get("drop", []))]
    # Nest upstream headings one level under global.md's own "# Global rules".
    lines = ["#" + ln if re.match(r"#{1,5} ", ln) else ln for ln in lines]
    return "\n".join(lines).strip()


def render(name: str, src: dict, sha: str, body: str) -> str:
    return (f"<!-- BEGIN vendored: {name} | {src['repo']}@{sha} {src['path']} | {src['license']} "
            f"| sha256:{digest(body)} -->\n{body}\n<!-- END vendored: {name} -->")


def cmd_pin(opts) -> int:
    return pin_skill(opts.name, opts.repo, opts.path, opts.license, opts.ref)


def cmd_update(opts) -> int:
    src = SOURCES.get(opts.name)
    if src:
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

    manifest_path = SKILLS_DIR / opts.name / MANIFEST_NAME
    if manifest_path.is_file():
        data = json.loads(manifest_path.read_text())
        return pin_skill(opts.name, data["repo"], data["path"], data["license"], opts.ref)

    known = list(SOURCES) + [p.parent.name for p in sorted(SKILLS_DIR.glob(f"*/{MANIFEST_NAME}"))]
    sys.exit(f"Unknown source '{opts.name}'. Known: {', '.join(known)}")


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

    manifests = sorted(SKILLS_DIR.glob(f"*/{MANIFEST_NAME}"))
    for mf in manifests:
        for err in check_vendored_skill(mf.parent):
            print(f"✗ {err}", file=sys.stderr)
            status = 1

    if status == 0:
        print(f"✓ {len(blocks)} vendored rule(s), {len(manifests)} vendored skill(s) intact")
    return status


def cmd_list(_opts) -> int:
    pinned = {m.group("name"): m.group("origin") for m in BLOCK.finditer(TARGET.read_text())}
    for name, src in SOURCES.items():
        print(f"rule   {name:<16} {src['repo']}/{src['path']}  {pinned.get(name, '(not vendored)')}")
    for mf in sorted(SKILLS_DIR.glob(f"*/{MANIFEST_NAME}")):
        data = json.loads(mf.read_text())
        print(f"skill  {mf.parent.name:<16} {data['repo']}/{data['path']}  {data['repo']}@{data['commit']}")
    return 0


def cmd_self_test(_opts) -> int:
    """Offline self-test for skill tarball extraction, pinning, and tamper detection."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for rel, body in [
            ("repo-abc/skills/demo/SKILL.md", b"---\nname: demo\ndescription: Demo.\n---\n"),
            ("repo-abc/skills/demo/scripts/run.py", b"print('hi')\n"),
            ("repo-abc/other.txt", b"ignored\n"),
        ]:
            info = tarfile.TarInfo(rel)
            info.size = len(body)
            tf.addfile(info, io.BytesIO(body))

    files = extract_skill_tarball(buf.getvalue(), "skills/demo")
    assert set(files) == {"SKILL.md", "scripts/run.py"}, f"unexpected files: {files}"

    with tempfile.TemporaryDirectory() as tmp:
        skills_dir = Path(tmp)
        (skills_dir / "demo" / "evals").mkdir(parents=True)
        (skills_dir / "demo" / "evals" / "evals.json").write_text("{}\n")
        write_vendored_skill("demo", "acme/demo", "a" * 40, "skills/demo", "MIT", files, skills_dir)
        assert (skills_dir / "demo" / "evals" / "evals.json").is_file(), "evals/ must be preserved"
        assert check_vendored_skill(skills_dir / "demo") == [], "clean vendored skill must pass"
        (skills_dir / "demo" / "SKILL.md").write_text("tampered\n")
        assert check_vendored_skill(skills_dir / "demo"), "tampered file must fail"
        (skills_dir / "demo" / "SKILL.md").write_bytes(files["SKILL.md"][0])
        (skills_dir / "demo" / "sneaky.sh").write_text("echo hi\n")
        assert check_vendored_skill(skills_dir / "demo"), "untracked file must fail"

    # Reject symlinks in upstream archives.
    sym_buf = io.BytesIO()
    with tarfile.open(fileobj=sym_buf, mode="w:gz") as tf:
        info = tarfile.TarInfo("repo-abc/skills/demo/link")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        tf.addfile(info)
    try:
        extract_skill_tarball(sym_buf.getvalue(), "skills/demo")
        raise AssertionError("symlink should have been rejected")
    except SystemExit:
        pass
    print("✓ vendor.py self-test passed")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    pin = sub.add_parser("pin", help="pin a third-party skill from GitHub into skills/<name>/")
    pin.add_argument("name", help="local skill directory name (lowercase-hyphenated)")
    pin.add_argument("--repo", required=True, help="GitHub owner/repo")
    pin.add_argument("--path", required=True, help="skill directory path inside the repo")
    pin.add_argument("--license", required=True, help="SPDX license identifier (e.g. MIT)")
    pin.add_argument("--ref", default="HEAD", help="upstream ref or commit SHA (default: HEAD)")
    pin.set_defaults(func=cmd_pin)
    up = sub.add_parser("update", help="re-pin an existing vendored rule or skill")
    up.add_argument("name")
    up.add_argument("--ref", default="HEAD", help="upstream ref or commit (default: HEAD)")
    up.set_defaults(func=cmd_update)
    sub.add_parser("check", help="verify vendored rules and skills are untouched").set_defaults(func=cmd_check)
    sub.add_parser("list", help="list vendored rules and skills with pinned commits").set_defaults(func=cmd_list)
    sub.add_parser("self-test", help="run offline unit checks").set_defaults(func=cmd_self_test)
    opts = parser.parse_args()
    return opts.func(opts)


if __name__ == "__main__":
    sys.exit(main())
