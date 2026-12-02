# -*- coding: utf-8 -*-
"""
UI-agnostic agent backend for the desktop UI.

Provides `BaseAgentSession` (shared turn execution, history management,
ephemeral RAG/memory injection, compaction write-back) and `AgentSession`
(in-process HoudiniMCP backend). `BridgeAgentSession` subclasses
`BaseAgentSession` to route Houdini tools over TCP bridge without duplicating
session logic.
"""

import copy
import re


def _make_system_prompt(with_thinking=False):
    """Build the canonical Houdini TA system prompt."""
    try:
        from houdini_agent.core.system_prompt import build_system_prompt
        return build_system_prompt(with_thinking=with_thinking)
    except Exception as e:
        print("[agent_session] system prompt fallback:", e)
        return ("You are an expert Houdini technical artist embedded as an agent. "
                "Use the provided tools to inspect and modify the Houdini scene. "
                "Prefer reading the network before changing it, keep changes undoable, "
                "and verify results before summarizing.")


ASK_MODE_NOTE = ("Current mode: Ask (read-only). Inspect and answer; scene-editing tools are not "
                 "available. If the answer needs changes, describe them and tell the user to "
                 "switch to Agent mode.")


class BaseAgentSession:
    """Shared session lifecycle for in-process MCP and standalone Bridge modes."""

    def _init_common(self, system_note=""):
        from houdini_agent.utils.ai_client import AIClient, HOUDINI_TOOLS

        self.client = AIClient()
        self.tools = list(HOUDINI_TOOLS)
        # Meshy 集成（自包含包，import 即自注册到 ToolRegistry）
        try:
            from houdini_agent import meshy
            self.tools = self.tools + list(meshy.MESHY_TOOLS)
        except Exception as e:
            print(f"[{self.__class__.__name__}] meshy tools unavailable:", e)

        # App 侧扩展工具（core/app_tools）；DEFERRED 工具不进初始列表，由 tool_search 按需加载
        try:
            from houdini_agent.core import app_tools as _apt
            have = {(t.get("function") or {}).get("name") for t in self.tools}
            self.tools += [t for t in _apt.all_schemas()
                           if (t.get("function") or {}).get("name") not in have]
        except Exception as e:
            print(f"[{self.__class__.__name__}] app_tools unavailable:", e)
        # 外部 MCP 服务器：后台连接，就绪后作为延迟工具注入（tool_search 可加载）
        try:
            from houdini_agent.core.app_tools import mcp_external as _mcp_ext
            _mcp_ext.load_external_async(self._inject_external_tools)
        except Exception as e:
            print(f"[{self.__class__.__name__}] external MCP unavailable:", e)

        self.history = []  # OpenAI-style message list (system prompt added per run)
        self._sys_think = _make_system_prompt(True) + system_note
        self._sys_no_think = _make_system_prompt(False) + system_note

    def _inject_external_tools(self, schemas):
        """MCP 后台连接完成回调：已做过延迟拆分则并入 deferred_tools 并刷新
        tool_search 的说明；否则先挂进 tools，首轮 apply() 时会被拆为延迟工具。"""
        from houdini_agent.core.app_tools import tool_search as _ts
        if getattr(self, "_deferral_applied", False):
            dt = dict(getattr(self, "deferred_tools", {}) or {})
            for t in schemas:
                n = (t.get("function") or {}).get("name")
                if n:
                    dt[n] = t
            self.deferred_tools = dt
            self.tools = [t for t in self.tools
                          if (t.get("function") or {}).get("name") != "tool_search"] + [_ts.build_schema(dt)]
        else:
            have = {(t.get("function") or {}).get("name") for t in self.tools}
            self.tools = self.tools + [t for t in schemas
                                       if (t.get("function") or {}).get("name") not in have]

    # ---- wiring ----
    def set_tool_executor(self, fn):
        """fn(tool_name, **kwargs) -> dict — provided by the Qt controller."""
        self.client.set_tool_executor(fn)

    def stop(self):
        self.client.request_stop()

    # ---- messages ----
    def think_tags_for(self, think_on, provider, model):
        """<think> 标签只给没有原生推理、且用户打开了 Think 的模型。"""
        return bool(think_on) and not self.client.uses_native_thinking(provider, model)

    def build_messages(self, with_thinking, extra_system=""):
        sys = self._sys_think if with_thinking else self._sys_no_think
        if extra_system:
            sys = sys + "\n\n" + extra_system
        return [{"role": "system", "content": sys}] + copy.deepcopy(self.history)

    # ---- run one user turn ----
    def run(self, user_text, model, provider, mode, callbacks, context_limit=128000,
            enable_thinking=True, supports_vision=False, tools=None, max_iter=None,
            think_tags=True,
            images=None, rag=True, memory=False,
            initial_actual_tokens=0, state_context=""):
        self.client.reset_stop()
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
        self.history.append({"role": "user", "content": content})
        think_tags = self.think_tags_for(enable_thinking and think_tags, provider, model)
        extra_system = self.context_block(memory)
        if mode == "Ask":
            extra_system = (ASK_MODE_NOTE + "\n\n" + extra_system) if extra_system else ASK_MODE_NOTE
        messages = self.build_messages(think_tags, extra_system)

        # 对齐 Claude Agent SDK：动态 RAG / 记忆只追加到本轮末尾的 user 消息，
        # 绝不插在历史前缀 messages[1:1]，保证整段历史 Prompt Cache 100% 稳定命中！
        extra = self._context_messages(user_text, rag, memory)
        if extra:
            self._append_ephemeral_context(messages, extra)

        if max_iter is None:
            max_iter = 15 if mode == "Ask" else 999
        tools_override = tools if tools is not None else self.tools
        # 设置 › 插件 › 工具 里关掉的工具不发给模型
        try:
            from houdini_agent.utils.tool_registry import get_tool_registry
            _off = set(get_tool_registry().get_disabled_tools())
            if _off:
                tools_override = [t for t in tools_override
                                  if (t.get("function") or {}).get("name") not in _off]
        except Exception as e:
            print("[agent_session] disabled-tool filter skipped:", e)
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
            think_tags=bool(think_tags),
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
                clean.pop("_anthropic_thinking_blocks", None)
                rebuilt.append(clean)
            self.history = rebuilt
        else:
            new_messages = result.get("new_messages", []) or []
            for i, nm in enumerate(new_messages):
                # drop the trailing pure-text assistant message; it is re-added below cleanly
                if (i == len(new_messages) - 1 and nm.get("role") == "assistant"
                        and not nm.get("tool_calls")):
                    continue
                clean = dict(nm)
                clean.pop("reasoning_content", None)
                clean.pop("_anthropic_thinking_blocks", None)
                self.history.append(clean)

        final = result.get("final_content", "") or ""
        clean = re.sub(r"<think>[\s\S]*?</think>", "", final).strip()
        if clean or not self.history or self.history[-1].get("role") != "assistant":
            self.history.append({"role": "assistant", "content": clean or "(no content)"})
        # 内存/磁盘治理：把"较老的"工具结果截断（保留头尾+标记）。完整结果只在
        # 它发生的当轮被模型消费；之后每一轮 API 请求都全量重发整个 history，
        # 一个 500KB 的 get_network_structure 结果会一直跟着每轮请求（token 与
        # 内存双爆炸）。最近 12 条消息保持原样（当前任务可能还要引用），更老的
        # 超长 tool 结果截断。
        self.trim_old_tool_results(keep_recent=12)

    # 工具结果消息的最大保留长度（超过则截为 头部+尾部+标记）
    TOOL_RESULT_KEEP = 2600

    @classmethod
    def _trim_tool_text(cls, text, keep=TOOL_RESULT_KEEP):
        if not isinstance(text, str) or len(text) <= keep:
            return text
        head = keep * 2 // 3
        tail = keep - head
        return (text[:head]
                + "\n…[已截断 %d 字符——完整输出只在产生它的那一轮有意义]…\n"
                % (len(text) - keep)
                + text[-tail:])

    def trim_old_tool_results(self, keep_recent=12):
        """截断 keep_recent 条消息之前的超长 tool 结果（原地修改）。
        tool_calls 的 arguments 同样可能巨大（create_nodes_batch 的几百个节点
        定义），一并处理。"""
        hist = self.history
        if len(hist) <= keep_recent:
            return
        for m in hist[:-keep_recent]:
            if m.get("role") != "tool":
                tc = m.get("tool_calls")
                if tc:
                    for call in tc:
                        fn = call.get("function") or {}
                        fn["arguments"] = self._trim_tool_text(fn.get("arguments") or "")
                continue
            c = m.get("content")
            if isinstance(c, str):
                m["content"] = self._trim_tool_text(c)
            elif isinstance(c, list):
                for part in c:
                    if isinstance(part, dict) and part.get("type") == "text":
                        part["text"] = self._trim_tool_text(part.get("text") or "")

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
    def _append_ephemeral_context(messages, extra):
        """将每轮动态检索的 RAG / 记忆附加到最后一条 user 消息末尾，不破坏历史 Prompt Cache 前缀。"""
        if not messages or not extra:
            return
        chunks = [str(m.get("content", "")).strip() for m in extra if isinstance(m, dict) and m.get("content")]
        if not chunks:
            return
        block = "\n\n<retrieved_context>\n" + "\n\n".join(chunks) + "\n</retrieved_context>"
        target = messages[-1]
        if target.get("role") != "user":
            return
        c = target.get("content")
        if isinstance(c, list):
            target["content"] = list(c) + [{"type": "text", "text": block}]
        else:
            target["content"] = (str(c) if c is not None else "") + block

    def _context_messages(self, query, rag, memory):
        """本轮临时上下文（只追加到末尾 user 消息，不破坏 prompt cache）：
        文档 RAG + 相关记忆正文召回（Recalled memories）。"""
        out = []
        if rag:
            try:
                from houdini_agent.utils.doc_rag import get_doc_index
                s = get_doc_index().auto_retrieve(query, max_chars=1200)
                if s:
                    out.append({"role": "system", "content": s})
            except Exception:
                pass
        self.last_recalled = 0
        if memory:
            try:
                from houdini_agent.core import memory_files
                text, n = memory_files.recall(query, getattr(self, "active_hip", ""))
                if text:
                    out.append({"role": "system", "content": text})
                    self.last_recalled = n
            except Exception as e:
                print("[agent_session] memory recall failed:", e)
        return out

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


class AgentSession(BaseAgentSession):
    """In-process Houdini panel session (executes tools via local HoudiniMCP)."""

    def __init__(self):
        from houdini_agent.utils.mcp import HoudiniMCP

        self._init_common()
        self.mcp = HoudiniMCP()
        # share the stop event so execute_python / execute_shell can be interrupted
        self.mcp.set_stop_event(self.client._stop_event)
