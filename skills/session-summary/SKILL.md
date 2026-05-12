---
name: session-summary
description: Generate a Markdown KPI report for a Claude Code session — token usage, cost, turn count, tool usage breakdown, model mix, outcome signals. Use when the user asks for a session summary, cost breakdown, token report, tool-usage report, or anything resembling "how did this session go". Pass --judge to additionally include an LLM-judged 0-5 goal-achievement score (small extra cost on Haiku).
argument-hint: "[session-id | current] [--judge]"
allowed-tools: Bash, Read, Agent
---

# /session-summary

Generate a Markdown KPI report for one Claude Code session. **Default mode is free** — only the Python analyzer runs, no LLM calls. Pass `--judge` to also spawn the `session-analyst` subagent for a qualitative 0–5 score (runs on Haiku, costs roughly $0.01–$0.05 per typical session).

## Usage

- `/session-summary` — current session, quantitative only (free).
- `/session-summary current` — same as above, explicit.
- `/session-summary <session-id>` — a specific past session in `$PWD`.
- `/session-summary <session-id|current> --judge` — also include the LLM-judged score.

## Default flow (no `--judge` flag — FREE)

If the user did NOT pass `--judge`:

1. Treat the first positional argument as the session target (default `current`).
2. Run:
   ```bash
   uv run --script "${CLAUDE_PLUGIN_ROOT}/scripts/analyze.py" --sidecar "<target>"
   ```
3. The script prints the path to a Markdown file. **Read it with the `Read` tool and show the full Markdown to the user.**

That's it. No subagent. No LLM cost beyond the few hundred tokens to run this skill.

## Judged flow (when `--judge` is passed)

Only run this branch if the user explicitly included `--judge` in their arguments.

1. Resolve the transcript path:
   ```bash
   uv run --script "${CLAUDE_PLUGIN_ROOT}/scripts/analyze.py" --print-transcript "<target>"
   ```
2. Spawn the **`session-analyst`** subagent via the `Agent` tool with that transcript path. The subagent is pinned to Haiku (`model: haiku` in its frontmatter), so cost is bounded regardless of the parent session's model. It returns a strict JSON object: `{"score": int, "rationale": str, "narrative": str}`.
3. Run analyze.py with the judge fields:
   ```bash
   uv run --script "${CLAUDE_PLUGIN_ROOT}/scripts/analyze.py" \
       --sidecar \
       --judge-score "<score>" \
       --judge-narrative "<narrative>" \
       "<target>"
   ```
4. Read the resulting Markdown and show it to the user.

## Manifest-driven A/B tagging

If `${PWD}/.session-count.json` exists with `{experiment, arm, task}`, those fields are
automatically embedded in the report header and the sidecar JSON. To register sessions
for an A/B comparison, drop this file in your project root before running the experiment.

## Notes

- Requires `uv` (`curl -LsSf https://astral.sh/uv/install.sh | sh`).
- No third-party Python deps; stdlib only.
- Cost figures derive from `scripts/pricing.json` and may differ slightly from Anthropic's billed totals.
- The Stop hook auto-emits a (quantitative-only) report at session end — same free path as the default flow.
