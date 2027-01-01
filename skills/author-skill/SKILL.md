---
name: author-skill
description: >-
  Create or update a reusable agent skill or global rule in Rudy's personal
  agents repo (github.com/rudyorre/agents). Use when the user asks to "make this
  a skill", save or capture a workflow or preference for later, teach the agent
  a repeatable procedure, add a global rule, or edit an existing skill or rule.
---

# Author a Skill (or Rule)

Capture a repeatable procedure or a standing preference in the personal agents
repo, so every agent harness on every machine picks it up.

## 1. Decide what it is and where it belongs

**Skill or rule?** A short *always/never* preference ("never force-push") is a
**rule**: do step 2, add a bullet to `$WT/rules/global.md`, and skip step 3. A procedure
("how to cut a release") is a **skill**. Rules cost context on every turn, so
if a rule needs more than a couple of lines, make it a skill.

**Which repo?**

| If it's...                                            | Put it in                                         |
| :---------------------------------------------------- | :------------------------------------------------ |
| General-purpose, useful across projects               | **This repo**: `skills/<name>/` or `rules/global.md` |
| Specific to one codebase                              | That project's `AGENTS.md` / `.agents/skills/`    |
| Coupled to a tool that has its own repo (e.g. a CLI)  | The tool's repo, versioned alongside the tool     |

If it isn't for this repo, stop here and write it in the right place instead.
This repo is **public**: never include secrets, tokens, internal hostnames, or
employer-specific details.

## 2. Find the repo

This file is symlinked into the harness, so resolve it to find the repo root:

```bash
REPO="$(cd "$(dirname "$(realpath <path-to-this-SKILL.md>)")/../.." && pwd)"
```

Fall back to `~/agents`. If that doesn't exist either, ask the user where they
cloned it.

**Never edit, branch, or check out in `$REPO` itself.** Every harness's skills
and rules are symlinks into it, so whatever it has checked out is live. Keep it
on `main` and do the work in a worktree:

```bash
git -C "$REPO" fetch -q origin
WT="$REPO/.worktrees/<branch>"          # gitignored
git -C "$REPO" worktree add "$WT" -b <branch> origin/main
```

All paths below are relative to `$WT`.

## 3. Write the skill

1. Choose a short, lowercase-hyphenated `<name>`. Check `$WT/skills/` first
   and update an existing skill rather than creating a near-duplicate.
2. Copy [the template](resources/SKILL.template.md) to
   `$WT/skills/<name>/SKILL.md` and fill it in:
   - `name` must equal the directory name.
   - `description` is what triggers the skill. Say **what** it does and
     **when** to use it, including the phrases the user is likely to say.
   - Keep the body short. Document only what the agent wouldn't already know.
     Put long reference material in `references/` and helper scripts in
     `scripts/`, linking to them with relative paths.
3. Add a row for the skill to the **Skills** table in `$WT/README.md`.
4. Add `$WT/skills/<name>/evals/evals.json` from
   [the evals template](resources/evals.template.json). Include about 6–10
   trigger queries, half of them near-misses that should *not* load the skill,
   and 1–2 tasks with checks.

## 4. Verify

```bash
"$WT/scripts/validate.sh"            # must pass (includes the context-footprint budget)
python3 "$WT/scripts/eval.py" lint   # must pass
```

Don't run `install.sh` from the worktree: it would link the harnesses to the
worktree, which disappears after merge.

Then, from `$WT`, run the evals once, on the default (cheapest) model:
`scripts/eval.py run <name>` for a new skill, or
`scripts/eval.py run <name> --against origin/main --no-baseline` after editing
one (add `--only triggers` if only the `description` changed). Ask the user
before any bigger run; `eval.py` refuses those without `--yes`.

## 5. Commit

Commit in `$WT` with a message like `Add <name> skill` or
`Add rule: <summary>`, then push and open a PR. If evals ran, put the output of
`scripts/eval.py report <name>` in the PR description and fill in its
**Token change** line. Note in the PR reply that merging on GitHub won't
activate changes locally until `~/agents/install.sh --sync` (or pull +
`install.sh`) runs and a fresh thread starts.

After the user merges, make it live and clean up:

```bash
"$REPO/install.sh" --sync
# Or manually:
# git -C "$REPO" pull --ff-only && "$REPO/install.sh"
# git -C "$REPO" worktree remove "$WT" && git -C "$REPO" branch -D <branch>
```
