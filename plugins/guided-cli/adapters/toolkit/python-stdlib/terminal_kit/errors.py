"""Errors a user can act on, and the entry point that never shows a traceback by default."""
import os
import sys

from .output import fail
from .style import paint
from .words import word


class UserError(Exception):
    """What happened, what to do about it, and the exact command that does it."""

    def __init__(self, problem, fix="", command=""):
        super().__init__(problem)
        self.problem, self.fix, self.command = problem, fix, command

    def show(self):
        fail(self.problem)
        if self.fix:
            print(f"  {self.fix}", file=sys.stderr)
        if self.command:
            print("  → " + paint(self.command, "title", sys.stderr), file=sys.stderr)


def run(main, debug_variable="CLI_DEBUG", interrupted=""):
    """Run main() and exit with its code. `interrupted` says how to continue after Ctrl-C."""
    from .prompts import enable_line_editing
    enable_line_editing()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # an ASCII-only locale cannot encode ✓ or a box
    try:
        code = main()
        sys.stdout.flush()
    except UserError as error:
        error.show()
        code = 1
    except KeyboardInterrupt:
        print("", file=sys.stderr)
        fail(" ".join(filter(None, (word("interrupted"), interrupted))))
        code = 130
    except EOFError:
        print("", file=sys.stderr)
        fail(word("input_closed"))
        code = 1
    except BrokenPipeError:  # the reader, such as `| head`, closed early
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    except Exception as error:
        if os.environ.get(debug_variable):
            raise
        fail(word("unexpected", error=f"{type(error).__name__}: {error}"))
        print("  " + word("show_trace", variable=debug_variable), file=sys.stderr)
        code = 1
    sys.exit(code or 0)
