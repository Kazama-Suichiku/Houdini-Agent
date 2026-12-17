# -*- coding: utf-8 -*-
"""App 侧工具框架（app_tools）——新增工具的统一挂载点。

每个功能模块（本包下的 .py）导出：
    TOOLS     : list[dict]      OpenAI function schema 列表
    READONLY  : set[str]        只读工具名（Ask/Plan 规划阶段可用）
    CONFIRM   : set[str]        确认模式下需要用户批准的工具名
    DEFERRED  : set[str]        延迟加载工具名（只在 tool_search 里露出名字）
    handle(ctx, name, kwargs) -> dict | None
        命中返回结果 dict（{"success", "result"/"error", ...}），未命中返回 None。

ctx 是 UI Controller（或测试里的替身），模块只通过下面这些成员访问它，
且全部用 getattr 容错：
    ctx.app_run_tool(name, **kwargs)     走完整执行链调用其它工具（含 bridge/主线程）
    ctx.app_houdini_python(code, timeout=None, undo_label="") -> {"success","stdout","value","error"}
    ctx.app_enqueue_feedback(text, label)  后台完成 → 下一轮投递给 Agent
    ctx.app_active_hip() -> str
    ctx.app_cache_dir() -> pathlib.Path
    ctx.app_session                       当前 AgentSession（可能为 None）
    ctx.app_model_info() -> dict          {"model","provider","context_limit","supports_vision","mode"}
    ctx.app_tool_progress(name, text)     运行中的工具在界面上那一行显示一句进度（空串清掉）
    ctx.app_stop_requested() -> bool      用户按了停止
    ctx.app_community_card(prep) -> dict   显示社区发布确认卡并等用户操作（只有桌面 App 有）
    ctx.app_community_thread_card(draft) -> dict  显示社区发帖确认卡并等用户操作（只有桌面 App 有）
    ctx.app_show_video(path, fps) -> dict  在对话里放视频 / 图片序列预览卡（只有桌面 App 有）
    ctx.app_add_block(block)               往当前回复里放一个界面块（如 plugin_suggest 安装卡片；只有桌面 App 有）
    ctx.app_connectors_changed()           会话里的连接器开关 / 状态变了（输入框 + 菜单刷新）

分派顺序由 controller 决定：确认门之后、连接工具/bridge 之前调用 dispatch()。
"""

from __future__ import annotations

import importlib
import traceback
from typing import Any, Dict, Iterable, List, Optional

# 模块按顺序加载；单个模块失败不影响其它模块（打印后跳过）。
_MODULE_NAMES = (
    "file_ops",        # write_file / edit_file / glob_files / grep_files
    "bg_jobs",         # execute_shell(run_in_background) / get_background_job / stop_background_job
    "subagent",        # run_subagent
    "mcp_external",    # connectors_status / set_connector_enabled / reconnect_connector + mcp__<server>__<tool>
    "plugin_tools",    # list_plugins / search_plugins / suggest_plugins（插件目录，安装卡片）
    "memory_tools",    # save_memory / forget_memory
    "houdini_extra",   # get_geometry_info 兜底 / run_rop / capture_houdini_window / save_as_hda
    "node_code",       # read_node_code / edit_node_code
    "checkpoints",     # scene checkpoint（list/restore）
    "skill_tools",     # create_skill
    "schedule_tools",  # schedule_task / list / cancel
    "scene_panel_tools",  # list / get / save / delete_scene_panel（跟着 .hip 走的场景面板）
    "meshy_library_tools",  # meshy_library_search / view / fetch / sync（Meshy 资产库本地索引）
    "community_tools", # community_create_draft / prepare_publish / prepare_update / my_posts / draft_thread（社区）
    "media_tools",     # show_video（对话里预览视频 / 图片序列）
    "tool_search",     # tool_search（延迟加载）
)

_modules: Optional[List[Any]] = None


def _load() -> List[Any]:
    global _modules
    if _modules is not None:
        return _modules
    mods = []
    for name in _MODULE_NAMES:
        try:
            mods.append(importlib.import_module("%s.%s" % (__name__, name)))
        except ModuleNotFoundError as e:
            # 模块尚未实现（或被裁剪）——静默跳过
            if e.name and e.name.endswith(name):
                continue
            print("[app_tools] %s 加载失败: %s" % (name, e))
        except Exception as e:
            print("[app_tools] %s 加载失败: %s" % (name, e))
            traceback.print_exc()
    _modules = mods
    return mods


def _plugin_modules() -> List[Any]:
    try:
        from houdini_agent import plugins
        return plugins.enabled_tool_modules()
    except Exception as e:
        print("[app_tools] 插件工具加载失败: %s" % e)
        return []


def modules() -> List[Any]:
    """内置模块 + 启用插件的工具模块（插件随启用状态变化，每次现取）。"""
    mods = list(_load())
    i = next((k for k, m in enumerate(mods) if m.__name__.endswith(".tool_search")), len(mods))
    return mods[:i] + _plugin_modules() + mods[i:]        # tool_search 保持最后


def _collect(attr: str) -> set:
    out = set()
    for m in modules():
        out |= set(getattr(m, attr, ()) or ())
    return out


def all_schemas(include_deferred: bool = False) -> List[dict]:
    """全部 schema；默认不含 DEFERRED（它们由 tool_search 按需加载）。"""
    deferred = set() if include_deferred else deferred_names()
    out: List[dict] = []
    seen = set()
    for m in modules():
        tools = getattr(m, "TOOLS", None)
        if callable(tools):
            try:
                tools = tools()
            except Exception as e:
                print("[app_tools] %s.TOOLS() 失败: %s" % (m.__name__, e))
                tools = []
        for t in tools or []:
            n = (t.get("function") or {}).get("name")
            if not n or n in seen or n in deferred:
                continue
            seen.add(n)
            out.append(t)
    return out


def readonly_names() -> set:
    return _collect("READONLY")


def confirm_names() -> set:
    return _collect("CONFIRM")


def deferred_names() -> set:
    """延迟工具名：模块声明的 DEFERRED + 启用插件的全部工具（插件工具一律延迟）。"""
    out = _collect("DEFERRED")
    for m in _plugin_modules():
        out |= {(t.get("function") or {}).get("name") for t in (getattr(m, "TOOLS", None) or [])}
    out.discard(None)
    return out


def dispatch(ctx: Any, name: str, kwargs: Dict[str, Any]) -> Optional[dict]:
    """依次询问各模块（含启用的插件）；第一个返回非 None 的结果胜出。"""
    for m in modules():
        h = getattr(m, "handle", None)
        if h is None:
            continue
        try:
            res = h(ctx, name, kwargs or {})
        except Exception as e:
            traceback.print_exc()
            return {"success": False, "error": "%s 执行异常: %s" % (name, e)}
        if res is not None:
            return res
    return None


def names(schemas: Iterable[dict]) -> List[str]:
    return [(t.get("function") or {}).get("name", "") for t in schemas]
