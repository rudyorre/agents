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
- `rules/evals/<name>.json`: A/B task evals for a block of rules.
- `scripts/footprint.py` / `scripts/vendor.py`: the always-on token budget, and
  pinned third-party rules (`global.md`) and skills (`skills/*/.vendor.json`).
  Never hand-edit vendored content; re-run `vendor.py update`.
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
- **Don't work in the live checkout** (`~/agents`). Harness symlinks point at
  it, so whatever it has checked out is live. Keep it on `main` and use a
  worktree under `.worktrees/` (see `author-skill`).
- Watch the always-on footprint: put the `scripts/footprint.py --against origin/main`
  delta in the PR when it changes.
- **Evals cost real tokens, so follow this budget.** Run evals only when a
  skill's behavior changes (`SKILL.md`, `references/`, `scripts/`), only for
  that skill, once per PR, on the default model:

  | Change                     | Command                                                            |
  | :------------------------- | :----------------------------------------------------------------- |
  | New skill                  | `scripts/eval.py run <name>`                                       |
  | `description` only         | `scripts/eval.py run <name> --against origin/main --no-baseline --only triggers` |
  | Instructions / references  | `scripts/eval.py run <name> --against origin/main --no-baseline`   |

  Anything bigger (`-n` > 1, another model, more than one skill) needs the
  user's OK first. `eval.py` refuses without `--yes`. Don't run evals for
  docs-only changes, and never add them to CI.
- Paste `scripts/eval.py report <name>` into the PR description. If tokens or
  time went up, say why on the **Token change** line. An increase is fine when
  it buys accuracy, as long as it's explained.

## Before committing

```bash
scripts/validate.sh
python3 scripts/eval.py lint
shellcheck install.sh scripts/*.sh   # if available; CI runs it regardless
```
