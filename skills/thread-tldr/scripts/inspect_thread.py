#!/usr/bin/env python3
"""Inspect one coding-agent conversation and run repo/task reality checks.

Python 3 stdlib only. Reads native session logs (Antigravity primary, with
Claude Code and Codex fallbacks) and checks git/PR state, Google Tasks Inbox
links (`source: <harness>/<id>`), and optional open handoffs.

Usage:
  inspect_thread.py [--checks-only] [--conversation ID] [--workspace PATH]
                    [--harness auto|antigravity|claude-code|codex]
                    [--app-data-dir PATH] [--head-turns 3] [--tail-turns 6]
                    [--max-chars 6000] [--skip-gws] [--skip-gh]
                    [target]
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any

DEFAULT_AGY_DIR = Path.home() / ".gemini" / "antigravity-cli"
DEFAULT_CLAUDE_DIR = Path.home() / ".claude" / "projects"
DEFAULT_CODEX_DIR = Path.home() / ".codex" / "sessions"
DEFAULT_HANDOFFS_DIR = Path.home() / ".local" / "share" / "pregravity" / "handoffs"


def parse_pbtxt(text: str) -> dict[str, Any]:
    """Parse the subset of textproto fields used in Antigravity annotations."""
    data: dict[str, Any] = {}
    m_title = re.search(r'title:\s*"((?:[^"\\]|\\.)*)"', text)
    if m_title:
        try:
            data["title"] = json.loads(f'"{m_title.group(1)}"')
        except json.JSONDecodeError:
            data["title"] = m_title.group(1)
    m_arch = re.search(r"\barchived:\s*(true|false)\b", text)
    if m_arch:
        data["archived"] = m_arch.group(1) == "true"
    else:
        data["archived"] = False
    m_view = re.search(r"last_user_view_time:\s*\{\s*seconds:\s*(\d+)", text)
    if m_view:
        data["last_user_view_time"] = int(m_view.group(1))
    return data


def uri_to_path(uri: str) -> str:
    if uri.startswith("file://"):
        return urllib.parse.unquote(urllib.parse.urlparse(uri).path)
    return uri


def parse_workspace_uris(raw: str) -> list[str]:
    if not raw:
        return []
    try:
        items = json.loads(raw)
        if isinstance(items, list):
            return [uri_to_path(str(x)) for x in items if x]
    except json.JSONDecodeError:
        pass
    return [uri_to_path(raw)]


def strip_user_request_tags(text: str) -> str:
    m = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", text, re.S)
    return m.group(1).strip() if m else text.strip()


def extract_antigravity_turns(path: Path) -> list[dict[str, str]]:
    """Extract user inputs and visible assistant replies from transcript.jsonl."""
    turns: list[dict[str, str]] = []
    if not path.is_file():
        return turns
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            step_type = obj.get("type")
            content = obj.get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            if step_type == "USER_INPUT":
                text = strip_user_request_tags(content)
                if text:
                    turns.append({
                        "role": "user",
                        "created_at": str(obj.get("created_at", "")),
                        "text": text,
                    })
            elif step_type == "PLANNER_RESPONSE":
                turns.append({
                    "role": "assistant",
                    "created_at": str(obj.get("created_at", "")),
                    "text": content.strip(),
                })
    return turns


def _extract_claude_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                t = item.get("text", "")
                if isinstance(t, str) and t.strip():
                    parts.append(t.strip())
        return "\n".join(parts)
    return ""


def extract_claude_turns(path: Path) -> tuple[list[dict[str, str]], dict[str, Any]]:
    turns: list[dict[str, str]] = []
    meta: dict[str, Any] = {}
    if not path.is_file():
        return turns, meta
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not meta.get("workspace") and obj.get("cwd"):
                meta["workspace"] = str(obj["cwd"])
            if obj.get("timestamp"):
                meta["last_activity"] = str(obj["timestamp"])
            kind = obj.get("type")
            if kind not in ("user", "assistant"):
                continue
            msg = obj.get("message") or {}
            text = _extract_claude_text(msg.get("content", obj.get("content")))
            if text:
                turns.append({
                    "role": kind,
                    "created_at": str(obj.get("timestamp", "")),
                    "text": text,
                })
    if turns and not meta.get("title"):
        first_user = next((t["text"] for t in turns if t["role"] == "user"), "")
        meta["title"] = first_user.splitlines()[0][:80] if first_user else path.stem
    return turns, meta


def extract_codex_turns(path: Path) -> tuple[list[dict[str, str]], dict[str, Any]]:
    turns: list[dict[str, str]] = []
    meta: dict[str, Any] = {}
    if not path.is_file():
        return turns, meta
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("timestamp"):
                meta["last_activity"] = str(obj["timestamp"])
            payload = obj.get("payload") or {}
            if obj.get("type") == "session_meta" and isinstance(payload, dict):
                if payload.get("id"):
                    meta["id"] = str(payload["id"])
                if payload.get("cwd"):
                    meta["workspace"] = str(payload["cwd"])
            elif obj.get("type") == "response_item" and isinstance(payload, dict):
                role = payload.get("role")
                if role in ("user", "assistant"):
                    parts = []
                    for c in payload.get("content") or []:
                        if isinstance(c, dict) and isinstance(c.get("text"), str):
                            parts.append(c["text"].strip())
                    text = "\n".join(p for p in parts if p)
                    if text:
                        turns.append({
                            "role": role,
                            "created_at": str(obj.get("timestamp", "")),
                            "text": text,
                        })
    if turns and not meta.get("title"):
        first_user = next((t["text"] for t in turns if t["role"] == "user"), "")
        meta["title"] = first_user.splitlines()[0][:80] if first_user else path.stem
    return turns, meta


def slice_turns(
    turns: list[dict[str, str]],
    head_turns: int,
    tail_turns: int,
    max_chars: int,
) -> dict[str, Any]:
    total = len(turns)
    if total == 0:
        return {"total_turns": 0, "omitted_middle": 0, "turns": []}
    if total <= head_turns + tail_turns:
        selected = [(i, turns[i]) for i in range(total)]
        omitted = 0
    else:
        head_idx = list(range(min(head_turns, total)))
        tail_start = max(len(head_idx), total - tail_turns)
        tail_idx = list(range(tail_start, total))
        selected = [(i, turns[i]) for i in head_idx + tail_idx]
        omitted = tail_start - len(head_idx)

    per_turn_cap = max(200, max_chars // max(1, len(selected)))
    out: list[dict[str, Any]] = []
    used = 0
    for idx, t in selected:
        text = t["text"]
        if len(text) > per_turn_cap:
            text = text[: per_turn_cap - 15].rstrip() + " ...[truncated]"
        remaining = max_chars - used
        if remaining <= 40:
            break
        if len(text) > remaining:
            text = text[: remaining - 15].rstrip() + " ...[truncated]"
        out.append({"turn": idx, "role": t["role"], "created_at": t["created_at"], "text": text})
        used += len(text)
    return {"total_turns": total, "omitted_middle": omitted, "turns": out}


def find_gws() -> str | None:
    found = shutil.which("gws")
    if found:
        return found
    candidate = Path.home() / ".local" / "bin" / "gws"
    return str(candidate) if candidate.is_file() and os.access(candidate, os.X_OK) else None


def run_cmd(cmd: list[str], timeout: float = 10.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", str(exc)


def fetch_inbox_tasks(skip_gws: bool = False) -> tuple[str, list[dict[str, Any]]]:
    if skip_gws:
        return "skipped", []
    gws = find_gws()
    if not gws:
        return "gws_not_found", []
    rc, out, _ = run_cmd([gws, "tasks", "tasklists", "list"], timeout=12.0)
    if rc != 0:
        return "gws_error_or_unauthed", []
    try:
        lists = json.loads(out).get("items", [])
    except json.JSONDecodeError:
        return "gws_parse_error", []
    inbox_id = "@default"
    for item in lists:
        if str(item.get("title", "")).strip().lower() == "inbox":
            inbox_id = item.get("id", "@default")
            break
    params = json.dumps({"tasklist": inbox_id, "showCompleted": False})
    rc, out, _ = run_cmd([gws, "tasks", "tasks", "list", "--params", params], timeout=12.0)
    if rc != 0:
        return "gws_tasks_list_error", []
    try:
        items = json.loads(out).get("items", [])
    except json.JSONDecodeError:
        return "gws_parse_error", []
    return "ok", items if isinstance(items, list) else []


def match_inbox_tasks(tasks: list[dict[str, Any]], session_ids: str | list[str]) -> list[dict[str, str]]:
    if isinstance(session_ids, str):
        needles = [session_ids.lower()] if session_ids else []
    else:
        needles = [s.lower() for s in session_ids if s]
    if not needles:
        return []
    matches: list[dict[str, str]] = []
    for t in tasks:
        notes = str(t.get("notes", "")).lower()
        if any(needle in notes for needle in needles):
            matches.append({
                "id": str(t.get("id", "")),
                "title": str(t.get("title", "")),
                "due": str(t.get("due", "")),
            })
    return matches


def check_git_workspace(workspace: str, skip_gh: bool = False) -> dict[str, Any] | None:
    if not workspace:
        return None
    ws = Path(workspace)
    if not ws.is_dir():
        return {"workspace": workspace, "exists": False}
    rc, top, _ = run_cmd(["git", "-C", str(ws), "rev-parse", "--show-toplevel"], timeout=5.0)
    if rc != 0:
        return {"workspace": workspace, "exists": True, "is_git": False}
    repo_root = top.strip()
    _, branch_out, _ = run_cmd(["git", "-C", repo_root, "rev-parse", "--abbrev-ref", "HEAD"])
    branch = branch_out.strip()
    _, status_out, _ = run_cmd(["git", "-C", repo_root, "status", "--porcelain"])
    dirty_lines = [ln for ln in status_out.splitlines() if ln.strip()]
    rc_ahead, ahead_out, _ = run_cmd(["git", "-C", repo_root, "rev-list", "--count", "@{u}..HEAD"])
    ahead = int(ahead_out.strip()) if rc_ahead == 0 and ahead_out.strip().isdigit() else None

    open_prs: list[dict[str, Any]] = []
    pr_status = "skipped"
    if not skip_gh and branch and branch not in ("HEAD", "main", "master"):
        gh = shutil.which("gh")
        if gh:
            # Run inside repo_root so gh resolves the right remote.
            try:
                proc = subprocess.run(
                    [gh, "pr", "list", "--head", branch, "--state", "open", "--json", "number,title,url"],
                    cwd=repo_root,
                    capture_output=True,
                    text=True,
                    timeout=8.0,
                )
                if proc.returncode == 0:
                    pr_status = "ok"
                    parsed = json.loads(proc.stdout or "[]")
                    if isinstance(parsed, list):
                        open_prs = parsed
                else:
                    pr_status = "gh_error_or_unauthed"
            except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
                pr_status = "gh_error_or_unauthed"
        else:
            pr_status = "gh_not_found"

    return {
        "workspace": workspace,
        "repo_root": repo_root,
        "exists": True,
        "is_git": True,
        "branch": branch,
        "dirty": len(dirty_lines) > 0,
        "dirty_count": len(dirty_lines),
        "ahead_of_upstream": ahead,
        "open_prs": open_prs,
        "pr_check": pr_status,
    }


def check_open_handoffs(session_id: str, handoffs_dir: Path = DEFAULT_HANDOFFS_DIR) -> list[str]:
    if not session_id or not handoffs_dir.is_dir():
        return []
    short_id = session_id[:8].lower()
    full_id = session_id.lower()
    hits: list[str] = []
    for md in sorted(handoffs_dir.glob("*.md")):
        if md.name.endswith(".done.md"):
            continue
        done = md.with_name(md.name[:-3] + ".done.md")
        if done.exists():
            continue
        try:
            body = md.read_text(encoding="utf-8", errors="replace").lower()
        except OSError:
            continue
        if full_id in body or short_id in body:
            hits.append(md.name)
    return hits


def candidate_agy_dirs(primary: Path) -> list[Path]:
    dirs = [primary]
    t3_root = Path.home() / ".t3" / "userdata" / "providers" / "antigravity"
    if t3_root.is_dir():
        for p in sorted(t3_root.glob("*/antigravity-acp")):
            if p.is_dir() and p not in dirs:
                dirs.append(p)
    return dirs


def resolve_antigravity_target(app_data_dir: Path, target: str) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """Resolve UUID, prefix, or title substring against Antigravity local state (including T3 ACP dirs)."""
    records: dict[str, dict[str, Any]] = {}
    for data_dir in candidate_agy_dirs(app_data_dir):
        ann_dir = data_dir / "annotations"
        db_path = data_dir / "conversation_summaries.db"
        if ann_dir.is_dir():
            for p in sorted(ann_dir.glob("*.pbtxt")):
                cid = p.stem
                parsed = parse_pbtxt(p.read_text(encoding="utf-8", errors="replace"))
                records[cid] = {
                    "id": cid,
                    "title": parsed.get("title", ""),
                    "archived": parsed.get("archived", False),
                    "has_user_view": "last_user_view_time" in parsed,
                    "last_user_view_time": parsed.get("last_user_view_time"),
                    "workspace": "",
                    "last_modified_time": "",
                    "step_count": 0,
                    "status": "",
                    "data_dir": str(data_dir),
                }

        if db_path.is_file():
            con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            try:
                rows = con.execute(
                    "SELECT conversation_id, title, step_count, last_modified_time, "
                    "status, workspace_uris, nesting_depth FROM conversation_summaries"
                ).fetchall()
                for cid, title, steps, lmt, status, ws_uris, depth in rows:
                    rec = records.setdefault(
                        cid,
                        {
                            "id": cid,
                            "title": title or "",
                            "archived": False,
                            "has_user_view": False,
                            "last_user_view_time": None,
                            "workspace": "",
                            "last_modified_time": "",
                            "step_count": 0,
                            "status": "",
                            "data_dir": str(data_dir),
                        },
                    )
                    if not rec["title"] and title:
                        rec["title"] = title
                    rec["step_count"] = steps or 0
                    rec["last_modified_time"] = str(lmt or "")
                    rec["status"] = str(status or "")
                    rec["nesting_depth"] = depth or 0
                    rec.setdefault("data_dir", str(data_dir))
                    ws_list = parse_workspace_uris(ws_uris or "")
                    if ws_list:
                        rec["workspace"] = ws_list[0]
            finally:
                con.close()

    needle = target.strip().lower()
    if target in records:
        return records[target], []
    prefix_hits = [r for cid, r in records.items() if cid.lower().startswith(needle)]
    if len(prefix_hits) == 1:
        return prefix_hits[0], []
    if len(prefix_hits) > 1:
        return None, [{"id": r["id"], "title": r["title"]} for r in prefix_hits[:10]]
    title_hits = [r for r in records.values() if r["title"] and needle in r["title"].lower()]
    if len(title_hits) == 1:
        return title_hits[0], []
    if len(title_hits) > 1:
        return None, [{"id": r["id"], "title": r["title"]} for r in title_hits[:10]]
    # Direct brain folder match across standalone + T3 ACP data dirs.
    for data_dir in candidate_agy_dirs(app_data_dir):
        transcript = data_dir / "brain" / target / ".system_generated" / "logs" / "transcript.jsonl"
        if transcript.is_file():
            return {
                "id": target,
                "title": "",
                "archived": False,
                "workspace": "",
                "last_modified_time": "",
                "data_dir": str(data_dir),
            }, []
    return None, []


def resolve_claude_target(claude_dir: Path, target: str) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    if not claude_dir.is_dir():
        return None, []
    needle = target.strip().lower()
    files = sorted(claude_dir.glob("*/*.jsonl"))
    exact = [f for f in files if f.stem.lower() == needle]
    hits = exact or [f for f in files if f.stem.lower().startswith(needle)]
    if len(hits) == 1:
        return {"id": hits[0].stem, "path": hits[0]}, []
    if len(hits) > 1:
        return None, [{"id": f.stem, "title": f.parent.name} for f in hits[:10]]
    return None, []


def resolve_codex_target(codex_dir: Path, target: str) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    if not codex_dir.is_dir():
        return None, []
    needle = target.strip().lower()
    files = sorted(codex_dir.glob("*/*/*/rollout-*.jsonl"))
    hits = [f for f in files if needle in f.stem.lower()]
    if len(hits) == 1:
        return {"id": hits[0].stem, "path": hits[0]}, []
    if len(hits) > 1:
        return None, [{"id": f.stem, "title": f.name} for f in hits[:10]]
    return None, []


def detect_harness(requested: str, app_data_dir: Path, claude_dir: Path, codex_dir: Path) -> str:
    if requested != "auto":
        return requested
    if app_data_dir.is_dir():
        return "antigravity"
    if claude_dir.is_dir():
        return "claude-code"
    if codex_dir.is_dir():
        return "codex"
    return "antigravity"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect a conversation and run repo/task reality checks.")
    parser.add_argument("target", nargs="?", help="Conversation ID, prefix, or title substring (omit with --checks-only).")
    parser.add_argument("--checks-only", action="store_true", help="Skip transcript extraction; run reality checks only.")
    parser.add_argument("--conversation", default="", help="Conversation ID when using --checks-only.")
    parser.add_argument("--thread-id", default="", help="Optional harness thread ID (e.g. T3CODE_THREAD_ID) to match in Inbox.")
    parser.add_argument("--workspace", default="", help="Workspace directory for git/PR checks.")
    parser.add_argument("--harness", choices=("auto", "antigravity", "claude-code", "codex"), default="auto")
    parser.add_argument("--app-data-dir", default=str(DEFAULT_AGY_DIR))
    parser.add_argument("--claude-dir", default=str(DEFAULT_CLAUDE_DIR))
    parser.add_argument("--codex-dir", default=str(DEFAULT_CODEX_DIR))
    parser.add_argument("--handoffs-dir", default=str(DEFAULT_HANDOFFS_DIR))
    parser.add_argument("--head-turns", type=int, default=3)
    parser.add_argument("--tail-turns", type=int, default=6)
    parser.add_argument("--max-chars", type=int, default=6000)
    parser.add_argument("--skip-gws", action="store_true")
    parser.add_argument("--skip-gh", action="store_true")
    opts = parser.parse_args(argv)

    app_data_dir = Path(opts.app_data_dir).expanduser()
    claude_dir = Path(opts.claude_dir).expanduser()
    codex_dir = Path(opts.codex_dir).expanduser()
    handoffs_dir = Path(opts.handoffs_dir).expanduser()
    harness = detect_harness(opts.harness, app_data_dir, claude_dir, codex_dir)

    session_id = opts.conversation or (opts.target or "")
    workspace = opts.workspace
    result: dict[str, Any] = {"harness": harness}

    if not opts.checks_only:
        if not opts.target:
            parser.error("Provide a target ID/title, or pass --checks-only for the current thread.")
        if harness == "antigravity":
            rec, ambiguous = resolve_antigravity_target(app_data_dir, opts.target)
            if ambiguous:
                print(json.dumps({"error": "ambiguous_target", "matches": ambiguous}, indent=2))
                return 2
            if not rec:
                print(json.dumps({"error": "not_found", "target": opts.target, "harness": harness}, indent=2))
                return 1
            session_id = rec["id"]
            workspace = workspace or rec.get("workspace", "")
            rec_dir = Path(rec.get("data_dir") or app_data_dir)
            transcript = rec_dir / "brain" / session_id / ".system_generated" / "logs" / "transcript.jsonl"
            turns = extract_antigravity_turns(transcript)
            result.update({
                "id": session_id,
                "title": rec.get("title", ""),
                "link": f"[{rec.get('title') or session_id}](conversation://{session_id})",
                "archived": rec.get("archived", False),
                "last_activity": rec.get("last_modified_time", ""),
                "step_count": rec.get("step_count", 0),
                "transcript_path": str(transcript) if transcript.is_file() else None,
                "excerpt": slice_turns(turns, opts.head_turns, opts.tail_turns, opts.max_chars),
            })
        elif harness == "claude-code":
            rec, ambiguous = resolve_claude_target(claude_dir, opts.target)
            if ambiguous:
                print(json.dumps({"error": "ambiguous_target", "matches": ambiguous}, indent=2))
                return 2
            if not rec:
                print(json.dumps({"error": "not_found", "target": opts.target, "harness": harness}, indent=2))
                return 1
            turns, meta = extract_claude_turns(rec["path"])
            session_id = rec["id"]
            workspace = workspace or meta.get("workspace", "")
            result.update({
                "id": session_id,
                "title": meta.get("title", session_id),
                "link": f"{meta.get('title', session_id)} (`{session_id}`)",
                "last_activity": meta.get("last_activity", ""),
                "transcript_path": str(rec["path"]),
                "excerpt": slice_turns(turns, opts.head_turns, opts.tail_turns, opts.max_chars),
            })
        else:
            rec, ambiguous = resolve_codex_target(codex_dir, opts.target)
            if ambiguous:
                print(json.dumps({"error": "ambiguous_target", "matches": ambiguous}, indent=2))
                return 2
            if not rec:
                print(json.dumps({"error": "not_found", "target": opts.target, "harness": harness}, indent=2))
                return 1
            turns, meta = extract_codex_turns(rec["path"])
            session_id = meta.get("id", rec["id"])
            workspace = workspace or meta.get("workspace", "")
            result.update({
                "id": session_id,
                "title": meta.get("title", session_id),
                "link": f"{meta.get('title', session_id)} (`{session_id}`)",
                "last_activity": meta.get("last_activity", ""),
                "transcript_path": str(rec["path"]),
                "excerpt": slice_turns(turns, opts.head_turns, opts.tail_turns, opts.max_chars),
            })
    else:
        result["id"] = session_id
        if harness == "antigravity" and session_id:
            rec, _ = resolve_antigravity_target(app_data_dir, session_id)
            if rec:
                result["title"] = rec.get("title", "")
                result["link"] = f"[{rec.get('title') or session_id}](conversation://{session_id})"
                workspace = workspace or rec.get("workspace", "")

    inbox_status, inbox_tasks = fetch_inbox_tasks(skip_gws=opts.skip_gws)
    candidate_ids = [session_id, opts.thread_id or os.environ.get("T3CODE_THREAD_ID", "")]
    result["reality_checks"] = {
        "git": check_git_workspace(workspace, skip_gh=opts.skip_gh) if workspace else None,
        "inbox_status": inbox_status,
        "existing_inbox_tasks": match_inbox_tasks(inbox_tasks, candidate_ids),
        "open_handoffs": check_open_handoffs(session_id, handoffs_dir),
    }
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
