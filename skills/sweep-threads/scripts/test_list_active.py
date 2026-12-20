#!/usr/bin/env python3
"""Unit tests for list_active.py."""

from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import list_active as la


class TestListActive(unittest.TestCase):
    def test_parse_timestamp_handles_go_nanoseconds(self) -> None:
        ts = la.parse_timestamp("2026-12-09 09:31:09.84880784+00:00")
        self.assertIsNotNone(ts)
        ts2 = la.parse_timestamp("2026-12-09T09:31:09Z")
        self.assertIsNotNone(ts2)
        self.assertAlmostEqual(ts, ts2 + 0.848807, places=3)

    def test_filters_archived_no_view_subagent_running_recent_and_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            app = root / "agy"
            ann = app / "annotations"
            ann.mkdir(parents=True)

            # Fixed "now": 2026-12-20 00:00:00 UTC -> 1797724800
            now_ts = la.parse_timestamp("2026-12-20T00:00:00Z")
            assert now_ts is not None

            def add_ann(cid: str, body: str) -> None:
                (ann / f"{cid}.pbtxt").write_text(body, encoding="utf-8")

            def add_transcript(cid: str, user_msg: str, reply: str) -> None:
                tp = app / "brain" / cid / ".system_generated" / "logs" / "transcript.jsonl"
                tp.parent.mkdir(parents=True, exist_ok=True)
                tp.write_text(
                    json.dumps({"type": "USER_INPUT", "content": f"<USER_REQUEST>{user_msg}</USER_REQUEST>"}) + "\n"
                    + json.dumps({"type": "PLANNER_RESPONSE", "content": reply}) + "\n",
                    encoding="utf-8",
                )

            # 1. Old active candidate (should be returned)
            add_ann("old-1", 'title:"Old Research" last_user_view_time:{seconds:1797000000 nanos:0}')
            add_transcript("old-1", "Compare monitors", "Pick Dell U2723QE.")
            # 2. Stale stuck RUNNING (>15m ago) WITH user view (should be returned, not blocked)
            add_ann("stuck-1", 'title:"Stale Thread" last_user_view_time:{seconds:1797100000 nanos:0}')
            add_transcript("stuck-1", "Check bug", "Waiting on test.")
            # 3. Live running (<15m ago -> skipped as running)
            add_ann("live-1", 'title:"Live Run" last_user_view_time:{seconds:1797724700 nanos:0}')
            # 4. Too recent (2h ago -> skipped as too_recent)
            add_ann("fresh-1", 'title:"Fresh Chat" last_user_view_time:{seconds:1797717600 nanos:0}')
            # 5. Archived -> skipped
            add_ann("arch-1", 'title:"Done" archived:true last_user_view_time:{seconds:1797000000 nanos:0}')
            # 6. Headless ACP (no last_user_view_time) -> skipped
            add_ann("acp-1", 'title:"ACP Test"')
            # 7. Excluded current conversation -> skipped
            add_ann("cur-1", 'title:"Current Sweep" last_user_view_time:{seconds:1797000000 nanos:0}')
            # 8. Subagent -> skipped
            add_ann("sub-1", 'title:"Worker" last_user_view_time:{seconds:1797000000 nanos:0}')

            con = sqlite3.connect(app / "conversation_summaries.db")
            con.execute(
                "CREATE TABLE conversation_summaries ("
                "conversation_id TEXT, title TEXT, step_count INT, last_modified_time TEXT, "
                "status TEXT, workspace_uris TEXT, nesting_depth INT)"
            )
            rows = [
                ("old-1", "Old Research", 4, "2026-12-10 00:00:00+00:00", "", "", 0),
                ("stuck-1", "Stale Thread", 6, "2026-12-12 00:00:00+00:00", "CASCADE_RUN_STATUS_RUNNING", "", 0),
                ("live-1", "Live Run", 2, "2026-12-19 23:55:00+00:00", "CASCADE_RUN_STATUS_RUNNING", "", 0),
                ("fresh-1", "Fresh Chat", 2, "2026-12-19 22:00:00+00:00", "", "", 0),
                ("arch-1", "Done", 2, "2026-12-01 00:00:00+00:00", "", "", 0),
                ("acp-1", "ACP Test", 2, "2026-12-11 00:00:00+00:00", "", "", 0),
                ("cur-1", "Current Sweep", 2, "2026-12-10 00:00:00+00:00", "", "", 0),
                ("sub-1", "Worker", 2, "2026-12-10 00:00:00+00:00", "", "", 1),
            ]
            con.executemany("INSERT INTO conversation_summaries VALUES (?,?,?,?,?,?,?)", rows)
            con.commit()
            con.close()

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = la.main([
                    "--app-data-dir", str(app),
                    "--handoffs-dir", str(root / "none"),
                    "--exclude", "cur-1",
                    "--min-age-hours", "24",
                    "--now", str(now_ts),
                    "--skip-gws", "--skip-gh",
                ])
            self.assertEqual(rc, 0)
            data = json.loads(buf.getvalue())
            self.assertEqual(data["harness"], "antigravity")
            self.assertEqual([c["id"] for c in data["candidates"]], ["old-1", "stuck-1"])
            self.assertEqual(data["candidates"][0]["link"], "[Old Research](conversation://old-1)")
            self.assertEqual(data["candidates"][0]["excerpt"]["turns"][0]["text"], "Compare monitors")
            self.assertEqual(data["skipped"], {
                "archived": 1,
                "no_user_view": 1,
                "subagent": 1,
                "excluded": 1,
                "running": 1,
                "too_recent": 1,
            })

    def test_claude_code_fallback_when_antigravity_missing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cdir = root / "claude_projects" / "proj-a"
            cdir.mkdir(parents=True)
            sess = cdir / "abc-123.jsonl"
            sess.write_text(
                json.dumps({"type": "user", "cwd": str(root), "timestamp": "2026-12-01T00:00:00Z",
                            "message": {"content": "Fix flaky test"}}) + "\n",
                encoding="utf-8",
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = la.main([
                    "--app-data-dir", str(root / "no-agy"),
                    "--claude-dir", str(root / "claude_projects"),
                    "--handoffs-dir", str(root / "none"),
                    "--min-age-hours", "0",
                    "--skip-gws", "--skip-gh",
                ])
            self.assertEqual(rc, 0)
            data = json.loads(buf.getvalue())
            self.assertEqual(data["harness"], "claude-code")
            self.assertEqual(len(data["candidates"]), 1)
            self.assertEqual(data["candidates"][0]["id"], "abc-123")


if __name__ == "__main__":
    unittest.main()
