#!/usr/bin/env python3
"""Post a review.json to a GitHub pull request as one review with inline comments.

  GITHUB_TOKEN=... python3 .github/ai-review/post_review.py --repo OWNER/NAME --pr N \
      --commit HEAD_SHA review-output/review.json [--dry-run]

Runs in the job that holds pull-requests: write, from the base branch's copy of this file.
review.json is model output about untrusted code, so it is validated again here; findings on
lines the pull request did not change go into the review body instead of inline; @mentions are
neutralised. The review is posted as COMMENT: it never approves or requests changes.
Standard library only. Exit 0 = posted (or printed), 1 = invalid review, 2 = API or input error.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_SKILL = Path(".agents/skills/reviewing-pull-requests")
API = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
MENTION = re.compile(r"@(?=[A-Za-z0-9])")
FOOTER = "<sub>Posted by ai-code-review. Findings are model output; check each before acting.</sub>"
PAGE_SIZE = 100
TIMEOUT_SECONDS = 30


def load_validator(skill_dir: Path):
    sys.path.insert(0, str(skill_dir / "scripts"))
    import validate_review  # noqa: E402  (bundled with the review skill)
    return validate_review


def request(method: str, path: str, token: str, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{API}{path}", data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:
        return json.loads(response.read() or b"null")


def commentable_lines(files: list[dict]) -> dict[str, set[int]]:
    """Lines on the new side of each patch: the only lines GitHub accepts inline comments on."""
    lines: dict[str, set[int]] = {}
    for entry in files:
        current, seen = None, set()
        for row in (entry.get("patch") or "").splitlines():
            hunk = HUNK.match(row)
            if hunk:
                current = int(hunk.group(1))
            elif current is not None and not row.startswith("-"):
                if not row.startswith("\\"):
                    seen.add(current)
                    current += 1
        lines[entry["filename"]] = seen
    return lines


def pr_files(repo: str, pr: int, token: str) -> list[dict]:
    files, page = [], 1
    while True:
        batch = request("GET", f"/repos/{repo}/pulls/{pr}/files?per_page={PAGE_SIZE}&page={page}", token)
        files += batch
        if len(batch) < PAGE_SIZE:
            return files
        page += 1


def neutralise(text: str) -> str:
    return MENTION.sub("@\u200b", text)


def build_payload(review: dict, lines: dict[str, set[int]], commit: str, validator) -> dict:
    inline, elsewhere = [], []
    for item in review["findings"]:
        if item["line"] in lines.get(item["path"], set()):
            label = f"**{item['severity']}** · **{item['category'].capitalize()}**"
            inline.append({"path": item["path"], "line": item["line"], "side": "RIGHT",
                           "body": neutralise(f"{label} · {item['problem'].strip()}\n\n{item['fix'].strip()}")})
        else:
            elsewhere.append(item)
    body = validator.to_markdown(review).rstrip()
    if elsewhere:
        body += "\n\n" + f"{len(elsewhere)} finding(s) point at lines this pull request did not change, so they have no inline comment and appear only in the list above."
    return {"commit_id": commit, "event": "COMMENT", "body": neutralise(f"{body}\n\n{FOOTER}"), "comments": inline}


def post(repo: str, pr: int, token: str, payload: dict) -> None:
    try:
        request("POST", f"/repos/{repo}/pulls/{pr}/reviews", token, payload)
    except urllib.error.HTTPError as exc:
        if exc.code != 422 or not payload["comments"]:
            raise
        # GitHub rejects the whole review if one inline position is stale; keep the summary.
        print("GitHub refused an inline position; posting the summary only", file=sys.stderr)
        request("POST", f"/repos/{repo}/pulls/{pr}/reviews", token, {**payload, "comments": []})


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("review", type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--skill-dir", type=Path, default=DEFAULT_SKILL)
    parser.add_argument("--dry-run", action="store_true", help="print the payload instead of posting")
    args = parser.parse_args(argv)
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("error: GITHUB_TOKEN is not set", file=sys.stderr)
        return 2
    validator = load_validator(args.skill_dir)
    try:
        review = validator.load(args.review)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    found = validator.problems(review)
    if found:
        print("review.json is invalid; nothing posted:\n  - " + "\n  - ".join(found), file=sys.stderr)
        return 1
    try:
        payload = build_payload(review, commentable_lines(pr_files(args.repo, args.pr, token)), args.commit, validator)
        if args.dry_run:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
            return 0
        post(args.repo, args.pr, token, payload)
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"error: GitHub API: {exc}", file=sys.stderr)
        return 2
    print(f"posted {len(payload['comments'])} inline comment(s) and the summary to #{args.pr}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
