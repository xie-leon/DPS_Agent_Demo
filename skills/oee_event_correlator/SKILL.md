---
name: oee_event_correlator
description: Use this skill to correlate OEE losses with equipment state events, maintenance work orders, inspection records, defect records, and nearby operational events.
---

# OEE Event Correlator

## Purpose

Explain when and why OEE moved by linking metric changes to nearby shop-floor events.

## Correlation Rules

- Match by equipment first, then by work order if available.
- Use the policy event window, defaulting to 2 hours before and after the OEE loss window.
- Link maintenance when the maintenance `创建时间` or `维修完成时间` falls inside the event window.
- Link inspection when `创建时间`, `计划开始时间`, or `完成时刻` falls inside the event window.
- Link defects by `生产编号`; fallback to timestamp overlap when work order is missing.
- Link downtime by timestamp overlap with the work order or analysis window.

## Output Contract

Return:

- correlated downtime events.
- correlated maintenance records.
- correlated inspection records.
- correlated defect records.
- event timeline.
- relationship labels, such as:
  - 维修相关效率波动.
  - 点检异常未闭环影响.
  - 换型爬坡损失.
  - 组织等待主导.
  - 质量异常关联.

