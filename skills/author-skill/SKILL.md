---
name: author-skill
description: >-
  Create or update a reusable agent skill in Rudy's personal skills repo
  (github.com/rudyorre/skills). Use when the user asks to "make this a skill",
  save or capture a workflow for later, teach the agent a repeatable procedure,
  or edit one of their existing skills.
---

# Author a Skill

Capture a repeatable procedure as a skill in the personal skills repo, so every
agent harness on every machine picks it up.

## 1. Decide where it belongs

| If the skill is...                                    | Put it in                                       |
| :---------------------------------------------------- | :---------------------------------------------- |
| General-purpose, useful across projects               | **This repo**: `skills/<name>/`                 |
| Specific to one codebase                              | That project's `.agents/skills/<name>/`         |
| Coupled to a tool that has its own repo (e.g. a CLI)  | The tool's repo, versioned alongside the tool   |

If it isn't for this repo, stop here and write it in the right place instead.
This repo is **public**: never include secrets, tokens, internal hostnames, or
employer-specific details.

## 2. Find the repo

This file is symlinked into the harness, so resolve it to find the repo root:

```bash
REPO="$(cd "$(dirname "$(realpath <path-to-this-SKILL.md>)")/../.." && pwd)"
```

Fall back to `~/skills`. If that doesn't exist either, ask the user where they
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

## 4. Verify and link

```bash
"$REPO/scripts/validate.sh"   # must pass
"$REPO/install.sh"            # links new skills into every installed harness
```

## 5. Commit

Commit on a new branch in `$REPO` with a message like `Add <name> skill`. Ask
the user before pushing or opening a PR.
