#!/usr/bin/env python3
"""Unit tests for inspect_thread.py."""

from __future__ import annotations

import io
import json
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import inspect_thread as it


class TestInspectThread(unittest.TestCase):
    def test_parse_pbtxt_handles_quotes_and_archive_flags(self) -> None:
        raw = (
            'title:"Fix \\"Auth\\" Bug" archived:true '
            "archival_status_timestamp:{seconds:1700000000 nanos:0} "
            "last_user_view_time:{seconds:1700000100 nanos:0}"
        )
        parsed = it.parse_pbtxt(raw)
        self.assertEqual(parsed["title"], 'Fix "Auth" Bug')
        self.assertTrue(parsed["archived"])
        self.assertEqual(parsed["last_user_view_time"], 1700000100)

        unarchived = it.parse_pbtxt('title:"Still Open" archived:false')
        self.assertFalse(unarchived["archived"])
        self.assertNotIn("last_user_view_time", unarchived)

    def test_extract_antigravity_turns_and_slice(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "transcript.jsonl"
            lines = [
                json.dumps({"type": "USER_INPUT", "content": "<USER_REQUEST>\nGoal 1\n</USER_REQUEST>", "created_at": "t1"}),
                json.dumps({"type": "PLANNER_RESPONSE", "tool_calls": [{"name": "run"}], "thinking": "skip me"}),
                json.dumps({"type": "GENERIC", "content": "tool output noise"}),
                json.dumps({"type": "PLANNER_RESPONSE", "content": "Answer 1", "created_at": "t2"}),
                "{corrupt json line",
                json.dumps({"type": "USER_INPUT", "content": "Middle question", "created_at": "t3"}),
                json.dumps({"type": "PLANNER_RESPONSE", "content": "Middle answer", "created_at": "t4"}),
                json.dumps({"type": "USER_INPUT", "content": "Final question", "created_at": "t5"}),
                json.dumps({"type": "PLANNER_RESPONSE", "content": "Final answer", "created_at": "t6"}),
            ]
            p.write_text("\n".join(lines) + "\n", encoding="utf-8")
            turns = it.extract_antigravity_turns(p)
            self.assertEqual(len(turns), 6)
            self.assertEqual(turns[0]["text"], "Goal 1")
            self.assertEqual(turns[-1]["text"], "Final answer")

            sliced = it.slice_turns(turns, head_turns=2, tail_turns=2, max_chars=2000)
            self.assertEqual(sliced["total_turns"], 6)
            self.assertEqual(sliced["omitted_middle"], 2)
            self.assertEqual([t["turn"] for t in sliced["turns"]], [0, 1, 4, 5])

    def test_resolve_and_end_to_end_antigravity_with_git_dirty(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / "repo"
            repo.mkdir()
            subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
            (repo / "a.txt").write_text("hi\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "a.txt"], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
            (repo / "dirty.txt").write_text("uncommitted\n", encoding="utf-8")

            app_dir = root / "agy"
            cid = "11111111-2222-3333-4444-555555555555"
            (app_dir / "annotations").mkdir(parents=True)
            (app_dir / "annotations" / f"{cid}.pbtxt").write_text(
                'title:"Sample Repo Work" last_user_view_time:{seconds:1700000000 nanos:0}',
                encoding="utf-8",
            )
            con = sqlite3.connect(app_dir / "conversation_summaries.db")
            con.execute(
                "CREATE TABLE conversation_summaries ("
                "conversation_id TEXT, title TEXT, step_count INT, last_modified_time TEXT, "
                "status TEXT, workspace_uris TEXT, nesting_depth INT)"
            )
            con.execute(
                "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?)",
                (cid, "Sample Repo Work", 4, "2026-12-01 00:00:00+00:00", "", json.dumps([f"file://{repo}"]), 0),
            )
            con.commit()
            con.close()

            tpath = app_dir / "brain" / cid / ".system_generated" / "logs" / "transcript.jsonl"
            tpath.parent.mkdir(parents=True)
            tpath.write_text(
                json.dumps({"type": "USER_INPUT", "content": "Fix parser"}) + "\n"
                + json.dumps({"type": "PLANNER_RESPONSE", "content": "Started fix, need tests"}) + "\n",
                encoding="utf-8",
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = it.main([
                    "--app-data-dir", str(app_dir),
                    "--handoffs-dir", str(root / "no-handoffs"),
                    "--skip-gws", "--skip-gh",
                    "Sample Repo",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["id"], cid)
            self.assertEqual(payload["link"], f"[Sample Repo Work](conversation://{cid})")
            self.assertTrue(payload["reality_checks"]["git"]["dirty"])
            self.assertEqual(payload["reality_checks"]["git"]["dirty_count"], 1)
            self.assertEqual(payload["excerpt"]["total_turns"], 2)

    def test_inbox_task_matching_and_claude_fallback(self) -> None:
        tasks = [
            {"id": "t1", "title": "Merge PR #4", "notes": "Branch fix\nsource: antigravity/aaaa-1111"},
            {"id": "t2", "title": "Other", "notes": "unrelated"},
        ]
        matched = it.match_inbox_tasks(tasks, "aaaa-1111")
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["id"], "t1")

        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td) / "projects" / "my-proj"
            cdir.mkdir(parents=True)
            sess = cdir / "sess-9999.jsonl"
            sess.write_text(
                json.dumps({"type": "user", "cwd": str(td), "timestamp": "2026-12-01T00:00:00Z",
                            "message": {"content": [{"type": "text", "text": "Debug build"}]}}) + "\n"
                + json.dumps({"type": "assistant", "timestamp": "2026-12-01T00:01:00Z",
                              "message": {"content": [{"type": "text", "text": "Build passes now."}]}}) + "\n",
                encoding="utf-8",
            )
            turns, meta = it.extract_claude_turns(sess)
            self.assertEqual(len(turns), 2)
            self.assertEqual(meta["title"], "Debug build")


if __name__ == "__main__":
    unittest.main()
