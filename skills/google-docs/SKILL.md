---
name: google-docs
description: >-
  Create, read, or update documents in Rudy's Google Drive/Docs using the Google
  Workspace CLI (`gws`), preferring native Markdown (`.md`) files by default.
  Use when the user asks to "create a google doc", "add to my ideas doc", "write
  this to a doc", "read my google doc", "update my notes doc", or save notes or
  ideas to Google Docs or Drive.
---

# Google Docs

Create and edit documents in Rudy's Google Drive/Docs via `gws`, preferring
native Markdown (`.md`) files that open directly in Google Docs Markdown mode.

## When to use

- The user asks to create, read, append to, or update a Google Doc or Drive
  Markdown document (e.g. an `Ideas.md` doc).
- Don't create or edit docs on your own. You can suggest it, but only write when
  the user says so.
- For actionable to-dos or follow-ups, use `google-tasks` instead.

## Format default: prefer Markdown (`.md`)

- **Default to native Markdown files** (`<Title>.md`, `mimeType: text/markdown`)
  via the Drive API. They open directly in Google Docs Markdown mode on web and
  mobile (visual formatting, comments, version history) and let agents edit with
  normal text diffs instead of index-based `documents.batchUpdate` calls.
- Only create a standard Google Doc (`application/vnd.google-apps.document`) if
  the user explicitly asks for one (e.g. for multi-tabs or smart chips).

## Conventions

- **Style:** Clean `## Headings` and concise bullets that read like Rudy's own
  notes. Don't add `[agent]` prefixes.
- **Source link (optional):** When capturing an idea or note from an agent
  session, you may tag it with `(source: <url-or-harness/session-id>)` using the
  same harness-link-first format as `google-tasks` (prefer a clickable
  conversation URL like `https://app.t3.codes/threads/<env-id>/<thread-id>` in
  T3 Code, falling back to `<harness>/<session-id>` for
  [hearsay](https://github.com/rudyorre/hearsay)). Omit if unavailable; never
  guess a URL or ID.
- **Scope boundary:** Designed for least-privilege `drive.file` scope (only sees
  and edits files created by `gws`). If an existing doc isn't visible or scopes
  are missing, stop and tell the user rather than escalating OAuth yourself.

## Writing guardrails

1. **Read-before-write & version check:** Before updating an existing `.md` doc,
   fetch `version` (`fields=id,name,version,modifiedTime`) and download the
   current content. Edit locally, then re-check `version` right before
   uploading — if `version` changed in the meantime (e.g. edited on mobile),
   abort and re-merge instead of clobbering concurrent edits.
2. **Surgical edits by default:** Insert or append under the matching
   `## Heading`. Never delete, reorder, or rewrite existing entries unless the
   user explicitly asks.
3. **Diff-first for destructive or bulk changes:** Before uploading any
   deletion, reorganization, or multi-section rewrite, show `diff -u` and get
   confirmation first.
4. **Standard Google Docs fallback:** Never overwrite an existing standard
   Google Doc (`application/vnd.google-apps.document`) via `drive files update`
   (it can strip comments or tabs). Read with `gws drive files export`
   (`mimeType=text/markdown`) or `gws docs documents get`, and edit with
   `gws docs documents batchUpdate` passing `writeControl.requiredRevisionId`.

## Commands

`gws` restricts `--upload` and `-o` paths to the current directory (`$PWD`), so
work inside a temp directory (`cd "$(mktemp -d)"`) with relative paths like
`./doc.md`. Stdout is JSON; status lines go to stderr. In non-interactive
shells, check `~/.local/bin/gws` if `gws` isn't on `$PATH`.

```bash
# List managed Markdown docs and Google Docs
gws drive files list --params \
  '{"q":"trashed = false and (mimeType = '\''text/markdown'\'' or mimeType = '\''application/vnd.google-apps.document'\'')","fields":"files(id,name,mimeType,version,modifiedTime,webViewLink)"}'

# Create a new Markdown doc (run from a temp dir)
gws drive files create \
  --params '{"fields":"id,name,mimeType,version,webViewLink"}' \
  --json '{"name":"Ideas.md","mimeType":"text/markdown"}' \
  --upload ./Ideas.md --upload-content-type text/markdown

# Safe update flow for an existing Markdown doc (run from a temp dir)
gws drive files get --params '{"fileId":"<id>","fields":"id,name,version,modifiedTime,webViewLink"}'
gws drive files get --params '{"fileId":"<id>","alt":"media"}' -o ./doc.md
# ...edit ./doc.md locally, inspect `diff -u`, re-check version matches...
gws drive files update --params '{"fileId":"<id>","fields":"id,name,version,webViewLink"}' \
  --upload ./doc.md --upload-content-type text/markdown

# Fallback: read/append an existing standard Google Doc
gws drive files export --params '{"fileId":"<id>","mimeType":"text/markdown"}' -o ./export.md
gws docs documents batchUpdate --params '{"documentId":"<id>"}' \
  --json '{"requests":[{"insertText":{"endOfSegmentLocation":{},"text":"\n…"}}],"writeControl":{"requiredRevisionId":"<rev-id>"}}'
```

If a call fails on syntax, check `gws drive files --help` or
`gws schema drive.files.update` instead of guessing.

## Verify

- After creating or updating a doc, reply with its filename, `id`,
  `webViewLink` (or `https://drive.google.com/file/d/<id>/view`), and a short
  summary (or `diff -u` of changes).
- If `gws` is missing or lacks Drive/Docs auth, stop and tell the user (enable
  Google Drive API and run `gws auth login --scopes https://www.googleapis.com/auth/tasks,https://www.googleapis.com/auth/drive.file`).
  Don't run OAuth setup yourself.
