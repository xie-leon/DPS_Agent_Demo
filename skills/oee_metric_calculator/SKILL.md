---
name: oee_metric_calculator
description: Use this skill to analyze source-system manufacturing OEE values without recalculating OEE, identify OEE business exceptions, and summarize normal OEE distributions.
---

# OEE Metric Calculator

## Purpose

Use the source-system `OEE` field as the truth for analysis. Do not recalculate OEE as the main metric.

## Core Rule

Do not output `recalculated_oee` as the primary answer.

The source OEE field is treated as a percentage:

```text
source_oee_percent = OEE
normal_oee = 0 <= source_oee_percent <= 100
oee_business_exception = source_oee_percent > 100 or source_oee_percent < 0
```

## Guardrails

- OEE > 100% is a business exception signal, not a high-performance conclusion and not a data recalculation target.
- Use `理论节拍`, `实际节拍`, `目标产出`, `实际产量`, `理论次数`, `完成次数`, `运行时间`, and `所有非运行时间` only as explanation evidence.
- Normal OEE distribution must include only records where OEE is between 0% and 100%.
- Target achievement analysis must also use only normal OEE records.

## Output Contract

Return:

- devices with OEE business exceptions and likely operational reasons.
- normal-OEE device average distribution.
- normal-OEE devices below target and likely reasons.
- supporting evidence from cycle time, output, downtime, defects, and maintenance.
