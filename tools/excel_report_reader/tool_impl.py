import json
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pandas as pd
from langchain_core.tools import tool


EXPECTED_FILES = {
    "equipment": ["设备台账.xlsx"],
    "work_order": ["设备生产工单统计报表.xlsx"],
    "state_log": ["设备状态日志报表.xlsx", "设备停机明细.xlsx"],
    "defect": ["设备生产工单不良统计.xlsx"],
    "inspection": ["设备点巡检记录.xlsx"],
    "maintenance": ["设备应急维修单.xlsx"],
}


def dataframe_to_records(df):
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            out[col] = out[col].dt.strftime("%Y-%m-%d %H:%M:%S")
        elif out[col].dtype == "object":
            out[col] = out[col].map(
                lambda value: value.strftime("%Y-%m-%d %H:%M:%S") if isinstance(value, (datetime, date)) else value
            )
    return json.loads(out.where(pd.notnull(out), None).to_json(orient="records", force_ascii=False))


def read_table(base, filenames):
    for filename in filenames:
        path = base / filename
        if path.exists():
            return pd.read_excel(path), [], filename
    expected = " / ".join(filenames)
    return pd.DataFrame(), [f"缺少文件：{expected}"], filenames[0]


def primary_filename(table_id):
    return EXPECTED_FILES[table_id][0]


def read_excel_reports(data_dir: str, output_json: str, requested_tables: Optional[list[str]] = None) -> dict:
    base = Path(data_dir)
    warnings = []
    tables = {}
    profile = {}
    selected_tables = requested_tables or list(EXPECTED_FILES.keys())
    unknown_tables = [table_id for table_id in selected_tables if table_id not in EXPECTED_FILES]
    if unknown_tables:
        warnings.append(f"未知表标识：{', '.join(unknown_tables)}")
    selected_tables = [table_id for table_id in selected_tables if table_id in EXPECTED_FILES]

    for table_id in selected_tables:
        df, table_warnings, filename = read_table(base, EXPECTED_FILES[table_id])
        path = base / filename
        warnings.extend(table_warnings)
        tables[table_id] = {
            "file": filename,
            "rows": dataframe_to_records(df),
            "columns": list(df.columns),
            "row_count": int(len(df)),
        }
        profile[table_id] = {
            "file": filename,
            "exists": path.exists(),
            "row_count": int(len(df)),
            "columns": list(df.columns),
        }

    result = {
        "source_type": "excel_reports",
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "data_dir": str(base),
        "requested_tables": selected_tables,
        "profile": profile,
        "warnings": warnings,
        "tables": tables,
    }

    output = Path(output_json)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "status": "success",
        "source_json": str(output),
        "source_type": result["source_type"],
        "table_count": len(tables),
        "warnings": warnings,
        "profile": profile,
    }


@tool("excel_report_reader")
def excel_report_reader_tool(data_dir: str, output_json: str, requested_tables: Optional[list[str]] = None) -> dict:
    """Read manufacturing Excel reports and write a standard source_json data package."""
    return read_excel_reports(data_dir=data_dir, output_json=output_json, requested_tables=requested_tables)
