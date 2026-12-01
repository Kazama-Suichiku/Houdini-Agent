# -*- coding: utf-8 -*-
"""plugins/ 目录插件注册的工具（HookManager.register_tool / @tool）。

插件在 App 进程里加载、在 App 进程里执行（bridge 模式下 Houdini 进程里没有插件）。
插件工具可能有副作用，全部纳入确认门。
"""

from __future__ import annotations

CONFIRM: set = set()      # TOOLS() 时就地填入插件工具名
READONLY: set = set()
DEFERRED: set = set()


def _manager():
    from houdini_agent.utils.hooks import get_hook_manager, load_all_plugins
    load_all_plugins()          # 幂等：只在首次扫描 plugins/
    return get_hook_manager()


def TOOLS():
    try:
        tools = list(_manager().get_external_tools() or [])
    except Exception as e:
        print("[plugin_tools] 插件加载失败:", e)
        return []
    CONFIRM.clear()
    CONFIRM.update((t.get("function") or {}).get("name") for t in tools if t.get("function"))
    return tools


def handle(ctx, name, kw):
    try:
        hm = _manager()
    except Exception:
        return None
    if not hm.has_external_tool(name):
        return None
    return hm.execute_external_tool(name, kw)
