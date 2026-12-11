# -*- coding: utf-8 -*-
"""App 侧：发现正在运行的 Unity 编辑器（带 Houdini Agent Bridge）并向它发请求。

Unity 侧每个编辑器登记 <data_root>/unity_bridges/<pid>.json（端口 45400 起）。脚本编译、进出 Play 时
Unity 会重载 C# 域，Bridge 关掉端口并在登记里写 reloading=true，重载完再开：这段时间里实例算「重载中」，
call() 等它回来再发，不当成断开。进程已经没了的登记才清掉。
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import List, Optional

from houdini_agent.bridge.client import BridgeClient, BridgeBusyError, BridgeNoReplyError  # noqa: F401
from houdini_agent.utils.app_dirs import data_root

_SELECTED = {"port": None}
RELOAD_WAIT = 180.0


def state_dir() -> Path:
    d = os.environ.get("HAGENT_STATE_DIR")
    return Path(d) if d else data_root()


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))     # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == 259                               # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def registrations() -> List[dict]:
    d = state_dir() / "unity_bridges"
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
    """在线的实例（含 ping 信息）+ 正在重载的实例（reloading=True）；进程没了的登记清掉。"""
    found = []
    for reg in registrations():
        port = int(reg.get("port") or 0)
        pid = int(reg.get("pid") or 0)
        info = BridgeClient(port=port).ping(timeout=1.5) if port else None
        if info is None or (info.get("pid") and int(info["pid"]) != pid):
            if pid_alive(pid):
                merged = {k: v for k, v in reg.items() if not k.startswith("_")}
                merged.update(port=port, reloading=True)
                found.append(merged)
            elif prune:
                try:
                    os.remove(reg["_file"])
                except OSError:
                    pass
            continue
        merged = {k: v for k, v in reg.items() if not k.startswith("_")}
        merged.update({k: v for k, v in info.items() if v not in (None, "")})
        merged.update(port=port, reloading=False)
        found.append(merged)
    for x in found:
        x["active"] = x["port"] == _SELECTED["port"]
    if found and not any(x["active"] for x in found):
        live = [x for x in found if not x["reloading"]] or found
        live[0]["active"] = True
    return found


def select(port: int) -> None:
    _SELECTED["port"] = int(port)


def active() -> Optional[dict]:
    for x in discover():
        if x["active"]:
            _SELECTED["port"] = x["port"]
            return x
    return None


def wait_ready(pid: int, timeout: float = RELOAD_WAIT, should_stop=None) -> Optional[dict]:
    """等这个 Unity 进程重载完、Bridge 能回答且没在编译；返回实例信息，超时或进程没了返回 None。
    按 pid 找而不是盯端口：重载后 Bridge 绑回原端口失败时会换一个。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        inst = next((x for x in discover() if int(x.get("pid") or 0) == int(pid)), None)
        if inst is None:
            return None
        if not inst.get("reloading") and not inst.get("unresponsive") and not inst.get("compiling"):
            select(inst["port"])
            return inst
        if should_stop is not None and should_stop():
            return None
        time.sleep(1.0)
    return None


def call(name: str, args: Optional[dict] = None, timeout: Optional[float] = None, should_stop=None) -> dict:
    """在 Unity 里执行一个工具。没有实例抛 LookupError；实例在重载时先等它回来。"""
    inst = active()
    if inst is None:
        raise LookupError("no Unity editor with the Houdini Agent bridge is running")
    if inst.get("reloading") or inst.get("compiling"):
        inst = wait_ready(int(inst.get("pid") or 0), should_stop=should_stop)
        if inst is None:
            raise BridgeNoReplyError("Unity 在 %.0f 秒内没有完成脚本编译 / 域重载" % RELOAD_WAIT)
    port = inst["port"]
    args = dict(args or {})
    t = timeout or (max(60.0, float(args.get("timeout") or 60) + 150.0) if name == "execute_csharp" else 180.0)
    res = BridgeClient(port=port).request("execute_tool", {"name": name, "args": args}, timeout=t)
    return res if isinstance(res, dict) else {"success": False, "error": "Unity 返回异常"}
