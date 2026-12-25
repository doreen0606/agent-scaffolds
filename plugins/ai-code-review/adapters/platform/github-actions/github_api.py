"""GitHub API calls shared by collect_earlier.py and post_review.py. Standard library only."""
from __future__ import annotations

import json
import os
import re
import urllib.request

API = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
GRAPHQL = os.environ.get("GITHUB_GRAPHQL_URL", f"{API}/graphql")
PAGE_SIZE = 100
MAX_PAGES = 10
TIMEOUT_SECONDS = 30
# Marks the inline comments this publisher posts, so later runs only touch their own threads.
MARKER = "<!-- ai-code-review:finding -->"
# The workflow token posts as this account: "github-actions" in GraphQL, "github-actions[bot]" in REST.
BOT_LOGINS = frozenset({"github-actions", "github-actions[bot]"})
MENTION = re.compile(r"@(?=[A-Za-z0-9])")

THREADS_QUERY = """
query($owner: String!, $name: String!, $pr: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $pr) {
      reviewThreads(first: 100, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isResolved path line originalLine
          comments(first: 1) { nodes { body author { login } originalCommit { oid } } }
        }
      }
    }
  }
}"""


def neutralise(text: str) -> str:
    """Stop model text from notifying people: @name becomes @<zero-width space>name."""
    return MENTION.sub("@\u200b", text)


def _send(url: str, method: str, token: str, body: dict | None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:
        return json.loads(response.read() or b"null")


def request(method: str, path: str, token: str, body: dict | None = None):
    return _send(f"{API}{path}", method, token, body)


def graphql(query: str, variables: dict, token: str) -> dict:
    result = _send(GRAPHQL, "POST", token, {"query": query, "variables": variables})
    if result.get("errors"):
        raise RuntimeError("GitHub GraphQL: " + "; ".join(e.get("message", "?") for e in result["errors"]))
    return result["data"]


def review_threads(repo: str, pr: int, token: str) -> list[dict]:
    owner, name = repo.split("/", 1)
    threads, cursor = [], None
    for _ in range(MAX_PAGES):
        data = graphql(THREADS_QUERY, {"owner": owner, "name": name, "pr": pr, "cursor": cursor}, token)
        page = data["repository"]["pullRequest"]["reviewThreads"]
        threads += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    return threads


def own_open_threads(threads: list[dict]) -> list[dict]:
    """Unresolved threads whose first comment this publisher posted."""
    found = []
    for thread in threads:
        first = (thread.get("comments", {}).get("nodes") or [None])[0]
        if thread.get("isResolved") or not first:
            continue
        if (first.get("author") or {}).get("login") in BOT_LOGINS and MARKER in (first.get("body") or ""):
            found.append(thread)
    return found


def pr_commits(repo: str, pr: int, token: str) -> list[dict]:
    """The pull request's commits, oldest first."""
    commits = []
    for page in range(1, MAX_PAGES + 1):
        batch = request("GET", f"/repos/{repo}/pulls/{pr}/commits?per_page={PAGE_SIZE}&page={page}", token)
        commits += batch
        if len(batch) < PAGE_SIZE:
            break
    return commits
