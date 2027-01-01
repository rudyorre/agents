#!/usr/bin/env python3
"""Report and enforce the always-on context footprint of this repo.

Everything here that a harness loads on *every* turn, whether or not it's used:
  - rules/global.md (the global rules file)
  - each skill's name + description (the routing index; bodies load on demand)

Every always-on token is paid on every turn of every session, so this keeps growth
visible (a per-PR delta) and bounded (budgets). Tokens are estimated as chars / 4.

Usage:
  scripts/footprint.py                    # report + enforce budgets
  scripts/footprint.py --against main     # also show the change vs a git ref
  scripts/footprint.py --markdown ...     # markdown table (for PRs / CI summaries)
  scripts/footprint.py --installed        # also inspect non-repo installed skills & MCPs
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent

# Budgets, in estimated tokens unless noted. Raise them deliberately, in their own PR.
RULES_BUDGET = 1500             # rules/global.md
DESCRIPTION_BUDGET_CHARS = 500  # per skill description (the spec's hard cap is 1024)
TOTAL_BUDGET = 2500             # rules + every skill's name/description


def tokens(text: str) -> int:
    return (len(text) + 3) // 4


def read_at(ref: str | None, rel: str) -> str | None:
    if ref is None:
        path = REPO_DIR / rel
        return path.read_text() if path.is_file() else None
    out = subprocess.run(["git", "-C", str(REPO_DIR), "show", f"{ref}:{rel}"], capture_output=True, text=True)
    return out.stdout if out.returncode == 0 else None


def list_skills(ref: str | None) -> list[str]:
    if ref is None:
        return sorted(p.parent.name for p in (REPO_DIR / "skills").glob("*/SKILL.md"))
    out = subprocess.run(["git", "-C", str(REPO_DIR), "ls-tree", "--name-only", f"{ref}:skills"],
                         capture_output=True, text=True)
    return sorted(n for n in out.stdout.split() if read_at(ref, f"skills/{n}/SKILL.md") is not None)


def description(skill_md: str) -> str:
    """name + description as the harness indexes them (folded YAML joined to one line)."""
    fm = skill_md.split("---", 2)[1] if skill_md.startswith("---") else ""
    name = re.search(r"^name:\s*(.+)$", fm, re.M)
    desc, grab = [], False
    for line in fm.splitlines():
        if line.startswith("description:"):
            first = line.split(":", 1)[1].strip()
            if first not in (">", ">-", "|", "|-"):
                desc.append(first)
            grab = True
        elif grab and line.startswith((" ", "\t")):
            desc.append(line.strip())
        elif grab:
            break
    return f"{name.group(1).strip() if name else ''}: {' '.join(desc)}"


def verify_ref(ref: str) -> None:
    out = subprocess.run(["git", "-C", str(REPO_DIR), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit(f"Unknown git ref '{ref}'")


def measure(ref: str | None) -> dict:
    if ref is not None:
        verify_ref(ref)
    rules = read_at(ref, "rules/global.md") or ""
    skills = {s: description(read_at(ref, f"skills/{s}/SKILL.md") or "") for s in list_skills(ref)}
    return {
        "rules": tokens(rules),
        "skills": {s: tokens(d) for s, d in skills.items()},
        "desc_chars": {s: len(d.split(": ", 1)[-1]) for s, d in skills.items()},
        "total": tokens(rules) + sum(tokens(d) for d in skills.values()),
    }


def measure_installed_extras(repo_skills: set[str]) -> tuple[dict[str, int], list[str]]:
    """Estimate always-on tokens for non-repo skills and list active MCP servers."""
    extra_skills: dict[str, int] = {}
    skills_dir = Path.home() / ".gemini" / "config" / "skills"
    if skills_dir.is_dir():
        for p in sorted(skills_dir.glob("*/SKILL.md")):
            name = p.parent.name
            if name not in repo_skills:
                extra_skills[name] = tokens(description(p.read_text(encoding="utf-8", errors="replace")))
    mcps: list[str] = []
    mcp_cfg = Path.home() / ".gemini" / "config" / "mcp_config.json"
    if mcp_cfg.is_file():
        try:
            servers = json.loads(mcp_cfg.read_text(encoding="utf-8")).get("mcpServers", {})
            mcps = sorted(k for k, v in servers.items() if isinstance(v, dict) and not v.get("disabled"))
        except (OSError, json.JSONDecodeError):
            pass
    return extra_skills, mcps


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--against", metavar="REF", help="show the change vs this git ref")
    parser.add_argument("--markdown", action="store_true", help="print a markdown table")
    parser.add_argument("--installed", action="store_true",
                        help="also report non-repo installed skills and active MCP servers")
    opts = parser.parse_args()

    now = measure(None)
    before = measure(opts.against) if opts.against else None

    def cell(value: int, old: int | None) -> str:
        if old is None:
            return f"{value}"
        diff = value - old
        return f"{value} ({diff:+d})" if diff else f"{value}"

    rows = [("rules/global.md", now["rules"], before and before["rules"], RULES_BUDGET)]
    for s, t in now["skills"].items():
        rows.append((f"skill: {s}", t, before and before["skills"].get(s, 0), None))
    if before:
        for s in sorted(before["skills"].keys() - now["skills"].keys()):
            rows.append((f"skill: {s} (removed)", 0, before["skills"][s], None))
    rows.append(("**always-on total**" if opts.markdown else "always-on total",
                 now["total"], before and before["total"], TOTAL_BUDGET))

    if opts.markdown:
        print("#### Always-on context footprint (≈ tokens per turn)\n")
        print(f"| | tokens{' (Δ vs ' + opts.against + ')' if before else ''} | budget |\n|---|---|---|")
        for label, value, old, budget in rows:
            print(f"| {label} | {cell(value, old)} | {budget or ''} |")
    else:
        width = max(len(r[0]) for r in rows)
        for label, value, old, budget in rows:
            print(f"  {label:<{width}}  {cell(value, old):>14}  {('/ ' + str(budget)) if budget else ''}")

    if opts.installed:
        extras, mcps = measure_installed_extras(set(now["skills"].keys()))
        if extras or mcps:
            print("\nInstalled outside this repo (not in CI budget):")
            for name, tok in extras.items():
                print(f"  extra skill: {name:<24} {tok:>6} tok")
            if extras:
                print(f"  effective total (+extras)        {now['total'] + sum(extras.values()):>6} tok")
            if mcps:
                print(f"  active MCP servers ({len(mcps)}):         {', '.join(mcps)}")

    errors = []
    if now["rules"] > RULES_BUDGET:
        errors.append(f"rules/global.md is ~{now['rules']} tokens (budget {RULES_BUDGET}); move procedures into skills")
    for s, chars in now["desc_chars"].items():
        if chars > DESCRIPTION_BUDGET_CHARS:
            errors.append(f"{s}: description is {chars} chars (budget {DESCRIPTION_BUDGET_CHARS})")
    if now["total"] > TOTAL_BUDGET:
        errors.append(f"always-on total is ~{now['total']} tokens (budget {TOTAL_BUDGET})")
    for e in errors:
        print(f"✗ {e}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
