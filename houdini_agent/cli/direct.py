# -*- coding: utf-8 -*-
"""不经过 AI、直接经 Bridge 调 Houdini 侧工具的子命令（脚本 / 自动化用，输出 JSON）。

    hagent instances                       在线的 Houdini 实例
    hagent context                         当前 .hip、选中节点、网络路径
    hagent tool get_network_structure '{"network_path": "/obj"}'
    hagent tool execute_python @args.json  参数也可以从文件读
    hagent py "print(hou.hipFile.path())"  execute_python 的简写
    hagent tools                           列出全部工具名和说明
"""

import json
import sys
from pathlib import Path

from houdini_agent.bridge.client import BridgeClient, registered_ports, registration_for_port

from .term import decode_input


def _print(obj):
    print(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=1, default=str))


def _args_json(raw):
    if not raw:
        return {}
    if raw.startswith("@"):
        raw = decode_input(Path(raw[1:]).read_bytes())
    try:
        val = json.loads(raw)
    except ValueError as e:
        raise SystemExit("工具参数不是合法的 JSON：%s\n"
                         "命令行可能吃掉了引号（PowerShell 5.1 会），把参数写进文件再用 @文件 传，例如 @args.json" % e)
    if not isinstance(val, dict):
        raise SystemExit("工具参数必须是 JSON 对象")
    return val


def _client(port, timeout):
    """没指定端口时用最近登记、而且还在线的实例（Houdini 异常退出会留下过期的登记）。"""
    if port is None:
        port = next((p for p in registered_ports() if BridgeClient(port=p).ping(timeout=2.0)), None)
    return BridgeClient(port=port, request_timeout=timeout)


def run(a):
    """a：argparse 结果（cmd / port / timeout / name / args / code）。返回退出码。"""
    if a.cmd == "instances":
        rows = []
        for port in registered_ports():
            info = BridgeClient(port=port).ping(timeout=2.0)
            reg = registration_for_port(port)
            rows.append({"port": port, "online": bool(info), "pid": reg.get("pid"), "houdini": reg.get("houdini", ""),
                         "hip": (info or {}).get("hip_path") or (info or {}).get("hip_name") or ""})
        _print(rows)
        return 0
    if a.cmd == "tools":
        from houdini_agent.utils.ai_client import HOUDINI_TOOLS
        for t in HOUDINI_TOOLS:
            f = t.get("function") or {}
            print("%-34s %s" % (f.get("name", ""), (f.get("description") or "").strip().splitlines()[0][:100]))
        return 0
    client = _client(a.port, a.timeout)
    try:
        if a.cmd == "context":
            _print(client.request("scene_context", timeout=10.0))
        elif a.cmd == "tool":
            res = client.execute_tool(a.name, _args_json(a.args))
            _print(res)
            return 0 if not isinstance(res, dict) or res.get("success", True) else 2
        elif a.cmd == "py":
            code = decode_input(Path(a.code[1:]).read_bytes()) if a.code.startswith("@") else a.code
            res = client.execute_tool("execute_python", {"code": code})
            _print(res)
            return 0 if not isinstance(res, dict) or res.get("success", True) else 2
    except (OSError, RuntimeError) as e:
        print("错误：%s" % e, file=sys.stderr)
        return 1
    return 0
