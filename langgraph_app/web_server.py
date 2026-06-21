#!/usr/bin/env python3
import html
import json
import os
from json import JSONDecodeError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from common.config import get_int_env
from langgraph_app.oee_graph import ROOT, run_workflow


DEFAULT_OUTPUT_DIR = "outputs/oee_langgraph"
PORT = get_int_env("OEE_WEB_PORT", 8765)


class OEEHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def markdown_to_html(markdown: str) -> str:
    lines = []
    in_list = False
    for raw in markdown.splitlines():
        line = raw.rstrip()
        if not line:
            if in_list:
                lines.append("</ul>")
                in_list = False
            continue
        escaped = html.escape(line)
        if line.startswith("### "):
            if in_list:
                lines.append("</ul>")
                in_list = False
            lines.append(f"<h3>{html.escape(line[4:])}</h3>")
        elif line.startswith("## "):
            if in_list:
                lines.append("</ul>")
                in_list = False
            lines.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("# "):
            if in_list:
                lines.append("</ul>")
                in_list = False
            lines.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.startswith("- "):
            if not in_list:
                lines.append("<ul>")
                in_list = True
            lines.append(f"<li>{html.escape(line[2:])}</li>")
        else:
            if in_list:
                lines.append("</ul>")
                in_list = False
            lines.append(f"<p>{escaped}</p>")
    if in_list:
        lines.append("</ul>")
    return "\n".join(lines)


def latest_payload(output_dir: str = DEFAULT_OUTPUT_DIR) -> dict:
    source_path = ROOT / output_dir / "tool_data" / "excel_reports.json"
    return {
        "report_markdown": "",
        "report_html": "",
        "result": {},
        "paths": {
            "source_json": str(source_path.relative_to(ROOT)) if source_path.exists() else "",
            "reasoning_json": "",
            "reasoning_report": "",
        },
    }


def payload_from_state(final_state: dict) -> dict:
    report = final_state.get("report_markdown", "")
    report_html = final_state.get("report_html", "")
    return {
        "report_markdown": report,
        "report_html": report_html or (markdown_to_html(report) if report else ""),
        "result": final_state.get("result", {}),
        "paths": {
            "source_json": final_state.get("source_json", ""),
            "reasoning_json": "",
            "reasoning_report": "",
        },
        "events": final_state.get("events", []),
        "status": final_state.get("status", "success"),
    }


def run_capability(payload: dict) -> dict:
    capability = payload.get("capability", "oee_loss_report")
    if capability not in {"oee_loss_report", "low_oee_downtime"}:
        raise ValueError(f"未知应用能力：{capability}")
    requested_tables = ["work_order", "state_log"] if capability == "low_oee_downtime" else ["work_order"]
    state = {
        "capability": capability,
        "data_source": payload.get("data_source", "excel"),
        "data_dir": payload.get("data_dir", "素材文件"),
        "source_json": payload.get("source_json", ""),
        "policy": payload.get("policy", "config/oee_policy.default.json"),
        "output_dir": payload.get("output_dir", DEFAULT_OUTPUT_DIR),
        "requested_tables": requested_tables,
        "start": payload.get("start", ""),
        "end": payload.get("end", ""),
        "equipment": payload.get("equipment", ""),
        "work_order": payload.get("work_order", ""),
    }
    return payload_from_state(run_workflow(state))


PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>制造运营能力工作台</title>
  <style>
    :root { color-scheme: light; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
    body { margin: 0; background: #f6f7f9; color: #18212f; min-height: 100vh; overflow: auto; }
    .app { display: grid; grid-template-columns: 280px minmax(0, 1fr); min-height: 100vh; min-width: 0; }
    aside { background: #101827; color: #d7deea; padding: 18px 14px; border-right: 1px solid #233049; }
    .brand { font-size: 18px; font-weight: 700; margin: 4px 8px 18px; color: #fff; }
    .nav-title { font-size: 12px; color: #91a0b8; margin: 18px 8px 8px; }
    .capability { width: 100%; text-align: left; border: 1px solid transparent; background: transparent; color: #d7deea; padding: 11px 12px; border-radius: 6px; cursor: pointer; font-size: 14px; }
    .capability.active { background: #1f6feb; color: #fff; }
    .capability .name { display: block; font-weight: 650; }
    .capability .desc { display: block; margin-top: 4px; font-size: 12px; color: inherit; opacity: .78; line-height: 1.35; }
    main { box-sizing: border-box; min-width: 0; display: grid; grid-template-rows: auto auto; gap: 14px; padding: 16px; overflow: visible; }
    .panel { box-sizing: border-box; min-width: 0; background: #fff; border: 1px solid #dfe3ea; border-radius: 8px; padding: 16px; }
    .input-panel { overflow: visible; }
    .report-panel { min-height: 0; overflow: visible; }
    .section-head { display: flex; align-items: center; justify-content: space-between; gap: 14px; margin-bottom: 12px; flex-wrap: wrap; }
    h1 { margin: 0; font-size: 22px; }
    h2 { margin: 0; font-size: 16px; }
    .muted { color: #647084; font-size: 13px; }
    .capability-logic { display: grid; grid-template-columns: minmax(220px, .85fr) minmax(320px, 1.15fr); gap: 12px; margin: 10px 0 4px; }
    .logic-block { border: 1px solid #dfe6ef; border-radius: 8px; background: #fbfcfe; padding: 12px; min-width: 0; }
    .logic-block h2 { font-size: 14px; margin: 0 0 8px; color: #263247; }
    .logic-block p { margin: 0; color: #4f5f75; font-size: 13px; line-height: 1.55; }
    .logic-list { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; }
    .logic-list li { color: #4f5f75; font-size: 13px; line-height: 1.45; }
    .logic-list strong { color: #263247; }
    .form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; align-items: end; }
    label { display: block; font-size: 13px; color: #536071; margin: 14px 0 6px; }
    input, select { box-sizing: border-box; width: 100%; padding: 10px 11px; border: 1px solid #cbd3df; border-radius: 6px; font-size: 14px; }
    button { padding: 11px 14px; border: 0; border-radius: 6px; background: #1f6feb; color: #fff; font-weight: 650; cursor: pointer; }
    button:disabled { background: #93a4bd; cursor: wait; }
    .status { font-size: 13px; color: #536071; line-height: 1.5; white-space: pre-wrap; }
    .paths { font-size: 12px; line-height: 1.7; background: #f6f7f9; border-radius: 6px; padding: 10px; overflow-wrap: anywhere; margin-top: 10px; }
    .flow-wrap { min-width: 0; margin-top: 12px; border: 1px solid #e4e8ef; border-radius: 8px; padding: 12px; background: #fbfcfe; overflow: hidden; }
    .flow-title { font-size: 13px; font-weight: 700; color: #303b4d; margin-bottom: 10px; }
    .flow { width: 100%; max-width: 100%; min-width: 0; display: flex; align-items: stretch; gap: 8px; overflow-x: auto; padding-bottom: 2px; }
    .flow-branch { display: flex; gap: 8px; min-width: 428px; }
    .flow-node { width: 210px; min-width: 210px; border: 1px solid #cbd3df; background: #fff; border-radius: 8px; padding: 9px 10px; }
    .flow-node .node-name { display: block; font-size: 13px; font-weight: 700; color: #263247; }
    .flow-node .node-desc { display: block; margin-top: 3px; font-size: 11px; color: #66758a; line-height: 1.35; }
    .flow-node.done { border-color: #1f6feb; background: #eff6ff; }
    .flow-node.done .node-name { color: #154fa8; }
    .flow-node.skipped { opacity: .58; }
    .node-event { margin-top: 8px; border-top: 1px solid #dbe5f1; padding-top: 7px; font-size: 11px; color: #4f5f75; line-height: 1.45; }
    .node-event .node-time { color: #718199; }
    .node-event details { margin-top: 6px; }
    .node-event summary { cursor: pointer; font-weight: 650; color: #284c7f; }
    .node-output { box-sizing: border-box; max-height: 180px; overflow: auto; margin: 6px 0 0; padding: 8px; border-radius: 6px; background: #f8fafc; border: 1px solid #dde5ef; color: #263247; font-size: 11px; line-height: 1.45; white-space: pre-wrap; overflow-wrap: anywhere; }
    .node-output-action { display: inline-flex; align-items: center; justify-content: center; margin-top: 7px; padding: 6px 8px; border-radius: 5px; background: #e8f1ff; color: #1959ad; font-size: 11px; font-weight: 700; }
    .output-modal-backdrop { position: fixed; inset: 0; z-index: 50; display: none; align-items: center; justify-content: center; padding: 24px; background: rgba(15, 23, 42, .48); }
    .output-modal-backdrop.open { display: flex; }
    .output-modal { box-sizing: border-box; width: min(1120px, 96vw); height: min(760px, 88vh); display: grid; grid-template-rows: auto minmax(0, 1fr); background: #fff; border-radius: 8px; border: 1px solid #cbd5e1; box-shadow: 0 24px 80px rgba(15, 23, 42, .28); overflow: hidden; }
    .output-modal-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 14px; border-bottom: 1px solid #e2e8f0; }
    .output-modal-title { min-width: 0; font-size: 14px; font-weight: 750; color: #1f2937; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .output-modal-close { flex: 0 0 auto; padding: 7px 9px; background: #eef2f7; color: #334155; }
    .output-modal-body { margin: 0; padding: 14px; overflow: auto; background: #0f172a; color: #dbeafe; font-size: 12px; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; }
    .flow-arrow { display: flex; align-items: center; color: #7d8ca3; font-weight: 700; flex: 0 0 auto; }
    #report { max-width: 1120px; min-width: 0; }
    #report h1 { font-size: 26px; margin: 0 0 16px; }
    #report h2 { font-size: 19px; margin: 22px 0 10px; padding-top: 10px; border-top: 1px solid #edf0f4; }
    #report h3 { font-size: 16px; margin: 18px 0 8px; }
    #report ul { padding-left: 20px; }
    #report li { margin: 7px 0; line-height: 1.55; }
    #report p { line-height: 1.55; }
    .oee-audit-report { max-width: 1280px; }
    .oee-audit-report h1 { font-size: 24px; margin: 0 0 14px; }
    .audit-summary { display: grid; grid-template-columns: repeat(3, minmax(120px, 1fr)); gap: 10px; margin-bottom: 14px; }
    .summary-item { border: 1px solid #dfe6ef; border-radius: 8px; padding: 10px 12px; background: #f8fafc; }
    .summary-label { display: block; color: #607086; font-size: 12px; margin-bottom: 4px; }
    .summary-item strong { display: inline-block; font-size: 24px; margin-right: 8px; color: #1e293b; }
    .summary-item.pass strong, .summary-item.pass span:last-child { color: #15803d; }
    .summary-item.fail strong, .summary-item.fail span:last-child { color: #b91c1c; }
    .chart-grid { display: grid; grid-template-columns: minmax(280px, .85fr) minmax(420px, 1.35fr); gap: 14px; align-items: stretch; }
    .chart-card { border: 1px solid #dfe6ef; border-radius: 8px; padding: 14px; background: #fff; min-width: 0; }
    .chart-card h2 { margin: 0 0 12px; font-size: 16px; color: #243145; }
    .pie-layout { display: grid; grid-template-columns: 220px minmax(160px, 1fr); align-items: center; gap: 14px; }
    .pie-chart { width: 220px; aspect-ratio: 1; border-radius: 50%; display: grid; place-items: center; box-shadow: inset 0 0 0 1px rgba(15, 23, 42, .08); }
    .pie-hole { width: 116px; aspect-ratio: 1; border-radius: 50%; background: #fff; display: grid; place-items: center; align-content: center; box-shadow: 0 0 0 1px #e5eaf1; }
    .pie-hole strong { font-size: 24px; color: #15803d; line-height: 1; }
    .pie-hole span { font-size: 12px; color: #647084; margin-top: 5px; }
    .legend { display: grid; gap: 8px; font-size: 13px; color: #435066; }
    .legend-swatch { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 7px; vertical-align: -1px; }
    .legend-swatch.pass { background: #16a34a; }
    .legend-swatch.fail { background: #dc2626; }
    .bar-list { display: grid; gap: 8px; padding-right: 4px; }
    .bar-row { display: grid; grid-template-columns: minmax(92px, 150px) minmax(180px, 1fr) 76px; gap: 10px; align-items: center; }
    .bar-label { font-size: 12px; color: #334155; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
    .bar-track { height: 18px; display: flex; overflow: hidden; border-radius: 5px; background: #edf2f7; box-shadow: inset 0 0 0 1px #dde5ef; }
    .bar-pass { height: 100%; background: #16a34a; min-width: 0; }
    .bar-fail { height: 100%; background: #dc2626; min-width: 0; }
    .bar-value { text-align: right; font-size: 12px; color: #647084; }
    .bar-value strong { display: block; color: #15803d; font-size: 13px; line-height: 1.1; }
    .bar-value span { display: block; margin-top: 1px; }
    .audit-fail-card { margin-top: 14px; }
    .audit-rule-note { margin: -4px 0 12px; color: #647084; font-size: 13px; line-height: 1.5; }
    .indicator-list { display: grid; gap: 10px; }
    .indicator-row { display: grid; grid-template-columns: minmax(160px, 220px) minmax(220px, 1fr) 86px; gap: 12px; align-items: center; }
    .indicator-label { font-size: 13px; color: #263247; font-weight: 650; }
    .indicator-label span { display: block; margin-top: 2px; color: #647084; font-size: 11px; font-weight: 400; }
    .indicator-track { height: 20px; border-radius: 6px; background: #f1f5f9; overflow: hidden; box-shadow: inset 0 0 0 1px #dde5ef; }
    .indicator-fill { height: 100%; background: #dc2626; }
    .indicator-value { text-align: right; font-size: 12px; color: #647084; }
    .indicator-value strong { display: block; color: #b91c1c; font-size: 14px; line-height: 1.1; }
    .indicator-value span { display: block; margin-top: 1px; }
    .downtime-device-drill { display: grid; grid-template-columns: minmax(220px, 320px) minmax(420px, 1fr); gap: 14px; align-items: stretch; }
    .downtime-device-list { display: grid; gap: 8px; align-content: start; max-height: 520px; overflow: auto; padding-right: 4px; }
    .downtime-device-button { width: 100%; display: grid; gap: 4px; text-align: left; padding: 10px 11px; border: 1px solid #d8e0ea; border-radius: 8px; background: #fbfcfe; color: #263247; cursor: pointer; }
    .downtime-device-button.active { border-color: #1f6feb; background: #eff6ff; color: #154fa8; }
    .downtime-device-name { font-size: 13px; font-weight: 750; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .downtime-device-meta { font-size: 12px; color: #647084; line-height: 1.35; }
    .downtime-reason-panels { min-width: 0; border: 1px solid #e0e7ef; border-radius: 8px; background: #fbfcfe; padding: 12px; }
    .downtime-reason-panel { display: none; }
    .downtime-reason-panel.active { display: block; }
    .downtime-reason-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
    .downtime-reason-head strong { font-size: 16px; color: #1f2937; }
    .downtime-reason-head span { color: #647084; font-size: 12px; }
    .downtime-detail-section + .downtime-detail-section { margin-top: 16px; padding-top: 14px; border-top: 1px solid #e2e8f0; }
    .downtime-detail-section h3 { margin: 0 0 10px; padding: 0; border: 0; font-size: 14px; color: #334155; }
    .reason-list { display: grid; gap: 10px; }
    .reason-row { display: grid; grid-template-columns: minmax(180px, 260px) minmax(220px, 1fr) 104px; gap: 12px; align-items: center; }
    .reason-label { min-width: 0; color: #263247; font-size: 13px; font-weight: 650; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .reason-label span { display: block; margin-top: 2px; color: #647084; font-size: 11px; font-weight: 400; }
    .reason-track { height: 20px; border-radius: 6px; background: #f1f5f9; overflow: hidden; box-shadow: inset 0 0 0 1px #dde5ef; }
    .reason-fill { height: 100%; background: #1f6feb; }
    .reason-value { text-align: right; font-size: 12px; color: #647084; }
    .reason-value strong { display: block; color: #154fa8; font-size: 14px; line-height: 1.1; }
    .reason-value span { display: block; margin-top: 1px; }
    .audit-insight-card { margin-top: 14px; }
    .insight-note { display: inline-block; margin-bottom: 10px; padding: 5px 8px; border-radius: 5px; background: #eef6ff; color: #315273; font-size: 12px; line-height: 1.45; }
    .insight-summary { margin: 0 0 12px; color: #263247; font-weight: 650; line-height: 1.55; }
    .insight-category { border: 1px solid #e1e7ef; border-radius: 8px; padding: 12px; margin-top: 10px; background: #fbfcfe; }
    .insight-category h3 { margin: 0 0 6px; font-size: 15px; color: #1f2937; }
    .insight-evidence { margin: 0 0 10px; color: #526174; font-size: 13px; line-height: 1.5; }
    .insight-columns { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
    .insight-columns h4, .priority-actions h3 { margin: 0 0 6px; font-size: 13px; color: #334155; }
    .insight-columns ul, .priority-actions ul { margin: 0; padding-left: 18px; }
    .insight-columns li, .priority-actions li { margin: 5px 0; line-height: 1.48; color: #435066; font-size: 13px; }
    .priority-actions { margin-top: 12px; padding-top: 12px; border-top: 1px solid #e5ebf2; }
    .low-oee-table-wrap { overflow: auto; border: 1px solid #e2e8f0; border-radius: 8px; }
    .low-oee-table { width: 100%; border-collapse: collapse; font-size: 12px; min-width: 760px; }
    .device-order-table { min-width: 640px; }
    .low-oee-table th, .low-oee-table td { padding: 8px 9px; border-bottom: 1px solid #e5ebf2; text-align: left; vertical-align: top; }
    .low-oee-table th { background: #f8fafc; color: #334155; font-weight: 750; position: sticky; top: 0; }
    .low-oee-table td { color: #46566d; }
    .empty-chart { color: #647084; font-size: 13px; padding: 18px; background: #f8fafc; border-radius: 8px; }
    @media (max-width: 980px) {
      body { overflow: auto; height: auto; }
      .app { grid-template-columns: minmax(0, 1fr); height: auto; width: 100%; overflow-x: hidden; }
      aside { border-right: 0; }
      main { height: auto; display: grid; grid-template-rows: auto auto; overflow: visible; }
      .form-grid { grid-template-columns: 1fr; }
      .capability-logic { grid-template-columns: 1fr; }
      .audit-summary, .chart-grid, .pie-layout { grid-template-columns: 1fr; }
      .pie-chart { width: min(220px, 100%); justify-self: center; }
      .bar-row, .indicator-row { grid-template-columns: 1fr; gap: 4px; }
      .bar-value, .indicator-value { text-align: left; }
      .downtime-device-drill { grid-template-columns: 1fr; }
      .downtime-device-list { max-height: none; }
      .downtime-reason-head { display: grid; }
      .reason-row { grid-template-columns: 1fr; gap: 4px; }
      .reason-value { text-align: left; }
      .insight-columns { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <div class="app">
    <aside>
      <div class="brand">制造运营辅助系统</div>
      <div class="nav-title">应用能力</div>
      <button class="capability active" data-capability="oee_loss_report">
        <span class="name">OEE 损失报告</span>
        <span class="desc">基于工单统计表识别 OEE 偏差、分布和未达标原因</span>
      </button>
      <button class="capability" data-capability="low_oee_downtime">
        <span class="name">低OEE停机分析</span>
        <span class="desc">对通过审核但 OEE 低于85%的工单分析合并停机原因</span>
      </button>
    </aside>
    <main>
      <section class="panel input-panel">
        <div class="section-head">
          <div>
            <h1 id="capabilityTitle">OEE 损失报告</h1>
            <div class="muted" id="capabilityDescription">基于源系统 OEE 字段生成损失分析报告。</div>
          </div>
          <button id="runBtn" type="submit" form="runForm">运行</button>
        </div>
        <div class="capability-logic" id="capabilityLogic"></div>
        <form id="runForm">
          <div class="form-grid" id="inputFields"></div>
        </form>
        <div class="flow-wrap">
          <div class="flow-title">LangGraph 调度流程图</div>
          <div id="flow" class="flow"></div>
        </div>
        <div id="status" class="status">请选择左侧应用能力并填写输入。</div>
        <div id="paths" class="paths">数据包尚未生成。</div>
      </section>
      <section class="panel report-panel">
        <div class="section-head">
          <div>
            <h2>输出报告</h2>
            <div class="muted">报告仅在浏览器中展示，不落本地文件。</div>
          </div>
        </div>
        <div id="report">暂无报告，点击右上角“运行”。</div>
      </section>
    </main>
  </div>
  <div class="output-modal-backdrop" id="outputModal" aria-hidden="true">
    <div class="output-modal" role="dialog" aria-modal="true" aria-labelledby="outputModalTitle">
      <div class="output-modal-head">
        <div class="output-modal-title" id="outputModalTitle">节点实际输出</div>
        <button class="output-modal-close" type="button" id="outputModalClose">关闭</button>
      </div>
      <pre class="output-modal-body" id="outputModalBody"></pre>
    </div>
  </div>
  <script>
    const capabilities = {
      oee_loss_report: {
        title: 'OEE 损失报告',
        description: '仅读取设备生产工单统计报表，基于源系统 OEE 字段生成损失分析报告。',
        logic: {
          goal: '快速审核工单级 OEE 结果是否处在可信业务范围内，识别需要制造、设备、质量团队进一步复核的异常工单和重点设备。',
          rules: [
            ['OEE边界', '源系统工单 OEE 应在 0%～100% 范围内。'],
            ['产出率边界', '工单产出率合理范围为 80%～120%。'],
            ['可动率边界', '工单可动率合理范围为 0%～100%。'],
            ['良率边界', '工单良率合理范围为 0%～100%。'],
            ['审核结论', '任一指标越界即判定该工单未通过 OEE 复核，并作为业务异常信号进入洞察分析。']
          ]
        },
        endpoint: '/api/run',
        fields: [
          { name: 'data_source', label: '数据源', type: 'select', value: 'excel', options: [['excel', 'Excel 报表'], ['source_json', '已有 source_json']] },
          { name: 'data_dir', label: 'Excel 目录', type: 'text', value: '素材文件' },
          { name: 'source_json', label: 'source_json', type: 'text', placeholder: 'outputs/oee_langgraph/tool_data/excel_reports.json' },
          { name: 'equipment', label: '设备', type: 'text', placeholder: '例如：凸焊-4#' },
          { name: 'start', label: '开始时间', type: 'text', placeholder: '2026-06-01 00:00:00' },
          { name: 'end', label: '结束时间', type: 'text', placeholder: '2026-06-15 23:59:59' }
        ]
      },
      low_oee_downtime: {
        title: '低OEE停机分析',
        description: '读取工单统计表和设备停机明细，分析通过审核但 OEE 低于85%的工单停机影响。',
        logic: {
          goal: '在排除 OEE 审核异常后，聚焦 OEE 低于85%的有效工单，识别低OEE主要发生在哪些设备，以及合并后的一级/二级停机原因造成的影响。',
          rules: [
            ['前置审核', '先按 OEE、产出率、可动率、良率边界完成工单 OEE 审核。'],
            ['分析对象', '只分析通过 OEE 审核且工单 OEE 低于85%的生产工单。'],
            ['数据来源', '读取设备生产工单统计报表和设备停机明细。'],
            ['停机归因', '按工单设备和生产时间窗口匹配停机记录，将一级停机和二级停机合并为一个停机原因。'],
            ['输出重点', '左侧展示低OEE发生设备，选中设备后右侧展示该设备影响最大的停机原因列表。']
          ]
        },
        endpoint: '/api/run',
        fields: [
          { name: 'data_source', label: '数据源', type: 'select', value: 'excel', options: [['excel', 'Excel 报表'], ['source_json', '已有 source_json']] },
          { name: 'data_dir', label: 'Excel 目录', type: 'text', value: '素材文件' },
          { name: 'source_json', label: 'source_json', type: 'text', placeholder: 'outputs/oee_langgraph/tool_data/excel_reports.json' },
          { name: 'equipment', label: '设备', type: 'text', placeholder: '例如：凸焊-4#' },
          { name: 'start', label: '开始时间', type: 'text', placeholder: '2026-06-01 00:00:00' },
          { name: 'end', label: '结束时间', type: 'text', placeholder: '2026-06-15 23:59:59' }
        ]
      }
    };

    let selectedCapability = 'oee_loss_report';
    const flowNodes = [
      { id: 'START', name: 'START', desc: '开始' },
      { id: 'initialize', name: 'initialize', desc: '初始化参数' },
      { id: 'read_excel_source', name: 'read_excel_source', desc: '读取工单统计表' },
      { id: 'use_existing_source', name: 'use_existing_source', desc: '使用已有数据包' },
      { id: 'run_oee_reasoning', name: 'run_oee_reasoning', desc: '输出结构化结果' },
      { id: 'run_low_oee_downtime', name: 'run_low_oee_downtime', desc: '分析低OEE停机影响' },
      { id: 'write_oee_report', name: 'write_oee_report', desc: '编写输出报告' },
      { id: 'write_low_oee_downtime_report', name: 'write_low_oee_downtime_report', desc: '编写停机影响报告' },
      { id: 'load_outputs', name: 'load_outputs', desc: '返回内存报告' },
      { id: 'END', name: 'END', desc: '结束' }
    ];
    const form = document.getElementById('runForm');
    const btn = document.getElementById('runBtn');
    const statusEl = document.getElementById('status');
    const reportEl = document.getElementById('report');
    const pathsEl = document.getElementById('paths');
    const fieldsEl = document.getElementById('inputFields');
    const flowEl = document.getElementById('flow');
    const titleEl = document.getElementById('capabilityTitle');
    const descriptionEl = document.getElementById('capabilityDescription');
    const logicEl = document.getElementById('capabilityLogic');
    const outputModal = document.getElementById('outputModal');
    const outputModalTitle = document.getElementById('outputModalTitle');
    const outputModalBody = document.getElementById('outputModalBody');
    const outputModalClose = document.getElementById('outputModalClose');
    let latestFlowEvents = [];

    function escapeHtml(value) {
      return String(value)
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;')
        .replaceAll("'", '&#039;');
    }

    function previewText(value, limit = 900) {
      if (value.length <= limit) return value;
      return `${value.slice(0, limit)}\\n...\\n内容较多，请点击“查看完整输出”。`;
    }

    function flowNodeHtml(node, eventByNode, hasRun) {
      const event = eventByNode.get(node.id);
      const done = Boolean(event) || ((node.id === 'START' || node.id === 'END') && hasRun);
      const skipped = hasRun && !done;
      const output = event ? JSON.stringify(event.output || {}, null, 2) : '';
      const hasLargeOutput = output.length > 900;
      const eventHtml = event
        ? `<div class="node-event">
            <div class="node-time">${escapeHtml(event.time || '')}</div>
            <div>${escapeHtml(event.message || '')}</div>
            <details open>
              <summary>实际输出内容</summary>
              <pre class="node-output">${escapeHtml(previewText(output || '无输出'))}</pre>
              ${hasLargeOutput ? `<button class="node-output-action" type="button" data-event-index="${event.index}">查看完整输出</button>` : ''}
            </details>
          </div>`
        : (skipped ? '<div class="node-event">本次未执行</div>' : '');
      return `<div class="flow-node ${done ? 'done' : ''} ${skipped ? 'skipped' : ''}">
        <span class="node-name">${escapeHtml(node.name)}</span>
        <span class="node-desc">${escapeHtml(node.desc)}</span>
        ${eventHtml}
      </div>`;
    }

    function renderFlow(events = []) {
      latestFlowEvents = events;
      const eventByNode = new Map(events.map((event, index) => [event.node, { ...event, index }]));
      const hasRun = events.length > 0;
      const node = id => flowNodes.find(item => item.id === id);
      flowEl.innerHTML = [
        flowNodeHtml(node('START'), eventByNode, hasRun),
        '<span class="flow-arrow">→</span>',
        flowNodeHtml(node('initialize'), eventByNode, hasRun),
        '<span class="flow-arrow">→</span>',
        `<div class="flow-branch">
          ${flowNodeHtml(node('read_excel_source'), eventByNode, hasRun)}
          ${flowNodeHtml(node('use_existing_source'), eventByNode, hasRun)}
        </div>`,
        '<span class="flow-arrow">→</span>',
        `<div class="flow-branch">
          ${flowNodeHtml(node('run_oee_reasoning'), eventByNode, hasRun)}
          ${flowNodeHtml(node('run_low_oee_downtime'), eventByNode, hasRun)}
        </div>`,
        '<span class="flow-arrow">→</span>',
        `<div class="flow-branch">
          ${flowNodeHtml(node('write_oee_report'), eventByNode, hasRun)}
          ${flowNodeHtml(node('write_low_oee_downtime_report'), eventByNode, hasRun)}
        </div>`,
        '<span class="flow-arrow">→</span>',
        flowNodeHtml(node('load_outputs'), eventByNode, hasRun),
        '<span class="flow-arrow">→</span>',
        flowNodeHtml(node('END'), eventByNode, hasRun)
      ].join('');
    }

    function openOutputModal(eventIndex) {
      const event = latestFlowEvents[eventIndex];
      if (!event) return;
      outputModalTitle.textContent = `${event.node} 实际输出`;
      outputModalBody.textContent = JSON.stringify(event.output || {}, null, 2) || '无输出';
      outputModal.classList.add('open');
      outputModal.setAttribute('aria-hidden', 'false');
    }

    function closeOutputModal() {
      outputModal.classList.remove('open');
      outputModal.setAttribute('aria-hidden', 'true');
      outputModalBody.textContent = '';
    }

    flowEl.addEventListener('click', (event) => {
      const button = event.target.closest('.node-output-action');
      if (!button) return;
      openOutputModal(Number(button.dataset.eventIndex));
    });

    outputModalClose.addEventListener('click', closeOutputModal);
    outputModal.addEventListener('click', (event) => {
      if (event.target === outputModal) closeOutputModal();
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') closeOutputModal();
    });

    function renderInputs() {
      const capability = capabilities[selectedCapability];
      titleEl.textContent = capability.title;
      descriptionEl.textContent = capability.description;
      const logic = capability.logic || { goal: '', rules: [] };
      logicEl.innerHTML = `
        <section class="logic-block">
          <h2>审核目标</h2>
          <p>${escapeHtml(logic.goal || '')}</p>
        </section>
        <section class="logic-block">
          <h2>审核逻辑</h2>
          <ul class="logic-list">
            ${(logic.rules || []).map(([name, text]) => `<li><strong>${escapeHtml(name)}：</strong>${escapeHtml(text)}</li>`).join('')}
          </ul>
        </section>
      `;
      fieldsEl.innerHTML = capability.fields.map(field => {
        const id = `field_${field.name}`;
        if (field.type === 'select') {
          const options = field.options.map(([value, label]) => `<option value="${value}" ${value === field.value ? 'selected' : ''}>${label}</option>`).join('');
          return `<div><label for="${id}">${field.label}</label><select id="${id}" name="${field.name}">${options}</select></div>`;
        }
        return `<div><label for="${id}">${field.label}</label><input id="${id}" name="${field.name}" value="${field.value || ''}" placeholder="${field.placeholder || ''}" /></div>`;
      }).join('');
    }

    function renderPayload(payload) {
      reportEl.innerHTML = payload.report_html || '暂无报告。';
      const p = payload.paths || {};
      pathsEl.textContent = [
        `source_json: ${p.source_json || ''}`,
        `reasoning_json: ${p.reasoning_json || '浏览器内存展示，不落本地文件'}`,
        `reasoning_report: ${p.reasoning_report || '浏览器内存展示，不落本地文件'}`
      ].join('\\n');
      renderFlow(payload.events || []);
    }

    reportEl.addEventListener('click', (event) => {
      const button = event.target.closest('.downtime-device-button');
      if (!button) return;
      const drill = button.closest('.downtime-device-drill');
      if (!drill) return;
      const index = button.dataset.deviceIndex;
      drill.querySelectorAll('.downtime-device-button').forEach(item => {
        item.classList.toggle('active', item === button);
      });
      drill.querySelectorAll('.downtime-reason-panel').forEach(panel => {
        panel.classList.toggle('active', panel.dataset.devicePanel === index);
      });
    });

    async function loadLatest() {
      const res = await fetch('/api/latest');
      if (res.ok) renderPayload(await res.json());
    }

    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      btn.disabled = true;
      const capability = capabilities[selectedCapability];
      statusEl.textContent = `${capability.title} 正在运行...`;
      const formData = new FormData(form);
      const body = {};
      for (const [key, value] of formData.entries()) {
        if (value) body[key] = value;
      }
      body.capability = selectedCapability;
      try {
        const res = await fetch(capability.endpoint, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body)
        });
        const payload = await res.json();
        if (!res.ok) throw new Error(payload.error || '运行失败');
        renderPayload(payload);
        statusEl.textContent = '运行完成。可在流程图中查看每个阶段的输出。';
      } catch (err) {
        statusEl.textContent = `运行失败：${err.message}`;
      } finally {
        btn.disabled = false;
      }
    });

    document.querySelectorAll('.capability').forEach(button => {
      button.addEventListener('click', () => {
        document.querySelectorAll('.capability').forEach(item => item.classList.remove('active'));
        button.classList.add('active');
        selectedCapability = button.dataset.capability;
        renderInputs();
        reportEl.innerHTML = '暂无报告，点击右上角“运行”。';
        statusEl.textContent = '已选择应用能力。';
        renderFlow();
      });
    });

    renderInputs();
    renderFlow();
    loadLatest().catch(() => {});
  </script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            body = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/latest":
            self._json(latest_payload())
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path != "/api/run":
            self._json({"error": "not found"}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length else "{}"
            payload = json.loads(raw or "{}")
            self._json(run_capability(payload))
        except (JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
            self._json({"error": f"请求参数无效：{exc}"}, 400)
        except RuntimeError:
            self._json({"error": "系统运行失败，请查看终端日志。"}, 500)


def main() -> None:
    try:
        server = OEEHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError as exc:
        print("OEE 系统启动失败。")
        print(f"无法使用本地端口 127.0.0.1:{PORT}。")
        print(f"错误信息：{exc}")
        print("请关闭旧的 OEE 系统终端窗口后重试。")
        return

    print(f"OEE LangGraph web app: http://127.0.0.1:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
