#!/usr/bin/env bash
#
# Symlink skills and global rules into each installed agent harness.
#
# - Each skill gets its own link (e.g. ~/.claude/skills/author-skill -> ~/agents/skills/author-skill),
#   so skills from other sources can live alongside these.
# - rules/global.md is linked as each harness's global rules file (e.g. ~/.claude/CLAUDE.md).
# Keep the main checkout on main (edit in a worktree) so pulls go live immediately.
#
# Usage: ./install.sh [--dry-run] [--uninstall] [--sync]
#
# --sync fast-forward pulls main (from the main checkout), re-links skills/rules,
# and removes clean .worktrees/* and local branches already merged into origin/main.
#
# Override targets with colon-separated lists (each replaces the defaults for its kind):
#   SKILLS_TARGETS="$HOME/.claude/skills:/other/skills" RULES_TARGETS="$HOME/.claude/CLAUDE.md" ./install.sh

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS_DIR="$REPO_DIR/skills"
RULES_FILE="$REPO_DIR/rules/global.md"

# "<harness root>|<skills dir>|<global rules file>": a harness is only linked if its root
# already exists, so this never creates config dirs for tools you don't use.
# An empty field means the harness has no such location.
DEFAULT_TARGETS=(
  "$HOME/.gemini/config|$HOME/.gemini/config/skills|$HOME/.gemini/config/AGENTS.md" # Antigravity
  "$HOME/.claude|$HOME/.claude/skills|$HOME/.claude/CLAUDE.md"                      # Claude Code
  "$HOME/.codex|$HOME/.codex/skills|$HOME/.codex/AGENTS.md"                         # Codex
  "$HOME/.agents|$HOME/.agents/skills|"                                             # Cross-agent convention
)

DRY_RUN=0
UNINSTALL=0
SYNC=0

usage() {
  sed -n '3,17s/^# \{0,1\}//p' "${BASH_SOURCE[0]}"
}

for arg in "$@"; do
  case "$arg" in
    -n | --dry-run) DRY_RUN=1 ;;
    -u | --uninstall) UNINSTALL=1 ;;
    -s | --sync) SYNC=1 ;;
    -h | --help) usage; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; usage >&2; exit 2 ;;
  esac
done

if ((SYNC && UNINSTALL)); then
  echo "Cannot combine --sync with --uninstall." >&2
  exit 2
fi

if ((!UNINSTALL)) && [[ -f "$REPO_DIR/.git" ]]; then
  echo "Refusing to install from a git worktree ($REPO_DIR); run install.sh from the main checkout." >&2
  exit 1
fi

info() { printf '  %s\n' "$*"; }
warn() { printf '  ! %s\n' "$*" >&2; }

run() {
  if ((DRY_RUN)); then
    printf '  + %s\n' "$*"
  else
    "$@"
  fi
}

# True if $1 is a symlink that points somewhere inside this repo.
is_ours() {
  [[ -L "$1" ]] && [[ "$(readlink "$1")" == "$REPO_DIR"/* ]]
}

# Print one target per line: the override list if set, else field $2 (1-based, after the
# harness root) of every default entry whose harness root exists.
resolve_targets() {
  local override="$1" field="$2" entry root skills rules value dir
  if [[ -n "$override" ]]; then
    tr ':' '\n' <<<"$override" | sed '/^$/d'
    return 0
  fi
  for entry in "${DEFAULT_TARGETS[@]}"; do
    IFS='|' read -r root skills rules <<<"$entry"
    [[ -d "$root" ]] || continue
    if ((field == 1)); then value="$skills"; else value="$rules"; fi
    [[ -n "$value" ]] && printf '%s\n' "$value"
  done
  # T3 Code isolates Antigravity's GEMINI_HOME per profile and bridges skills/MCP, not AGENTS.md.
  if ((field == 2)); then
    for dir in "$HOME"/.t3/userdata/providers/antigravity/*/config; do
      [[ -d "$dir" ]] || continue
      printf '%s\n' "$dir/AGENTS.md"
    done
  fi
  return 0
}

# Link $1 -> $2 unless $2 is something we don't own. Returns quietly if already linked.
link() {
  local src="$1" dest="$2" label="$3"
  if [[ -L "$dest" ]]; then
    if [[ "$(readlink "$dest")" == "$src" ]]; then
      return 0
    elif ! is_ours "$dest"; then
      warn "skipping $label ($dest is a symlink to $(readlink "$dest"))"
      return 0
    fi
    run rm "$dest"
  elif [[ -e "$dest" ]]; then
    warn "skipping $label ($dest already exists and is not a symlink)"
    return 0
  fi
  run mkdir -p "$(dirname "$dest")"
  run ln -s "$src" "$dest"
  info "linked $label"
}

unlink_if_ours() {
  if is_ours "$1"; then
    run rm "$1"
    info "removed $(basename "$1")"
  fi
}

# Remove links into this repo whose skill no longer exists (or all of them on --uninstall).
prune_skills() {
  local target="$1" entry
  [[ -d "$target" ]] || return 0
  for entry in "$target"/*; do
    if ((UNINSTALL)) || [[ ! -e "$entry" ]]; then
      unlink_if_ours "$entry"
    fi
  done
}

install_skills() {
  local target="$1" src name
  for src in "$SKILLS_DIR"/*/; do
    src="${src%/}"
    name="$(basename "$src")"
    if [[ ! -f "$src/SKILL.md" ]]; then
      warn "skipping $name (no SKILL.md)"
      continue
    fi
    link "$src" "$target/$name" "$name"
  done
}

sync_repo() {
  local branch wt wt_branch br
  branch="$(git -C "$REPO_DIR" rev-parse --abbrev-ref HEAD)"
  if [[ "$branch" != "main" ]]; then
    warn "skipping git pull ($REPO_DIR is on '$branch', not 'main')"
    return 0
  fi
  echo "sync $REPO_DIR"
  run git -C "$REPO_DIR" fetch -q origin --prune
  run git -C "$REPO_DIR" pull --ff-only
  if [[ -d "$REPO_DIR/.worktrees" ]]; then
    for wt in "$REPO_DIR/.worktrees"/*; do
      [[ -d "$wt" ]] || continue
      if [[ -n "$(git -C "$wt" status --porcelain 2>/dev/null || true)" ]]; then
        continue
      fi
      wt_branch="$(git -C "$wt" rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
      if [[ -n "$wt_branch" && "$wt_branch" != "HEAD" ]] && \
         git -C "$REPO_DIR" merge-base --is-ancestor "refs/heads/$wt_branch" origin/main 2>/dev/null; then
        run git -C "$REPO_DIR" worktree remove "$wt"
        info "removed merged worktree $(basename "$wt")"
      fi
    done
  fi
  while IFS= read -r br; do
    [[ -z "$br" || "$br" == "main" ]] && continue
    # Skip branches still checked out in any worktree.
    if git -C "$REPO_DIR" worktree list --porcelain | grep -qx "branch refs/heads/$br"; then
      continue
    fi
    run git -C "$REPO_DIR" branch -d "$br"
  done < <(git -C "$REPO_DIR" branch --merged origin/main --format='%(refname:short)')
}

shopt -s nullglob

if ((SYNC)); then
  sync_repo
fi

# (No mapfile: macOS still ships bash 3.2.)
skill_targets=()
while IFS= read -r t; do skill_targets+=("$t"); done < <(resolve_targets "${SKILLS_TARGETS:-}" 1)
rule_targets=()
while IFS= read -r t; do rule_targets+=("$t"); done < <(resolve_targets "${RULES_TARGETS:-}" 2)

if ((${#skill_targets[@]} + ${#rule_targets[@]} == 0)); then
  echo "No agent harnesses found. Set SKILLS_TARGETS / RULES_TARGETS to link somewhere explicitly." >&2
  exit 1
fi

for target in ${skill_targets[@]+"${skill_targets[@]}"}; do
  echo "$target"
  prune_skills "$target"
  ((UNINSTALL)) || install_skills "$target"
done

for target in ${rule_targets[@]+"${rule_targets[@]}"}; do
  echo "$target"
  if ((UNINSTALL)); then
    unlink_if_ours "$target"
  elif [[ -f "$RULES_FILE" ]]; then
    link "$RULES_FILE" "$target" "rules/global.md"
  fi
done
