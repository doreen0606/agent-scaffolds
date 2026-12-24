"""Collects validation errors; every rule in this repo is an error, so CI cannot pass with one."""
from __future__ import annotations


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def error(self, where: str, message: str) -> None:
        self.errors.append(f"[{where}] {message}")
