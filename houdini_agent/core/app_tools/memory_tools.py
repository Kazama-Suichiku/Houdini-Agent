# -*- coding: utf-8 -*-
"""长期记忆工具：save_memory / forget_memory / search_memory（文件式，见 core/memory_files.py）。

这些是便捷工具——模型同样可以直接用 read_file / edit_file / write_file / grep_files
操作记忆目录（记忆目录内的写入免确认，与 Claude Code 一致）。
受「长期记忆」开关控制：关闭时不注入、不检索、不写入；forget 仍允许（删除属于用户的隐私控制）。
"""

from __future__ import annotations

import re

from houdini_agent.core import memory_files as mf

_SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bLTAI[0-9A-Za-z]{12,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bxox[abpr]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)\b(password|passwd|pwd|secret|api[_\-\s]?key|token|密码|口令|密钥)\s*[:=：]\s*\S{4,}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"),
]

TOOLS = [
    {"type": "function", "function": {
        "name": "save_memory",
        "description": (
            "新建或更新一条长期记忆（一个 .md 文件 + MEMORY.md 索引行，跨会话保留）。"
            "同名即更新——先看系统上下文里的记忆索引，已有同主题记忆就用它的 name 更新，不要新建重复项。"
            "该存：用户说“记住…”、持久偏好、被纠正/认可的做法（附原因）、项目约定、外部资源位置。"
            "别存：场景里随时能查到的信息、一次性细节、密钥密码。"),
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "英文 kebab-case 短名，如 prefers-hf-terrain（同名=更新）"},
            "description": {"type": "string", "description": "一行摘要：以后靠它判断是否相关"},
            "type": {"type": "string", "enum": list(mf.TYPES),
                     "description": "user=用户画像/偏好；feedback=对你做法的纠正或认可；project=本项目约定（存项目目录）；reference=外部资源位置"},
            "content": {"type": "string", "description": "正文。feedback/project 写成：事实 + **Why:** 原因 + **How to apply:** 怎么用；可用 [[其它记忆名]] 链接"},
            "scope": {"type": "string", "enum": ["global", "project"],
                      "description": "可选；默认 project 类型存项目目录，其余存全局"},
        }, "required": ["name", "description", "type", "content"]}}},
    {"type": "function", "function": {
        "name": "forget_memory",
        "description": "删除一条记忆（文件 + 索引行）。发现记忆错误或过时、或用户要求忘掉时用。",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "记忆名（索引里的文件名去掉 .md）"},
        }, "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "search_memory",
        "description": "在全部长期记忆（全局 + 本项目）的名字、摘要、正文里按关键词检索，返回匹配记忆的摘要与路径。"
                       "索引已在上下文里时通常不需要它——直接 read_file 对应文件即可。",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "关键词（中英文都可）"},
            "limit": {"type": "integer", "description": "最多返回几条，默认 8"},
        }, "required": ["query"]}}},
]
READONLY = {"search_memory"}
CONFIRM: set = set()      # 与 Claude Code 一致：记忆读写不弹确认
DEFERRED: set = set()


def _enabled(ctx) -> bool:
    return bool(getattr(ctx, "_memory_enabled", True))


def _hip(ctx) -> str:
    fn = getattr(ctx, "app_active_hip", None)
    try:
        return fn() if fn else ""
    except Exception:
        return ""


def handle(ctx, name, kw):
    if name == "save_memory":
        if not _enabled(ctx):
            return {"success": False, "error": "长期记忆已关闭（设置 › 记忆），本次不保存。"}
        text = "%s\n%s" % (kw.get("description", ""), kw.get("content", ""))
        if any(p.search(text) for p in _SECRET_PATTERNS):
            return {"success": False, "error": "内容疑似包含密钥/密码，拒绝写入长期记忆。"}
        r = mf.save(str(kw.get("name") or ""), str(kw.get("description") or ""),
                    str(kw.get("type") or ""), str(kw.get("content") or ""),
                    hip=_hip(ctx), scope=str(kw.get("scope") or ""))
        if not r.get("success"):
            return r
        toast = getattr(ctx, "app_toast", None)
        if toast:
            toast("已%s记忆：%s" % ("更新" if r["updated"] else "保存", r["name"]))
        return {"success": True, "result": "已%s记忆 %s（%s）→ %s，索引已同步。" % (
            "更新" if r["updated"] else "保存", r["name"], r["scope"], r["path"])}
    if name == "forget_memory":
        r = mf.delete(str(kw.get("name") or ""), hip=_hip(ctx))
        if r.get("success"):
            return {"success": True, "result": "已删除记忆 %s（%s），索引已同步。" % (r["name"], r["scope"])}
        return r
    if name == "search_memory":
        if not _enabled(ctx):
            return {"success": False, "error": "长期记忆已关闭。"}
        q = str(kw.get("query") or "").strip()
        if not q:
            return {"success": False, "error": "缺少 query"}
        hits = mf.search(q, _hip(ctx), limit=max(1, min(int(kw.get("limit") or 8), 30)))
        if not hits:
            return {"success": True, "result": "没有匹配“%s”的记忆。" % q}
        lines = ["- %s [%s · %s] %s\n  %s" % (m.name, m.scope, m.type, m.description, m.path)
                 for _s, m in hits]
        return {"success": True, "result": "找到 %d 条记忆（read_file 看全文）：\n%s" % (len(hits), "\n".join(lines))}
    return None
