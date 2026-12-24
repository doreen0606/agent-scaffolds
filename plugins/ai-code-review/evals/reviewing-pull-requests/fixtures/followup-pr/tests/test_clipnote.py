import json
import tempfile
import unittest
from pathlib import Path

import clipnote


class ExportTests(unittest.TestCase):
    def test_export_writes_markdown(self):
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dest:
            Path(src, "a.json").write_text(json.dumps({"id": "a", "title": "A", "body": "hello"}))
            clipnote.export_notes(src, dest)
            self.assertEqual(Path(dest, "a.md").read_text(), "hello")


if __name__ == "__main__":
    unittest.main()
