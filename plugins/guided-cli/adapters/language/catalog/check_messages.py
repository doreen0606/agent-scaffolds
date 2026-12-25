#!/usr/bin/env python3
"""Check the message catalogs in locales/*.json: nothing missing, nothing unused, placeholders kept.

  python3 tools/check_messages.py [--locales DIR] [--source LANGUAGE] [--code DIR ...]

Every catalog must have the same keys. With --code, the keys must also match the messages that
Python code passes to tr() and Labels(), plus the words of terminal_kit. --source names the language
the code is written in; its catalog, when there is one, needs only the terminal_kit words.
Exit codes: 0 ok, 1 problems found, 2 bad input. Standard library only.
"""
import argparse
import ast
import json
import string
import sys
from pathlib import Path

SKIPPED = {"tests", "node_modules", "venv", "build", "dist"}   # and every folder that starts with a dot


def placeholders(text):
    return {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}


def python_files(folder):
    for path in sorted(folder.rglob("*.py")):
        parents = path.relative_to(folder).parts[:-1]
        if not any(part in SKIPPED or part.startswith(".") for part in parents):
            yield path


def code_messages(folders):
    """(messages passed to tr() or Labels(), words of the kit) found in Python files."""
    messages, words = set(), set()
    for path in (p for folder in folders for p in python_files(Path(folder))):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("tr", "Labels") and node.args:
                first = node.args[0]
                values = first.values if isinstance(first, ast.Dict) else [first]
                messages |= {v.value for v in values if isinstance(v, ast.Constant) and isinstance(v.value, str)}
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "WORDS" for t in node.targets):
                words |= {v.value for v in getattr(node.value, "values", []) if isinstance(v, ast.Constant)}
    return messages, words


def problems(catalogs, source="", code=None):
    """One line per problem. `code` is the result of code_messages(), or None to compare catalogs only."""
    compared = {name: keys for name, keys in catalogs.items() if name != source}
    expected = code[0] | code[1] if code else set().union(*compared.values())
    found = []
    for name, catalog in sorted(catalogs.items()):
        wanted = (code[1] if code else set()) if name == source else expected
        found += [f"{name}: missing {key!r}" for key in sorted(wanted - set(catalog))]
        if name != source:
            found += [f"{name}: unused {key!r}" for key in sorted(set(catalog) - wanted)]
        for key, text in sorted(catalog.items()):
            if not isinstance(text, str) or not text:
                found.append(f"{name}: empty {key!r}")
            elif placeholders(key) != placeholders(text):
                found.append(f"{name}: placeholders differ in {key!r}")
    return found


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--locales", type=Path, default=Path("locales"))
    parser.add_argument("--source", default="", help="language the code is written in")
    parser.add_argument("--code", nargs="*", default=[], help="folders with Python code that calls tr()")
    args = parser.parse_args(argv)
    files = sorted(args.locales.glob("*.json"))
    if not files:
        print(f"no catalogs in {args.locales}; add one JSON file per language", file=sys.stderr)
        return 2
    try:
        catalogs = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in files}
        found = problems(catalogs, args.source, code_messages(args.code) if args.code else None)
    except (OSError, ValueError, SyntaxError) as error:
        print(f"cannot read the messages: {error}", file=sys.stderr)
        return 2
    print("\n".join(found) if found else f"{len(files)} catalog(s) complete: {', '.join(catalogs)}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
