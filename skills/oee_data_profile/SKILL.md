---
name: oee_data_profile
description: Use this skill to profile manufacturing OEE source data, including equipment master, work order statistics, equipment state logs, defect details, inspection records, and emergency maintenance records.
---

# OEE Data Profile

## Purpose

Turn raw manufacturing reports into a normalized data profile that downstream OEE skills can consume.

## Required Inputs

- `data_dir`: folder containing the source reports.
- Optional filters: `start_time`, `end_time`, `equipment`, `work_order`.

## Expected Source Files

- `设备台账.xlsx`
- `设备生产工单统计报表.xlsx`
- `设备状态日志报表.xlsx`
- `设备生产工单不良统计.xlsx`
- `设备点巡检记录.xlsx`
- `设备应急维修单.xlsx`

## Procedure

1. Verify which expected files exist.
2. Read workbook sheet names and required columns.
3. Normalize these fields:
   - equipment key: prefer `资产编号`; fallback to `设备名称`.
   - work order key: `生产编号` or `生产工单号`.
   - event time: start/end timestamps and duration in minutes.
4. Apply time, equipment, and work order filters.
5. Report data quality issues:
   - missing device mapping.
   - negative or zero duration.
   - missing cycle time.
   - OEE greater than 100%.
   - state log window not covering work order window.

## Output Contract

Return:

- source file status.
- date range.
- equipment count and list.
- work order count.
- state event count.
- defect, inspection, and maintenance event counts.
- data quality warnings.

