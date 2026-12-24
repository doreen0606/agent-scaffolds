"""Skill-level checks used by validate_plugins.py: frontmatter, body, evals and scripts."""
from __future__ import annotations

import ast
import json
import re
import subprocess
from pathlib import Path

from plugin_meta import Plugin, Skill
from report import Report

NAME_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
NAME_MAX = 64                  # Agent Skills spec
DESCRIPTION_MAX = 1024         # Agent Skills spec
DESCRIPTION_MIN = 40           # shorter cannot say both what and when
BODY_MAX_LINES = 500
TOC_THRESHOLD_LINES = 100
MIN_BEHAVIOR_SCENARIOS = 3
RESERVED_WORDS = ("anthropic", "claude", "openai", "codex")
FIRST_OR_SECOND_PERSON = re.compile(r"\b(I can|I will|I'll|you can|you should)\b", re.I)
XML_TAG = re.compile(r"<[^>]+>")
MD_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
SCORE_ROW = re.compile(r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|[^|]*\|\s*(\d+)/(\d+)\s*\|\s*(\d+)/(\d+)\s*\|", re.M)


def check_frontmatter(skill: Skill, tag: str, report: Report) -> None:
    name, desc = skill.name, skill.description
    if not skill.frontmatter:
        report.error(tag, "SKILL.md has no YAML frontmatter (--- ... ---)")
        return
    if name != skill.path.name:
        report.error(tag, f"frontmatter name '{name}' must equal folder name '{skill.path.name}'")
    if not NAME_PATTERN.match(name) or len(name) > NAME_MAX:
        report.error(tag, f"name must be lowercase words joined by single hyphens, at most {NAME_MAX} chars")
    for word in RESERVED_WORDS:
        if word in name:
            report.error(tag, f"name must not contain the model or vendor name '{word}'")
    if not DESCRIPTION_MIN <= len(desc) <= DESCRIPTION_MAX:
        report.error(tag, f"description is {len(desc)} chars; keep it {DESCRIPTION_MIN}-{DESCRIPTION_MAX} and say what and when")
    if XML_TAG.search(desc):
        report.error(tag, "description must not contain XML tags")
    if FIRST_OR_SECOND_PERSON.search(desc):
        report.error(tag, "description must be third person (it is injected into the system prompt)")
    if "not for" not in desc.lower():
        report.error(tag, "description needs a 'Not for ...' clause so near-misses stay quiet")


def check_body(skill: Skill, tag: str, report: Report) -> None:
    lines = skill.body.count("\n") + 1
    if lines > BODY_MAX_LINES:
        report.error(tag, f"SKILL.md body is {lines} lines; move detail into references/ (limit {BODY_MAX_LINES})")
    for target in MD_LINK.findall(skill.body):
        if re.match(r"^[a-z]+://|^#|^mailto:", target):
            continue
        relative = target.split("#", 1)[0]
        if relative and not (skill.path / relative).exists():
            report.error(tag, f"SKILL.md links to missing file '{relative}'")
    for ref in sorted((skill.path / "references").glob("*.md")):
        text = ref.read_text(encoding="utf-8")
        if text.count("\n") > TOC_THRESHOLD_LINES and not re.search(r"^#+\s*Contents", text, re.M):
            report.error(tag, f"references/{ref.name} is over {TOC_THRESHOLD_LINES} lines; add a '## Contents' section")


def load_json_list(path: Path, tag: str, report: Report) -> list[dict] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        report.error(tag, f"{path.name} is not valid JSON: {exc}")
        return None
    if not isinstance(data, list) or not data or not all(isinstance(x, dict) for x in data):
        report.error(tag, f"{path.name} must be a non-empty list of objects")
        return None
    return data


def check_trigger_evals(evals: Path, tag: str, report: Report) -> None:
    path = evals / "trigger-eval.json"
    if not path.exists():
        report.error(tag, f"missing {path.relative_to(evals.parent.parent)}")
        return
    cases = load_json_list(path, tag, report)
    if cases is None:
        return
    for i, case in enumerate(cases):
        if not isinstance(case.get("query"), str) or not isinstance(case.get("should_trigger"), bool):
            report.error(tag, f"trigger eval #{i} needs a string 'query' and a boolean 'should_trigger'")
    positives = sum(1 for c in cases if c.get("should_trigger") is True)
    if positives < 1 or positives == len(cases):
        report.error(tag, "trigger evals need both should_trigger true and false cases")


def check_behavior_evals(evals: Path, tag: str, report: Report, is_setup: bool) -> None:
    path = evals / "behavior-eval.json"
    if not path.exists():
        report.error(tag, f"missing {path.relative_to(evals.parent.parent)} (see docs/eval-guide.md)")
        return
    scenarios = load_json_list(path, tag, report)
    if scenarios is None:
        return
    for i, scenario in enumerate(scenarios):
        if not isinstance(scenario.get("query"), str):
            report.error(tag, f"behavior eval #{i} needs a string 'query'")
        expected = scenario.get("expected_behavior")
        if not isinstance(expected, list) or not expected or not all(isinstance(x, str) for x in expected):
            report.error(tag, f"behavior eval #{i} needs a non-empty string list 'expected_behavior'")
        for entry in scenario.get("files", []):
            if not (evals / entry).exists():
                report.error(tag, f"behavior eval #{i} references missing file '{entry}'")
    if len(scenarios) < MIN_BEHAVIOR_SCENARIOS:
        report.error(tag, f"behavior evals have {len(scenarios)} scenarios; need at least {MIN_BEHAVIOR_SCENARIOS}")
    if is_setup and not any(scenario.get("undecided") is True for scenario in scenarios):
        report.error(tag, 'behavior evals need a scenario with "undecided": true: a request that gives no clue, '
                          "where the skill asks and writes nothing")


def check_baseline(evals: Path, tag: str, report: Report) -> None:
    """RED/GREEN gate: the latest score row must show the skill beating the baseline."""
    path = evals / "baseline.md"
    if not path.exists():
        report.error(tag, "missing baseline.md; record what failed without the skill (RED)")
        return
    rows = SCORE_ROW.findall(path.read_text(encoding="utf-8"))
    if not rows:
        report.error(tag, "baseline.md needs a '## Scores' table row: | YYYY-MM-DD | model | b/n | s/n |")
        return
    _, base_hit, base_total, skill_hit, skill_total = max(rows, key=lambda r: r[0])
    if int(skill_hit) * int(base_total) <= int(base_hit) * int(skill_total):
        report.error(tag, f"latest score: skill {skill_hit}/{skill_total} does not beat baseline {base_hit}/{base_total}")


def check_scripts(folder: Path, tag: str, report: Report) -> None:
    for script in sorted(folder.rglob("*")):
        if "fixtures" in script.parts or not script.is_file():
            continue
        rel = script.relative_to(folder)
        if script.suffix == ".py":
            try:
                ast.parse(script.read_text(encoding="utf-8"))
            except SyntaxError as exc:
                report.error(tag, f"{rel} has a syntax error: {exc}")
        elif script.suffix == ".sh":
            result = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
            if result.returncode != 0:
                report.error(tag, f"{rel} failed bash -n: {result.stderr.strip()}")


def check_skill(plugin: Plugin, skill: Skill, report: Report) -> None:
    tag = f"{plugin.name}/{skill.path.name}"
    check_frontmatter(skill, tag, report)
    check_body(skill, tag, report)
    evals = plugin.evals_dir(skill.path.name)
    check_trigger_evals(evals, tag, report)
    check_behavior_evals(evals, tag, report, is_setup=skill.path.name == f"setting-up-{plugin.name}")
    check_baseline(evals, tag, report)
    check_scripts(skill.path, tag, report)
