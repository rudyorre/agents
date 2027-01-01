---
name: sweep-threads
description: >-
  Audit all active coding-agent conversations to find dead, stalled, or
  finishable threads, capture remaining action items to Google Tasks or distill
  research to Google Docs, and list clickable shortcuts to archive them. Use
  when the user asks to sweep open threads, find dead conversations, clean up
  old chats, or triage all active threads at once.
---

# Sweep Active Threads

Audit all open conversations in one pass using the `thread-tldr` rubric,
capture anything worth keeping to Google Tasks or Google Docs, and hand back
direct shortcuts to archive finished threads.

## When to use

- The user wants to audit **all** active/open conversations, find dead threads,
  or clean up accumulated chats.
- For **one** specific thread (or the current conversation), use `thread-tldr`
  instead.

## Locating `scripts/list_active.py`

1. **Preferred:** Set `SKILL_DIR` to the parent directory of the `SKILL.md` path
   shown when your harness loaded this skill, and run
   `python3 "$SKILL_DIR/scripts/list_active.py" ...`.
2. **Fallback:** Check `.agents/skills/sweep-threads/scripts/list_active.py`,
   `~/.gemini/config/skills/sweep-threads/scripts/list_active.py`,
   `~/.claude/skills/sweep-threads/scripts/list_active.py`,
   `${CODEX_HOME:-$HOME/.codex}/skills/sweep-threads/scripts/list_active.py`,
   or `~/agents/skills/sweep-threads/scripts/list_active.py`.

## Steps

1. **Load the canonical rubric (`thread-tldr`)**
   - Read the sibling `thread-tldr` skill (`SKILL.md`) so the 4-state verdict
     definitions (`Active`, `Inactive — open items`, `Inactive — reference`,
     `Dead`), git/PR safety tie-breakers, and Task/Doc drafting conventions stay
     identical between single-thread and batch triage. If `thread-tldr` is not
     installed in this environment, apply those 4 states directly: `Active` (keep
     open), `Inactive — open items` (draft Google Tasks with a `source:` link
     or `<harness>/<id>`, then archive), `Inactive — reference` (draft 3–5
     Google Docs `.md` bullets with `(source: <url-or-harness/id>)`, then
     archive), `Dead` (completed, answered,
     or already tracked in Inbox — archive); never call a thread `Dead` when
     git is dirty or has unpushed commits or open PRs.

2. **Enumerate active threads + shared reality checks**
   - Run the collector once (always exclude the current conversation ID):
     ```bash
     python3 "$SKILL_DIR/scripts/list_active.py" \
       --exclude "<current-conversation-id>" \
       --min-age-hours 24
     ```
   - Pass `--min-age-hours 0` if the user explicitly asks to include recent
     threads from today.
   - The script automatically filters out archived threads, subagents, headless
     eval/test runs without user view history, and threads actively running
     right now, while pre-fetching Inbox `source:` matches and git/PR state once
     per repo.

3. **Evaluate candidates with `thread-tldr`'s rubric**
   - **≤ 5 candidates:** Evaluate directly from the returned excerpts and
     reality checks.
   - **> 5 candidates:** Fan out in parallel to lightweight subagents (`flash`
     model, 3–5 threads per subagent). Give each subagent the `thread-tldr`
     4-state rubric + safety tie-breaker and its slice of candidates, and have
     it return structured verdicts, 1-line TL;DRs, and drafted Tasks or Doc
     bullets.

4. **Present one numbered batch-triage report (never mutate before approval)**
   - Group candidates into 4 sections with continuous numbering (`1..N`):
     1. **Dead — ready to archive**
     2. **Inactive — open items** *(save to Google Tasks, then archive)*
     3. **Inactive — reference** *(distill to Google Docs, then archive)*
     4. **Active — keep open** *(brief list at the bottom for peace of mind)*
   - **Clickable shortcuts required:** On Antigravity, format every thread title
     as `[<Title>](conversation://<id>)` using the `link` from `list_active.py`
     so the user can jump straight into any thread from the sweep report.
   - For each row include: `#`, clickable thread link, age, 1-line TL;DR,
     warning badges (`dirty git`, `open PR`, `already in Inbox`, `open handoff`),
     and the exact proposed Task title/notes or 3–5 Doc takeaway bullets.
   - Also mention how many threads were skipped (e.g. recent `<24h` or actively
     running) so nothing feels silently dropped.
   - Invite shorthand batch approval, e.g. `"add tasks 4, 6; distill 7 to Notes.md; skip 5"`.

5. **Execute approved writes & return an archive shortcut list**
   - **Google Tasks:** Follow `google-tasks` conventions — resolve `"Inbox"` via
     `gws tasks tasklists list`, insert only approved tasks with the thread's
     `source:` link (or `<harness>/<id>` fallback), and report each title, list,
     and returned task `id`.
   - **Google Docs:** Follow `google-docs` conventions — list existing Drive
     `.md` files first if the user did not name a target doc, prefer native
     `.md`, verify `version` before and after editing, append under a clear
     `## Heading` with `(source: <url-or-harness/id>)`, and report filename,
     `id`,
     `webViewLink`, and diff summary.
   - **Ready to archive:** End with a compact checklist of clickable
     `[<Title>](conversation://<id>)` shortcuts for every `Dead` thread plus
     every thread whose tasks/notes were just saved, with a one-line archive
     shortcut reminder (`Cmd+Option+A` on macOS, `Ctrl+Alt+A` on Linux/Windows,
     or the sidebar archive button).

## Verify

- Current session and running threads were excluded; skipped-thread counts are
  reported.
- Every Antigravity thread in both the triage table and the final archive
  checklist uses a clickable `[<Title>](conversation://<id>)` link.
- No Google Task or Google Doc was written before explicit user approval, and
  every executed write reports the verified ID/link returned by `gws`.
