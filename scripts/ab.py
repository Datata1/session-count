#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Aggregate session-count sidecar JSONs into an A/B comparison Markdown report.

Discovery: globs ~/.claude/projects/**/*.session-count.json by default.
Filters by --experiment and optional --task.

Usage:
  uv run --script scripts/ab.py <experiment-name>
  uv run --script scripts/ab.py <experiment-name> --task <task-name>
  uv run --script scripts/ab.py <experiment-name> --out reports/ab.md
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _discover_sidecars(root: Path) -> list[Path]:
    return sorted(root.glob("projects/*/*.session-count.json"))


def _load(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _safe_mean(xs: list[float]) -> float:
    return statistics.fmean(xs) if xs else 0.0


def _fmt_usd(x: float) -> str:
    if x >= 1:
        return f"${x:,.2f}"
    if x >= 0.01:
        return f"${x:.3f}"
    return f"${x:.4f}"


def _fmt_int(x: float) -> str:
    return f"{x:,.0f}"


def _fmt_delta(a: float, b: float) -> str:
    if a == 0:
        return "—" if b == 0 else "n/a"
    pct = (b - a) / abs(a) * 100
    sign = "+" if pct > 0 else ""
    return f"{sign}{pct:.0f}%"


METRICS = [
    ("cost_usd",        "Avg cost ($)",                _fmt_usd),
    ("turns_user",      "Avg user turns",              _fmt_int),
    ("turns_assistant", "Avg assistant turns",         _fmt_int),
    ("duration_s",      "Avg duration (s)",            _fmt_int),
    ("tool_calls",      "Avg tool calls",              _fmt_int),
    ("tool_errors",     "Avg tool errors",             _fmt_int),
    ("cache_hit_pct",   "Cache hit ratio (%)",         lambda x: f"{x:.1f}"),
    ("output_tokens",   "Avg output tokens",           _fmt_int),
    ("subagent_inv",    "Avg subagent invocations",    _fmt_int),
    ("judge_score",     "Avg goal-achievement (0-5)",  lambda x: f"{x:.2f}"),
]


def _extract(d: dict) -> dict:
    """Normalise a sidecar record into a flat metric dict."""
    k = d.get("kpis") or {}
    tokens = k.get("tokens") or {}
    sub = k.get("subagent_tokens") or {}
    return {
        "session_id": k.get("session_id", ""),
        "experiment": d.get("experiment"),
        "arm": d.get("arm"),
        "task": d.get("task"),
        "cost_usd": float(tokens.get("cost_usd") or 0) + float(sub.get("cost_usd") or 0),
        "turns_user": int(k.get("user_turns") or 0),
        "turns_assistant": int(k.get("assistant_turns") or 0),
        "duration_s": int(k.get("duration_seconds") or 0),
        "tool_calls": int(k.get("total_tool_calls") or 0),
        "tool_errors": int(k.get("total_tool_errors") or 0),
        "cache_hit_pct": float(k.get("cache_hit_ratio") or 0) * 100,
        "output_tokens": int(tokens.get("output") or 0),
        "subagent_inv": int(k.get("subagent_invocations") or 0),
        "judge_score": float(d.get("judge_score") or 0),
    }


def aggregate(records: list[dict]) -> tuple[dict[str, list[dict]], dict[str, dict[str, float]]]:
    by_arm: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        arm = r.get("arm") or "unlabelled"
        by_arm[arm].append(r)

    means: dict[str, dict[str, float]] = {}
    for arm, rs in by_arm.items():
        means[arm] = {key: _safe_mean([r[key] for r in rs]) for key, _, _ in METRICS}
    return by_arm, means


def render_md(experiment: str, task: str | None, by_arm: dict[str, list[dict]], means: dict[str, dict[str, float]]) -> str:
    lines: list[str] = []
    total = sum(len(v) for v in by_arm.values())
    bits = [f"# A/B Report — `{experiment}`"]
    if task:
        bits.append(f"(task: `{task}`)")
    lines.append(" ".join(bits))
    lines.append("")
    lines.append(f"**{total} sessions** across **{len(by_arm)} arms**.")
    lines.append("")

    arms = sorted(by_arm.keys())
    if len(arms) == 2 and "with" in arms and "without" in arms:
        arms = ["without", "with"]  # canonical baseline-first ordering

    lines.append("## Headline (means by arm)")
    lines.append("")
    header = "| KPI | " + " | ".join(f"{a} (n={len(by_arm[a])})" for a in arms)
    if len(arms) == 2:
        header += f" | Δ ({arms[1]} vs {arms[0]})"
    header += " |"
    lines.append(header)
    lines.append("| --- |" + " ---: |" * (len(arms) + (1 if len(arms) == 2 else 0)))
    for key, label, fmt in METRICS:
        row = [f"| {label} "]
        for a in arms:
            row.append(f"| {fmt(means[a][key])} ")
        if len(arms) == 2:
            row.append(f"| {_fmt_delta(means[arms[0]][key], means[arms[1]][key])} ")
        row.append("|")
        lines.append("".join(row))
    lines.append("")

    lines.append("## Per-session detail")
    lines.append("")
    lines.append("| Arm | Session | Cost | User turns | Tool calls | Errors | Judge |")
    lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: |")
    for arm in arms:
        for r in sorted(by_arm[arm], key=lambda x: x["session_id"]):
            lines.append(
                f"| {arm} | `{r['session_id'][:12]}…` | {_fmt_usd(r['cost_usd'])} | "
                f"{r['turns_user']} | {r['tool_calls']} | {r['tool_errors']} | "
                f"{r['judge_score']:.1f} |"
            )
    lines.append("")
    lines.append("---")
    lines.append("*Generated by `session-count ab` — descriptive comparison only, no statistical inference.*")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Aggregate session-count sidecars into an A/B Markdown report.")
    ap.add_argument("experiment", help="Experiment name to filter by.")
    ap.add_argument("--task", help="Optional task filter; only sessions whose manifest matches are included.")
    ap.add_argument("--root", default=str(Path.home() / ".claude"),
                    help="Claude config root (default: ~/.claude).")
    ap.add_argument("--out", help="Output Markdown path (default: ./reports/ab-<experiment>.md).")
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root).expanduser().resolve()
    sidecars = _discover_sidecars(root)

    records: list[dict] = []
    for p in sidecars:
        d = _load(p)
        if not d:
            continue
        if d.get("experiment") != args.experiment:
            continue
        if args.task and d.get("task") != args.task:
            continue
        records.append(_extract(d))

    if not records:
        sys.stderr.write(
            f"no sessions found for experiment={args.experiment!r}"
            + (f", task={args.task!r}" if args.task else "")
            + f" under {root}/projects\n"
        )
        return 1

    by_arm, means = aggregate(records)
    md = render_md(args.experiment, args.task, by_arm, means)

    out_path = Path(args.out).expanduser().resolve() if args.out else Path.cwd() / "reports" / f"ab-{args.experiment}.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8")

    if args.stdout:
        sys.stdout.write(md)
    else:
        print(str(out_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
