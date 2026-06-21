#!/usr/bin/env python3
import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from skills.oee_reasoning_engine.scripts.oee_reasoning_engine import (
    add_audit_columns,
    audit_work_orders,
    first_existing,
    load_policy,
    normalize_work_order_source,
    profile_work_orders,
    read_excel,
    to_dt,
    to_num,
)


WORK_ORDER_FILE = "设备生产工单统计报表.xlsx"
STATE_LOG_FILES = ["设备停机明细.xlsx", "设备状态日志报表.xlsx"]
LOW_OEE_TARGET_PERCENT = 85


def load_low_oee_sources(data_dir):
    base = Path(data_dir)
    state_log = pd.DataFrame()
    for filename in STATE_LOG_FILES:
        state_log = read_excel(base / filename)
        if not state_log.empty:
            break
    return {
        "work_order": read_excel(base / WORK_ORDER_FILE),
        "state_log": state_log,
    }


def load_low_oee_sources_from_json(source_json):
    payload = json.loads(Path(source_json).read_text(encoding="utf-8"))
    tables = payload.get("tables", {})
    work_order = tables.get("work_order", {})
    state_log = tables.get("state_log", {})
    return {
        "work_order": pd.DataFrame(work_order.get("rows", [])),
        "state_log": pd.DataFrame(state_log.get("rows", [])),
    }


def normalize_state_log_source(state_log):
    if state_log.empty:
        return state_log

    df = state_log.copy()
    aliases = {
        "设备名称": ["设备名称", "设备名"],
        "开始时间": ["开始时间", "状态开始时间"],
        "结束时间": ["结束时间", "状态结束时间"],
        "持续时间分钟": ["持续时间分钟", "持续时间（分钟）", "持续时间/分钟", "持续时间"],
        "一级停机": ["一级停机", "一级分类"],
        "二级停机": ["二级停机", "一级停机.1", "二级分类"],
        "状态": ["状态"],
        "产品名称": ["产品名称"],
        "产品规格": ["产品规格"],
    }

    for standard, candidates in aliases.items():
        source = first_existing(df, candidates)
        if source and standard not in df.columns:
            df[standard] = df[source]

    if "设备名称" in df.columns:
        df["设备名称"] = df["设备名称"].fillna("未命名设备").astype(str)
    for col in ["开始时间", "结束时间"]:
        if col in df.columns:
            df[col] = to_dt(df[col])
    if "持续时间分钟" in df.columns:
        df["持续时间分钟"] = to_num(df["持续时间分钟"]).fillna(0)
    else:
        df["持续时间分钟"] = 0
    for col in ["一级停机", "二级停机", "状态"]:
        if col in df.columns:
            df[col] = df[col].fillna("未分类").astype(str)

    return df


def apply_low_oee_filters(sources, start, end, equipment, work_order):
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

    state_log = sources.get("state_log", pd.DataFrame()).copy()
    if not state_log.empty:
        if "开始时间" in state_log.columns:
            state_log["开始时间"] = to_dt(state_log["开始时间"])
        if "结束时间" in state_log.columns:
            state_log["结束时间"] = to_dt(state_log["结束时间"])
        if start_dt is not None and "结束时间" in state_log.columns:
            state_log = state_log[state_log["结束时间"].isna() | (state_log["结束时间"] >= start_dt)]
        if end_dt is not None and "开始时间" in state_log.columns:
            state_log = state_log[state_log["开始时间"].isna() | (state_log["开始时间"] <= end_dt)]
        if equipment and "设备名称" in state_log.columns:
            state_log = state_log[state_log["设备名称"] == equipment]

    return {"work_order": prod, "state_log": state_log}


def work_order_window(row):
    start = pd.to_datetime(row.get("生产开始时间"), errors="coerce")
    end = pd.to_datetime(row.get("生产结束时间"), errors="coerce")
    duration = pd.to_numeric(row.get("持续时长"), errors="coerce")

    if pd.isna(start):
        return None, None
    if pd.isna(end) or end <= start:
        if pd.notna(duration) and duration > 0:
            end = start + pd.to_timedelta(float(duration), unit="m")
        else:
            end = start.normalize() + pd.Timedelta(days=1)
    return start, end


def overlap_minutes(start_a, end_a, start_b, end_b):
    if pd.isna(start_a) or pd.isna(end_a) or pd.isna(start_b) or pd.isna(end_b):
        return 0.0
    start = max(start_a, start_b)
    end = min(end_a, end_b)
    if end <= start:
        return 0.0
    return float((end - start).total_seconds() / 60)


def summarize_minutes(rows, group_cols, total_minutes, top_n=12):
    if not rows:
        return []
    df = pd.DataFrame(rows)
    grouped = df.groupby(group_cols, dropna=False)["overlap_minutes"].sum().reset_index()
    grouped = grouped.sort_values("overlap_minutes", ascending=False).head(top_n)
    out = []
    for _, row in grouped.iterrows():
        item = {col: str(row[col]) for col in group_cols}
        minutes = float(row["overlap_minutes"])
        item["downtime_minutes"] = minutes
        item["share_of_low_oee_downtime"] = minutes / total_minutes if total_minutes else 0.0
        out.append(item)
    return out


def stop_reason_label(primary, secondary):
    primary = str(primary or "未分类").strip() or "未分类"
    secondary = str(secondary or "未分类").strip() or "未分类"
    if secondary == "未分类" or secondary == primary:
        return primary
    return f"{primary} / {secondary}"


def summarize_equipment_reason_matrix(
    rows,
    by_equipment,
    order_count_by_equipment,
    avg_oee_by_equipment,
    orders_by_equipment,
    top_n=12,
):
    if not rows:
        return []

    df = pd.DataFrame(rows)
    equipment_totals = {
        str(item.get("equipment")): float(item.get("downtime_minutes", 0.0))
        for item in by_equipment
    }
    grouped = (
        df.groupby(["equipment", "stop_reason", "primary_stop", "secondary_stop"], dropna=False)["overlap_minutes"]
        .sum()
        .reset_index()
    )
    grouped = grouped.sort_values(["equipment", "overlap_minutes"], ascending=[True, False])

    matrix = []
    for equipment, equipment_rows in grouped.groupby("equipment", sort=False):
        equipment = str(equipment)
        equipment_total = equipment_totals.get(equipment, float(equipment_rows["overlap_minutes"].sum()))
        reasons = []
        for _, row in equipment_rows.head(top_n).iterrows():
            minutes = float(row["overlap_minutes"])
            reasons.append(
                {
                    "reason": str(row["stop_reason"]),
                    "primary_stop": str(row["primary_stop"]),
                    "secondary_stop": str(row["secondary_stop"]),
                    "downtime_minutes": minutes,
                    "share_of_equipment_downtime": minutes / equipment_total if equipment_total else 0.0,
                }
            )
        matrix.append(
            {
                "equipment": equipment,
                "downtime_minutes": equipment_total,
                "share_of_low_oee_downtime": 0.0,
                "low_oee_work_order_count": int(order_count_by_equipment.get(equipment, 0)),
                "average_oee": avg_oee_by_equipment.get(equipment),
                "low_oee_work_orders": orders_by_equipment.get(equipment, []),
                "reasons": reasons,
            }
        )

    matrix_by_equipment = {item["equipment"]: item for item in matrix}
    ordered = []
    for item in by_equipment:
        equipment = str(item.get("equipment"))
        row = matrix_by_equipment.get(equipment)
        if row:
            row["share_of_low_oee_downtime"] = item.get("share_of_low_oee_downtime", 0.0)
            row["low_oee_work_order_count"] = item.get(
                "low_oee_work_order_count",
                row["low_oee_work_order_count"],
            )
            row["average_oee"] = item.get("average_oee", row["average_oee"])
            ordered.append(row)
    return ordered


def analyze_low_oee_downtime(work_orders, state_log, policy, oee_target_percent=LOW_OEE_TARGET_PERCENT):
    empty = {
        "target": {"oee_below_percent": oee_target_percent},
        "total": {
            "audited_pass_work_order_count": 0,
            "low_oee_work_order_count": 0,
            "matched_downtime_minutes": 0.0,
            "matched_downtime_event_count": 0,
        },
        "by_equipment": [],
        "by_primary_stop": [],
        "by_secondary_stop": [],
        "by_stop_reason": [],
        "equipment_reason_matrix": [],
        "low_oee_work_orders": [],
        "warnings": [],
    }
    if work_orders.empty:
        empty["warnings"].append("缺少生产工单统计数据，无法分析低 OEE 停机影响。")
        return empty

    audited, _ = add_audit_columns(work_orders, policy)
    audited["OEE"] = to_num(audited.get("OEE"))
    passed = audited[audited["oee_audit_pass"].astype(bool)].copy()
    low_oee = passed[passed["OEE"] < oee_target_percent].copy()

    if state_log.empty:
        empty["total"]["audited_pass_work_order_count"] = int(len(passed))
        empty["total"]["low_oee_work_order_count"] = int(len(low_oee))
        empty["warnings"].append("缺少设备停机明细，无法关联一级/二级停机影响。")
        return empty

    events = state_log.copy()
    events = events[(events["持续时间分钟"] > 0) & events["开始时间"].notna() & events["结束时间"].notna()]

    matched_rows = []
    low_order_rows = []
    for _, order in low_oee.iterrows():
        order_start, order_end = work_order_window(order)
        if order_start is None:
            continue
        equipment = str(order.get("设备名称", "未命名设备"))
        same_equipment = events[events["设备名称"] == equipment]
        overlapping = same_equipment[(same_equipment["开始时间"] < order_end) & (same_equipment["结束时间"] > order_start)]
        order_minutes = 0.0
        reason_stops = {}
        for _, event in overlapping.iterrows():
            minutes = overlap_minutes(order_start, order_end, event["开始时间"], event["结束时间"])
            if minutes <= 0:
                continue
            primary = str(event.get("一级停机", "未分类"))
            secondary = str(event.get("二级停机", "未分类"))
            reason = stop_reason_label(primary, secondary)
            order_minutes += minutes
            reason_stops[reason] = reason_stops.get(reason, 0.0) + minutes
            matched_rows.append(
                {
                    "equipment": equipment,
                    "work_order": order.get("生产编号"),
                    "product_name": order.get("产品名称"),
                    "product_spec": order.get("产品规格"),
                    "order_oee": float(order.get("OEE")) if pd.notna(order.get("OEE")) else None,
                    "primary_stop": primary,
                    "secondary_stop": secondary,
                    "stop_reason": reason,
                    "status": str(event.get("状态", "")),
                    "overlap_minutes": minutes,
                }
            )

        low_order_rows.append(
            {
                "work_order": order.get("生产编号"),
                "equipment": equipment,
                "product_name": order.get("产品名称"),
                "product_spec": order.get("产品规格"),
                "production_start": str(order_start),
                "production_end": str(order_end),
                "oee": float(order.get("OEE")) if pd.notna(order.get("OEE")) else None,
                "downtime_minutes": order_minutes,
                "top_stop_reason": max(reason_stops.items(), key=lambda item: item[1])[0] if reason_stops else "未匹配停机",
            }
        )

    total_minutes = sum(row["overlap_minutes"] for row in matched_rows)
    by_equipment = summarize_minutes(matched_rows, ["equipment"], total_minutes, top_n=12)
    count_by_equipment = {str(key): int(value) for key, value in low_oee.groupby("设备名称", dropna=False).size().to_dict().items()}
    avg_oee_by_equipment = {
        str(key): float(value)
        for key, value in low_oee.groupby("设备名称", dropna=False)["OEE"].mean().dropna().to_dict().items()
    }
    sorted_low_order_rows = sorted(low_order_rows, key=lambda row: (-row["downtime_minutes"], row["equipment"]))
    orders_by_equipment = {}
    for row in sorted_low_order_rows:
        orders_by_equipment.setdefault(str(row.get("equipment", "未命名设备")), []).append(row)
    if by_equipment:
        for row in by_equipment:
            row["low_oee_work_order_count"] = int(count_by_equipment.get(row["equipment"], 0))
            row["average_oee"] = avg_oee_by_equipment.get(row["equipment"])

    return {
        "target": {"oee_below_percent": oee_target_percent},
        "total": {
            "audited_pass_work_order_count": int(len(passed)),
            "low_oee_work_order_count": int(len(low_oee)),
            "matched_downtime_minutes": total_minutes,
            "matched_downtime_event_count": int(len(matched_rows)),
        },
        "by_equipment": by_equipment,
        "by_primary_stop": summarize_minutes(matched_rows, ["primary_stop"], total_minutes, top_n=10),
        "by_secondary_stop": summarize_minutes(matched_rows, ["primary_stop", "secondary_stop"], total_minutes, top_n=12),
        "by_stop_reason": summarize_minutes(matched_rows, ["stop_reason"], total_minutes, top_n=12),
        "equipment_reason_matrix": summarize_equipment_reason_matrix(
            matched_rows,
            by_equipment,
            count_by_equipment,
            avg_oee_by_equipment,
            orders_by_equipment,
            top_n=12,
        ),
        "low_oee_work_orders": sorted_low_order_rows[:20],
        "warnings": [],
    }


def run_low_oee_downtime_analysis(
    policy_file,
    data_dir=None,
    source_json=None,
    start=None,
    end=None,
    equipment=None,
    work_order=None,
):
    policy = load_policy(policy_file)
    sources = load_low_oee_sources_from_json(source_json) if source_json else load_low_oee_sources(data_dir)
    sources["work_order"] = normalize_work_order_source(sources["work_order"])
    sources["state_log"] = normalize_state_log_source(sources.get("state_log", pd.DataFrame()))
    sources = apply_low_oee_filters(sources, start, end, equipment, work_order)
    work_orders = sources["work_order"]
    state_log = sources["state_log"]

    result = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "policy": policy,
        "data_profile": {
            **profile_work_orders(work_orders),
            "state_log_rows": int(len(state_log)),
        },
        "oee_audit_summary": audit_work_orders(work_orders, policy),
        "low_oee_downtime_summary": analyze_low_oee_downtime(work_orders, state_log, policy),
    }

    return {"result": result}
