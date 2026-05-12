---
name: session-summary
description: Generate a Markdown KPI report for a Claude Code session — token usage, cost, turn count, tool usage breakdown, model mix, outcome signals, and an LLM-judged quality score. Use when the user asks for a session summary, cost breakdown, token report, tool-usage report, or anything resembling "how did this session go".
argument-hint: "[session-id | current]"
allowed-tools: Bash, Read, Agent
---

# /session-summary

Generate a Markdown KPI report for one Claude Code session, including an LLM-judged quality score from the `session-analyst` subagent.

## Usage

- `/session-summary` — summarise the **current** session (most recent transcript for `$PWD`).
- `/session-summary current` — same as above, explicit.
- `/session-summary <session-id>` — summarise a specific session id.

## What to do

1. **Resolve the target.** Treat the argument as `current` if empty.
2. **Locate the transcript** so the subagent can read it:
   ```bash
   uv run --script "${CLAUDE_PLUGIN_ROOT}/scripts/analyze.py" --print-transcript "$ARG"
   ```
3. **Spawn the `session-analyst` subagent** via the `Agent` tool, passing the resolved transcript path. The subagent returns a JSON object: `{"score": int, "rationale": str, "narrative": str}`.
4. **Run analyze.py with the judge results plumbed in:**
   ```bash
   uv run --script "${CLAUDE_PLUGIN_ROOT}/scripts/analyze.py" \
       --sidecar \
       --judge-score "$SCORE" \
       --judge-narrative "$NARRATIVE" \
       "$ARG"
   ```
   The script writes Markdown to `./reports/<session-id>.md` and a sidecar JSON next to the transcript.
5. **Read the resulting Markdown** with the `Read` tool and show it to the user.

## Manifest-driven A/B tagging

If `${PWD}/.session-count.json` exists with `{experiment, arm, task}`, those fields are
automatically embedded in the report header and the sidecar JSON. To register sessions
for an A/B comparison, drop this file in your project root before running the experiment.

## Notes

- Requires `uv` (`curl -LsSf https://astral.sh/uv/install.sh | sh`).
- No third-party Python deps; stdlib only.
- Cost figures derive from `scripts/pricing.json` and may differ slightly from Anthropic's billed totals — update that file when prices change.
- The Stop hook auto-generates a report *without* a judge score (Python can't spawn subagents). The judged score only appears when you invoke `/session-summary` interactively.
