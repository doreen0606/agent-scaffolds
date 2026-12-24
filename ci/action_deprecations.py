#!/usr/bin/env python3
"""Open, update or close one issue listing the actions GitHub reports as deprecated.

  GITHUB_TOKEN=... python3 ci/action_deprecations.py --repo OWNER/NAME [--branch main] [--dry-run]

Reads the warning annotations of the latest run of each workflow on the branch, keeps the ones
that say "deprecated", and names each action they list with the latest release to move to.
Dependabot opens pull requests for security advisories only, so this issue is the reminder for
deprecations. Standard library only. Exit 0 = done, 2 = API or input error.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
TITLE = "Deprecated GitHub Actions in workflows"
MARKER = "<!-- action-deprecations -->"
ACTION_REF = re.compile(r"\b([\w.-]+/[\w.-]+)@([\w-]+(?:\.[\w-]+)*)")
RUNS_TO_SCAN = 50
TIMEOUT_SECONDS = 30


def request(method: str, path: str, token: str, body: dict | None = None):
    url = path if path.startswith("http") else f"{API}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:
        return json.loads(response.read() or b"null")


def latest_runs(repo: str, branch: str, token: str) -> list[dict]:
    """The newest completed run of each workflow on the branch."""
    query = urllib.parse.urlencode({"branch": branch, "status": "completed", "per_page": RUNS_TO_SCAN})
    runs = request("GET", f"/repos/{repo}/actions/runs?{query}", token)["workflow_runs"]
    newest: dict[int, dict] = {}
    for run in runs:
        newest.setdefault(run["workflow_id"], run)
    return list(newest.values())


def deprecation_warnings(repo: str, runs: list[dict], token: str) -> list[dict]:
    found = []
    for run in runs:
        for job in request("GET", f"/repos/{repo}/actions/runs/{run['id']}/jobs", token)["jobs"]:
            for note in request("GET", f"/repos/{repo}/check-runs/{job['id']}/annotations", token):
                if note.get("annotation_level") == "warning" and "deprecat" in (note.get("message") or "").lower():
                    found.append({"workflow": run["name"], "job": job["name"], "message": note["message"]})
    return found


def deprecated_actions(warnings: list[dict]) -> dict[str, dict]:
    """owner/name@ref -> the warning text and the workflows it came from."""
    actions: dict[str, dict] = {}
    for warning in warnings:
        reason = warning["message"].split(". ")[0]
        for owner_name, ref in ACTION_REF.findall(warning["message"]):
            entry = actions.setdefault(f"{owner_name}@{ref}", {"reason": reason, "workflows": set()})
            entry["workflows"].add(warning["workflow"])
    return actions


def latest_release(owner_name: str, token: str) -> str | None:
    """`owner/name@<sha> # <tag>` for the latest release, or None when it cannot be read."""
    try:
        tag = request("GET", f"/repos/{owner_name}/releases/latest", token)["tag_name"]
        ref = request("GET", f"/repos/{owner_name}/git/ref/tags/{urllib.parse.quote(tag)}", token)["object"]
        if ref["type"] == "tag":
            ref = request("GET", f"/repos/{owner_name}/git/tags/{ref['sha']}", token)["object"]
        return f"{owner_name}@{ref['sha']} # {tag}"
    except (urllib.error.HTTPError, KeyError):
        return None


def issue_body(actions: dict[str, dict], releases: dict[str, str | None]) -> str:
    rows = ["| Action in use | Warning | Workflows | Latest release |", "| --- | --- | --- | --- |"]
    for ref, entry in sorted(actions.items()):
        latest = releases.get(ref.split("@")[0]) or "not found"
        rows.append(f"| `{ref}` | {entry['reason']} | {', '.join(sorted(entry['workflows']))} | `{latest}` |")
    return "\n".join([
        MARKER,
        "GitHub reports these actions as deprecated in the latest workflow runs. Replace each pinned",
        "sha in `.github/workflows/` and in the plugin templates under `plugins/` with the latest",
        "release, check its release notes for breaking changes, and run CI.",
        "",
        *rows,
        "",
        "This issue is updated weekly and closed when the warnings stop.",
    ])


def open_issue(repo: str, token: str) -> dict | None:
    query = urllib.parse.urlencode({"state": "open", "creator": "app/github-actions", "per_page": 100})
    for issue in request("GET", f"/repos/{repo}/issues?{query}", token):
        if MARKER in (issue.get("body") or "") and "pull_request" not in issue:
            return issue
    return None


def sync_issue(repo: str, token: str, actions: dict[str, dict], releases: dict[str, str | None],
               dry_run: bool) -> str:
    existing = open_issue(repo, token)
    if not actions:
        if existing is None:
            return "no deprecation warnings"
        if not dry_run:
            request("POST", f"/repos/{repo}/issues/{existing['number']}/comments", token,
                    {"body": "No deprecation warnings in the latest runs; closing."})
            request("PATCH", f"/repos/{repo}/issues/{existing['number']}", token, {"state": "closed"})
        return f"closed #{existing['number']}"
    body = issue_body(actions, releases)
    if dry_run:
        print(body)
        return "dry run"
    if existing is None:
        created = request("POST", f"/repos/{repo}/issues", token, {"title": TITLE, "body": body})
        return f"opened #{created['number']}"
    if existing.get("body") != body:
        request("PATCH", f"/repos/{repo}/issues/{existing['number']}", token, {"body": body})
        return f"updated #{existing['number']}"
    return f"#{existing['number']} is current"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--branch", default="main")
    parser.add_argument("--dry-run", action="store_true", help="print the issue body instead of writing it")
    args = parser.parse_args(argv)
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("error: GITHUB_TOKEN is not set", file=sys.stderr)
        return 2
    try:
        actions = deprecated_actions(deprecation_warnings(args.repo, latest_runs(args.repo, args.branch, token), token))
        releases = {name: latest_release(name, token) for name in {ref.split("@")[0] for ref in actions}}
        print(sync_issue(args.repo, token, actions, releases, args.dry_run))
    except (urllib.error.URLError, TimeoutError, KeyError) as exc:
        print(f"error: GitHub API: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
