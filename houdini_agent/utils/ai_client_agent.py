# -*- coding: utf-8 -*-
import json
import threading
import time
import re
from typing import List, Dict, Optional, Any, Callable

from .web_searcher import WebSearcher


def _get_default_tools():
    """Lazy import to avoid circular dependency with ai_client.py"""
    from houdini_agent.utils.ai_client import HOUDINI_TOOLS
    return HOUDINI_TOOLS


class AIClientAgentMixin:
    """Agent loop: streaming and JSON-mode tool-call orchestration."""

    # 查询型工具 & 操作型工具分类（共用常量）
    _QUERY_TOOLS = frozenset({
        'get_network_structure', 'get_node_parameters',
        'list_children',
        'read_selection', 'search_node_types',
        'semantic_search_nodes', 'find_nodes_by_param', 'check_errors',
        'search_local_doc', 'get_houdini_node_doc', 'get_node_inputs',
        'execute_python', 'execute_shell', 'web_search', 'fetch_webpage',
        'run_skill', 'list_skills',
        'capture_viewport',
    })
    _OP_TOOLS = frozenset({
        'create_node', 'create_nodes_batch', 'connect_nodes',
        'set_node_parameter', 'create_wrangle_node',
    })
    _FAILED_TOOL_REPEAT_LIMIT = 2
    # 防轮询风暴：连续这么多次用完全相同参数调用同一工具后，复用"重复失败保护"硬性拦截。
    # 典型场景：模型反复轮询 meshy_task_status 等后台任务进度（S0 录到过连续 36 次）。
    _CONSECUTIVE_SAME_CALL_LIMIT = 4

    # 多轮引导样板：每轮工具结果后注入，用于 steer 模型的下一条回复。
    # 这些文字只在 loop 内发给模型，绝不能写入持久化历史（否则会被当作工具真实
    # 输出训练，并随对话不断膨胀上下文）。见 _extract_new_messages。
    _GUIDANCE_FAIL = (
        '\n\n[注意：上述工具调用返回了错误，这是工具调用层面的参数或执行错误，'
        '不是Houdini节点cooking错误，无需调用check_errors。'
        '请直接根据错误信息修正参数后重新调用该工具。]'
    )
    # 运行中用户发来的消息：在迭代边界作为 user 消息交给模型
    _STEER_PREFIX = ("[The user sent this message while you were working. Take it into account "
                     "as you continue this turn; work already done stands.]\n")

    _GUIDANCE_THINK = (
        '\n\n[重要：你的下一条回复必须以 <think> 标签开头。'
        '在标签内分析以上执行结果和当前进度，'
        '检查 Todo 列表中哪些步骤已完成（用 update_todo 标记为 done），'
        '确认下一步计划后再继续执行。不要跳过 <think> 标签。]'
    )

    def _extract_new_messages(self, working_messages, initial_msg_count):
        """提取本轮新增的消息链用于持久化，剥除 loop 内注入的多轮引导样板。

        working_messages 里的 tool 消息可能被追加了 _GUIDANCE_FAIL / _GUIDANCE_THINK
        （供模型阅读），但这些不属于工具真实输出，持久化前必须剥除，否则污染历史与
        导出的训练数据。只对受影响的 tool 消息复制并清洗，其余消息保持原引用。
        """
        out = []
        for msg in working_messages[initial_msg_count:]:
            if msg.get('role') == 'tool' and isinstance(msg.get('content'), str) \
                    and (self._GUIDANCE_THINK in msg['content']
                         or self._GUIDANCE_FAIL in msg['content']):
                cleaned = dict(msg)
                cleaned['content'] = (
                    msg['content']
                    .replace(self._GUIDANCE_THINK, '')
                    .replace(self._GUIDANCE_FAIL, '')
                    .rstrip()
                )
                out.append(cleaned)
            elif '_anthropic_thinking_blocks' in msg:
                cleaned = dict(msg)
                cleaned.pop('_anthropic_thinking_blocks', None)
                out.append(cleaned)
            else:
                out.append(msg)
        return out

    _RE_EPHEMERAL_CONTEXT = re.compile(r'\n*\s*<retrieved_context>[\s\S]*?</retrieved_context>\s*')

    def _extract_persisted_history(self, working_messages):
        """当 loop 内发生上下文压缩/裁剪时，提取应回写到 session.history 的完整消息链。

        - 剥除所有头部临时 system 消息（基础 system prompt 与每轮临时注入）
        - 剥除 user 消息末尾附带的临时 <retrieved_context>...</retrieved_context>
        - 剥除 tool 消息里的 _GUIDANCE_THINK / _GUIDANCE_FAIL 样板
        - 剥除 reasoning_content，避免污染持久化历史
        """
        idx = 0
        n = len(working_messages)
        while idx < n and working_messages[idx].get('role') == 'system':
            idx += 1
        out = []
        for msg in working_messages[idx:]:
            clean = dict(msg)
            clean.pop('reasoning_content', None)
            clean.pop('_anthropic_thinking_blocks', None)
            role = clean.get('role')
            if role == 'user':
                c = clean.get('content')
                if isinstance(c, str) and '<retrieved_context>' in c:
                    clean['content'] = self._RE_EPHEMERAL_CONTEXT.sub('', c).rstrip()
                elif isinstance(c, list):
                    new_parts = []
                    changed = False
                    for p in c:
                        if isinstance(p, dict) and p.get('type') == 'text' and '<retrieved_context>' in str(p.get('text', '')):
                            stripped = self._RE_EPHEMERAL_CONTEXT.sub('', str(p.get('text', ''))).rstrip()
                            changed = True
                            if stripped:
                                new_parts.append({'type': 'text', 'text': stripped})
                        else:
                            new_parts.append(p)
                    if changed:
                        clean['content'] = new_parts
            elif role == 'tool' and isinstance(clean.get('content'), str) \
                    and (self._GUIDANCE_THINK in clean['content']
                         or self._GUIDANCE_FAIL in clean['content']):
                clean['content'] = (
                    clean['content']
                    .replace(self._GUIDANCE_THINK, '')
                    .replace(self._GUIDANCE_FAIL, '')
                    .rstrip()
                )
            out.append(clean)
        return out

    # 停止（对齐 Claude Code）：模型下一轮看到的说明。原文照搬 Claude Code 的写法。
    _INTERRUPT_MSG = "[Request interrupted by user]"
    _INTERRUPT_TOOL_MSG = "[Request interrupted by user for tool use]"
    _INTERRUPT_NOTE = ("\n\nNote: The user's next message may contain a correction or preference. Pay close "
                       "attention \u2014 if they explain what went wrong or how they'd prefer you to work, "
                       "consider saving that to memory for future sessions.")
    _TOOL_STOPPED_RUNNING = (
        "The user doesn't want to proceed with this tool use. The tool use was rejected (eg. if it was a file "
        "edit, the new_string was NOT written to the file). STOP what you are doing and wait for the user to "
        "tell you how to proceed. Correction to the text above: this call was stopped while running, not "
        "refused before it ran. It may have run in part or in full, and its changes may have been written. "
        "No permission prompt was involved. Work it started elsewhere (a remote command, a background "
        "process) may still be running, so check before starting the same work again. The instruction to "
        "stop and wait still stands.")
    _TOOL_NOT_RUN = ("The user doesn't want to take this action right now. STOP what you are doing and wait "
                     "for the user to tell you how to proceed.")

    def _stoppable(self, fn, *args, **kwargs):
        """在后台线程执行 fn，等待期间每 0.1s 看一次停止请求：用户点停止时立即返回，
        不再等这个工具跑完（它可能仍在 Houdini 里继续执行，结果丢弃）。"""
        if self._stop_event.is_set():
            return {"success": False, "_not_run": True, "error": "已停止，未执行"}
        box = {}

        def run():
            try:
                box["r"] = fn(*args, **kwargs)
            except BaseException as e:      # 交回调用线程处理
                box["e"] = e

        th = threading.Thread(target=run, daemon=True, name="hagent-tool")
        th.start()
        while th.is_alive():
            th.join(0.1)
            if th.is_alive() and self._stop_event.is_set():
                return {"success": False, "_interrupted": True, "error": "已停止（执行中被中断）"}
        if "e" in box:
            raise box["e"]
        return box.get("r")

    def _chat_stream_stoppable(self, **kwargs):
        """chat_stream 放到后台线程消费：网络在等首包 / 模型静默思考时，停止也能立即生效。"""
        import queue as _q
        q = _q.Queue(maxsize=256)
        _END = object()

        def produce():
            try:
                for item in self.chat_stream(**kwargs):
                    while True:
                        try:
                            q.put(item, timeout=0.2)
                            break
                        except _q.Full:
                            if self._stop_event.is_set():
                                return
                    if self._stop_event.is_set():
                        return
            except BaseException as e:
                q.put({"type": "error", "error": "%s: %s" % (type(e).__name__, e)})
            finally:
                try:
                    q.put(_END, timeout=1)
                except _q.Full:
                    pass

        threading.Thread(target=produce, daemon=True, name="hagent-stream").start()
        while True:
            try:
                item = q.get(timeout=0.1)
            except _q.Empty:
                if self._stop_event.is_set():
                    yield {"type": "stopped", "message": "用户停止了请求"}
                    return
                continue
            if item is _END:
                return
            yield item

    def _stopped_result(self, working_messages, initial_msg_count, content, final_content,
                        history_compressed, tool_calls_history, call_records, iteration, total_usage,
                        partial_text="", tool_use=False):
        """用户停止：保留已写出的文字，并像 Claude Code 一样告诉模型"被用户打断了"。"""
        if partial_text and partial_text.strip():
            working_messages.append({'role': 'assistant', 'content': partial_text})
        marker = self._INTERRUPT_TOOL_MSG if tool_use else self._INTERRUPT_MSG
        last = working_messages[-1] if working_messages else {}
        if not (last.get('role') == 'user' and last.get('content') in (self._INTERRUPT_MSG, self._INTERRUPT_TOOL_MSG)):
            working_messages.append({'role': 'user', 'content': marker})
        return {
            'ok': False,
            'error': '用户停止了请求',
            'content': content,
            'final_content': final_content,
            'new_messages': self._extract_new_messages(working_messages, initial_msg_count),
            'compressed_history': (
                self._extract_persisted_history(working_messages) if history_compressed else None
            ),
            'tool_calls_history': tool_calls_history,
            'call_records': call_records,
            'iterations': iteration,
            'stopped': True,
            'usage': total_usage,
        }

    @staticmethod
    def _notice(on_notice, text):
        """重试等过程提示：交给界面状态栏，不写进回复正文。"""
        if on_notice:
            try:
                on_notice(text)
            except Exception:
                pass

    @staticmethod
    def _classify_stream_error(error_msg: str, iteration: int) -> Dict[str, bool]:
        """统一分类流式 API 错误，供 native 与 JSON 两种 Agent Loop 共用。"""
        err = str(error_msg or '')
        err_lower = err.lower()
        is_context_exceeded = any(k in err_lower for k in (
            'context_length_exceeded', 'maximum context length',
            'max_tokens', 'token limit', 'too many tokens',
            'request too large', 'payload too large',
            'context window', 'input too long',
        )) or ('HTTP 413' in err)
        is_server_transient = any(k in err for k in (
            'HTTP 502', 'HTTP 503', 'HTTP 529', 'no available',
            'InvalidChunkLength', 'ChunkedEncodingError',
            'Connection broken', 'IncompleteRead',
            'ConnectionReset', 'RemoteDisconnected',
            '连接错误', '连接中断',
        ))
        is_image_schema_error = (
            ('image_url' in err_lower or 'image' in err_lower)
            and any(k in err_lower for k in (
                'unknown variant', 'expected `text`', 'invalid type',
                'does not support', 'unsupported',
            ))
        )
        is_format_error = ('HTTP 4' in err and not is_context_exceeded and iteration > 1)
        is_compress_fail = '压缩失败' in err
        return {
            'context_exceeded': is_context_exceeded,
            'server_transient': is_server_transient,
            'image_schema': is_image_schema_error,
            'format_error': is_format_error,
            'compress_fail': is_compress_fail,
            'recoverable': (
                is_context_exceeded or is_server_transient
                or is_image_schema_error or is_format_error or is_compress_fail
            ),
        }

    @staticmethod
    def _record_api_call_usage(total_usage: dict, call_records: list, usage: dict,
                               model: str, iteration: int, call_start: float,
                               has_tool_calls: bool) -> int:
        """统一累加单次 API 调用 usage 并写入 call_records，返回最新的实际上下文 token 锚点（0 表示无）。"""
        import datetime as _dt
        usage = usage or {}
        _rec_inp = int(usage.get('prompt_tokens', 0) or 0)
        _rec_out = int(usage.get('completion_tokens', 0) or 0)
        _rec_reason = int(usage.get('reasoning_tokens', 0) or 0)
        _rec_chit = int(usage.get('cache_hit_tokens', 0) or 0)
        _rec_cwrite = int(usage.get('cache_write_tokens', 0) or 0)
        _rec_cmiss = int(usage.get('cache_miss_tokens', 0) or 0)
        _rec_tot = int(usage.get('total_tokens', 0) or 0)

        if usage:
            total_usage['prompt_tokens'] += _rec_inp
            total_usage['completion_tokens'] += _rec_out
            total_usage['reasoning_tokens'] += _rec_reason
            total_usage['total_tokens'] += _rec_tot
            total_usage['cache_hit_tokens'] += _rec_chit
            total_usage['cache_write_tokens'] += _rec_cwrite
            total_usage['cache_miss_tokens'] += _rec_cmiss

        try:
            from houdini_agent.utils.token_optimizer import calculate_cost as _calc_cost
            _rec_cost = _calc_cost(
                model, _rec_inp, _rec_out, _rec_chit, _rec_cmiss, _rec_reason,
                cache_write=_rec_cwrite,
            )
        except Exception:
            _rec_cost = 0.0

        call_records.append({
            'timestamp': _dt.datetime.now().isoformat(),
            'model': model,
            'iteration': iteration,
            'input_tokens': _rec_inp,
            'output_tokens': _rec_out,
            'reasoning_tokens': _rec_reason,
            'cache_hit': _rec_chit,
            'cache_write': _rec_cwrite,
            'cache_miss': _rec_cmiss,
            'total_tokens': _rec_tot,
            'latency': round(time.time() - call_start, 2),
            'has_tool_calls': has_tool_calls,
            'estimated_cost': _rec_cost,
        })
        if _rec_inp:
            non_reason_out = max(0, _rec_out - _rec_reason) if 0 < _rec_reason <= _rec_out else _rec_out
            return _rec_inp + non_reason_out
        return 0

    @staticmethod
    def _record_compaction_usage(total_usage: dict, call_records: list, meta: dict, iteration: int) -> None:
        """将压缩摘要 LLM 调用自身的 token 消耗计入 total_usage 与 call_records。"""
        u = meta.get('usage') if isinstance(meta, dict) else None
        if not isinstance(u, dict) or not u:
            return
        inp = int(u.get('prompt_tokens', 0) or 0)
        out = int(u.get('completion_tokens', 0) or 0)
        reason = int(u.get('reasoning_tokens', 0) or 0)
        chit = int(u.get('cache_hit_tokens', 0) or 0)
        cwrite = int(u.get('cache_write_tokens', 0) or 0)
        cmiss = int(u.get('cache_miss_tokens', 0) or 0)
        tot = int(u.get('total_tokens', 0) or (inp + out))
        if not (inp or out or tot):
            return
        total_usage['prompt_tokens'] += inp
        total_usage['completion_tokens'] += out
        total_usage['reasoning_tokens'] += reason
        total_usage['total_tokens'] += tot
        total_usage['cache_hit_tokens'] += chit
        total_usage['cache_write_tokens'] += cwrite
        total_usage['cache_miss_tokens'] += cmiss
        model = meta.get('model') or ''
        try:
            from houdini_agent.utils.token_optimizer import calculate_cost as _calc_cost
            cost = _calc_cost(model, inp, out, chit, cmiss, reason, cache_write=cwrite)
        except Exception:
            cost = 0.0
        import datetime as _dt
        call_records.append({
            'timestamp': _dt.datetime.now().isoformat(),
            'model': model,
            'iteration': iteration,
            'input_tokens': inp,
            'output_tokens': out,
            'reasoning_tokens': reason,
            'cache_hit': chit,
            'cache_write': cwrite,
            'cache_miss': cmiss,
            'total_tokens': tot,
            'latency': 0.0,
            'has_tool_calls': False,
            'is_compaction': True,
            'estimated_cost': cost,
        })

    @staticmethod
    def _compute_cache_hit_rate(total_usage: dict) -> float:
        """按总输入 prompt_tokens 为分母计算缓存命中率（兼容 OpenAI/CPA/Anthropic/DeepSeek）。"""
        hit = int(total_usage.get('cache_hit_tokens', 0) or 0)
        prompt = int(total_usage.get('prompt_tokens', 0) or 0)
        denom = prompt or (
            hit
            + int(total_usage.get('cache_write_tokens', 0) or 0)
            + int(total_usage.get('cache_miss_tokens', 0) or 0)
        )
        return (min(hit, denom) / denom) if denom > 0 else 0.0

    @staticmethod
    def _tool_signature(tool_name: str, arguments: dict) -> str:
        try:
            arg_s = json.dumps(arguments or {}, sort_keys=True, ensure_ascii=False, default=str)
        except Exception:
            arg_s = str(arguments or {})
        return f"{tool_name}:{arg_s}"

    @classmethod
    def _repeat_failed_tool_result(cls, tool_name: str, arguments: dict, count: int) -> dict:
        return {
            "success": False,
            "error": (
                "[重复失败保护] 这个工具已经用完全相同参数失败 %d 次，系统已阻止再次执行。\n"
                "请不要重复相同调用。你必须先根据上一次错误修改参数/代码，换用其他工具，"
                "或者向用户说明当前阻塞原因。\n"
                "工具: %s\n参数: %s"
            ) % (count, tool_name, json.dumps(arguments or {}, ensure_ascii=False, default=str)[:1200])
        }

    @staticmethod
    def _is_tool_success(result: Any) -> bool:
        return isinstance(result, dict) and bool(result.get("success"))

    @staticmethod
    def _looks_like_raw_tool_marker(text: str) -> bool:
        t = text or ""
        return any(x in t for x in (
            "<|tool_calls_section_begin|>", "<|tool_call_begin|>",
            "functions.", "\"tool_calls\"", "'tool_calls'",
        ))

    def _fallback_summary_from_tools(self, tool_calls_history: list) -> str:
        if not tool_calls_history:
            return "执行已停止，但没有生成最终总结。"
        ok = 0
        fail = 0
        recent = []
        for h in tool_calls_history[-8:]:
            name = h.get("tool_name", "tool")
            r = h.get("result", {})
            success = self._is_tool_success(r)
            ok += 1 if success else 0
            fail += 0 if success else 1
            detail = ""
            if isinstance(r, dict):
                detail = str(r.get("result") or r.get("error") or "")[:160]
            recent.append("- [%s] %s: %s" % ("ok" if success else "failed", name, detail))
        return (
            "工具执行已结束，但模型没有生成正常总结。\n\n"
            "最近工具结果：\n%s\n\n"
            "成功 %d 次，失败 %d 次。若仍需继续，请基于上面的失败原因修改方案，不要重复相同失败调用。"
        ) % ("\n".join(recent), ok, fail)

    def _sanitize_final_text(self, text: str, tool_calls_history: Optional[list] = None) -> str:
        out = text or ""
        for _pat in getattr(self, "_RE_CLEAN_PATTERNS", []):
            out = _pat.sub("", out)
        out = re.sub(r"<\|tool_calls_section_begin\|>[\s\S]*?<\|tool_calls_section_end\|>", "", out)
        out = re.sub(r"<\|tool_call_begin\|>[\s\S]*?<\|tool_call_end\|>", "", out)
        out = out.strip()
        if not out or self._looks_like_raw_tool_marker(out):
            return self._fallback_summary_from_tools(tool_calls_history or [])
        return out

    # ============================================================
    # Agent Loop（流式版本）
    # ============================================================

    def agent_loop_stream(self,
                          messages: List[Dict[str, Any]],
                          model: str = 'gpt-5.2',
                          provider: str = 'openai',
                          max_iterations: int = 999,
                          temperature: float = 0.17,
                          max_tokens: Optional[int] = None,
                          enable_thinking: bool = True,
                          supports_vision: bool = True,
                          tools_override: Optional[List[dict]] = None,
                          on_content: Optional[Callable[[str], None]] = None,
                          on_thinking: Optional[Callable[[str], None]] = None,
                          on_tool_call: Optional[Callable[[str, dict], None]] = None,
                          on_tool_result: Optional[Callable[[str, dict, dict], None]] = None,
                          on_tool_args_delta: Optional[Callable[[str, str, str], None]] = None,
                          on_iteration_start: Optional[Callable[[int], None]] = None,
                          on_turn_end: Optional[Callable[[str], Optional[str]]] = None,
                          on_steer: Optional[Callable[[], Optional[str]]] = None,
                          on_compaction: Optional[Callable[[dict], None]] = None,
                          on_notice: Optional[Callable[[str], None]] = None,
                          context_limit: int = 128000,
                          initial_actual_tokens: int = 0,
                          state_context: str = '',
                          think_tags: bool = True) -> Dict[str, Any]:
        """流式 Agent Loop

        Args:
            enable_thinking: 是否启用思考模式（影响原生推理模型的 thinking 参数）
            supports_vision: 模型是否支持图片输入（False 时自动剥离 image_url 内容）
            on_content: 内容回调 (content) -> None
            on_thinking: 思考回调 (content) -> None
            on_tool_call: 工具调用开始回调 (name, args) -> None
            on_tool_result: 工具结果回调 (name, args, result) -> None
            on_iteration_start: 每轮 API 请求开始时的回调 (iteration) -> None
                                用于 UI 显示 "Generating..." 等待状态
            on_turn_end: 回合结束检查 (final_text) -> Optional[str]
                                AI 返回纯文本（无 tool_calls）准备结束时调用。返回一条消息
                                （Stop hook 阻止 / 计划或 Todo 未完成 / 只宣布不执行）时，
                                loop 把它作为 user 消息注入并继续；返回 None 则正常结束。
            context_limit: 上下文 token 上限（默认 128000），用于主动压缩判断

        Returns:
            {"ok": bool, "content": str, "final_content": str,
             "new_messages": list, "tool_calls_history": list, "iterations": int}
        """
        if not self._tool_executor:
            return {'ok': False, 'error': '未设置工具执行器', 'content': '', 'tool_calls_history': [], 'iterations': 0}

        working_messages = list(messages)

        # ── 预处理：非视觉模型剥离所有 image_url 内容 ──
        if not supports_vision:
            n_stripped = self._strip_image_content(working_messages, keep_recent_user=0)
            if n_stripped > 0:
                print(f"[AI Client] 非视觉模型 ({model})：已剥离 {n_stripped} 张图片")

        initial_msg_count = len(working_messages)  # 跟踪初始消息数量，用于提取新消息链
        tool_calls_history = []
        call_records = []  # 每次 API 调用的详细记录（对齐 Cursor）
        full_content = ""
        iteration = 0

        # ★ 工具列表：支持外部覆盖（用于 Ask 模式等场景）
        # 注意：外部插件工具已在 ai_tab._run_agent 中合并到 tools_override，
        # 此处不再重复合并，避免工具重复。
        effective_tools = list(tools_override if tools_override is not None else _get_default_tools())

        # 累积 usage 统计（用于 cache 命中率统计）
        total_usage = {
            'prompt_tokens': 0,
            'completion_tokens': 0,
            'reasoning_tokens': 0,
            'total_tokens': 0,
            'cache_hit_tokens': 0,
            'cache_write_tokens': 0,
            'cache_miss_tokens': 0,
        }
        _history_compressed = False
        _last_actual_tokens = max(0, int(initial_actual_tokens or 0))
        _compactions_this_turn = 0
        _compaction_disabled = False

        # 防止死循环：检测重复工具调用
        recent_tool_signatures = []  # 最近的工具调用签名
        max_tool_calls = 999  # 不限制总调用次数（仅保留连续重复检测）
        total_tool_calls = 0
        consecutive_same_calls = 0  # 连续相同调用计数
        last_call_signature = None
        server_error_retries = 0    # 连续服务端错误重试计数
        max_server_retries = 3      # 最多重试 3 次服务端错误

        # ★ Cursor 风格：同轮去重缓存
        # 如果 AI 在同一 turn 中用相同参数调用相同工具，直接返回缓存结果
        # key: "tool_name:sorted_args_json" → value: result dict
        _turn_dedup_cache: Dict[str, dict] = {}
        failed_tool_signatures: Dict[str, int] = {}

        # ★ 消息清洗 dirty 标志（避免每轮都 O(n) 遍历消息列表）
        _needs_sanitize = True
        # ★ 回合守卫：输出截断恢复次数 / 截断在工具调用里时待注入的说明
        from ..core import turn_guard as _tg
        _truncation_recoveries = 0
        _pending_guard_note = None

        while iteration < max_iterations:
            if _pending_guard_note:
                working_messages.append({'role': 'user', 'content': _pending_guard_note})
                _pending_guard_note = None
                _needs_sanitize = True
            # 检查停止请求
            if self._stop_event.is_set():
                return self._stopped_result(
                    working_messages, initial_msg_count, full_content, '', _history_compressed,
                    tool_calls_history, call_records, iteration, total_usage)

            iteration += 1
            _call_start = time.time()  # 记录本次 API 调用起始时间（对齐 Cursor 延迟统计）

            # 运行中发来的消息（Claude Code 语义）：迭代边界取出，作为 user 消息进入下一次请求；
            # 不打断当前轮，已执行的工具不作废。聊天流里的显示由 controller 负责。
            if on_steer is not None:
                try:
                    steer_text = on_steer() or ""
                except Exception:
                    steer_text = ""
                if steer_text.strip():
                    working_messages.append({
                        'role': 'user',
                        'content': self._STEER_PREFIX + steer_text.strip(),
                    })
                    _needs_sanitize = True

            # 收集本轮的内容和工具调用
            round_content = ""
            round_thinking = ""
            round_thinking_blocks = []
            round_tool_calls = []
            round_finish = None
            should_retry = False  # 错误恢复标志
            should_abort = False  # 不可恢复错误标志
            abort_error = ""
            _round_content_started = False  # ★ 标记本轮是否已发出首个 content chunk

            # 发送前清洗消息（仅在新增 tool 消息后才需要，避免无谓的 O(n) 遍历）
            if _needs_sanitize:
                working_messages = self._sanitize_working_messages(working_messages)
                _needs_sanitize = False

            # 诊断：仅打印消息数量摘要（完整内容通过"导出训练数据"功能获取）
            if iteration > 1:
                from collections import Counter
                role_counts = Counter(m.get('role', '?') for m in working_messages)
                summary = ', '.join(f"{r}={c}" for r, c in role_counts.items())
                print(f"[AI Client] iteration={iteration}, messages={len(working_messages)} ({summary})")

            # ★ Claude Agent SDK 风格自动压缩：优先参考跨轮/上轮真实 API usage + 本地估算；
            # 未达阈值前绝不修改任何历史前缀（100% 保护 Prompt Cache），且具备防重复压缩保护
            _compact_thresh = (
                self._compaction_threshold(context_limit)
                if hasattr(self, '_compaction_threshold') else int(context_limit * 0.85)
            ) if context_limit else 0
            est_tokens = self._estimate_messages_tokens(working_messages, effective_tools)
            cur_tokens = max(_last_actual_tokens, est_tokens)
            if _compact_thresh and cur_tokens >= _compact_thresh and not _compaction_disabled and _compactions_this_turn < 2:
                print(f"[AI Client] ⚠️ 上下文 ~{cur_tokens} tokens（阈值 {_compact_thresh}），触发自动压缩")
                _cmp_meta: Dict[str, Any] = {}
                compressed_wm = self._smart_compress_in_loop(
                    working_messages, tool_calls_history,
                    context_limit, supports_vision, effective_tools,
                    model=model, provider=provider,
                    current_tokens=cur_tokens,
                    state_context=state_context,
                    meta_out=_cmp_meta,
                )
                self._record_compaction_usage(total_usage, call_records, _cmp_meta, iteration)
                if compressed_wm is not working_messages:
                    working_messages = compressed_wm
                    _history_compressed = True
                    _last_actual_tokens = 0
                    _needs_sanitize = True
                    _compactions_this_turn += 1
                    _b_tok = int(_cmp_meta.get('before_tokens') or cur_tokens)
                    _a_tok = int(_cmp_meta.get('after_tokens') or self._estimate_messages_tokens(working_messages, effective_tools))
                    if _b_tok > 0 and _a_tok >= int(_b_tok * 0.85):
                        _compaction_disabled = True
                    if on_compaction:
                        try:
                            on_compaction(_cmp_meta or {
                                'before_tokens': _b_tok, 'after_tokens': _a_tok,
                                'used_llm': False,
                            })
                        except Exception:
                            pass
                else:
                    _compaction_disabled = True

            # ★ 通知 UI 新一轮 API 请求即将开始（用于显示 "Generating..." 状态）
            if on_iteration_start:
                on_iteration_start(iteration)

            # ★ Hook: on_before_request — 允许插件修改 messages
            try:
                from .hooks import get_hook_manager as _ghm
                working_messages = _ghm().fire_filter(
                    'on_before_request', working_messages,
                    model=model, provider=provider, iteration=iteration)
            except Exception:
                pass

            # 流式请求
            for chunk in self._chat_stream_stoppable(
                messages=working_messages,
                model=model,
                provider=provider,
                temperature=temperature,
                max_tokens=max_tokens,
                tools=effective_tools,
                tool_choice='auto',
                enable_thinking=enable_thinking
            ):
                # 检查停止请求
                if self._stop_event.is_set():
                    return self._stopped_result(
                        working_messages, initial_msg_count, full_content + round_content, round_content,
                        _history_compressed, tool_calls_history, call_records, iteration, total_usage,
                        partial_text=round_content)

                chunk_type = chunk.get('type')

                if chunk_type == 'stopped':
                    return self._stopped_result(
                        working_messages, initial_msg_count, full_content + round_content, round_content,
                        _history_compressed, tool_calls_history, call_records, iteration, total_usage,
                        partial_text=round_content)

                if chunk_type == 'content':
                    content = chunk.get('content', '')
                    # 清理XML标签（使用预编译正则，避免每 chunk 重复编译）
                    cleaned_chunk = content
                    for _pat in self._RE_CLEAN_PATTERNS:
                        cleaned_chunk = _pat.sub('', cleaned_chunk)

                    # ★ 修复多轮 iteration 内容粘连：
                    # 如果上一轮已有 content（full_content 非空），且本轮是首个 content chunk，
                    # 自动注入 \n\n 段落分隔符，避免 AI 跨 iteration 的文字粘在一起
                    if cleaned_chunk and not _round_content_started and full_content:
                        # 检查 full_content 末尾是否已有足够换行
                        if not full_content.endswith('\n\n'):
                            sep = '\n\n' if not full_content.endswith('\n') else '\n'
                            round_content += sep
                            if on_content:
                                on_content(sep)
                        _round_content_started = True
                    elif cleaned_chunk:
                        _round_content_started = True

                    round_content += cleaned_chunk
                    if on_content and cleaned_chunk:
                        on_content(cleaned_chunk)
                    # ★ Hook: on_content_chunk — 插件实时过滤/转换内容
                    if cleaned_chunk:
                        try:
                            from .hooks import get_hook_manager as _ghm
                            _ghm().fire('on_content_chunk', content=cleaned_chunk, iteration=iteration)
                        except Exception:
                            pass

                elif chunk_type == 'thinking':
                    thinking_text = chunk.get('content', '')
                    round_thinking += thinking_text
                    if on_thinking and thinking_text:
                        on_thinking(thinking_text)

                elif chunk_type == 'thinking_block':
                    tb = chunk.get('block')
                    if isinstance(tb, dict):
                        round_thinking_blocks.append(tb)

                elif chunk_type == 'tool_args_delta':
                    if on_tool_args_delta:
                        on_tool_args_delta(
                            chunk.get('name', ''),
                            chunk.get('delta', ''),
                            chunk.get('accumulated', ''),
                        )

                elif chunk_type == 'tool_call':
                    tc = chunk.get('tool_call')
                    print(f"[AI Client] Tool call: {tc.get('function', {}).get('name', 'unknown')}")
                    round_tool_calls.append(tc)

                elif chunk_type == 'error':
                    error_msg = chunk.get('error', '')
                    print(f"[AI Client] Agent loop error at iteration {iteration}: {error_msg}")
                    _ec = self._classify_stream_error(error_msg, iteration)
                    is_context_exceeded = _ec['context_exceeded']
                    is_server_transient = _ec['server_transient']
                    is_image_schema_error = _ec['image_schema']
                    is_compress_fail = _ec['compress_fail']
                    is_recoverable = _ec['recoverable']

                    if is_recoverable:
                        server_error_retries += 1

                        # 超过最大重试次数 → 停止
                        if server_error_retries > max_server_retries:
                            print(f"[AI Client] 错误已重试 {max_server_retries} 次，放弃")
                            should_abort = True
                            abort_error = f"连续出错 {max_server_retries} 次: {error_msg}"
                            break

                        cleanup_count = 0

                        if is_image_schema_error:
                            print("[AI Client] 模型/API 不接受图片内容，剥离图片后重试")
                            self._notice(on_notice, "当前模型不支持图片输入，已移除图片后重试…")
                            supports_vision = False
                            cleanup_count = self._strip_image_content(working_messages, keep_recent_user=0)

                        elif is_context_exceeded:
                            # ---- 真正的上下文超限：渐进式裁剪 ----
                            print(f"[AI Client] 上下文超限，进行渐进式裁剪 (第{server_error_retries}次)")
                            self._notice(on_notice, "上下文超限，裁剪后重试（%d/%d）…" % (server_error_retries, max_server_retries))
                            old_len = len(working_messages)
                            working_messages = self._progressive_trim(
                                working_messages, tool_calls_history,
                                trim_level=server_error_retries,  # 逐次加大裁剪力度
                                supports_vision=supports_vision,
                                context_limit=context_limit,
                                model=model, provider=provider,
                            )
                            _history_compressed = True
                            _last_actual_tokens = 0
                            _needs_sanitize = True
                            cleanup_count = old_len - len(working_messages)

                        elif is_server_transient or is_compress_fail:
                            # ---- 临时服务器错误：先等待重试，不急着裁剪 ----
                            wait_seconds = 5 * server_error_retries
                            self._notice(on_notice, "服务端暂时不可用，%d 秒后重试（%d/%d）…" % (wait_seconds, server_error_retries, max_server_retries))
                            time.sleep(wait_seconds)

                            # 只在第2次及以后重试时才裁剪（第1次纯等待重试，给服务器恢复机会）
                            if server_error_retries >= 2:
                                print(f"[AI Client] 服务端连续出错，尝试轻度裁剪上下文")
                                old_len = len(working_messages)
                                working_messages = self._progressive_trim(
                                    working_messages, tool_calls_history,
                                    trim_level=server_error_retries - 1,  # 比上下文超限更温和
                                    supports_vision=supports_vision,
                                    context_limit=context_limit,
                                    model=model, provider=provider,
                                )
                                _history_compressed = True
                                _last_actual_tokens = 0
                                _needs_sanitize = True
                                cleanup_count = old_len - len(working_messages)

                        else:
                            # ---- 4xx 格式问题 → 移除末尾可能有问题的消息 ----
                            # 先剥离尾部注入的多模态 user 消息（capture_viewport 回注的图片块）
                            # 这类消息不在 tool/assistant 清理范围内，但格式错误会导致连续 400
                            while (working_messages and cleanup_count < 5 and
                                   working_messages[-1].get('role') == 'user' and
                                   working_messages[-1] is not messages[0] and
                                   isinstance(working_messages[-1].get('content'), list) and
                                   any(p.get('type') in ('image_url', 'image')
                                       for p in working_messages[-1]['content']
                                       if isinstance(p, dict))):
                                working_messages.pop()
                                cleanup_count += 1
                            while (working_messages and cleanup_count < 20 and
                                   working_messages[-1].get('role') in ('tool', 'system')
                                   and working_messages[-1] is not messages[0]):
                                working_messages.pop()
                                cleanup_count += 1
                            if working_messages and working_messages[-1].get('role') == 'assistant':
                                working_messages.pop()
                                cleanup_count += 1

                        print(f"[AI Client] 重试 {server_error_retries}/{max_server_retries}, 移除了 {cleanup_count} 条消息")
                        should_retry = True
                        break  # 退出 for 循环，回到 while 循环重试

                    # 无法恢复
                    should_abort = True
                    abort_error = error_msg
                    break  # 退出 for 循环

                elif chunk_type == 'done':
                    # 成功收到响应 → 重置服务端错误重试计数
                    server_error_retries = 0
                    round_finish = chunk.get('finish_reason')
                    _actual = self._record_api_call_usage(
                        total_usage, call_records, chunk.get('usage', {}),
                        model, iteration, _call_start, has_tool_calls=len(round_tool_calls) > 0,
                    )
                    if _actual:
                        _last_actual_tokens = _actual
                    break

            # 错误恢复：跳过本轮剩余逻辑，重新请求 API
            if should_retry:
                full_content += round_content
                continue  # 正确地重新进入 while 循环

            # 不可恢复错误：返回
            if should_abort:
                return {
                    'ok': False,
                    'error': abort_error,
                    'content': full_content,
                    'final_content': '',
                    'new_messages': self._extract_new_messages(working_messages, initial_msg_count),
                    'compressed_history': (
                        self._extract_persisted_history(working_messages)
                        if _history_compressed else None
                    ),
                    'tool_calls_history': tool_calls_history,
                    'call_records': call_records,
                    'iterations': iteration,
                    'usage': total_usage
                }

            # ★ 输出被 token 上限截断：不是回合结束（对齐 Claude Code）。
            # 截在工具调用里的那次调用参数不完整——丢弃、绝不执行。
            if _tg.is_truncated(round_finish):
                round_tool_calls, _broken = _tg.split_broken_tool_calls(round_tool_calls)
                if _broken:
                    print(f"[AI Client] ✂ 输出截断，丢弃不完整的工具调用: {_broken}")
                if not round_tool_calls and _truncation_recoveries < _tg.MAX_TRUNCATION_RECOVERIES:
                    _truncation_recoveries += 1
                    full_content += round_content
                    if round_content:
                        working_messages.append({'role': 'assistant', 'content': round_content})
                    working_messages.append({'role': 'user', 'content': _tg.truncation_message(
                        bool(_broken), round_content, round_thinking, _truncation_recoveries)})
                    _needs_sanitize = True
                    _round_content_started = False
                    print(f"[AI Client] ✂ 输出截断恢复 {_truncation_recoveries}/{_tg.MAX_TRUNCATION_RECOVERIES}")
                    continue
                if _broken:
                    _pending_guard_note = _tg.TRUNC_TOOL

            # 如果没有工具调用，完成
            if not round_tool_calls:
                # ★ 回合结束检查：Stop hook / 计划或 Todo 未完成 / 只宣布下一步却没行动
                _resume_msg = None
                if on_turn_end:
                    try:
                        _resume_msg = on_turn_end(round_content or '')
                    except Exception as _pe:
                        print(f"[AI Client] on_turn_end error: {_pe}")

                if _resume_msg:
                    print(f"[AI Client] ★ 回合结束检查要求继续：{_resume_msg[:80]}")
                    full_content += round_content
                    _assistant_msg = {'role': 'assistant', 'content': round_content or ''}
                    if round_thinking:
                        _assistant_msg['reasoning_content'] = round_thinking
                    working_messages.append(_assistant_msg)
                    working_messages.append({'role': 'user', 'content': _resume_msg})
                    _needs_sanitize = True
                    _round_content_started = False
                    continue  # 继续 while 循环，开始新一轮 API 请求

                full_content += round_content
                total_usage['cache_hit_rate'] = self._compute_cache_hit_rate(total_usage)

                _result = {
                    'ok': True,
                    'content': full_content,
                    'final_content': round_content,  # 最后一轮的回复（不含中间轮次）
                    'new_messages': self._extract_new_messages(working_messages, initial_msg_count),  # 原生工具交互链
                    'compressed_history': (
                        self._extract_persisted_history(working_messages)
                        if _history_compressed else None
                    ),
                    'tool_calls_history': tool_calls_history,
                    'call_records': call_records,
                    'iterations': iteration,
                    'usage': total_usage
                }

                # ★ Hook: on_after_response — 通知插件 Agent Loop 结束
                try:
                    from .hooks import get_hook_manager as _ghm
                    _ghm().fire('on_after_response',
                               result=_result, model=model, provider=provider)
                except Exception:
                    pass

                return _result

            # 添加助手消息（确保 tool_call ID 完整）
            self._ensure_tool_call_ids(round_tool_calls)

            # ★ 防御性修复：确保每个 tool_call 的 arguments 是合法 JSON
            # 某些代理（如 duojie）可能产生拼接的无效 JSON，存入历史后会导致下一轮 API 400 错误
            for _tc in round_tool_calls:
                _args_str = _tc.get('function', {}).get('arguments', '{}')
                try:
                    json.loads(_args_str)
                except (json.JSONDecodeError, ValueError):
                    # arguments 不是合法 JSON，尝试提取第一个完整 JSON 对象
                    _depth = 0
                    _start = -1
                    _fixed = None
                    for _ci, _ch in enumerate(_args_str):
                        if _ch == '{':
                            if _depth == 0:
                                _start = _ci
                            _depth += 1
                        elif _ch == '}':
                            _depth -= 1
                            if _depth == 0 and _start >= 0:
                                _candidate = _args_str[_start:_ci+1]
                                try:
                                    json.loads(_candidate)
                                    _fixed = _candidate
                                except:
                                    pass
                                break
                    _tc['function']['arguments'] = _fixed if _fixed else '{}'
                    print(f"[AI Client] 修正了无效的 tool_call arguments -> {_tc['function']['arguments'][:80]}")

            assistant_msg = {'role': 'assistant', 'tool_calls': round_tool_calls}
            # content 为空时必须传 None（null）而非空字符串
            # Claude/Anthropic 兼容代理拒绝 content="" + tool_calls 共存
            assistant_msg['content'] = round_content or None
            # reasoning_content 仅在回传消息时对 DeepSeek / 原生 GLM 有效
            # Duojie 的 reasoning_content 无需在后续请求中回传
            if self.is_reasoning_model(model) and provider in ('deepseek', 'glm'):
                assistant_msg['reasoning_content'] = round_thinking or ''
            if round_thinking_blocks:
                assistant_msg['_anthropic_thinking_blocks'] = round_thinking_blocks
            working_messages.append(assistant_msg)

            # 执行工具调用（web 工具并行，Houdini 工具串行）
            # 预处理所有工具调用
            parsed_calls = []
            for tool_call in round_tool_calls:
                tool_id = tool_call.get('id', '')
                function = tool_call.get('function', {})
                tool_name = function.get('name', '')
                args_str = function.get('arguments', '{}')
                try:
                    arguments = json.loads(args_str)
                except:
                    arguments = {}
                parsed_calls.append((tool_id, tool_name, arguments, tool_call))

            # 执行前就通知界面（运行中的工具行，停止时可标成"已停止"）
            if on_tool_call:
                for _tid, _tn, _ta, _ in parsed_calls:
                    on_tool_call(_tn, _ta)

            # ★ 同轮去重：纯查询类工具用相同参数重复调用时直接返回缓存
            # 区分「纯静态文档/类型查询」与「场景状态查询」（场景变动时后者必须全量失效）；
            # 有副作用/状态变化的工具（含 perf_stop_and_report）绝不进入去重白名单
            _STATIC_DEDUP_TOOLS = frozenset({
                'search_node_types', 'semantic_search_nodes',
                'search_local_doc', 'get_houdini_node_doc', 'list_skills',
            })
            _SCENE_DEDUP_TOOLS = frozenset({
                'get_network_structure', 'get_node_parameters', 'list_children',
                'read_selection', 'find_nodes_by_param', 'check_errors',
                'get_node_inputs', 'get_node_positions', 'list_network_boxes',
                'get_geometry_info',
            })
            _DEDUP_TOOLS = _STATIC_DEDUP_TOOLS | _SCENE_DEDUP_TOOLS

            # 分离可并行工具（web + shell）和 Houdini 工具（需主线程串行）
            _ASYNC_TOOL_NAMES = frozenset({'web_search', 'fetch_webpage', 'execute_shell'})
            async_calls = [(i, pc) for i, pc in enumerate(parsed_calls) if pc[1] in _ASYNC_TOOL_NAMES]
            houdini_calls = [(i, pc) for i, pc in enumerate(parsed_calls) if pc[1] not in _ASYNC_TOOL_NAMES]

            # 结果槽位：保持原始顺序
            results_ordered = [None] * len(parsed_calls)
            dedup_flags = [False] * len(parsed_calls)  # 标记哪些是缓存命中

            # --- 先检查去重缓存 ---
            blocked_flags = [False] * len(parsed_calls)
            for idx, (tid, tname, targs, _tc) in enumerate(parsed_calls):
                dedup_key = self._tool_signature(tname, targs)
                fail_count = failed_tool_signatures.get(dedup_key, 0)
                if fail_count >= self._FAILED_TOOL_REPEAT_LIMIT:
                    results_ordered[idx] = self._repeat_failed_tool_result(tname, targs, fail_count)
                    blocked_flags[idx] = True
                    print(f"[AI Client] 🛑 重复失败保护: {tname}({json.dumps(targs, ensure_ascii=False, default=str)[:100]})")
                    continue
                if tname in _DEDUP_TOOLS and dedup_key in _turn_dedup_cache:
                    # ★ 缓存命中：直接返回之前的结果
                    results_ordered[idx] = _turn_dedup_cache[dedup_key]
                    dedup_flags[idx] = True
                    print(f"[AI Client] ♻️ 同轮去重命中: {tname}({json.dumps(targs, ensure_ascii=False, default=str)[:80]})")

            # 分离未缓存的调用
            uncached_async = [(i, pc) for i, pc in enumerate(parsed_calls)
                             if pc[1] in _ASYNC_TOOL_NAMES and not dedup_flags[i] and results_ordered[i] is None]
            uncached_houdini = [(i, pc) for i, pc in enumerate(parsed_calls)
                               if pc[1] not in _ASYNC_TOOL_NAMES and not dedup_flags[i] and results_ordered[i] is None]

            # --- 并行执行未缓存的 async 工具（web + shell） ---
            import re as _re

            def _safe_exec(tid, tname, targs):
                """单工具执行保护：args dict 里有 tool_name/self 之类的键会让
                **targs 与形参冲突（TypeError: multiple values），异常一旦逃出
                就把整轮 agent run 炸掉。这里兜底成失败结果。"""
                try:
                    return self._stoppable(self._tool_executor, tname, **targs)
                except TypeError as e:
                    if 'multiple values' in str(e) or 'unexpected keyword' in str(e):
                        return {"success": False, "error":
                                "参数不匹配: %s（检查工具参数名是否正确）" % e}
                    raise
                except Exception as e:
                    return {"success": False, "error": "工具执行异常: %s" % e}

            # --- 并行执行未缓存的 async 工具（web + shell） ---
            if len(uncached_async) > 1:
                import concurrent.futures
                def _exec_async(idx_pc):
                    idx, (tid, tname, targs, _tc) = idx_pc
                    if tname == 'web_search':
                        return idx, self._stoppable(self._execute_web_search, targs)
                    elif tname == 'fetch_webpage':
                        return idx, self._stoppable(self._execute_fetch_webpage, targs)
                    else:  # execute_shell
                        return idx, _safe_exec(tid, tname, targs)
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(uncached_async))) as pool:
                    for idx, result in pool.map(_exec_async, uncached_async):
                        results_ordered[idx] = result
            elif len(uncached_async) == 1:
                idx, (tid, tname, targs, _tc) = uncached_async[0]
                if tname == 'web_search':
                    results_ordered[idx] = self._stoppable(self._execute_web_search, targs)
                elif tname == 'fetch_webpage':
                    results_ordered[idx] = self._stoppable(self._execute_fetch_webpage, targs)
                else:  # execute_shell
                    results_ordered[idx] = _safe_exec(tid, tname, targs)

            # --- 执行未缓存的 Houdini 工具（需主线程） ---
            # ★ 只读工具批量执行：减少 N 次信号往返为 1 次
            _BATCH_READONLY = frozenset({
                'get_network_structure', 'get_node_parameters', 'list_children',
                'read_selection', 'search_node_types', 'semantic_search_nodes',
                'find_nodes_by_param', 'get_node_inputs', 'check_errors',
                'search_local_doc', 'get_houdini_node_doc', 'list_skills',
                'get_node_positions', 'list_network_boxes',
                'perf_start_profile', 'perf_stop_and_report',
            })
            # 分离只读和写入工具
            readonly_batch = [(i, pc) for i, pc in uncached_houdini if pc[1] in _BATCH_READONLY]
            mutating_calls = [(i, pc) for i, pc in uncached_houdini if pc[1] not in _BATCH_READONLY]

            # 批量执行只读工具（如果有 batch executor 且 >1 个只读调用）
            if len(readonly_batch) > 1 and getattr(self, '_batch_tool_executor', None):
                batch_input = [(tname, targs) for _, (_, tname, targs, _) in readonly_batch]
                try:
                    batch_results = self._stoppable(self._batch_tool_executor, batch_input)
                    if isinstance(batch_results, dict):        # 停止：整批算中断
                        batch_results = [batch_results] * len(readonly_batch)
                    for (idx, _), result in zip(readonly_batch, batch_results):
                        results_ordered[idx] = result
                except Exception as e:
                    print(f"[AI Client] 批量执行失败，回退串行: {e}")
                    for idx, (tid, tname, targs, _tc) in readonly_batch:
                        results_ordered[idx] = _safe_exec(tid, tname, targs)
            else:
                # 单个只读工具或无 batch executor → 串行
                for idx, (tid, tname, targs, _tc) in readonly_batch:
                    results_ordered[idx] = _safe_exec(tid, tname, targs)

            # 写入工具始终串行（有副作用，顺序敏感）
            for idx, (tid, tname, targs, _tc) in mutating_calls:
                results_ordered[idx] = _safe_exec(tid, tname, targs)

            # 用户停止：已完成的工具照常给结果；执行中被打断 / 没来得及执行的按 Claude Code 的说法告诉模型
            if self._stop_event.is_set():
                for idx, (tid, tname, targs, _tc) in enumerate(parsed_calls):
                    r = results_ordered[idx]
                    if r is None or r.get('_not_run'):
                        content = self._TOOL_NOT_RUN + self._INTERRUPT_NOTE
                        r = {"success": False, "_not_run": True, "error": "已停止，未执行"}
                    elif r.get('_interrupted'):
                        content = self._TOOL_STOPPED_RUNNING + self._INTERRUPT_NOTE
                    else:
                        content = self._compress_tool_result(tname, r)
                    working_messages.append({'role': 'tool', 'tool_call_id': tid, 'content': content})
                    tool_calls_history.append({'tool_name': tname, 'arguments': targs, 'result': r})
                    if on_tool_result and not (r.get('_interrupted') or r.get('_not_run')):
                        on_tool_result(tname, targs, r)
                return self._stopped_result(
                    working_messages, initial_msg_count, full_content + round_content, round_content,
                    _history_compressed, tool_calls_history, call_records, iteration, total_usage,
                    tool_use=True)

            # ★ 早期终止：跳过冗余查询
            # 当已执行的工具结果已提供足够信息时，跳过剩余同类查询
            _early_skip_count = 0
            if len(parsed_calls) > 2:
                # 收集已有结果中的信息
                _check_errors_paths = set()
                _empty_network_paths = set()
                for idx, (_, tname, targs, _) in enumerate(parsed_calls):
                    if results_ordered[idx] is None:
                        continue
                    result = results_ordered[idx]
                    # check_errors 发现错误 → 同路径的 get_node_parameters 不再需要
                    # check_errors 发现错误 → 同路径的 get_node_parameters 不再需要。
                    # 必须匹配"错误数: N(非零)"：健康节点报告里就含"错误数: 0"，
                    # 旧的裸 '错误' substring 会把健康节点也当有错、误跳后续查询。
                    if tname == 'check_errors' and result.get('success'):
                        r_text = result.get('result', '')
                        _m = _re.search(r'错误数:\s*([1-9]\d*)', r_text)
                        if _m:
                            path = targs.get('node_path', '')
                            if path:
                                _check_errors_paths.add(path)
                    # get_network_structure 返回空 → 同路径的子查询不需要
                    if tname == 'get_network_structure' and result.get('success'):
                        r_text = result.get('result', '')
                        if '节点数量: 0' in r_text or 'Nodes: 0' in r_text or not r_text.strip():
                            path = targs.get('network_path', '') or targs.get('node_path', '')
                            if path:
                                _empty_network_paths.add(path)

                # 标记可跳过的工具（仅对尚未执行的 readonly 调用）
                for idx, (tid, tname, targs, _tc) in enumerate(parsed_calls):
                    if results_ordered[idx] is not None:
                        continue  # 已有结果
                    path = targs.get('node_path', '') or targs.get('network_path', '')
                    # 规则 1：check_errors 已发现错误 → 跳过同路径的 get_node_parameters
                    if tname == 'get_node_parameters' and path in _check_errors_paths:
                        results_ordered[idx] = {
                            "success": True,
                            "result": f"[已跳过] {path} 已有错误信息，请先修复错误。"
                        }
                        _early_skip_count += 1
                    # 规则 2：网络为空 → 跳过 list_children / get_node_parameters
                    elif tname in ('list_children', 'get_node_parameters') and path in _empty_network_paths:
                        results_ordered[idx] = {
                            "success": True,
                            "result": f"[已跳过] {path} 网络为空，无子节点。"
                        }
                        _early_skip_count += 1
                if _early_skip_count > 0:
                    print(f"[AI Client] ⏭️ 早期终止: 跳过 {_early_skip_count} 个冗余查询")

            # --- 缓存维护 ---
            # 只要本轮执行了任何会改变场景状态/参数/连接/布局/实例的工具，
            # 立即清除全部场景状态查询缓存（只保留静态文档/节点类型查询），避免脏读旧参数！
            _SCENE_MUTATING_TOOLS = frozenset({
                'create_node', 'create_nodes_batch', 'delete_node', 'connect_nodes',
                'create_wrangle_node', 'copy_node', 'set_display_flag', 'undo_redo',
                'set_node_parameter', 'batch_set_parameters', 'execute_python',
                'run_skill', 'layout_nodes', 'collapse_into_subnet',
                'save_hip', 'switch_houdini_instance', 'run_in_houdini_instance',
                'transfer_nodes_between_instances',
            })
            has_mutation = any(
                pc[1] in _SCENE_MUTATING_TOOLS
                for idx_m, pc in enumerate(parsed_calls)
                if not dedup_flags[idx_m]
            )
            if has_mutation:
                _scene_prefixes = tuple(f"{t}:" for t in _SCENE_DEDUP_TOOLS)
                keys_to_remove = [k for k in _turn_dedup_cache if k.startswith(_scene_prefixes)]
                for k in keys_to_remove:
                    del _turn_dedup_cache[k]

            # 将新执行的查询工具结果写入去重缓存（同批次有变更时不缓存场景查询，只缓存静态文档查询）
            for idx, (tid, tname, targs, _tc) in enumerate(parsed_calls):
                if not dedup_flags[idx] and results_ordered[idx]:
                    if tname in _STATIC_DEDUP_TOOLS or (tname in _SCENE_DEDUP_TOOLS and not has_mutation):
                        dedup_key = self._tool_signature(tname, targs)
                        _turn_dedup_cache[dedup_key] = results_ordered[idx]

            # --- 统一处理结果（保持原始顺序） ---
            should_break_tool_limit = False
            _round_images = []
            for i, (tool_id, tool_name, arguments, _tc) in enumerate(parsed_calls):
                result = results_ordered[i]

                # 防止死循环：检测重复工具调用
                total_tool_calls += 1
                call_signature = self._tool_signature(tool_name, arguments)

                if total_tool_calls > max_tool_calls:
                    print(f"[AI Client] ⚠️ 达到最大工具调用次数限制 ({max_tool_calls})")
                    should_break_tool_limit = True
                    break

                if call_signature == last_call_signature:
                    consecutive_same_calls += 1
                else:
                    consecutive_same_calls = 1
                    last_call_signature = call_signature

                tool_calls_history.append({
                    'tool_name': tool_name,
                    'arguments': arguments,
                    'result': result
                })

                # ★ 延迟工具按需加载（tool_search）：结果里带 _add_tools 时把 schema
                # 并入本轮后续请求的工具列表（追加在末尾，前缀不变，prompt cache 友好）
                _add = result.get('_add_tools') if isinstance(result, dict) else None
                if _add:
                    _have = {(t.get('function') or {}).get('name') for t in effective_tools}
                    for _t in _add:
                        _n = (_t.get('function') or {}).get('name') if isinstance(_t, dict) else None
                        if _n and _n not in _have:
                            effective_tools.append(_t)
                            _have.add(_n)

                if on_tool_result:
                    on_tool_result(tool_name, arguments, result)

                result_content = self._compress_tool_result(tool_name, result)

                if not self._is_tool_success(result):
                    failed_tool_signatures[call_signature] = failed_tool_signatures.get(call_signature, 0) + 1
                    fail_count = failed_tool_signatures[call_signature]
                    if blocked_flags[i]:
                        result_content = result.get("error", result_content)
                    else:
                        result_content = (
                            "%s\n\n[工具失败反馈]\n"
                            "- 这是第 %d 次使用相同工具和相同参数失败。\n"
                            "- 下一步必须修改参数/代码或换工具，不能原样重试。\n"
                            "- 如果错误信息不足，请先用只读查询工具获取更多上下文。"
                        ) % (result_content, fail_count)
                else:
                    failed_tool_signatures.pop(call_signature, None)

                # ★ 去重命中时追加提示，引导 AI 不要再重复调用
                if dedup_flags[i]:
                    result_content = f"[缓存] 本轮已用相同参数调用过此工具，以下是之前的结果（无需再次调用）:\n{result_content}"

                # ★ 防轮询风暴：连续多次用完全相同参数调用同一工具时，先强力劝阻，
                #   并把该签名"毒化"进重复失败表——下一次相同调用会被执行前的重复失败
                #   保护直接拦截（见上方 blocked_flags 分支），从而终止死循环。
                #   注意：必须放在上面的成功分支 failed_tool_signatures.pop 之后，否则毒化会被清掉。
                if not blocked_flags[i] and consecutive_same_calls >= self._CONSECUTIVE_SAME_CALL_LIMIT:
                    result_content = (
                        "[停止重复调用] 你已连续 %d 次用完全相同的参数调用 `%s`。"
                        "请勿再用相同参数调用它：若在等待后台任务，它完成后会自动把结果作为"
                        "新消息发给你，无需轮询；现在请直接结束本轮回复，或改用其他工具/参数。\n\n%s"
                    ) % (consecutive_same_calls, tool_name, result_content)
                    failed_tool_signatures[call_signature] = max(
                        failed_tool_signatures.get(call_signature, 0),
                        self._FAILED_TOOL_REPEAT_LIMIT,
                    )

                working_messages.append({
                    'role': 'tool',
                    'tool_call_id': tool_id,
                    'content': result_content
                })
                _needs_sanitize = True  # 新增 tool 消息，下轮需要清洗

                # ★ 视口截图注入：如果工具返回了 _viewport_image，
                # 追加一条包含图片的 user 消息，让模型可以视觉分析。
                # Meshy 生图工具走同一通道（_viewport_images 多图 / _viewport_image 单图），
                # 提示文本按 _image_note 自定义（生图场景是"挑最贴合的"而非"检查视口"）。
                _imgs = []
                if supports_vision:
                    _multi = result.get('_viewport_images')
                    if isinstance(_multi, list) and _multi:
                        _imgs = [(b, result.get('_image_media_type', 'image/png'))
                                 for b in _multi if isinstance(b, str)]
                    elif result.get('_viewport_image'):
                        _imgs = [(result['_viewport_image'],
                                  result.get('_image_media_type', 'image/jpeg'))]
                if _imgs:
                    _round_images.append((result.get('_image_note') or (
                        "[viewport snapshot attached — please analyze the current viewport state, "
                        "check for visual issues or confirm the result is correct]"), _imgs))

            # 工具返回的图片：整轮所有 tool 结果之后统一作为一条 user 消息附上。
            # 不能插在 tool 结果中间——多个并行工具时，转换成 Anthropic 格式后文字/图片会排到
            # tool_result 前面，API 直接 400（tool_use 后面必须紧跟全部 tool_result）。
            if _round_images:
                _use_anth = self._is_anthropic_protocol(provider, model)
                _parts = []
                for _note, _imgs in _round_images:
                    _parts.append({"type": "text", "text": _note})
                    for _b, _m in _imgs:
                        _parts.append(self._build_image_block(_b, _m, _use_anth))
                working_messages.append({'role': 'user', 'content': _parts})
                print(f"[AI Client] 图片注入 x{sum(len(i) for _, i in _round_images)} "
                      f"({'anthropic' if _use_anth else 'openai'} format)")

            if should_break_tool_limit:
                return {
                    'ok': True,
                    'content': full_content + f"\n\n已达到工具调用次数限制({max_tool_calls})，自动停止。",
                    'final_content': f"\n\n已达到工具调用次数限制({max_tool_calls})，自动停止。",
                    'new_messages': self._extract_new_messages(working_messages, initial_msg_count),
                    'compressed_history': (
                        self._extract_persisted_history(working_messages)
                        if _history_compressed else None
                    ),
                    'tool_calls_history': tool_calls_history,
                    'call_records': call_records,
                    'iterations': iteration,
                    'usage': total_usage
                }

            # 多轮思考引导：在最后一条工具结果后附加提示
            # 检测本轮是否有工具调用失败
            _round_failed = False
            for _ri, (_tid, _tn, _ta, _tc) in enumerate(parsed_calls):
                if not results_ordered[_ri].get('success'):
                    _round_failed = True
                    break

            # 注意：这些引导样板只供模型在 loop 内阅读，持久化时会被
            # _extract_new_messages 剥除，不会进入历史/训练数据。
            # 仅在非原生推理模型且明确使用 <think> 标签模式时才注入 _GUIDANCE_THINK，
            # 避免与 Claude / Codex / DeepSeek-V4 / Gemini-4 等原生推理渠道冲突。
            _use_native_thinking = self.uses_native_thinking(provider, model)
            if working_messages and working_messages[-1].get('role') == 'tool':
                if _round_failed:
                    working_messages[-1]['content'] += self._GUIDANCE_FAIL
                if enable_thinking and think_tags and not _use_native_thinking:
                    working_messages[-1]['content'] += self._GUIDANCE_THINK

            # 保存当前轮次的内容
            full_content += round_content

        # 如果循环结束但内容为空，且有工具调用历史，强制要求生成总结
        if not full_content.strip() and tool_calls_history:
            print("[AI Client] ⚠️ Stream模式：工具调用完成但无回复内容，强制要求生成总结")
            # 最后一次请求，强制要求总结
            working_messages.append({
                'role': 'user',
                'content': '请生成最终总结，说明已完成的操作和结果。'
            })

            # 再次请求生成总结
            summary_content = ""
            for chunk in self._chat_stream_stoppable(
                messages=working_messages,
                model=model,
                provider=provider,
                temperature=temperature,
                max_tokens=max_tokens or 500,  # 限制总结长度
                tools=None,  # 总结阶段不需要工具
                tool_choice=None
            ):
                if chunk.get('type') == 'content':
                    summary_content += chunk.get('content', '')
                elif chunk.get('type') == 'done':
                    break

            summary_content = self._sanitize_final_text(summary_content, tool_calls_history)
            if summary_content and on_content:
                on_content(summary_content)
            full_content = summary_content if summary_content else full_content

        print(f"[AI Client] Reached max iterations ({iteration})")
        total_usage['cache_hit_rate'] = self._compute_cache_hit_rate(total_usage)
        final_text = self._sanitize_final_text(full_content, tool_calls_history)
        return {
            'ok': True,
            'content': final_text if final_text.strip() else "(工具调用完成，但未生成回复)",
            'final_content': final_text,
            'new_messages': self._extract_new_messages(working_messages, initial_msg_count),
            'compressed_history': (
                self._extract_persisted_history(working_messages)
                if _history_compressed else None
            ),
            'tool_calls_history': tool_calls_history,
            'call_records': call_records,
            'iterations': iteration,
            'usage': total_usage
        }

    def _execute_web_search(self, arguments: dict) -> dict:
        """执行网络搜索（通用：天气/新闻/文档/任何话题）"""
        query = arguments.get('query', '')
        max_results = arguments.get('max_results', 5)

        if not query:
            return {"success": False, "error": "缺少搜索关键词"}

        result = self._web_searcher.search(query, max_results)

        if result.get('success'):
            items = result.get('results', [])
            if not items:
                return {"success": True, "result": f"搜索 '{query}' 未找到结果。可尝试换用不同关键词。"}

            # 格式化结果：标题 + URL + 摘要
            lines = [f"搜索 '{query}' 的结果（来源: {result.get('source', 'Unknown')}，共 {len(items)} 条）：\n"]
            for i, item in enumerate(items, 1):
                lines.append(f"{i}. {item.get('title', '无标题')}")
                lines.append(f"   URL: {item.get('url', '')}")
                snippet = item.get('snippet', '')
                if snippet:
                    lines.append(f"   摘要: {snippet[:300]}")
                lines.append("")

            lines.append("提示: 如需查看详细内容，请用 fetch_webpage(url=...) 获取网页正文。引用信息时务必在段落末标注 [来源: 标题](URL)。请勿用相同关键词重复搜索。")

            return {"success": True, "result": "\n".join(lines)}
        else:
            return {"success": False, "error": result.get('error', '搜索失败')}

    def _execute_fetch_webpage(self, arguments: dict) -> dict:
        """获取网页内容（分页返回，支持翻页）"""
        url = arguments.get('url', '')
        start_line = arguments.get('start_line', 1)

        if not url:
            return {"success": False, "error": "缺少 URL"}

        # 确保 start_line 合法
        try:
            start_line = max(1, int(start_line))
        except (TypeError, ValueError):
            start_line = 1

        result = self._web_searcher.fetch_page_content(url, max_lines=80, start_line=start_line)

        if result.get('success'):
            content = result.get('content', '')
            return {"success": True, "result": f"网页正文（{url}）：\n\n{content}"}
        else:
            return {"success": False, "error": result.get('error', '获取失败')}

    # 保持兼容性
    def agent_loop(self, *args, **kwargs):
        """兼容旧接口"""
        return self.agent_loop_stream(*args, **kwargs)

    # ============================================================
    # JSON 解析模式（用于不支持 Function Calling 的模型）
    # ============================================================

    def _supports_function_calling(self, provider: str, model: str) -> bool:
        """检查模型是否支持原生 Function Calling"""
        # Custom provider 根据用户配置决定
        if provider == 'custom':
            return self._CUSTOM_SUPPORTS_FC
        # 其他云端模型都支持
        return True

    def _get_json_mode_system_prompt(self, tools_list: Optional[List[dict]] = None) -> str:
        """获取 JSON 模式的系统提示（执行器模式）"""
        # 构建工具列表说明
        tool_descriptions = []
        for tool in (tools_list or _get_default_tools()):
            func = tool['function']
            params = func.get('parameters', {}).get('properties', {})
            required = func.get('parameters', {}).get('required', [])

            param_desc = []
            for pname, pinfo in params.items():
                req_mark = "(必填)" if pname in required else "(可选)"
                param_desc.append(f"    - {pname} {req_mark}: {pinfo.get('description', '')}")

            tool_descriptions.append(f"""
**{func['name']}** - {func['description']}
参数:
{chr(10).join(param_desc) if param_desc else '    无'}
""")

        return f"""你是Houdini执行器。只执行，不思考，不解释。

严格禁止（违反会浪费token）:
-禁止生成任何思考过程、推理步骤、分析过程
-禁止说明"为什么"、"让我先"、"我需要"
-禁止逐步说明、分步解释
-禁止输出任何非执行性内容

只允许:
-直接调用工具执行操作
-直接给出执行结果(1句以内)
-不输出任何思考内容

节点路径输出规范:
-回复中提及节点时必须写完整绝对路径(如/obj/geo1/box1),不能只写节点名(如box1)
-路径会自动变为可点击链接,用户可直接跳转到对应节点

工具调用参数规范（最高优先级）:
-调用前必须确认所有(必填)参数都已填写,缺少必填参数会导致调用失败
-node_path必须用完整绝对路径(如"/obj/geo1/box1"),不能只写节点名
-参数值类型必须正确:string/number/boolean/array,不要混用
-工具返回"缺少参数"错误时,直接修正参数重试,不要调用check_errors
-每次调用都要完整填写所有必填参数,不要假设系统记住上次参数

安全操作规则（必须遵守）:
-首次了解网络时调用get_network_structure,已查询过的网络不要重复调用(系统缓存同轮查询结果)
-设置参数前必须先用get_node_parameters查询正确的参数名和类型,不要猜测参数名
-execute_python中必须检查None:node=hou.node(path);if node:...
-创建节点后用返回的路径操作,不要猜测路径
-连接节点前确认两个节点都已存在

完成前必须检查（任务结束前强制执行）:
-调用verify_and_summarize自动检测(已内置网络检查,不需先调get_network_structure)
-如有问题修复后重新调用verify_and_summarize直到通过

## 工具调用格式

```json
{{"tool": "工具名称", "args": {{"参数名": "参数值"}}}}
```

规则:
1.每次只调用一个工具
2.工具调用在独立JSON代码块中
3.调用后等待结果再继续
4.不解释，直接执行
5.先查询确认再操作
6.调用前检查所有(必填)参数是否已填写,不要遗漏node_path等必填参数
7.node_path必须写完整绝对路径(如"/obj/geo1/box1"),不能只写节点名

## 可用工具

{chr(10).join(tool_descriptions)}

## 示例

创建节点（不解释，直接执行）:
```json
{{"tool": "create_node", "args": {{"node_type": "box"}}}}
```
"""

    def _parse_json_tool_calls(self, content: str) -> List[Dict]:
        """从文本内容中解析 JSON 格式的工具调用（改进版：支持多种格式）"""
        import re

        tool_calls = []

        # 1. 清理XML标签（如果AI错误输出了XML格式）
        content = re.sub(r'</?tool_call[^>]*>', '', content)
        content = re.sub(r'<arg_key>([^<]+)</arg_key>\s*<arg_value>([^<]+)</arg_value>', r'"\1": "\2"', content)

        # 2. 匹配 ```json ... ``` 代码块
        json_blocks = re.findall(r'```(?:json)?\s*\n?({[^`]+})\s*\n?```', content, re.DOTALL)

        # 3. 如果没有代码块，尝试直接匹配JSON对象
        if not json_blocks:
            # 尝试匹配独立的JSON对象（不在代码块中）
            json_pattern = r'\{\s*"(?:tool|name)"\s*:\s*"[^"]+"\s*,\s*"(?:args|arguments)"\s*:\s*\{[^}]+\}\s*\}'
            json_blocks = re.findall(json_pattern, content, re.DOTALL)

        for block in json_blocks:
            try:
                # 清理可能的格式问题
                block = block.strip()
                # 修复常见的JSON格式错误
                block = re.sub(r',\s*}', '}', block)  # 移除末尾多余逗号
                block = re.sub(r',\s*]', ']', block)  # 移除数组末尾多余逗号

                data = json.loads(block)
                if 'tool' in data:
                    tool_calls.append({
                        'name': data['tool'],
                        'arguments': data.get('args', data.get('arguments', {}))
                    })
                elif 'name' in data:
                    # 兼容 {"name": "xxx", "arguments": {...}} 格式
                    tool_calls.append({
                        'name': data['name'],
                        'arguments': data.get('arguments', data.get('args', {}))
                    })
            except (json.JSONDecodeError, KeyError) as e:
                # 记录解析失败但不中断
                print(f"[AI Client] JSON解析失败: {e}, 内容: {block[:100]}")
                continue

        return tool_calls

    def agent_loop_json_mode(self,
                              messages: List[Dict[str, Any]],
                              model: str = 'deepseek-v4-flash',
                              provider: str = 'deepseek',
                              max_iterations: int = 999,
                              temperature: float = 0.17,
                              max_tokens: Optional[int] = None,
                              enable_thinking: bool = True,
                              supports_vision: bool = True,
                              tools_override: Optional[List[dict]] = None,
                              on_content: Optional[Callable[[str], None]] = None,
                              on_thinking: Optional[Callable[[str], None]] = None,
                              on_tool_call: Optional[Callable[[str, dict], None]] = None,
                              on_tool_result: Optional[Callable[[str, dict, dict], None]] = None,
                              on_tool_args_delta: Optional[Callable[[str, str, str], None]] = None,
                              on_iteration_start: Optional[Callable[[int], None]] = None,
                              on_turn_end: Optional[Callable[[str], Optional[str]]] = None,
                              on_compaction: Optional[Callable[[dict], None]] = None,
                              on_notice: Optional[Callable[[str], None]] = None,
                              context_limit: int = 128000,
                              initial_actual_tokens: int = 0,
                              state_context: str = '',
                              think_tags: bool = True) -> Dict[str, Any]:
        """JSON 模式 Agent Loop（用于不支持 Function Calling 的模型）"""

        if not self._tool_executor:
            return {'ok': False, 'error': '未设置工具执行器', 'content': '', 'tool_calls_history': [], 'iterations': 0}

        # ★ 工具列表：支持外部覆盖（用于 Ask 模式等场景）
        # 注意：外部插件工具已在 ai_tab._run_agent 中合并到 tools_override，
        # 此处不再重复合并，避免工具重复。
        effective_tools = list(tools_override if tools_override is not None else _get_default_tools())

        # 添加 JSON 模式系统提示
        json_system_prompt = self._get_json_mode_system_prompt(effective_tools)
        working_messages = []

        # 处理消息，在第一个 system 消息后追加 JSON 模式说明
        system_found = False
        for msg in messages:
            if msg.get('role') == 'system' and not system_found:
                working_messages.append({
                    'role': 'system',
                    'content': msg.get('content', '') + '\n\n' + json_system_prompt
                })
                system_found = True
            else:
                working_messages.append(msg)

        if not system_found:
            working_messages.insert(0, {'role': 'system', 'content': json_system_prompt})

        # ── 预处理：非视觉模型剥离所有 image_url 内容 ──
        if not supports_vision:
            n_stripped = self._strip_image_content(working_messages, keep_recent_user=0)
            if n_stripped > 0:
                print(f"[AI Client] 非视觉模型 ({model})：已剥离 {n_stripped} 张图片")

        tool_calls_history = []
        call_records = []  # 每次 API 调用的详细记录（对齐 Cursor）
        full_content = ""
        iteration = 0
        self._json_thinking_buffer = ""  # 初始化思考缓冲区

        # 累积 usage 统计（用于 cache 命中率统计）
        total_usage = {
            'prompt_tokens': 0,
            'completion_tokens': 0,
            'reasoning_tokens': 0,
            'total_tokens': 0,
            'cache_hit_tokens': 0,
            'cache_write_tokens': 0,
            'cache_miss_tokens': 0,
        }
        _history_compressed = False
        _last_actual_tokens = max(0, int(initial_actual_tokens or 0))
        _compactions_this_turn = 0
        _compaction_disabled = False

        # 防止死循环：检测重复工具调用
        max_tool_calls = 999  # 不限制总调用次数（仅保留连续重复检测）
        total_tool_calls = 0
        consecutive_same_calls = 0
        last_call_signature = None
        failed_tool_signatures: Dict[str, int] = {}
        server_error_retries = 0    # 连续服务端错误重试计数
        max_server_retries = 3      # 最多重试 3 次服务端错误

        _json_trunc_recoveries = 0
        while iteration < max_iterations:
            if self._stop_event.is_set():
                return self._stopped_result(
                    working_messages, initial_msg_count, full_content, '', _history_compressed,
                    tool_calls_history, call_records, iteration, total_usage)

            iteration += 1
            _call_start = time.time()  # 记录本次 API 调用起始时间（对齐 Cursor 延迟统计）
            round_content = ""
            json_round_finish = None

            # ★ Steer（运行中插队）：与流式循环同语义——注入为 user 消息，不打断当前轮
            if on_steer is not None:
                try:
                    steer_text = on_steer() or ""
                except Exception:
                    steer_text = ""
                if steer_text.strip():
                    working_messages.append({
                        'role': 'user',
                        'content': self._STEER_PREFIX + steer_text.strip(),
                    })
                    _needs_sanitize = True

            # ★ Claude Agent SDK 风格自动压缩（JSON 模式同样适用，含防死循环保护）
            _compact_thresh = (
                self._compaction_threshold(context_limit)
                if hasattr(self, '_compaction_threshold') else int(context_limit * 0.85)
            ) if context_limit else 0
            est_tokens = self._estimate_messages_tokens(working_messages, effective_tools)
            cur_tokens = max(_last_actual_tokens, est_tokens)
            if _compact_thresh and cur_tokens >= _compact_thresh and not _compaction_disabled and _compactions_this_turn < 2:
                print(f"[AI Client] ⚠️ JSON模式上下文 ~{cur_tokens} tokens（阈值 {_compact_thresh}），触发自动压缩")
                _cmp_meta_j: Dict[str, Any] = {}
                compressed_wm = self._smart_compress_in_loop(
                    working_messages, tool_calls_history,
                    context_limit, supports_vision,
                    model=model, provider=provider,
                    current_tokens=cur_tokens,
                    state_context=state_context,
                    meta_out=_cmp_meta_j,
                )
                self._record_compaction_usage(total_usage, call_records, _cmp_meta_j, iteration)
                if compressed_wm is not working_messages:
                    working_messages = compressed_wm
                    _history_compressed = True
                    _last_actual_tokens = 0
                    _compactions_this_turn += 1
                    _b_tok = int(_cmp_meta_j.get('before_tokens') or cur_tokens)
                    _a_tok = int(_cmp_meta_j.get('after_tokens') or self._estimate_messages_tokens(working_messages, effective_tools))
                    if _b_tok > 0 and _a_tok >= int(_b_tok * 0.85):
                        _compaction_disabled = True
                    if on_compaction:
                        try:
                            on_compaction(_cmp_meta_j or {
                                'before_tokens': _b_tok, 'after_tokens': _a_tok,
                                'used_llm': False,
                            })
                        except Exception:
                            pass
                else:
                    _compaction_disabled = True

            # ★ 通知 UI 新一轮 API 请求即将开始（用于显示 "Generating..." 状态）
            if on_iteration_start:
                on_iteration_start(iteration)

            # 流式请求（不传 tools 参数）
            for chunk in self._chat_stream_stoppable(
                messages=working_messages,
                model=model,
                provider=provider,
                temperature=temperature,
                max_tokens=max_tokens,
                tools=None,  # JSON 模式不使用原生工具
                tool_choice=None
            ):
                chunk_type = chunk.get('type')
                if self._stop_event.is_set() or chunk_type == 'stopped':
                    return self._stopped_result(
                        working_messages, initial_msg_count, full_content + round_content, round_content,
                        _history_compressed, tool_calls_history, call_records, iteration, total_usage,
                        partial_text=round_content)

                if chunk_type == 'content':
                    content = chunk.get('content', '')
                    round_content += content
                    if on_content:
                        on_content(content)

                elif chunk_type == 'thinking':
                    thinking_text = chunk.get('content', '')
                    if on_thinking and thinking_text:
                        on_thinking(thinking_text)

                elif chunk_type == 'error':
                    err_msg = chunk.get('error', '')
                    _ec = self._classify_stream_error(err_msg, iteration)
                    is_context_exceeded = _ec['context_exceeded']
                    is_server_transient = _ec['server_transient'] or _ec['compress_fail']
                    is_image_schema_error = _ec['image_schema']

                    if is_context_exceeded or is_server_transient or is_image_schema_error:
                        server_error_retries += 1
                        if server_error_retries > max_server_retries:
                            return {
                                'ok': False, 'error': f"连续出错: {err_msg}",
                                'content': full_content, 'tool_calls_history': tool_calls_history,
                                'call_records': call_records,
                                'iterations': iteration, 'usage': total_usage
                            }

                        if is_image_schema_error:
                            self._notice(on_notice, "当前模型不支持图片输入，已移除图片后重试…")
                            supports_vision = False
                            self._strip_image_content(working_messages, keep_recent_user=0)
                        elif is_context_exceeded:
                            # 上下文超限：立即裁剪
                            self._notice(on_notice, "上下文超限，裁剪后重试（%d/%d）…" % (server_error_retries, max_server_retries))
                            working_messages = self._progressive_trim(
                                working_messages, tool_calls_history,
                                trim_level=server_error_retries,
                                supports_vision=supports_vision,
                                context_limit=context_limit,
                                model=model, provider=provider,
                            )
                            _history_compressed = True
                            _last_actual_tokens = 0
                        else:
                            # 临时服务器错误：等待，第2次开始才裁剪
                            wait_seconds = 5 * server_error_retries
                            self._notice(on_notice, "服务端暂时不可用，%d 秒后重试（%d/%d）…" % (wait_seconds, server_error_retries, max_server_retries))
                            time.sleep(wait_seconds)
                            if server_error_retries >= 2:
                                working_messages = self._progressive_trim(
                                    working_messages, tool_calls_history,
                                    trim_level=server_error_retries - 1,
                                    supports_vision=supports_vision,
                                    context_limit=context_limit,
                                    model=model, provider=provider,
                                )
                                _history_compressed = True
                                _last_actual_tokens = 0
                        break  # 退出 for，回到 while 重试
                    return {
                        'ok': False, 'error': err_msg,
                        'content': full_content, 'tool_calls_history': tool_calls_history,
                        'call_records': call_records,
                        'iterations': iteration, 'usage': total_usage
                    }

                elif chunk_type == 'done':
                    # 成功收到响应 → 重置服务端错误重试计数
                    server_error_retries = 0
                    json_round_finish = chunk.get('finish_reason')
                    _actual = self._record_api_call_usage(
                        total_usage, call_records, chunk.get('usage', {}),
                        model, iteration, _call_start, has_tool_calls=False,
                    )
                    if _actual:
                        _last_actual_tokens = _actual
                    break

            # 清理内容中的XML标签和格式问题（使用预编译正则）
            cleaned_content = round_content
            for _pat in self._RE_CLEAN_PATTERNS:
                cleaned_content = _pat.sub('', cleaned_content)
            # 清理其他可能的XML标签
            cleaned_content = re.sub(r'<[^>]+>', '', cleaned_content)  # 清理所有剩余的XML标签

            # 解析 JSON 工具调用
            tool_calls = self._parse_json_tool_calls(cleaned_content)

            # ★ 输出截断：不当作回合结束，注入续写提示（最多 3 次）
            from ..core import turn_guard as _tg
            if (not tool_calls and _tg.is_truncated(json_round_finish)
                    and _json_trunc_recoveries < _tg.MAX_TRUNCATION_RECOVERIES):
                _json_trunc_recoveries += 1
                if cleaned_content.strip():
                    working_messages.append({'role': 'assistant', 'content': cleaned_content})
                working_messages.append({'role': 'user', 'content': _tg.truncation_message(
                    '{"' in cleaned_content, cleaned_content, '', _json_trunc_recoveries)})
                json_round_finish = None
                continue

            # 如果没有工具调用，检查是否完成
            if not tool_calls:
                # 清理后的内容添加到full_content（只添加一次，避免重复）
                if cleaned_content.strip():
                    # 检查是否与已有内容重复（避免重复添加）
                    if cleaned_content.strip() not in full_content:
                        full_content += cleaned_content
                # 如果内容为空或只有空白，检查是否需要继续
                if not cleaned_content.strip() and tool_calls_history:
                    # 有工具调用历史但无内容，继续循环等待总结
                    continue

                # ★ 回合结束检查（JSON 模式）
                _resume_msg = None
                if on_turn_end:
                    try:
                        _resume_msg = on_turn_end(cleaned_content or '')
                    except Exception as _pe:
                        print(f"[AI Client] on_turn_end error (json mode): {_pe}")

                if _resume_msg:
                    print(f"[AI Client] ★ 回合结束检查要求继续 (JSON mode)")
                    working_messages.append({'role': 'assistant', 'content': cleaned_content or ''})
                    working_messages.append({'role': 'user', 'content': _resume_msg})
                    continue

                total_usage['cache_hit_rate'] = self._compute_cache_hit_rate(total_usage)
                return {
                    'ok': True,
                    'content': full_content,
                    'compressed_history': (
                        self._extract_persisted_history(working_messages)
                        if _history_compressed else None
                    ),
                    'tool_calls_history': tool_calls_history,
                    'call_records': call_records,
                    'iterations': iteration,
                    'usage': total_usage
                }

            # 添加助手消息（使用清理后的内容，但不要重复添加到full_content）
            json_assistant_msg = {'role': 'assistant', 'content': cleaned_content}
            # reasoning_content 仅在回传时对 DeepSeek / 原生 GLM 有效（Duojie 无需回传）
            if self.is_reasoning_model(model) and provider in ('deepseek', 'glm'):
                json_assistant_msg['reasoning_content'] = ''
            working_messages.append(json_assistant_msg)

            # 执行工具调用（web 工具并行，Houdini 工具串行）
            tool_results = []

            _ASYNC_TOOL_NAMES_JSON = frozenset({'web_search', 'fetch_webpage', 'execute_shell'})
            async_tc = [(i, tc) for i, tc in enumerate(tool_calls) if tc['name'] in _ASYNC_TOOL_NAMES_JSON]
            houdini_tc = [(i, tc) for i, tc in enumerate(tool_calls) if tc['name'] not in _ASYNC_TOOL_NAMES_JSON]

            # 结果槽位
            exec_results = [None] * len(tool_calls)
            blocked_flags = [False] * len(tool_calls)
            for i, tc in enumerate(tool_calls):
                sig = self._tool_signature(tc.get('name', ''), tc.get('arguments', {}))
                fail_count = failed_tool_signatures.get(sig, 0)
                if fail_count >= self._FAILED_TOOL_REPEAT_LIMIT:
                    exec_results[i] = self._repeat_failed_tool_result(
                        tc.get('name', ''), tc.get('arguments', {}), fail_count
                    )
                    blocked_flags[i] = True
                    print(f"[AI Client] 🛑 JSON模式重复失败保护: {tc.get('name', '')}")

            # 并行 async 工具（web + shell）
            if len(async_tc) > 1:
                import concurrent.futures
                def _exec_async_json(idx_tc):
                    idx, tc = idx_tc
                    if exec_results[idx] is not None:
                        return idx, exec_results[idx]
                    tname, targs = tc['name'], tc['arguments']
                    if tname == 'web_search':
                        return idx, self._execute_web_search(targs)
                    elif tname == 'fetch_webpage':
                        return idx, self._execute_fetch_webpage(targs)
                    else:  # execute_shell
                        return idx, self._stoppable(self._tool_executor, tname, **targs)
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(async_tc))) as pool:
                    for idx, res in pool.map(_exec_async_json, async_tc):
                        exec_results[idx] = res
            elif len(async_tc) == 1:
                idx, tc = async_tc[0]
                if exec_results[idx] is None:
                    tname, targs = tc['name'], tc['arguments']
                    if tname == 'web_search':
                        exec_results[idx] = self._execute_web_search(targs)
                    elif tname == 'fetch_webpage':
                        exec_results[idx] = self._execute_fetch_webpage(targs)
                    else:  # execute_shell
                        exec_results[idx] = self._stoppable(self._tool_executor, tname, **targs)

            # Houdini 工具（只读批量 / 写入串行）
            _BATCH_READONLY_JSON = frozenset({
                'get_network_structure', 'get_node_parameters', 'list_children',
                'read_selection', 'search_node_types', 'semantic_search_nodes',
                'find_nodes_by_param', 'get_node_inputs', 'check_errors',
                'search_local_doc', 'get_houdini_node_doc', 'list_skills',
                'get_node_positions', 'list_network_boxes',
                'perf_start_profile', 'perf_stop_and_report',
            })
            readonly_batch_j = [(i, tc) for i, tc in houdini_tc if tc['name'] in _BATCH_READONLY_JSON]
            mutating_calls_j = [(i, tc) for i, tc in houdini_tc if tc['name'] not in _BATCH_READONLY_JSON]

            if len(readonly_batch_j) > 1 and self._batch_tool_executor:
                pending_readonly = [(i, tc) for i, tc in readonly_batch_j if exec_results[i] is None]
                batch_input = [(tc['name'], tc['arguments']) for _, tc in pending_readonly]
                try:
                    batch_results = self._batch_tool_executor(batch_input)
                    for (idx, _), result in zip(pending_readonly, batch_results):
                        exec_results[idx] = result
                except Exception as e:
                    print(f"[AI Client] JSON模式批量执行失败，回退串行: {e}")
                    for idx, tc in pending_readonly:
                        tname, targs = tc['name'], tc['arguments']
                        try:
                            exec_results[idx] = self._stoppable(self._tool_executor, tname, **targs)
                        except Exception as ex:
                            exec_results[idx] = {"success": False, "error": str(ex)}
            else:
                for idx, tc in readonly_batch_j:
                    if exec_results[idx] is not None:
                        continue
                    tname, targs = tc['name'], tc['arguments']
                    if not self._tool_executor:
                        exec_results[idx] = {"success": False, "error": f"工具执行器未设置: {tname}"}
                    else:
                        try:
                            exec_results[idx] = self._stoppable(self._tool_executor, tname, **targs)
                        except Exception as e:
                            exec_results[idx] = {"success": False, "error": str(e)}

            for idx, tc in mutating_calls_j:
                if exec_results[idx] is not None:
                    continue
                tname, targs = tc['name'], tc['arguments']
                if not self._tool_executor:
                    exec_results[idx] = {"success": False, "error": f"工具执行器未设置: {tname}"}
                else:
                    try:
                        exec_results[idx] = self._stoppable(self._tool_executor, tname, **targs)
                    except Exception as e:
                        import traceback
                        exec_results[idx] = {"success": False, "error": f"工具执行异常: {str(e)}\n{traceback.format_exc()[:200]}"}

            # 统一处理结果
            should_break_limit = False
            for i, tc in enumerate(tool_calls):
                tool_name = tc['name']
                arguments = tc['arguments']
                result = exec_results[i]

                total_tool_calls += 1
                call_signature = self._tool_signature(tool_name, arguments)

                if total_tool_calls > max_tool_calls:
                    print(f"[AI Client] ⚠️ JSON模式：达到最大工具调用次数限制 ({max_tool_calls})")
                    should_break_limit = True
                    break

                if call_signature == last_call_signature:
                    consecutive_same_calls += 1
                else:
                    consecutive_same_calls = 1
                    last_call_signature = call_signature

                if on_tool_call:
                    on_tool_call(tool_name, arguments)

                tool_calls_history.append({
                    'tool_name': tool_name,
                    'arguments': arguments,
                    'result': result
                })

                if not self._is_tool_success(result):
                    failed_tool_signatures[call_signature] = failed_tool_signatures.get(call_signature, 0) + 1
                    error_detail = result.get('error', '未知错误')
                    print(f"[AI Client] ⚠️ 工具执行失败: {tool_name}")
                    print(f"[AI Client]   错误详情: {error_detail[:200]}")
                else:
                    failed_tool_signatures.pop(call_signature, None)

                if on_tool_result:
                    on_tool_result(tool_name, arguments, result)

                compressed = self._compress_tool_result(tool_name, result)
                if result.get('success'):
                    tool_results.append(f"{tool_name}:{compressed}")
                else:
                    fail_count = failed_tool_signatures.get(call_signature, 1)
                    if blocked_flags[i]:
                        tool_results.append(f"{tool_name}:错误:{compressed}")
                    else:
                        tool_results.append(
                            f"{tool_name}:错误:{compressed}\n"
                            f"[工具失败反馈] 相同工具和参数已失败 {fail_count} 次；下一步必须修改参数/代码或换工具，不能原样重试。"
                        )

            if should_break_limit:
                return {
                    'ok': True,
                    'content': full_content + f"\n\n已达到工具调用次数限制({max_tool_calls})，自动停止。",
                    'tool_calls_history': tool_calls_history,
                    'iterations': iteration
                }

            # 极简格式：工具结果，继续或总结
            # 收集失败的工具详情（明确指出哪个工具、什么错误）
            failed_tool_details = []
            for r in tool_results:
                if ':错误:' in r:
                    failed_tool_details.append(r)
            has_failed_tools = len(failed_tool_details) > 0
            # 检查是否有未完成的todo（通过检查工具调用历史）
            has_pending_todos = False
            for tc in tool_calls_history:
                if tc.get('tool_name') == 'add_todo':
                    # 如果有add_todo但没有对应的update_todo done，说明还有未完成的任务
                    has_pending_todos = True
                    break

            # 构造提示（带多轮思考引导）
            think_hint = '先在<think>标签内分析执行结果和当前进度，再决定下一步。' if enable_thinking else ''

            todo_hint = '已完成的步骤请立即用 update_todo 标记为 done。'
            if has_failed_tools:
                # 明确列出失败的工具及错误原因，避免AI误解为需要调用check_errors
                fail_summary = '; '.join(failed_tool_details)
                prompt = ('|'.join(tool_results)
                          + f'|⚠️ 以下工具调用返回了错误（这是工具调用层面的参数/执行错误，不是Houdini节点错误，'
                          + f'无需调用check_errors，请直接根据错误原因修正参数后重试）: {fail_summary}'
                          + f'|{think_hint}{todo_hint}请根据上述错误原因修正后继续完成任务。不要因为失败就提前结束。')
            elif has_pending_todos and iteration < max_iterations - 2:
                prompt = '|'.join(tool_results) + f'|检测到还有未完成的任务，{think_hint}{todo_hint}请继续执行。'
            elif iteration >= max_iterations - 1:
                prompt = '|'.join(tool_results) + f'|{todo_hint}请生成最终总结，说明已完成的操作'
            else:
                prompt = '|'.join(tool_results) + f'|{think_hint}{todo_hint}继续或总结'

            # 使用 system 角色传递工具结果，避免与用户消息混淆
            # 注意：部分模型不支持多个 system 消息，此处使用明确的 [TOOL_RESULT] 标记
            # ★ 检查是否有视口截图需要注入
            _viewport_imgs = []
            if supports_vision:
                for _idx, tc in enumerate(tool_calls):
                    _r = exec_results[_idx] if _idx < len(exec_results) else None
                    if isinstance(_r, dict) and _r.get('_viewport_image'):
                        _viewport_imgs.append((_r['_viewport_image'], _r.get('_image_media_type', 'image/jpeg')))

            if _viewport_imgs:
                # 多模态消息：文本 + 图片
                _use_anth = self._is_anthropic_protocol(provider, model)
                _content_parts = [{"type": "text", "text": f"[TOOL_RESULT]\n{prompt}\n[viewport snapshot attached — please analyze the current viewport state]"}]
                for _vimg_b64, _vimg_mt in _viewport_imgs:
                    _content_parts.append(self._build_image_block(_vimg_b64, _vimg_mt, _use_anth))
                    print(f"[AI Client] 📸 视口截图已注入消息 (JSON mode, {len(_vimg_b64)//1024}KB, {'anthropic' if _use_anth else 'openai'} format)")
                working_messages.append({'role': 'user', 'content': _content_parts})
            else:
                working_messages.append({
                    'role': 'user',
                    'content': f'[TOOL_RESULT]\n{prompt}'
                })

            # 保存当前轮次的内容（使用预编译正则清理XML标签）
            cleaned_round = round_content
            for _pat in self._RE_CLEAN_PATTERNS:
                cleaned_round = _pat.sub('', cleaned_round)
            cleaned_round = re.sub(r'<[^>]+>', '', cleaned_round)  # 清理所有剩余的XML标签
            # 只添加非空且不重复的内容
            if cleaned_round.strip():
                # 检查是否与已有内容重复（简单去重：如果内容完全相同，跳过）
                if cleaned_round.strip() not in full_content:
                    full_content += cleaned_round
                else:
                    # 如果内容重复，只添加一次（避免多次重复）
                    pass

        # 如果循环结束但内容为空，且有工具调用历史，强制要求生成总结
        if not full_content.strip() and tool_calls_history:
            print("[AI Client] ⚠️ JSON模式：工具调用完成但无回复内容，强制要求生成总结")
            # 最后一次请求，强制要求总结
            working_messages.append({
                'role': 'user',
                'content': '请生成最终总结，说明已完成的操作和结果。'
            })

            # 再次请求生成总结
            summary_content = ""
            for chunk in self._chat_stream_stoppable(
                messages=working_messages,
                model=model,
                provider=provider,
                temperature=temperature,
                max_tokens=max_tokens or 500,  # 限制总结长度
                tools=None,
                tool_choice=None
            ):
                if chunk.get('type') == 'content':
                    summary_content += chunk.get('content', '')
                elif chunk.get('type') == 'done':
                    break

            summary_content = self._sanitize_final_text(summary_content, tool_calls_history)
            if summary_content and on_content:
                on_content(summary_content)
            full_content = summary_content if summary_content else full_content

        total_usage['cache_hit_rate'] = self._compute_cache_hit_rate(total_usage)

        _result = {
            'ok': True,
            'content': self._sanitize_final_text(full_content, tool_calls_history) if full_content.strip() else "(工具调用完成，但未生成回复)",
            'compressed_history': (
                self._extract_persisted_history(working_messages)
                if _history_compressed else None
            ),
            'tool_calls_history': tool_calls_history,
            'call_records': call_records,
            'iterations': iteration,
            'usage': total_usage
        }

        # ★ Hook: on_after_response — 通知插件 Agent Loop 结束
        try:
            from .hooks import get_hook_manager as _ghm
            _ghm().fire('on_after_response',
                       result=_result, model=model, provider=provider)
        except Exception:
            pass

        return _result

    def agent_loop_auto(self,
                        messages: List[Dict[str, Any]],
                        model: str = 'gpt-5.2',
                        provider: str = 'openai',
                        **kwargs) -> Dict[str, Any]:
        """自动选择合适的 Agent Loop 模式"""
        if self._supports_function_calling(provider, model):
            return self.agent_loop_stream(messages=messages, model=model, provider=provider, **kwargs)
        else:
            return self.agent_loop_json_mode(messages=messages, model=model, provider=provider, **kwargs)
