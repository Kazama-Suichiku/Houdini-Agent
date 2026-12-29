# -*- coding: utf-8 -*-
"""
UI-agnostic agent backend for the desktop UI.

Provides `BaseAgentSession` (shared turn execution, history management, a system
context fixed per conversation, compaction write-back). `BridgeAgentSession`
subclasses it to route Houdini tools over the TCP bridge without duplicating
session logic.
"""

import copy
import re

# 历史里由用户发出的消息带一个编号，与界面上那条用户消息的 payload["uid"] 相同：回退 / 分叉据此定位。
# 只存在本地历史里，build_messages 交给模型前去掉（OpenAI 兼容接口会拒绝不认识的字段）。
MSG_ID = "_uid"


def content_text(content):
    """用户消息内容（字符串或多模态列表）里的文字。"""
    if isinstance(content, list):
        return "\n".join(p.get("text") or "" for p in content if isinstance(p, dict) and p.get("type") == "text")
    return str(content or "")


def without_msg_ids(history):
    return [{k: v for k, v in m.items() if k != MSG_ID} for m in copy.deepcopy(history)]


def carry_msg_ids(old, new):
    """压缩 / 图片淡出由 AI 客户端重建了历史（不带编号）：从后往前按文字对上，把编号补回保留下来的原始消息。"""
    j = len(new) - 1
    for m in reversed(old):
        if not m.get(MSG_ID):
            continue
        text = content_text(m.get("content"))
        for k in range(j, -1, -1):
            got = content_text(new[k].get("content")) if new[k].get("role") == "user" else None
            # 图片换成占位时，占位文字另起一行接在原文后面
            if got is not None and (got == text or got.startswith(text + "\n[")):
                new[k][MSG_ID] = m[MSG_ID]
                j = k - 1
                break
    return new


def _make_system_prompt():
    """Build the canonical system prompt (core + Houdini + enabled plugin sections)."""
    try:
        from houdini_agent.core.system_prompt import build_system_prompt
        return build_system_prompt()
    except Exception as e:
        print("[agent_session] system prompt fallback:", e)
        return ("You are an expert technical artist working as an agent in the user's 3D software "
                "(Houdini, Unreal Engine). Use the provided tools to inspect and modify the scene. "
                "Prefer reading the network before changing it, keep changes undoable, "
                "and verify results before summarizing.")


ASK_MODE_NOTE = ("Current mode: Ask (read-only). Inspect and answer; scene-editing tools are not "
                 "available. If the answer needs changes, describe them and tell the user to "
                 "switch to Agent mode.")


def _base_tools(who=""):
    """会话的基础工具：内置工具 + Meshy + app_tools（不含延迟工具），去掉停用软件（Houdini）的工具。"""
    from houdini_agent.utils.ai_client import HOUDINI_TOOLS
    tools = list(HOUDINI_TOOLS)
    try:
        from houdini_agent import meshy
        tools += list(meshy.MESHY_TOOLS)
    except Exception as e:
        print(f"[{who}] meshy tools unavailable:", e)
    # App 侧扩展工具（core/app_tools）；DEFERRED 工具不进初始列表，由 tool_search 按需加载
    try:
        from houdini_agent.core import app_tools as _apt
        have = {(t.get("function") or {}).get("name") for t in tools}
        tools += [t for t in _apt.all_schemas() if (t.get("function") or {}).get("name") not in have]
    except Exception as e:
        print(f"[{who}] app_tools unavailable:", e)
    from houdini_agent.core import apps
    return apps.drop_disabled_tools(tools)


class BaseAgentSession:
    """Shared session lifecycle (the Bridge session subclasses it)."""

    def _init_common(self, system_note="", connectors=True):
        from houdini_agent.utils.ai_client import AIClient

        self.client = AIClient()
        from houdini_agent.core import apps as _apps
        self._apps_gen = _apps.generation()
        self.tools = _base_tools(self.__class__.__name__)
        # 外部 MCP 服务器：后台连接，就绪后作为延迟工具注入（tool_search 可加载）
        try:
            from houdini_agent.core.app_tools import mcp_external as _mcp_ext
            if connectors:
                _mcp_ext.load_external_async(self._inject_external_tools)
        except Exception as e:
            print(f"[{self.__class__.__name__}] external MCP unavailable:", e)

        self.history = []  # OpenAI-style message list (system prompt added per run)
        self._system_note = system_note
        self.system_prompt = _make_system_prompt() + system_note

    def rebuild_tools(self):
        """插件开关 / 安装 / 登录变化后重建工具列表：基础工具 → 延迟拆分 → 插件工具；
        外部 MCP 工具按新配置在后台重新加载后并入（已连上的服务器走缓存，很快）。"""
        from houdini_agent.core.app_tools import tool_search as _ts
        from houdini_agent.core.app_tools import mcp_external as _mcp_ext
        self.tools = _base_tools(self.__class__.__name__)
        self._deferral_applied = False
        _ts.apply(self)
        _ts.refresh_plugins(self)
        _mcp_ext.apply_session(self)      # 已连上的服务器的工具先留着，不等后台重连
        _mcp_ext.load_external_async(self._inject_external_tools)

    # ---- history：换掉整段历史（切换 / 分叉 / 读取对话、压缩）时，重新固定系统上下文 ----
    @property
    def history(self):
        return self._history

    @history.setter
    def history(self, value):
        self._history = value
        self._sys_ctx = None          # 本段对话固定使用的说明文件 + 记忆索引（首轮时取）
        self._sys_ctx_sent = None     # 最近一次让模型看到的版本（系统提示或 system-reminder）
        self._surfaced = set()        # 本段对话已附过的记忆名
        self._hosts_sent = None       # 最近一次告诉模型的「已连接的软件」（变了才再发）
        had_off = bool(getattr(self, "connectors_off", None))
        self.connectors_off = set()   # 本段对话里停用的连接器（MCP 服务器名），见 mcp_external.apply_session
        if had_off and getattr(self, "_deferral_applied", False):
            from houdini_agent.core.app_tools import mcp_external as _mcp_ext
            _mcp_ext.apply_session(self)

    def context_state(self):
        """随对话一起保存的上下文状态（切回这段对话时系统提示保持逐字一致）。"""
        return {"sys_ctx": self._sys_ctx, "sys_ctx_sent": self._sys_ctx_sent,
                "surfaced": sorted(self._surfaced), "connectors_off": sorted(self.connectors_off)}

    def load_conversation(self, history, state=None):
        """换成另一段对话：历史 + 它保存的上下文状态（没有则首轮重新固定）。"""
        self.history = history
        state = state if isinstance(state, dict) else {}
        if isinstance(state.get("sys_ctx"), str):
            self._sys_ctx = state["sys_ctx"]
            self._sys_ctx_sent = state.get("sys_ctx_sent") if isinstance(state.get("sys_ctx_sent"), str) \
                else state["sys_ctx"]
            self._surfaced = set(state.get("surfaced") or [])
        self.connectors_off = set(state.get("connectors_off") or [])
        if getattr(self, "_deferral_applied", False):
            from houdini_agent.core.app_tools import mcp_external as _mcp_ext
            _mcp_ext.apply_session(self)

    def _inject_external_tools(self, schemas):
        """MCP 后台连接完成回调：按全局已连接的服务器和本会话开关重建 MCP 延迟工具。"""
        from houdini_agent.core.app_tools import mcp_external as _mcp_ext
        _mcp_ext.apply_session(self)

    # ---- wiring ----
    def set_tool_executor(self, fn):
        """fn(tool_name, **kwargs) -> dict — provided by the Qt controller."""
        self.client.set_tool_executor(fn)

    def stop(self):
        self.client.request_stop()

    # ---- messages ----
    def build_messages(self, extra_system=""):
        sys = self.system_prompt
        if extra_system:
            sys = sys + "\n\n" + extra_system
        return [{"role": "system", "content": sys}] + without_msg_ids(self.history)

    # ---- run one user turn ----
    def run(self, user_text, model, provider, mode, callbacks, context_limit=128000,
            enable_thinking=True, supports_vision=False, tools=None, max_iter=None,
            images=None, memory=False,
            initial_actual_tokens=0, state_context="", msg_id=""):
        """msg_id：这条用户消息的编号（MSG_ID）；不是用户发的（后台任务结果）为空。
        停止标记由调用方在起跑前清掉（controller._start_run）：起跑后、到这里之前按的停止也要算数。"""
        # 低频工具延迟加载（tool_search）：首轮前拆分一次（子类 __init__ 追加的工具也已就位）
        try:
            from houdini_agent.core.app_tools import tool_search as _ts
            _ts.apply(self)
        except Exception as e:
            print("[agent_session] tool deferral skipped:", e)
        incoming_images = images or []
        usable_images = incoming_images if supports_vision else []
        if usable_images:
            content = self._build_content(user_text, usable_images)
        elif incoming_images and not supports_vision:
            content = (user_text or "") + "\n\n[系统提示：当前模型不支持图片输入，用户附加的图片已忽略。]"
        else:
            content = user_text
        # 前缀稳定（对齐 Claude Code）：系统提示词在一段对话里固定不变；说明文件 / 记忆索引的变化、
        # Ask 模式说明、相关记忆都作为 system-reminder 附在本轮用户消息里，并原样存进历史——
        # 发给模型的内容与之后每轮重发的内容逐字一致，提示缓存不会在旧消息处断开。
        sys_ctx, reminder = self._turn_context(user_text, memory, mode)
        if reminder:
            content = self._append_text(content, reminder)
        self.history.append({"role": "user", "content": content, **({MSG_ID: msg_id} if msg_id else {})})
        messages = self.build_messages(sys_ctx)

        if max_iter is None:
            max_iter = 15 if mode == "Ask" else 999
        tools_override = tools if tools is not None else self.tools
        # 非视觉模型默认禁用视口截图检查工具（它依赖把图片回注给模型分析）
        if not supports_vision and tools_override:
            tools_override = [
                t for t in tools_override
                if (t.get("function") or {}).get("name") != "capture_viewport"
            ]

        result = self.client.agent_loop_auto(
            messages=messages,
            model=model,
            provider=provider,
            max_iterations=max_iter,
            max_tokens=None,
            enable_thinking=enable_thinking,
            supports_vision=bool(supports_vision),
            tools_override=tools_override,
            context_limit=context_limit,
            initial_actual_tokens=int(initial_actual_tokens or 0),
            state_context=state_context or "",
            on_content=callbacks.get("on_content"),
            on_thinking=callbacks.get("on_thinking"),
            on_tool_call=callbacks.get("on_tool_call"),
            on_tool_result=callbacks.get("on_tool_result"),
            on_tool_args_delta=callbacks.get("on_tool_args_delta"),
            on_iteration_start=callbacks.get("on_iteration_start"),
            on_steer=callbacks.get("on_steer"),
            on_turn_end=callbacks.get("on_turn_end"),
            on_compaction=callbacks.get("on_compaction"),
            on_usage=callbacks.get("on_usage"),
            on_notice=callbacks.get("on_notice"),
        )
        self._absorb(result)
        return result

    def _absorb(self, result):
        """Append the assistant/tool message chain to history (or write back compressed history)."""
        if not isinstance(result, dict):
            return
        compressed = result.get("compressed_history")
        if isinstance(compressed, list) and compressed:
            rebuilt = []
            for i, nm in enumerate(compressed):
                if (i == len(compressed) - 1 and nm.get("role") == "assistant"
                        and not nm.get("tool_calls")):
                    continue
                clean = dict(nm)
                clean.pop("reasoning_content", None)
                clean.pop("_thinking_blocks", None)
                rebuilt.append(clean)
            # 压缩 / 图片淡出改写了历史：系统上下文仍沿用本段对话固定的那份
            self.load_conversation(carry_msg_ids(self.history, rebuilt), self.context_state())
        else:
            new_messages = result.get("new_messages", []) or []
            for i, nm in enumerate(new_messages):
                # drop the trailing pure-text assistant message; it is re-added below cleanly
                if (i == len(new_messages) - 1 and nm.get("role") == "assistant"
                        and not nm.get("tool_calls")):
                    continue
                clean = dict(nm)
                clean.pop("reasoning_content", None)
                clean.pop("_thinking_blocks", None)
                self.history.append(clean)

        final = result.get("final_content", "") or ""
        clean = re.sub(r"<think>[\s\S]*?</think>", "", final).strip()
        if clean or not self.history or self.history[-1].get("role") != "assistant":
            self.history.append({"role": "assistant", "content": clean or "(no content)"})
        # 不再事后截短旧的工具结果：工具结果在产生时已按上限截断（_compress_tool_result），
        # 之后原样保留，只在自动压缩时整体重建——改写旧消息会让下一轮的提示缓存在那里断开。

    def reset(self):
        self.history = []

    # ---- helpers ----
    @staticmethod
    def _build_content(text, images):
        """OpenAI multimodal content if images present, else a plain string.
        images: list of (b64, media_type)."""
        if not images:
            return text
        parts = [{"type": "text", "text": text}]
        for b64, mt in images:
            parts.append({"type": "image_url",
                          "image_url": {"url": "data:%s;base64,%s" % (mt, b64)}})
        return parts

    @staticmethod
    def _append_text(content, text):
        """把一段文本追加到用户消息内容（字符串或多模态列表）末尾。"""
        if isinstance(content, list):
            return list(content) + [{"type": "text", "text": "\n\n" + text}]
        return ((str(content) if content is not None else "") + "\n\n" + text).lstrip("\n")

    def _turn_context(self, user_text, memory, mode):
        """本轮的 (固定的系统上下文, 要附在用户消息里的 system-reminder)。"""
        current = self.context_block(memory)
        reminders = []
        if self._sys_ctx is None:
            self._sys_ctx = current
            self._sys_ctx_sent = current
        elif current != self._sys_ctx_sent:
            reminders.append("<system-reminder>\n说明文件或记忆索引在本段对话中有更新，以下是最新内容，以它为准"
                             "（系统提示里的是对话开始时的版本）：\n\n%s\n</system-reminder>" % current)
            self._sys_ctx_sent = current
        if mode == "Ask":
            reminders.append("<system-reminder>\n%s\n</system-reminder>" % ASK_MODE_NOTE)
        hosts = getattr(self, "hosts_reminder", "")       # 已连接的软件（controller 每轮开始时刷新，core/hosts.py）
        if hosts and hosts != self._hosts_sent:
            reminders.append(hosts)
            self._hosts_sent = hosts
        if getattr(self, "panel_reminder", ""):
            reminders.append(self.panel_reminder)          # 当前 .hip 的场景面板概况（controller 每轮开始时刷新）
        self.last_recalled = 0
        if memory:
            try:
                from houdini_agent.core import memory_files
                text, names = memory_files.recall(user_text, getattr(self, "active_hip", ""),
                                                  exclude=self._surfaced)
                if text:
                    reminders.append(text)
                    self._surfaced.update(names)
                    self.last_recalled = len(names)
            except Exception as e:
                print("[agent_session] memory recall failed:", e)
        return self._sys_ctx, "\n\n".join(reminders)

    def context_block(self, memory):
        """系统上下文的动态部分：说明文件（HOUDINI_AGENT.md/规则）+ 记忆索引。
        每轮从磁盘重读——压缩后不丢；内容不变时字节相同，prompt cache 照常命中。"""
        import time as _t
        hip = getattr(self, "active_hip", "")
        key = (hip, bool(memory))
        cached = getattr(self, "_ctx_block_cache", None)
        if cached and cached[0] == key and _t.monotonic() - cached[1] < 2.0:
            return cached[2]
        parts = []
        try:
            from houdini_agent.core import instructions
            t = instructions.build(hip)
            if t:
                parts.append(t)
        except Exception as e:
            print("[agent_session] instructions load failed:", e)
        if memory:
            try:
                from houdini_agent.core import memory_files
                parts.append(memory_files.system_block(hip))
            except Exception as e:
                print("[agent_session] memory index load failed:", e)
        text = "\n\n".join(parts)
        self._ctx_block_cache = (key, _t.monotonic(), text)
        return text
