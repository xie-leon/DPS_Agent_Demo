#!/usr/bin/env python3
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from skills.oee_insight_writer.scripts.oee_report_writer import write_low_oee_downtime_report, write_oee_report
from skills.oee_reasoning_engine.scripts.low_oee_downtime_analysis import run_low_oee_downtime_analysis
from skills.oee_reasoning_engine.scripts.oee_reasoning_engine import run_oee_reasoning_analysis
from tools.excel_report_reader.tool_impl import excel_report_reader_tool


class OEEWorkflowState(TypedDict, total=False):
    capability: str
    data_source: Literal["excel", "source_json"]
    data_dir: str
    source_json: str
    policy: str
    output_dir: str
    start: str
    end: str
    equipment: str
    work_order: str
    requested_tables: list[str]
    reasoning_json: str
    reasoning_report: str
    report_markdown: str
    report_html: str
    report_profile: dict[str, Any]
    result: dict[str, Any]
    status: str
    error: str
    events: list[dict[str, Any]]


ROOT = Path(__file__).resolve().parents[1]


def _event(state: OEEWorkflowState, node: str, message: str, output: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    events = list(state.get("events", []))
    events.append(
        {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "node": node,
            "message": message,
            "output": output or {},
        }
    )
    return events


def _path(value: str | None, default: str) -> Path:
    return ROOT / (value or default)


def _html_preview(value: str, limit: int = 2000) -> dict[str, Any]:
    return {
        "chars": len(value),
        "preview": value[:limit] + ("..." if len(value) > limit else ""),
    }


def initialize(state: OEEWorkflowState) -> OEEWorkflowState:
    output_dir = _path(state.get("output_dir"), "outputs/oee_langgraph")
    output_dir.mkdir(parents=True, exist_ok=True)
    next_state = {
        **state,
        "data_source": state.get("data_source", "excel"),
        "data_dir": state.get("data_dir", "素材文件"),
        "policy": state.get("policy", "config/oee_policy.default.json"),
        "output_dir": str(output_dir.relative_to(ROOT)),
    }
    return {
        **next_state,
        "events": _event(
            state,
            "initialize",
            "初始化 LangGraph OEE 工作流。",
            {
                "节点实际输出": {
                    "data_source": next_state["data_source"],
                    "data_dir": next_state["data_dir"],
                    "policy": next_state["policy"],
                    "output_dir": next_state["output_dir"],
                    "requested_tables": next_state.get("requested_tables", ["work_order"]),
                    "filters": {
                        "equipment": next_state.get("equipment") or "",
                        "start": next_state.get("start") or "",
                        "end": next_state.get("end") or "",
                        "work_order": next_state.get("work_order") or "",
                    },
                },
            },
        ),
    }


def route_data_source(state: OEEWorkflowState) -> str:
    return "read_excel_source" if state.get("data_source") == "excel" else "use_existing_source"


def route_analysis(state: OEEWorkflowState) -> str:
    if state.get("capability") == "low_oee_downtime":
        return "run_low_oee_downtime"
    return "run_oee_reasoning"


def read_excel_source(state: OEEWorkflowState) -> OEEWorkflowState:
    output_dir = _path(state.get("output_dir"), "outputs/oee_langgraph")
    source_json = output_dir / "tool_data" / "excel_reports.json"
    tool_result = excel_report_reader_tool.invoke(
        {
            "data_dir": state.get("data_dir", "素材文件"),
            "output_json": str(source_json.relative_to(ROOT)),
            "requested_tables": state.get("requested_tables", ["work_order"]),
        }
    )
    return {
        **state,
        "source_json": tool_result["source_json"],
        "events": _event(
            state,
            "read_excel_source",
            "已读取 OEE 损失报告所需工单统计表，并生成标准 source_json。",
            {
                "节点实际输出": {
                    "source_json": tool_result["source_json"],
                },
                "tool_result": tool_result,
            },
        ),
    }


def use_existing_source(state: OEEWorkflowState) -> OEEWorkflowState:
    if not state.get("source_json"):
        raise ValueError("data_source=source_json 时必须提供 source_json。")
    return {
        **state,
        "events": _event(
            state,
            "use_existing_source",
            "使用外部传入的标准 source_json。",
            {
                "节点实际输出": {
                    "source_json": state.get("source_json"),
                }
            },
        ),
    }


def run_oee_reasoning(state: OEEWorkflowState) -> OEEWorkflowState:
    analysis = run_oee_reasoning_analysis(
        policy_file=state.get("policy", "config/oee_policy.default.json"),
        source_json=state["source_json"],
        start=state.get("start"),
        end=state.get("end"),
        equipment=state.get("equipment"),
        work_order=state.get("work_order"),
    )
    result = analysis["result"]
    return {
        **state,
        "result": result,
        "events": _event(
            state,
            "run_oee_reasoning",
            "已在内存中完成 OEE 结构化推理。",
            {
                "节点实际输出": {
                    "result": result,
                }
            },
        ),
    }


def run_low_oee_downtime(state: OEEWorkflowState) -> OEEWorkflowState:
    analysis = run_low_oee_downtime_analysis(
        policy_file=state.get("policy", "config/oee_policy.default.json"),
        source_json=state["source_json"],
        start=state.get("start"),
        end=state.get("end"),
        equipment=state.get("equipment"),
        work_order=state.get("work_order"),
    )
    result = analysis["result"]
    return {
        **state,
        "result": result,
        "events": _event(
            state,
            "run_low_oee_downtime",
            "已完成通过审核但低于85% OEE工单的停机影响分析。",
            {
                "节点实际输出": {
                    "result": result,
                }
            },
        ),
    }


def write_oee_report_node(state: OEEWorkflowState) -> OEEWorkflowState:
    report = write_oee_report(state["result"])
    return {
        **state,
        "report_markdown": report["report_markdown"],
        "report_html": report["report_html"],
        "report_profile": report["report_profile"],
        "events": _event(
            state,
            "write_oee_report",
            "已根据结构化结果编写浏览器报告。",
            {
                "节点实际输出": {
                    "report_markdown": report["report_markdown"],
                    "report_profile": report["report_profile"],
                    "report_html": _html_preview(report["report_html"]),
                }
            },
        ),
    }


def write_low_oee_downtime_report_node(state: OEEWorkflowState) -> OEEWorkflowState:
    report = write_low_oee_downtime_report(state["result"])
    return {
        **state,
        "report_markdown": report["report_markdown"],
        "report_html": report["report_html"],
        "report_profile": report["report_profile"],
        "events": _event(
            state,
            "write_low_oee_downtime_report",
            "已根据低OEE停机影响结果编写浏览器报告。",
            {
                "节点实际输出": {
                    "report_markdown": report["report_markdown"],
                    "report_profile": report["report_profile"],
                    "report_html": _html_preview(report["report_html"]),
                }
            },
        ),
    }


def load_outputs(state: OEEWorkflowState) -> OEEWorkflowState:
    return {
        **state,
        "status": "success",
        "events": _event(
            state,
            "load_outputs",
            "已将内存报告返回给浏览器。",
            {
                "节点实际输出": {
                    "status": "success",
                    "browser_payload": {
                        "report_markdown": state.get("report_markdown", ""),
                        "report_html": _html_preview(state.get("report_html", "")),
                        "result_keys": list(state.get("result", {}).keys()),
                        "paths": {
                            "source_json": state.get("source_json", ""),
                            "reasoning_json": "",
                            "reasoning_report": "",
                        },
                    },
                },
            },
        ),
    }


def build_graph():
    graph = StateGraph(OEEWorkflowState)
    graph.add_node("initialize", initialize)
    graph.add_node("read_excel_source", read_excel_source)
    graph.add_node("use_existing_source", use_existing_source)
    graph.add_node("run_oee_reasoning", run_oee_reasoning)
    graph.add_node("run_low_oee_downtime", run_low_oee_downtime)
    graph.add_node("write_oee_report", write_oee_report_node)
    graph.add_node("write_low_oee_downtime_report", write_low_oee_downtime_report_node)
    graph.add_node("load_outputs", load_outputs)

    graph.add_edge(START, "initialize")
    graph.add_conditional_edges(
        "initialize",
        route_data_source,
        {
            "read_excel_source": "read_excel_source",
            "use_existing_source": "use_existing_source",
        },
    )
    graph.add_conditional_edges(
        "read_excel_source",
        route_analysis,
        {
            "run_oee_reasoning": "run_oee_reasoning",
            "run_low_oee_downtime": "run_low_oee_downtime",
        },
    )
    graph.add_conditional_edges(
        "use_existing_source",
        route_analysis,
        {
            "run_oee_reasoning": "run_oee_reasoning",
            "run_low_oee_downtime": "run_low_oee_downtime",
        },
    )
    graph.add_edge("run_oee_reasoning", "write_oee_report")
    graph.add_edge("run_low_oee_downtime", "write_low_oee_downtime_report")
    graph.add_edge("write_oee_report", "load_outputs")
    graph.add_edge("write_low_oee_downtime_report", "load_outputs")
    graph.add_edge("load_outputs", END)
    return graph.compile()


def run_workflow(input_state: dict[str, Any]) -> OEEWorkflowState:
    app = build_graph()
    return app.invoke(input_state)
