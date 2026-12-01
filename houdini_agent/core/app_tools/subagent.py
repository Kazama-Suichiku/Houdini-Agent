# -*- coding: utf-8 -*-
"""子代理（对齐 Claude Code 的 Agent 工具）：run_subagent。

主 Agent 把一段自包含的任务简报交给一个全新的 AIClient 去跑独立的 agent loop，
只拿回最终报告——中间的工具输出不进入主对话上下文。

- subagent_type="explore"：只读（场景检查 / 文档 / 联网 / 读文件 / skill），不可改场景；
  可用 tasks=[...] 一次并行跑最多 4 个 explore 子代理。
- subagent_type="general"：除 run_subagent 外的全部工具（禁止嵌套）。
  Ask / Plan 模式下拒绝 general（只读阶段不能派出可写代理）。

子代理与主会话共用：模型路由（provider/model/自定义供应商/订阅推理设置）、
停止事件（用户点 Stop 时子代理一并停止）、工具执行链（ctx.app_run_tool，含确认门/bridge）。
"""

from __future__ import annotations

import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

MAX_PARALLEL = 4
MAX_ITER = {"explore": 40, "general": 80}
RESULT_MAX_CHARS = 12000

# 子代理绝不能拿到的工具（防嵌套 / 需要与用户交互的规划工具）
_NEVER = {"run_subagent", "ask_question", "create_plan", "update_plan_step"}

# explore 额外放行的只读工具（不论是否出现在 PLAN_READONLY 里）
EXPLORE_EXTRA = {
    "get_background_job", "glob_files", "grep_files", "read_file", "list_directory",
    "read_image", "get_geometry_info", "web_search", "fetch_webpage",
    "list_skills", "run_skill", "search_local_doc", "get_houdini_node_doc",
}

# controller_shared 不可用时（测试 / 裁剪环境）的兜底只读集合
_BASE_READONLY = {
    "get_network_structure", "get_node_parameters", "list_children",
    "get_node_inputs", "search_node_types", "semantic_search_nodes",
    "read_selection", "check_errors", "search_local_doc",
    "get_houdini_node_doc", "web_search", "fetch_webpage",
    "search_memory", "list_skills", "capture_viewport",
    "check_houdini_connection", "read_image", "read_file", "list_directory",
}

SYSTEM_PROMPT = (
    "你是 Houdini Agent 派出的【子代理】（subagent），由主 Agent 委派一项独立任务。\n"
    "- 你看不到主对话，只能依据下面的任务简报工作；不要向用户提问，信息不足就自行调查或在报告里说明。\n"
    "- {mode_rule}\n"
    "- 高效：能并行的只读调用一次发出；不要重复做同一检查。\n"
    "- 完成后，你的【最后一条消息】就是交给主 Agent 的报告：用中文，直接给出具体结论——"
    "节点路径、参数名与取值、文件路径、行号、URL 等可核对的事实；区分已确认与推测；"
    "不要寒暄、不要复述过程流水账。"
)
_MODE_RULE = {
    "explore": "你是只读的 explore 子代理：只能检查场景 / 查文档 / 读文件 / 联网，不能创建、修改或删除任何东西。",
    "general": "你是 general 子代理：可以按任务需要修改场景或文件，但只做简报要求的事，改动后自行核对结果。",
}

TOOLS = [
    {"type": "function", "function": {
        "name": "run_subagent",
        "description": (
            "派出一个子代理独立完成一项任务，只把它的最终报告返回给你（中间工具输出不占你的上下文）。"
            "适合：需要翻很多节点/文件/文档才能得出结论的调查；可并行的独立子任务。"
            "子代理看不到当前对话——prompt 必须是自包含的完整简报：目标、已知信息、已排除的方向、"
            "要查的节点路径/文件、期望的报告形式。"
            "subagent_type=explore 只读（可用 tasks 并行最多 4 个）；general 可修改场景（Ask/Plan 模式不可用）。"
            "简单的一两次工具调用自己做，不要派子代理。"),
        "parameters": {"type": "object", "properties": {
            "prompt": {"type": "string", "description":
                       "完整、自包含的任务简报。使用 tasks 时作为每个子任务共享的背景说明。"},
            "description": {"type": "string", "description": "3-8 个字的任务标签，用于界面显示"},
            "subagent_type": {"type": "string", "enum": ["explore", "general"],
                              "description": "explore=只读调查（默认）；general=可执行修改"},
            "tasks": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_PARALLEL,
                      "description": "可选：多个相互独立的只读子任务简报，并行各派一个 explore 子代理（最多 4 个）"},
            "run_in_background": {"type": "boolean", "description":
                                  "true=后台运行：立即返回，子代理完成后报告会作为新消息自动发给你（不要轮询）。"
                                  "适合你在这期间还有别的事可做时"},
        }, "required": ["prompt"]}}},
]
READONLY = {"run_subagent"}
CONFIRM: set = set()
DEFERRED: set = set()


# ─────────────────────────── 工具集过滤 ───────────────────────────

def _readonly_checker():
    """优先用 controller_shared._is_readonly_tool（已加载时）；否则用兜底集合。
    不在模块顶层 import controller_shared——它在导入时会加载 app_tools，会循环。"""
    cs = sys.modules.get("houdini_agent.ui_qml.controller_shared")
    fn = getattr(cs, "_is_readonly_tool", None) if cs is not None else None
    if callable(fn):
        return fn
    try:
        from houdini_agent.core import app_tools as _apt
        ro = _BASE_READONLY | _apt.readonly_names()
    except Exception:
        ro = set(_BASE_READONLY)

    def _fn(name):
        return name in ro or name in ("run_skill", "list_skills") or str(name).startswith("skill:")
    return _fn


def _tool_name(schema: dict) -> str:
    return str((schema.get("function") or {}).get("name") or "")


def filter_tools(all_tools: List[dict], subagent_type: str, supports_vision: bool = True) -> List[dict]:
    is_ro = _readonly_checker()
    out = []
    seen = set()
    for t in all_tools or []:
        n = _tool_name(t)
        if not n or n in seen or n in _NEVER:
            continue
        if n == "capture_viewport" and not supports_vision:
            continue
        if subagent_type == "explore":
            if not (n in EXPLORE_EXTRA or n.startswith("skill:") or is_ro(n)):
                continue
        seen.add(n)
        out.append(t)
    return out


# ─────────────────────────── 客户端 ───────────────────────────

_COPY_ATTRS = ("_CUSTOM_API_URL", "_CUSTOM_SUPPORTS_FC", "_CUSTOM_ANTHROPIC_PROTOCOL",
               "_REASONING_EFFORT", "_REASONING_SUMMARY", "_max_retries", "_retry_delay",
               "_chunk_timeout")


def _new_client(parent: Any):
    """新建 AIClient，复制父 client 的运行时路由配置并共享其停止事件。"""
    from houdini_agent.utils.ai_client import AIClient
    c = AIClient()
    if parent is not None:
        keys = getattr(parent, "_api_keys", None)
        if isinstance(keys, dict):
            c._api_keys = dict(keys)
        for a in _COPY_ATTRS:
            if a in getattr(parent, "__dict__", {}):
                setattr(c, a, getattr(parent, a))
        ev = getattr(parent, "_stop_event", None)
        if ev is not None:
            c._stop_event = ev   # 用户 Stop → 子代理同步停止
    return c


def _stop_requested(ctx) -> bool:
    fn = getattr(ctx, "app_stop_requested", None)
    try:
        return bool(fn and fn())
    except Exception:
        return False


_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S | re.I)


def _clean(text: str) -> str:
    text = _THINK_RE.sub("", text or "")
    text = re.sub(r"</?think>", "", text, flags=re.I)
    return text.strip()


def _run_one(ctx, prompt: str, subagent_type: str, label: str = "") -> Dict[str, Any]:
    """跑一个子代理；返回 {"ok","text","iterations","tool_calls","tokens","error"}。"""
    sess = getattr(ctx, "app_session", None)
    parent = getattr(sess, "client", None)
    all_tools = list(getattr(sess, "tools", None) or [])
    try:
        info = dict(ctx.app_model_info() or {})
    except Exception:
        info = {}
    model = info.get("model") or ""
    provider = info.get("provider") or "openai"
    supports_vision = bool(info.get("supports_vision", False))
    ctx_limit = int(info.get("context_limit") or 128000)

    tools = filter_tools(all_tools, subagent_type, supports_vision)
    allowed = {_tool_name(t) for t in tools}
    stats = {"tool_calls": 0}
    lock = threading.Lock()

    def _executor(tool_name, **kw):
        if tool_name == "run_subagent":
            return {"success": False, "error": "子代理不能再派出子代理（禁止嵌套），请自己完成。"}
        if tool_name not in allowed:
            return {"success": False, "error": "子代理（%s）无权使用工具 %s" % (subagent_type, tool_name)}
        if _stop_requested(ctx):
            return {"success": False, "error": "stopped"}
        with lock:
            stats["tool_calls"] += 1
        run = getattr(ctx, "app_run_tool", None)
        if run is None:
            return {"success": False, "error": "当前环境无法执行工具"}
        return run(tool_name, **kw)

    try:
        client = _new_client(parent)
    except Exception as e:
        return {"ok": False, "error": "无法创建子代理客户端: %s" % e, "text": "",
                "iterations": 0, "tool_calls": 0, "tokens": 0}
    client.set_tool_executor(_executor)

    sys_text = SYSTEM_PROMPT.format(mode_rule=_MODE_RULE[subagent_type])
    try:
        from houdini_agent.core import instructions
        _ins = instructions.build(ctx.app_active_hip() if hasattr(ctx, "app_active_hip") else "")
        if _ins:
            sys_text += "\n\n" + _ins
    except Exception:
        pass
    messages = [
        {"role": "system", "content": sys_text},
        {"role": "user", "content": prompt},
    ]
    t0 = time.monotonic()
    try:
        res = client.agent_loop_auto(
            messages=messages, model=model, provider=provider,
            max_iterations=MAX_ITER[subagent_type],
            enable_thinking=True, think_tags=False,
            supports_vision=supports_vision, tools_override=tools,
            context_limit=ctx_limit,
        ) or {}
    except Exception as e:
        return {"ok": False, "error": "子代理运行异常: %s" % e, "text": "",
                "iterations": 0, "tool_calls": stats["tool_calls"], "tokens": 0}
    usage = res.get("usage") or {}
    text = _clean(str(res.get("final_content") or "")) or _clean(str(res.get("content") or ""))
    return {
        "ok": bool(res.get("ok")),
        "error": str(res.get("error") or ""),
        "text": text,
        "iterations": int(res.get("iterations") or 0),
        "tool_calls": stats["tool_calls"],
        "tokens": int(usage.get("total_tokens") or 0) if isinstance(usage, dict) else 0,
        "elapsed": time.monotonic() - t0,
        "label": label,
    }


def _truncate(text: str, limit: int = RESULT_MAX_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n…（报告过长，已截断 %d 字符）" % (len(text) - limit)


def _footer(r: Dict[str, Any], subagent_type: str) -> str:
    s = "[子代理 %s · %d 轮 · %d 次工具调用" % (subagent_type, r.get("iterations", 0), r.get("tool_calls", 0))
    if r.get("tokens"):
        s += " · %d tokens" % r["tokens"]
    if r.get("elapsed") is not None:
        s += " · %.0fs" % r["elapsed"]
    return s + "]"


def _format(r: Dict[str, Any], subagent_type: str, limit: int) -> str:
    body = r.get("text") or ""
    if not r.get("ok"):
        err = r.get("error") or "未知错误"
        body = ("（子代理未正常完成：%s）\n%s" % (err, body)).strip()
    if not body:
        body = "（子代理没有给出报告）"
    return _truncate(body, limit) + "\n" + _footer(r, subagent_type)


# ─────────────────────────── 入口 ───────────────────────────

def handle(ctx, name: str, kw: dict):
    if name != "run_subagent":
        return None
    if getattr(threading.current_thread(), "_houdini_subagent", False):
        return {"success": False, "error": "子代理不能再派出子代理（禁止嵌套）。"}
    subagent_type = str(kw.get("subagent_type") or "explore").strip().lower()
    if subagent_type not in MAX_ITER:
        return {"success": False, "error": "subagent_type 只能是 explore 或 general"}
    tasks = [str(t).strip() for t in (kw.get("tasks") or []) if str(t or "").strip()]
    prompt = str(kw.get("prompt") or "").strip()
    label = str(kw.get("description") or "").strip()
    if not prompt and not tasks:
        return {"success": False, "error": "缺少 prompt（自包含的任务简报）"}
    try:
        mode = str((ctx.app_model_info() or {}).get("mode") or "")
    except Exception:
        mode = ""
    if tasks:
        subagent_type = "explore"   # 并行子任务一律只读
    if subagent_type == "general" and mode in ("Ask", "Plan"):
        return {"success": False, "error":
                "当前是 %s 模式（只读），不能派出 general 子代理；请改用 subagent_type=\"explore\"。" % mode}
    if getattr(ctx, "app_session", None) is None:
        return {"success": False, "error": "没有可用的 Agent 会话，无法派出子代理"}
    if _stop_requested(ctx):
        return {"success": False, "error": "stopped"}

    if kw.get("run_in_background"):
        tag = label or (tasks[0] if tasks else prompt)[:30]

        def _bg():
            try:
                out = _execute(ctx, prompt, tasks, subagent_type, label)
                text = out.get("result") or out.get("error") or ""
                status = "完成" if out.get("success") else "失败"
            except Exception as e:
                text, status = "子代理异常: %s" % e, "失败"
            fn = getattr(ctx, "app_enqueue_feedback", None)
            if fn is not None:
                fn("【后台子代理%s】%s\n%s" % (status, tag, text), "子代理 " + tag)

        threading.Thread(target=_bg, name="subagent-bg", daemon=True).start()
        return {"success": True, "result":
                "已在后台派出子代理（%s）。它完成后报告会作为新消息自动发给你；现在可以继续做别的事，"
                "或直接结束本轮等待。" % tag}
    return _execute(ctx, prompt, tasks, subagent_type, label)


def _execute(ctx, prompt, tasks, subagent_type, label):
    if not tasks:
        r = _guarded_run(ctx, prompt, subagent_type, label)
        out = {"success": bool(r.get("ok")),
               "result": _format(r, subagent_type, RESULT_MAX_CHARS)}
        if not out["success"]:
            out["error"] = out["result"]
        return out

    tasks = tasks[:MAX_PARALLEL]
    briefs = [("%s\n\n## 你的子任务\n%s" % (prompt, t)) if prompt else t for t in tasks]
    per_limit = max(3000, RESULT_MAX_CHARS // len(briefs))
    with ThreadPoolExecutor(max_workers=len(briefs), thread_name_prefix="subagent") as pool:
        futs = [pool.submit(_guarded_run, ctx, b, "explore", "%s#%d" % (label or "task", i + 1))
                for i, b in enumerate(briefs)]
        results = [f.result() for f in futs]
    parts = []
    for i, (t, r) in enumerate(zip(tasks, results)):
        head = t if len(t) <= 80 else t[:80] + "…"
        parts.append("### 子任务 %d：%s\n%s" % (i + 1, head, _format(r, "explore", per_limit)))
    ok_any = any(r.get("ok") for r in results)
    text = "\n\n".join(parts)
    out = {"success": ok_any, "result": text}
    if not ok_any:
        out["error"] = text
    return out


def _guarded_run(ctx, prompt, subagent_type, label):
    """在当前线程打上子代理标记（ctx.app_run_tool 同线程执行时，嵌套调用 handle 会被拒绝）。"""
    th = threading.current_thread()
    prev = getattr(th, "_houdini_subagent", False)
    th._houdini_subagent = True
    try:
        return _run_one(ctx, prompt, subagent_type, label)
    finally:
        th._houdini_subagent = prev
