"""Color and text width. Nothing here prints."""
import os
import re
import shutil
import sys
import unicodedata
from pathlib import Path

STYLES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33", "cyan": "36", "title": "1;36"}


def full_terminal(stream):
    """A terminal that can move the cursor; a pipe, a file and TERM=dumb cannot."""
    return stream.isatty() and os.environ.get("TERM") != "dumb"


def colored(stream=None):
    """Decide per stream: stdout can be piped while stderr is still a terminal."""
    return full_terminal(stream or sys.stdout) and not os.environ.get("NO_COLOR")


def paint(text, style, stream=None):
    return f"\033[{STYLES[style]}m{text}\033[0m" if colored(stream) else text


def prompt_paint(text, style):
    """Color for an input() prompt. \\001 and \\002 tell readline that the codes take no columns;
    without them the cursor lands in the wrong place when a typed answer is edited."""
    return f"\001\033[{STYLES[style]}m\002{text}\001\033[0m\002" if colored() else text


def terminal_columns():
    return shutil.get_terminal_size().columns or 80  # some containers report 0


def terminal_lines():
    return shutil.get_terminal_size().lines or 24


def char_width(char):
    if unicodedata.category(char) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if unicodedata.east_asian_width(char) in "WF" else 1


def width(text):
    """Terminal columns, not characters: a CJK character takes two."""
    return sum(map(char_width, text))


def _fitting(text, size):
    used, kept = 0, ""
    for char in text:
        used += char_width(char)
        if used > size:
            break
        kept += char
    return kept


def clip(text, size):
    """Cut text to a number of columns and mark the cut."""
    return text if width(text) <= size else _fitting(text, size - 1) + "…"


def pad(text, size):
    return text + " " * max(0, size - width(text))


def wrap(text, size):
    """Wrap by columns: CJK text breaks anywhere, words and paths stay whole while they fit."""
    size = max(2, size)
    lines = []
    for line in text.replace("\t", " ").split("\n"):
        current = ""
        for token in re.findall(r"[\x21-\x7e]+ *|.", line):
            if width(current + token.rstrip()) > size and current:
                lines.append(current.rstrip())
                current = ""
                token = token.lstrip()
            while width(token.rstrip()) > size:
                cut = _fitting(token, size)
                lines.append(cut)
                token = token[len(cut):]
            current += token
        lines.append(current.rstrip())
    return lines


def short_path(path):
    """Show the home folder as ~ so that paths fit on one line."""
    text, home = str(path), str(Path.home())
    return "~" + text[len(home):] if text == home or text.startswith(home + os.sep) else text
