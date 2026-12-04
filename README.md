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

## How install works

`install.sh` symlinks each skill individually, and `rules/global.md` as the
global rules file, into every harness installed on the machine. It skips any
harness whose config directory doesn't exist.

| Harness     | Skills                     | Global rules                 |
| :---------- | :------------------------- | :--------------------------- |
| Antigravity | `~/.gemini/config/skills/` | `~/.gemini/config/AGENTS.md` |
| Claude Code | `~/.claude/skills/`        | `~/.claude/CLAUDE.md`        |
| Codex       | `~/.codex/skills/`         | `~/.codex/AGENTS.md`         |
| Cross-agent | `~/.agents/skills/`        | —                            |

- **Edits flow back.** A harness that edits a skill or rule is editing this
  repo's working tree, ready to `git commit`.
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
│       └── resources/       # Optional: templates and other assets
├── rules/
│   └── global.md            # Always-on personal rules, linked as each harness's global rules file
├── scripts/validate.sh      # Lints every skill (also runs in CI)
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

## Skills

| Skill                                          | Description                                                      |
| :--------------------------------------------- | :--------------------------------------------------------------- |
| [`author-skill`](skills/author-skill/SKILL.md) | Create or update a skill or rule in this repo                    |
| [`google-tasks`](skills/google-tasks/SKILL.md) | Add tasks to Google Tasks, linked to the source conversation     |
| [`name-project`](skills/name-project/SKILL.md) | Brainstorm and collision-check names for projects, repos, & CLIs |

## License

[MIT](LICENSE)
