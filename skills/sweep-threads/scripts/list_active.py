#!/usr/bin/env python3
"""Enumerate active coding-agent threads with shared git/PR/Inbox checks.

Python 3 stdlib only. Primary source is Antigravity's native annotations and
conversation summaries DB (filtering out archived threads, subagents, headless
eval/test runs, and actively running sessions), with native fallbacks for
Claude Code and Codex JSONL logs.

Usage:
  list_active.py [--harness auto|antigravity|claude-code|codex]
                 [--exclude ID ...] [--min-age-hours 24] [--limit 30]
                 [--head-turns 2] [--tail-turns 5] [--max-chars 3500]
                 [--no-excerpts] [--skip-gws] [--skip-gh]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.parse
from pathlib import Path
from typing import Any

DEFAULT_AGY_DIR = Path.home() / ".gemini" / "antigravity-cli"
DEFAULT_CLAUDE_DIR = Path.home() / ".claude" / "projects"
DEFAULT_CODEX_DIR = Path.home() / ".codex" / "sessions"
DEFAULT_HANDOFFS_DIR = Path.home() / ".local" / "share" / "pregravity" / "handoffs"
RUNNING_RECENCY_SEC = 900  # Only treat RUNNING status as live if touched within 15m.


def parse_pbtxt(text: str) -> dict[str, Any]:
    data: dict[str, Any] = {}
    m_title = re.search(r'title:\s*"((?:[^"\\]|\\.)*)"', text)
    if m_title:
        try:
            data["title"] = json.loads(f'"{m_title.group(1)}"')
        except json.JSONDecodeError:
            data["title"] = m_title.group(1)
    m_arch = re.search(r"\barchived:\s*(true|false)\b", text)
    data["archived"] = (m_arch.group(1) == "true") if m_arch else False
    m_view = re.search(r"last_user_view_time:\s*\{\s*seconds:\s*(\d+)", text)
    if m_view:
        data["last_user_view_time"] = int(m_view.group(1))
    return data


def parse_timestamp(raw: str) -> float | None:
    """Parse ISO-8601 or Go/SQLite timestamp strings (with arbitrary frac digits)."""
    if not raw:
        return None
    s = raw.strip().replace(" ", "T")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    # Normalize fractional seconds to 6 digits for Python < 3.11 compatibility.
    s = re.sub(r"\.(\d+)", lambda m: "." + (m.group(1) + "000000")[:6], s)
    try:
        parsed = dt.datetime.fromisoformat(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.timestamp()
    except ValueError:
        return None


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
                    turns.append({"role": "user", "created_at": str(obj.get("created_at", "")), "text": text})
            elif step_type == "PLANNER_RESPONSE":
                turns.append({"role": "assistant", "created_at": str(obj.get("created_at", "")), "text": content.strip()})
    return turns


def _extract_claude_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [
            item["text"].strip()
            for item in content
            if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str) and item["text"].strip()
        ]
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
                turns.append({"role": kind, "created_at": str(obj.get("timestamp", "")), "text": text})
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
                    parts = [
                        c["text"].strip()
                        for c in (payload.get("content") or [])
                        if isinstance(c, dict) and isinstance(c.get("text"), str) and c["text"].strip()
                    ]
                    if parts:
                        turns.append({"role": role, "created_at": str(obj.get("timestamp", "")), "text": "\n".join(parts)})
    first_user = next((t["text"] for t in turns if t["role"] == "user"), "")
    meta["title"] = first_user.splitlines()[0][:80] if first_user else path.stem
    return turns, meta


def slice_turns(turns: list[dict[str, str]], head_turns: int, tail_turns: int, max_chars: int) -> dict[str, Any]:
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

    per_turn_cap = max(180, max_chars // max(1, len(selected)))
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


def run_cmd(cmd: list[str], cwd: str | None = None, timeout: float = 10.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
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


def match_inbox_tasks(tasks: list[dict[str, Any]], session_id: str) -> list[dict[str, str]]:
    if not session_id:
        return []
    needle = session_id.lower()
    return [
        {"id": str(t.get("id", "")), "title": str(t.get("title", "")), "due": str(t.get("due", ""))}
        for t in tasks
        if needle in str(t.get("notes", "")).lower()
    ]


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
            rc_pr, pr_out, _ = run_cmd(
                [gh, "pr", "list", "--head", branch, "--state", "open", "--json", "number,title,url"],
                cwd=repo_root,
                timeout=8.0,
            )
            if rc_pr == 0:
                pr_status = "ok"
                try:
                    parsed = json.loads(pr_out or "[]")
                    if isinstance(parsed, list):
                        open_prs = parsed
                except json.JSONDecodeError:
                    pr_status = "gh_parse_error"
            else:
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


def load_open_handoffs(handoffs_dir: Path) -> list[tuple[str, str]]:
    if not handoffs_dir.is_dir():
        return []
    out: list[tuple[str, str]] = []
    for md in sorted(handoffs_dir.glob("*.md")):
        if md.name.endswith(".done.md"):
            continue
        if md.with_name(md.name[:-3] + ".done.md").exists():
            continue
        try:
            out.append((md.name, md.read_text(encoding="utf-8", errors="replace").lower()))
        except OSError:
            continue
    return out


def match_handoffs(handoffs: list[tuple[str, str]], session_id: str) -> list[str]:
    if not session_id or not handoffs:
        return []
    full_id = session_id.lower()
    short_id = full_id[:8]
    return [name for name, body in handoffs if full_id in body or short_id in body]


def detect_harness(requested: str, app_data_dir: Path, claude_dir: Path, codex_dir: Path) -> str:
    if requested != "auto":
        return requested
    if (app_data_dir / "annotations").is_dir():
        return "antigravity"
    if claude_dir.is_dir():
        return "claude-code"
    if codex_dir.is_dir():
        return "codex"
    return "antigravity"


def collect_antigravity(
    app_data_dir: Path,
    now_ts: float,
    excluded: set[str],
    min_age_hours: float,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    ann_dir = app_data_dir / "annotations"
    db_path = app_data_dir / "conversation_summaries.db"
    db_rows: dict[str, dict[str, Any]] = {}
    if db_path.is_file():
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            for cid, title, steps, lmt, status, ws_uris, depth in con.execute(
                "SELECT conversation_id, title, step_count, last_modified_time, "
                "status, workspace_uris, nesting_depth FROM conversation_summaries"
            ).fetchall():
                ws_list = parse_workspace_uris(ws_uris or "")
                db_rows[cid] = {
                    "title": title or "",
                    "step_count": steps or 0,
                    "last_modified_time": str(lmt or ""),
                    "status": str(status or ""),
                    "workspace": ws_list[0] if ws_list else "",
                    "nesting_depth": depth or 0,
                }
        finally:
            con.close()

    skipped = {"archived": 0, "no_user_view": 0, "subagent": 0, "excluded": 0, "running": 0, "too_recent": 0}
    candidates: list[dict[str, Any]] = []

    if not ann_dir.is_dir():
        return candidates, skipped

    for p in sorted(ann_dir.glob("*.pbtxt")):
        cid = p.stem
        parsed = parse_pbtxt(p.read_text(encoding="utf-8", errors="replace"))
        if parsed.get("archived"):
            skipped["archived"] += 1
            continue
        if "last_user_view_time" not in parsed:
            skipped["no_user_view"] += 1
            continue
        db = db_rows.get(cid, {})
        if db.get("nesting_depth", 0) > 0:
            skipped["subagent"] += 1
            continue
        if cid in excluded:
            skipped["excluded"] += 1
            continue

        transcript = app_data_dir / "brain" / cid / ".system_generated" / "logs" / "transcript.jsonl"
        lmt_ts = parse_timestamp(db.get("last_modified_time", ""))
        view_ts = float(parsed["last_user_view_time"])
        file_ts = transcript.stat().st_mtime if transcript.is_file() else 0.0
        # Use conversation modification time (falling back to transcript/view) for staleness.
        activity_ts = lmt_ts or file_ts or view_ts
        age_sec = max(0.0, now_ts - activity_ts)

        if db.get("status") == "CASCADE_RUN_STATUS_RUNNING" and age_sec < RUNNING_RECENCY_SEC:
            skipped["running"] += 1
            continue

        age_hours = round(age_sec / 3600.0, 1)
        if min_age_hours > 0 and age_hours < min_age_hours:
            skipped["too_recent"] += 1
            continue

        title = parsed.get("title") or db.get("title") or cid
        iso_activity = dt.datetime.fromtimestamp(activity_ts, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        candidates.append({
            "id": cid,
            "title": title,
            "link": f"[{title}](conversation://{cid})",
            "last_activity": iso_activity,
            "age_hours": age_hours,
            "step_count": db.get("step_count", 0),
            "workspace": db.get("workspace", ""),
            "transcript_path": str(transcript) if transcript.is_file() else None,
        })

    # Stalest threads first so --limit surfaces oldest candidates.
    candidates.sort(key=lambda c: c["age_hours"], reverse=True)
    return candidates, skipped


def collect_jsonl_harness(
    harness: str,
    root_dir: Path,
    now_ts: float,
    excluded: set[str],
    min_age_hours: float,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    skipped = {"excluded": 0, "too_recent": 0}
    candidates: list[dict[str, Any]] = []
    if not root_dir.is_dir():
        return candidates, skipped

    pattern = "*/*.jsonl" if harness == "claude-code" else "*/*/*/rollout-*.jsonl"
    for f in sorted(root_dir.glob(pattern)):
        cid = f.stem
        if cid in excluded:
            skipped["excluded"] += 1
            continue
        mtime = f.stat().st_mtime
        age_hours = round(max(0.0, now_ts - mtime) / 3600.0, 1)
        if min_age_hours > 0 and age_hours < min_age_hours:
            skipped["too_recent"] += 1
            continue
        turns, meta = extract_claude_turns(f) if harness == "claude-code" else extract_codex_turns(f)
        cid = meta.get("id", cid)
        if cid in excluded:
            skipped["excluded"] += 1
            continue
        title = meta.get("title", cid)
        iso_activity = dt.datetime.fromtimestamp(mtime, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        candidates.append({
            "id": cid,
            "title": title,
            "link": f"{title} (`{cid}`)",
            "last_activity": iso_activity,
            "age_hours": age_hours,
            "step_count": len(turns),
            "workspace": meta.get("workspace", ""),
            "transcript_path": str(f),
            "_turns": turns,
        })
    candidates.sort(key=lambda c: c["age_hours"], reverse=True)
    return candidates, skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="List active conversations with repo/task reality checks.")
    parser.add_argument("--harness", choices=("auto", "antigravity", "claude-code", "codex"), default="auto")
    parser.add_argument("--app-data-dir", default=str(DEFAULT_AGY_DIR))
    parser.add_argument("--claude-dir", default=str(DEFAULT_CLAUDE_DIR))
    parser.add_argument("--codex-dir", default=str(DEFAULT_CODEX_DIR))
    parser.add_argument("--handoffs-dir", default=str(DEFAULT_HANDOFFS_DIR))
    parser.add_argument("--exclude", action="append", default=[], help="Conversation ID to exclude (repeatable).")
    parser.add_argument("--min-age-hours", type=float, default=24.0)
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--head-turns", type=int, default=2)
    parser.add_argument("--tail-turns", type=int, default=5)
    parser.add_argument("--max-chars", type=int, default=3500)
    parser.add_argument("--no-excerpts", action="store_true")
    parser.add_argument("--skip-gws", action="store_true")
    parser.add_argument("--skip-gh", action="store_true")
    parser.add_argument("--now", type=float, default=None, help="Override current unix time (for tests).")
    opts = parser.parse_args(argv)

    now_ts = opts.now if opts.now is not None else time.time()
    app_data_dir = Path(opts.app_data_dir).expanduser()
    claude_dir = Path(opts.claude_dir).expanduser()
    codex_dir = Path(opts.codex_dir).expanduser()
    handoffs_dir = Path(opts.handoffs_dir).expanduser()
    harness = detect_harness(opts.harness, app_data_dir, claude_dir, codex_dir)
    excluded = set(opts.exclude)

    if harness == "antigravity":
        candidates, skipped = collect_antigravity(app_data_dir, now_ts, excluded, opts.min_age_hours)
    elif harness == "claude-code":
        candidates, skipped = collect_jsonl_harness("claude-code", claude_dir, now_ts, excluded, opts.min_age_hours)
    else:
        candidates, skipped = collect_jsonl_harness("codex", codex_dir, now_ts, excluded, opts.min_age_hours)

    total_candidates = len(candidates)
    if opts.limit > 0:
        candidates = candidates[: opts.limit]

    inbox_status, inbox_tasks = fetch_inbox_tasks(skip_gws=opts.skip_gws)
    handoffs = load_open_handoffs(handoffs_dir)
    git_cache: dict[str, dict[str, Any] | None] = {}

    for c in candidates:
        ws = c.get("workspace", "")
        if ws and ws not in git_cache:
            git_cache[ws] = check_git_workspace(ws, skip_gh=opts.skip_gh)
        c["git"] = git_cache.get(ws) if ws else None
        c["existing_inbox_tasks"] = match_inbox_tasks(inbox_tasks, c["id"])
        c["open_handoffs"] = match_handoffs(handoffs, c["id"])
        cached_turns = c.pop("_turns", None)
        if not opts.no_excerpts:
            if cached_turns is not None:
                turns = cached_turns
            elif harness == "antigravity" and c.get("transcript_path"):
                turns = extract_antigravity_turns(Path(c["transcript_path"]))
            else:
                turns = []
            c["excerpt"] = slice_turns(turns, opts.head_turns, opts.tail_turns, opts.max_chars)

    payload = {
        "harness": harness,
        "min_age_hours": opts.min_age_hours,
        "total_candidates": total_candidates,
        "returned": len(candidates),
        "skipped": skipped,
        "inbox_status": inbox_status,
        "candidates": candidates,
    }
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
