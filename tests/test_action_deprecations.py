"""ci/action_deprecations.py turns deprecation warnings into one issue."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import action_deprecations as ad  # noqa: E402

NODE = ("Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on "
        "Node.js 24: actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020, "
        "actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065. For more information see: "
        "https://github.blog/changelog/2025-09-19-deprecation-of-node-20-on-github-actions-runners/")
ACTIONS = {"actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065":
           {"reason": "Node.js 20 is deprecated", "workflows": {"ci"}}}


class ParseTest(unittest.TestCase):
    def test_names_each_action_in_a_github_warning_once(self):
        found = ad.deprecated_actions([{"workflow": "ci", "job": "a", "message": NODE},
                                       {"workflow": "ci", "job": "b", "message": NODE}])
        self.assertEqual(sorted(found), ["actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020",
                                         "actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065"])
        self.assertEqual(found["actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020"],
                         {"reason": "Node.js 20 is deprecated", "workflows": {"ci"}})

    def test_body_lists_the_latest_release_to_move_to(self):
        body = ad.issue_body(ACTIONS, {"actions/setup-python": "actions/setup-python@" + "f" * 40 + " # v7.1.0"})
        self.assertTrue(body.startswith(ad.MARKER))
        self.assertIn("| `actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065` | Node.js 20 is deprecated "
                      "| ci | `actions/setup-python@" + "f" * 40 + " # v7.1.0` |", body)
        self.assertIn("`not found`", ad.issue_body(ACTIONS, {}))


class SyncTest(unittest.TestCase):
    def run_sync(self, actions, existing):
        calls = []

        def fake(method, path, token, body=None):
            calls.append((method, path, body))
            if method == "GET":
                return [existing] if existing else []
            return {"number": 7}

        with mock.patch.object(ad, "request", side_effect=fake):
            result = ad.sync_issue("o/r", "t", actions, {}, dry_run=False)
        return result, [(m, p) for m, p, _ in calls if m != "GET"], calls

    def test_opens_an_issue_when_there_is_none(self):
        result, writes, calls = self.run_sync(ACTIONS, None)
        self.assertEqual((result, writes), ("opened #7", [("POST", "/repos/o/r/issues")]))
        self.assertEqual(calls[-1][2]["title"], ad.TITLE)

    def test_updates_the_open_issue_instead_of_opening_another(self):
        existing = {"number": 3, "body": ad.MARKER + "\nold"}
        self.assertEqual(self.run_sync(ACTIONS, existing)[:2], ("updated #3", [("PATCH", "/repos/o/r/issues/3")]))

    def test_leaves_a_current_issue_alone(self):
        existing = {"number": 3, "body": ad.issue_body(ACTIONS, {})}
        self.assertEqual(self.run_sync(ACTIONS, existing)[:2], ("#3 is current", []))

    def test_closes_the_issue_when_the_warnings_stop(self):
        existing = {"number": 3, "body": ad.MARKER}
        result, writes, _ = self.run_sync({}, existing)
        self.assertEqual(result, "closed #3")
        self.assertEqual(writes, [("POST", "/repos/o/r/issues/3/comments"), ("PATCH", "/repos/o/r/issues/3")])

    def test_ignores_issues_without_the_marker(self):
        self.assertEqual(self.run_sync({}, {"number": 3, "body": "someone else's"})[0], "no deprecation warnings")


if __name__ == "__main__":
    unittest.main()
