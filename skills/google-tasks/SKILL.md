---
name: google-tasks
description: >-
  Add, list, or complete tasks in Rudy's Google Tasks using the Google Workspace
  CLI (`gws`). Use when the user asks to "add a task", "enqueue", "remind me",
  "put this on my list", "add to my inbox", "what's on my list", or wants a
  follow-up from the current session saved for later.
---

# Google Tasks

Write tasks to Rudy's Google Tasks inbox, each linked back to the conversation
that created it.

## When to use

- The user asks to add, list, or complete a task, or to save a follow-up.
- Don't add tasks on your own. You can suggest one, but only create it when the
  user says so.

## Conventions

- **List:** the list titled `"Inbox"`. Look up its ID with
  `gws tasks tasklists list` — **do not** assume `@default`, which Google Tasks
  keeps bound to the original `"My Tasks"` list even when `"Inbox"` is first in
  the UI. Fall back to `@default` only if no `"Inbox"` list exists. Rudy adds
  to Inbox by hand too, so agent tasks should read like his own. Use another
  list only if the user names one.
- **Title:** short and imperative, like "Review PR #3 in rudyorre/agents". Don't
  prefix it with `[agent]` or similar.
- **Notes:** one or two lines of context, then the useful anchors (repo, branch,
  PR or file link). End with the source line described below.
- **Due date:** only when the user gives one. Never make one up. `due` is
  RFC 3339, and Google Tasks keeps only the date.
- **Changes:** never complete, edit, or delete a task the user didn't
  explicitly point to.

## Source line (conversation link)

Make the last line of the notes a `source:` pointer back to this conversation.
Prefer a clickable harness-specific `https://` URL when available, and fall
back to `<harness>/<session-id>`:

1. **Harness-specific link (preferred):**
   - **T3 Code** (check first — T3 wraps Antigravity, Claude Code, Codex, etc.;
     active when `$T3CODE_THREAD_ID` is set or T3 Code MCP tools are present):
     ```text
     source: https://app.t3.codes/threads/<environment-id>/<thread-id>
     ```
     Read `<thread-id>` from `$T3CODE_THREAD_ID` and `<environment-id>` from
     `${T3CODE_HOME:-$HOME/.t3}/userdata/environment-id` (trimmed) — or via T3
     Code MCP `t3_environment_read` (`environmentId`) and `t3_thread_list` /
     `t3_thread_configure` (`currentThreadId` / `threadId`). Percent-encode
     either ID if it contains non-URL-safe characters (e.g. `:`).
   - **Claude Code remote/web** (when `$CLAUDE_CODE_REMOTE_SESSION_ID` is set or
     a `claude.ai/code` URL is in context):
     ```text
     source: https://claude.ai/code/${CLAUDE_CODE_REMOTE_SESSION_ID/#cse_/session_}
     ```
   - **Other harnesses** (e.g. Codex Cloud `https://chatgpt.com/codex/tasks/<id>`):
     use the direct `https://` conversation URL if your context or environment
     provides one.
   - Don't use internal non-web schemes like `conversation://` or `t3-thread://`
     in Google Tasks — they aren't clickable outside the harness.

2. **Conversation ID fallback** (when no clickable link exists — e.g. standalone
   Antigravity, local Claude Code CLI, or local Codex CLI):
   ```text
   source: <harness>/<session-id>
   ```
   Example: `source: antigravity/8f29889f-e47e-476d-a4f6-8fa3262c22c5`.
   `<harness>` is `antigravity`, `claude-code`, or `codex`, and `<session-id>`
   is the `session_id` that [hearsay](https://github.com/rudyorre/hearsay)
   indexes (`hearsay show <session-id>` / `get_conversation(session_id)`). Get
   it from your context or environment (Antigravity puts the conversation ID in
   its system prompt and `$ANTIGRAVITY_CONVERSATION_ID`), or via hearsay
   `list_recent_conversations` filtered to your harness and workspace (confirm
   the title matches).

3. **If neither works:** leave out the `source:` line. Never guess a URL or ID.

## Commands

`gws` maps the Tasks API directly as `gws tasks <resource> <method>`, with
`--params` for path or query parameters and `--json` for the request body.
Stdout is JSON; status lines (such as keyring backend) go to stderr. In
non-interactive shells, check `~/.local/bin/gws` if `gws` isn't on `$PATH`.

```bash
# Resolve the "Inbox" list ID (fall back to @default if missing)
gws tasks tasklists list

# Resolve T3 Code thread link when inside T3 Code (else fall back to <harness>/<id>)
if [ -n "${T3CODE_THREAD_ID:-}" ]; then
  env_id=$(tr -d '[:space:]' < "${T3CODE_HOME:-$HOME/.t3}/userdata/environment-id" 2>/dev/null || true)
  [ -n "$env_id" ] && echo "https://app.t3.codes/threads/$env_id/$T3CODE_THREAD_ID"
fi

# Add
gws tasks tasks insert --params '{"tasklist":"<list-id>"}' \
  --json '{"title":"…","notes":"…\nsource: <url-or-harness/id>"}'

# List open tasks
gws tasks tasks list --params '{"tasklist":"<list-id>","showCompleted":false}'

# Complete
gws tasks tasks patch --params '{"tasklist":"<list-id>","task":"<task-id>"}' \
  --json '{"status":"completed"}'
```

If a call fails on syntax, check `gws tasks --help` or
`gws schema tasks.tasks.insert` instead of guessing.

## Verify

- After adding a task, reply with its title, its list, and the `id` that `gws`
  returned.
- If `gws` is missing or not authenticated, stop and tell the user. Setup lives
  in dotfiles (install `gws`, then sign in with `gws auth` using Rudy's personal
  Google account). Don't run the OAuth setup yourself.
