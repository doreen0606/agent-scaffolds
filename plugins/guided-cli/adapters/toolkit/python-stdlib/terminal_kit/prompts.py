"""Questions and arrow-key menus. Each says what Enter does, and none waits without a terminal."""
import os
import re
import sys

try:
    import termios
    import tty
except ImportError:  # Windows: select() asks for a number instead
    termios = tty = None

from .errors import UserError
from .style import clip, full_terminal, paint, prompt_paint, terminal_columns, terminal_lines, width
from .words import word

KEYS = re.compile(rb"\x1b[\[O][A-D]|.", re.DOTALL)
UP = (b"\x1b[A", b"\x1bOA", b"k")
DOWN = (b"\x1b[B", b"\x1bOB", b"j")
CANCEL = (b"q", b"\x1b", b"\x04")


class NeedsAnswer(UserError):
    """A question was reached in a pipe, a scheduled job or an agent run."""

    def __init__(self, question, flag=""):
        super().__init__(word("needs_answer", question=question),
                         word("answer_with", flag=flag) if flag else word("needs_terminal"))


def enable_line_editing():
    """Without readline, input() prints ^[[C when an arrow key is pressed."""
    try:
        import readline  # noqa: F401 - importing it is what turns editing on
    except ImportError:
        return False
    return True


def require_terminal(question, flag):
    if not sys.stdin.isatty():
        raise NeedsAnswer(question, flag)


def ask(question, default=None, when_empty="", flag=""):
    """Ask for one value. `default` is shown and returned on Enter; `when_empty` says what else Enter does."""
    require_terminal(question, flag)
    print(paint("? ", "cyan") + paint(question, "bold"))
    if default is not None:
        print(paint("  " + word("enter_uses", default=default), "dim"))
    elif when_empty:
        print(paint("  " + word("enter_does", action=when_empty), "dim"))
    return input(prompt_paint("  › ", "cyan")).strip() or default


def confirm(question, flag=""):
    """Ask before something costly or hard to undo. Enter means no."""
    require_terminal(question, flag)
    return input(prompt_paint("? ", "cyan") + f"{question} [y/N] ").strip().lower() in ("y", "yes")


def select(question, options, default=None, flag=""):
    """Return the chosen value from (value, label) pairs, or None when the user goes back."""
    require_terminal(question, flag)
    if not (termios and full_terminal(sys.stdout)):
        return choose_by_number(question, options, default)
    descriptor = sys.stdin.fileno()
    saved = termios.tcgetattr(descriptor)

    def write(text):
        sys.stdout.write(text)
        sys.stdout.flush()

    try:
        tty.setcbreak(descriptor)  # raw mode would also swallow Ctrl-C
        return choose(question, options, lambda: os.read(descriptor, 32), write, default)
    finally:
        termios.tcsetattr(descriptor, termios.TCSADRAIN, saved)


def choose_by_number(question, options, default=None):
    values = [value for value, _ in options]
    print("? " + question)
    for number, (_, label) in enumerate(options, 1):
        print(f"  {number}. {label}")
    if default in values:
        print("  " + word("enter_uses", default=options[values.index(default)][1]))
    while True:
        answer = input(word("type_number")).strip().lower()
        if answer == "q":
            return None
        if not answer and default in values:
            return default
        if answer.isdecimal() and 1 <= int(answer) <= len(options):
            return values[int(answer) - 1]
        print(word("not_a_choice", count=len(options)))


def choose(question, options, read, write, default=None):
    """The menu itself, with reading and writing passed in so that tests need no terminal."""
    values = [value for value, _ in options]
    at = values.index(default) if default in values else 0
    columns = terminal_columns() - 1
    height = max(3, terminal_lines() - 3)
    hint = "? " + word("menu_keys", question=question)
    drawn = top = 0

    def clear():
        if drawn:
            write(f"\x1b[{drawn}A\x1b[J")

    while True:
        top = min(max(top, at - height + 1), at)
        position = f"({at + 1}/{len(options)}) " if len(options) > height else ""
        # One row per option: a wrapped label would break the count of rows to erase.
        rows = [clip(position + hint, columns)]
        for index, (_, label) in enumerate(options[top:top + height], top):
            text = clip(label.replace("\n", " "), columns - 2)
            rows.append(paint("❯ " + text, "cyan") if index == at else "  " + text)
        clear()
        write("".join(row + "\n" for row in rows))
        drawn = len(rows)
        chunk = read()
        for key in KEYS.findall(chunk) if chunk else [CANCEL[-1]]:
            if key in UP:
                at = (at - 1) % len(options)
            elif key in DOWN:
                at = (at + 1) % len(options)
            elif key in (b"\r", b"\n"):
                clear()
                answered = clip(f"? {question}: ", columns)
                write(answered + paint(clip(options[at][1], max(1, columns - width(answered))), "cyan") + "\n")
                return values[at]
            elif key in CANCEL:
                clear()
                return None
