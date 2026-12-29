"""Interface language: tr() returns a message in the chosen language.

Messages are written in the source language in the code. Each other language is one file,
locales/<language>.json, that maps every source message to its translation:

    {"{0:post|posts} saved": "已儲存 {0} 則貼文"}

`{0:post|posts}` writes the number followed by the singular or plural word.
"""
import json
import string
from collections.abc import Mapping
from pathlib import Path

from .words import set_translator

LOCALES = Path(__file__).resolve().parents[1] / "locales"
_messages = {}


class _Plural(string.Formatter):
    def format_field(self, value, spec):
        if "|" in spec:
            one, many = spec.split("|")
            return f"{value} {one if value == 1 else many}"
        return super().format_field(value, spec)


def available(folder=LOCALES):
    return sorted(path.stem for path in folder.glob("*.json"))


def set_language(language, folder=LOCALES):
    """Call this before building the argument parser, because help and parser errors are messages too."""
    global _messages
    path = folder / f"{language}.json"
    _messages = json.loads(path.read_text(encoding="utf-8")) if language in available(folder) else {}
    set_translator(tr)


def tr(message, /, *args, **values):
    """Text without a translation, such as a title a user typed, comes back unchanged."""
    text = _messages.get(message, message)
    return _Plural().vformat(text, args, values) if args or values else text


class Labels(Mapping):
    """A module-level table of messages, translated on each read instead of once at import."""

    def __init__(self, values):
        self.source = dict(values)

    def __getitem__(self, key):
        return tr(self.source[key])

    def __iter__(self):
        return iter(self.source)

    def __len__(self):
        return len(self.source)
