"""audit_cli.py: a careful program passes, and each kind of mistake is reported."""
from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_path  # noqa: E402,F401
import audit_cli  # noqa: E402

GOOD = """
import sys
if "-h" in sys.argv:
    print("usage: good [-h]")
elif len(sys.argv) > 1 and sys.argv[1] != "list":
    sys.exit("unknown option; see good -h")
"""
BAD = """
import sys, time
if "-h" in sys.argv:
    print("\\033[31m" + "中" * 50 + "\\033[0m")
elif "wait" in sys.argv:
    time.sleep(60)
elif "ask" in sys.argv:
    input("name: ")
else:
    print("what?")
"""


@unittest.skipIf(os.name == "nt", "the terminal checks need a Unix terminal")
class Audit(unittest.TestCase):
    def audit(self, source, *args, timeout=5):
        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder) / "program.py"
            program.write_text(source, encoding="utf-8")
            found = audit_cli.audit([sys.executable, str(program)], *args, timeout=timeout)
        return [(name, problem) for name, _, problem in found if problem]

    def test_careful_program_passes(self):
        self.assertEqual(self.audit(GOOD, ["list"], ["list"]), [])

    def test_mistakes_are_named(self):
        problems = dict(self.audit(BAD, (), ["ask"]))
        self.assertEqual(set(problems), {"unknown", "piped", "no-color", "width", "closed"})
        self.assertIn("exits 0", problems["unknown"])
        self.assertIn("EOFError", problems["closed"])

    def test_waiting_program_is_stopped(self):
        self.assertIn(("closed", "still waiting after 1s with closed input"), self.audit(BAD, (), ["wait"], timeout=1))

    def test_error_must_name_the_help(self):
        source = 'import sys\nsys.exit(0 if "-h" in sys.argv and not print("usage") else "bad option")'
        self.assertEqual([name for name, _ in self.audit(source)], ["unknown"])

    def test_missing_program_is_bad_input(self):
        for argv in ([], ["--", "no-such-program-here"]):
            with self.assertRaises(SystemExit) as caught, contextlib.redirect_stderr(io.StringIO()):
                audit_cli.main(argv)
            self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
