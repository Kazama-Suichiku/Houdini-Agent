# -*- coding: utf-8 -*-
"""插件 / 连接器目录的 Agent 工具：列出已安装的、在目录里搜索、在对话里放安装卡片。

授权边界：Agent 只能“推荐”——suggest_plugins 在对话里放一张卡片，安装要用户点卡片上的“添加”，
再在审核框里确认（看到要运行的命令、填 key）。登录 OAuth 也只能由用户在插件页点。
"""

from __future__ import annotations

import json
from typing import List

from houdini_agent import plugins

TOOLS = [
    {"type": "function", "function": {
        "name": "list_plugins",
        "description": "列出已安装的插件（含内置的 Houdini / UE / 核心 Skills）：是否启用、类型（app / skills / mcp / hooks）、"
                       "带的连接器名、是否还缺 key。连接器的实时连接状态用 connectors_status。",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "search_plugins",
        "description": "在插件目录里搜索插件和连接器（MCP 服务器），包括还没安装的。结果带 installed / enabled、"
                       "连接测试结果 verify（connected=实测连通；needs_account=登录即用，实测过自动注册客户端，用户登录自己的账号就能用；"
                       "needs_key / needs_app=要用户的 key 或先打开软件；needs_approval=服务方只接受预先审核过的应用，暂时登录不了，"
                       "不要推荐；unverified=只是收录没测过），以及已安装连接器此刻是否连上。用户想接某个服务而 connectors_status 里没有时用它。",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "关键词，如 \"linear\"、\"github\"、\"blender\"、\"搜索\""},
            "kind": {"type": "string", "enum": ["any", "mcp", "skills", "app"], "description": "只看某类，默认 any"},
            "limit": {"type": "integer", "description": "最多返回几条，默认 10"},
        }, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "suggest_plugins",
        "description": "在对话里给用户放一张插件安装卡片（可放 1-4 个）。优先推荐 verify=connected / needs_account 的，不推荐 needs_approval 的；"
                       "unverified 的（来自 MCP Registry、没测过）要在 reason 里说明未验证。用户点卡片上的“添加”后会看到审核框（要运行的命令、"
                       "需要填的 key）并自己确认安装；你不能替用户安装。只推荐 search_plugins 返回的未安装 id；"
                       "已安装但停用的也可以推荐，卡片上会显示“启用”。",
        "parameters": {"type": "object", "properties": {
            "ids": {"type": "array", "items": {"type": "string"}, "description": "search_plugins 返回的 id"},
            "reason": {"type": "string", "description": "一句话说明为什么推荐（显示在卡片上）"},
        }, "required": ["ids"]}}},
]

READONLY = {"list_plugins", "search_plugins", "suggest_plugins"}
CONFIRM: set = set()
DEFERRED: set = set()


def _lang(ctx) -> str:
    return "en" if getattr(ctx, "_lang", "zh") == "en" else "zh"


def _server_status() -> dict:
    from houdini_agent.core.app_tools import mcp_external as mx
    out = {}
    with mx._lock:
        servers = list(mx._servers.values())
    for s in servers:
        st = mx._state(s)
        out[s.name] = mx.STATUS_CODE.get(st["status"], "pending")
    return out


def _list(ctx) -> dict:
    status = _server_status()
    rows = []
    for p in plugins.all_plugins():
        servers = [plugins.server_name(p.id, n) for n in p.mcp]
        row = {"id": p.id, "name": p.name, "enabled": plugins.is_enabled(p.id), "kinds": plugins.kinds(p),
               "builtin": p.builtin}
        if servers:
            row["connectors"] = {n: status.get(n, "pending") for n in servers}
        if p.inputs:
            missing = plugins.resolve_inputs(p)[1]
            if missing:
                row["missing_setup"] = missing
        rows.append(row)
    return {"success": True, "result": "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)}


def _search(ctx, kw: dict) -> dict:
    from houdini_agent.plugins import views
    q = str(kw.get("query") or "").strip().lower()
    kind = str(kw.get("kind") or "any")
    limit = max(1, min(int(kw.get("limit") or 10), 30))
    toks = [t for t in q.replace(",", " ").split() if t]
    status = _server_status()
    scored = []
    for c in views.cards(_lang(ctx)):
        if kind != "any" and kind not in c["kinds"]:
            continue
        hay = " ".join([c["id"], c["name"], c["description"], c["publisher"], *c["categories"]]).lower()
        exact = {c["id"].lower(), c["name"].lower()}
        s = sum(6 if t in exact else 3 if t in c["id"].lower() or t in c["name"].lower() else 1 if t in hay else 0
                for t in toks)
        if toks and s == 0:
            continue
        # 已验证的排在前面，未验证（社区收录）的排最后
        rank = {"connected": 2, "builtin": 2, "na": 2, "needs_account": 2, "needs_key": 1, "needs_app": 1}.get(c["verify"]["status"], 0)
        scored.append((s, rank, c))
    scored.sort(key=lambda x: (-x[0], -x[1], x[2]["name"]))
    picked = [c for _, _, c in scored[:limit]]
    if toks and kind in ("any", "mcp") and len(picked) < limit:
        # 精选目录不够时补上 MCP Registry 长尾（未验证，在线查）
        picked += views.registry_cards(q, _lang(ctx), limit - len(picked))["items"]
    rows = []
    for c in picked:
        row = {"id": c["id"], "name": c["name"], "description": c["description"][:160], "kinds": c["kinds"],
               "installed": c["installed"], "enabled": c["enabled"], "verify": c["verify"]["status"]}
        if c["installed"]:
            p = plugins.get(c["id"])
            if p is not None and p.mcp:
                row["connectors"] = {n: status.get(n, "pending") for n in (plugins.server_name(p.id, x) for x in p.mcp)}
        rows.append(row)
    if not rows:
        return {"success": True, "result": "目录里没有匹配“%s”的插件。可以请用户在「插件」页从 GitHub 添加。" % q}
    return {"success": True, "result": "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)}


def _suggest(ctx, kw: dict) -> dict:
    from houdini_agent.plugins import views
    ids: List[str] = [str(x) for x in (kw.get("ids") or [])][:4]
    from houdini_agent.plugins import registry
    by_id = {c["id"]: c for c in views.cards(_lang(ctx))}
    reg = {i: registry.get(i) for i in ids if i not in by_id and registry.get(i)}
    for i, e in reg.items():
        by_id[i] = views._card_entry(e, _lang(ctx))
    bad = [i for i in ids if i not in by_id]
    if bad:
        return {"success": False, "error": "目录里没有这些 id：%s（先用 search_plugins）" % ", ".join(bad)}
    if not ids:
        return {"success": False, "error": "ids 不能为空"}
    add = getattr(ctx, "app_add_block", None)
    if add is None:
        return {"success": False, "error": "当前界面不能显示卡片，请让用户到「插件」页安装：" + ", ".join(ids)}
    # Registry 长尾不在界面的目录列表里：卡片数据随块一起带上
    extra = [by_id[i] for i in ids if i in reg]
    block = {"kind": "plugin_suggest", "ids": ids, "reason": str(kw.get("reason") or "")[:200]}
    if extra:
        block["cards"] = extra
    add(block)
    return {"success": True, "result": "已在对话里放了安装卡片（%s）。等用户点“添加”并在审核框确认；装好后用 connectors_status 确认连上。"
            % ", ".join(by_id[i]["name"] for i in ids)}


def handle(ctx, name: str, kw: dict):
    if name == "list_plugins":
        return _list(ctx)
    if name == "search_plugins":
        return _search(ctx, kw or {})
    if name == "suggest_plugins":
        return _suggest(ctx, kw or {})
    return None
