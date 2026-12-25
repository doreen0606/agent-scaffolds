import unittest
from unittest.mock import patch

import history

FAKE_TOKEN = "sk-test-FAKE-0000"


class HistoryTests(unittest.TestCase):
    def test_note_log_passes_the_path_as_one_argument(self):
        with patch("history.subprocess.run") as run:
            run.return_value.stdout = "abc first\n"
            self.assertEqual(history.note_log("notes/a b.md"), ["abc first"])
        self.assertEqual(run.call_args.args[0][-1], "notes/a b.md")

    def test_preview_setting_renders_the_draft(self):
        self.assertEqual(history.make_preview({"preview": {"text": "hi"}, "token": FAKE_TOKEN}), "hi")


if __name__ == "__main__":
    unittest.main()
