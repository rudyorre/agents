---
name: google-calendar
description: >-
  Check, schedule, or update events on Rudy's Google Calendar using the Google
  Workspace CLI (`gws`). Use when the user asks "what's on my calendar", "am I
  free", "add to my calendar", "schedule a meeting/event", "block time", "move
  my appointment", or shares a flyer/booking to put on their calendar.
---

# Google Calendar

Read upcoming schedule and create or edit events on Rudy's Google Calendar via
`gws`.

## When to use

- The user asks about their schedule, availability, or upcoming events.
- The user asks to add, reschedule, or cancel a calendar event (including from a
  pasted booking, email snippet, or flyer).
- Don't create, edit, or delete calendar events on your own — only mutate when
  the user explicitly asks. For to-dos without a specific time block, use
  `google-tasks` instead.

## Conventions

- **Calendar:** default to `primary` unless the user names another calendar
  (check with `gws calendar calendarList list`).
- **Time zone:** always use explicit RFC 3339 offsets matching the user's local
  timezone (e.g. `2026-12-15T18:30:00-08:00`). Never guess AM/PM or drop offsets.
- **Conflict check first:** before inserting a new event, run `gws calendar
  +agenda` (or `events list`) for that day and flag any overlap.
- **No silent invites or destructive edits:** never add `--attendee` emails
  unless the user explicitly asks to invite someone, and never modify or delete
  an event the user didn't explicitly identify.
- **Title:** clean and concise, like Rudy wrote it himself. No `[agent]` prefix.

## Commands

`gws` outputs JSON to stdout and status lines to stderr. In non-interactive
shells, check `~/.local/bin/gws` if `gws` isn't on `$PATH`.

```bash
# Check upcoming agenda (read-only)
gws calendar +agenda --today
gws calendar +agenda --week --format table
gws calendar +agenda --days 5

# List events in an explicit date window
gws calendar events list --params \
  '{"calendarId":"primary","timeMin":"2026-12-15T00:00:00-08:00","timeMax":"2026-12-16T00:00:00-08:00","singleEvents":true,"orderBy":"startTime"}'

# Create an event (use --dry-run to validate first when unsure)
gws calendar +insert \
  --summary 'Dentist' \
  --start '2026-12-15T14:00:00-08:00' \
  --end '2026-12-15T15:00:00-08:00' \
  --location '123 Main St' \
  --description 'Routine checkup'

# Update an existing event (partial patch — never overwrite unrelated fields)
gws calendar events patch \
  --params '{"calendarId":"primary","eventId":"<event-id>"}' \
  --json '{"start":{"dateTime":"2026-12-15T15:00:00-08:00"},"end":{"dateTime":"2026-12-15T16:00:00-08:00"}}'
```

For all-day events, use `gws calendar events insert` with `{"date":"YYYY-MM-DD"}`
(exclusive end date). If a call fails on syntax, check `gws calendar +insert
--help` or `gws schema calendar.events.insert` instead of guessing.

## Verify

- After creating or updating an event, reply with its summary, local start–end
  time, location (if any), and `htmlLink` or `id` returned by `gws`.
- If `gws` is missing or lacks Calendar scope, stop and tell the user to enable
  the Google Calendar API and re-authenticate (`gws auth login --scopes
  https://www.googleapis.com/auth/tasks,https://www.googleapis.com/auth/drive.file,https://www.googleapis.com/auth/calendar.events,https://www.googleapis.com/auth/calendar.readonly`).
  Don't run OAuth setup yourself.
