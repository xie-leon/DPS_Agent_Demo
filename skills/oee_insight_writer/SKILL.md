---
name: oee_insight_writer
description: Use this skill to write concise, explainable OEE reasoning conclusions for manufacturing, equipment, and quality teams.
---

# OEE Insight Writer

## Purpose

Generate human-readable source-OEE reasoning output that a shift leader, equipment engineer, quality engineer, or manufacturing manager can act on.

This skill receives the structured `result` from `oee_reasoning_engine` and controls the report content, section order, wording, and evidence display. It must not recalculate OEE.

The report is template-driven. Edit `assets/oee_audit_report.html.template` to control the final report structure, headings, fixed wording, and chart layout. Edit `scripts/oee_report_writer.py` only when new template variables, chart data, or formatting helpers are needed.

For failed-audit work orders, this skill may call a large language model to summarize audit insight from the structured facts prepared by `oee_reasoning_engine`. The model is only allowed to classify issues, infer possible manufacturing root causes, and write recommendations. It must not calculate or alter counts, percentages, or audit pass/fail results.

## Callable

Use:

```python
write_oee_report(result)
```

The callable is implemented at:

```text
skills.oee_insight_writer.scripts.oee_report_writer.write_oee_report
```

## Output Contract

- `report_html`: HTML report returned to the browser.
- `report_markdown`: plain fallback summary.
- `report_profile`: metadata about the writer skill, report format, section count, and report length.

## Writing Rules

- For the current OEE loss report, output only one report item: `OEE总体审核结果`.
- Show one pie chart for all work orders' OEE audit pass/fail ratio.
- Show one equipment-level bar chart to the right of the pie chart.
- Use green for work orders that pass OEE audit.
- Use red for work orders that do not pass OEE audit.
- Use source-system OEE values. Do not present recalculated OEE as the conclusion.
- Treat source-system metrics as correctly calculated business results. Do not describe exceptions as calculation errors or data structure problems.
- Treat OEE in the configured normal range, currently 0% to 100%, as passing OEE audit.
- Treat OEE outside the normal range or missing OEE as not passing OEE audit and as a business exception signal.
- Treat 工单产出率 outside 80% to 120% as not passing audit.
- Treat 工单可动率 outside 0% to 100% as not passing audit.
- Treat 工单良率 outside 0% to 100% as not passing audit.
- Under the current charts, show the proportion of all failed-audit work orders that do not conform to 工单产出率、工单可动率、工单良率. Do not include OEE itself in this lower distribution. One failed work order may count against multiple non-OEE indicators.
- Add an `审核洞察` section for failed-audit work orders.
- The audit insight should summarize the main failed-audit categories, possible root causes, and suggested actions using automotive parts discrete manufacturing experience.
- If an LLM is configured through `LLM_API_KEY` or the legacy `OPENAI_API_KEY`, generate audit insight through the LLM from `result.oee_audit_summary.failed_audit_insight_input`.
- LLM configuration is read from `config/openai.env`. Preferred keys are `LLM_API_KEY`, `LLM_API_URL`, `LLM_MODEL`, and `LLM_TIMEOUT_SECONDS`.
- The current LLM integration uses OpenAI-compatible Chat Completions, suitable for DeepSeek-compatible services. `LLM_API_URL` should usually be `https://api.deepseek.com/v1` or another compatible base URL.
- The system validates the LLM configuration during startup. If validation fails, the web system exits instead of starting with fallback insight.
- During report generation, if an already-validated LLM service has a transient failure, generate a deterministic fallback insight from the same structured facts and clearly state that it is a rule-based fallback.
- Do not describe source metric exceptions as calculation errors, schema errors, or data structure problems.

## Template Variables

The HTML template can use variables prepared by `scripts/oee_report_writer.py`, including:

- `{total_work_orders}`
- `{total_pass_count}`
- `{total_fail_count}`
- `{total_pass_rate}`
- `{total_fail_rate}`
- `{pass_degrees}`
- `{equipment_bars}`
- `{failed_indicator_rows}`
- `{audit_insight_html}`
- `{audit_insight_mode}`
