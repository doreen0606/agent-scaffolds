#!/usr/bin/env python3
"""List what a change leaves behind: references to removed names, code it made unused,
unused imports in changed Python files, and documented options no parser defines.

  python3 find_leftovers.py DIFF [REPO]

DIFF is a unified diff (`git diff base...HEAD`, `gh pr diff N`), or `-` for stdin.
REPO is the repository after the change (default: the current directory).
Prints candidates grouped by kind; each still needs a human or agent to confirm it.
Exit 0 after printing (even with candidates), 2 when the input cannot be read.
Python 3.9+ standard library only.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
TEXT_SUFFIXES = {".py", ".md", ".txt", ".rst", ".toml", ".cfg", ".ini", ".yml", ".yaml", ".json", ".sh"}
MAX_FILE_BYTES = 1_000_000          # larger files are generated or vendored; skip them
MAX_HITS_PER_NAME = 20              # enough to act on; more means the name is too generic
DEF = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)")
TOP_DEF = re.compile(r"^(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)")  # methods are called by frameworks
PROG = re.compile(r"prog\s*=\s*['\"]([\w.-]+)['\"]")
SCRIPT_ENTRY = re.compile(r"^\s*['\"]?([\w.-]+)['\"]?\s*=\s*['\"][\w.]+:\w+['\"]", re.M)
COMMAND_GAP = r"(?:\s+--?[\w-]+(?:[= ](?!-)\S+)?)*\s+"  # global options between program and command
PARSER_NAME = re.compile(r"add_parser\(\s*['\"]([\w-]+)['\"]")
OPTION = re.compile(r"(?<![\w-])(--[a-z][\w-]*)")
ARGUMENT = re.compile(r"add_argument\(([^)]*)")
KEEP_NAMES = {"main", "setUp", "tearDown", "setUpClass", "tearDownClass"}


def parse_diff(text: str) -> dict[str, dict[str, list[str]]]:
    """Map each file in the diff to its added and removed lines."""
    files: dict[str, dict[str, list[str]]] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("+++ "):
            path = line[4:].strip()
            current = None if path == "/dev/null" else files.setdefault(
                path[2:] if path.startswith("b/") else path, {"added": [], "removed": []})
        elif line.startswith("--- ") or line.startswith("diff --git"):
            if line.startswith("--- ") and line[4:].strip() != "/dev/null":
                old = line[4:].strip()
                old = old[2:] if old.startswith("a/") else old
                current = files.setdefault(old, {"added": [], "removed": []})
        elif current is not None and line.startswith("+") and not line.startswith("+++"):
            current["added"].append(line[1:])
        elif current is not None and line.startswith("-") and not line.startswith("---"):
            current["removed"].append(line[1:])
    return files


def is_inside(root: Path, path: Path) -> bool:
    """False when a link or `..` leads out of the repository: the change under review is untrusted."""
    try:
        return path.resolve().is_relative_to(root)
    except (OSError, RuntimeError):  # a link loop
        return False


def repo_files(root: Path) -> list[Path]:
    found = []
    for path in root.rglob("*"):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.suffix in TEXT_SUFFIXES and is_inside(root, path) and path.is_file() and path.stat().st_size <= MAX_FILE_BYTES:
            found.append(path)
    return sorted(found)


def is_test(path: Path) -> bool:
    return any(part in {"tests", "test"} for part in path.parts) or path.name.startswith("test_")


def hits(root: Path, files: list[Path], pattern: re.Pattern, skip=lambda path, line: False):
    for path in files:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(lines, 1):
            if pattern.search(line) and not skip(path, line):
                yield path.relative_to(root), number, line.strip()


def programs(root: Path, files: list[Path]) -> set[str]:
    """Names users type to run this repo's CLIs: console scripts, prog= values, parser modules."""
    names = set()
    pyproject = root / "pyproject.toml"
    if is_inside(root, pyproject) and pyproject.is_file():
        text = pyproject.read_text(encoding="utf-8")
        section = re.search(r"^\[project\.scripts\]\n(.*?)(?=^\[|\Z)", text, re.M | re.S)
        if section:
            names |= set(SCRIPT_ENTRY.findall(section.group(1)))
    for path in files:
        if path.suffix == ".py" and not is_test(path.relative_to(root)):
            text = path.read_text(encoding="utf-8", errors="replace")
            if "ArgumentParser(" in text:
                found = PROG.findall(text)
                names |= set(found) if found else {path.stem}
    return names


def command_pattern(name: str, progs: set[str]) -> re.Pattern:
    """A removed command as users type it (`prog [options] name`), or as code compares or registers it."""
    quoted = rf"['\"]{re.escape(name)}['\"]"
    forms = [rf"(?:==|!=)\s*{quoted}", rf"{quoted}\s*(?:==|!=)", rf"add_parser\(\s*{quoted}"]
    if progs:
        forms.append(rf"\b(?:{'|'.join(map(re.escape, sorted(progs)))}){COMMAND_GAP}{re.escape(name)}(?![\w-])")
    return re.compile("|".join(forms))


def removed_names(diff: dict) -> tuple[set[str], set[str]]:
    """Commands and options that removed lines define and no added line defines again."""
    removed_text = "\n".join(l for f in diff.values() for l in f["removed"])
    added_text = "\n".join(l for f in diff.values() for l in f["added"])
    commands = set(PARSER_NAME.findall(removed_text)) - set(PARSER_NAME.findall(added_text))
    def options(text):
        return {o for args in ARGUMENT.findall(text) for o in OPTION.findall(args)}
    return commands, options(removed_text) - options(added_text)


def made_unused(root: Path, files: list[Path], diff: dict) -> list[str]:
    """Functions and classes in changed Python files whose last non-test use this change removed,
    or that this change added without any use."""
    removed = "\n".join(l for f in diff.values() for l in f["removed"])
    added_defs = {m.group(1) for f in diff.values() for l in f["added"] if (m := DEF.match(l))}
    report = []
    for name in sorted(diff):
        path = root / name
        if path.suffix != ".py" or not is_inside(root, path) or not path.is_file() or is_test(path):
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            match = TOP_DEF.match(line)
            if not match or match.group(1) in KEEP_NAMES or match.group(1).startswith("_"):
                continue
            symbol = match.group(1)
            word = re.compile(rf"\b{re.escape(symbol)}\b")
            uses = [h for h in hits(root, files, word, lambda p, l: bool(DEF.match(l)) and word.search(l))]
            outside_tests = [h for h in uses if not is_test(root / h[0])]
            lost_use = bool(re.search(rf"\b{re.escape(symbol)}\b", removed))
            if not outside_tests and (lost_use or symbol in added_defs):
                where = "only tests use it" if uses else "nothing uses it"
                tests = "".join(f"\n      {p}:{n}  {t}" for p, n, t in uses[:MAX_HITS_PER_NAME])
                report.append(f"  {name}: {symbol}  ({where}){tests}")
    return report


def unused_imports(root: Path, diff: dict) -> list[str]:
    report = []
    for name in sorted(diff):
        path = root / name
        if path.suffix != ".py" or not is_inside(root, path) or not path.is_file() or path.name == "__init__.py":
            continue
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except SyntaxError as error:
            report.append(f"  {name}: cannot parse ({error.msg}, line {error.lineno})")
            continue
        used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        used |= {n.value.id for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
        exported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
                exported |= {e.value for e in getattr(node.value, "elts", []) if isinstance(e, ast.Constant)}
        lines = source.splitlines()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)) and "noqa" not in lines[node.lineno - 1]:
                for alias in node.names:
                    bound = (alias.asname or alias.name).split(".")[0]
                    if alias.name != "*" and bound not in used and bound not in exported:
                        report.append(f"  {name}:{node.lineno}: {bound}")
    return report


def undefined_options(root: Path, files: list[Path], diff: dict, progs: set[str]) -> list[str]:
    """Options on added documentation lines that run this repo's program, which no add_argument defines."""
    if not progs:
        return []
    runs_program = re.compile(rf"\b(?:{'|'.join(map(re.escape, sorted(progs)))})\b")
    defined = set()
    for path in files:
        if path.suffix == ".py":
            text = path.read_text(encoding="utf-8", errors="replace")
            defined |= {o for args in ARGUMENT.findall(text) for o in OPTION.findall(args)}
    defined |= {"--help", "--version"}
    report = []
    for name in sorted(diff):
        if Path(name).suffix not in {".md", ".rst", ".txt"}:
            continue
        mentioned = {o for l in diff[name]["added"] if runs_program.search(l) for o in OPTION.findall(l)}
        for option in sorted(mentioned - defined):
            report.append(f"  {name}: {option}")
    return report


def section(title: str, lines: list[str]) -> str:
    return f"{title}\n" + ("\n".join(lines) if lines else "  none")


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3) or argv[1] in {"-h", "--help"}:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if argv[1] == "-" else Path(argv[1]).read_text(encoding="utf-8")
    except OSError as error:
        print(f"Cannot read the diff {argv[1]}: {error.strerror}. Pass a file from `git diff base...HEAD > pr.diff` or `-`.", file=sys.stderr)
        return 2
    root = Path(argv[2] if len(argv) == 3 else ".").resolve()
    if not root.is_dir():
        print(f"{root} is not a folder. Pass the repository after the change as the second argument.", file=sys.stderr)
        return 2
    diff = parse_diff(text)
    if not diff:
        print("The diff names no files. Check that it is a unified diff (lines starting with +++ and ---).", file=sys.stderr)
        return 2
    files = repo_files(root)
    progs = programs(root, files)
    commands, options = removed_names(diff)
    stale = []
    for label, names, build in (("command", commands, lambda n: command_pattern(n, progs)),
                                ("option", options, lambda n: re.compile(rf"(?<![\w-]){re.escape(n)}(?![\w-])"))):
        for removed in sorted(names):
            found = list(hits(root, files, build(removed)))
            if found:
                stale.append(f"  removed {label} {removed}:" + "".join(
                    f"\n      {p}:{n}  {t}" for p, n, t in found[:MAX_HITS_PER_NAME]))
    print(section("References to removed commands and options (check docs, help text, messages, tests):", stale))
    print(section("\nCode this change left unused:", made_unused(root, files, diff)))
    print(section("\nUnused imports in changed Python files:", unused_imports(root, diff)))
    print(section("\nOptions documented in changed docs that no add_argument defines:", undefined_options(root, files, diff, progs)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
