#!/usr/bin/env python3
import json
from datetime import datetime
from pathlib import Path

import pandas as pd


WORK_ORDER_FILE = "设备生产工单统计报表.xlsx"
FAILED_WORK_ORDER_SAMPLE_LIMIT = 8


def read_excel(path):
    if not path.exists():
        return pd.DataFrame()
    return pd.read_excel(path)


def to_num(series):
    return pd.to_numeric(series, errors="coerce")


def to_dt(series):
    return pd.to_datetime(series, errors="coerce")


def load_policy(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_sources(data_dir):
    return {"work_order": read_excel(Path(data_dir) / WORK_ORDER_FILE)}


def load_sources_from_json(source_json):
    payload = json.loads(Path(source_json).read_text(encoding="utf-8"))
    tables = payload.get("tables", {})
    work_order = tables.get("work_order", {})
    return {"work_order": pd.DataFrame(work_order.get("rows", []))}


def first_existing(df, candidates):
    for col in candidates:
        if col in df.columns:
            return col
    return None


def normalize_percent_like(series):
    values = to_num(series)
    finite = values.dropna()
    if not finite.empty and (finite.abs() <= 1.5).mean() >= 0.8:
        return values.where(values.abs() > 1.5, values * 100)
    return values


def normalize_work_order_source(work_orders):
    if work_orders.empty:
        return work_orders

    df = work_orders.copy()
    aliases = {
        "生产编号": ["生产编号", "工单编号", "生产工单号"],
        "设备名称": ["设备名称", "设备名"],
        "生产开始时间": ["生产开始时间", "生产日期", "计划开始时间"],
        "生产结束时间": ["生产结束时间", "生产日期", "计划结束时间"],
        "OEE": ["OEE", "工单OEE"],
        "产出率": ["产出率", "工单产出率"],
        "可动率": ["可动率", "工单可动率"],
        "良率": ["良率", "工单良率"],
    }

    for standard, candidates in aliases.items():
        source = first_existing(df, candidates)
        if source and standard not in df.columns:
            df[standard] = df[source]

    if "设备名称" in df.columns:
        df["设备名称"] = df["设备名称"].fillna("未命名设备").astype(str)

    for col in ["OEE", "产出率", "可动率", "良率"]:
        if col in df.columns:
            df[col] = normalize_percent_like(df[col])

    return df


def apply_filters(sources, start, end, equipment, work_order):
    start_dt = pd.to_datetime(start) if start else None
    end_dt = pd.to_datetime(end) if end else None
    prod = sources["work_order"].copy()

    if not prod.empty:
        prod["生产开始时间"] = to_dt(prod.get("生产开始时间"))
        prod["生产结束时间"] = to_dt(prod.get("生产结束时间"))
        if start_dt is not None:
            prod = prod[prod["生产结束时间"].isna() | (prod["生产结束时间"] >= start_dt)]
        if end_dt is not None:
            prod = prod[prod["生产开始时间"].isna() | (prod["生产开始时间"] <= end_dt)]
        if equipment:
            prod = prod[prod.get("设备名称") == equipment]
        if work_order:
            prod = prod[prod.get("生产编号") == work_order]

    return {"work_order": prod}


def profile_work_orders(work_orders):
    warnings = []
    prod = work_orders.copy()

    if prod.empty:
        warnings.append("缺少生产工单统计数据，无法执行 OEE 审核。")
    else:
        for col in ["生产开始时间", "生产结束时间"]:
            if col in prod.columns:
                prod[col] = to_dt(prod[col])
        if "OEE" not in prod.columns:
            warnings.append("缺少 OEE 指标，全部工单将无法通过 OEE 审核。")
        else:
            high_oee = int((prod["OEE"] > 100).sum())
            if high_oee:
                warnings.append(f"原始 OEE 超过 100% 的工单有 {high_oee} 条，按业务异常处理。")

    return {
        "work_order_rows": int(len(prod)),
        "equipment_count_work_order": int(prod["设备名称"].nunique()) if "设备名称" in prod else 0,
        "work_order_time_range": [
            str(prod["生产开始时间"].min()) if "生产开始时间" in prod and not prod.empty else None,
            str(prod["生产结束时间"].max()) if "生产结束时间" in prod and not prod.empty else None,
        ],
        "warnings": warnings,
    }


def indicator_rules_for_policy(policy):
    source_policy = policy.get("source_oee_policy", {})
    normal_min = source_policy.get("normal_oee_min_percent", 0)
    normal_max = source_policy.get("normal_oee_max_percent", 100)
    return [
        ("OEE", "OEE", normal_min, normal_max, True),
        ("工单产出率", "产出率", 80, 120, False),
        ("工单可动率", "可动率", 0, 100, False),
        ("工单良率", "良率", 0, 100, False),
    ]


def add_audit_columns(work_orders, policy):
    df = work_orders.copy()
    indicator_results = []
    for label, col, low, high, include_in_lower_distribution in indicator_rules_for_policy(policy):
        audit_col = f"{col}_audit_pass"
        if col in df.columns:
            df[audit_col] = df[col].between(low, high, inclusive="both").fillna(False)
        else:
            df[audit_col] = False
        indicator_results.append((label, audit_col, low, high, include_in_lower_distribution))

    df["oee_audit_pass"] = pd.Series(True, index=df.index)
    for _, audit_col, _, _, _ in indicator_results:
        df["oee_audit_pass"] = df["oee_audit_pass"] & df[audit_col].astype(bool)
    return df, indicator_results


def audit_work_orders(work_orders, policy):
    if work_orders.empty:
        return {
            "total": {"work_order_count": 0, "pass_count": 0, "fail_count": 0, "pass_rate": 0.0, "fail_rate": 0.0},
            "by_equipment": [],
            "failed_indicator_distribution": [],
            "failed_audit_insight_input": {
                "failed_work_order_count": 0,
                "audit_rules": [],
                "issue_categories": [],
                "issue_combinations": [],
                "equipment_focus": [],
                "sample_failed_work_orders": [],
            },
        }

    df, indicator_results = add_audit_columns(work_orders, policy)

    total_count = int(len(df))
    pass_count = int(df["oee_audit_pass"].sum())
    fail_count = total_count - pass_count
    failed = df[~df["oee_audit_pass"]].copy()

    failed_indicator_distribution = []
    for label, audit_col, low, high, include_in_lower_distribution in indicator_results:
        if include_in_lower_distribution:
            continue
        fail_by_indicator = int((~failed[audit_col].astype(bool)).sum()) if not failed.empty else 0
        failed_indicator_distribution.append(
            {
                "indicator": label,
                "range": f"{low}-{high}%",
                "fail_count": fail_by_indicator,
                "failed_work_order_count": fail_count,
                "share_of_failed": fail_by_indicator / fail_count if fail_count else 0.0,
            }
        )

    failed_audit_insight_input = build_failed_audit_insight_input(
        df=df,
        failed=failed,
        total_count=total_count,
        fail_count=fail_count,
        indicator_results=indicator_results,
    )

    equipment_rows = []
    for equipment, group in df.groupby("设备名称", dropna=False):
        equipment_total = int(len(group))
        equipment_pass = int(group["oee_audit_pass"].sum())
        equipment_fail = equipment_total - equipment_pass
        equipment_rows.append(
            {
                "equipment": str(equipment),
                "work_order_count": equipment_total,
                "pass_count": equipment_pass,
                "fail_count": equipment_fail,
                "pass_rate": equipment_pass / equipment_total if equipment_total else 0.0,
                "fail_rate": equipment_fail / equipment_total if equipment_total else 0.0,
            }
        )

    equipment_rows = sorted(equipment_rows, key=lambda row: (row["pass_rate"], -row["work_order_count"], row["equipment"]))
    return {
        "total": {
            "work_order_count": total_count,
            "pass_count": pass_count,
            "fail_count": fail_count,
            "pass_rate": pass_count / total_count if total_count else 0.0,
            "fail_rate": fail_count / total_count if total_count else 0.0,
        },
        "by_equipment": equipment_rows,
        "failed_indicator_distribution": failed_indicator_distribution,
        "failed_audit_insight_input": failed_audit_insight_input,
    }


def issue_direction(value, low, high):
    if pd.isna(value):
        return "缺失"
    if value < low:
        return "低于合理范围"
    if value > high:
        return "高于合理范围"
    return "合理范围内"


def value_or_none(value):
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


def build_failed_audit_insight_input(df, failed, total_count, fail_count, indicator_results):
    audit_rules = []
    issue_categories = []

    for label, audit_col, low, high, _ in indicator_results:
        metric_col = audit_col.replace("_audit_pass", "")
        audit_rules.append({"indicator": label, "range": f"{low}-{high}%"})
        if failed.empty:
            continue

        issue_rows = failed[~failed[audit_col].astype(bool)].copy()
        if issue_rows.empty:
            continue

        issue_rows["issue_direction"] = issue_rows[metric_col].map(lambda value: issue_direction(value, low, high))
        direction_counts = [
            {"direction": str(direction), "count": int(count)}
            for direction, count in issue_rows["issue_direction"].value_counts(dropna=False).items()
        ]
        top_equipment = []
        if "设备名称" in issue_rows.columns:
            for equipment, group in issue_rows.groupby("设备名称", dropna=False):
                top_equipment.append({"equipment": str(equipment), "count": int(len(group))})
            top_equipment = sorted(top_equipment, key=lambda row: (-row["count"], row["equipment"]))[:8]

        issue_categories.append(
            {
                "indicator": label,
                "range": f"{low}-{high}%",
                "fail_count": int(len(issue_rows)),
                "share_of_failed": int(len(issue_rows)) / fail_count if fail_count else 0.0,
                "share_of_total": int(len(issue_rows)) / total_count if total_count else 0.0,
                "direction_counts": direction_counts,
                "top_equipment": top_equipment,
            }
        )

    combination_counts = {}
    sample_failed_work_orders = []
    sample_columns = ["生产编号", "设备名称", "产品名称", "产品规格", "生产开始时间", "OEE", "产出率", "可动率", "良率"]

    for _, row in failed.iterrows():
        failed_labels = []
        failed_details = []
        for label, audit_col, low, high, _ in indicator_results:
            if bool(row.get(audit_col)):
                continue
            metric_col = audit_col.replace("_audit_pass", "")
            direction = issue_direction(row.get(metric_col), low, high)
            failed_labels.append(label)
            failed_details.append(
                {
                    "indicator": label,
                    "value": value_or_none(row.get(metric_col)),
                    "range": f"{low}-{high}%",
                    "direction": direction,
                }
            )

        key = " + ".join(failed_labels) if failed_labels else "未识别指标"
        combination_counts[key] = combination_counts.get(key, 0) + 1
        if len(sample_failed_work_orders) < FAILED_WORK_ORDER_SAMPLE_LIMIT:
            sample = {
                "failed_indicators": failed_details,
            }
            for col in sample_columns:
                if col in failed.columns:
                    sample[col] = str(row.get(col)) if col in ["生产开始时间"] else value_or_none(row.get(col))
            sample_failed_work_orders.append(sample)

    issue_combinations = [
        {
            "combination": combination,
            "count": count,
            "share_of_failed": count / fail_count if fail_count else 0.0,
        }
        for combination, count in sorted(combination_counts.items(), key=lambda item: (-item[1], item[0]))
    ]

    equipment_focus = []
    if not failed.empty and "设备名称" in failed.columns:
        for equipment, group in failed.groupby("设备名称", dropna=False):
            total_for_equipment = int((df["设备名称"] == equipment).sum())
            fail_for_equipment = int(len(group))
            equipment_focus.append(
                {
                    "equipment": str(equipment),
                    "failed_work_order_count": fail_for_equipment,
                    "equipment_work_order_count": total_for_equipment,
                    "equipment_fail_rate": fail_for_equipment / total_for_equipment if total_for_equipment else 0.0,
                }
            )
        equipment_focus = sorted(
            equipment_focus,
            key=lambda row: (-row["failed_work_order_count"], -row["equipment_fail_rate"], row["equipment"]),
        )[:10]

    return {
        "failed_work_order_count": fail_count,
        "audit_rules": audit_rules,
        "issue_categories": issue_categories,
        "issue_combinations": issue_combinations[:6],
        "equipment_focus": equipment_focus[:6],
        "sample_failed_work_orders": sample_failed_work_orders,
        "llm_instruction": (
            "请基于这些已汇总事实生成审核洞察。不要重新计算 OEE 或比例，不要把异常描述为计算错误；"
            "应把源系统指标越界视为业务异常信号，结合汽车零部件离散制造经验归纳主要分类和可能根因。"
        ),
    }


def run_oee_reasoning_analysis(
    policy_file,
    data_dir=None,
    source_json=None,
    start=None,
    end=None,
    equipment=None,
    work_order=None,
):
    policy = load_policy(policy_file)
    sources = load_sources_from_json(source_json) if source_json else load_sources(data_dir)
    sources["work_order"] = normalize_work_order_source(sources["work_order"])
    sources = apply_filters(sources, start, end, equipment, work_order)
    work_orders = sources["work_order"]

    result = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "policy": policy,
        "data_profile": profile_work_orders(work_orders),
        "oee_audit_summary": audit_work_orders(work_orders, policy),
    }

    return {"result": result}
