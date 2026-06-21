---
name: oee_reasoning_engine
description: Use this skill to run the deterministic OEE audit engine inside LangGraph and return structured in-memory OEE audit results.
---

# OEE Reasoning Engine

## Purpose

Execute the source-OEE audit logic inside LangGraph.

The engine uses source-system metrics as the truth and does not recalculate OEE or related indicators.

This skill only produces structured OEE audit results. It does not write the browser-facing report.

Low-OEE downtime attribution is kept in a separate Python module for easier code review:

```text
skills/oee_reasoning_engine/scripts/low_oee_downtime_analysis.py
```

That module first reuses the OEE audit rules to select work orders that pass audit and have source OEE below 85%, then matches equipment downtime records by equipment and production time window. It reports affected equipment, primary downtime, secondary downtime, and representative low-OEE work orders.

## Callable

Use:

```python
run_oee_reasoning_analysis(
    policy_file="config/oee_policy.default.json",
    source_json="outputs/oee_langgraph/tool_data/excel_reports.json",
    equipment="凸焊-4#",
)
```

## Output Contract

- `result.data_profile`: work-order count, equipment count, time range, and audit warnings.
- `result.oee_audit_summary`: total pass/fail counts, equipment pass/fail counts, and failed non-OEE indicator distribution.

Pass `result` to `oee_insight_writer` when a human-readable browser report is needed.

Do not write OEE reasoning JSON or Markdown reports to local files in the web workflow.

## Low-OEE Downtime Callable

Use:

```python
run_low_oee_downtime_analysis(
    policy_file="config/oee_policy.default.json",
    source_json="outputs/oee_langgraph/tool_data/excel_reports.json",
)
```

Implemented at:

```text
skills.oee_reasoning_engine.scripts.low_oee_downtime_analysis.run_low_oee_downtime_analysis
```
