# -*- coding: utf-8 -*-
"""App 侧：发现正在运行的 Blender（带 Houdini Agent Bridge）并向它发请求。

每个 Blender 登记 <data_root>/blender_bridges/<pid>.json（端口 45600 起）。进程已经没了的登记清掉。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import List, Optional

from houdini_agent.bridge.client import BridgeClient, BridgeBusyError, BridgeNoReplyError  # noqa: F401
from houdini_agent.plugins.unity.client import pid_alive, state_dir

_SELECTED = {"port": None}


def registrations() -> List[dict]:
    d = state_dir() / "blender_bridges"
    out = []
    for f in d.glob("*.json") if d.is_dir() else []:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            data["_file"] = str(f)
            out.append(data)
        except Exception:
            continue
    out.sort(key=lambda x: x.get("started_at") or 0, reverse=True)
    return out


def discover(prune: bool = True) -> List[dict]:
    """在线的实例（含 ping 信息）；主线程忙（在渲染、跑长脚本）的也算在线，带 unresponsive。进程没了的登记清掉。"""
    found = []
    for reg in registrations():
        port, pid = int(reg.get("port") or 0), int(reg.get("pid") or 0)
        info = BridgeClient(port=port).ping(timeout=1.5) if port else None
        if info is None or (info.get("pid") and int(info["pid"]) != pid):
            if prune and not pid_alive(pid):
                try:
                    os.remove(reg["_file"])
                except OSError:
                    pass
            continue
        merged = {k: v for k, v in reg.items() if not k.startswith("_")}
        merged.update({k: v for k, v in info.items() if v not in (None, "")})
        merged["port"] = port
        found.append(merged)
    for x in found:
        x["active"] = x["port"] == _SELECTED["port"]
    if found and not any(x["active"] for x in found):
        found[0]["active"] = True
    return found


def select(port: int) -> None:
    _SELECTED["port"] = int(port)


def active() -> Optional[dict]:
    for x in discover():
        if x["active"]:
            _SELECTED["port"] = x["port"]
            return x
    return None


def _timeout(name: str, args: dict) -> float:
    if name == "execute_python":
        return float(args.get("timeout") or 120) + 60.0
    if name in ("render", "bake"):
        return 7200.0
    if name in ("import_files", "export"):
        return 1800.0
    return 180.0


def wait_loaded(port: int, path: str, timeout: float = 120.0) -> Optional[dict]:
    """open_file 在 Blender 下一帧才加载：等 ping 里的文件变成目标（新建时等文件名变空）且主线程空闲。"""
    want = os.path.normcase(os.path.abspath(path)) if path else ""
    deadline = time.time() + timeout
    time.sleep(0.5)
    while time.time() < deadline:
        info = BridgeClient(port=port).ping(timeout=2.0)
        if info and not info.get("unresponsive") and not info.get("busy"):
            cur = info.get("file") or ""
            if (os.path.normcase(os.path.abspath(cur)) if cur else "") == want and float(info.get("main_lag") or 0) < 1.0:
                return info
        time.sleep(0.5)
    return None


def call(name: str, args: Optional[dict] = None) -> dict:
    """在 Blender 里执行一个工具。没有实例抛 LookupError。"""
    inst = active()
    if inst is None:
        raise LookupError("no Blender with the Houdini Agent bridge is running")
    args = dict(args or {})
    res = BridgeClient(port=inst["port"]).request("execute_tool", {"name": name, "args": args},
                                                  timeout=_timeout(name, args))
    if not isinstance(res, dict):
        return {"success": False, "error": "Blender 返回异常"}
    if name == "open_file" and res.get("success"):
        target = "" if args.get("new") else str(args.get("path") or "")
        info = wait_loaded(inst["port"], target)
        if info is None:
            return {"success": False, "error": "Blender 在 120 秒内没有加载完 %s；稍后用 blender_get_state 确认" % (target or "新文件")}
        return {"success": True, "result": "已打开 %s" % (target or "新文件（默认场景）")}
    return res
