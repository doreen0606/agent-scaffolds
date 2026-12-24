#!/usr/bin/env python3
"""Score each skill's plugins/<plugin>/evals/<skill>/trigger-eval.json: does the description fire when it should?

For every labeled query the judge model sees ONLY this skill's name and description and
answers YES/NO: would it load this skill? That is a proxy for real selection, which weighs
the whole registry, but it catches the two failures that matter: a description so vague
it grabs unrelated requests (false trigger) and one so narrow it misses obvious ones.

  python3 ci/run_trigger_evals.py [--skill NAME ...] [--backend cli|api] [--model M]
                                  [--runs N] [--threshold 0.8]

Backend "api" without ANTHROPIC_API_KEY skips with exit 0, so CI forks without the secret
stay green. Exit 1 if the pass rate is below the threshold or any false trigger occurs.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model_client import ModelError, complete  # noqa: E402
from plugin_meta import Plugin, Skill, find_skill, plugins  # noqa: E402

JUDGE_PROMPT = """You decide whether an agent "skill" should be loaded for a user request.

Skill name: {name}
Skill description:
\"\"\"{description}\"\"\"

User request:
\"\"\"{query}\"\"\"

Would a coding assistant load THIS skill to handle THIS request? Answer YES only if the skill
is clearly the right tool. Answer NO if the request is unrelated, or is better handled by a
different tool even if some keywords overlap. Reply with exactly one word: YES or NO."""


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skill", action="append", help="skill name (repeatable); default every skill in every plugin")
    parser.add_argument("--backend", choices=["cli", "api"], default=os.environ.get("EVAL_BACKEND", "cli"))
    parser.add_argument("--model", default=os.environ.get("EVAL_MODEL", "claude-sonnet-5-6"))
    parser.add_argument("--runs", type=int, default=int(os.environ.get("EVAL_RUNS", "1")),
                        help="votes per query; use an odd number >1 to smooth judge noise")
    parser.add_argument("--threshold", type=float, default=float(os.environ.get("EVAL_PASS_THRESHOLD", "0.8")))
    return parser.parse_args(argv)


def judge(name: str, description: str, query: str, args: argparse.Namespace) -> bool:
    prompt = JUDGE_PROMPT.format(name=name, description=description, query=query)
    yes_votes = 0
    for _ in range(args.runs):
        answer = complete(prompt, backend=args.backend, model=args.model, max_tokens=5)
        yes_votes += answer.strip().upper().startswith("YES")
    return yes_votes * 2 > args.runs


def select(names: list[str] | None) -> list[tuple[Plugin, Skill]]:
    if names:
        return [find_skill(name) for name in names]
    return [(plugin, skill) for plugin in plugins() for skill in plugin.skills()]


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    if args.backend == "api" and not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        print("ANTHROPIC_API_KEY not set; skipping trigger evals (structural validation still ran).")
        return 0
    try:
        skills = select(args.skill)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    total = correct_total = 0
    false_trigger_found = False
    for plugin, skill in skills:
        eval_file = plugin.evals_dir(skill.name) / "trigger-eval.json"
        if not eval_file.exists():
            print(f"[{skill.name}] no trigger-eval.json; skipped")
            continue
        cases = json.loads(eval_file.read_text(encoding="utf-8"))
        misses, false_triggers = [], []
        for case in cases:
            try:
                predicted = judge(skill.name, skill.description, case["query"], args)
            except ModelError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2
            if predicted and not case["should_trigger"]:
                false_triggers.append(case["query"])
            elif not predicted and case["should_trigger"]:
                misses.append(case["query"])
        correct = len(cases) - len(misses) - len(false_triggers)
        total += len(cases)
        correct_total += correct
        false_trigger_found |= bool(false_triggers)
        print(f"\n[{skill.name}] {correct}/{len(cases)} correct  model={args.model} runs={args.runs}")
        for query in false_triggers:
            print(f"  FALSE TRIGGER (should stay quiet): {query[:90]}")
        for query in misses:
            print(f"  MISSED (should have triggered):    {query[:90]}")

    rate = correct_total / total if total else 1.0
    print(f"\nOverall: {correct_total}/{total} ({rate:.0%}); threshold {args.threshold:.0%}")
    if rate < args.threshold or false_trigger_found:
        print("Trigger evals failed: tighten or broaden the description (docs/eval-guide.md).")
        return 1
    print("Trigger evals passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
