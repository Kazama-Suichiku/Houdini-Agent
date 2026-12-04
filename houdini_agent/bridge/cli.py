# -*- coding: utf-8 -*-
"""命令行访问正在运行的 Houdini（经 Bridge），调用与 Agent 相同的 Houdini 侧工具。

    python -m houdini_agent.bridge.cli instances                 # 列出已连接的 Houdini 实例
    python -m houdini_agent.bridge.cli context [--port N]        # 当前 .hip、选中节点、网络路径
    python -m houdini_agent.bridge.cli tool get_network_structure '{"network_path": "/obj"}'
    python -m houdini_agent.bridge.cli tool execute_python @script.json   # 参数也可以从文件读
    python -m houdini_agent.bridge.cli py "print(hou.hipFile.path())"     # execute_python 的简写

输出 JSON（UTF-8）。连接哪个实例：--port，或环境变量 HAGENT_BRIDGE_PORT，否则用最近启动的那个。
工具名和参数与 Agent 用的一致（houdini_agent/utils/ai_client.py 的 HOUDINI_TOOLS）。
"""

import argparse
import json
import sys
from pathlib import Path

from .client import BridgeClient, registered_ports, registration_for_port


def _print(obj):
    sys.stdout.reconfigure(encoding="utf-8")
    print(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=1, default=str))


def _args_json(raw):
    if not raw:
        return {}
    if raw.startswith("@"):
        raw = Path(raw[1:]).read_text(encoding="utf-8")
    val = json.loads(raw)
    if not isinstance(val, dict):
        raise SystemExit("工具参数必须是 JSON 对象")
    return val


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m houdini_agent.bridge.cli", description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", type=int, help="Bridge 端口（默认：最近启动的实例）")
    ap.add_argument("--timeout", type=float, default=180.0, help="单次请求超时秒数")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("instances", help="列出已登记的 Houdini 实例并探测是否在线")
    sub.add_parser("context", help="当前场景上下文")
    t = sub.add_parser("tool", help="调用一个 Houdini 侧工具")
    t.add_argument("name")
    t.add_argument("args", nargs="?", default="", help="JSON 对象，或 @文件")
    p = sub.add_parser("py", help="在 Houdini 里执行 Python（execute_python）")
    p.add_argument("code", help="代码，或 @文件")
    a = ap.parse_args(argv)

    if a.cmd == "instances":
        rows = []
        for port in registered_ports():
            info = BridgeClient(port=port).ping(timeout=2.0)
            reg = registration_for_port(port)
            rows.append({"port": port, "online": bool(info), "pid": reg.get("pid"), "houdini": reg.get("houdini", ""),
                         "hip": (info or {}).get("hip_path") or (info or {}).get("hip_name") or ""})
        _print(rows)
        return 0

    port = a.port
    if port is None:
        ports = registered_ports()
        port = ports[0] if ports else None
    client = BridgeClient(port=port, request_timeout=a.timeout)
    try:
        if a.cmd == "context":
            _print(client.request("scene_context", timeout=10.0))
        elif a.cmd == "tool":
            _print(client.execute_tool(a.name, _args_json(a.args)))
        elif a.cmd == "py":
            code = Path(a.code[1:]).read_text(encoding="utf-8") if a.code.startswith("@") else a.code
            _print(client.execute_tool("execute_python", {"code": code}))
    except (OSError, RuntimeError) as e:
        print("错误：%s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
