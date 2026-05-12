from pathlib import Path

from kpis import compute_kpis
from parser import parse_transcript
from pricing import cost_for_usage, prices_for

FIXTURE = Path(__file__).parent / "fixtures" / "sample.jsonl"


def test_kpis_match_fixture_ground_truth():
    events, meta = parse_transcript(FIXTURE)
    k = compute_kpis(events, meta)

    assert k.user_turns == 1
    assert k.assistant_turns == 9
    assert k.tokens.input == 24
    assert k.tokens.output == 21039
    assert k.tokens.cache_write == 54834
    assert k.tokens.cache_read == 205425
    assert k.total_tool_calls == 5
    assert k.tools["Bash"].calls == 1
    assert k.tools["Agent"].calls == 3
    assert k.tools["AskUserQuestion"].calls == 1
    assert k.stop_reasons["tool_use"] == 9


def test_cache_hit_ratio_in_unit_interval():
    events, meta = parse_transcript(FIXTURE)
    k = compute_kpis(events, meta)
    assert 0.0 <= k.cache_hit_ratio <= 1.0


def test_cost_is_positive_and_matches_pricing_table():
    p = prices_for("claude-opus-4-7")
    assert p.input == 15.0 and p.output == 75.0

    cost = cost_for_usage(
        model="claude-opus-4-7",
        input_tokens=1_000_000,
        output_tokens=0,
        cache_creation_input_tokens=0,
        cache_read_input_tokens=0,
    )
    assert abs(cost - 15.0) < 1e-9

    events, meta = parse_transcript(FIXTURE)
    k = compute_kpis(events, meta)
    assert k.tokens.cost_usd > 0


def test_fallback_pricing_for_unknown_model():
    p = prices_for("claude-imaginary-99")
    assert p.input > 0
    assert p.output > 0


def test_serializable_to_dict():
    events, meta = parse_transcript(FIXTURE)
    k = compute_kpis(events, meta)
    d = k.to_dict()
    assert d["assistant_turns"] == 9
    assert "stop_reasons" in d
    assert d["tools"]["Bash"]["calls"] == 1
