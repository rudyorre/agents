---
name: name-project
description: >-
  Brainstorm, collision-check, and refine names for software projects, GitHub
  repositories, CLIs, libraries, web apps, and agent skills. Use when the user
  asks to name a project, generate repo or CLI names, check GitHub, Homebrew,
  or CLI namespace collisions and overtakeability, vet name candidates, or
  run an iterative naming session.
---

# Name a Project

Iteratively generate, collision-check, and refine memorable names for projects,
repositories, CLIs, and apps using live GitHub, `$PATH`, Homebrew, and optional
registry/domain checks.

## References & Helper

- [Naming craft, 9 lenses, anti-slop & rubric](references/naming-craft.md)
- [Editable taste profile & plain-repo boundary](references/taste-profile.md)
- [Overtakeability rules, endpoint quirks & JSON schema](references/collision-rules.md)
- [Deterministic collision checker](scripts/check.py)

Priority order: **GitHub namespace & overtakeability** > **CLI binary &
Homebrew** > **contextual registries** (Rust/Go auto; PyPI/npm opt-in) >
**domains** (opt-in only; default web hosting is `<name>.rudbase.com`, with
`*.rudyorre.com` only for rare special cases).

## Locating `scripts/check.py`

1. **Preferred:** Set `SKILL_DIR` to the parent directory of the `SKILL.md`
   path shown when your harness loaded this skill, and run
   `python3 "$SKILL_DIR/scripts/check.py" ...` directly through the symlink.
2. **Cross-harness fallback** (POSIX / macOS bash 3.2 safe; runs from any CWD):

```bash
find_check_py() {
  d="$PWD"
  while [ "$d" != "/" ]; do
    for p in "$d/.agents/skills/name-project/scripts/check.py" "$d/.claude/skills/name-project/scripts/check.py"; do
      [ -f "$p" ] && { printf '%s\n' "$p"; return 0; }
    done
    d="$(dirname "$d")"
  done
  cs_dir="$(printenv CLAUDE_SKILL_DIR 2>/dev/null || true)"
  for p in \
    "${cs_dir:+$cs_dir/scripts/check.py}" \
    "$HOME/.gemini/config/skills/name-project/scripts/check.py" \
    "$HOME/.claude/skills/name-project/scripts/check.py" \
    "${CODEX_HOME:-$HOME/.codex}/skills/name-project/scripts/check.py" \
    "$HOME/.agents/skills/name-project/scripts/check.py" \
    "$HOME/agents/skills/name-project/scripts/check.py"; do
    [ -n "$p" ] && [ -f "$p" ] && { printf '%s\n' "$p"; return 0; }
  done
  return 1
}
```

## Workflow

### Stage 0 — Plain-vs-Creative Gate

Check [references/taste-profile.md](references/taste-profile.md). If the repo is
personal infra/dotfiles, a scratchpad, coursework, or a fork/template, suggest
2–3 plain descriptive slugs first and ask whether a creative name is even
needed. Skip this gate if the user explicitly asked for a creative name.

### Stage 1 — Low-Friction Intake

Extract what you can from the prompt and local manifests (`README.md`,
`package.json`, `pyproject.toml`, `Cargo.toml`, `go.mod`, git remote) before
asking anything.

- **Defaults:** Infer `surface` (`cli|web|lib|skill|hybrid`). **GitHub + CLI +
  Homebrew** run by default. Enable `crates` for Rust and `go` for Go; keep
  `pypi`, `npm`, and `--domains` **strictly opt-in**.
- **Clear brief:** State the inferred 1-line brief and checks, then go straight
  to Stage 2.
- **Sparse brief:** Ask at most **2–3 bundled bullets in plain text** (core
  angle, surface/CLI need, optional registries/domains) so the flow works
  identically across Antigravity, Claude Code, and Codex.

### Stage 2 — Divergent Generation & Pre-Filter

Read [references/naming-craft.md](references/naming-craft.md) and
[references/taste-profile.md](references/taste-profile.md).

1. Generate **25–35 raw candidates** across **>= 6 of the 9 lenses** (`<= 3` per
   root stem, `<= 4` same initial letter). Default `CLI == repo`; suggest an
   optional bonus CLI name/alias (`cand:alias`) only when it genuinely helps.
2. **Pre-purge before running `check.py`:** Drop hard-banned AI slop (`Pulse`,
   `Flow`, `Nexus`, `Vortex`, `Lumina`, `Aether`, `Nova`, `Zenith`, `Apex`,
   `Forge`, `Craft`, `Foundry`, `Anvil`, `Loom`, `Pilot`, `Copilot`, `Spark`,
   `Sync`, `Prism`, `Cortex`, `Catalyst`, `Omni`, `Hyper`, `Meta`), **hyphens** in
   creative names (except strict ecosystem conventions like skills),
   **pretentious Latin/Greek**, vowel drops (`Trackr`), and bland `Smart*`/`Auto*`.
   Penalize `-ify`/`-ly` unless genuinely clever and passing the Swap Test.
3. Keep **20–30** strong candidates for Stage 3.

### Stage 3 — Deterministic Batch Filter

Read [references/collision-rules.md](references/collision-rules.md) when
interpreting tiers or edge cases. Run one batch call (use `--stdin` for long
lists; pass `--registries` / `--domains` only when enabled):

```bash
CHECK="$(find_check_py)"   # or "$SKILL_DIR/scripts/check.py"
python3 "$CHECK" --json --surface <surface> cand1 cand2:alias ...
```

Drop `OWNED`, `RED` repo collisions, and `disqualified_reasons` entries (e.g.
`cli_hard_collision`). If a strong `GREEN`/`YELLOW` name fails only on its
bonus alias, swap or drop the alias before presenting.

### Stage 4 — Curated Table & Taste Ledger

Present the top **8–12** survivors (note `N of M passed`), numbered `#1..#K`:

```markdown
| # | Name | Bonus CLI | Lens | GitHub & Overtake | CLI / Brew | Pitch |
```

Add an `Extra` column **only** when `crates`, `go`, `pypi`, `npm`, or
`--domains` were checked. Follow every table with the 1-line steering hint and
5-line in-context **Taste Ledger** (never write session files into the user's
repo):

```markdown
React: `keep #3`, `more like #2`, `kill -ly`, `suggest CLI`, `also check crates`, `check .dev`, `deep-dive #1`, `check "foo"`

**Session State (Round N)**
- **Brief:** <1-liner> | **Surface:** <surface> | **Checks:** gh, cli, brew (+ extras)
- **Pinned (★):** <kept names>
- **Liked:** <patterns/lenses>
- **Killed:** <banned suffixes/stems/vibes>
- **Rejected:** <checked/dismissed names—never repeat>
```

### Stage 5 — Refinement & Direct Vetting

Parse shorthand or prose reactions (`keep #3`, `more like #2`, `blend #1+#4`,
`kill -ly`, `suggest CLI`, `also check pypi`, `check .dev`, `check "foo"`,
`go plain`). Update the Taste Ledger, carry `★ Pinned` picks forward, generate
**15–25** steered candidates, batch-check with `check.py`, and re-present. For
direct vetting (`check "foo"`), run `check.py` on the user's candidates directly.

### Stage 6 — Finalist Deep-Dive

When the user picks 1–3 finalists, run deep mode:

```bash
python3 "$CHECK" deep --json --surface <surface> [--aliases a,b] [--registries ...] [--domains ...] finalist ...
```

Inspect exact GitHub match descriptions/stars/recency for domain overlap: **avoid
unrelated-domain collisions by default**; allow a high-star unrelated match only
if the name is 10/10 and explicitly warn the user. Verify typing comfort,
tab-completion siblings, and the spoken "radio test", then recommend `#1` plus a
runner-up with ready-to-use `owner/<name>`, 1-line repo description, optional
CLI binary/alias, and `<name>.rudbase.com` summary.
