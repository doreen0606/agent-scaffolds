"""Headings, boxes, result lines and the next step."""
import sys

from .style import STYLES, colored, pad, paint, terminal_columns, width, wrap
from .words import word

BOX_WIDTH = 72
BOX_MIN_WIDTH = 40


def section(title, stream=None):
    """Separate the stages of one command."""
    stream = stream or sys.stdout
    print("\n" + paint(f"━━ {title} ━━", "title", stream), file=stream)


def box(title, rows, size=None):
    """Return framed rows; (label, value) pairs line up in two columns. For key facts, not for every line."""
    size = size or max(BOX_MIN_WIDTH, min(BOX_WIDTH, terminal_columns()))
    inner = size - 4
    label_width = max((width(row[0]) for row in rows if isinstance(row, tuple)), default=0)
    lines = []
    for row in rows:
        if not isinstance(row, tuple):
            lines += wrap(str(row), inner)
            continue
        indent = " " * (label_width + 2)
        for number, part in enumerate(wrap(str(row[1]), inner - len(indent))):
            lines.append((pad(row[0], label_width) + "  " if number == 0 else indent) + part)
    top = f"┌─ {title} "
    frame = [top + "─" * max(0, size - width(top) - 1) + "┐"]
    frame += [f"│ {pad(line, inner)} │" for line in lines]
    frame.append("└" + "─" * (size - 2) + "┘")
    if colored():
        frame = [f"\033[{STYLES['title']}m{line}\033[0m" for line in frame]
    return "\n".join(frame)


def _result(symbol, style, text, stream):
    print(f"{paint(symbol, style, stream)} {text}", file=stream)


def done(text):
    _result("✓", "green", text, sys.stdout)


def warn(text):
    _result("!", "yellow", text, sys.stderr)


def fail(text):
    _result("✗", "red", text, sys.stderr)


def next_step(command, why=""):
    """The one command to run next, on its own line at the end of the output."""
    print("\n" + paint(word("next") + "  ", "bold") + paint(command, "title") + (paint(f"  {why}", "dim") if why else ""))
