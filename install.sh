#!/usr/bin/env bash
#
# Symlink every skill in skills/ into each installed agent harness.
#
# Each skill gets its own link (e.g. ~/.claude/skills/author-skill -> ~/skills/skills/author-skill),
# so skills from other sources can live alongside these and edits made through a harness
# land directly in this repo's working tree.
#
# Usage: ./install.sh [--dry-run] [--uninstall]
#
# Override the target skill directories with a colon-separated list:
#   SKILLS_TARGETS="$HOME/.claude/skills:$HOME/work/skills" ./install.sh

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS_DIR="$REPO_DIR/skills"

# "<harness root>|<skills dir>": a harness is only linked if its root already exists,
# so this never creates config dirs for tools you don't use.
DEFAULT_TARGETS=(
  "$HOME/.gemini/config|$HOME/.gemini/config/skills" # Antigravity
  "$HOME/.claude|$HOME/.claude/skills"               # Claude Code
  "$HOME/.codex|$HOME/.codex/skills"                 # Codex
  "$HOME/.agents|$HOME/.agents/skills"               # Cross-agent convention
)

DRY_RUN=0
UNINSTALL=0

usage() {
  sed -n '3,13s/^# \{0,1\}//p' "${BASH_SOURCE[0]}"
}

for arg in "$@"; do
  case "$arg" in
    -n | --dry-run) DRY_RUN=1 ;;
    -u | --uninstall) UNINSTALL=1 ;;
    -h | --help) usage; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; usage >&2; exit 2 ;;
  esac
done

info() { printf '  %s\n' "$*"; }
warn() { printf '  ! %s\n' "$*" >&2; }

run() {
  if ((DRY_RUN)); then
    printf '  + %s\n' "$*"
  else
    "$@"
  fi
}

# True if $1 is a symlink that points somewhere inside this repo's skills/ dir.
is_ours() {
  [[ -L "$1" ]] && [[ "$(readlink "$1")" == "$SKILLS_DIR"/* ]]
}

resolve_targets() {
  if [[ -n "${SKILLS_TARGETS:-}" ]]; then
    tr ':' '\n' <<<"$SKILLS_TARGETS" | sed '/^$/d'
    return
  fi
  local entry
  for entry in "${DEFAULT_TARGETS[@]}"; do
    [[ -d "${entry%%|*}" ]] && printf '%s\n' "${entry##*|}"
  done
  return 0
}

# Remove links into this repo whose skill no longer exists (or all of them on --uninstall).
prune() {
  local target="$1" link
  [[ -d "$target" ]] || return 0
  for link in "$target"/*; do
    is_ours "$link" || continue
    if ((UNINSTALL)) || [[ ! -e "$link" ]]; then
      run rm "$link"
      info "removed $(basename "$link")"
    fi
  done
}

link_skills() {
  local target="$1" src name dest
  run mkdir -p "$target"
  for src in "$SKILLS_DIR"/*/; do
    src="${src%/}"
    name="$(basename "$src")"
    dest="$target/$name"

    if [[ ! -f "$src/SKILL.md" ]]; then
      warn "skipping $name (no SKILL.md)"
      continue
    fi

    if [[ -L "$dest" ]]; then
      if [[ "$(readlink "$dest")" == "$src" ]]; then
        continue # already linked
      elif ! is_ours "$dest"; then
        warn "skipping $name ($dest is a symlink to $(readlink "$dest"))"
        continue
      fi
      run rm "$dest"
    elif [[ -e "$dest" ]]; then
      warn "skipping $name ($dest already exists and is not a symlink)"
      continue
    fi

    run ln -s "$src" "$dest"
    info "linked $name"
  done
}

shopt -s nullglob

# (No mapfile: macOS still ships bash 3.2.)
targets=()
while IFS= read -r target; do
  targets+=("$target")
done < <(resolve_targets)

if ((${#targets[@]} == 0)); then
  echo "No agent harnesses found. Set SKILLS_TARGETS to link somewhere explicitly." >&2
  exit 1
fi

for target in "${targets[@]}"; do
  echo "$target"
  prune "$target"
  ((UNINSTALL)) || link_skills "$target"
done
