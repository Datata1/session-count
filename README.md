# session-count

A Claude Code plugin that turns a session into a Markdown KPI report — and aggregates many sessions into an **A/B comparison** so you can measure whether a tool, skill, or subagent actually makes Claude Code more effective.

Prior art (`ccusage`, `claude-usage`, `Claude-Code-Usage-Monitor`) covers cost dashboards. `session-count`'s differentiator is **tool-effectiveness A/B**: tag each session with an `experiment` and an `arm`, run a few in each arm on the same task, and get a side-by-side delta on cost / turns / tool errors / goal-achievement.

## What you get

- **`/session-summary [session-id|current]`** — Markdown report for one session: cost, tokens, cache hit ratio, turn counts, per-tool call & error stats, model mix, stop reasons, rework signals, user-correction signals, and an LLM-judged goal-achievement score (0–5) from the `session-analyst` subagent.
- **`/ab-report <experiment> [--task <name>]`** — aggregate every tagged session into a means-by-arm Markdown table with deltas.
- **Auto-emit on Stop.** A `Stop` hook writes `./reports/<session-id>.md` and a machine-readable sidecar JSON at session end (no judge score — Python can't spawn subagents from a hook).

## Requirements

- [`uv`](https://docs.astral.sh/uv/) ≥ 0.4 — install with `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Python ≥ 3.10 (uv provisions it for you)
- No third-party Python deps; stdlib only

## Install

```bash
claude plugin marketplace add https://github.com/Datata1/session-count
claude plugin install session-count
```

Or, for local development:

```bash
claude plugin marketplace add /path/to/session-count
claude plugin install session-count
```

## Usage

### One-off report on the current session

```text
/session-summary
```

The skill spawns the `session-analyst` subagent to read the transcript and produce a quality score, then runs `analyze.py` to render the Markdown, then shows it inline. The file is written to `./reports/<session-id>.md`.

### Tagging sessions for an A/B comparison

Drop `.session-count.json` at the project root:

```json
{
  "experiment": "plan-tool-v1",
  "arm": "with",
  "task": "refactor-auth-module"
}
```

Run a Claude Code session as normal — the Stop hook writes a sidecar JSON next to the transcript at `~/.claude/projects/<encoded-cwd>/<session-id>.session-count.json`. Switch `arm` to `without`, run the same task again, repeat a few times.

### Comparing arms

```text
/ab-report plan-tool-v1
/ab-report plan-tool-v1 --task refactor-auth-module
```

Produces a Markdown file at `./reports/ab-<experiment>.md` with a per-arm means table and deltas.

## KPI glossary

| KPI | Definition |
| --- | --- |
| **Cost (USD)** | Sum of `tokens × pricing.json[model]` per assistant turn. Includes input, output, cache write, cache read; main session + subagents are summed for the headline. |
| **Cache hit ratio** | `cache_read / (cache_read + cache_write + input)` over the main session. Higher = more prompt reuse. |
| **Turn count** | User turns = real user messages (excludes records that only carry tool_result content). Assistant turns = `type: "assistant"` records. |
| **Tool calls / errors** | Counted from `message.content[].tool_use` entries. Errors counted from `tool_result.is_error == true`, attributed back to the originating tool via `tool_use_id`. |
| **Subagent invocations** | Counts of `Agent` / `Task` tool calls. Subagent assistant turns (`isSidechain: true`) are pulled from `~/.claude/projects/<dir>/<sid>/subagents/*.jsonl`. |
| **Rework signal** | Files whose absolute path appears ≥3 times across `Edit` / `Write` / `MultiEdit` / `NotebookEdit` tool inputs. |
| **User-correction signal** | Count of user turns matching `^\s*(no|nope|stop|wrong|don'?t|that'?s not|undo|revert)\b` (case-insensitive). |
| **Goal-achievement score** | 0–5, judged by the `session-analyst` subagent from the transcript. Only present when `/session-summary` is invoked interactively (the Stop hook can't spawn subagents). |

## Architecture

```
session-count/
├── .claude-plugin/
│   ├── plugin.json
│   └── marketplace.json
├── skills/
│   ├── session-summary/SKILL.md   ← /session-summary
│   └── ab-report/SKILL.md         ← /ab-report
├── agents/
│   └── session-analyst.md         ← LLM judge subagent
├── hooks/
│   └── hooks.json                 ← Stop hook
├── scripts/
│   ├── analyze.py                 ← single-session CLI
│   ├── on_stop.py                 ← Stop-hook wrapper
│   ├── ab.py                      ← A/B aggregation CLI
│   ├── parser.py                  ← JSONL → typed events
│   ├── kpis.py                    ← events → KPI bundle
│   ├── report.py                  ← KPI bundle → Markdown
│   ├── pricing.py                 ← tokens + model → USD
│   └── pricing.json               ← per-MTok prices
├── tests/                         ← pytest + fixture
└── pyproject.toml                 ← dev only (pytest, ruff)
```

## Development

```bash
uv sync                            # provision dev env
uv run pytest -q                   # run tests
uv run --script scripts/analyze.py --stdout current     # smoke test against your latest session
uv run --script scripts/ab.py plan-tool-v1 --stdout     # smoke test A/B report
```

## Updating pricing

When Anthropic publishes new prices, edit `scripts/pricing.json`. Keys are model-id prefixes; longest-prefix match wins, with a `fallback` block for unknown models.

## Limitations

- **No statistical inference.** A/B reports give means and percentage deltas only — no p-values, no confidence intervals. Treat them as descriptive.
- **Cost is derived.** It's a calculation from per-turn `usage` × `pricing.json`, not Anthropic's billed total. Update `pricing.json` when prices change.
- **Hooks can't judge.** Auto-generated reports (from the Stop hook) skip the LLM-judged score — invoke `/session-summary` interactively to include it.
- **Single-machine only.** Aggregation reads `~/.claude/projects/**/`. Cross-machine experiments need you to copy sidecar JSONs into one tree.
