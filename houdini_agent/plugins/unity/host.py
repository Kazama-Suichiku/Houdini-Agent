# -*- coding: utf-8 -*-
"""Unity 连接状态（插件 host 模块）：每个连上 Bridge 的编辑器一行，给每轮的「已连接的软件」提醒和界面用。"""

import threading
import time

_CACHE = {"t": 0.0, "lines": []}
_LOCK = threading.Lock()
TTL = 3.0


def _line(x):
    s = "Unity Editor %s" % x.get("unity", "") if x.get("unity") else "Unity Editor"
    name, proj = x.get("project_name") or "", x.get("project") or ""
    if name or proj:
        s += " — project %s" % (name or proj)
        if name and proj:
            s += " (%s)" % proj
    if x.get("reloading"):
        s += " [compiling / reloading scripts]"
    if x.get("active"):
        s += " [unity_* target]"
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
    """有 Unity 编辑器进程在跑（不管有没有加载 Bridge）。"""
    from . import setup
    return bool(setup.running_editors())


def open_targets(lang: str = "zh"):
    """设置「软件」页「打开」菜单：Unity Hub 里最近的工程。"""
    from . import setup
    return [{"id": p["path"], "label": p["name"], "detail": "Unity %s · %s" % (p["version"], p["last_opened"])}
            for p in setup.recent_projects(limit=8)]


def open_app(target: str = "", lang: str = "zh") -> str:
    """打开 Unity 工程（target 是工程目录）；工程里没装 Bridge 包时先装上。返回给用户看的一句话。"""
    from pathlib import Path
    from . import setup
    en = lang == "en"
    if not target:
        raise ValueError("Pick a project to open" if en else "请选择要打开的工程")
    ver = setup.project_version(target)
    editor = setup.editor_for_version(ver)
    if editor is None:
        raise RuntimeError(("Unity %s is not installed; install it from Unity Hub" if en else "没有安装 Unity %s，请在 Unity Hub 里安装") % ver)
    if setup.installed_rev(target) != setup.BRIDGE_REV:
        setup.install_package(target)
    setup.launch(target, editor)
    name = Path(target).name
    return ("Opening %s in Unity %s; it connects when the bridge is ready" % (name, ver) if en
            else "正在用 Unity %s 打开工程 %s，Bridge 就绪后自动连上" % (ver, name))
