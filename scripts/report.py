"""Render a KpiBundle as Markdown."""

from __future__ import annotations

from datetime import timedelta

from kpis import KpiBundle, TokenBucket
from pricing import prices_for


def _fmt_int(n: int | float) -> str:
    return f"{int(n):,}"


def _fmt_usd(x: float) -> str:
    if x >= 1:
        return f"${x:,.2f}"
    if x >= 0.01:
        return f"${x:.3f}"
    return f"${x:.4f}"


def _fmt_pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _fmt_duration(td: timedelta | None) -> str:
    if td is None:
        return "n/a"
    total = int(td.total_seconds())
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h{m:02d}m{s:02d}s"
    if m:
        return f"{m}m{s:02d}s"
    return f"{s}s"


def _bucket_costs(b: TokenBucket, model: str) -> dict[str, float]:
    p = prices_for(model)
    return {
        "input": b.input * p.input / 1_000_000,
        "output": b.output * p.output / 1_000_000,
        "cache_write": b.cache_write * p.cache_write / 1_000_000,
        "cache_read": b.cache_read * p.cache_read / 1_000_000,
    }


def render(
    k: KpiBundle,
    *,
    experiment: str | None = None,
    arm: str | None = None,
    task: str | None = None,
    judge_score: int | None = None,
    judge_narrative: str | None = None,
) -> str:
    lines: list[str] = []
    title = k.ai_title or k.session_id or "(unknown)"
    lines.append(f"# Session Summary — {title}")
    lines.append("")

    sub_bits = [f"`{k.session_id}`"]
    if experiment:
        sub_bits.append(f"Experiment: **{experiment}**")
    if arm:
        sub_bits.append(f"Arm: **{arm}**")
    if task:
        sub_bits.append(f"Task: **{task}**")
    if k.git_branch:
        sub_bits.append(f"Branch: `{k.git_branch}`")
    lines.append(" · ".join(sub_bits))
    lines.append("")

    started = k.started_at.isoformat(timespec="seconds") if k.started_at else "n/a"
    lines.append(
        f"*Started: {started} · Duration: {_fmt_duration(k.duration)} · "
        f"Total cost: **{_fmt_usd(k.tokens.cost_usd + k.subagent_tokens.cost_usd)}***"
    )
    lines.append("")

    lines.append("## Headline")
    lines.append(
        f"- Turns: **{k.user_turns} user** / {k.assistant_turns} assistant"
    )
    lines.append(
        f"- Tools called: **{k.total_tool_calls}** "
        f"({k.total_tool_calls / k.user_turns:.1f} per user turn)"
        if k.user_turns
        else f"- Tools called: **{k.total_tool_calls}**"
    )
    lines.append(f"- Tool errors: {k.total_tool_errors}")
    if judge_score is not None:
        lines.append(f"- LLM-judged goal achievement: **{judge_score}/5**")
    if k.user_correction_turns:
        lines.append(
            f"- User-correction turns: {k.user_correction_turns} (turns starting with 'no', 'stop', etc.)"
        )
    lines.append("")

    lines.append("## Token usage (main session)")
    lines.append("")
    main_model = next(iter(k.models), "claude-sonnet-4-5")
    costs = _bucket_costs(k.tokens, main_model)
    lines.append("| Bucket | Tokens | Cost |")
    lines.append("| --- | ---: | ---: |")
    lines.append(f"| Input | {_fmt_int(k.tokens.input)} | {_fmt_usd(costs['input'])} |")
    lines.append(f"| Output | {_fmt_int(k.tokens.output)} | {_fmt_usd(costs['output'])} |")
    lines.append(f"| Cache write | {_fmt_int(k.tokens.cache_write)} | {_fmt_usd(costs['cache_write'])} |")
    lines.append(f"| Cache read | {_fmt_int(k.tokens.cache_read)} | {_fmt_usd(costs['cache_read'])} |")
    lines.append(f"| **Total** | — | **{_fmt_usd(k.tokens.cost_usd)}** |")
    lines.append("")
    lines.append(f"Cache hit ratio: **{_fmt_pct(k.cache_hit_ratio)}**")
    if k.assistant_turns:
        lines.append(
            f"· Avg output tokens / assistant turn: {_fmt_int(k.avg_output_tokens_per_assistant_turn)}"
        )
    lines.append("")

    if k.tools:
        lines.append("## Tool usage")
        lines.append("")
        lines.append("| Tool | Calls | Errors | Error rate |")
        lines.append("| --- | ---: | ---: | ---: |")
        for name, s in sorted(k.tools.items(), key=lambda kv: -kv[1].calls):
            lines.append(f"| {name} | {s.calls} | {s.errors} | {_fmt_pct(s.error_rate)} |")
        lines.append("")

    if k.subagent_invocations or k.subagent_turns:
        lines.append("## Subagents")
        lines.append("")
        lines.append(
            f"- Invocations (via Agent/Task tool): **{k.subagent_invocations}**"
        )
        lines.append(
            f"- Sidechain assistant turns: {k.subagent_turns} · "
            f"tokens out: {_fmt_int(k.subagent_tokens.output)} · "
            f"cost: {_fmt_usd(k.subagent_tokens.cost_usd)}"
        )
        lines.append("")

    if k.models:
        lines.append("## Model mix")
        lines.append("")
        lines.append("| Model | Turns | Output tokens | Cost |")
        lines.append("| --- | ---: | ---: | ---: |")
        for name, m in sorted(k.models.items(), key=lambda kv: -kv[1].turns):
            lines.append(
                f"| `{name}` | {m.turns} | {_fmt_int(m.tokens.output)} | {_fmt_usd(m.tokens.cost_usd)} |"
            )
        lines.append("")

    if k.stop_reasons:
        lines.append("## Stop reasons")
        lines.append("")
        for reason, count in k.stop_reasons.most_common():
            lines.append(f"- `{reason}`: {count}")
        lines.append("")

    if k.rework_files:
        lines.append("## Rework signals (files edited ≥3 times)")
        lines.append("")
        for f, c in sorted(k.rework_files.items(), key=lambda kv: -kv[1]):
            lines.append(f"- `{f}` — {c} edits")
        lines.append("")

    if judge_narrative:
        lines.append("## Narrative (LLM-judged)")
        lines.append("")
        lines.append(judge_narrative.strip())
        lines.append("")

    lines.append("---")
    lines.append("*Generated by `session-count` · cost figures are derived from `pricing.json` and may differ slightly from billed usage.*")

    return "\n".join(lines) + "\n"
