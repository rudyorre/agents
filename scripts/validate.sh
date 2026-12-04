#!/usr/bin/env bash
#
# Lint every skill in skills/:
#   - directory name is lowercase-hyphenated
#   - SKILL.md exists and opens with a closed YAML frontmatter block
#   - frontmatter `name` matches the directory name (<= 64 chars)
#   - frontmatter `description` is present and non-empty (<= 1024 chars)
# and that rules/global.md exists, its vendored blocks are untouched, and the
# always-on footprint stays within budget (scripts/footprint.py).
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

# Global rules must exist, vendored blocks must be untouched, and the always-on
# footprint (rules + skill descriptions) must stay within budget.
if [[ ! -f "$REPO_DIR/rules/global.md" ]]; then
  fail "rules" "missing rules/global.md"
else
  python3 "$REPO_DIR/scripts/vendor.py" check >/dev/null || fail "rules" "vendored block check failed (see above)"
  python3 "$REPO_DIR/scripts/footprint.py" >/dev/null || fail "footprint" "over budget (see above)"
fi

if ((status == 0)); then
  echo "✓ $count skill(s) and global rules valid"
fi
exit "$status"
