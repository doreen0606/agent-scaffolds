#!/usr/bin/env python3
"""Run a skill's behavior evals with and without the skill, then grade each run.

Evals live in plugins/<plugin>/evals/<skill>/behavior-eval.json. For each scenario and arm:
  1. copy the scenario's `files` into a fresh temp work dir
  2. arm "skill": copy the whole plugin into <workdir>/.plugin-under-test/ and link the skill
     into the folder the agent reads skills from, so bundled scripts can find the plugin's files
     arm "baseline": run with every skill disabled
  3. run the agent (ci/agents.py) on the query in that dir
  4. a judge call grades every expected_behavior item PASS/FAIL against the reply + files

  python3 ci/run_behavior_evals.py --skill NAME [--arm baseline|skill|both] [--agent claude]
                                   [--model M] [--judge-model M] [--backend cli|api] [--bare]
                                   [--scenario N] [--keep] [--out report.md]

Exit 0 when the skill arm passes every item, 1 otherwise, 2 on setup errors.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model_client import ModelError, complete  # noqa: E402
from agents import get_runner  # noqa: E402
from plugin_meta import Plugin, Skill, find_skill  # noqa: E402

PLUGIN_COPY = ".plugin-under-test"   # left out of the judge's snapshot
SNAPSHOT_FILE_LIMIT = 60             # keep the judge prompt bounded on large fixtures
# Per-file cap must exceed typical template sizes: at 6 KB the judge missed logic deep in a
# 13 KB script and failed correct work, and at 20 KB the end of a 25 KB one. The total budget keeps the prompt well under context.
SNAPSHOT_BYTES_PER_FILE = 50_000
SNAPSHOT_TOTAL_BYTES = 150_000

JUDGE_PROMPT = """You grade whether an AI agent's work meets each expected behavior.

Task given to the agent:
\"\"\"{query}\"\"\"

Agent's final reply:
\"\"\"{reply}\"\"\"

Files in the working directory after the run (path, then content, possibly truncated):
{snapshot}

Expected behaviors:
{criteria}

For each expected behavior decide PASS or FAIL from the evidence above only. If the evidence
is missing, FAIL. Reply with JSON only, no prose:
{{"results": [{{"index": 1, "pass": true, "evidence": "short quote or file reference"}}]}}"""


@dataclass
class ArmResult:
    arm: str
    passed: list[bool] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    error: str = ""

    @property
    def score(self) -> str:
        return f"{sum(self.passed)}/{len(self.passed)}" if self.passed else "error"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skill", required=True)
    parser.add_argument("--arm", choices=["baseline", "skill", "both"], default="both")
    parser.add_argument("--agent", default="claude", help="agent runtime under test (ci/agents.py)")
    parser.add_argument("--model", default="sonnet", help="model for the agent under test")
    parser.add_argument("--judge-model", default="claude-sonnet-5-6")
    parser.add_argument("--backend", choices=["cli", "api"], default="cli", help="judge backend")
    parser.add_argument("--bare", action="store_true", help="run agents with --bare (needs ANTHROPIC_API_KEY)")
    parser.add_argument("--scenario", type=int, action="append", help="1-based scenario index (repeatable)")
    parser.add_argument("--keep", action="store_true", help="keep work dirs for inspection")
    parser.add_argument("--out", type=Path, help="write a markdown report here")
    return parser.parse_args(argv)


def prepare_workdir(plugin: Plugin, skill: Skill, scenario: dict, arm: str, runner) -> Path:
    workdir = Path(tempfile.mkdtemp(prefix=f"behavior-{skill.name}-{arm}-"))
    evals_dir = plugin.evals_dir(skill.name)
    for entry in scenario.get("files", []):
        source = evals_dir / entry
        if source.is_dir():
            shutil.copytree(source, workdir, dirs_exist_ok=True)
        else:
            shutil.copy2(source, workdir / source.name)
    if arm == "skill":
        # Inside the work dir: agents refuse to run scripts that resolve outside it.
        installed = workdir / PLUGIN_COPY / plugin.name
        shutil.copytree(plugin.path, installed, ignore=plugin_copy_ignore(plugin.path))
        link = workdir / runner.skills_dir / skill.name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(installed / "skills" / skill.name)
    return workdir


def plugin_copy_ignore(root: Path):
    """Leave out the plugin's own evals and tests, which would give the answers away, but keep
    templates/tests: the generator writes those into the target repository."""
    top = {root / "evals", root / "tests"}

    def ignore(directory: str, names: list[str]) -> set[str]:
        return {n for n in names if n == "__pycache__" or Path(directory) / n in top}
    return ignore


def snapshot(workdir: Path, hidden: tuple[Path, ...] = ()) -> str:
    """Every file the agent left, except the skill under test and the plugin copy behind it."""
    hidden = (workdir / PLUGIN_COPY, *(workdir / h for h in hidden))
    files = [p for p in sorted(workdir.rglob("*"))
             if p.is_file() and not any(p == h or h in p.parents for h in hidden)]
    parts = []
    budget = SNAPSHOT_TOTAL_BYTES
    for path in files[:SNAPSHOT_FILE_LIMIT]:
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = "<binary>"
        if len(text) > SNAPSHOT_BYTES_PER_FILE:
            text = text[:SNAPSHOT_BYTES_PER_FILE] + "\n<truncated>"
        if budget <= 0:
            parts.append(f"--- {path.relative_to(workdir)}\n<omitted: snapshot budget exhausted>")
            continue
        text = text[:budget]
        budget -= len(text)
        parts.append(f"--- {path.relative_to(workdir)}\n{text}")
    if len(files) > SNAPSHOT_FILE_LIMIT:
        parts.append(f"<{len(files) - SNAPSHOT_FILE_LIMIT} more files omitted>")
    return "\n".join(parts) or "<no files>"


def grade(scenario: dict, reply: str, workdir: Path, args: argparse.Namespace,
          hidden: tuple[Path, ...] = ()) -> tuple[list[bool], list[str]]:
    criteria = scenario["expected_behavior"]
    prompt = JUDGE_PROMPT.format(
        query=scenario["query"], reply=reply[:8000], snapshot=snapshot(workdir, hidden),
        criteria="\n".join(f"{i}. {c}" for i, c in enumerate(criteria, 1)),
    )
    raw = complete(prompt, backend=args.backend, model=args.judge_model, max_tokens=2000)
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        raise ModelError(f"judge returned no JSON: {raw[:300]}")
    by_index = {r.get("index"): r for r in json.loads(match.group(0)).get("results", [])}
    passed = [bool(by_index.get(i, {}).get("pass")) for i in range(1, len(criteria) + 1)]
    evidence = [str(by_index.get(i, {}).get("evidence", "not graded")) for i in range(1, len(criteria) + 1)]
    return passed, evidence


def run_arm(plugin: Plugin, skill: Skill, scenario: dict, arm: str, args: argparse.Namespace, runner) -> ArmResult:
    result = ArmResult(arm)
    workdir = prepare_workdir(plugin, skill, scenario, arm, runner)
    try:
        reply = runner.run(workdir, scenario["query"], with_skill=arm == "skill", model=args.model, bare=args.bare)
        result.passed, result.evidence = grade(scenario, reply, workdir, args, (runner.skills_dir / skill.name,))
    except (ModelError, subprocess.TimeoutExpired) as exc:
        result.error = str(exc)
    finally:
        if args.keep:
            print(f"    kept work dir: {workdir}")
        else:
            shutil.rmtree(workdir, ignore_errors=True)
    return result


def render_report(skill: Skill, rows: list[tuple[int, dict, list[ArmResult]]], args: argparse.Namespace) -> str:
    lines = [f"# Behavior evals: {skill.name}", "",
             f"agent `{args.agent}` model `{args.model}`, judge `{args.judge_model}`", ""]
    for index, scenario, arms in rows:
        lines += [f"## Scenario {index}", "", f"> {scenario['query']}", ""]
        header = "| Expected behavior | " + " | ".join(a.arm for a in arms) + " |"
        lines += [header, "|" + " --- |" * (len(arms) + 1)]
        for i, criterion in enumerate(scenario["expected_behavior"]):
            cells = []
            for arm in arms:
                cells.append("error" if arm.error else ("PASS" if arm.passed[i] else "FAIL"))
            lines.append(f"| {criterion} | " + " | ".join(cells) + " |")
        lines.append("| **Score** | " + " | ".join(a.score for a in arms) + " |")
        for arm in arms:
            if arm.error:
                lines += ["", f"`{arm.arm}` error: {arm.error}"]
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    try:
        plugin, skill = find_skill(args.skill)
        runner = get_runner(args.agent)
    except (ValueError, ModelError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    scenarios = json.loads((plugin.evals_dir(skill.name) / "behavior-eval.json").read_text(encoding="utf-8"))
    arms = ["baseline", "skill"] if args.arm == "both" else [args.arm]
    selected = args.scenario or list(range(1, len(scenarios) + 1))

    rows = []
    for index in selected:
        scenario = scenarios[index - 1]
        print(f"Scenario {index}: {scenario['query'][:80]}")
        results = []
        for arm in arms:
            print(f"  running {arm} ...", flush=True)
            outcome = run_arm(plugin, skill, scenario, arm, args, runner)
            print(f"    {arm}: {outcome.error or outcome.score}")
            results.append(outcome)
        rows.append((index, scenario, results))

    report = render_report(skill, rows, args)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
        print(f"report written to {args.out}")
    else:
        print("\n" + report)
    skill_arms = [a for _, _, arms_ in rows for a in arms_ if a.arm == "skill"]
    return 0 if all(not a.error and all(a.passed) for a in skill_arms) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
