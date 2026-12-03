#!/usr/bin/env bash
#
# Lint every skill in skills/:
#   - directory name is lowercase-hyphenated
#   - SKILL.md exists and opens with a closed YAML frontmatter block
#   - frontmatter `name` matches the directory name (<= 64 chars)
#   - frontmatter `description` is present and non-empty (<= 1024 chars)
# and that rules/global.md exists and stays small (it's loaded on every turn).
#
# Usage: scripts/validate.sh

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
status=0
count=0

fail() {
  printf '✗ %s: %s\n' "$1" "$2" >&2
  status=1
}

shopt -s nullglob
for dir in "$REPO_DIR"/skills/*/; do
  dir="${dir%/}"
  skill="$(basename "$dir")"
  file="$dir/SKILL.md"
  count=$((count + 1))

  if [[ ! "$skill" =~ ^[a-z0-9]+(-[a-z0-9]+)*$ ]]; then
    fail "$skill" "directory name must be lowercase-hyphenated"
  fi

  if [[ ! -f "$file" ]]; then
    fail "$skill" "missing SKILL.md"
    continue
  fi

  if [[ "$(head -n 1 "$file")" != "---" ]] || [[ "$(grep -c '^---$' "$file")" -lt 2 ]]; then
    fail "$skill" "SKILL.md must open with a YAML frontmatter block delimited by ---"
    continue
  fi

  frontmatter="$(awk 'NR == 1 { next } /^---$/ { exit } { print }' "$file")"

  name="$(sed -n 's/^name:[[:space:]]*//p' <<<"$frontmatter" | head -n 1 | tr -d "\"'")"
  if [[ -z "$name" ]]; then
    fail "$skill" "frontmatter is missing 'name'"
  elif [[ "$name" != "$skill" ]]; then
    fail "$skill" "frontmatter name '$name' does not match directory name"
  elif ((${#name} > 64)); then
    fail "$skill" "name is longer than 64 characters"
  fi

  # Joins inline and folded (>- / |) descriptions into a single line.
  description="$(awk '
    /^description:/ { sub(/^description:[[:space:]]*/, ""); sub(/^[>|]-?$/, ""); d = $0; grab = 1; next }
    grab && /^[[:space:]]+/ { sub(/^[[:space:]]+/, ""); d = d (d == "" ? "" : " ") $0; next }
    grab { exit }
    END { print d }
  ' <<<"$frontmatter")"
  if [[ -z "$description" ]]; then
    fail "$skill" "frontmatter is missing a non-empty 'description'"
  elif ((${#description} > 1024)); then
    fail "$skill" "description is longer than 1024 characters"
  fi
done

# Global rules: always loaded, so keep them well under harness per-file caps (~24 KB).
rules="$REPO_DIR/rules/global.md"
if [[ ! -f "$rules" ]]; then
  fail "rules" "missing rules/global.md"
elif [[ "$(wc -c <"$rules")" -gt 16000 ]]; then
  fail "rules" "rules/global.md is over 16 KB; move procedures into skills"
fi

if ((status == 0)); then
  echo "✓ $count skill(s) and global rules valid"
fi
exit "$status"
