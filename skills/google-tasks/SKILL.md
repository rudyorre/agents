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

Make the last line of the notes:

```text
source: <harness>/<session-id>
```

Example: `source: antigravity/8f29889f-e47e-476d-a4f6-8fa3262c22c5`.

`<harness>` is `antigravity`, `claude-code`, or `codex`. `<session-id>` is the
harness's own conversation ID, which is also the `session_id` that
[hearsay](https://github.com/rudyorre/hearsay) indexes. So `hearsay show
<session-id>` or `get_conversation(session_id)` can reopen the thread later.

To get the ID:

1. Use it if your context already gives it to you (Antigravity puts the
   conversation ID in its system prompt).
2. Otherwise, if hearsay is available, run `list_recent_conversations` (or
   `hearsay list`) filtered to your harness and the current workspace. Take the
   session that was updated most recently, and check that its title matches
   this conversation.
3. If neither works, leave out the source line. Never guess an ID.

## Commands

`gws` maps the Tasks API directly as `gws tasks <resource> <method>`, with
`--params` for path or query parameters and `--json` for the request body.
Stdout is JSON; status lines (such as keyring backend) go to stderr. In
non-interactive shells, check `~/.local/bin/gws` if `gws` isn't on `$PATH`.

```bash
# Resolve the "Inbox" list ID (fall back to @default if missing)
gws tasks tasklists list

# Add
gws tasks tasks insert --params '{"tasklist":"<list-id>"}' \
  --json '{"title":"…","notes":"…\nsource: antigravity/<id>"}'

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
