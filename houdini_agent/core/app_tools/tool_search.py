# -*- coding: utf-8 -*-
"""延迟工具按需加载（对齐 Claude Code 的 ToolSearch）。

低频工具（NetworkBox、性能剖析、跨实例操作、Meshy 全家、外部 MCP 工具……）
不再每次请求都把完整 schema 发给模型——只在 tool_search 的描述里列出名字和
一句话用途。模型需要时调用 tool_search(query="select:a,b") 或关键词搜索，
结果携带 `_add_tools`，agent loop 把这些 schema 追加进本轮后续请求的工具列表，
同时写回 session.tools（后续轮次也可用）。

好处：每轮省几千 token；工具少了模型选工具更准。
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

# 核心工具里的低频者（名字必须与 schema 完全一致）
STATIC_DEFERRED = {
    "list_network_boxes", "get_node_positions",
    "perf_start_profile", "perf_stop_and_report",
    "run_in_houdini_instance", "transfer_nodes_between_instances", "close_houdini_instance",
    "find_nodes_by_param",
}
MESHY_PREFIX = "meshy_"
# 资产库是生成之前的第一步（先找能复用的），Agent 不用先 tool_search 就能看到
ALWAYS_LOADED_PREFIX = "meshy_library_"
MESHY_EXTRA = {"import_rigged_character", "export_node_to_glb", "import_3d_asset"}


def _name(t: dict) -> str:
    return (t.get("function") or {}).get("name", "") if isinstance(t, dict) else ""


def _short(desc: str, n: int = 46) -> str:
    d = re.sub(r"\s+", " ", str(desc or "")).strip()
    d = re.sub(r"^【[^】]*】", "", d)
    cut = re.split(r"[。；;.!！?？\n]", d, 1)[0]
    return cut[:n] + ("…" if len(cut) > n else "")


def deferred_name_set(extra: set = frozenset()) -> set:
    names = set(STATIC_DEFERRED) | set(extra)
    try:
        from houdini_agent.core import app_tools
        names |= app_tools.deferred_names()
    except Exception:
        pass
    try:
        from houdini_agent.core.app_tools import mcp_external
        fn = getattr(mcp_external, "deferred_candidates", None)
        if fn:
            names |= set(fn() or ())
    except Exception:
        pass
    return names


def split(tools: List[dict]) -> Tuple[List[dict], Dict[str, dict]]:
    """把工具列表拆成 (立即加载, 延迟字典)。"""
    names = deferred_name_set()
    active, deferred = [], {}
    for t in tools:
        n = _name(t)
        if n and (n in names or (n.startswith(MESHY_PREFIX) and not n.startswith(ALWAYS_LOADED_PREFIX)) or n in MESHY_EXTRA):
            deferred[n] = t
        else:
            active.append(t)
    # app_tools 中声明为 DEFERRED 的工具不在 all_schemas() 默认输出里——补进来
    try:
        from houdini_agent.core import app_tools
        dn = app_tools.deferred_names()
        for t in app_tools.all_schemas(include_deferred=True):
            n = _name(t)
            if n in dn and n not in deferred:
                deferred[n] = t
    except Exception:
        pass
    # 停用的软件（Houdini）的工具一个都不留，延迟列表里也不列
    try:
        from houdini_agent.core import apps
        if not apps.houdini_enabled():
            hn = apps.houdini_tool_names()
            active = [t for t in active if _name(t) not in hn]
            deferred = {n: t for n, t in deferred.items() if n not in hn}
    except Exception:
        pass
    return active, deferred


def _mcp_group(n: str) -> str:
    """mcp__<server>__<tool> → server（工具名本身可能含 __，按第一个分隔切）。"""
    return n[5:].split("__", 1)[0] if n.startswith("mcp__") else ""


def build_schema(deferred: Dict[str, dict]) -> dict:
    lines = ["%s — %s" % (n, _short((t.get("function") or {}).get("description", "")))
             for n, t in sorted(deferred.items()) if not n.startswith("mcp__")]
    # 连接器可能有上百个工具：每个服务器一行，只列工具名（完整定义按需加载）
    groups: Dict[str, List[str]] = {}
    for n in sorted(deferred):
        if n.startswith("mcp__"):
            groups.setdefault(_mcp_group(n), []).append(n.split("__", 2)[2])
    for srv, names in groups.items():
        lines.append("连接器 %s（mcp__%s__<工具>，%d 个）: %s" % (srv, srv, len(names), ", ".join(names)))
    desc = ("加载低频工具的完整定义后才能调用它们。用 query=\"select:名字1,名字2\" 精确加载，"
            "或用关键词搜索（返回最匹配的若干个并自动加载）。加载后本轮和后续轮次都可直接调用。"
            "可加载的工具：\n" + "\n".join(lines))
    return {"type": "function", "function": {
        "name": "tool_search",
        "description": desc,
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string",
                      "description": "select:name1,name2 精确加载；或关键词（如 \"network box 分组\"、\"meshy 绑定\"）"},
            "max_results": {"type": "integer", "description": "关键词搜索最多加载几个，默认 5"},
        }, "required": ["query"]}}}


def apply(session) -> None:
    """对 session.tools 做一次延迟拆分（幂等）。"""
    if getattr(session, "_deferral_applied", False):
        return
    tools = list(getattr(session, "tools", []) or [])
    active, deferred = split(tools)
    if not deferred:
        session.deferred_tools = {}
        session._deferral_applied = True
        return
    session.deferred_tools = deferred
    session.tools = active + [build_schema(deferred)]
    session._deferral_applied = True


def refresh_plugins(session) -> None:
    """插件启用状态变化后重建会话的延迟工具与 tool_search 索引：
    停用插件的工具（含已加载的）全部移除，新启用插件的工具进入延迟列表。
    工具列表变了，下一次请求的提示词缓存会失效一次。"""
    from houdini_agent import plugins
    from houdini_agent.core import app_tools
    on = {n for p in plugins.enabled_plugins() for n in plugins.tool_names(p.id)}
    drop = {n for p in plugins.all_plugins() for n in plugins.tool_names(p.id)} - on
    tools = [t for t in (getattr(session, "tools", None) or [])
             if _name(t) != "tool_search" and _name(t) not in drop]
    deferred = {n: t for n, t in (getattr(session, "deferred_tools", None) or {}).items() if n not in drop}
    have = {_name(t) for t in tools}
    for t in app_tools.all_schemas(include_deferred=True):
        n = _name(t)
        if n in on and n not in deferred and n not in have:
            deferred[n] = t
    session.deferred_tools = deferred
    session.tools = tools + ([build_schema(deferred)] if deferred else [])
    session._deferral_applied = True


def _score(query: str, name: str, desc: str) -> float:
    q = query.lower()
    toks = [t for t in re.split(r"[\s,，、/]+", q) if t]
    hay = (name + " " + desc).lower()
    s = 0.0
    for t in toks:
        if t in name.lower():
            s += 3
        elif t in hay:
            s += 1
    return s


TOOLS: list = []          # schema 由 apply() 按会话动态生成
READONLY = {"tool_search"}
CONFIRM: set = set()
DEFERRED: set = set()


def handle(ctx, name, kw):
    if name != "tool_search":
        return None
    sess = getattr(ctx, "app_session", None)
    query = str(kw.get("query") or "").strip()
    if not query:
        return {"success": False, "error": "缺少 query"}
    res = _search(ctx, sess, query, kw)
    if (not res.get("success") or res.get("_missing")) and sess is not None:
        # 可能是刚装好 / 刚启用的连接器还没连上：同步连一次再找
        from houdini_agent.core.app_tools import mcp_external
        try:
            mcp_external.refresh_session(sess)
        except Exception as e:
            print("[tool_search] MCP refresh failed:", e)
        else:
            res = _search(ctx, sess, query, kw)
    res.pop("_missing", None)
    return res


def _search(ctx, sess, query: str, kw: dict) -> dict:
    deferred: Dict[str, dict] = dict(getattr(sess, "deferred_tools", None) or {})
    if not deferred:
        return {"success": False, "error": "当前没有可按需加载的工具。"}
    if query.lower().startswith("select:"):
        wanted = [x.strip() for x in query[7:].split(",") if x.strip()]
        picked = [n for n in wanted if n in deferred]
        missing = [n for n in wanted if n not in deferred]
    else:
        k = max(1, min(int(kw.get("max_results") or 5), 15))
        ranked = sorted(((_score(query, n, (t.get("function") or {}).get("description", "")), n)
                         for n, t in deferred.items()), reverse=True)
        picked = [n for s, n in ranked if s > 0][:k]
        missing = []
    # Ask / Plan 规划阶段：只加载只读工具
    mode = ""
    try:
        mode = str((ctx.app_model_info() or {}).get("mode") or "")
    except Exception:
        pass
    blocked = []
    if mode in ("Ask", "Plan"):
        try:
            from houdini_agent.ui.controller_shared import _is_readonly_tool
        except Exception:
            _is_readonly_tool = None
        if _is_readonly_tool is not None:
            blocked = [n for n in picked if not _is_readonly_tool(n)]
            picked = [n for n in picked if _is_readonly_tool(n)]
    if not picked:
        msg = "没有匹配的工具。"
        if missing:
            msg += "未知名字: %s。" % ", ".join(missing)
        if blocked:
            msg += "以下工具会修改场景，%s 模式下不能加载: %s" % (mode, ", ".join(blocked))
        return {"success": False, "error": msg + " 可加载列表见 tool_search 的描述。"}
    schemas = [deferred[n] for n in picked]
    # 写回 session.tools：后续轮次直接可用
    try:
        have = {_name(t) for t in sess.tools}
        for t in schemas:
            if _name(t) not in have:
                sess.tools.append(t)
    except Exception:
        pass
    import json
    body = "\n".join("- %s: %s" % (n, json.dumps((deferred[n].get("function") or {}).get("parameters", {}),
                                                  ensure_ascii=False)[:1500]) for n in picked)
    res = {"success": True,
           "result": "已加载 %d 个工具，现在可以直接调用：\n%s%s%s" % (
               len(picked), body,
               ("\n未知名字: " + ", ".join(missing)) if missing else "",
               ("\n只读模式下未加载: " + ", ".join(blocked)) if blocked else ""),
           "_add_tools": schemas, "_missing": bool(missing)}
    return res
