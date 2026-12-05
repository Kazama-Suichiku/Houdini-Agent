# -*- coding: utf-8 -*-
"""UE 连接状态（插件 host 模块）：每个连上 Bridge 的编辑器一行，给每轮的「已连接的软件」提醒和界面用。"""

import threading
import time

_CACHE = {"t": 0.0, "lines": []}
_LOCK = threading.Lock()
TTL = 3.0           # 每轮开始和界面轮询都会调：几秒内复用上次的探测结果


def _line(x):
    engine = str(x.get("engine") or "").split("-")[0]
    name = x.get("project_name") or ""
    proj = x.get("project") or ""
    s = "Unreal Editor %s" % engine if engine else "Unreal Editor"
    if name or proj:
        s += " — project %s" % (name or proj)
        if name and proj:
            s += " (%s)" % proj
    if x.get("active"):
        s += " [ue_* target]"
    return s


def status():
    with _LOCK:
        if time.monotonic() - _CACHE["t"] < TTL:
            return list(_CACHE["lines"])
    from . import client
    insts = client.discover(prune=True)
    many = len(insts) > 1
    lines = [_line(dict(x, active=x.get("active") and many)) for x in insts]
    with _LOCK:
        _CACHE.update(t=time.monotonic(), lines=lines)
    return list(lines)
