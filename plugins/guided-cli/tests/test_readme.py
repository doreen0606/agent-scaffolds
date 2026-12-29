"""The README's example program runs and prints what the README shows."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
README = (PLUGIN / "README.md").read_text(encoding="utf-8")


class Example(unittest.TestCase):
    def test_example_output(self):
        program = re.search(r"```python\n(.+?)```", README, re.S)[1]
        shown = re.search(r"```text\n(\$ python3 shelf\.py\n.+?)```", README, re.S)[1]
        env = {**os.environ, "PYTHONPATH": str(PLUGIN / "adapters/toolkit/python-stdlib"),
               "PYTHONIOENCODING": "utf-8", "COLUMNS": "80"}
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "shelf.py").write_text(program, encoding="utf-8")
            for part in shown.split("$ python3 shelf.py")[1:]:
                arguments, _, expected = part.partition("\n")
                result = subprocess.run([sys.executable, "shelf.py", *arguments.split()], cwd=folder, env=env,
                                        capture_output=True, encoding="utf-8", timeout=30)
                self.assertEqual((result.stdout + result.stderr).strip(), expected.strip())


if __name__ == "__main__":
    unittest.main()
