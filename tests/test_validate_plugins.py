"""ci/validate_plugins.py enforces the product standard and new_plugin.py output fails it."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
from plugin_builder import NAME, REPO, build_repo  # noqa: E402
from validate_plugins import unpinned_actions, validate  # noqa: E402

SHA = "0123456789abcdef0123456789abcdef01234567"


class PinnedActionsTest(unittest.TestCase):
    def test_accepts_only_a_full_sha_with_a_release_comment(self):
        text = "\n".join([
            f"      - uses: actions/checkout@{SHA} # v5.1.0",
            f"        uses: openai/codex-action@{SHA} # v1",
            "      - uses: ./local-action",
            "      - uses: actions/checkout@v5",
            f"      - uses: actions/checkout@{SHA[:7]} # v5",
            f"      - uses: actions/checkout@{SHA}",
        ])
        self.assertEqual(unpinned_actions(text), ["actions/checkout@v5", f"actions/checkout@{SHA[:7]}",
                                                  f"actions/checkout@{SHA}"])


class ValidatorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.plugin = build_repo(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def errors(self) -> str:
        return "\n".join(validate(self.root).errors)

    def edit(self, rel: str, old: str, new: str) -> None:
        path = self.plugin / rel
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new))

    def test_complete_plugin_passes(self):
        self.assertEqual(self.errors(), "")

    def test_generated_workflow_must_pin_actions_to_a_sha(self):
        workflow = self.plugin / "adapters" / "model" / "alpha" / "github" / "flow.yml"
        workflow.parent.mkdir(parents=True, exist_ok=True)
        workflow.write_text(f"steps:\n  - uses: actions/checkout@{SHA} # v5.1.0\n")
        self.assertEqual(self.errors(), "")
        workflow.write_text("steps:\n  - uses: actions/checkout@v5\n")
        self.assertIn("adapters/model/alpha/github/flow.yml uses 'actions/checkout@v5'", self.errors())

    def test_repository_workflows_must_pin_actions_too(self):
        workflow = self.root / ".github" / "workflows" / "ci.yml"
        workflow.parent.mkdir(parents=True, exist_ok=True)
        workflow.write_text("jobs:\n  a:\n    steps:\n      - uses: actions/setup-python@v5\n")
        self.assertIn("[repository]", "\n".join(f"[{e.split(']')[0].strip('[')}]" for e in validate(self.root).errors))

    def test_missing_readme_section(self):
        self.edit("README.md", "## Security model", "## Safety")
        self.assertIn("sections must be, in order", self.errors())

    def test_architecture_needs_ascii_diagram(self):
        self.edit("README.md", "```text\ncore/greeting.txt", "```\ncore/greeting.txt")
        self.assertIn("'Architecture' needs an ASCII diagram", self.errors())

    def test_support_matrix_must_match_adapter_status(self):
        self.edit("README.md", "| model | beta | documented |", "| model | beta | verified |")
        self.assertIn("| model | beta | documented |", self.errors())

    def test_decision_history_is_rejected(self):
        self.edit("README.md", "Writes one file", "We originally wrote two files; now it writes one file")
        self.assertIn("reads as decision history", self.errors())

    def test_quoted_history_phrase_is_allowed(self):
        self.edit("README.md", "Writes one file", "Flags phrases such as `used to` in docs. Writes one file")
        self.assertEqual(self.errors(), "")

    def test_core_must_not_name_a_model(self):
        (self.plugin / "core" / "greeting.txt").write_text("needs ALPHA_TOKEN\n")
        self.assertIn("core/greeting.txt names 'ALPHA_TOKEN'", self.errors())

    def test_skill_must_not_name_a_model_tool(self):
        self.edit(f"skills/setting-up-{NAME}/SKILL.md", "Run `python3", "Call mcp__github_comment, run `python3")
        self.assertIn("names 'mcp__'", self.errors())

    def test_generator_copy_must_match_lib(self):
        path = self.plugin / "skills" / f"setting-up-{NAME}" / "scripts" / "scaffold.py"
        path.write_text(path.read_text() + "\n# drift\n")
        self.assertIn("differs from lib/scaffold.py", self.errors())

    def test_skill_must_beat_baseline(self):
        self.edit(f"evals/setting-up-{NAME}/baseline.md", "| 1/3 | 3/3 |", "| 3/3 | 3/3 |")
        self.assertIn("does not beat baseline", self.errors())

    def test_unlisted_plugin_and_bad_status(self):
        shutil.copytree(self.plugin, self.root / "plugins" / "other-flow")
        meta = self.plugin / "adapters" / "model" / "beta" / "adapter.json"
        meta.write_text(json.dumps({**json.loads(meta.read_text()), "status": "maybe"}))
        errors = self.errors()
        self.assertIn("plugins/other-flow is not listed", errors)
        self.assertIn("status must be one of", errors)

    def test_when_condition_must_name_another_port(self):
        meta = self.plugin / "adapters" / "model" / "alpha" / "adapter.json"
        data = json.loads(meta.read_text())
        data["when"] = {"model=beta": {}, "platform=ci": {"files": {"gone.yml": "x"}}}
        meta.write_text(json.dumps(data))
        errors = self.errors()
        self.assertIn("when 'model=beta' must be OTHER_PORT=ADAPTER_ID", errors)
        self.assertIn("missing file 'gone.yml'", errors)

    def test_every_port_needs_a_question(self):
        self.edit("scaffold.json", '"decided_by": "the request names a place"', '"decided_by": ""')
        self.assertIn("questions.platform needs", self.errors())

    def test_question_for_an_unknown_port(self):
        self.edit("scaffold.json", '"questions": {', '"questions": {"cloud": {"ask": "a", "decided_by": "b"},')
        self.assertIn("questions.cloud names no port", self.errors())

    def test_selectable_adapter_needs_an_answer(self):
        self.edit("adapters/model/beta/adapter.json", '"answer": "We run beta"', '"answer": ""')
        self.assertIn("adapter.json needs a real 'answer'", self.errors())

    def test_decision_path_must_show_the_question_and_every_adapter(self):
        self.edit("README.md", "Where should it run?", "Place?")
        self.edit("README.md", "model=beta", "beta")
        errors = self.errors()
        self.assertIn("Decision path must contain the question 'Where should it run?'", errors)
        self.assertIn("Decision path must show model=beta", errors)

    def test_setup_skill_needs_an_undecided_scenario(self):
        self.edit(f"evals/setting-up-{NAME}/behavior-eval.json", '"undecided": true', '"undecided": false')
        self.assertIn('"undecided": true', self.errors())

    def test_changelog_needs_current_version(self):
        self.edit(".claude-plugin/plugin.json", '"1.0.0"', '"1.1.0"')
        self.assertIn("'## 1.1.0' entry", self.errors())


class NewPluginTest(unittest.TestCase):
    def test_new_plugin_fails_until_filled_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for part in ("lib", "templates", "scripts", "ci"):
                shutil.copytree(REPO / part, root / part)
            (root / ".claude-plugin").mkdir()
            (root / ".claude-plugin" / "marketplace.json").write_text(
                json.dumps({"name": "agent-scaffolds", "owner": {"name": "example"}, "plugins": []}))
            created = subprocess.run([sys.executable, str(root / "scripts" / "new_plugin.py"), "release-notes"],
                                     capture_output=True, text=True)
            self.assertEqual(created.returncode, 0, created.stderr)
            listed = json.loads((root / ".claude-plugin" / "marketplace.json").read_text())["plugins"]
            self.assertEqual([p["name"] for p in listed], ["release-notes"])
            errors = "\n".join(validate(root).errors)
            self.assertIn("template placeholder", errors)
            self.assertIn("need at least 3", errors)
            self.assertIn("needs a '## Scores' table row", errors)
            self.assertNotIn("differs from lib/scaffold.py", errors)

    def test_vendor_names_are_refused(self):
        result = subprocess.run([sys.executable, str(REPO / "scripts" / "new_plugin.py"), "claude-review"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("models are adapters", result.stderr)


if __name__ == "__main__":
    unittest.main()
