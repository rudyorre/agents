---
name: thread-tldr
description: >-
  Summarize one coding-agent conversation, check repo/task reality, and call
  whether it is active, has open items (Google Tasks), is reference (Google
  Docs), or is dead. Use only for a single thread ("TL;DR this thread", "where
  did we leave off", "can I close this chat", or one named thread) — never for
  sweeping all active conversations.
---

# Thread TL;DR & Triage

Summarize one conversation, verify real-world state (git, PRs, open Inbox tasks),
and call whether to keep it open, capture follow-ups, distill reference notes,
or archive it.

## When to use

- The user asks for a TL;DR, recap, or status of **this conversation** or **one
  specific past thread** (by ID or title).
- Do **not** use for sweeping all open/dead conversations at once — use
  `sweep-threads` for batch sweeps (which applies this skill's rubric to each
  thread).

## Locating `scripts/inspect_thread.py`

1. **Preferred:** Set `SKILL_DIR` to the parent directory of the `SKILL.md` path
   shown when your harness loaded this skill, and run
   `python3 "$SKILL_DIR/scripts/inspect_thread.py" ...`.
2. **Fallback:** Check `.agents/skills/thread-tldr/scripts/inspect_thread.py`,
   `~/.gemini/config/skills/thread-tldr/scripts/inspect_thread.py`,
   `~/.claude/skills/thread-tldr/scripts/inspect_thread.py`,
   `${CODEX_HOME:-$HOME/.codex}/skills/thread-tldr/scripts/inspect_thread.py`,
   or `~/agents/skills/thread-tldr/scripts/inspect_thread.py`.

## Steps

1. **Gather context + reality checks**
   - **Current conversation:** You already have the conversation in context. Run
     only the reality checks (skip transcript extraction):
     ```bash
     python3 "$SKILL_DIR/scripts/inspect_thread.py" --checks-only \
       [--conversation <id>] [--workspace <path>]
     ```
     Pass the conversation ID from your context when available, and the active
     workspace path if one is open.
   - **Past conversation (ID, prefix, or title):** Run the inspector to read
     compact head + tail turns from native session logs plus reality checks:
     ```bash
     python3 "$SKILL_DIR/scripts/inspect_thread.py" "<id-or-title>"
     ```
     If the excerpt looks ambiguous (for example, an important decision happened
     mid-thread), widen `--head-turns` / `--tail-turns` or inspect the
     `transcript_path` returned in the JSON output. If `reality_checks.git` is
     `null` because the session had no bound workspace, pass `--workspace <repo>`
     with `--checks-only` when the transcript references a local repo.

2. **Classify with the canonical 4-state verdict**

   | Verdict | Criteria | Default recommendation |
   | :--- | :--- | :--- |
   | **`Active`** | In-flight work: touched recently with open decisions, or active uncommitted changes / unpushed branch / open PR still being iterated on. | Keep open |
   | **`Inactive — open items`** | Thread is done or stalled, but 1–3 concrete follow-ups remain that are **not** already tracked in Google Tasks Inbox. | Save to Google Tasks, then archive |
   | **`Inactive — reference`** | Research, comparison, or brainstorm reached useful conclusions with no actionable to-do. | Distill to Google Docs, then archive |
   | **`Dead`** | Goal complete, quick Q&A answered, superseded, or all remaining follow-ups are already linked in Google Tasks Inbox. | Archive |

   **Safety tie-breaker:** Never call a thread `Dead` if its workspace has
   uncommitted files, unpushed commits, or an open PR — unless the transcript
   explicitly says that work was abandoned. Downgrade to `Active` or
   `Inactive — open items` and call out the git/PR warning.

3. **Present the TL;DR card (never mutate before approval)**
   - **Thread:** In T3 Code, use the thread's verbatim `link`
     (`[Title](t3-thread://...)`); in standalone Antigravity IDE, link with
     `[<Title>](conversation://<id>)`; on other harnesses, show
     `<Title> (\`<id>\`)`. Include age and workspace (if any).
   - **TL;DR (2–3 bullets):** original goal, what got done, where it stopped.
   - **Reality check:** git/PR status, any existing Google Tasks Inbox item
     matching `source: <harness>/<id>`, and any open handoff (or `Clean / none`).
   - **Verdict:** one of the 4 states above + a one-line reason.
   - **Drafted next step (only when applicable):**
     - `Inactive — open items`: draft exact Google Task(s) matching the
       `google-tasks` skill — short imperative title, no `[agent]` prefix, 1–2
       line notes with repo/branch/PR anchors ending in
       `source: <harness>/<id>`, and no invented due date.
     - `Inactive — reference`: draft 3–5 concise takeaway bullets tagged
       `(source: <harness>/<id>)` and propose a target Drive `.md` doc (matching
       the `google-docs` skill).
   - Ask the user what to run (save tasks, distill to a doc, or leave as-is).

4. **Execute only what the user approves**
   - **Google Tasks:** Follow `google-tasks` conventions — look up `"Inbox"` via
     `gws tasks tasklists list` (never assume `@default`), insert approved
     tasks, and report each title, list, and returned task `id`.
   - **Google Docs:** Follow `google-docs` conventions — prefer native `.md`,
     read-before-write with version check, surgical append under the right
     `## Heading`, and report filename, `id`, `webViewLink`, and diff summary.
   - **Archiving:** If the thread is ready to close, include the clickable
     thread link (in T3 Code, note you can settle it via `t3_thread_organize`
     or the sidebar settle button; in standalone Antigravity IDE, remind
     `Cmd+Option+A` / `Ctrl+Alt+A` or sidebar archive).

## Verify

- Reality checks ran (or any skipped check, such as missing `gws`/`gh` or no
  workspace, is explicitly noted).
- No Google Task or Google Doc was created or modified without explicit user
  approval.
- Any executed write reports the verified ID/link returned by `gws`.
