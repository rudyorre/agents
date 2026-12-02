# AGENTS.md

Guidance for agents working **in** this repo. To create or edit a skill, follow
[`skills/author-skill/SKILL.md`](skills/author-skill/SKILL.md).

## Structure

- `skills/<name>/SKILL.md`: one directory per skill. Keep it **flat**, with no
  category folders, because harnesses only discover `skills/*/SKILL.md`.
- `install.sh`: symlinks each skill into every installed harness. It must stay
  POSIX-friendly bash that runs on macOS's bash 3.2 (so no `mapfile` and no
  associative arrays).
- `scripts/`: repo tooling only. Scripts a skill needs live in that skill's own
  `scripts/` folder.

## Rules

- Directory name == frontmatter `name`, in lowercase-hyphen form.
- Skills must be harness-agnostic. Don't reference harness-only tools or paths
  unless the skill offers a fallback for other harnesses.
- This repo is public. Never commit secrets, tokens, internal hostnames, or
  employer-specific content.
- Keep the **Skills** table in `README.md` in sync when adding, renaming, or
  removing a skill.
- Keep the repo root lean. New top-level files need a good reason.

## Before committing

```bash
scripts/validate.sh
shellcheck install.sh scripts/*.sh   # if available; CI runs it regardless
```
