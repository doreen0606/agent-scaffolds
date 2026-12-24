"""review.json contract, its markdown rendering, and the GitHub publisher built on it."""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
SKILL = PLUGIN / "skills" / "reviewing-pull-requests"
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(PLUGIN / "adapters" / "platform" / "github-actions"))
import post_review  # noqa: E402
import validate_review  # noqa: E402


def finding(**overrides) -> dict:
    base = {"path": "app.py", "line": 3, "severity": "blocking", "category": "security",
            "problem": "Title goes into os.system.", "fix": "Pass an argument list."}
    return {**base, **overrides}


class ContractTest(unittest.TestCase):
    def test_valid_review_has_no_problems(self):
        self.assertEqual(validate_review.problems({"findings": [finding(), finding(severity="nit", pre_existing=True)]}), [])

    def test_schema_and_validator_agree_on_enums_and_keys(self):
        schema = json.loads((SKILL / "assets" / "review.schema.json").read_text())
        item = schema["properties"]["findings"]["items"]
        self.assertEqual(tuple(item["properties"]["severity"]["enum"]), validate_review.SEVERITIES)
        self.assertEqual(tuple(item["properties"]["category"]["enum"]), validate_review.CATEGORIES)
        self.assertEqual(tuple(item["required"]), validate_review.REQUIRED)
        self.assertEqual(schema["properties"]["findings"]["maxItems"], validate_review.MAX_FINDINGS)

    def test_rejects_paths_outside_the_repo(self):
        for path in ("/etc/passwd", "../secrets", "a\\b", ""):
            with self.subTest(path=path):
                self.assertTrue(validate_review.problems({"findings": [finding(path=path)]}))

    def test_rejects_bad_fields(self):
        cases = [finding(line=0), finding(line=True), finding(severity="high"), finding(category="style"),
                 finding(problem=" "), finding(fix="x" * 2001), finding(extra=1)]
        for case in cases:
            with self.subTest(case=case):
                self.assertTrue(validate_review.problems({"findings": [case]}))
        self.assertTrue(validate_review.problems({"findings": [finding()] * 51}))
        self.assertTrue(validate_review.problems({"findings": [], "verdict": "ok"}))
        self.assertTrue(validate_review.problems([]))

    def test_markdown_groups_by_severity(self):
        text = validate_review.to_markdown({"findings": [finding(severity="nit", category="docs", pre_existing=True), finding()]})
        self.assertLess(text.index("## Blocking"), text.index("## Nits"))
        self.assertIn("- `app.py:3` **Security** · Title goes into os.system. Pass an argument list.", text)
        self.assertIn("**Docs** (pre-existing)", text)
        self.assertNotIn("No blocking findings.", text)

    def test_markdown_without_blocking_findings_says_so(self):
        self.assertEqual(validate_review.to_markdown({"findings": []}), "No blocking findings.\n")
        self.assertTrue(validate_review.to_markdown({"findings": [finding(severity="nit")]}).startswith("No blocking findings."))

    def test_cli_writes_markdown_and_reports_problems(self):
        with tempfile.TemporaryDirectory() as tmp:
            good, bad, md = Path(tmp, "good.json"), Path(tmp, "bad.json"), Path(tmp, "out", "review.md")
            good.write_text(json.dumps({"findings": [finding()]}))
            bad.write_text(json.dumps({"findings": [finding(line=-1)]}))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(validate_review.main([str(good), "--markdown", str(md)]), 0)
                self.assertEqual(validate_review.main([str(bad)]), 1)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(validate_review.main([str(Path(tmp, "missing.json"))]), 2)
            self.assertIn("## Blocking", md.read_text())


PATCH = "@@ -1,3 +1,4 @@\n import os\n-x = 1\n+x = 2\n+y = 3\n print(x)\n\\ No newline at end of file"


class PublisherTest(unittest.TestCase):
    def test_commentable_lines_are_new_side_lines(self):
        self.assertEqual(post_review.commentable_lines([{"filename": "app.py", "patch": PATCH}]), {"app.py": {1, 2, 3, 4}})
        self.assertEqual(post_review.commentable_lines([{"filename": "logo.png"}]), {"logo.png": set()})

    def test_findings_off_the_diff_stay_in_the_body(self):
        review = {"findings": [finding(line=2), finding(path="other.py", line=9)]}
        payload = post_review.build_payload(review, {"app.py": {2}}, "abc123", validate_review)
        self.assertEqual(payload["event"], "COMMENT")
        self.assertEqual(payload["commit_id"], "abc123")
        self.assertEqual([(c["path"], c["line"], c["side"]) for c in payload["comments"]], [("app.py", 2, "RIGHT")])
        self.assertIn("`other.py:9`", payload["body"])
        self.assertIn("1 finding(s) point at lines", payload["body"])

    def test_mentions_are_neutralised(self):
        review = {"findings": [finding(problem="Ping @octocat and @org/team now.")]}
        payload = post_review.build_payload(review, {"app.py": {3}}, "abc", validate_review)
        self.assertIsNone(re.search(r"@[A-Za-z]", payload["comments"][0]["body"]))
        self.assertIsNone(re.search(r"@[A-Za-z]", payload["body"]))

    def test_invalid_review_posts_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "review.json")
            path.write_text(json.dumps({"findings": [finding(path="../x")]}))
            with mock.patch.dict("os.environ", {"GITHUB_TOKEN": "fake-token"}), \
                    mock.patch.object(post_review, "request") as api, contextlib.redirect_stderr(io.StringIO()):
                code = post_review.main([str(path), "--repo", "o/r", "--pr", "1", "--commit", "abc", "--skill-dir", str(SKILL)])
            self.assertEqual(code, 1)
            api.assert_not_called()

    def test_missing_token_is_an_input_error(self):
        with mock.patch.dict("os.environ", {}, clear=True), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(post_review.main(["r.json", "--repo", "o/r", "--pr", "1", "--commit", "a"]), 2)

    def test_stale_inline_position_falls_back_to_summary(self):
        calls = []

        def fake(method, path, token, body=None):
            calls.append(body)
            if len(calls) == 1:
                raise urllib.error.HTTPError(path, 422, "Unprocessable", {}, io.BytesIO(b"{}"))
        payload = {"body": "b", "comments": [{"path": "a", "line": 1}], "event": "COMMENT", "commit_id": "c"}
        with mock.patch.object(post_review, "request", side_effect=fake), contextlib.redirect_stderr(io.StringIO()):
            post_review.post("o/r", 1, "t", payload)
        self.assertEqual(calls[1]["comments"], [])

    def test_posts_one_review_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "review.json")
            path.write_text(json.dumps({"findings": [finding(line=2)]}))
            responses = {"GET": [{"filename": "app.py", "patch": PATCH}], "POST": {}}
            sent = []

            def fake(method, api_path, token, body=None):
                sent.append((method, api_path, body))
                return responses[method]
            with mock.patch.dict("os.environ", {"GITHUB_TOKEN": "fake-token"}), \
                    mock.patch.object(post_review, "request", side_effect=fake), contextlib.redirect_stdout(io.StringIO()):
                code = post_review.main([str(path), "--repo", "o/r", "--pr", "7", "--commit", "abc", "--skill-dir", str(SKILL)])
            self.assertEqual(code, 0)
            self.assertEqual(sent[-1][1], "/repos/o/r/pulls/7/reviews")
            self.assertEqual(len(sent[-1][2]["comments"]), 1)


class WorkflowTest(unittest.TestCase):
    """Both model workflows share every step except the one that runs the model."""

    FILES = {"claude": PLUGIN / "adapters/model/claude/github/ai-review-claude.yml",
             "codex": PLUGIN / "adapters/model/codex/github/ai-review-codex.yml"}

    def without_model_step(self, model: str) -> str:
        text = re.sub(r"      - name: Review with \w+\n(?:        .*\n)+", "", self.FILES[model].read_text())
        text = text.replace(f"name: ai-review-{model}", "name: ai-review-MODEL")
        return text.replace(f"== '{model}'", "== 'MODEL'").replace(f"set to {model}.", "set to MODEL.")

    def test_shared_steps_are_identical(self):
        self.assertEqual(self.without_model_step("claude"), self.without_model_step("codex"))

    def test_review_job_restores_the_rules_from_base(self):
        for model, path in self.FILES.items():
            loop = re.search(r"^          for path in (.*); do$", path.read_text(), re.M)
            self.assertIsNotNone(loop, model)
            restored = set(loop.group(1).split())
            self.assertLessEqual({".agents/skills/reviewing-pull-requests", ".agents/ai-review",
                                  "AGENTS.md", "CLAUDE.md"}, restored, model)

    def test_collector_runs_only_the_base_branch_copy_and_can_be_turned_off(self):
        for model, path in self.FILES.items():
            text = path.read_text()
            step = text.split("      - name: Collect the open findings of earlier reviews\n", 1)[1].split("      - ", 1)[0]
            self.assertIn("(vars.AI_REVIEW_RESOLVE_FIXED || '{{scaffold.resolve_fixed}}') == 'true'", step, model)
            self.assertIn('git cat-file -e "$BASE_SHA:.github/ai-review/collect_earlier.py"', step, model)
            self.assertIn(".github/ai-review", re.search(r"for path in (.*); do", text).group(1), model)
            publish = text.split("\n  publish:\n", 1)[1]
            self.assertIn("RESOLVE_FIXED: ${{ vars.AI_REVIEW_RESOLVE_FIXED || '{{scaffold.resolve_fixed}}' }}", publish)
            self.assertIn("extra=(--resolve", publish, model)

    def test_every_job_has_a_timeout(self):
        for model, path in self.FILES.items():
            text = path.read_text()
            self.assertEqual(text.count("    runs-on: ubuntu-latest\n    timeout-minutes: "), 2, model)

    def test_publish_job_never_runs_pull_request_code(self):
        for model, path in self.FILES.items():
            publish = path.read_text().split("\n  publish:\n", 1)[1]
            self.assertNotIn("head.sha }}\n        run: |", publish, model)
            self.assertNotIn('git checkout "$HEAD_SHA"', publish, model)
            self.assertIn("ref: ${{ github.event.pull_request.base.sha }}", publish, model)
            self.assertIn("if: steps.publisher.outputs.ready == 'true'", publish, model)

    def test_model_job_skips_drafts_and_forks(self):
        for model, path in self.FILES.items():
            condition = re.search(r"^  review:\n(?:    #.*\n)*    if: (.*)$", path.read_text(), re.M)
            self.assertIsNotNone(condition, model)
            self.assertIn("github.event.pull_request.draft == false", condition.group(1), model)
            self.assertIn("github.event.pull_request.head.repo.full_name == github.repository",
                          condition.group(1), model)

    def test_model_job_cannot_write_and_publish_job_runs_base_code(self):
        for model, path in self.FILES.items():
            with self.subTest(model=model):
                text = path.read_text()
                review, publish = text.split("\n  publish:\n")
                self.assertNotIn(": write", review)
                self.assertIn("pull-requests: write", publish)
                self.assertIn("ref: ${{ github.event.pull_request.base.sha }}", publish)
                self.assertIn("persist-credentials: false", review)
                self.assertNotIn("github.event.pull_request.title", text)
                self.assertNotIn("github.event.pull_request.body", text)


if __name__ == "__main__":
    unittest.main()
