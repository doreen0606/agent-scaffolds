"""One-shot model calls for the eval runners, via the claude CLI or the Messages API.

- backend "cli": `claude -p` with skills, tools and settings stripped, so it works with a
  logged-in Claude Code and needs no API key. Good for local runs.
- backend "api": a direct Messages API call. Needs ANTHROPIC_API_KEY. Good for CI.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.request

API_BASE = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
API_VERSION = "2023-06-01"
# Retry only on statuses that mean "try again later"; 4xx client errors will not improve.
RETRYABLE_STATUS = {429, 500, 502, 503, 529}
MAX_ATTEMPTS = 4                 # 1s, 2s, 4s backoff covers typical rate-limit windows
REQUEST_TIMEOUT_SECONDS = 120    # grading prompts can be long; judge replies are short
CLI_TIMEOUT_SECONDS = 300


class ModelError(RuntimeError):
    pass


def complete(prompt: str, *, backend: str, model: str, max_tokens: int = 1024) -> str:
    if backend == "api":
        return _complete_api(prompt, model=model, max_tokens=max_tokens)
    if backend == "cli":
        return _complete_cli(prompt, model=model)
    raise ModelError(f"unknown backend '{backend}' (use 'cli' or 'api')")


def _complete_cli(prompt: str, *, model: str) -> str:
    command = [
        "claude", "-p", "--output-format", "text", "--model", model,
        "--disable-slash-commands",  # the judge must not load skills itself
        "--tools", "",               # pure text completion, no tool use
        "--setting-sources", "",     # ignore user/project hooks and settings
    ]
    try:
        result = subprocess.run(
            command, input=prompt, capture_output=True, text=True, timeout=CLI_TIMEOUT_SECONDS
        )
    except FileNotFoundError as exc:
        raise ModelError("the 'claude' CLI is not on PATH; install Claude Code or use --backend api") from exc
    except subprocess.TimeoutExpired as exc:
        raise ModelError(f"claude -p timed out after {CLI_TIMEOUT_SECONDS}s") from exc
    if result.returncode != 0:
        raise ModelError(f"claude -p failed (exit {result.returncode}): {result.stderr.strip()[:500]}")
    return result.stdout.strip()


def _complete_api(prompt: str, *, model: str, max_tokens: int) -> str:
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        raise ModelError("ANTHROPIC_API_KEY is not set (required for --backend api)")
    payload = json.dumps({
        "model": model,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    request = urllib.request.Request(f"{API_BASE}/v1/messages", data=payload, headers={
        "x-api-key": key, "anthropic-version": API_VERSION, "content-type": "application/json",
    })
    for attempt in range(MAX_ATTEMPTS):
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                body = json.loads(response.read())
            return "".join(block.get("text", "") for block in body.get("content", [])).strip()
        except urllib.error.HTTPError as exc:
            if exc.code in RETRYABLE_STATUS and attempt < MAX_ATTEMPTS - 1:
                time.sleep(2 ** attempt)
                continue
            detail = exc.read().decode(errors="replace")[:500]
            raise ModelError(f"Messages API returned HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise ModelError(f"cannot reach {API_BASE}: {exc.reason}") from exc
    raise ModelError("Messages API retries exhausted")
