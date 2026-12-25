"""terminal_kit: width, color, boxes, prompts, menus, progress, help and errors."""
from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_path  # noqa: E402
import terminal_kit as kit  # noqa: E402
from terminal_kit import prompts, style  # noqa: E402
from terminal_kit.live import Live  # noqa: E402

KIT = kit_path.PLUGIN / "adapters/toolkit/python-stdlib"
UP, DOWN, ENTER = b"\x1b[A", b"\x1b[B", b"\r"


class Terminal(io.StringIO):
    def isatty(self):
        return True


def on_terminal(**env):
    clean = {k: v for k, v in os.environ.items() if k != "NO_COLOR"}
    return patch.dict(os.environ, {**clean, "TERM": "xterm", **env}, clear=True)


class Style(unittest.TestCase):
    def test_width_counts_columns(self):
        self.assertEqual([kit.width(t) for t in ("abc", "終端機", "e\u0301", "a中")], [3, 6, 1, 3])

    def test_clip_and_pad_give_exact_columns(self):
        self.assertEqual(kit.clip("終端機介面", 7), "終端機…")
        self.assertLessEqual(kit.width(kit.clip("終端機介面", 6)), 6)
        self.assertEqual(kit.width(kit.pad("終端", 10)), 10)
        self.assertEqual(kit.clip("short", 5), "short")

    def test_wrap_never_exceeds_the_size_and_loses_no_text(self):
        for text in ("這是一段很長的中文說明文字" * 3, "read ~/notes/a.md and 中文 mixed text " * 3, "x" * 50):
            for size in (2, 9, 20):
                lines = kit.wrap(text, size)
                self.assertLessEqual(max(map(kit.width, lines)), size)
                self.assertEqual("".join(lines).replace(" ", ""), text.replace(" ", ""))

    def test_wrap_keeps_words_whole(self):
        self.assertEqual(kit.wrap("run shelf-sync now", 12), ["run", "shelf-sync", "now"])

    def test_color_needs_a_full_terminal_without_no_color(self):
        for stream, env, expected in ((Terminal(), {}, True), (io.StringIO(), {}, False),
                                      (Terminal(), {"NO_COLOR": "1"}, False), (Terminal(), {"TERM": "dumb"}, False)):
            with self.subTest(env=env), on_terminal(**env):
                self.assertEqual(style.colored(stream), expected)

    def test_prompt_escapes_are_hidden_from_readline(self):
        with on_terminal(), patch.object(sys, "stdout", Terminal()):
            self.assertEqual(style.prompt_paint("x", "cyan"), "\001\033[36m\002x\001\033[0m\002")

    def test_terminal_that_reports_no_size_gets_a_usual_one(self):
        with patch.object(style.shutil, "get_terminal_size", return_value=os.terminal_size((0, 0))):
            self.assertEqual((style.terminal_columns(), style.terminal_lines()), (80, 24))

    def test_short_path_replaces_only_the_home_folder(self):
        home = str(Path.home())
        self.assertEqual(kit.short_path(home + "/notes"), "~/notes")
        self.assertEqual(kit.short_path(home + "-old/notes"), home + "-old/notes")


class Output(unittest.TestCase):
    def test_every_box_row_has_the_same_width(self):
        text = kit.box("狀態", [("貼文", "很長的中文標題" * 8), ("Folder", "~/notes"), "free text"], 60)
        self.assertEqual({kit.width(line) for line in text.splitlines()}, {60})

    def test_problems_go_to_stderr_and_results_to_stdout(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            kit.done("saved")
            kit.next_step("shelf review", "3 wait")
            kit.warn("careful")
            kit.fail("broken")
        self.assertIn("saved", out.getvalue())
        self.assertIn("shelf review", out.getvalue())
        self.assertEqual(err.getvalue().splitlines(), ["! careful", "✗ broken"])


class Menu(unittest.TestCase):
    OPTIONS = [("a", "Alpha"), ("b", "Beta"), ("c", "Gamma")]

    def choose(self, *chunks, options=None, **kwargs):
        feed, screen = iter(chunks), []
        value = prompts.choose("Pick", options or self.OPTIONS, lambda: next(feed), screen.append, **kwargs)
        return value, "".join(screen)

    def test_arrows_wrap_around_and_start_at_the_default(self):
        self.assertEqual(self.choose(DOWN, ENTER, default="b")[0], "c")
        self.assertEqual(self.choose(UP, ENTER)[0], "c")
        self.assertEqual(self.choose(b"\x1bOB" + b"j" + b"k" + ENTER)[0], "b")

    def test_going_back_returns_none(self):
        for key in (b"q", b"\x1b", b"\x04", b""):
            self.assertIsNone(self.choose(key)[0])

    def test_long_list_scrolls_and_long_labels_stay_on_one_row(self):
        options = [(n, f"{n} 很長的標題" * 30) for n in range(50)]
        with patch.dict(os.environ, {"COLUMNS": "40", "LINES": "10"}):
            value, screen = self.choose(DOWN * 20, ENTER, options=options)
        self.assertEqual(value, 20)
        self.assertLess(max(kit.width(style_free(row)) for row in screen.split("\n")), 40)
        self.assertIn("(21/50)", screen)

    def test_typed_menu_without_cursor_control(self):
        with patch("builtins.input", side_effect=["9", "x", "2"]), redirect_stdout(io.StringIO()):
            self.assertEqual(prompts.choose_by_number("Pick", self.OPTIONS), "b")
        with patch("builtins.input", return_value=""), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(prompts.choose_by_number("Pick", self.OPTIONS, "c"), "c")
        self.assertIn("Press Enter to use: Gamma", out.getvalue())

    @unittest.skipUnless(prompts.termios, "needs a Unix terminal")
    def test_terminal_mode_is_restored_after_ctrl_c(self):
        import pty
        import termios
        main, child = pty.openpty()
        self.addCleanup(os.close, main)
        self.addCleanup(os.close, child)
        before = termios.tcgetattr(child)
        stdin = Terminal()
        stdin.fileno = lambda: child
        with on_terminal(), patch.object(sys, "stdin", stdin), patch.object(sys, "stdout", Terminal()), \
                patch.object(prompts.os, "read", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                kit.select("Pick", self.OPTIONS)
        after = termios.tcgetattr(child)
        for state in (before, after):
            state[3] &= ~getattr(termios, "PENDIN", 0)  # macOS sets it by itself
        self.assertEqual(after, before)


def style_free(text):
    import re
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)


class Questions(unittest.TestCase):
    def test_without_a_terminal_the_flag_is_named(self):
        with patch.object(sys, "stdin", io.StringIO("y\n")):
            for question in (lambda: kit.ask("Folder", flag="--folder"), lambda: kit.confirm("Go?", flag="--folder"),
                             lambda: kit.select("Pick", [("a", "A")], flag="--folder")):
                with self.assertRaises(kit.NeedsAnswer) as caught:
                    question()
                self.assertIn("--folder", caught.exception.fix)

    def test_enter_is_explained_and_returns_the_default(self):
        with patch.object(sys, "stdin", Terminal()), patch("builtins.input", return_value=" "), \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(kit.ask("Folder", default="~/notes"), "~/notes")
            self.assertIsNone(kit.ask("Tag", when_empty="skip"))
        self.assertIn("Press Enter to use: ~/notes", out.getvalue())
        self.assertIn("Press Enter to skip", out.getvalue())

    def test_confirm_defaults_to_no(self):
        with patch.object(sys, "stdin", Terminal()):
            for answer, expected in (("", False), ("n", False), ("Y", True), ("yes", True)):
                with patch("builtins.input", return_value=answer):
                    self.assertEqual(kit.confirm("Go?"), expected)


class Progress(unittest.TestCase):
    def test_piped_progress_is_one_plain_line_per_task(self):
        stream = io.StringIO()
        live = Live(stream)
        with live.task("write"):
            live.print("half")
        self.assertEqual(stream.getvalue(), "→ write\nhalf\n")

    def test_parallel_tasks_clear_exactly_the_rows_they_drew(self):
        stream = Terminal()
        with on_terminal(NO_COLOR="1"):
            live = Live(stream)

            def work(number):
                with live.task(f"task {number}"):
                    time.sleep(0.15)
                live.print(f"done {number}")
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(work, range(8)))
        self.assertEqual(sorted(line for line in screen(stream.getvalue()) if line), [f"done {n}" for n in range(8)])


def screen(text):
    """Replay the few cursor codes Live uses and return the rows left on the screen."""
    rows = [""]
    for part in text.replace("\r", "").split("\033["):
        head = part
        if part and part[0].isdigit() and "A" in part[:4]:
            count, head = part.split("A", 1)
            del rows[len(rows) - int(count) - 1:]
            rows.append("")
        elif part.startswith("J"):
            head = part[1:]
        pieces = head.split("\n")
        rows[-1] += pieces[0]
        rows += pieces[1:]
    return rows


class Programs(unittest.TestCase):
    """The parser and run(), in a real process."""

    PROGRAM = textwrap.dedent('''
        import sys
        from terminal_kit import Parser, UserError, ask, run
        def main():
            parser = Parser(prog="shelf", description="Reading list", examples=["shelf add URL"])
            parser.add_argument("--limit", type=int, metavar="N", help="at most %(metavar)s items, 100%% safe")
            sub = parser.add_subparsers(dest="command", metavar="COMMAND")
            for name in ("add", "boom", "stop", "end", "many", "ok"):
                sub.add_parser(name, help=f"{name} 說明")
            command = parser.parse_args().command
            if command == "add":
                raise UserError("no file", "Export it", "shelf export")
            if command == "boom":
                1 / 0
            if command == "stop":
                raise KeyboardInterrupt
            if command == "end":
                input()
            if command == "many":
                print("line\\n" * 100000)
        run(main, "SHELF_DEBUG", "Run shelf sync to continue.")
        ''')

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.script = Path(folder.name) / "shelf.py"
        cls.script.write_text(cls.PROGRAM, encoding="utf-8")

    def run_program(self, *args, **env):
        return subprocess.run([sys.executable, str(self.script), *args], stdin=subprocess.DEVNULL, text=True,
                              capture_output=True, encoding="utf-8", timeout=30,
                              env={**os.environ, "PYTHONPATH": str(KIT), "PYTHONIOENCODING": "utf-8", **env})

    def test_help_lists_options_commands_and_examples(self):
        out = self.run_program("-h").stdout
        for text in ("Reading list", "at most N items, 100% safe", "add 說明", "shelf add URL", "Show this help"):
            self.assertIn(text, out)
        self.assertNotIn("\033", out)

    def test_wrong_argument_names_the_help(self):
        result = self.run_program("--bad")
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("shelf -h", result.stderr)

    def test_user_error_shows_problem_fix_and_command(self):
        result = self.run_program("add")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.splitlines(), ["✗ no file", "  Export it", "  → shelf export"])

    def test_no_traceback_unless_asked(self):
        for command, code, text in (("boom", 1, "ZeroDivisionError"), ("stop", 130, "shelf sync"), ("end", 1, "Input ended")):
            with self.subTest(command=command):
                result = self.run_program(command)
                self.assertEqual(result.returncode, code)
                self.assertIn(text, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        self.assertIn("Traceback", self.run_program("boom", SHELF_DEBUG="1").stderr)

    def test_ascii_locale_does_not_crash(self):
        result = self.run_program("add", PYTHONIOENCODING="ascii")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no file", result.stderr)

    @unittest.skipIf(os.name == "nt", "needs a shell with head")
    def test_reader_that_closes_early_is_not_an_error(self):
        result = subprocess.run(f'"{sys.executable}" "{self.script}" many | head -1', shell=True, text=True,
                                capture_output=True, timeout=30, env={**os.environ, "PYTHONPATH": str(KIT)})
        self.assertEqual(result.stderr, "")

    def test_success_exits_zero(self):
        self.assertEqual(self.run_program("ok").returncode, 0)


if __name__ == "__main__":
    unittest.main()
