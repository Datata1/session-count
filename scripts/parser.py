"""Parse a Claude Code JSONL session transcript into typed events."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    service_tier: str = "standard"


@dataclass
class ToolUse:
    id: str
    name: str
    input: dict


@dataclass
class Event:
    kind: str
    uuid: str
    parent_uuid: str | None
    timestamp: datetime | None
    session_id: str
    is_sidechain: bool


@dataclass
class UserMessage(Event):
    text: str = ""


@dataclass
class AssistantTurn(Event):
    model: str = ""
    stop_reason: str | None = None
    usage: Usage = field(default_factory=Usage)
    text: str = ""
    thinking: str = ""
    tool_uses: list[ToolUse] = field(default_factory=list)


@dataclass
class ToolResultEvent(Event):
    tool_use_id: str = ""
    is_error: bool = False
    content: str = ""


@dataclass
class SystemEvent(Event):
    raw_type: str = ""
    payload: dict = field(default_factory=dict)


@dataclass
class SessionMeta:
    session_id: str | None = None
    cwd: str | None = None
    git_branch: str | None = None
    version: str | None = None
    ai_title: str | None = None
    first_ts: datetime | None = None
    last_ts: datetime | None = None
    transcript_path: str | None = None


def _parse_ts(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _flatten_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out = []
        for c in content:
            if isinstance(c, dict) and c.get("type") == "text":
                out.append(c.get("text", ""))
            elif isinstance(c, str):
                out.append(c)
        return "\n".join(out)
    return ""


def parse_transcript(path: str | Path) -> tuple[list[Event], SessionMeta]:
    path = Path(path)
    events: list[Event] = []
    meta = SessionMeta(transcript_path=str(path))

    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            for event in _record_to_events(rec, meta):
                events.append(event)
                if event.timestamp is not None:
                    if meta.first_ts is None or event.timestamp < meta.first_ts:
                        meta.first_ts = event.timestamp
                    if meta.last_ts is None or event.timestamp > meta.last_ts:
                        meta.last_ts = event.timestamp

    return events, meta


def _record_to_events(rec: dict, meta: SessionMeta) -> list[Event]:
    rec_type = rec.get("type")
    sid = rec.get("sessionId")
    if sid and meta.session_id is None:
        meta.session_id = sid
    if rec.get("cwd") and meta.cwd is None:
        meta.cwd = rec.get("cwd")
    if rec.get("gitBranch") and meta.git_branch is None:
        meta.git_branch = rec.get("gitBranch")
    if rec.get("version") and meta.version is None:
        meta.version = rec.get("version")

    if rec_type == "ai-title":
        meta.ai_title = rec.get("aiTitle")
        return []

    base = dict(
        uuid=rec.get("uuid", ""),
        parent_uuid=rec.get("parentUuid"),
        timestamp=_parse_ts(rec.get("timestamp")),
        session_id=sid or "",
        is_sidechain=bool(rec.get("isSidechain", False)),
    )

    if rec_type == "user":
        msg = rec.get("message") or {}
        content = msg.get("content")
        if isinstance(content, list) and any(
            isinstance(c, dict) and c.get("type") == "tool_result" for c in content
        ):
            results: list[Event] = []
            for c in content:
                if not isinstance(c, dict) or c.get("type") != "tool_result":
                    continue
                tr_content = c.get("content")
                if isinstance(tr_content, list):
                    tr_text = _flatten_text(tr_content)
                elif isinstance(tr_content, str):
                    tr_text = tr_content
                else:
                    tr_text = ""
                results.append(
                    ToolResultEvent(
                        kind="tool_result",
                        **base,
                        tool_use_id=c.get("tool_use_id", ""),
                        is_error=bool(c.get("is_error", False)),
                        content=tr_text,
                    )
                )
            return results
        return [UserMessage(kind="user_message", **base, text=_flatten_text(content))]

    if rec_type == "assistant":
        msg = rec.get("message") or {}
        usage_d = msg.get("usage") or {}
        usage = Usage(
            input_tokens=int(usage_d.get("input_tokens") or 0),
            output_tokens=int(usage_d.get("output_tokens") or 0),
            cache_creation_input_tokens=int(usage_d.get("cache_creation_input_tokens") or 0),
            cache_read_input_tokens=int(usage_d.get("cache_read_input_tokens") or 0),
            service_tier=str(usage_d.get("service_tier") or "standard"),
        )
        text_parts: list[str] = []
        thinking_parts: list[str] = []
        tool_uses: list[ToolUse] = []
        for c in msg.get("content", []) or []:
            if not isinstance(c, dict):
                continue
            ct = c.get("type")
            if ct == "text":
                text_parts.append(c.get("text", ""))
            elif ct == "thinking":
                thinking_parts.append(c.get("thinking", ""))
            elif ct == "tool_use":
                tool_uses.append(
                    ToolUse(
                        id=c.get("id", ""),
                        name=c.get("name", ""),
                        input=c.get("input") or {},
                    )
                )
        return [
            AssistantTurn(
                kind="assistant_turn",
                **base,
                model=msg.get("model") or "",
                stop_reason=msg.get("stop_reason"),
                usage=usage,
                text="\n".join(text_parts),
                thinking="\n".join(thinking_parts),
                tool_uses=tool_uses,
            )
        ]

    return [
        SystemEvent(
            kind="system",
            **base,
            raw_type=rec_type or "",
            payload={
                k: v
                for k, v in rec.items()
                if k not in {"type", "uuid", "parentUuid", "timestamp", "sessionId", "isSidechain"}
            },
        )
    ]


def discover_subagent_transcripts(main_transcript: str | Path) -> list[Path]:
    """Return JSONL transcripts for subagents alongside the main transcript."""
    p = Path(main_transcript)
    session_dir = p.parent / p.stem
    sub_dir = session_dir / "subagents"
    if not sub_dir.is_dir():
        return []
    return sorted(sub_dir.glob("*.jsonl"))


def encode_cwd(cwd: str) -> str:
    """Replicate Claude Code's cwd-to-folder mapping (replace '/' with '-')."""
    return cwd.replace("/", "-")


def find_transcript(session_id: str, cwd: str, claude_root: str | Path | None = None) -> Path | None:
    root = Path(claude_root) if claude_root else Path.home() / ".claude"
    proj = root / "projects" / encode_cwd(cwd)
    candidate = proj / f"{session_id}.jsonl"
    return candidate if candidate.is_file() else None


def find_latest_transcript(cwd: str, claude_root: str | Path | None = None) -> Path | None:
    root = Path(claude_root) if claude_root else Path.home() / ".claude"
    proj = root / "projects" / encode_cwd(cwd)
    if not proj.is_dir():
        return None
    candidates = sorted(proj.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0] if candidates else None
