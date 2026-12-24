"""lib/scaffold.py: choosing adapters, rendering, locking, switching and drift checks."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import scaffold  # noqa: E402
from plugin_builder import NAME, build_repo  # noqa: E402


class ScaffoldTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.plugin = build_repo(Path(self.tmp.name) / "repo")
        self.target = Path(self.tmp.name) / "target"
        self.target.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = scaffold.main([args[0], *(["--target", str(self.target)] if args[0] != "options" else []),
                                  *args[1:]], root=self.plugin)
        return code, out.getvalue()

    def apply(self, *args: str) -> tuple[int, str]:
        """apply with every port decided; a later --use in args wins."""
        return self.run_cli("apply", "--use", "model=alpha", "--use", "platform=here", *args)

    def lock(self) -> dict:
        return json.loads((self.target / ".scaffolds" / f"{NAME}.json").read_text())

    def test_options_list_status_and_reason(self):
        code, out = self.run_cli("options")
        self.assertEqual(code, 0)
        self.assertIn("alpha (default) [verified]", out)
        self.assertIn("choose when: the team runs beta", out)
        self.assertIn("requires secrets: ALPHA_TOKEN", out)

    def test_plan_writes_nothing(self):
        code, out = self.run_cli("plan")
        self.assertEqual(code, 0, out)
        self.assertIn("+ greeting.txt", out)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_apply_renders_scaffold_values_only(self):
        self.assertEqual(self.apply("--set", "who=team")[0], 0)
        self.assertEqual((self.target / "greeting.txt").read_text(), "hello team ${{ github.token }}\n")
        self.assertEqual((self.target / ".agents/shared/rules.md").read_text(), "rules\n")
        self.assertTrue((self.target / ".alpha/shared").is_symlink())
        self.assertEqual(self.lock()["adapters"], {"model": "alpha", "platform": "here"})
        self.assertEqual(self.lock()["version"], "1.0.0")

    def test_first_run_lists_required_secrets(self):
        _, out = self.apply()
        self.assertIn("secret ALPHA_TOKEN", out)

    def test_documented_adapter_is_flagged(self):
        _, out = self.run_cli("plan", "--use", "model=beta")
        self.assertIn("not yet run", out)

    def test_unsupported_adapter_is_refused(self):
        code, out = self.run_cli("plan", "--use", "model=gamma")
        self.assertEqual(code, 2)
        self.assertIn("unsupported", out)

    def test_unknown_port_and_value_are_refused(self):
        self.assertEqual(self.run_cli("plan", "--use", "cloud=x")[0], 2)
        self.assertEqual(self.run_cli("plan", "--set", "nope=1")[0], 2)

    def test_switching_adapter_removes_old_files(self):
        self.apply()
        code, out = self.run_cli("apply", "--use", "model=beta")
        self.assertEqual(code, 0, out)
        self.assertFalse((self.target / ".ci/alpha.yml").exists())
        self.assertTrue((self.target / ".ci/beta.yml").exists())

    def test_edited_file_is_a_conflict(self):
        self.apply()
        (self.target / "greeting.txt").write_text("mine\n")
        code, out = self.run_cli("apply", "--set", "who=team")
        self.assertEqual(code, 1)
        self.assertIn("! greeting.txt", out)
        self.assertEqual((self.target / "greeting.txt").read_text(), "mine\n")
        self.assertEqual(self.run_cli("apply", "--set", "who=team", "--force")[0], 0)

    def test_existing_foreign_file_is_a_conflict(self):
        (self.target / "greeting.txt").write_text("already here\n")
        self.assertEqual(self.apply()[0], 1)

    def test_edited_file_from_old_adapter_is_kept(self):
        self.apply()
        (self.target / ".ci/alpha.yml").write_text("customised\n")
        code, out = self.run_cli("apply", "--use", "model=beta")
        self.assertEqual(code, 1)
        self.assertIn("! .ci/alpha.yml", out)

    def test_check_reports_edits_and_missing_files(self):
        self.apply()
        self.assertEqual(self.run_cli("check")[0], 0)
        (self.target / "greeting.txt").write_text("changed\n")
        (self.target / ".ci/alpha.yml").unlink()
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("edited   greeting.txt", out)
        self.assertIn("missing  .ci/alpha.yml", out)

    def test_when_block_follows_the_other_port(self):
        self.apply()
        self.assertFalse((self.target / ".ci/alpha-job.yml").exists())
        code, out = self.run_cli("apply", "--use", "platform=ci")
        self.assertEqual(code, 0, out)
        self.assertTrue((self.target / ".ci/alpha-job.yml").exists())
        self.assertIn("variable ALPHA_REGION", out)

    def test_reapply_keeps_recorded_choices_and_values(self):
        self.apply("--use", "model=beta", "--set", "who=team")
        code, out = self.run_cli("apply")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.lock()["adapters"]["model"], "beta")
        self.assertEqual((self.target / "greeting.txt").read_text(), "hello team ${{ github.token }}\n")
        self.run_cli("apply", "--use", "model=alpha")
        self.assertEqual(self.lock()["values"]["who"], "team")

    def test_first_apply_asks_for_every_undecided_port_and_writes_nothing(self):
        code, out = self.run_cli("apply", "--use", "platform=here")
        self.assertEqual(code, 2)
        self.assertIn("Which runtime does the team run?", out)
        self.assertIn("We run alpha ──▶ --use model=alpha", out)
        self.assertIn("We run beta ──▶ --use model=beta", out)
        self.assertNotIn("model=gamma", out)  # unsupported adapters are never offered
        self.assertNotIn("Where should it run?", out)  # already decided
        self.assertEqual(list(self.target.iterdir()), [])

    def test_force_does_not_skip_the_questions(self):
        self.assertEqual(self.run_cli("apply", "--force")[0], 2)

    def test_plan_marks_ports_that_nobody_decided(self):
        code, out = self.run_cli("plan")
        self.assertEqual(code, 0, out)
        self.assertIn("Undecided", out)
        self.assertNotIn("Undecided", self.run_cli("plan", "--use", "model=beta", "--use", "platform=ci")[1])

    def test_options_list_the_question_and_what_decides_it(self):
        _, out = self.run_cli("options")
        self.assertIn("otherwise ask: Which runtime does the team run?", out)
        self.assertIn("decided by: the request names a runtime", out)
        self.assertIn("answer: We run beta", out)

    def test_check_without_lock_is_bad_input(self):
        self.assertEqual(self.run_cli("check")[0], 2)


if __name__ == "__main__":
    unittest.main()
