# -*- coding: utf-8 -*-
"""Agent 能操作的软件：Houdini（内置）和插件带来的软件（Unreal Engine…），一视同仁。

- 每个软件可以在设置的「软件」页开关。关掉的软件：工具、系统提示词里的那一段、skill 路由都不给模型，
  也不在启动时探测或连接它。Houdini 的开关和插件的启用状态存在同一个文件（plugins.json，id "houdini"）。
- 第一次打开时问用户主要用哪些软件（onboarded() 为 False 时界面弹出选择），选完写 apps_chosen。
- 启动时不再弹窗让人打开 Houdini：已经开着并装好连接的软件自动连上；需要时由 Agent 用启动工具
  打开（启动前在对话里出确认卡片，见 LAUNCH_CONFIRM）。
"""

from __future__ import annotations

from typing import Dict, List, Optional

HOUDINI = "houdini"

# 内置工具里跟 Houdini 无关的（文件、网页、命令行、待办、skill、图片）：Houdini 关掉时照常可用
_GENERIC_BUILTIN = {
    "web_search", "fetch_webpage", "execute_shell", "add_todo", "update_todo",
    "read_image", "read_file", "list_directory", "run_skill", "list_skills",
}

# app_tools 里只对 Houdini 场景有意义的模块（其余模块是通用的：文件、后台任务、记忆、Meshy 资产库…）
_HOUDINI_APP_TOOL_MODULES = ("houdini_extra", "node_code", "checkpoints", "scene_panel_tools")

# 启动软件的调用：不管是否开着「每步确认」，都先在对话里出卡片让用户点
LAUNCH_CONFIRM = {
    "repair_houdini_connection": {"action": ("launch_houdini",)},
    "ue_setup": {"action": ("launch", "create_project")},
    "unity_setup": {"action": ("launch", "create_project")},
    "blender_setup": {"action": ("launch",)},
}


def needs_launch_confirm(tool_name: str, kwargs: dict) -> bool:
    rule = LAUNCH_CONFIRM.get(tool_name)
    if not rule:
        return False
    for key, values in rule.items():
        v = (kwargs or {}).get(key)
        if key == "action" and tool_name == "ue_setup" and v == "create_project" and (kwargs or {}).get("launch") is False:
            return False
        if v in values:
            return True
    return False


def launch_card(tool_name: str, kwargs: dict, lang: str = "zh") -> Optional[Dict]:
    """启动确认卡片的标题和说明；不是启动调用返回 None。"""
    if not needs_launch_confirm(tool_name, kwargs):
        return None
    from pathlib import Path
    kw = kwargs or {}
    en = lang == "en"
    if tool_name == "repair_houdini_connection":
        ver = str(kw.get("version") or "").strip()
        name = ("Houdini " + ver) if ver else "Houdini"
        return {"app": HOUDINI, "title": ("Open %s?" if en else "打开 %s？") % name,
                "detail": "The agent needs a live Houdini scene for this task." if en
                else "这个任务要在 Houdini 场景里做，打开后会自动连上。"}
    if tool_name == "blender_setup":
        f = str(kw.get("file") or "").strip()
        return {"app": "blender", "title": ("Open %s in Blender?" if en else "用 Blender 打开 %s？") % Path(f).name if f
                else ("Open Blender?" if en else "打开 Blender？"), "detail": f}
    if tool_name == "unity_setup":
        if kw.get("action") == "create_project":
            path = str(kw.get("path") or "").strip()
            return {"app": "unity", "title": ("Create and open Unity project %s?" if en else "新建并打开 Unity 工程 %s？")
                    % (Path(path).name or "NewProject"), "detail": path}
        proj = str(kw.get("project") or "").strip()
        note = ("Adds the Houdini Agent bridge package to the project if it isn't there yet." if en
                else "工程里还没有 Houdini Agent Bridge 包时会先装上。")
        return {"app": "unity", "title": ("Open %s in Unity?" if en else "用 Unity 打开工程 %s？") % (Path(proj).name or "?"),
                "detail": (proj + "\n" + note) if proj else note}
    if kw.get("action") == "create_project":
        name = str(kw.get("name") or "").strip() or "NewProject"
        return {"app": "unreal", "title": ("Create and open UE project %s?" if en else "新建并打开 UE 工程 %s？") % name,
                "detail": str(kw.get("location") or "")}
    proj = str(kw.get("project") or "").strip()
    if proj:
        return {"app": "unreal", "title": ("Open %s in Unreal?" if en else "用 Unreal 打开工程 %s？") % Path(proj).stem,
                "detail": proj}
    return {"app": "unreal", "title": "Open Unreal Editor?" if en else "打开 Unreal 编辑器？", "detail": ""}


# ─────────────────────────── 启用状态 ───────────────────────────
# 软件就是 kind="app" 的内置插件（plugins/houdini、plugins/unreal），启用状态由 plugins 统一管理。

def _state() -> dict:
    from houdini_agent import plugins
    return plugins._read_state()


def houdini_enabled() -> bool:
    return is_enabled(HOUDINI)


def is_enabled(app_id: str) -> bool:
    from houdini_agent import plugins
    return plugins.is_enabled(app_id)


def generation() -> int:
    """开关、安装、卸载每变一次加一；会话记着自己按哪一代建的，每轮开始时对不上就重建（见 sync_session）。"""
    from houdini_agent import plugins
    return plugins.generation()


def set_enabled(app_id: str, on: bool) -> None:
    from houdini_agent import plugins
    plugins.set_enabled(app_id, on)


def onboarded() -> bool:
    return bool(_state().get("apps_chosen"))


def choose(app_ids: List[str]) -> None:
    """首次选择：勾上的软件启用，其余停用，并记下已经选过。"""
    from houdini_agent import plugins
    chosen = set(app_ids or [])
    for a in all_apps():
        set_enabled(a["id"], a["id"] in chosen)
    with plugins._lock:
        st = _state()
        st["apps_chosen"] = True
        plugins._write_state(st)


def all_apps() -> List[Dict]:
    """[{id, name, name_en, description, description_en, builtin}]：Houdini 在前，然后是其它软件插件。"""
    from houdini_agent import plugins
    apps = [p for p in plugins.all_plugins() if p.is_app]
    apps.sort(key=lambda p: p.id != HOUDINI)
    return [{"id": p.id, "name": p.name, "name_en": p.name_en, "builtin": p.id == HOUDINI,
             "description": p.description, "description_en": p.description_en} for p in apps]


# ─────────────────────────── Houdini 工具 ───────────────────────────

_houdini_names: Optional[set] = None


def houdini_tool_names() -> set:
    """只对 Houdini 有意义的工具名（内置场景工具、连接工具、Houdini 侧 app_tools、Meshy 的导入导出）。"""
    global _houdini_names
    if _houdini_names is not None:
        return _houdini_names
    names = set()
    try:
        from houdini_agent.utils.ai_client import HOUDINI_TOOLS
        names |= {(t.get("function") or {}).get("name") for t in HOUDINI_TOOLS} - _GENERIC_BUILTIN
    except Exception as e:
        print("[apps] HOUDINI_TOOLS unavailable:", e)
    try:
        from houdini_agent.bridge.doctor import CONNECTION_TOOLS
        names |= {(t.get("function") or {}).get("name") for t in CONNECTION_TOOLS}
    except Exception:
        pass
    try:
        import importlib
        for m in _HOUDINI_APP_TOOL_MODULES:
            mod = importlib.import_module("houdini_agent.core.app_tools." + m)
            tools = getattr(mod, "TOOLS", None) or []
            names |= {(t.get("function") or {}).get("name") for t in (tools() if callable(tools) else tools)}
    except Exception as e:
        print("[apps] houdini app_tools unavailable:", e)
    try:
        from houdini_agent.meshy.schemas import HOUDINI_TOOLS as MESHY_HOU
        names |= set(MESHY_HOU)
    except Exception:
        pass
    names.discard(None)
    _houdini_names = names
    return names


def drop_disabled_tools(tools: List[dict]) -> List[dict]:
    """去掉停用软件的工具（目前只管 Houdini；插件的工具由 plugins / tool_search 管）。"""
    if houdini_enabled():
        return list(tools)
    hn = houdini_tool_names()
    return [t for t in tools if (t.get("function") or {}).get("name") not in hn]


def refresh_session(session) -> None:
    """软件开关变了：按新状态重建会话的工具和系统提示词（下一条消息起生效，提示词缓存失效一次）。
    之前用 tool_search 加载过的工具回到延迟列表；连着的软件的常用工具每轮开始时会重新放进来。"""
    session._apps_gen = generation()
    session.rebuild_tools()
    try:
        from houdini_agent.core.system_prompt import build_system_prompt
        session.system_prompt = build_system_prompt() + (getattr(session, "_system_note", "") or "")
    except Exception as e:
        print("[apps] system prompt rebuild failed:", e)


def sync_session(session) -> None:
    """每轮开始调：会话是在上次开关变化之前建的（后台会话、复用池里的后端），就按现在的状态重建。"""
    if getattr(session, "_apps_gen", None) != generation():
        refresh_session(session)
