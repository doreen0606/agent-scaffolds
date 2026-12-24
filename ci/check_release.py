#!/usr/bin/env python3
"""Release gate: a plugin whose files changed since BASE must carry a new version.

  python3 ci/check_release.py --base origin/main

For every plugin with changed files, plugin.json's version must differ from the version at BASE
(a plugin new since BASE passes), and validate_plugins.py already requires its CHANGELOG entry.
Exit 0 = ok, 1 = a changed plugin kept its version, 2 = git error.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def git(*args: str) -> str:
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return result.stdout


def changed_plugins(base: str) -> set[str]:
    names = git("diff", "--name-only", f"{base}...HEAD", "--", "plugins/").split()
    return {Path(n).parts[1] for n in names if len(Path(n).parts) > 2}


def version_at(base: str, plugin: str) -> str | None:
    try:
        return json.loads(git("show", f"{base}:plugins/{plugin}/.claude-plugin/plugin.json"))["version"]
    except (RuntimeError, json.JSONDecodeError, KeyError):
        return None


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", required=True)
    args = parser.parse_args(argv)
    try:
        changed = changed_plugins(args.base)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    stale = []
    for plugin in sorted(changed):
        manifest = ROOT / "plugins" / plugin / ".claude-plugin" / "plugin.json"
        if not manifest.exists():
            continue  # removed plugin
        now = json.loads(manifest.read_text(encoding="utf-8"))["version"]
        before = version_at(args.base, plugin)
        status = "new" if before is None else ("unchanged" if before == now else f"{before} -> {now}")
        print(f"{plugin}: {status}")
        if before == now:
            stale.append(plugin)
    if stale:
        print(f"\nBump the version and add a CHANGELOG entry for: {', '.join(stale)}")
        return 1
    print("Release gate passed." if changed else "No plugin changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
