#!/usr/bin/env python3
"""Check a review.json against assets/review.schema.json and render it as markdown.

  python3 scripts/validate_review.py review.json                      # check only
  python3 scripts/validate_review.py review.json --markdown review.md  # check, then write markdown

review.json holds new findings and, on a later push, the earlier findings the push fixed.

The reviewer runs it before finishing; the publisher runs it again before posting, because the
file is model output and the pull request it describes is untrusted. Standard library only.
Exit 0 = valid, 1 = invalid (each problem printed), 2 = unreadable.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path, PurePosixPath

SEVERITIES = ("blocking", "should-fix", "nit")
CATEGORIES = ("security", "leftover", "docs", "bug")
SECTION = {"blocking": "Blocking", "should-fix": "Should fix", "nit": "Nits"}
REQUIRED = ("path", "line", "severity", "category", "problem", "fix")
OPTIONAL = ("pre_existing",)
MAX_FINDINGS = 50
MAX_PATH = 300
MAX_TEXT = 2000
MAX_HOW = 1000
MAX_ID = 200
TOP_LEVEL = ("findings", "resolved")
RESOLVED_KEYS = ("id", "commit", "how")
COMMIT = re.compile(r"^[0-9a-f]{7,40}$")
NO_FINDINGS = "No blocking findings."


def problems(review) -> list[str]:
    if not isinstance(review, dict):
        return ["the top level must be an object with a 'findings' list"]
    found = [f"unknown top-level key '{k}'" for k in review if k not in TOP_LEVEL]
    found += resolved_problems(review.get("resolved", []))
    findings = review.get("findings")
    if not isinstance(findings, list):
        return found + ["'findings' must be a list"]
    if len(findings) > MAX_FINDINGS:
        found.append(f"{len(findings)} findings; at most {MAX_FINDINGS}")
    for i, item in enumerate(findings):
        where = f"findings[{i}]"
        if not isinstance(item, dict):
            found.append(f"{where} must be an object")
            continue
        found += [f"{where} is missing '{k}'" for k in REQUIRED if k not in item]
        found += [f"{where} has unknown key '{k}'" for k in item if k not in REQUIRED + OPTIONAL]
        path = item.get("path")
        if isinstance(path, str):
            pure = PurePosixPath(path)
            if not path or len(path) > MAX_PATH or pure.is_absolute() or ".." in pure.parts or "\\" in path:
                found.append(f"{where}.path must be a repo-relative path without '..'")
        elif "path" in item:
            found.append(f"{where}.path must be a string")
        line = item.get("line")
        if "line" in item and (not isinstance(line, int) or isinstance(line, bool) or line < 1):
            found.append(f"{where}.line must be a positive integer")
        if "severity" in item and item["severity"] not in SEVERITIES:
            found.append(f"{where}.severity must be one of {', '.join(SEVERITIES)}")
        if "category" in item and item["category"] not in CATEGORIES:
            found.append(f"{where}.category must be one of {', '.join(CATEGORIES)}")
        for key in ("problem", "fix"):
            value = item.get(key)
            if key in item and (not isinstance(value, str) or not value.strip() or len(value) > MAX_TEXT):
                found.append(f"{where}.{key} must be non-empty text of at most {MAX_TEXT} characters")
        if "pre_existing" in item and not isinstance(item["pre_existing"], bool):
            found.append(f"{where}.pre_existing must be true or false")
    return found


def resolved_problems(resolved) -> list[str]:
    """Earlier findings the new commits fix: id, the fixing commit, and how when it differs."""
    if not isinstance(resolved, list):
        return ["'resolved' must be a list"]
    found = []
    if len(resolved) > MAX_FINDINGS:
        found.append(f"{len(resolved)} resolved entries; at most {MAX_FINDINGS}")
    for i, item in enumerate(resolved):
        where = f"resolved[{i}]"
        if not isinstance(item, dict):
            found.append(f"{where} must be an object")
            continue
        found += [f"{where} is missing '{k}'" for k in ("id", "commit") if k not in item]
        found += [f"{where} has unknown key '{k}'" for k in item if k not in RESOLVED_KEYS]
        if "id" in item and (not isinstance(item["id"], str) or not item["id"].strip() or len(item["id"]) > MAX_ID):
            found.append(f"{where}.id must be non-empty text of at most {MAX_ID} characters")
        if "commit" in item and not (isinstance(item["commit"], str) and COMMIT.match(item["commit"])):
            found.append(f"{where}.commit must be a commit sha: 7 to 40 lowercase hex characters")
        if "how" in item and (not isinstance(item["how"], str) or len(item["how"]) > MAX_HOW):
            found.append(f"{where}.how must be text of at most {MAX_HOW} characters")
    return found


def finding_line(item: dict) -> str:
    mark = " (pre-existing)" if item.get("pre_existing") else ""
    return (f"- `{item['path']}:{item['line']}` **{item['category'].capitalize()}**{mark} · "
            f"{item['problem'].strip()} {item['fix'].strip()}")


def to_markdown(review: dict) -> str:
    findings = review["findings"]
    resolved = f"{len(review['resolved'])} earlier finding(s) fixed." if review.get("resolved") else ""
    if not findings:
        return "\n\n".join(p for p in (NO_FINDINGS, resolved) if p) + "\n"
    parts = [resolved] if resolved else []
    if not any(f["severity"] == "blocking" for f in findings):
        parts.append(NO_FINDINGS)
    for severity in SEVERITIES:
        group = [f for f in findings if f["severity"] == severity]
        if group:
            parts.append(f"## {SECTION[severity]}\n" + "\n".join(finding_line(f) for f in group))
    return "\n\n".join(parts) + "\n"


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("review", type=Path)
    parser.add_argument("--markdown", type=Path, help="write the review as markdown here")
    args = parser.parse_args(argv)
    try:
        review = load(args.review)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    found = problems(review)
    if found:
        print(f"{args.review} does not match assets/review.schema.json:")
        for problem in found:
            print(f"  - {problem}")
        return 1
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(to_markdown(review), encoding="utf-8")
    print(f"{args.review}: {len(review['findings'])} finding(s), {len(review.get('resolved', []))} resolved, valid")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
