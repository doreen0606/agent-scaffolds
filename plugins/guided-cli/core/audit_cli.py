#!/usr/bin/env python3
"""Check a command line program from the outside, whatever language it is written in.

  python3 tools/audit_cli.py [--command NAME ...] [--run "ARGS" ...] [--timeout SECONDS] -- PROGRAM [ARG ...]

  python3 tools/audit_cli.py --command add --command list --run "list" -- python3 shelf.py

Always checked: -h, an unknown option, and -h of every --command. A --run line is executed for
real, so name only commands that are safe to run; it gets closed input. HOME and the XDG folders
point to an empty temporary folder, which also shows what a new user sees.

  help        -h exits 0, without a crash
  unknown     an unknown option exits non-zero, on stderr, and names the help to read
  closed      a --run command without input ends in time, without a crash
  piped       no escape codes when output is not a terminal
  no-color    no color on a terminal when NO_COLOR is set
  width       help fits a terminal of 80 columns, counting CJK characters as two

Exit codes: 0 every check passed, 1 a check failed, 2 bad input. Standard library only.
"""
import argparse
import os
import re
import select
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unicodedata

COLUMNS = 80
QUIET_SECONDS = 1.0   # on a terminal, a program silent this long after writing is waiting for an answer
UNKNOWN = "--no-such-option"
ESCAPE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
COLOR = re.compile(r"\x1b\[(?:3[0-8]|4[0-8]|9[0-7]|10[0-7])[0-9;]*m|\x1b\[[0-9;]*;(?:3[0-8]|4[0-8]|9[0-7])[0-9;]*m")
CRASH = re.compile(r"Traceback \(most recent call last\)|^\s+at .+:\d+:\d+\)?$|panicked at|^goroutine \d+ \[|"
                   r"Exception in thread|Segmentation fault|\(core dumped\)", re.M)
HELP = re.compile(r"(?:^|\s|`|')(?:-h|--help|help)\b")


def environment(home, **extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_") and k not in ("NO_COLOR", "FORCE_COLOR", "CLICOLOR_FORCE")}
    return dict(env, HOME=home, TERM="xterm-256color", COLUMNS=str(COLUMNS), **extra)


def run_piped(command, home, timeout):
    """(exit code, stdout, stderr); the code is None after a timeout."""
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout,
                                env=environment(home))
    except subprocess.TimeoutExpired:
        return None, "", ""
    return result.returncode, result.stdout.decode(errors="replace"), result.stderr.decode(errors="replace")


def run_on_terminal(command, home, timeout, **extra):
    """Everything the command writes to an 80-column terminal, or None where there is no pty."""
    try:
        import fcntl
        import pty
        import termios
    except ImportError:
        return None
    main, child = pty.openpty()
    fcntl.ioctl(child, termios.TIOCSWINSZ, struct.pack("HHHH", 40, COLUMNS, 0, 0))
    process = subprocess.Popen(command, stdin=child, stdout=child, stderr=child, env=environment(home, **extra),
                               start_new_session=True)
    os.close(child)
    data, end = b"", time.monotonic() + timeout
    last = None
    while time.monotonic() < end and not (last and time.monotonic() - last > QUIET_SECONDS):
        if not select.select([main], [], [], 0.05)[0]:
            if process.poll() is not None:
                break
            continue
        try:
            chunk = os.read(main, 65536)
        except OSError:  # Linux reports the closed terminal this way
            break
        if not chunk:
            break
        data += chunk
        last = time.monotonic()
    if process.poll() is None:
        try:
            process.wait(0.2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    os.close(main)
    return data.decode(errors="replace").replace("\r\n", "\n")


def width(text):
    return sum(0 if unicodedata.category(c) in ("Mn", "Me", "Cf") else 2 if unicodedata.east_asian_width(c) in "WF" else 1
               for c in text)


def last_line(text):
    return next((line.strip() for line in reversed(text.splitlines()) if line.strip()), "no output")[:100]


def check_help(command, home, timeout):
    code, out, err = run_piped(command, home, timeout)
    if code is None:
        return f"did not finish in {timeout}s"
    if CRASH.search(out + err):
        return "crashed: " + last_line(err or out)
    if code:
        return f"exits {code}: {last_line(err or out)}"
    return "" if (out + err).strip() else "prints nothing"


def check_unknown(command, home, timeout):
    code, out, err = run_piped(command, home, timeout)
    if code is None:
        return f"did not finish in {timeout}s"
    if CRASH.search(out + err):
        return "crashed: " + last_line(err or out)
    if code == 0:
        return "exits 0, so a script cannot tell that the option was wrong"
    if not err.strip():
        return "the error is not on stderr"
    return "" if HELP.search(err) else "the error does not name the help to read, such as `-h`"


def check_closed(command, home, timeout):
    code, out, err = run_piped(command, home, timeout)
    if code is None:
        return f"still waiting after {timeout}s with closed input"
    return "crashed: " + last_line(err or out) if CRASH.search(out + err) else ""


def check_piped(command, home, timeout):
    _, out, err = run_piped(command, home, timeout)
    return "writes escape codes into a pipe" if ESCAPE.search(out + err) else ""


def check_no_color(command, home, timeout):
    text = run_on_terminal(command, home, timeout, NO_COLOR="1")
    return "uses color although NO_COLOR is set" if text and COLOR.search(text) else ""


def check_width(command, home, timeout):
    text = run_on_terminal(command, home, timeout)
    long = [line for line in ESCAPE.sub("", text or "").splitlines() if width(line) > COLUMNS]
    return f"{len(long)} line(s) wider than {COLUMNS} columns: {long[0].strip()[:60]}…" if long else ""


def audit(program, commands=(), runs=(), timeout=10):
    """[(check, command line, problem or '')]"""
    helps = [program, *([*program, *shlex.split(name)] for name in commands)]
    plan = [("help", check_help, c, ["-h"]) for c in helps] + [("unknown", check_unknown, program, [UNKNOWN])]
    plan += [("piped", check_piped, c, ["-h"]) for c in helps]
    plan += [("no-color", check_no_color, c, ["-h"]) for c in helps]
    plan += [("width", check_width, c, ["-h"]) for c in helps]
    for line in runs:
        full = [*program, *shlex.split(line)]
        plan += [("closed", check_closed, full, []), ("piped", check_piped, full, []),
                 ("no-color", check_no_color, full, [])]
    results = []
    for name, check, command, extra in plan:
        home = tempfile.mkdtemp(prefix="audit-cli-")
        try:
            results.append((name, shlex.join([*command, *extra]), check([*command, *extra], home, timeout)))
        finally:
            shutil.rmtree(home, ignore_errors=True)
    return results


def main(argv):
    if "--" not in argv:
        argv = [*argv, "--"]
    split = argv.index("--")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--command", action="append", default=[], metavar="NAME", help="a subcommand whose -h to check")
    parser.add_argument("--run", action="append", default=[], metavar="ARGS", help="arguments that are safe to run for real")
    parser.add_argument("--timeout", type=float, default=10, metavar="SECONDS")
    args, program = parser.parse_args(argv[:split]), argv[split + 1:]
    if not program:
        parser.error("name the program after --, for example: -- python3 shelf.py")
    if not shutil.which(program[0]):
        parser.error(f"{program[0]} is not a program that can be run")
    results = audit(program, args.command, args.run, args.timeout)
    failed = [r for r in results if r[2]]
    for name, command, problem in results:
        print(f"{'✗' if problem else '✓'} {name:<9} {command}" + (f"\n    {problem}" if problem else ""))
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
