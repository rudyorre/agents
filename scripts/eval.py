#!/usr/bin/env python3
"""Rough, local evals for the skills and rules in this repo.

Runs real headless agent sessions (`agy -p --output-format stream-json`) in throwaway
workspaces and compares *arms* (versions of a skill or rule) on two kinds of cases from
skills/<name>/evals/evals.json (or rules/evals/<name>.json for rules):

  triggers  Does the agent load the skill when it should, and stay away when it shouldn't?
            Scored as recall (should_trigger: true) and specificity (should_trigger: false).
  tasks     Does the agent do the job well, and how many tokens does it take?
            Scored with deterministic checks against the final response and tool calls.

Arms:
  baseline  The skill is shadowed by an inert stub (approximates "no skill").
  <ref>     The skill as of a git ref (--against main, --against HEAD~3, ...).
  current   The skill in the working tree.

The arm's copy of the skill goes in the workspace's .agents/skills/, which takes
precedence over the globally installed copy, so evals work with the repo installed.

Rule evals (tasks only) A/B a block of rules: the `baseline` arm gets nothing extra, the
other arms get the rule text as the workspace's AGENTS.md, which harnesses load on top of
the global rules. That measures what *adding* the rule changes, so it's only clean while
the rule isn't already in your live global rules (the harness warns if it is).

Usage:
  scripts/eval.py run <skill> [--against REF]... [-n RUNS] [--only triggers|tasks] [options]
  scripts/eval.py report <skill | .evals/file.json>
  scripts/eval.py lint
  scripts/eval.py list
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import io
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_DIR / "skills"
RULE_EVALS_DIR = REPO_DIR / "rules" / "evals"
LIVE_GLOBAL_RULES = Path.home() / ".gemini" / "config" / "AGENTS.md"
RESULTS_DIR = REPO_DIR / ".evals"
DEFAULT_WORK_DIR = Path.home() / ".cache" / "agents-evals"
# Evals run many sessions, so default to the cheapest model. Use `--model default` for agy's own default.
DEFAULT_MODEL = os.environ.get("AGENTS_EVAL_MODEL", "gemini-4-hydrogen-low")
# Runs bigger than this (or with -n > 1, or another model) ask for confirmation first.
MAX_UNCONFIRMED_SESSIONS = 40

# Agent sessions and check commands get these appended to PATH, since a harness or
# non-login shell often lacks the user's bin dirs (where node, uv, etc. live).
# Strip parent harness session env vars so evals run in a clean standalone context.
EXTRA_PATH = [str(Path.home() / ".local" / "bin"), "/opt/homebrew/bin", "/usr/local/bin"]
STRIP_ENV = {"T3CODE_THREAD_ID", "CLAUDE_CODE_REMOTE_SESSION_ID"}
ENV = {
    **{k: v for k, v in os.environ.items() if k not in STRIP_ENV},
    "PATH": os.pathsep.join([os.environ.get("PATH", ""), *EXTRA_PATH]),
}

CHECK_TYPES = {
    "response_matches",      # {"pattern": regex}            reply or files it wrote match
    "response_not_matches",  # {"pattern": regex}            neither reply nor files it wrote match
    "tool_called",           # {"tool": name?, "pattern": regex?}  some tool call matches
    "tool_not_called",       # {"tool": name?, "pattern": regex?}  no tool call matches
    "skill_read",            # {"expected": bool}            the arm's SKILL.md was read
    "command",               # {"run": shell}                exits 0 in the workspace afterwards
}

BASELINE_STUB = """---
name: {name}
description: Disabled placeholder used as an evaluation baseline. Never use this skill.
---

This skill is disabled for this run. Continue without it.
"""


# --------------------------------------------------------------------------- eval files


def eval_file(name: str) -> Path:
    """skills/<name>/evals/evals.json, or rules/evals/<name>.json for a rule."""
    skill = SKILLS_DIR / name / "evals" / "evals.json"
    rule = RULE_EVALS_DIR / f"{name}.json"
    return rule if rule.is_file() and not skill.is_file() else skill


def is_rule(data: dict) -> bool:
    return "rule_name" in data


def load_evals(name: str) -> dict:
    path = eval_file(name)
    if not path.is_file():
        sys.exit(f"No evals for '{name}': expected skills/{name}/evals/evals.json or rules/evals/{name}.json")
    return json.loads(path.read_text())


def rule_text(data: dict, ref: str | None = None) -> str | None:
    """The rule block under test: `source` is a file, optionally `#name` of a vendored block."""
    rel, _, block = data["source"].partition("#")
    if ref is None:
        path = REPO_DIR / rel
        text = path.read_text() if path.is_file() else None
    else:
        out = subprocess.run(["git", "-C", str(REPO_DIR), "show", f"{ref}:{rel}"], capture_output=True, text=True)
        text = out.stdout if out.returncode == 0 else None
    if text is None or not block:
        return text
    m = re.search(rf"<!-- BEGIN vendored: {re.escape(block)} \|.*?-->\n(.*?)\n<!-- END vendored: {re.escape(block)} -->",
                  text, re.S)
    return m.group(1) if m else None


def lint_evals(name: str, data: dict) -> list[str]:
    errors = []
    if is_rule(data):
        if data.get("rule_name") != name:
            errors.append(f"rule_name must be '{name}'")
        if not data.get("source") or rule_text(data) is None:
            errors.append(f"source '{data.get('source')}' doesn't resolve to rule text")
        if data.get("triggers"):
            errors.append("rule evals have tasks only (rules don't trigger)")
    elif data.get("skill_name") != name:
        errors.append(f"skill_name must be '{name}'")
    if not isinstance(data.get("requires", []), list):
        errors.append("requires must be a list of commands, e.g. [\"node\"]")
    triggers = data.get("triggers", [])
    tasks = data.get("tasks", [])
    if not triggers and not tasks:
        errors.append("needs at least one trigger or task")
    for i, t in enumerate(triggers):
        if not isinstance(t.get("query"), str) or not isinstance(t.get("should_trigger"), bool):
            errors.append(f"triggers[{i}] needs a string 'query' and a boolean 'should_trigger'")
    if triggers and all(t.get("should_trigger") for t in triggers):
        errors.append("triggers need some should_trigger: false cases (near-misses)")
    ids = set()
    for i, task in enumerate(tasks):
        where = f"tasks[{i}]"
        if not task.get("id") or task["id"] in ids:
            errors.append(f"{where} needs a unique 'id'")
        ids.add(task.get("id"))
        if not isinstance(task.get("prompt"), str):
            errors.append(f"{where} needs a 'prompt'")
        if task.get("mode", "plan") not in ("plan", "accept-edits", "auto"):
            errors.append(f"{where} mode must be plan, accept-edits, or auto")
        if not isinstance(task.get("files", {}), dict):
            errors.append(f"{where} files must map relative paths to contents")
        checks = task.get("checks") or []
        if not checks:
            errors.append(f"{where} needs at least one check")
        for j, c in enumerate(checks):
            kind = c.get("type")
            if kind not in CHECK_TYPES:
                errors.append(f"{where}.checks[{j}] unknown type '{kind}'")
                continue
            for key in ("pattern",):
                if key in c:
                    try:
                        re.compile(c[key])
                    except re.error as e:
                        errors.append(f"{where}.checks[{j}] bad regex: {e}")
            if kind in ("response_matches", "response_not_matches") and "pattern" not in c:
                errors.append(f"{where}.checks[{j}] needs 'pattern'")
            if kind == "command" and "run" not in c:
                errors.append(f"{where}.checks[{j}] needs 'run'")
            if kind == "skill_read" and is_rule(data):
                errors.append(f"{where}.checks[{j}] skill_read doesn't apply to rules")
    return errors


def subjects_with_evals() -> list[str]:
    skills = [p.parent.parent.name for p in SKILLS_DIR.glob("*/evals/evals.json")]
    rules = [p.stem for p in RULE_EVALS_DIR.glob("*.json")]
    return sorted(set(skills + rules))


# --------------------------------------------------------------------------- arms


def materialize_arm(skill: str, arm: str, dest: Path) -> None:
    """Write the arm's version of the skill (without its evals/) to dest."""
    if arm == "baseline":
        dest.mkdir(parents=True)
        (dest / "SKILL.md").write_text(BASELINE_STUB.format(name=skill))
        return
    if arm == "current":
        src = SKILLS_DIR / skill
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns("evals", "__pycache__"))
        return
    # A git ref: export skills/<skill> at that ref.
    try:
        blob = subprocess.run(
            ["git", "-C", str(REPO_DIR), "archive", "--format=tar", arm, f"skills/{skill}"],
            check=True, capture_output=True,
        ).stdout
    except subprocess.CalledProcessError as e:
        sys.exit(f"Can't export skills/{skill} at '{arm}': {e.stderr.decode().strip()}")
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
            try:
                tar.extractall(tmp, filter="data")  # Python 3.12+
            except TypeError:
                tar.extractall(tmp)
        shutil.copytree(Path(tmp) / "skills" / skill, dest,
                        ignore=shutil.ignore_patterns("evals", "__pycache__"))


# --------------------------------------------------------------------------- agent runs


class Trace:
    def __init__(self) -> None:
        self.response = ""
        self.tools: list[tuple[str, dict]] = []
        self.usage = {"input": 0, "output": 0, "thinking": 0, "cache_read": 0}
        self.status = "UNKNOWN"
        self.duration = 0.0
        self.stopped_early = False
        self.error = ""
        self.artifacts: dict[str, str] = {}  # files the agent wrote (e.g. plan-mode plans)

    @property
    def answer(self) -> str:
        """What the agent delivered: its final reply plus any files it wrote.

        In plan mode the substance often lives in a written plan, with the reply just linking to it.
        """
        return "\n\n".join([self.response, *self.artifacts.values()])

    @property
    def tokens(self) -> int:
        """Everything the model processed or produced, cached or not."""
        u = self.usage
        return u["input"] + u["cache_read"] + u["output"] + u["thinking"]

    def to_json(self) -> dict:
        return {
            "status": self.status, "duration": round(self.duration, 1), "tokens": self.tokens,
            "usage": self.usage, "stopped_early": self.stopped_early, "error": self.error,
            "tools": [{"tool": n, "params": p} for n, p in self.tools],
            "response": self.response, "artifacts": self.artifacts,
        }


def agy_binary() -> str:
    found = os.environ.get("AGY") or shutil.which("agy") or str(Path.home() / ".local/bin/agy")
    if not Path(found).exists():
        sys.exit("Can't find the `agy` CLI. Install it or set AGY=/path/to/agy.")
    return found


def skill_read_paths(trace: Trace, skill: str) -> list[str]:
    pattern = re.compile(r"[^\s\"']*[/\\]" + re.escape(skill) + r"[/\\]SKILL\.md")
    paths = []
    for _, params in trace.tools:
        paths += pattern.findall(json.dumps(params).replace("\\/", "/"))
    return paths


def _killpg(pid: int, sig: int) -> None:
    try:
        os.killpg(pid, sig)
    except ProcessLookupError:
        pass


def run_agent(prompt: str, workdir: Path, opts, mode: str, stop=None) -> Trace:
    cmd = [agy_binary(), "-p", prompt, "--output-format", "stream-json", "--mode", mode,
           "--print-timeout", f"{opts.timeout}s"]
    if opts.effort:
        cmd += ["--effort", opts.effort]
    if opts.model and opts.model != "default":
        cmd += ["--model", opts.model]

    trace = Trace()
    text_parts = []
    started = time.monotonic()
    proc = subprocess.Popen(cmd, cwd=workdir, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, start_new_session=True, env=ENV)
    killer = threading.Timer(opts.timeout + 30, _killpg, args=(proc.pid, signal.SIGKILL))
    killer.start()
    try:
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            step = event.get("step_update") or {}
            usage = step.get("usage")
            if usage and step.get("state") == "DONE":
                for ours, theirs in (("input", "input_tokens"), ("output", "output_tokens"),
                                     ("thinking", "thinking_tokens"), ("cache_read", "cache_read_tokens")):
                    trace.usage[ours] += int(usage.get(theirs) or 0)
            if step.get("step_type") == "tool" and step.get("state") == "DONE":
                info = step.get("tool_info") or {}
                trace.tools.append((step.get("tool_name") or info.get("name", "?"), info.get("parameters") or {}))
            if step.get("text_delta"):
                text_parts.append(step["text_delta"])
            if event.get("event") == "result":
                result = event.get("result") or {}
                trace.status = result.get("status", "UNKNOWN")
                trace.response = result.get("response") or "".join(text_parts)
            if stop and stop(trace):
                trace.stopped_early = True
                trace.status = "STOPPED"
                _killpg(proc.pid, signal.SIGTERM)
                break
        proc.wait(timeout=30)
    except Exception as e:  # noqa: BLE001 - report, don't crash the whole eval
        trace.error = str(e)
        _killpg(proc.pid, signal.SIGKILL)
    finally:
        killer.cancel()
    if not trace.response:
        trace.response = "".join(text_parts)
    if trace.status == "UNKNOWN" and proc.returncode not in (0, None) and not trace.stopped_early:
        trace.error = trace.error or (proc.stderr.read()[-500:] if proc.stderr else "")
        trace.status = "ERROR"
    trace.duration = time.monotonic() - started
    collect_artifacts(trace)
    return trace


def collect_artifacts(trace: Trace, limit: int = 50_000) -> None:
    """Read back files the agent wrote; the event stream only carries their paths."""
    for name, params in trace.tools:
        if not re.search(r"write|edit|replace", name):
            continue
        path = params.get("Path") or params.get("TargetFile") or params.get("path")
        if path and Path(path).is_file():
            try:
                trace.artifacts[path] = Path(path).read_text(errors="replace")[:limit]
            except OSError:
                pass


def make_workspace(root: Path, name: str, data: dict, arm: str, files: dict) -> Path:
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    if not is_rule(data):
        materialize_arm(name, arm, root / ".agents" / "skills" / name)
    elif arm != "baseline":
        text = rule_text(data, None if arm == "current" else arm)
        if text is None:
            sys.exit(f"Can't find rule '{data['source']}' at '{arm}'")
        with (root / "AGENTS.md").open("a") as f:  # on top of any fixture AGENTS.md
            f.write(("\n\n" if (root / "AGENTS.md").stat().st_size else "") + text + "\n")
    # Commit the starting state so checks can measure the agent's diff (`git diff HEAD`).
    subprocess.run("git add -A && git -c user.name=eval -c user.email=eval@localhost "
                   "commit -qm fixture --allow-empty", shell=True, cwd=root, check=True)
    return root


# --------------------------------------------------------------------------- scoring


def tool_matches(trace: Trace, check: dict) -> bool:
    for name, params in trace.tools:
        if check.get("tool") and name != check["tool"]:
            continue
        if check.get("pattern") and not re.search(check["pattern"], json.dumps(params), re.I):
            continue
        return True
    return False


def run_check(check: dict, trace: Trace, workdir: Path, skill: str) -> bool:
    kind = check["type"]
    if kind == "response_matches":
        return bool(re.search(check["pattern"], trace.answer, re.I | re.M))
    if kind == "response_not_matches":
        return not re.search(check["pattern"], trace.answer, re.I | re.M)
    if kind == "tool_called":
        return tool_matches(trace, check)
    if kind == "tool_not_called":
        return not tool_matches(trace, check)
    if kind == "skill_read":
        return bool(skill_read_paths(trace, skill)) == check.get("expected", True)
    if kind == "command":
        return subprocess.run(check["run"], shell=True, cwd=workdir, env=ENV,
                              capture_output=True).returncode == 0
    raise ValueError(kind)


def run_case(case: dict, opts, skill: str, data: dict, arm: str, run_root: Path) -> dict:
    kind, idx, run = case["kind"], case["index"], case["run"]
    workdir = run_root / arm / f"{kind}-{idx}-{run}"
    item = case["item"]
    if kind == "trigger":
        make_workspace(workdir, skill, data, arm, {})
        # Stop once the skill loads, or after a few tool calls without it: agents load skills
        # up front, so running the whole task wouldn't change the answer, just burn tokens.
        def stop(t: Trace) -> bool:
            return bool(skill_read_paths(t, skill)) or len(t.tools) >= opts.trigger_steps
        trace = run_agent(item["query"], workdir, opts, "plan", stop)
        reads = skill_read_paths(trace, skill)
        triggered = bool(reads)
        result = {"triggered": triggered, "passed": triggered == item["should_trigger"],
                  "leaked_global": any(not p.startswith(str(workdir)) for p in reads)}
    else:
        make_workspace(workdir, skill, data, arm, item.get("files", {}))
        trace = run_agent(item["prompt"], workdir, opts, item.get("mode", "plan"))
        # The baseline arm has no real skill, so "did it load the skill" checks don't apply.
        applicable = [c for c in item["checks"] if not (arm == "baseline" and c["type"] == "skill_read")]
        checks = [{"check": c, "passed": run_check(c, trace, workdir, skill)} for c in applicable]
        result = {"checks": checks, "passed": all(c["passed"] for c in checks)}
    if not opts.keep:
        shutil.rmtree(workdir, ignore_errors=True)
    return {**case, "arm": arm, **result, "trace": trace.to_json()}


# --------------------------------------------------------------------------- reporting


def fmt_tokens(n: float) -> str:
    return f"{n / 1000:.1f}k" if n >= 1000 else f"{n:.0f}"


def summarize(results: list[dict], arms: list[str], data: dict) -> str:
    out = []
    by = lambda arm, kind: [r for r in results if r["arm"] == arm and r["kind"] == kind]

    trigger_arms = [a for a in arms if a != "baseline" and by(a, "trigger")]
    if trigger_arms:
        out.append("Triggers")
        out.append(f"  {'':<28}" + "".join(f"{a:>18}" for a in trigger_arms))
        for label, want in (("recall (should load)", True), ("specificity (should not)", False)):
            row = f"  {label:<28}"
            for a in trigger_arms:
                rs = [r for r in by(a, "trigger") if r["item"]["should_trigger"] == want]
                row += f"{sum(r['passed'] for r in rs):>13}/{len(rs):<4}" if rs else f"{'-':>18}"
            out.append(row)
        misses = {}
        for r in results:
            if r["kind"] == "trigger" and not r["passed"] and r["arm"] in trigger_arms:
                misses.setdefault((r["item"]["query"], r["item"]["should_trigger"]), set()).add(r["arm"])
        for (query, want), miss_arms in misses.items():
            what = "missed" if want else "false positive"
            out.append(f"    ✗ {what} [{', '.join(a for a in trigger_arms if a in miss_arms)}]: {query[:70]}")
        if any(r.get("leaked_global") for r in results):
            out.append("    ! some runs read the globally installed SKILL.md instead of the arm's copy")
        out.append("")

    task_arms = [a for a in arms if by(a, "task")]
    if task_arms:
        out.append("Tasks")
        out.append(f"  {'':<28}" + "".join(f"{a:>18}" for a in task_arms))
        for task in data.get("tasks", []):
            row = f"  {task['id'][:28]:<28}"
            for a in task_arms:
                rs = [r for r in by(a, "task") if r["item"]["id"] == task["id"]]
                ok = sum(sum(c["passed"] for c in r["checks"]) for r in rs)
                total = sum(len(r["checks"]) for r in rs)
                row += f"{ok:>13}/{total:<4}"
            out.append(row)
        for label, fn in (("all checks pass", None), ("median tokens", "tokens"), ("median seconds", "duration")):
            row = f"  {label:<28}"
            base = None
            for a in task_arms:
                rs = by(a, "task")
                if fn is None:
                    row += f"{sum(r['passed'] for r in rs):>13}/{len(rs):<4}"
                    continue
                value = statistics.median(r["trace"][fn] for r in rs)
                cell = fmt_tokens(value) if fn == "tokens" else f"{value:.0f}"
                if base is None:
                    base = value
                elif base:
                    cell += f" ({(value - base) / base:+.0%})"
                row += f"{cell:>18}"
            out.append(row)
        failed = [(r["arm"], r["item"]["id"], c["check"]) for r in results if r["kind"] == "task"
                  for c in r["checks"] if not c["passed"]]
        seen = set()
        for arm, tid, check in failed:
            desc = check.get("description") or json.dumps({k: v for k, v in check.items() if k != "type"})[:60]
            key = (arm, tid, desc)
            if key not in seen:
                seen.add(key)
                out.append(f"    ✗ [{arm}] {tid}: {check['type']} {desc}")
    errors = [r for r in results if r["trace"]["status"] == "ERROR" or r["trace"]["error"]]
    if errors:
        out.append(f"\n  ! {len(errors)} run(s) errored; see the JSON report for details")
    return "\n".join(out)


def markdown(report: dict, data: dict) -> str:
    """PR-ready summary of a saved report."""
    results, arms = report["results"], report["arms"]
    by = lambda arm, kind: [r for r in results if r["arm"] == arm and r["kind"] == kind]

    def delta(value: float, base: float | None) -> str:
        return f" ({(value - base) / base:+.0%})" if base else ""

    rows = []
    for label, want in (("Trigger recall", True), ("Trigger specificity", False)):
        cells = []
        for a in arms:
            rs = [r for r in by(a, "trigger") if r["item"]["should_trigger"] == want]
            cells.append(f"{sum(r['passed'] for r in rs)}/{len(rs)}" if rs else "—")
        if any(c != "—" for c in cells):
            rows.append((label, cells))
    if any(by(a, "task") for a in arms):
        rows.append(("Tasks fully passing",
                     [f"{sum(r['passed'] for r in by(a, 'task'))}/{len(by(a, 'task'))}" for a in arms]))
        for label, key, fmt in (("Median tokens per task", "tokens", fmt_tokens),
                                ("Median seconds per task", "duration", lambda v: f"{v:.0f}")):
            base, cells = None, []
            for a in arms:
                rs = by(a, "task")
                if not rs:
                    cells.append("—")
                    continue
                value = statistics.median(r["trace"][key] for r in rs)
                cells.append(fmt(value) + ("" if base is None else delta(value, base)))
                base = value if base is None else base
            rows.append((label, cells))

    total = sum(r["trace"]["tokens"] for r in results)
    lines = [
        f"#### Evals: `{report['skill']}`",
        "",
        f"`{report.get('model') or 'default'}`, {report.get('runs', 1)} run(s) per case, "
        f"{len(results)} sessions, {total / 1e6:.2f}M tokens total",
        "",
        "| | " + " | ".join(f"`{a}`" for a in arms) + " |",
        "|---|" + "---|" * len(arms),
    ]
    lines += [f"| {label} | " + " | ".join(cells) + " |" for label, cells in rows]

    failures = []
    for r in results:
        if r["passed"]:
            continue
        if r["kind"] == "trigger":
            what = "missed" if r["item"]["should_trigger"] else "false positive"
            failures.append(f"- `{r['arm']}` trigger {what}: {r['item']['query']}")
        else:
            for c in r["checks"]:
                if not c["passed"]:
                    desc = c["check"].get("description") or c["check"]["type"]
                    failures.append(f"- `{r['arm']}` {r['item']['id']}: {desc}")
    if failures:
        lines += ["", "<details><summary>Failures</summary>", "", *dict.fromkeys(failures), "", "</details>"]
    if report.get("escaped"):
        lines += ["", f"> [!WARNING]\n> Repos changed during the run: {', '.join(report['escaped'])}"]
    lines += ["", "**Token change:** _explain any increase, e.g. \"+15%: now reads the template first\"_"]
    return "\n".join(lines)


def snapshot(paths: list[Path]) -> dict:
    """git HEAD + status of repos the agent shouldn't touch, to detect sandbox escapes."""
    snap = {}
    for p in paths:
        if (p / ".git").exists():
            head = subprocess.run(["git", "-C", str(p), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
            status = subprocess.run(["git", "-C", str(p), "status", "--porcelain"], capture_output=True, text=True).stdout
            snap[str(p)] = head + status
    return snap


# --------------------------------------------------------------------------- commands


def cmd_run(opts) -> int:
    skill = opts.skill
    data = load_evals(skill)
    errors = lint_evals(skill, data)
    if errors:
        print("\n".join(f"✗ {skill}: {e}" for e in errors), file=sys.stderr)
        return 1

    missing = [c for c in data.get("requires", []) if not shutil.which(c, path=ENV["PATH"])]
    if missing:
        print(f"✗ {skill}: needs {', '.join(missing)} on PATH", file=sys.stderr)
        return 1

    arms = ([] if opts.no_baseline else ["baseline"]) + opts.against + ["current"]
    cases = []
    for run in range(opts.runs):
        if opts.only in (None, "triggers"):
            for i, t in enumerate(data.get("triggers", [])):
                for arm in arms:
                    if arm != "baseline":
                        cases.append(({"kind": "trigger", "index": i, "run": run, "item": t}, arm))
        if opts.only in (None, "tasks"):
            for i, t in enumerate(data.get("tasks", [])):
                for arm in arms:
                    cases.append(({"kind": "task", "index": i, "run": run, "item": t}, arm))

    if not cases:
        print(f"No cases to run for '{skill}' (check --only / --no-baseline).", file=sys.stderr)
        return 1

    # Guardrail: anything beyond one cheap run of one skill needs explicit approval.
    reasons = []
    if opts.runs > 1:
        reasons.append(f"-n {opts.runs}")
    if opts.model != DEFAULT_MODEL:
        reasons.append(f"model {opts.model} (default is {DEFAULT_MODEL})")
    if len(cases) > MAX_UNCONFIRMED_SESSIONS:
        reasons.append(f"{len(cases)} sessions (> {MAX_UNCONFIRMED_SESSIONS})")
    if reasons and not opts.yes:
        msg = f"This run is bigger than the default budget: {'; '.join(reasons)}."
        if sys.stdin.isatty():
            if input(f"{msg} Continue? [y/N] ").strip().lower() not in ("y", "yes"):
                return 1
        else:
            print(f"{msg}\nAsk the user first, then re-run with --yes.", file=sys.stderr)
            return 2

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_root = Path(opts.work_dir).expanduser() / f"{skill}-{stamp}"
    if is_rule(data):
        text = (rule_text(data) or "").strip()
        live_candidates = [LIVE_GLOBAL_RULES, *sorted((Path.home() / ".t3/userdata/providers/antigravity").glob("*/config/AGENTS.md"))]
        for live_path in live_candidates:
            if text and live_path.is_file() and text in live_path.read_text():
                print(f"! '{skill}' is already in your live global rules ({live_path}), so every arm"
                      " has it and the comparison isn't clean.", file=sys.stderr)
                break
    guarded = sorted({REPO_DIR, (Path.home() / "agents").resolve()})
    before = snapshot(guarded)

    print(f"{skill}: {len(cases)} agent runs across arms {', '.join(arms)} on {opts.model} (-j {opts.jobs})",
          file=sys.stderr)
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=opts.jobs) as pool:
        futures = [pool.submit(run_case, c, opts, skill, data, arm, run_root) for c, arm in cases]
        for n, f in enumerate(concurrent.futures.as_completed(futures), 1):
            r = f.result()
            results.append(r)
            label = r["item"].get("id") or r["item"].get("query", "")[:40]
            print(f"  [{n}/{len(cases)}] {r['arm']:<10} {r['kind']:<7} {'✓' if r['passed'] else '✗'} {label}",
                  file=sys.stderr)

    if not opts.keep:
        shutil.rmtree(run_root, ignore_errors=True)
    escaped = [p for p, s in snapshot(guarded).items() if before.get(p) != s]

    report = summarize(results, arms, data)
    print("\n" + report)
    if escaped:
        print(f"\n  ! these repos changed during the eval (an agent escaped the sandbox, or you edited"
              f" them meanwhile): {', '.join(escaped)}")

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{skill}-{stamp}.json"
    saved = {
        "skill": skill, "arms": arms, "runs": opts.runs, "effort": opts.effort, "model": opts.model,
        "escaped": escaped, "results": results,
    }
    out.write_text(json.dumps(saved, indent=2))
    print(f"\nFull report: {out.relative_to(REPO_DIR)}")
    if opts.markdown:
        print("\n" + markdown(saved, data))
    else:
        print(f"PR summary:  scripts/eval.py report {skill}")
    return 0


def cmd_report(opts) -> int:
    target = Path(opts.target)
    if not target.is_file():
        matches = sorted(RESULTS_DIR.glob(f"{opts.target}-*.json"))
        if not matches:
            sys.exit(f"No saved reports for '{opts.target}' in {RESULTS_DIR.relative_to(REPO_DIR)}/")
        target = matches[-1]
    report = json.loads(target.read_text())
    print(markdown(report, load_evals(report["skill"])))
    return 0


def cmd_lint(_opts) -> int:
    status = 0
    for skill in subjects_with_evals():
        try:
            errors = lint_evals(skill, json.loads(eval_file(skill).read_text()))
        except json.JSONDecodeError as e:
            errors = [f"invalid JSON: {e}"]
        for e in errors:
            print(f"✗ {skill}: {e}", file=sys.stderr)
            status = 1
    if status == 0:
        print(f"✓ evals for {len(subjects_with_evals())} skill(s)/rule(s) valid")
    return status


def cmd_list(_opts) -> int:
    for skill in sorted(p.name for p in SKILLS_DIR.iterdir() if (p / "SKILL.md").is_file()):
        path = SKILLS_DIR / skill / "evals" / "evals.json"
        if path.is_file():
            data = json.loads(path.read_text())
            print(f"{skill:<24} {len(data.get('triggers', []))} triggers, {len(data.get('tasks', []))} tasks")
        else:
            print(f"{skill:<24} (no evals)")
    for path in sorted(RULE_EVALS_DIR.glob("*.json")):
        data = json.loads(path.read_text())
        print(f"{path.stem:<24} rule ({data.get('source')}): {len(data.get('tasks', []))} tasks")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run a skill's evals")
    run.add_argument("skill")
    run.add_argument("--against", action="append", default=[], metavar="REF",
                     help="also evaluate the skill as of this git ref (repeatable)")
    run.add_argument("--no-baseline", action="store_true", help="skip the no-skill baseline arm")
    run.add_argument("--only", choices=["triggers", "tasks"])
    run.add_argument("-n", "--runs", type=int, default=1, help="repetitions per case (default 1; use 3+ to smooth noise)")
    run.add_argument("-j", "--jobs", type=int, default=4, help="parallel agent sessions (default 4)")
    run.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"])
    run.add_argument("--model", default=DEFAULT_MODEL,
                     help=f"model for every session (default {DEFAULT_MODEL}, or $AGENTS_EVAL_MODEL); "
                          "'default' uses agy's configured model; see `agy models`")
    run.add_argument("--trigger-steps", type=int, default=4,
                     help="stop a trigger run after this many tool calls without loading the skill (default 4)")
    run.add_argument("--timeout", type=int, default=300, help="seconds per agent run (default 300)")
    run.add_argument("--work-dir", default=str(DEFAULT_WORK_DIR),
                     help="where throwaway workspaces go; must be a trusted workspace path (default ~/.cache/agents-evals)")
    run.add_argument("--keep", action="store_true", help="keep workspaces for inspection")
    run.add_argument("--markdown", action="store_true", help="also print a PR-ready markdown summary")
    run.add_argument("-y", "--yes", action="store_true",
                     help="skip the confirmation for runs beyond the default budget")
    run.set_defaults(func=cmd_run)

    report = sub.add_parser("report", help="print a PR-ready markdown summary of a saved run")
    report.add_argument("target", help="skill name (latest run) or path to a .evals/*.json report")
    report.set_defaults(func=cmd_report)

    sub.add_parser("lint", help="validate every evals.json").set_defaults(func=cmd_lint)
    sub.add_parser("list", help="list skills and their eval counts").set_defaults(func=cmd_list)

    opts = parser.parse_args()
    return opts.func(opts)


if __name__ == "__main__":
    sys.exit(main())
