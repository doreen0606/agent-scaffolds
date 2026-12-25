"""An ArgumentParser whose help has aligned columns and examples, and whose errors name the help to read."""
import argparse
import re
import sys

from .output import fail
from .style import pad, paint, terminal_columns, width, wrap
from .words import word

MAX_COLUMNS = 88
LABEL_COLUMNS = 28
ESCAPES = re.compile(r"\033\[[0-9;]*m")


class Parser(argparse.ArgumentParser):
    """Use it like ArgumentParser; `examples` lists runnable commands. Subcommands use this class too."""

    def __init__(self, *args, examples=(), **options):
        options["add_help"] = False
        super().__init__(*args, **options)
        self.examples = tuple(examples)
        self.add_argument("-h", "--help", action="help", default=argparse.SUPPRESS, help=word("show_help"))

    def format_help(self):
        usage = ESCAPES.sub("", self.format_usage())  # Python 3.14 colors it
        usage = re.sub(r"\s+", " ", usage).partition(":")[2].strip()
        lines = [paint(self.prog, "title") + (f"  {self.description}" if self.description else ""), "",
                 paint(word("usage"), "bold")]
        lines += ["  " + part for part in wrap(usage, self._columns() - 2)]
        groups = [a for a in self._actions if isinstance(a, argparse._SubParsersAction)]
        shown = [a for a in self._actions if a not in groups and a.help != argparse.SUPPRESS]
        for title, rows in (
                ("arguments", [(self._label(a), self._about(a)) for a in shown if not a.option_strings]),
                ("options", [(self._label(a), self._about(a)) for a in shown if a.option_strings]),
                ("commands", [(c.dest, c.help or "") for group in groups for c in group._choices_actions])):
            if rows:
                lines += ["", paint(word(title), "bold")] + self._table(rows)
        if self.examples:
            lines += ["", paint(word("examples"), "bold")] + ["  " + paint(e, "cyan") for e in self.examples]
        return "\n".join(lines) + "\n"

    def error(self, message):
        fail(message)
        print("  " + word("help_with", command=f"{self.prog} -h"), file=sys.stderr)
        self.exit(2)

    def _columns(self):
        return max(40, min(MAX_COLUMNS, terminal_columns()))

    def _label(self, action):
        value = action.metavar or ("{" + ",".join(map(str, action.choices)) + "}" if action.choices else action.dest)
        if not action.option_strings:
            return str(value)
        value = f" {value if action.metavar or action.choices else value.upper()}" if action.nargs != 0 else ""
        return ", ".join(action.option_strings) + value

    def _about(self, action):
        text = action.help or ""
        return text % dict(vars(action), prog=self.prog) if "%" in text else text

    def _table(self, rows):
        """Two columns; a label too wide for its column puts the text on the next line."""
        size = min(LABEL_COLUMNS, max(width(label) for label, _ in rows)) + 2
        indent, lines = " " * (size + 2), []
        for label, text in rows:
            parts = wrap(text, self._columns() - len(indent))
            if width(label) + 2 > size:
                lines.append("  " + paint(label, "cyan"))
                lines += [indent + part for part in parts if part]
            else:
                lines.append(("  " + paint(pad(label, size), "cyan") + parts[0]).rstrip())
                lines += [indent + part for part in parts[1:]]
        return lines
