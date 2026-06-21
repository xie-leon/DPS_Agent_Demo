#!/usr/bin/env python3
from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

from common.config import LLM_CONFIG_FILE, ROOT, get_int_env, load_app_config

VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
SERVER_MODULE = "langgraph_app.web_server"
DEFAULT_PORT = "8765"
PORT_SCAN_LIMIT = 20


def relaunch_with_venv_python() -> None:
    if not VENV_PYTHON.exists():
        return
    current = Path(sys.executable).resolve()
    preferred = VENV_PYTHON.resolve()
    if current == preferred:
        return
    os.execv(str(preferred), [str(preferred), str(Path(__file__).resolve())])


def open_browser_later(url: str) -> None:
    if os.environ.get("OEE_OPEN_BROWSER", "1") == "0":
        return
    subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import sys, time, webbrowser; time.sleep(1); webbrowser.open(sys.argv[1])",
            url,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def find_available_port(start_port: int, scan_limit: int = PORT_SCAN_LIMIT) -> int:
    last_error = None
    for port in range(start_port, start_port + scan_limit):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("127.0.0.1", port))
            return port
        except OSError as exc:
            last_error = exc
    message = f"无法在 {start_port}-{start_port + scan_limit - 1} 范围内找到可用端口。"
    if last_error:
        message += f" 最后一次错误：{last_error}"
    raise RuntimeError(message)


def main() -> None:
    relaunch_with_venv_python()
    os.chdir(ROOT)
    load_app_config()

    from skills.oee_insight_writer.scripts.oee_report_writer import validate_llm_config

    print("\033c", end="")
    print("正在校验大模型配置...")
    llm_check = validate_llm_config()
    if not llm_check.get("ok"):
        print("OEE 系统启动失败。")
        print("大模型配置未生效。")
        print(llm_check.get("message", "未知错误"))
        print()
        print(f"请检查配置文件：{LLM_CONFIG_FILE.relative_to(ROOT)}")
        sys.exit(1)

    requested_port = get_int_env("OEE_WEB_PORT", int(DEFAULT_PORT))
    try:
        port = find_available_port(requested_port)
    except RuntimeError as exc:
        print("\033c", end="")
        print("OEE 系统启动失败。")
        print(str(exc))
        print()
        print("请先关闭旧的 OEE 系统终端窗口，或稍后重试。")
        return

    os.environ["OEE_WEB_PORT"] = str(port)
    url = f"http://127.0.0.1:{port}"

    print("\033c", end="")
    print("正在启动 OEE LangGraph 系统...")
    print("关闭这个终端窗口即可关闭系统。")
    print(llm_check.get("message", "大模型配置校验通过。"))
    if port != requested_port:
        print(f"默认端口 {requested_port} 不可用，已自动改用端口 {port}。")
    print()
    print(f"访问地址：{url}")
    print(f"大模型配置：{LLM_CONFIG_FILE.relative_to(ROOT)}")
    print()
    print(f"启动命令：{sys.executable} -m {SERVER_MODULE}")
    print()
    sys.stdout.flush()

    open_browser_later(url)
    os.execv(sys.executable, [sys.executable, "-m", SERVER_MODULE])


if __name__ == "__main__":
    main()
