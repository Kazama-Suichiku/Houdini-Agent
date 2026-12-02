# -*- coding: utf-8 -*-
"""App 侧：发现正在运行的 UE 编辑器（带 Houdini Agent Bridge）并向它发请求。

UE 侧每个编辑器实例登记 %LOCALAPPDATA%/HoudiniAgent/ue_bridges/<pid>.json（端口 45300 起）。
请求走与 Houdini Bridge 相同的 BridgeClient（连得上不回话 = 忙，连不上 = 不在）。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import List, Optional

from houdini_agent.bridge.client import BridgeClient, BridgeBusyError, BridgeNoReplyError  # noqa: F401

_SELECTED = {"port": None}


def state_dir() -> Path:
    d = os.environ.get("HAGENT_STATE_DIR")
    return Path(d) if d else Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "HoudiniAgent"


def registrations() -> List[dict]:
    """登记的 UE 实例（新到旧）。"""
    d = state_dir() / "ue_bridges"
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
    """探测所有登记实例：在线的返回 ping 信息（含 project / engine / main_lag）；连不上的清掉登记。"""
    found = []
    for reg in registrations():
        port = int(reg.get("port") or 0)
        if not port:
            continue
        info = BridgeClient(port=port).ping(timeout=1.5)
        if info is None:
            if prune:
                try:
                    os.remove(reg["_file"])
                except OSError:
                    pass
            continue
        merged = {k: v for k, v in reg.items() if not k.startswith("_")}
        merged.update({k: v for k, v in info.items() if v not in (None, "")})
        merged["port"] = port
        merged["active"] = (port == _SELECTED["port"])
        found.append(merged)
    if found and not any(x["active"] for x in found):
        found[0]["active"] = True
    return found


def select(port: int) -> None:
    _SELECTED["port"] = int(port)


def active_port() -> Optional[int]:
    """当前要用的 UE 实例端口：选中的还在就用它，否则用最新启动的在线实例。"""
    insts = discover()
    for x in insts:
        if x["active"]:
            _SELECTED["port"] = x["port"]
            return x["port"]
    return None


def call(name: str, args: Optional[dict] = None, timeout: Optional[float] = None) -> dict:
    """在 UE 里执行一个工具。没有在线实例时抛 LookupError。"""
    port = active_port()
    if port is None:
        raise LookupError("no UE editor with the Houdini Agent bridge is running")
    args = dict(args or {})
    t = timeout or (max(60.0, float(args.get("timeout") or 60) + 30.0) if name == "execute_python" else 180.0)
    res = BridgeClient(port=port).request("execute_tool", {"name": name, "args": args}, timeout=t)
    return res if isinstance(res, dict) else {"success": False, "error": "UE 返回异常"}


def stop_all() -> None:
    """停止：通知所有在线 UE 实例中断正在执行的 Python。"""
    for reg in registrations():
        try:
            BridgeClient(port=int(reg.get("port") or 0)).request("stop", timeout=2.0)
        except Exception:
            pass
