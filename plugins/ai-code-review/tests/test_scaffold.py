"""Every default adapter combination plans and applies cleanly into an empty repository."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "skills" / f"setting-up-{PLUGIN.name}" / "scripts"))
import scaffold  # noqa: E402


def run(*args: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = scaffold.main(list(args), root=PLUGIN)
    return code, out.getvalue()


class DefaultScaffold(unittest.TestCase):
    def test_apply_then_check_passes(self):
        with tempfile.TemporaryDirectory() as target:
            code, out = run("apply", "--target", target)
            self.assertEqual(code, 0, out)
            lock = json.loads((Path(target) / ".scaffolds" / f"{PLUGIN.name}.json").read_text())
            self.assertEqual(lock["plugin"], PLUGIN.name)
            self.assertEqual(run("check", "--target", target)[0], 0)

    def test_every_listed_adapter_plans(self):
        manifest = json.loads((PLUGIN / "scaffold.json").read_text())
        for meta in sorted(PLUGIN.glob("adapters/*/*/adapter.json")):
            port, adapter_id = meta.parent.parent.name, meta.parent.name
            if json.loads(meta.read_text())["status"] == "unsupported" or port not in manifest["ports"]:
                continue
            with self.subTest(adapter=f"{port}={adapter_id}"), tempfile.TemporaryDirectory() as target:
                code, out = run("plan", "--target", target, "--use", f"{port}={adapter_id}")
                self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
