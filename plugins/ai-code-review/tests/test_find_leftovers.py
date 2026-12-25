"""Tests for the leftover finder bundled with the reviewing-pull-requests skill."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "reviewing-pull-requests"
SCRIPT = SKILL / "scripts" / "find_leftovers.py"
FIXTURES = ROOT / "evals" / "reviewing-pull-requests" / "fixtures"


def run(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, input=stdin)


def report(fixture: str) -> str:
    folder = FIXTURES / fixture
    result = run(str(folder / "pr.diff"), str(folder))
    assert result.returncode == 0, result.stderr
    return result.stdout


class FindLeftoversTests(unittest.TestCase):
    def test_renamed_command_leaves_docs_help_and_a_test_only_function(self) -> None:
        out = report("code-pr")
        self.assertIn("removed command export:", out)
        self.assertIn("README.md:8", out)
        self.assertIn("clipnote.py:9  HELP", out)
        self.assertIn("removed option --dest:", out)
        self.assertIn("clipnote.py: export_notes  (only tests use it)", out)
        self.assertIn("clipnote.py:5: shutil", out)

    def test_documented_options_missing_from_the_parser(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "cli.py").write_text('parser = ArgumentParser(prog="linkdigest")\nparser.add_argument("--limit", type=int)\n')
            lines = "Run `linkdigest --limit 5 --fast`.\nInstall with `uv tool install --editable .`.\n"
            (repo / "README.md").write_text(lines)
            diff = repo / "pr.diff"
            diff.write_text("--- a/README.md\n+++ b/README.md\n@@ -0,0 +1,2 @@\n" + "".join("+" + l + "\n" for l in lines.splitlines()))
            out = run(str(diff), tmp).stdout
        self.assertIn("README.md: --fast", out)
        self.assertNotIn("--editable", out)
        self.assertNotIn("--limit", out.split("no add_argument defines:")[1])

    def test_dispatch_tables_and_untouched_code_are_not_reported(self) -> None:
        out = report("clean-pr")
        self.assertNotIn("handle_", out)
        self.assertNotIn("make_preview", out)
        self.assertEqual(out.count("  none"), 4)

    def test_command_words_in_prose_and_overridden_methods_are_not_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "pyproject.toml").write_text('[project.scripts]\nspw = "cli:entry"\n')
            (repo / "cli.py").write_text(
                "import argparse\nimport readline  # noqa: F401\n\n\nclass Parser(argparse.ArgumentParser):\n"
                "    def format_help(self):\n        return ''\n\n\ndef entry():\n"
                "    Parser().add_subparsers().add_parser('confirm')\n    data = {'review': 1}\n")
            (repo / "README.md").write_text("Run `spw --workspace ~/w review` first.\nA review of the code helps.\n")
            diff = repo / "pr.diff"
            diff.write_text("--- a/cli.py\n+++ b/cli.py\n@@ -1 +1 @@\n-    commands.add_parser('review')\n"
                            "+    Parser().add_subparsers().add_parser('confirm')\n")
            out = run(str(diff), tmp).stdout
        self.assertIn("README.md:1", out)
        self.assertNotIn("README.md:2", out)
        self.assertNotIn("cli.py:12", out)
        self.assertNotIn("format_help", out)
        self.assertNotIn("readline", out)

    def test_reads_the_diff_from_stdin(self) -> None:
        folder = FIXTURES / "code-pr"
        result = run("-", str(folder), stdin=(folder / "pr.diff").read_text())
        self.assertIn("export_notes", result.stdout)

    def test_links_and_diff_paths_cannot_read_outside_the_repository(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            (Path(tmp) / "outside.py").write_text("import outside_import\nMARK = 'outside-value'\n")
            (repo / "notes.md").symlink_to(Path(tmp) / "outside.py")
            (repo / "linked.py").symlink_to(Path(tmp) / "outside.py")
            (repo / "app.py").write_text("def MARK():\n    pass\n")
            diff = "".join(f"--- a/{name}\n+++ b/{name}\n@@ -1 +1 @@\n-MARK\n+def MARK():\n"
                           for name in ("app.py", "linked.py", "../outside.py"))
            result = run("-", str(repo), stdin=diff)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("app.py: MARK", result.stdout)
        self.assertNotIn("outside-value", result.stdout)
        self.assertNotIn("outside_import", result.stdout)

    def test_bad_input_explains_what_to_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = run(str(Path(tmp) / "nope.diff"))
            self.assertEqual(missing.returncode, 2)
            self.assertIn("git diff base...HEAD", missing.stderr)
            empty = Path(tmp) / "empty.diff"
            empty.write_text("not a diff\n")
            self.assertIn("names no files", run(str(empty), tmp).stderr)
            self.assertEqual(run().returncode, 2)


if __name__ == "__main__":
    unittest.main()
