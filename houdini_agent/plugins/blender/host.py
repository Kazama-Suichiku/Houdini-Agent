# -*- coding: utf-8 -*-
"""Blender 连接状态（插件 host 模块）：每个连上 Bridge 的 Blender 一行，给每轮的「已连接的软件」提醒和界面用。"""

import threading
import time

_CACHE = {"t": 0.0, "lines": []}
_LOCK = threading.Lock()
TTL = 3.0


def _line(x):
    s = "Blender %s" % x.get("blender", "")
    s += " — %s" % (x.get("file") or "unsaved new file")
    if x.get("dirty"):
        s += " (unsaved changes)"
    if x.get("busy") or x.get("unresponsive"):
        s += " [busy]"
    if x.get("active"):
        s += " [blender_* target]"
    return s


def status():
    from . import client, setup
    setup.sync_async(True)
    with _LOCK:
        if time.monotonic() - _CACHE["t"] < TTL:
            return list(_CACHE["lines"])
    insts = client.discover(prune=True)
    many = len(insts) > 1
    lines = [_line(dict(x, active=x.get("active") and many)) for x in insts]
    with _LOCK:
        _CACHE.update(t=time.monotonic(), lines=lines)
    return list(lines)


def running() -> bool:
    from . import setup
    return bool(setup.running_executables())


def on_enabled(on: bool) -> None:
    from . import setup
    setup.sync_async(on)


def open_targets(lang: str = "zh"):
    """设置「软件」页「打开」菜单：最近打开的 .blend。"""
    from . import setup
    return [{"id": f["path"], "label": f["name"], "detail": f["modified"]} for f in setup.recent_files(limit=8)]


def open_app(target: str = "", lang: str = "zh") -> str:
    from pathlib import Path
    from . import setup
    en = lang == "en"
    info = setup.launch(target or "")
    ver = info["blender"]["version"]
    if target:
        return ("Opening %s in Blender %s; it connects when Blender is ready" % (Path(target).name, ver) if en
                else "正在用 Blender %s 打开 %s，启动后自动连上" % (ver, Path(target).name))
    return "Starting Blender %s; it connects when ready" % ver if en else "正在启动 Blender %s，启动后自动连上" % ver
