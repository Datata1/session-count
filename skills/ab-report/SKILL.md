---
name: ab-report
description: Aggregate session-count sidecar JSONs into an A/B comparison Markdown report. Use when the user wants to compare two arms of an experiment (e.g. "with-tool vs without-tool"), evaluate a tool/skill/subagent's effect on Claude Code performance, or summarise results across many sessions tagged with the same experiment.
argument-hint: "<experiment-name> [--task <task-name>]"
allowed-tools: Bash, Read
---

# /ab-report

Build a Markdown A/B comparison report by grouping all tagged sessions by `arm`.

## Usage

- `/ab-report <experiment-name>` — group all sessions tagged with this experiment by `arm`.
- `/ab-report <experiment-name> --task <task-name>` — additionally filter by `task`.

## How sessions get tagged

Each project that participates in an experiment has a `.session-count.json` file at its root:

```json
{
  "experiment": "plan-tool-v1",
  "arm": "with",
  "task": "refactor-auth-module"
}
```

The Stop hook reads this file at session end and writes a sidecar JSON next to the
transcript at `~/.claude/projects/<encoded-cwd>/<session-id>.session-count.json`.
`/ab-report` discovers every sidecar under `~/.claude/projects/**/` and aggregates.

## What to do

1. Verify the argument is a non-empty experiment name. If empty, ask the user which experiment.
2. Run:
   ```bash
   uv run --script "${CLAUDE_PLUGIN_ROOT}/scripts/ab.py" "$ARGUMENTS"
   ```
3. The script prints the output path. Read the resulting Markdown file and show it to the user.
4. If the script exits non-zero with "no sessions found", explain to the user that no
   sessions are tagged with that experiment yet — they need to drop a `.session-count.json`
   in their project root and run at least one session per arm.

## Notes

- Comparison is **descriptive only** — means per arm and percentage delta. No p-values.
- Requires at least 1 session per arm; ideally 4+ per arm for a meaningful delta.
- For per-session details, use `/session-summary <session-id>`.
