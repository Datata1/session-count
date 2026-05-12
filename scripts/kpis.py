"""Compute KPIs from a parsed transcript event stream."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from parser import AssistantTurn, Event, ToolResultEvent, UserMessage
from pricing import cost_for_usage

USER_CORRECTION_RE = re.compile(
    r"^\s*(no\b|nope\b|stop\b|wrong\b|don'?t\b|that'?s not\b|undo\b|revert\b)",
    re.IGNORECASE,
)


@dataclass
class TokenBucket:
    input: int = 0
    output: int = 0
    cache_write: int = 0
    cache_read: int = 0
    cost_usd: float = 0.0


@dataclass
class ToolStat:
    name: str
    calls: int = 0
    errors: int = 0

    @property
    def error_rate(self) -> float:
        return self.errors / self.calls if self.calls else 0.0


@dataclass
class ModelStat:
    name: str
    turns: int = 0
    tokens: TokenBucket = field(default_factory=TokenBucket)


@dataclass
class KpiBundle:
    session_id: str = ""
    cwd: str = ""
    git_branch: str = ""
    ai_title: str = ""
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration: timedelta | None = None

    user_turns: int = 0
    assistant_turns: int = 0

    tokens: TokenBucket = field(default_factory=TokenBucket)
    cache_hit_ratio: float = 0.0
    avg_output_tokens_per_assistant_turn: float = 0.0

    tools: dict[str, ToolStat] = field(default_factory=dict)
    total_tool_calls: int = 0
    total_tool_errors: int = 0

    subagent_invocations: int = 0
    subagent_tokens: TokenBucket = field(default_factory=TokenBucket)
    subagent_turns: int = 0

    models: dict[str, ModelStat] = field(default_factory=dict)
    stop_reasons: Counter = field(default_factory=Counter)

    user_correction_turns: int = 0
    rework_files: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["started_at"] = self.started_at.isoformat() if self.started_at else None
        d["ended_at"] = self.ended_at.isoformat() if self.ended_at else None
        d["duration_seconds"] = int(self.duration.total_seconds()) if self.duration else None
        d.pop("duration", None)
        d["stop_reasons"] = dict(self.stop_reasons)
        d["tools"] = {
            n: {"name": s.name, "calls": s.calls, "errors": s.errors, "error_rate": s.error_rate}
            for n, s in self.tools.items()
        }
        d["models"] = {
            n: {"name": m.name, "turns": m.turns, "tokens": asdict(m.tokens)}
            for n, m in self.models.items()
        }
        return d


def _add_usage(bucket: TokenBucket, turn: AssistantTurn) -> None:
    u = turn.usage
    bucket.input += u.input_tokens
    bucket.output += u.output_tokens
    bucket.cache_write += u.cache_creation_input_tokens
    bucket.cache_read += u.cache_read_input_tokens
    bucket.cost_usd += cost_for_usage(
        model=turn.model,
        input_tokens=u.input_tokens,
        output_tokens=u.output_tokens,
        cache_creation_input_tokens=u.cache_creation_input_tokens,
        cache_read_input_tokens=u.cache_read_input_tokens,
    )


REWORK_TOOL_NAMES = {"Edit", "Write", "NotebookEdit", "MultiEdit"}


def compute_kpis(events: list[Event], meta) -> KpiBundle:
    kpis = KpiBundle(
        session_id=meta.session_id or "",
        cwd=meta.cwd or "",
        git_branch=meta.git_branch or "",
        ai_title=meta.ai_title or "",
        started_at=meta.first_ts,
        ended_at=meta.last_ts,
    )
    if meta.first_ts and meta.last_ts:
        kpis.duration = meta.last_ts - meta.first_ts

    file_edit_counter: Counter = Counter()

    for ev in events:
        if isinstance(ev, AssistantTurn):
            kpis.assistant_turns += 1
            target = kpis.subagent_tokens if ev.is_sidechain else kpis.tokens
            _add_usage(target, ev)
            if ev.is_sidechain:
                kpis.subagent_turns += 1

            model_key = ev.model or "unknown"
            ms = kpis.models.get(model_key) or ModelStat(name=model_key)
            ms.turns += 1
            _add_usage(ms.tokens, ev)
            kpis.models[model_key] = ms

            if ev.stop_reason:
                kpis.stop_reasons[ev.stop_reason] += 1

            for tu in ev.tool_uses:
                stat = kpis.tools.get(tu.name) or ToolStat(name=tu.name)
                stat.calls += 1
                kpis.tools[tu.name] = stat
                kpis.total_tool_calls += 1
                if tu.name in REWORK_TOOL_NAMES:
                    fp = tu.input.get("file_path") or tu.input.get("notebook_path") or ""
                    if fp:
                        file_edit_counter[fp] += 1
                if tu.name == "Agent" or tu.name == "Task":
                    kpis.subagent_invocations += 1

        elif isinstance(ev, ToolResultEvent):
            if ev.is_error:
                kpis.total_tool_errors += 1

        elif isinstance(ev, UserMessage):
            kpis.user_turns += 1
            if ev.text and USER_CORRECTION_RE.search(ev.text):
                kpis.user_correction_turns += 1

    _attribute_tool_errors(events, kpis)

    cw = kpis.tokens.cache_read + kpis.tokens.cache_write + kpis.tokens.input
    kpis.cache_hit_ratio = kpis.tokens.cache_read / cw if cw else 0.0

    if kpis.assistant_turns:
        kpis.avg_output_tokens_per_assistant_turn = kpis.tokens.output / kpis.assistant_turns

    kpis.rework_files = {f: c for f, c in file_edit_counter.items() if c >= 3}
    return kpis


def _attribute_tool_errors(events: list[Event], kpis: KpiBundle) -> None:
    """Map tool_result events back to the tool_use they answered, then tally per-tool errors."""
    tool_use_index: dict[str, str] = {}
    for ev in events:
        if isinstance(ev, AssistantTurn):
            for tu in ev.tool_uses:
                tool_use_index[tu.id] = tu.name
    for ev in events:
        if isinstance(ev, ToolResultEvent) and ev.is_error:
            tool_name = tool_use_index.get(ev.tool_use_id)
            if tool_name and tool_name in kpis.tools:
                kpis.tools[tool_name].errors += 1
