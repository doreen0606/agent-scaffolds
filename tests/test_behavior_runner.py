"""The plugin copy that behavior evals install for the agent."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))
import run_behavior_evals  # noqa: E402


class PluginCopy(unittest.TestCase):
    def test_keeps_template_tests_and_drops_the_plugins_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "plugin"
            for rel in ("evals/s/behavior-eval.json", "tests/test_x.py",
                        "core/templates/tests/a.test.mjs", "adapters/p/a/templates/tests/b.test.mjs",
                        "skills/s/scripts/__pycache__/x.pyc", "skills/s/SKILL.md"):
                (source / rel).parent.mkdir(parents=True, exist_ok=True)
                (source / rel).write_text("x")
            copy = Path(tmp) / "copy"
            shutil.copytree(source, copy, ignore=run_behavior_evals.plugin_copy_ignore(source))
            self.assertFalse((copy / "evals").exists())
            self.assertFalse((copy / "tests").exists())
            self.assertFalse((copy / "skills/s/scripts/__pycache__").exists())
            self.assertTrue((copy / "core/templates/tests/a.test.mjs").is_file())
            self.assertTrue((copy / "adapters/p/a/templates/tests/b.test.mjs").is_file())
            self.assertTrue((copy / "skills/s/SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()
