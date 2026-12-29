"""Rows for work in progress, redrawn in place on a terminal and printed once elsewhere."""
import sys
import time
from contextlib import contextmanager
from threading import Lock, Thread

from .style import clip, full_terminal, paint, terminal_columns, width

SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
FRAME_SECONDS = 0.1


class Live:
    """Several workers can report at once: every write to the terminal happens under one lock."""

    def __init__(self, stream=None):
        self.fixed = stream
        self.lock = Lock()
        self.tasks = {}
        self.drawn = 0
        self.timer = None

    @property
    def stream(self):
        return self.fixed or sys.stderr  # results stay alone on stdout

    @contextmanager
    def task(self, text):
        """Show one row with its elapsed time while the block runs."""
        key = object()
        with self.lock:
            if full_terminal(self.stream):
                self.tasks[key] = (text, time.monotonic())
                if not self.timer or not self.timer.is_alive():
                    self.timer = Thread(target=self._spin, daemon=True)
                    self.timer.start()
            else:
                print(f"→ {text}", file=self.stream, flush=True)
        try:
            yield
        finally:
            with self.lock:
                self._clear()
                self.tasks.pop(key, None)
                self._draw()

    def print(self, line):
        """Print a finished line above the rows still running."""
        with self.lock:
            self._clear()
            self.stream.write(line + "\n")
            self._draw()

    def _spin(self):
        while True:
            time.sleep(FRAME_SECONDS)
            with self.lock:
                if not self.tasks:
                    self.timer = None
                    return
                self._clear()
                self._draw()

    def _draw(self):
        frame = SPINNER[int(time.monotonic() / FRAME_SECONDS) % len(SPINNER)]
        columns = terminal_columns() - 1
        for text, started in self.tasks.values():
            seconds = f"  {int(time.monotonic() - started)}s"
            self.stream.write(paint(frame, "cyan", self.stream) + " " + clip(text, columns - 2 - width(seconds))
                              + paint(seconds, "dim", self.stream) + "\n")
        self.drawn = len(self.tasks)
        self.stream.flush()

    def _clear(self):
        if self.drawn:
            self.stream.write(f"\r\033[{self.drawn}A\033[J")
            self.drawn = 0


live = Live()
