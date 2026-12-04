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
**rule**: add a bullet to `rules/global.md` and skip to step 4. A procedure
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

## 3. Write the skill

1. Choose a short, lowercase-hyphenated `<name>`. Check `$REPO/skills/` first
   and update an existing skill rather than creating a near-duplicate.
2. Copy [the template](resources/SKILL.template.md) to
   `$REPO/skills/<name>/SKILL.md` and fill it in:
   - `name` must equal the directory name.
   - `description` is what triggers the skill. Say **what** it does and
     **when** to use it, including the phrases the user is likely to say.
   - Keep the body short. Document only what the agent wouldn't already know.
     Put long reference material in `references/` and helper scripts in
     `scripts/`, linking to them with relative paths.
3. Add a row for the skill to the **Skills** table in `$REPO/README.md`.
4. Add `$REPO/skills/<name>/evals/evals.json` from
   [the evals template](resources/evals.template.json). Include about 6–10
   trigger queries, half of them near-misses that should *not* load the skill,
   and 1–2 tasks with checks.

## 4. Verify and link

```bash
"$REPO/scripts/validate.sh"            # must pass
python3 "$REPO/scripts/eval.py" lint   # must pass
"$REPO/install.sh"                     # links new skills into every installed harness
```

Then run the evals once, on the default (cheapest) model:
`scripts/eval.py run <name>` for a new skill, or
`scripts/eval.py run <name> --against main --no-baseline` after editing one
(add `--only triggers` if only the `description` changed). Ask the user before
any bigger run; `eval.py` refuses those without `--yes`.

## 5. Commit

Commit on a new branch in `$REPO` with a message like `Add <name> skill` or
`Add rule: <summary>`. Ask the user before pushing or opening a PR. If evals
ran, put the output of `scripts/eval.py report <name>` in the PR description
and fill in its **Token change** line.
