# skills

My [agent skills](https://agentskills.io): reusable procedures that Antigravity,
Claude Code, Codex, and other harnesses load on demand. Versioned like the rest
of my dev setup.

## Why not in dotfiles?

Skills change much more often than dotfiles, since agents write and refine them
mid-session. They should also be installable on their own (a work laptop, a
devcontainer, someone else's machine) without pulling in my whole `$HOME`. So
[dotfiles](https://github.com/rudyorre/dotfiles) only does the wiring: it clones
this repo and runs `install.sh`. Dotfiles depends on this repo, and this repo
knows nothing about dotfiles.

## Quick start

```bash
git clone git@github.com:rudyorre/skills.git ~/skills && ~/skills/install.sh
```

| Flag              | Effect                                       |
| :---------------- | :------------------------------------------- |
| `-n, --dry-run`   | Print what would change without touching disk |
| `-u, --uninstall` | Remove every link that points into this repo |

## How install works

`install.sh` symlinks **each skill individually** into every harness that's
installed on the machine. It skips any harness whose config directory doesn't
exist.

| Harness     | Skills directory           |
| :---------- | :------------------------- |
| Antigravity | `~/.gemini/config/skills/` |
| Claude Code | `~/.claude/skills/`        |
| Codex       | `~/.codex/skills/`         |
| Cross-agent | `~/.agents/skills/`        |

- **Edits flow back.** A harness that edits a skill is editing this repo's
  working tree, ready to `git commit`.
- **Plays nice with others.** Skills from other sources, like ones shipped by
  a tool, stay untouched in the same directory. Existing files and foreign
  symlinks are never overwritten.
- **Idempotent.** Re-run it after a pull. It links new skills and prunes links
  to deleted ones.
- **Custom targets:** `SKILLS_TARGETS="$HOME/.claude/skills:/other/dir" ./install.sh`

## Layout

```text
skills/
├── skills/                  # One directory per skill (flat, as harnesses expect)
│   └── <name>/
│       ├── SKILL.md         # Required: frontmatter (name, description) + instructions
│       ├── scripts/         # Optional: helpers the skill runs
│       ├── references/      # Optional: long-form docs, loaded only when needed
│       └── resources/       # Optional: templates and other assets
├── scripts/validate.sh      # Lints every skill (also runs in CI)
├── install.sh               # Symlinks skills into each harness
└── AGENTS.md                # Instructions for agents working in this repo
```

## What belongs here

- ✅ **General-purpose skills** I want in every project, on every machine.
- ↪️ **Project-specific skills** go in that project's `.agents/skills/`.
- ↪️ **Tool-coupled skills** ship in the tool's own repo, so they stay in sync
  with it (e.g. [hearsay](https://github.com/rudyorre/hearsay) ships its own).
- 🚫 **Secrets or employer-internal details.** This repo is public.

## Adding a skill

Tell any agent to "make this a skill". The [`author-skill`](skills/author-skill/SKILL.md)
skill walks it through the process. To do it by hand:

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

| Skill                                          | Description                           |
| :--------------------------------------------- | :------------------------------------ |
| [`author-skill`](skills/author-skill/SKILL.md) | Create or update a skill in this repo |

## License

[MIT](LICENSE)
