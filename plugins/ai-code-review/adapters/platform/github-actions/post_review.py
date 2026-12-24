#!/usr/bin/env python3
"""Post a review.json to a GitHub pull request as one review with inline comments.

  GITHUB_TOKEN=... python3 .github/ai-review/post_review.py --repo OWNER/NAME --pr N \
      --commit HEAD_SHA review-output/review.json [--resolve] [--language zh-TW] [--dry-run]

Runs in the job that holds pull-requests: write, from the base branch's copy of this file.
review.json is model output about untrusted code, so it is validated again here; findings on
lines the pull request did not change go into the review body instead of inline; @mentions are
neutralised. The review is posted as COMMENT: it never approves or requests changes.
With --resolve, each earlier finding the review lists as fixed gets a reply naming the commit
(and how, when the fix differs from the suggestion), then its thread is resolved. Only open
threads this publisher posted are touched, and only for commits of this pull request.
Standard library only. Exit 0 = posted (or printed), 1 = invalid review, 2 = API or input error.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
from pathlib import Path

import github_api
from github_api import PAGE_SIZE, neutralise, request

DEFAULT_SKILL = Path(".agents/skills/reviewing-pull-requests")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
FOOTER = "<sub>Posted by ai-code-review. Findings are model output; check each before acting.</sub>"
REPLY = {
    "en": ("Fixed in {commit}.", "How it was fixed: {how}"),
    "zh-TW": ("已在 {commit} 修正。", "修正方式：{how}"),
}
RESOLVE_MUTATION = """
mutation($thread: ID!, $body: String!) {
  addPullRequestReviewThreadReply(input: {pullRequestReviewThreadId: $thread, body: $body}) { comment { id } }
  resolveReviewThread(input: {threadId: $thread}) { thread { isResolved } }
}"""


def load_validator(skill_dir: Path):
    sys.path.insert(0, str(skill_dir / "scripts"))
    import validate_review  # noqa: E402  (bundled with the review skill)
    return validate_review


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


def build_payload(review: dict, lines: dict[str, set[int]], commit: str, validator) -> dict:
    inline, elsewhere = [], []
    for item in review["findings"]:
        if item["line"] in lines.get(item["path"], set()):
            label = f"**{item['severity']}** · **{item['category'].capitalize()}**"
            inline.append({"path": item["path"], "line": item["line"], "side": "RIGHT",
                           "body": neutralise(f"{label} · {item['problem'].strip()}\n\n{item['fix'].strip()}")
                           + f"\n\n{github_api.MARKER}"})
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


def resolve_plan(resolved: list[dict], threads: list[dict], commits: list[dict],
                 language: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Replies to post, as (thread id, body), and the entries skipped with the reason."""
    own = {t["id"] for t in github_api.own_open_threads(threads)}
    shas = [c["sha"] for c in commits]
    fixed, how_line = REPLY.get(language, REPLY["en"])
    plan, skipped = [], []
    for item in resolved:
        commit = next((sha for sha in shas if sha.startswith(item["commit"])), None)
        if item["id"] not in own:
            skipped.append(f"{item['id']}: not an open thread of this publisher")
        elif commit is None:
            skipped.append(f"{item['id']}: {item['commit']} is not a commit of this pull request")
        else:
            body = fixed.format(commit=commit)
            if (item.get("how") or "").strip():
                body += "\n\n" + how_line.format(how=item["how"].strip())
            plan.append((item["id"], neutralise(body)))
    return plan, skipped


def resolve_fixed(repo: str, pr: int, token: str, review: dict, language: str, dry_run: bool) -> int:
    if not review.get("resolved"):
        return 0
    plan, skipped = resolve_plan(review["resolved"], github_api.review_threads(repo, pr, token),
                                 github_api.pr_commits(repo, pr, token), language)
    for reason in skipped:
        print(f"not resolved: {reason}", file=sys.stderr)
    for thread, body in plan:
        if dry_run:
            print(json.dumps({"resolve": thread, "reply": body}, ensure_ascii=False))
        else:
            github_api.graphql(RESOLVE_MUTATION, {"thread": thread, "body": body}, token)
    return len(plan)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("review", type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--skill-dir", type=Path, default=DEFAULT_SKILL)
    parser.add_argument("--resolve", action="store_true",
                        help="reply to and resolve the earlier findings the review lists as fixed")
    parser.add_argument("--language", default="en", help="language of the replies: en or zh-TW")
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
        else:
            post(args.repo, args.pr, token, payload)
            print(f"posted {len(payload['comments'])} inline comment(s) and the summary to #{args.pr}")
        if args.resolve:
            count = resolve_fixed(args.repo, args.pr, token, review, args.language, args.dry_run)
            print(f"resolved {count} earlier finding(s)")
    except (urllib.error.URLError, TimeoutError, RuntimeError, KeyError) as exc:
        print(f"error: GitHub API: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
