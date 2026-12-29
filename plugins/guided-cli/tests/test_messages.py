"""The message catalog: tr(), Labels, the kit's own words, and the completeness check."""
from __future__ import annotations

import contextlib
import importlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_path  # noqa: E402
import check_messages  # noqa: E402


class Catalog(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "locales").mkdir()
        package = self.root / "generated_kit"
        shutil.copytree(kit_path.PLUGIN / "adapters/toolkit/python-stdlib/terminal_kit", package,
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(kit_path.PLUGIN / "adapters/language/catalog/messages.py", package)
        sys.path.insert(0, str(self.root))
        self.addCleanup(sys.path.remove, str(self.root))
        self.addCleanup(lambda: [sys.modules.pop(m) for m in list(sys.modules) if m.startswith("generated_kit")])
        self.messages = importlib.import_module("generated_kit.messages")
        self.words = importlib.import_module("generated_kit.words")

    def write(self, language, catalog):
        (self.root / "locales" / f"{language}.json").write_text(json.dumps(catalog), encoding="utf-8")

    def check(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = check_messages.main(["--locales", str(self.root / "locales"), *args])
        return code, out.getvalue()

    def test_language_switch_reaches_messages_labels_and_kit_words(self):
        self.write("zh-TW", {"{0:post|posts} saved": "已儲存 {0} 則", "Tag": "標籤", "Next": "下一步"})
        labels = self.messages.Labels({"tag": "Tag"})
        self.assertEqual(self.messages.tr("{0:post|posts} saved", 1), "1 post saved")
        self.messages.set_language("zh-TW")
        self.assertEqual(self.messages.tr("{0:post|posts} saved", 2), "已儲存 2 則")
        self.assertEqual((labels["tag"], self.words.word("next")), ("標籤", "下一步"))
        self.assertEqual(self.messages.tr("a title with {braces}"), "a title with {braces}")
        self.messages.set_language("en")
        self.assertEqual(labels["tag"], "Tag")

    def test_a_language_name_cannot_leave_the_folder(self):
        (self.root / "secret.json").write_text('{"Tag": "x"}')
        self.messages.set_language("../secret")
        self.assertEqual(self.messages.tr("Tag"), "Tag")

    def test_check_finds_missing_unused_and_mismatched_messages(self):
        (self.root / "app.py").write_text('tr("Saved {name}")\nLabels({"a": "Tag"})\ntr("Quit")\n')
        words = {text: text for text in self.words.WORDS.values()}
        self.write("ja", {**words, "Saved {name}": "{nam}", "Tag": "", "Old": "古い"})
        code, out = self.check("--code", str(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(out.splitlines(), ["ja: missing 'Quit'", "ja: unused 'Old'",
                                            "ja: placeholders differ in 'Saved {name}'", "ja: empty 'Tag'"])

    def test_complete_catalog_passes_and_source_needs_only_kit_words(self):
        (self.root / "app.py").write_text('tr("標籤")\n')
        (self.root / ".venv").mkdir()
        (self.root / ".venv" / "other.py").write_text('tr("not ours")\n')
        words = {text: text for text in self.words.WORDS.values()}
        self.write("en", {**words, "標籤": "Tag"})
        self.write("zh-TW", words)
        code, out = self.check("--source", "zh-TW", "--code", str(self.root))
        self.assertEqual(code, 0, out)

    def test_catalogs_alone_must_have_the_same_keys(self):
        self.write("en", {"tag": "Tag", "quit": "Quit"})
        self.write("ja", {"tag": "タグ"})
        self.assertEqual(self.check(), (1, "ja: missing 'quit'\n"))

    def test_bad_input_exits_2(self):
        self.assertEqual(self.check()[0], 2)
        (self.root / "locales" / "en.json").write_text("{")
        self.assertEqual(self.check()[0], 2)


if __name__ == "__main__":
    unittest.main()
