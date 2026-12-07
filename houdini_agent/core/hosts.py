# -*- coding: utf-8 -*-
"""已连接的 3D 软件：Houdini（内置）+ 启用的插件（Unreal Engine…）。

每轮开始（worker 线程）由 controller 调 turn_start：
- 把「现在连着哪些软件、各自打开了什么」作为 system-reminder 交给会话（内容变了才再发一次）；
- 插件的软件连上时，把它的常用工具（plugin.json 的 core_tools）从延迟列表直接放进工具列表，
  模型不用先 tool_search。
界面上的连接状态也从这里取（connected_apps）。
"""

from __future__ import annotations

import os
from typing import Dict, List

from houdini_agent.core.app_tools import tool_search as _ts


def _houdini_lines(ctl) -> List[str]:
    insts = list(getattr(ctl, "_houdini_instances", None) or [])
    out = []
    for i in insts:
        ver = str(i.get("houdini") or "").strip()
        hip = str(i.get("hip_path") or i.get("path") or i.get("hip_name") or "").strip()
        s = "Houdini %s" % ver if ver else "Houdini"
        s += " — scene %s" % hip if hip else " — no scene saved yet"
        if len(insts) > 1 and i.get("active"):
            s += " [scene tools target]"
        out.append(s)
    return out


def connected_apps(ctl) -> List[Dict]:
    """[{id, name, lines}]：当前连上的软件（Houdini 在前），没连上的不列。"""
    from houdini_agent import plugins
    apps = []
    from houdini_agent.core import apps as _apps
    h = _houdini_lines(ctl) if _apps.houdini_enabled() else []
    if h:
        apps.append({"id": "houdini", "name": "Houdini", "lines": h})
    for p in plugins.enabled_plugins():
        lines = plugins.host_status(p.id)
        if lines:
            apps.append({"id": p.id, "name": p.name_en or p.name, "lines": lines})
    return apps


def reminder_text(apps: List[Dict]) -> str:
    if not apps:
        return ("<system-reminder>\nConnected apps: none. Chat, files, web and Meshy generation work; "
                "scene tools need a 3D app to be connected.\n</system-reminder>")
    rows = ["- " + line for a in apps for line in a["lines"]]
    return "<system-reminder>\nConnected apps:\n%s\n</system-reminder>" % "\n".join(rows)


def promote(session, names) -> List[str]:
    """把延迟工具里的这些直接放进会话工具列表（幂等）；返回新放进去的名字。"""
    _ts.apply(session)
    deferred = dict(getattr(session, "deferred_tools", None) or {})
    picked = [n for n in names if n in deferred]
    if not picked:
        return []
    have = {_ts._name(t) for t in session.tools}
    tools = [t for t in session.tools if _ts._name(t) != "tool_search"]
    tools += [deferred.pop(n) for n in picked if n not in have]
    session.deferred_tools = deferred
    session.tools = tools + ([_ts.build_schema(deferred)] if deferred else [])
    return picked


def turn_start(ctl) -> List[Dict]:
    """每轮开始：设置会话的连接提醒，提升已连接插件的常用工具。返回 connected_apps。"""
    from houdini_agent import plugins
    sess = getattr(ctl, "_session", None)
    try:
        apps = connected_apps(ctl)
    except Exception as e:
        print("[hosts] status failed:", e)
        apps = []
    if sess is None:
        return apps
    try:
        from houdini_agent.core import apps as _apps
        _apps.sync_session(sess)
    except Exception as e:
        print("[hosts] apps sync failed:", e)
    sess.hosts_reminder = reminder_text(apps)
    for a in apps:
        p = plugins.get(a["id"])
        if p and p.core_tools:
            try:
                promote(sess, p.core_tools)
            except Exception as e:
                print("[hosts] promote %s tools failed: %s" % (a["id"], e))
    return apps


def short_label(app: Dict) -> str:
    """界面上的短标签：Houdini 用实例标签，插件取第一行的软件名 + 工程名。"""
    line = (app.get("lines") or [""])[0]
    if " — project " in line:
        head, proj = line.split(" — project ", 1)
        proj = proj.split(" (")[0]
        return "%s · %s" % (head.replace("Unreal Editor", "UE"), os.path.basename(proj))
    return line.split(" — ")[0]
