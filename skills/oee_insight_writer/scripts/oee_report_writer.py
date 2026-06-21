#!/usr/bin/env python3
import json
import os
import urllib.error
import urllib.request
from html import escape
from pathlib import Path

from common.config import LLM_CONFIG_FILE, ROOT, get_int_env, load_app_config

SKILL_DIR = Path(__file__).resolve().parents[1]
DEFAULT_TEMPLATE = SKILL_DIR / "assets" / "oee_audit_report.html.template"
LOW_OEE_DOWNTIME_TEMPLATE = SKILL_DIR / "assets" / "low_oee_downtime_report.html.template"
DEFAULT_LLM_MODEL = "deepseek-chat"


def _format_percent(value, digits=1):
    return f"{value * 100:.{digits}f}%"


def _format_number(value, digits=1):
    return f"{float(value):.{digits}f}"


def _equipment_bars(audit_summary):
    rows = audit_summary.get("by_equipment", [])
    if not rows:
        return '<div class="empty-chart">暂无设备级OEE复核数据。</div>'

    bars = []
    for row in rows:
        equipment = escape(row["equipment"])
        pass_percent = row["pass_rate"] * 100
        fail_percent = row["fail_rate"] * 100
        bars.append(
            "\n".join(
                [
                    '<div class="bar-row">',
                    f'  <div class="bar-label" title="{equipment}">{equipment}</div>',
                    '  <div class="bar-track">',
                    (
                        f'    <div class="bar-pass" style="width: {pass_percent:.2f}%;" '
                        f'title="通过 {row["pass_count"]} 单，{_format_percent(row["pass_rate"])}"></div>'
                    ),
                    (
                        f'    <div class="bar-fail" style="width: {fail_percent:.2f}%;" '
                        f'title="未通过 {row["fail_count"]} 单，{_format_percent(row["fail_rate"])}"></div>'
                    ),
                    "  </div>",
                    (
                        f'  <div class="bar-value"><strong>{_format_percent(row["pass_rate"])}</strong>'
                        f'<span>{row["pass_count"]}/{row["work_order_count"]}</span></div>'
                    ),
                    "</div>",
                ]
            )
        )
    return "\n".join(bars)


def _failed_indicator_rows(audit_summary):
    rows = audit_summary.get("failed_indicator_distribution", [])
    if not rows:
        return '<div class="empty-chart">暂无审核不通过工单。</div>'

    out = []
    for row in rows:
        indicator = escape(row["indicator"])
        share = row.get("share_of_failed", 0.0)
        width = share * 100
        out.append(
            "\n".join(
                [
                    '<div class="indicator-row">',
                    f'  <div class="indicator-label">{indicator}<span>合理范围 {escape(row["range"])}</span></div>',
                    '  <div class="indicator-track">',
                    f'    <div class="indicator-fill" style="width: {width:.2f}%;"></div>',
                    "  </div>",
                    (
                        f'  <div class="indicator-value"><strong>{_format_percent(share)}</strong>'
                        f'<span>{row["fail_count"]}/{row["failed_work_order_count"]}</span></div>'
                    ),
                    "</div>",
                ]
            )
        )
    return "\n".join(out)


def _format_count_share(row):
    return f'{row.get("fail_count", 0)} 单，占审核不通过工单 {_format_percent(row.get("share_of_failed", 0.0))}'


def _category_root_causes(indicator, directions):
    high = directions.get("高于合理范围", 0)
    low = directions.get("低于合理范围", 0)
    missing = directions.get("缺失", 0)
    if indicator == "OEE":
        if high:
            return [
                "高产出、高节拍释放或连续生产窗口叠加，导致工单级效率表现显著超出常规边界。",
                "换型、换模、首末件边界、返修返工或跨班次工单合并，可能使实际生产状态集中反映在单个工单上。",
            ]
        if low:
            return [
                "设备等待、组织等待、频繁短停、换型爬坡或故障恢复后效率爬坡不足。",
                "该类工单应优先下钻运行时间、停机状态、班次交接和维修闭环记录。",
            ]
        if missing:
            return ["工单缺少 OEE 结果，通常需要复核工单完工、报工和指标同步是否闭环。"]
    if indicator == "工单产出率":
        if high:
            return [
                "实际产出显著高于工单计划或理论产量，常见于超计划生产、合批报工、尾数补产或节拍释放。",
                "汽车零部件离散制造中，也可能与换型前后产量归集、共线生产、返修再入账或班次交接报工有关。",
            ]
        if low:
            return [
                "实际产出低于计划，常见于来料等待、设备短停、换型爬坡、工装夹具调整或人员/物流节拍不足。",
                "建议优先查看低产出工单对应设备、产品规格和班次，确认是否存在计划未完成或生产中断。",
            ]
        if missing:
            return ["工单缺少产出率结果，建议确认工单产量、理论产量和完工回传是否完整。"]
    if indicator == "工单可动率":
        if high:
            return ["可动率高于 100% 属于强业务异常信号，应重点核对运行窗口、跨班次工单边界和设备状态归属。"]
        if low:
            return [
                "设备有效运行占比偏低，通常来自故障停机、待料、换型调试、点检保养占用或短停频发。",
                "建议联动状态日志、维修单和点检记录，区分设备损失与组织损失。",
            ]
        if missing:
            return ["工单缺少可动率结果，建议确认运行时长、计划运行时长和设备状态采集是否闭环。"]
    if indicator == "工单良率":
        if high:
            return ["良率高于 100% 属于业务异常信号，应重点关注返修返工、良品入账、报废/不良扣减和工单归属。"]
        if low:
            return [
                "良率偏低通常与来料质量、焊接/铆接参数漂移、工装定位、首件确认或过程巡检拦截有关。",
                "建议按产品规格和设备聚合不良现象，确认是否存在批次性质量波动。",
            ]
        if missing:
            return ["工单缺少良率结果，建议确认良品、不良、返修和报废记录是否完整闭环。"]
    return ["建议结合设备、产品、班次和工单边界进一步复核。"]


def _fallback_insight(insight_input):
    categories = insight_input.get("issue_categories", [])
    if not categories:
        return {
            "mode": "rule_fallback",
            "source_note": "当前没有审核不通过工单，未调用大模型生成根因洞察。",
            "summary": "本次复核未发现不通过工单，建议保持现有审核规则，并持续观察新增工单。",
            "categories": [],
            "actions": ["继续保留 OEE、工单产出率、工单可动率、工单良率的边界复核。"],
        }

    ranked = sorted(categories, key=lambda row: (-row.get("fail_count", 0), row.get("indicator", "")))[:4]
    out_categories = []
    for row in ranked:
        directions = {item.get("direction"): item.get("count", 0) for item in row.get("direction_counts", [])}
        top_equipment = "、".join([item["equipment"] for item in row.get("top_equipment", [])[:3]]) or "未集中到特定设备"
        out_categories.append(
            {
                "name": row.get("indicator", "未识别指标"),
                "evidence": f'{_format_count_share(row)}；主要涉及设备：{top_equipment}。',
                "possible_roots": _category_root_causes(row.get("indicator", ""), directions),
                "suggested_actions": [
                    "按设备、产品规格、班次和工单边界下钻复核。",
                    "优先查看同类异常是否集中在少数设备或连续工单上。",
                ],
            }
        )

    return {
        "mode": "rule_fallback",
        "source_note": "未检测到可用的大模型配置，已由 oee_insight_writer skill 基于结构化事实生成规则版洞察。",
        "summary": (
            f'本次共有 {insight_input.get("failed_work_order_count", 0)} 单未通过 OEE 复核。'
            "主要应从产出、可动、质量和 OEE 边界异常四类业务信号下钻，优先处理数量集中且设备集中的异常。"
        ),
        "categories": out_categories,
        "actions": [
            "先处理异常工单数量最多的指标分类，再处理同一设备上连续出现的异常。",
            "对高于合理范围的指标按业务异常复核工单边界、合批报工、跨班次归集和返修返工入账。",
            "对低于合理范围的指标联动停机、换型、待料、点检、维修和质量不良记录做根因确认。",
        ],
    }


def _llm_prompt(insight_input):
    return "\n".join(
        [
            "你是汽车零部件离散制造运营审核专家。",
            "任务：基于 OEE 审核不通过工单的结构化事实，生成审核洞察。",
            "严格要求：",
            "1. 不要重新计算 OEE、比例或数量，只能引用输入中已经给出的数值。",
            "2. 源系统指标视为正确计算后的业务结果；不要说计算错误、数据结构错误、口径校准错误。",
            "3. 指标越界应解释为业务异常信号。",
            "4. 输出必须适合制造经理、设备工程师、质量工程师阅读。",
            "5. 结合汽车零部件离散制造经验，归纳主要分类、可能导致的根因和建议动作。",
            "6. 最多输出 3 个分类；每个分类最多 2 个可能根因、2 个建议动作。",
            "请只输出紧凑 JSON，不要 Markdown，不要代码块，结构如下：",
            '{"summary":"一句总体洞察","categories":[{"name":"分类名称","evidence":"引用输入事实","possible_roots":["根因1","根因2"],"suggested_actions":["动作1","动作2"]}],"actions":["优先动作1","优先动作2"]}',
            "结构化事实：",
            json.dumps(insight_input, ensure_ascii=False, indent=2),
        ]
    )


def _extract_response_text(payload):
    choices = payload.get("choices", [])
    if choices:
        message = choices[0].get("message", {})
        content = message.get("content")
        if isinstance(content, str):
            return content.strip()

    if isinstance(payload.get("output_text"), str):
        return payload["output_text"]
    chunks = []
    for item in payload.get("output", []):
        for content in item.get("content", []):
            if content.get("type") in {"output_text", "text"} and isinstance(content.get("text"), str):
                chunks.append(content["text"])
    return "\n".join(chunks).strip()


def _llm_api_key():
    return os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""


def _llm_api_endpoint():
    api_url = (
        os.environ.get("LLM_API_URL")
        or os.environ.get("OPENAI_API_URL")
        or os.environ.get("OPENAI_BASE_URL")
        or "https://api.deepseek.com/v1"
    )
    api_url = api_url.rstrip("/")
    if api_url.endswith("/chat/completions"):
        return api_url
    if api_url.endswith("/responses"):
        return api_url.replace("/responses", "/chat/completions")
    return f"{api_url}/chat/completions"


def _llm_model():
    return os.environ.get("LLM_MODEL") or os.environ.get("OEE_INSIGHT_MODEL") or DEFAULT_LLM_MODEL


def _llm_timeout():
    if os.environ.get("LLM_TIMEOUT_SECONDS"):
        return get_int_env("LLM_TIMEOUT_SECONDS", 60)
    return get_int_env("OEE_INSIGHT_TIMEOUT_SECONDS", 60)


def _fallback_with_failure_reason(insight_input, reason):
    fallback = _fallback_insight(insight_input)
    fallback["source_note"] = f"大模型调用未完成，已使用规则版洞察。原因：{reason}"
    return fallback


def _http_error_reason(exc):
    body = ""
    try:
        body = exc.read().decode("utf-8", errors="replace")[:500]
    except (OSError, UnicodeDecodeError):
        body = ""

    if exc.code == 401:
        return "接口鉴权失败，请检查 config/openai.env 中的 LLM_API_KEY。"
    if exc.code == 404:
        return "接口地址不存在，请检查 LLM_API_URL 是否支持 /chat/completions 接口。"
    if exc.code == 429:
        return "接口限流或额度不足，请检查账号额度和服务商限流策略。"
    if exc.code >= 500:
        return f"接口服务端异常，HTTP {exc.code}。{body}"
    if body:
        return f"接口返回 HTTP {exc.code}。{body}"
    return f"接口返回 HTTP {exc.code}。"


def _url_error_reason(exc):
    reason = getattr(exc, "reason", exc)
    text = str(reason)
    if "nodename nor servname provided" in text or "Name or service not known" in text:
        return "LLM_API_URL 的域名无法解析，请检查域名是否写错、网络是否可访问，或代理服务是否在线。"
    if "timed out" in text:
        return "请求超时，请检查 LLM_API_URL 网络连通性，或适当增大 LLM_TIMEOUT_SECONDS。"
    if "Connection refused" in text:
        return "连接被拒绝，请检查 LLM_API_URL 对应服务是否已启动。"
    return text


def _chat_completion(prompt, max_tokens=1400):
    load_app_config()
    api_key = _llm_api_key()
    if not api_key:
        raise ValueError("未配置 LLM_API_KEY。")

    endpoint = _llm_api_endpoint()
    model = _llm_model()
    timeout = _llm_timeout()
    body = json.dumps(
        {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": "你是严谨的制造运营分析助手。请按用户要求输出，不要编造数值。",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "max_tokens": max_tokens,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return _extract_response_text(payload)


def _chat_completion_payload(prompt, max_tokens=32):
    load_app_config()
    api_key = _llm_api_key()
    if not api_key:
        raise ValueError("未配置 LLM_API_KEY。")

    body = json.dumps(
        {
            "model": _llm_model(),
            "messages": [
                {"role": "system", "content": "你是配置校验助手。"},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0,
            "max_tokens": max_tokens,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    request = urllib.request.Request(
        _llm_api_endpoint(),
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=_llm_timeout()) as response:
        return json.loads(response.read().decode("utf-8"))


def validate_llm_config():
    load_app_config()
    if not _llm_api_key():
        return {
            "ok": False,
            "message": f"未配置 LLM_API_KEY。请在 {LLM_CONFIG_FILE.relative_to(ROOT)} 中填写 DeepSeek 或兼容服务的 API Key。",
        }

    try:
        payload = _chat_completion_payload("请回复：OK", max_tokens=16)
        text = _extract_response_text(payload)
        if not text:
            keys = ", ".join(payload.keys())
            return {
                "ok": False,
                "message": f"大模型接口已返回，但没有解析到文本内容。返回字段：{keys}。请检查模型名和接口兼容性。",
            }
        return {
            "ok": True,
            "message": f"大模型配置校验通过：{_llm_model()} @ {_llm_api_endpoint()}",
        }
    except urllib.error.HTTPError as exc:
        return {"ok": False, "message": _http_error_reason(exc)}
    except urllib.error.URLError as exc:
        return {"ok": False, "message": _url_error_reason(exc)}
    except TimeoutError:
        return {"ok": False, "message": "请求超时。"}
    except (json.JSONDecodeError, KeyError, ValueError) as exc:
        return {"ok": False, "message": f"大模型配置校验失败：{exc}"}


def _strip_markdown_json_fence(text):
    value = text.strip()
    if value.startswith("```"):
        lines = value.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return value


def _extract_json_object_text(text):
    value = _strip_markdown_json_fence(text)
    if value.startswith("{") and value.endswith("}"):
        return value
    start = value.find("{")
    end = value.rfind("}")
    if start >= 0 and end > start:
        return value[start : end + 1]
    return value


def _normalize_llm_insight(parsed):
    if not isinstance(parsed, dict):
        raise ValueError("大模型返回 JSON 不是对象。")
    summary = str(parsed.get("summary") or "").strip()
    categories = parsed.get("categories") if isinstance(parsed.get("categories"), list) else []
    actions = parsed.get("actions") if isinstance(parsed.get("actions"), list) else []
    normalized_categories = []
    for category in categories[:3]:
        if not isinstance(category, dict):
            continue
        normalized_categories.append(
            {
                "name": str(category.get("name") or "未命名分类"),
                "evidence": str(category.get("evidence") or ""),
                "possible_roots": [str(item) for item in category.get("possible_roots", [])[:2]],
                "suggested_actions": [str(item) for item in category.get("suggested_actions", [])[:2]],
            }
        )
    if not summary and not normalized_categories:
        raise ValueError("大模型返回 JSON 缺少 summary 和 categories。")
    return {
        "summary": summary,
        "categories": normalized_categories,
        "actions": [str(item) for item in actions[:3]],
    }


def _text_insight_from_llm(text, reason):
    clean = text.strip()
    if len(clean) > 1200:
        clean = clean[:1200] + "..."
    return {
        "mode": "llm_text",
        "source_note": f"大模型已返回内容，但不是标准 JSON，已按文本洞察展示。解析问题：{reason}",
        "summary": clean or "大模型返回了空内容，无法展示洞察。",
        "categories": [],
        "actions": ["建议缩短洞察输入或要求模型输出更短 JSON。"],
    }


def _call_llm_for_insight(insight_input):
    try:
        text = _chat_completion(_llm_prompt(insight_input))
        json_text = _extract_json_object_text(text)
        try:
            parsed = _normalize_llm_insight(json.loads(json_text))
            parsed["mode"] = "llm"
            parsed["source_note"] = f"由大模型 {_llm_model()} 基于结构化审核事实生成，数值由 Python 审核结果提供。"
            return parsed
        except (json.JSONDecodeError, ValueError) as exc:
            return _text_insight_from_llm(text, exc)
    except urllib.error.HTTPError as exc:
        return _fallback_with_failure_reason(insight_input, _http_error_reason(exc))
    except urllib.error.URLError as exc:
        return _fallback_with_failure_reason(insight_input, _url_error_reason(exc))
    except TimeoutError:
        return _fallback_with_failure_reason(insight_input, "请求超时。")
    except (KeyError, ValueError) as exc:
        return _fallback_with_failure_reason(insight_input, f"模型调用结果无法处理：{exc}")


def _build_audit_insight(insight_input):
    return _call_llm_for_insight(insight_input) or _fallback_insight(insight_input)


def _list_items(items):
    return "".join(f"<li>{escape(str(item))}</li>" for item in items if item)


def _audit_insight_html(insight):
    categories = insight.get("categories", [])
    if not categories:
        category_html = '<div class="empty-chart">暂无需要进一步归纳的审核不通过分类。</div>'
    else:
        cards = []
        for category in categories:
            cards.append(
                "\n".join(
                    [
                        '<article class="insight-category">',
                        f'  <h3>{escape(str(category.get("name", "未命名分类")))}</h3>',
                        f'  <p class="insight-evidence">{escape(str(category.get("evidence", "")))}</p>',
                        "  <div class=\"insight-columns\">",
                        "    <div>",
                        "      <h4>可能根因</h4>",
                        f'      <ul>{_list_items(category.get("possible_roots", []))}</ul>',
                        "    </div>",
                        "    <div>",
                        "      <h4>建议动作</h4>",
                        f'      <ul>{_list_items(category.get("suggested_actions", []))}</ul>',
                        "    </div>",
                        "  </div>",
                        "</article>",
                    ]
                )
            )
        category_html = "\n".join(cards)

    return "\n".join(
        [
            f'<div class="insight-note">{escape(str(insight.get("source_note", "")))}</div>',
            f'<p class="insight-summary">{escape(str(insight.get("summary", "")))}</p>',
            category_html,
            '<div class="priority-actions">',
            "<h3>优先处理建议</h3>",
            f'<ul>{_list_items(insight.get("actions", []))}</ul>',
            "</div>",
        ]
    )


def _template_context(result):
    audit_summary = result.get("oee_audit_summary", {})
    total = audit_summary.get("total", {})
    pass_rate = total.get("pass_rate", 0.0)
    audit_insight = _build_audit_insight(audit_summary.get("failed_audit_insight_input", {}))
    return {
        "total_work_orders": total.get("work_order_count", 0),
        "total_pass_count": total.get("pass_count", 0),
        "total_fail_count": total.get("fail_count", 0),
        "total_pass_rate": _format_percent(pass_rate),
        "total_fail_rate": _format_percent(total.get("fail_rate", 0.0)),
        "pass_degrees": f"{pass_rate * 360:.2f}",
        "equipment_bars": _equipment_bars(audit_summary),
        "failed_indicator_rows": _failed_indicator_rows(audit_summary),
        "audit_insight_html": _audit_insight_html(audit_insight),
        "audit_insight_mode": audit_insight.get("mode", "unknown"),
    }


def build_oee_report_html(result, template_path=DEFAULT_TEMPLATE, context=None):
    """Render the browser-facing OEE audit report from a skill-owned HTML template."""
    template = Path(template_path).read_text(encoding="utf-8")
    return template.format(**(context or _template_context(result))).strip() + "\n"


def write_oee_report(result):
    load_app_config()
    context = _template_context(result)
    report_html = build_oee_report_html(result, context=context)
    return {
        "report_markdown": "# OEE总体审核结果\n\n浏览器报告以图表方式展示。\n",
        "report_html": report_html,
        "report_profile": {
            "writer_skill": "oee_insight_writer",
            "format": "html",
            "template": str(DEFAULT_TEMPLATE.relative_to(SKILL_DIR)),
            "section_count": 1,
            "report_chars": len(report_html),
            "llm_enabled": bool(_llm_api_key()),
            "audit_insight_mode": context.get("audit_insight_mode"),
        },
    }


def _low_oee_order_rows(rows):
    if not rows:
        return '<tr><td colspan="6">暂无 OEE 低于目标且通过审核的工单。</td></tr>'
    out = []
    for row in rows:
        out.append(
            "\n".join(
                [
                    "<tr>",
                    f'  <td>{escape(str(row.get("work_order", "")))}</td>',
                    f'  <td>{escape(str(row.get("equipment", "")))}</td>',
                    f'  <td>{escape(str(row.get("product_name", "")))}</td>',
                    f'  <td>{_format_percent((row.get("oee") or 0) / 100)}</td>',
                    f'  <td>{_format_number(row.get("downtime_minutes", 0.0))}</td>',
                    f'  <td>{escape(str(row.get("top_stop_reason", row.get("top_primary_stop", ""))))}</td>',
                    "</tr>",
                ]
            )
        )
    return "\n".join(out)


def _device_low_oee_order_rows(rows):
    if not rows:
        return '<tr><td colspan="5">该设备暂无低OEE工单明细。</td></tr>'
    out = []
    for row in rows:
        out.append(
            "\n".join(
                [
                    "<tr>",
                    f'  <td>{escape(str(row.get("work_order", "")))}</td>',
                    f'  <td>{escape(str(row.get("product_name", "")))}</td>',
                    f'  <td>{_format_percent((row.get("oee") or 0) / 100)}</td>',
                    f'  <td>{_format_number(row.get("downtime_minutes", 0.0))}</td>',
                    f'  <td>{escape(str(row.get("top_stop_reason", row.get("top_primary_stop", ""))))}</td>',
                    "</tr>",
                ]
            )
        )
    return "\n".join(out)


def _reason_rows(reasons):
    if not reasons:
        return '<div class="empty-chart">该设备暂无匹配停机原因。</div>'

    out = []
    for row in reasons:
        reason = escape(str(row.get("reason", "")))
        minutes = row.get("downtime_minutes", 0.0)
        share = row.get("share_of_equipment_downtime", 0.0)
        width = min(max(share * 100, 0), 100)
        out.append(
            "\n".join(
                [
                    '<div class="reason-row">',
                    f'  <div class="reason-label">{reason}<span>{_format_number(minutes)} 分钟</span></div>',
                    '  <div class="reason-track">',
                    f'    <div class="reason-fill" style="width: {width:.2f}%;"></div>',
                    "  </div>",
                    f'  <div class="reason-value"><strong>{_format_percent(share)}</strong><span>占该设备停机</span></div>',
                    "</div>",
                ]
            )
        )
    return "\n".join(out)


def _device_reason_panel(summary):
    matrix = summary.get("equipment_reason_matrix", [])
    if not matrix:
        return '<div class="empty-chart">暂无可下钻的设备停机原因。</div>'

    buttons = []
    panels = []
    for index, row in enumerate(matrix):
        active = " active" if index == 0 else ""
        equipment = escape(str(row.get("equipment", "")))
        minutes = _format_number(row.get("downtime_minutes", 0.0))
        share = _format_percent(row.get("share_of_low_oee_downtime", 0.0))
        order_count = row.get("low_oee_work_order_count", 0)
        avg_oee = row.get("average_oee")
        avg_oee_text = _format_percent((avg_oee or 0) / 100) if avg_oee is not None else "暂无"
        buttons.append(
            "\n".join(
                [
                    (
                        f'<button class="downtime-device-button{active}" type="button" '
                        f'data-device-index="{index}">'
                    ),
                    f'  <span class="downtime-device-name">{equipment}</span>',
                    (
                        f'  <span class="downtime-device-meta">{minutes} 分钟 · {share} · '
                        f'{order_count} 单 · 平均OEE {avg_oee_text}</span>'
                    ),
                    "</button>",
                ]
            )
        )
        panels.append(
            "\n".join(
                [
                    f'<div class="downtime-reason-panel{active}" data-device-panel="{index}">',
                    '  <div class="downtime-reason-head">',
                    f'    <strong>{equipment}</strong>',
                    f'    <span>{minutes} 分钟停机，影响 {order_count} 个低OEE工单，平均OEE {avg_oee_text}</span>',
                    "  </div>",
                    '  <section class="downtime-detail-section">',
                    "    <h3>主要停机原因</h3>",
                    f'  <div class="reason-list">{_reason_rows(row.get("reasons", []))}</div>',
                    "  </section>",
                    '  <section class="downtime-detail-section">',
                    "    <h3>低OEE工单明细</h3>",
                    '    <div class="low-oee-table-wrap device-order-wrap">',
                    '      <table class="low-oee-table device-order-table">',
                    "        <thead>",
                    "          <tr>",
                    "            <th>工单</th>",
                    "            <th>产品</th>",
                    "            <th>OEE</th>",
                    "            <th>停机分钟</th>",
                    "            <th>主要停机原因</th>",
                    "          </tr>",
                    "        </thead>",
                    f'        <tbody>{_device_low_oee_order_rows(row.get("low_oee_work_orders", []))}</tbody>',
                    "      </table>",
                    "    </div>",
                    "  </section>",
                    "</div>",
                ]
            )
        )

    return "\n".join(
        [
            '<div class="downtime-device-drill">',
            f'  <div class="downtime-device-list">{"".join(buttons)}</div>',
            f'  <div class="downtime-reason-panels">{"".join(panels)}</div>',
            "</div>",
        ]
    )


def _warnings_html(warnings):
    if not warnings:
        return ""
    return '<section class="chart-card audit-fail-card"><h2>提示</h2><ul>' + _list_items(warnings) + "</ul></section>"


def _low_oee_downtime_context(result):
    summary = result.get("low_oee_downtime_summary", {})
    total = summary.get("total", {})
    return {
        "target_oee": summary.get("target", {}).get("oee_below_percent", 85),
        "audited_pass_work_order_count": total.get("audited_pass_work_order_count", 0),
        "low_oee_work_order_count": total.get("low_oee_work_order_count", 0),
        "matched_downtime_minutes": _format_number(total.get("matched_downtime_minutes", 0.0)),
        "device_reason_panel": _device_reason_panel(summary),
        "low_oee_order_rows": _low_oee_order_rows(summary.get("low_oee_work_orders", [])),
        "warnings_html": _warnings_html(summary.get("warnings", [])),
    }


def build_low_oee_downtime_report_html(result, template_path=LOW_OEE_DOWNTIME_TEMPLATE, context=None):
    template = Path(template_path).read_text(encoding="utf-8")
    return template.format(**(context or _low_oee_downtime_context(result))).strip() + "\n"


def write_low_oee_downtime_report(result):
    context = _low_oee_downtime_context(result)
    report_html = build_low_oee_downtime_report_html(result, context=context)
    return {
        "report_markdown": "# 低OEE工单停机影响分析\n\n浏览器报告以图表方式展示。\n",
        "report_html": report_html,
        "report_profile": {
            "writer_skill": "oee_insight_writer",
            "format": "html",
            "template": str(LOW_OEE_DOWNTIME_TEMPLATE.relative_to(SKILL_DIR)),
            "section_count": 1,
            "report_chars": len(report_html),
            "llm_enabled": False,
            "audit_insight_mode": "deterministic_downtime",
        },
    }
