"""Resolving earlier findings: the resolved contract, the collector and the publisher's replies."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
SKILL = PLUGIN / "skills" / "reviewing-pull-requests"
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(PLUGIN / "adapters" / "platform" / "github-actions"))
import collect_earlier  # noqa: E402
import github_api  # noqa: E402
import post_review  # noqa: E402
import validate_review  # noqa: E402

SHA_A = "a" * 40
SHA_B = "b" * 40


def thread(thread_id: str, login: str = "github-actions", marked: bool = True, resolved: bool = False,
           posted_at: str = SHA_A) -> dict:
    body = "**nit** · **Leftover** · `import shutil` is unused.\n\nRemove it."
    return {"id": thread_id, "isResolved": resolved, "path": "app.py", "line": None, "originalLine": 5,
            "comments": {"nodes": [{"body": body + (f"\n\n{github_api.MARKER}" if marked else ""),
                                    "author": {"login": login}, "originalCommit": {"oid": posted_at}}]}}


class ResolvedContractTest(unittest.TestCase):
    def test_resolved_entries_are_validated(self):
        ok = {"findings": [], "resolved": [{"id": "PRRT_1", "commit": SHA_B[:7]},
                                           {"id": "PRRT_2", "commit": SHA_B, "how": "Removed the step."}]}
        self.assertEqual(validate_review.problems(ok), [])
        bad = {"findings": [], "resolved": [{"id": "", "commit": "HEAD", "note": "x"}, "PRRT_3"]}
        found = "\n".join(validate_review.problems(bad))
        for expected in ("resolved[0].id", "resolved[0].commit", "unknown key 'note'", "resolved[1] must be an object"):
            self.assertIn(expected, found)

    def test_schema_lists_the_same_resolved_keys(self):
        schema = json.loads((SKILL / "assets" / "review.schema.json").read_text())
        item = schema["properties"]["resolved"]["items"]
        self.assertEqual(tuple(item["properties"]), validate_review.RESOLVED_KEYS)
        self.assertEqual(tuple(item["required"]), ("id", "commit"))

    def test_markdown_counts_fixed_findings(self):
        text = validate_review.to_markdown({"findings": [], "resolved": [{"id": "PRRT_1", "commit": SHA_B}]})
        self.assertIn("1 earlier finding(s) fixed.", text)


class CollectorTest(unittest.TestCase):
    def test_lists_only_open_threads_the_publisher_posted(self):
        threads = [thread("mine"), thread("human", login="octocat"), thread("unmarked", marked=False),
                   thread("done", resolved=True)]
        findings = collect_earlier.earlier_findings(threads)
        self.assertEqual([f["id"] for f in findings], ["mine"])
        self.assertEqual(findings[0]["line"], 5)
        self.assertNotIn(github_api.MARKER, findings[0]["comment"])

    def test_commits_since_start_after_the_oldest_open_finding(self):
        commits = [{"sha": s} for s in ("0" * 40, SHA_A, SHA_B)]
        self.assertEqual(collect_earlier.commits_since([{"posted_at": SHA_A}], commits), [{"sha": SHA_B}])
        self.assertEqual(len(collect_earlier.commits_since([{"posted_at": "gone"}], commits)), 3)

    def test_writes_nothing_without_open_findings(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {"GITHUB_TOKEN": "fake-token"}), \
                mock.patch.object(github_api, "review_threads", return_value=[thread("x", resolved=True)]), \
                contextlib.redirect_stdout(io.StringIO()):
            out = Path(tmp, "earlier.json")
            self.assertEqual(collect_earlier.main(["--repo", "o/r", "--pr", "1", "--out", str(out)]), 0)
            self.assertFalse(out.exists())


class ResolvePlanTest(unittest.TestCase):
    commits = [{"sha": SHA_A}, {"sha": SHA_B}]

    def test_replies_name_the_commit_and_how_only_when_given(self):
        resolved = [{"id": "t1", "commit": SHA_B[:7]}, {"id": "t2", "commit": SHA_B, "how": "Removed the @open step."}]
        plan, skipped = post_review.resolve_plan(resolved, [thread("t1"), thread("t2")], self.commits, "zh-TW")
        self.assertEqual(skipped, [])
        self.assertEqual(plan[0], ("t1", f"已在 {SHA_B} 修正。"))
        self.assertIn("修正方式：Removed the @\u200bopen step.", plan[1][1])

    def test_never_touches_other_threads_or_unknown_commits(self):
        resolved = [{"id": "human", "commit": SHA_B}, {"id": "t1", "commit": "c" * 7}, {"id": "gone", "commit": SHA_B}]
        plan, skipped = post_review.resolve_plan(
            resolved, [thread("human", login="octocat"), thread("t1")], self.commits, "en")
        self.assertEqual(plan, [])
        self.assertEqual(len(skipped), 3)

    def test_inline_comments_carry_the_marker(self):
        payload = post_review.build_payload(
            {"findings": [{"path": "app.py", "line": 2, "severity": "nit", "category": "leftover",
                           "problem": "p", "fix": "f"}]}, {"app.py": {2}}, SHA_B, validate_review)
        self.assertTrue(payload["comments"][0]["body"].endswith(github_api.MARKER))

    def test_resolve_sends_one_mutation_per_fixed_finding(self):
        review = {"findings": [], "resolved": [{"id": "t1", "commit": SHA_B}]}
        with mock.patch.object(github_api, "review_threads", return_value=[thread("t1")]), \
                mock.patch.object(github_api, "pr_commits", return_value=self.commits), \
                mock.patch.object(github_api, "graphql") as graphql:
            self.assertEqual(post_review.resolve_fixed("o/r", 1, "t", review, "en", dry_run=False), 1)
        variables = graphql.call_args.args[1]
        self.assertEqual(variables, {"thread": "t1", "body": f"Fixed in {SHA_B}."})


if __name__ == "__main__":
    unittest.main()
