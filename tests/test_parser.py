from pathlib import Path

from parser import (
    AssistantTurn,
    ToolResultEvent,
    UserMessage,
    encode_cwd,
    parse_transcript,
)

FIXTURE = Path(__file__).parent / "fixtures" / "sample.jsonl"


def test_parse_returns_events_and_meta():
    events, meta = parse_transcript(FIXTURE)
    assert events, "expected non-empty events list"
    assert meta.session_id, "session_id should be populated"
    assert meta.first_ts is not None
    assert meta.last_ts is not None
    assert meta.last_ts >= meta.first_ts


def test_user_messages_are_separated_from_tool_results():
    events, _ = parse_transcript(FIXTURE)
    user_msgs = [e for e in events if isinstance(e, UserMessage)]
    tool_results = [e for e in events if isinstance(e, ToolResultEvent)]
    # Fixture is known to have exactly 1 real user turn; tool_results are emitted separately.
    assert len(user_msgs) == 1
    assert len(tool_results) >= 1


def test_assistant_turns_carry_usage_and_tool_uses():
    events, _ = parse_transcript(FIXTURE)
    assistants = [e for e in events if isinstance(e, AssistantTurn)]
    assert len(assistants) == 9
    assert any(a.tool_uses for a in assistants)
    total_input = sum(a.usage.input_tokens for a in assistants)
    total_output = sum(a.usage.output_tokens for a in assistants)
    assert total_input == 24
    assert total_output == 21039


def test_encode_cwd():
    assert encode_cwd("/home/jan-david/Documents/session-count") == "-home-jan-david-Documents-session-count"
