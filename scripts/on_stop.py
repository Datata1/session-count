#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Stop-hook entrypoint. Reads JSON from stdin (session_id, transcript_path, cwd),
delegates to analyze.run() to write the Markdown report + sidecar JSON.

Never fails noisily — a broken summarizer must not block the user's Stop event."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyze  # noqa: E402


def _read_stdin_payload() -> dict:
    if sys.stdin.isatty():
        return {}
    raw = sys.stdin.read().strip()
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}


def main() -> int:
    payload = _read_stdin_payload()
    transcript = payload.get("transcript_path") or payload.get("transcriptPath")
    session_id = payload.get("session_id") or payload.get("sessionId")
    cwd = payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()

    args = argparse.Namespace(
        session=session_id,
        transcript=transcript,
        cwd=cwd,
        out=None,
        sidecar=True,
        stdout=False,
        judge_score=None,
        judge_narrative=None,
        print_transcript=False,
    )
    try:
        return analyze.run(args)
    except SystemExit as e:
        # analyze.resolve_transcript() exits on missing data; downgrade to silent skip.
        sys.stderr.write(f"[session-count] skipped: {e}\n")
        return 0
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"[session-count] error: {type(e).__name__}: {e}\n")
        return 0


if __name__ == "__main__":
    sys.exit(main())
