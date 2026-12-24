#!/usr/bin/env python3
"""Write the open findings of earlier reviews, and the commits pushed since, for the reviewer.

  GITHUB_TOKEN=... python3 .github/ai-review/collect_earlier.py --repo OWNER/NAME --pr N \
      --out review-input/earlier.json

Runs in the read-only review job, from the base branch's copy of this file. Only unresolved
threads that the publisher posted are listed. Writes nothing when there are none.
Standard library only. Exit 0 = written or nothing to write, 2 = API or input error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
from pathlib import Path

import github_api

MAX_COMMITS = 30


def earlier_findings(threads: list[dict]) -> list[dict]:
    findings = []
    for thread in github_api.own_open_threads(threads):
        first = thread["comments"]["nodes"][0]
        findings.append({
            "id": thread["id"],
            "path": thread.get("path"),
            "line": thread.get("line") or thread.get("originalLine"),
            "posted_at": (first.get("originalCommit") or {}).get("oid"),
            "comment": first["body"].replace(github_api.MARKER, "").strip(),
        })
    return findings


def commits_since(findings: list[dict], commits: list[dict]) -> list[dict]:
    """Commits after the oldest commit an open finding was posted on, at most MAX_COMMITS."""
    shas = [c["sha"] for c in commits]
    posted = [shas.index(f["posted_at"]) for f in findings if f.get("posted_at") in shas]
    start = min(posted) + 1 if posted else 0
    return commits[start:][-MAX_COMMITS:]


def describe(commit: dict, repo: str, token: str) -> dict:
    detail = github_api.request("GET", f"/repos/{repo}/commits/{commit['sha']}", token)
    return {"sha": commit["sha"],
            "message": commit["commit"]["message"].splitlines()[0][:200],
            "files": [f["filename"] for f in detail.get("files", [])]}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("error: GITHUB_TOKEN is not set", file=sys.stderr)
        return 2
    try:
        findings = earlier_findings(github_api.review_threads(args.repo, args.pr, token))
        if not findings:
            print("no open earlier findings")
            return 0
        recent = commits_since(findings, github_api.pr_commits(args.repo, args.pr, token))
        data = {"findings": findings, "commits_since": [describe(c, args.repo, token) for c in recent]}
    except (urllib.error.URLError, TimeoutError, RuntimeError, KeyError) as exc:
        print(f"error: GitHub API: {exc}", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(findings)} open earlier finding(s), {len(data['commits_since'])} commit(s) since")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
