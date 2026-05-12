#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Generate a Markdown KPI report for a Claude Code session.

Usage:
  uv run --script scripts/analyze.py current              # latest session in $PWD
  uv run --script scripts/analyze.py <session-id>         # specific session in $PWD
  uv run --script scripts/analyze.py --transcript <path>  # explicit JSONL path
  uv run --script scripts/analyze.py --cwd <dir> current  # latest session for a different cwd
  uv run --script scripts/analyze.py --out reports/foo.md current
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kpis import compute_kpis
from parser import (
    discover_subagent_transcripts,
    find_latest_transcript,
    find_transcript,
    parse_transcript,
)
from report import render


def _load_manifest(cwd: Path) -> dict:
    p = cwd / ".session-count.json"
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def resolve_transcript(args: argparse.Namespace) -> Path:
    if args.transcript:
        p = Path(args.transcript).expanduser().resolve()
        if not p.is_file():
            sys.exit(f"transcript not found: {p}")
        return p

    cwd = Path(args.cwd).expanduser().resolve()
    target = args.session

    if target in (None, "", "current"):
        latest = find_latest_transcript(str(cwd))
        if latest is None:
            sys.exit(f"no session transcripts found for cwd: {cwd}")
        return latest

    found = find_transcript(target, str(cwd))
    if found is None:
        sys.exit(f"session {target!r} not found under {cwd}")
    return found


def write_sidecar(transcript_path: Path, kpi_dict: dict, manifest: dict) -> Path:
    sidecar = transcript_path.with_suffix(".session-count.json")
    body = {
        "experiment": manifest.get("experiment"),
        "arm": manifest.get("arm"),
        "task": manifest.get("task"),
        "judge_score": manifest.get("judge_score"),
        "judge_narrative": manifest.get("judge_narrative"),
        "kpis": kpi_dict,
    }
    sidecar.write_text(json.dumps(body, indent=2, default=str), encoding="utf-8")
    return sidecar


def run(args: argparse.Namespace) -> int:
    transcript = resolve_transcript(args)
    if getattr(args, "print_transcript", False):
        print(str(transcript))
        return 0
    cwd = Path(args.cwd).expanduser().resolve()
    manifest = _load_manifest(cwd)

    events, meta = parse_transcript(transcript)
    for sub in discover_subagent_transcripts(transcript):
        sub_events, _ = parse_transcript(sub)
        for ev in sub_events:
            ev.is_sidechain = True
        events.extend(sub_events)
    kpis = compute_kpis(events, meta)
    md = render(
        kpis,
        experiment=manifest.get("experiment"),
        arm=manifest.get("arm"),
        task=manifest.get("task"),
        judge_score=args.judge_score,
        judge_narrative=args.judge_narrative,
    )

    if args.out:
        out_path = Path(args.out).expanduser().resolve()
    else:
        out_dir = cwd / "reports"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{transcript.stem}.md"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8")

    if args.sidecar:
        sidecar_body_extra = {}
        if args.judge_score is not None:
            sidecar_body_extra["judge_score"] = args.judge_score
        if args.judge_narrative:
            sidecar_body_extra["judge_narrative"] = args.judge_narrative
        write_sidecar(transcript, kpis.to_dict(), {**manifest, **sidecar_body_extra})

    if args.stdout:
        sys.stdout.write(md)
    else:
        print(str(out_path))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate a session KPI report.")
    ap.add_argument("session", nargs="?", help="Session id, or 'current' for the latest session in cwd.")
    ap.add_argument("--transcript", help="Explicit path to a JSONL transcript (overrides session).")
    ap.add_argument("--cwd", default=os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd(),
                    help="Project cwd (default: $CLAUDE_PROJECT_DIR or current directory).")
    ap.add_argument("--out", help="Output .md path (default: <cwd>/reports/<session-id>.md).")
    ap.add_argument("--sidecar", action="store_true",
                    help="Also write a machine-readable <session-id>.session-count.json next to the transcript.")
    ap.add_argument("--stdout", action="store_true", help="Print Markdown to stdout instead of the file path.")
    ap.add_argument("--judge-score", type=int, default=None, help="Optional 0-5 goal-achievement score from session-analyst subagent.")
    ap.add_argument("--judge-narrative", default=None, help="Optional narrative summary from session-analyst subagent.")
    ap.add_argument("--print-transcript", action="store_true", help="Resolve the transcript path and print it; do not analyse.")
    args = ap.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
