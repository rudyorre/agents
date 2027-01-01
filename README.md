# agents

My agent setup: [skills](https://agentskills.io) that load on demand and global
rules that apply everywhere. Antigravity, Claude Code, Codex, and other
harnesses all use them. Versioned like the rest of my dev setup.

## Why not in dotfiles?

This repo holds what the agent **knows and does**. It changes much more often
than dotfiles, since agents write and refine skills and rules mid-session. It
should also be installable on its own (a work laptop, a devcontainer, someone
else's machine) without pulling in my whole `$HOME`.

[Dotfiles](https://github.com/rudyorre/dotfiles) keeps how each app is
**configured**: settings, permissions, keybindings, and MCP servers, which tend
to hold tokens and machine-specific paths. It also does the wiring: it clones
this repo and runs `install.sh`. Dotfiles depends on this repo, and this repo
knows nothing about dotfiles.

## Quick start

```bash
git clone git@github.com:rudyorre/agents.git ~/agents && ~/agents/install.sh
```

| Flag              | Effect                                        |
| :---------------- | :-------------------------------------------- |
| `-n, --dry-run`   | Print what would change without touching disk |
| `-u, --uninstall` | Remove every link that points into this repo  |
| `-s, --sync`      | Pull `main`, re-link, and prune merged worktrees/branches |

## How install works

`install.sh` symlinks each skill individually, and `rules/global.md` as the
global rules file, into every harness installed on the machine. It skips any
harness whose config directory doesn't exist.

| Harness                  | Skills                     | Global rules                                            |
| :----------------------- | :------------------------- | :------------------------------------------------------ |
| Antigravity              | `~/.gemini/config/skills/` | `~/.gemini/config/AGENTS.md`                            |
| Antigravity (T3 Code)    | — *(bridged via `skills.json`)* | `~/.t3/userdata/providers/antigravity/*/config/AGENTS.md` |
| Claude Code              | `~/.claude/skills/`        | `~/.claude/CLAUDE.md`                                   |
| Codex                    | `~/.codex/skills/`         | `~/.codex/AGENTS.md`                                    |
| Cross-agent              | `~/.agents/skills/`        | —                                                       |

- **Live on pull.** Symlinks point at `~/agents`, so `git pull` updates every
  harness immediately and `author-skill` can locate the repo. Keep `~/agents`
  on `main` and edit in a worktree (see [AGENTS.md](AGENTS.md)).
- **Plays nice with others.** Skills from other sources, like ones shipped by
  a tool, stay untouched in the same directory. Existing files and foreign
  symlinks are never overwritten. If you already have a `CLAUDE.md`, merge it
  into `rules/global.md` and delete it, then re-run.
- **Idempotent.** Re-run it after a pull. It links new skills and prunes links
  to deleted ones.
- **Custom targets:** `SKILLS_TARGETS` and `RULES_TARGETS` take colon-separated
  paths, and each one replaces the defaults for its kind.

## Layout

```text
agents/
├── skills/                  # One directory per skill (flat, as harnesses expect)
│   └── <name>/
│       ├── SKILL.md         # Required: frontmatter (name, description) + instructions
│       ├── scripts/         # Optional: helpers the skill runs
│       ├── references/      # Optional: long-form docs, loaded only when needed
│       ├── resources/       # Optional: templates and other assets
│       └── evals/evals.json # Optional: trigger + task evals (see Evals)
├── rules/
│   ├── global.md            # Always-on personal rules, linked as each harness's global rules file
│   └── evals/<name>.json    # A/B evals for a block of rules (see Evals)
├── scripts/
│   ├── validate.sh          # Lints skills, vendored rules, and the context footprint (also in CI)
│   ├── footprint.py         # Always-on token footprint: report, budgets, per-PR delta
│   ├── vendor.py            # Pins third-party rules (e.g. ponytail) into global.md
│   └── eval.py              # Runs skill/rule evals against real agent sessions
├── install.sh               # Symlinks skills and rules into each harness
└── AGENTS.md                # Rules for agents working *in this repo* (not global)
```

## What belongs here

- ✅ **General-purpose skills** I want in every project, on every machine.
- ✅ **Global rules**: short always/never preferences. Procedures belong in a
  skill, since rules cost context on every turn.
- ↪️ **Project-specific rules and skills** go in that project's `AGENTS.md` and
  `.agents/skills/`.
- ↪️ **Tool-coupled skills** ship in the tool's own repo, so they stay in sync
  with it (e.g. [hearsay](https://github.com/rudyorre/hearsay) ships its own).
- ↪️ **App settings and MCP servers** go in dotfiles.
- 🚫 **Secrets or employer-internal details.** This repo is public.

## Context footprint

Some of this repo is loaded on **every turn** of every session, whether it's
used or not: `rules/global.md` and each skill's `name` + `description`. Skill
bodies, `references/`, and scripts load only on demand. Always-on tokens are
mostly prompt-cached, so they cost much less than full price, but they still
take up context and compete for the model's attention.

[`scripts/footprint.py`](scripts/footprint.py) estimates that footprint
(chars / 4) and enforces budgets: rules ≤ 1,500 tokens, each description
≤ 500 chars, and ≤ 2,500 tokens total. `validate.sh` runs it, and CI adds a
per-PR delta to the job summary. To see it locally:

```bash
scripts/footprint.py --against main
```

When you hit a budget, don't just raise it. First check whether the content
should load conditionally instead: procedures belong in a skill, bulk material
in `references/`.

## Vendored rules and skills

There's no portable way to *import* rules, and third-party skills should be
audited and pinned to a specific commit rather than pulled blindly from a
floating branch.

- **Rules:** copied into `global.md` between markers that pin the upstream
  commit, license, and content hash.
- **Skills:** pinned into `skills/<name>/` with a `.vendor.json` manifest
  recording repo, commit SHA, path, license, and per-file `sha256` hashes
  (use [`import-skill`](skills/import-skill/SKILL.md) to audit before pinning).

```bash
scripts/vendor.py list                                                     # pinned rules and skills
scripts/vendor.py pin <name> --repo OWNER/REPO --path PATH --license MIT   # pin a vetted skill
scripts/vendor.py update ponytail                                          # re-pin rule or skill, review diff
scripts/vendor.py check                                                    # offline integrity check (validate.sh)
```

Currently vendored: [ponytail](https://github.com/DietrichGebert/ponytail)'s
always-on ruleset (MIT), which pushes for the smallest complete change while
never cutting validation, error handling, security, or accessibility. Its
optional `/ponytail-*` skills are installed per harness rather than vendored
(e.g. `agy plugin install https://github.com/DietrichGebert/ponytail`), which
belongs in dotfiles. To add a rule source, add it to `SOURCES` in `vendor.py`.

## Adding a skill or rule

Tell any agent to "make this a skill" or "remember this preference". The
[`author-skill`](skills/author-skill/SKILL.md) skill walks it through the
process. To add a skill by hand:

```bash
mkdir skills/my-skill
cp skills/author-skill/resources/SKILL.template.md skills/my-skill/SKILL.md
# edit it, then:
scripts/validate.sh && ./install.sh
```

Conventions: the directory name equals the frontmatter `name`, in
lowercase-hyphen form. The `description` is the trigger, so make it say what
the skill does and when to use it. Keep `SKILL.md` short and move bulky material
into `references/`.

## Evals

Each skill can include `evals/evals.json` with two kinds of cases, following
the [agentskills.io](https://agentskills.io) convention:

- **Triggers:** prompts marked `should_trigger: true` or `false`. These check
  that the `description` loads the skill when it should and stays out of the
  way on near-misses.
- **Tasks:** realistic prompts with deterministic checks (regexes on the final
  reply and any files the agent wrote, such as a plan-mode plan; expected tool
  calls; shell commands). These check that the skill
  actually helps and measure what it costs in tokens.

**Rules** can be evaluated too, using tasks only in `rules/evals/<name>.json`.
The candidate rule text goes in the workspace's `AGENTS.md`, on top of your
live global rules, and is compared against a baseline without it. This
measures *adding* a rule, so run it before the rule lands in your live
`global.md`. The harness warns if it's already there.

[`scripts/eval.py`](scripts/eval.py) runs real headless sessions
(`agy -p --output-format stream-json`) in throwaway workspaces. The skill
version under test is placed in each workspace's `.agents/skills/`, which takes
precedence over the installed copy. It compares *arms*:

| Arm         | What the agent sees                                   |
| :---------- | :---------------------------------------------------- |
| `baseline`  | An inert stub in place of the skill (≈ no skill)      |
| `<ref>`     | The skill as of a git ref (`--against main`)          |
| `current`   | The skill in your working tree                        |

```bash
scripts/eval.py list                                   # skills and their eval counts
scripts/eval.py run name-project                       # baseline vs current
scripts/eval.py run author-skill --against main -n 3   # did my edit help? 3 runs per case
scripts/eval.py run author-skill --only triggers       # just the description
```

The output shows trigger recall and specificity, per-task check pass rates,
and median tokens and seconds per arm, with the change relative to the first
arm. Full traces are saved to `.evals/` (gitignored).

Sessions use the cheapest model, `gemini-4-hydrogen-low`, by default. Use
`--model <id>` (see `agy models`) or `$AGENTS_EVAL_MODEL` to switch, or
`--model default` to use your normal agy model. Skills behave somewhat
differently across models, so spot-check important changes on the model you
actually use.

### When to run them

Evals never run automatically, and CI only lints them. Run them once per PR,
only for a skill whose behavior changed, using the smallest run that answers
the question:

| Change                    | Command                                                   | ≈ Tokens (Hydrogen Low) |
| :------------------------ | :-------------------------------------------------------- | :---------------------- |
| New skill                 | `scripts/eval.py run <name>`                              | 0.4–0.65M               |
| `description` only        | `... --against main --no-baseline --only triggers`        | 0.4M                    |
| Instructions / references | `scripts/eval.py run <name> --against main --no-baseline` | 0.8M                    |
| Docs, README, typos       | *(don't run)*                                             | 0                       |

Runs beyond that budget (`-n` > 1, a different model, more than 40 sessions)
ask for confirmation, or need `--yes` when run non-interactively, e.g. by an
agent. Agents follow the same budget (see [AGENTS.md](AGENTS.md)).

`scripts/eval.py report <name>` prints the latest run as a markdown table for
the PR description. Token increases are often worth it, so the table ends with
a **Token change** line where you explain the increase rather than hide it.

> **Cost and noise.** Every case is a real agent session that uses your quota
> and shows up in your conversation history. Positive trigger cases stop as
> soon as the skill loads to save tokens. Results are noisy at `-n 1`, so use
> `-n 3` or more before trusting a small difference. Tasks run in `--mode plan`
> by default. The harness warns if anything outside the sandbox (this repo,
> `~/agents`) changed during a run.

## Skills

| Skill                                          | Description                                                      |
| :--------------------------------------------- | :--------------------------------------------------------------- |
| [`author-skill`](skills/author-skill/SKILL.md) | Create or update a skill or rule in this repo                    |
| [`deploy-rudbase`](skills/deploy-rudbase/SKILL.md) | Publish local devbox services to `*.rudbase.com` via Cloudflare Tunnel & Access |
| [`facebook-marketplace`](skills/facebook-marketplace/SKILL.md) | Buy, sell, price, scout, and negotiate on Facebook Marketplace   |
| [`google-docs`](skills/google-docs/SKILL.md)   | Create and safely edit Google Drive/Docs (Markdown `.md` first)  |
| [`google-tasks`](skills/google-tasks/SKILL.md) | Add tasks to Google Tasks, linked to the source conversation     |
| [`import-skill`](skills/import-skill/SKILL.md) | Audit and vendor third-party skills pinned to a reviewed commit  |
| [`name-project`](skills/name-project/SKILL.md) | Brainstorm and collision-check names for projects, repos, & CLIs |
| [`research-product`](skills/research-product/SKILL.md) | Anti-hype buyer's research for gear, software, & big-ticket items |
| [`sweep-threads`](skills/sweep-threads/SKILL.md) | Audit all active threads to capture tasks/notes and surface archive shortcuts |
| [`thread-tldr`](skills/thread-tldr/SKILL.md)   | Summarize one conversation, check repo/task reality, and triage next steps |

## License

[MIT](LICENSE)
