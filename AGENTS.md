# AGENTS.md

Guidance for agents working **in** this repo. These rules apply here only. The
global rules that apply everywhere live in [`rules/global.md`](rules/global.md).
To create or edit a skill or rule, follow
[`skills/author-skill/SKILL.md`](skills/author-skill/SKILL.md).

## Structure

- `skills/<name>/SKILL.md`: one directory per skill. Keep it **flat**, with no
  category folders, because harnesses only discover `skills/*/SKILL.md`.
- `rules/global.md`: always-on personal rules, linked as each harness's global
  rules file. Keep it short, since every turn of every session pays for it.
- `install.sh`: links skills and rules into every installed harness. It must
  stay POSIX-friendly bash that runs on macOS's bash 3.2 (so no `mapfile` and no
  associative arrays).
- `skills/<name>/evals/evals.json`: trigger and task evals for that skill, run
  with `scripts/eval.py` (see the README's **Evals** section).
- `scripts/`: repo tooling only. Scripts a skill needs live in that skill's own
  `scripts/` folder.

## Rules

- Directory name == frontmatter `name`, in lowercase-hyphen form.
- Skills and rules must be harness-agnostic. Don't reference harness-only tools
  or paths unless the skill offers a fallback for other harnesses.
- This repo is public. Never commit secrets, tokens, internal hostnames, or
  employer-specific content.
- Keep the **Skills** table in `README.md` in sync when adding, renaming, or
  removing a skill.
- Keep the repo root lean. New top-level files need a good reason.
- When changing a skill's `description` or instructions, run its evals against
  `main` and include the before/after table in the PR.

## Before committing

```bash
scripts/validate.sh
python3 scripts/eval.py lint
shellcheck install.sh scripts/*.sh   # if available; CI runs it regardless
```
