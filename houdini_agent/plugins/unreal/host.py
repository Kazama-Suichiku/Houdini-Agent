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


def running() -> bool:
    """有 UnrealEditor 进程在跑（不管有没有加载 Bridge）。"""
    from . import setup
    return bool(setup.running_editors())


def open_targets(lang: str = "zh"):
    """设置「软件」页「打开」菜单：最近打开的工程（最新的在前），最后一项只开编辑器。"""
    from . import projects
    en = lang == "en"
    out = [{"id": p["path"], "label": p["name"],
            "detail": "UE %s · %s" % (p["engine"], p["last_opened"]) if p.get("engine") else p["last_opened"]}
           for p in projects.recent_projects(limit=8)]
    out.append({"id": "", "label": "Editor only (project browser)" if en else "只打开编辑器（工程浏览器）", "detail": ""})
    return out



def open_app(target: str = "", lang: str = "zh") -> str:
    """打开 UE：target 是 .uproject 路径，空串只开编辑器。返回给用户看的一句话。"""
    from pathlib import Path
    from . import setup
    engine, _proc = setup.launch(target)
    ver = engine.get("version", "")
    if lang == "en":
        return "Opening %s in UE %s; it connects when the bridge is ready" % (Path(target).stem if target else "the editor", ver)
    return "正在用 UE %s 打开%s，Bridge 就绪后自动连上" % (ver, ("工程 " + Path(target).stem) if target else "编辑器")
