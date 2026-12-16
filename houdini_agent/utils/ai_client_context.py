# -*- coding: utf-8 -*-
"""Claude Agent SDK / Codex 风格的上下文压缩管理。

核心原则（对齐 Anthropic Claude Agent SDK compaction_control）：
1. 平时完全不动历史前缀（零 [Stale] 改写、零按工具正则微裁剪），保证 100% Prompt Cache 命中率；
2. 仅当真实/估算上下文逼近窗口阈值（默认 85%，大窗口额外预留 16k 缓冲）或用户手动触发时，
   执行一次性 LLM 结构化交接摘要（保留头部 system prompt + 最近少量原文尾部，替代更早历史）；
3. 仅在 LLM 摘要不可用（离线/失败）或 API 仍报 413/超限时，按完整轮次/原子工具步干净丢弃最老历史；
4. 绝不在对话中间或末尾插入 role='system'，且双向清洗确保 assistant.tool_calls 与 role='tool' 严格配对。
"""

import copy
import json
import re

from houdini_agent.utils import agent_events
from typing import Any, Dict, Optional, Tuple



# ── 自动压缩时机（设置 → 常规 → 自动压缩上下文）：0 = 自动，否则上下文用到这个百分比就压缩 ──
COMPACT_AT_RANGE = (20, 85)
_compact_at_pct = 0


def compact_at() -> int:
    return _compact_at_pct


def set_compact_at(pct) -> int:
    """设定自动压缩时机；超出 COMPACT_AT_RANGE 的值夹到范围内，0 / 空 = 自动。返回生效的值。"""
    global _compact_at_pct
    try:
        pct = int(pct or 0)
    except (TypeError, ValueError):
        pct = 0
    lo, hi = COMPACT_AT_RANGE
    _compact_at_pct = 0 if pct <= 0 else max(lo, min(hi, pct))
    return _compact_at_pct

class AIClientContextMixin:
    """Context window management: Claude Agent SDK-style compaction & overflow recovery."""

    # 已自带分页的工具，入口处不再二次截断
    _SELF_PAGED_TOOLS = frozenset({
        'get_houdini_node_doc', 'get_network_structure', 'get_node_parameters',
        'list_children', 'execute_python', 'execute_shell',
    })
    # 模型要整篇读的文档类结果上限 20000 字符；其余工具 8000，超出部分写文件、按需 read_file / grep_files
    _DOC_TOOLS = frozenset({'run_skill', 'read_file', 'get_scene_panel', 'ue_api_describe', 'api_describe'})

    # ------------------------------------------------------------------
    # 工具输出入口防爆上限（现代大上下文窗口不再微裁剪，只防极端大输出）
    # ------------------------------------------------------------------

    @staticmethod
    def _cap_text(text: str, max_chars: int = 20000) -> str:
        """超长工具输出在产生时就截成头 + 尾（之后不再改动，保证前缀缓存稳定）；
        完整输出写到本地文件，模型需要时用 read_file 分段读取。"""
        if not text or len(text) <= max_chars:
            return text
        head = int(max_chars * 0.75)
        tail = max_chars - head
        omitted = len(text) - max_chars
        where = ""
        try:
            import hashlib
            import time as _t
            from houdini_agent.utils.app_dirs import data_path
            base = data_path("tool_outputs")
            base.mkdir(parents=True, exist_ok=True)
            fp = base / ("%s_%s.txt" % (_t.strftime("%Y%m%d_%H%M%S"),
                                        hashlib.md5(text.encode("utf-8", "replace")).hexdigest()[:8]))
            fp.write_text(text, encoding="utf-8")
            where = f"；完整输出 {len(text)} 字符已保存到 {fp}，需要时用 read_file 分段读取"
        except Exception:
            pass
        return f"{text[:head]}\n\n...[省略中间 {omitted} 字符{where}]...\n\n{text[-tail:]}"

    def _compress_tool_result(self, tool_name: str, result: dict) -> str:
        """工具返回结果入口防爆处理：保留完整语义，只限制极端大块输出。"""
        cook_note = result.get('_cook_note') if isinstance(result, dict) else None

        if result.get('success'):
            text = str(result.get('result', '') or '')
            cap = 20000 if tool_name in self._DOC_TOOLS else 8000
            content = text if tool_name in self._SELF_PAGED_TOOLS else self._cap_text(text, max_chars=cap)
            shown = 'result'
        else:
            text = str(result.get('error', '未知错误') or '未知错误')
            cap = 8000
            content = self._cap_text(text, max_chars=4000)
            shown = 'error'
        extra = self._extra_fields_json(result, text, shown)
        if extra:
            extra = self._cap_text(extra, max_chars=max(cap - len(content), 2000))
            content = f"{content}\n{extra}" if content else extra
        if cook_note and shown == 'result':
            content = f"{content}\n{cook_note}"
        return content

    # 不给模型的字段：传输层标记，以及 data（给界面用的结构化副本，正文已经写成文字）
    _RESULT_PLUMBING = frozenset({'success', 'id', 'busy', 'data'})
    _BLOB_RE = re.compile(r'(?:data:[\w.+/-]*;base64,.*|[A-Za-z0-9+/_-]{512,}={0,2})', re.DOTALL)

    @classmethod
    def _model_value(cls, value):
        """去掉私有键（_ 开头）、空值和 base64 / 二进制内容；没有可给模型看的内容时返回 None。"""
        if isinstance(value, dict):
            kept = {str(k): cls._model_value(v) for k, v in value.items() if not str(k).startswith('_')}
            return {k: v for k, v in kept.items() if v is not None} or None
        if isinstance(value, (list, tuple, set, frozenset)):
            return [v for v in map(cls._model_value, value) if v is not None] or None
        if isinstance(value, (bytes, bytearray, memoryview)):
            return f"<二进制数据 {len(value)} 字节，已省略>"
        if isinstance(value, str):
            if not value.strip():
                return None
            if cls._BLOB_RE.fullmatch(value.strip()):
                return f"<base64 数据 {len(value)} 字符，已省略>"
        return value

    @classmethod
    def _said_in(cls, value, text: str) -> bool:
        """这个值的内容是否已经原样出现在正文里（数字、布尔和很短的字符串无法判断，按没出现算）。"""
        if isinstance(value, dict):
            return all(cls._said_in(v, text) for v in value.values())
        if isinstance(value, list):
            return all(cls._said_in(v, text) for v in value)
        return isinstance(value, str) and len(value.strip()) >= 4 and value.strip() in text

    @classmethod
    def _extra_fields_json(cls, result: dict, text: str, shown: str) -> str:
        """正文之外的返回字段（Unity 的平铺结果、Blender 的 property_errors、失败时的 result / output…）
        排成一行紧凑 JSON；没有就返回空串。"""
        extra = {}
        for key, raw in result.items():
            if key == shown or key in cls._RESULT_PLUMBING or str(key).startswith('_'):
                continue
            if key in ('result', 'error') and isinstance(raw, str) and raw.strip() in text:
                continue            # execute_python 失败时的部分输出已经拼在 error 里
            value = cls._model_value(raw)
            if value is not None and not cls._said_in(value, text):
                extra[str(key)] = value
        return json.dumps(extra, ensure_ascii=False, separators=(',', ':'), default=str) if extra else ''

    # ------------------------------------------------------------------
    # 消息清洗：确保 tool_calls / tool 配对合法
    # ------------------------------------------------------------------

    @staticmethod
    def _ensure_tool_call_ids(tool_calls: list) -> list:
        """确保每个 tool_call 都有有效的 id / type / function 字段。"""
        import uuid
        for tc in tool_calls:
            if not tc.get('id'):
                tc['id'] = f"call_{uuid.uuid4().hex[:24]}"
            if not tc.get('type'):
                tc['type'] = 'function'
            fn = tc.get('function', {})
            if not fn.get('name'):
                fn['name'] = 'unknown'
            if not str(fn.get('arguments', '')).strip():
                fn['arguments'] = '{}'
            tc['function'] = fn
        return tool_calls

    @staticmethod
    def _group_tool_results(messages: list) -> list:
        """assistant(tool_calls) 之后到下一条 assistant 之前：先放全部 tool 结果，其它消息按原顺序排在后面。"""
        out = []
        i, n = 0, len(messages)
        while i < n:
            msg = messages[i]
            out.append(msg)
            i += 1
            if not (msg.get('role') == 'assistant' and msg.get('tool_calls')):
                continue
            tools, others = [], []
            while i < n and messages[i].get('role') != 'assistant':
                (tools if messages[i].get('role') == 'tool' else others).append(messages[i])
                i += 1
            out.extend(tools)
            out.extend(others)
        return out

    def _sanitize_working_messages(self, messages: list) -> list:
        """发送前按 API 的硬规则清洗工具调用配对（Anthropic：tool_use 之后必须紧跟它的全部 tool_result）。

        1. 补齐缺失的 tool_call id
        2. assistant(tool_calls) 之后、下一条 assistant 之前：tool 结果排在最前，夹在中间的其它消息挪到后面
        3. 只认紧跟在调用之后的结果：没有紧跟结果的 tool_call 去掉；不属于紧邻那次调用的 tool 消息、
           重复的结果、孤儿 tool 消息一律去掉
        """
        original = messages
        messages = self._group_tool_results(messages)
        sanitized = []
        dropped_calls, dropped_results = [], 0
        i, n = 0, len(messages)
        while i < n:
            msg = messages[i]
            role = msg.get('role')
            if role == 'tool':
                dropped_results += 1    # 前面不是它的那次调用：孤儿
                i += 1
                continue
            if not (role == 'assistant' and msg.get('tool_calls')):
                sanitized.append(msg)
                i += 1
                continue
            self._ensure_tool_call_ids(msg['tool_calls'])
            j = i + 1
            results = {}
            while j < n and messages[j].get('role') == 'tool':
                tid = messages[j].get('tool_call_id', '')
                if tid and tid not in results:
                    results[tid] = messages[j]
                j += 1
            kept_tcs = [tc for tc in msg['tool_calls'] if tc.get('id') in results]
            dropped_results += (j - i - 1) - len(kept_tcs)
            if len(kept_tcs) < len(msg['tool_calls']):
                dropped_calls.append({'index': i, 'ids': [tc.get('id') for tc in msg['tool_calls']
                                                         if tc.get('id') not in results],
                                      'next_role': messages[i + 1].get('role') if i + 1 < n else None})
            if len(kept_tcs) == len(msg['tool_calls']):
                sanitized.append(msg)
            else:
                cleaned = dict(msg)
                if kept_tcs:
                    cleaned['tool_calls'] = kept_tcs
                else:
                    cleaned.pop('tool_calls', None)
                    if not cleaned.get('content'):
                        cleaned['content'] = '[已省略未完成的工具调用]'
                sanitized.append(cleaned)
            sanitized.extend(results[tc['id']] for tc in kept_tcs)
            i = j
        if dropped_calls or dropped_results:
            # 正常流程不该出现：留下现场，便于查是哪条路径把工具调用和结果拆开的
            dump = agent_events.dump_request(original, kind="sanitize_dropped")
            agent_events.log_event("sanitize_dropped", dropped_calls=dropped_calls[:10],
                                   dropped_results=dropped_results, messages=len(original), dump=dump)
        return sanitized

    # ------------------------------------------------------------------
    # 图片剥离（用于非视觉模型或 413 溢出恢复）
    # ------------------------------------------------------------------

    @staticmethod
    def _strip_image_content(messages: list, keep_recent_user: int = 0) -> int:
        """就地剥离消息中的 base64 图片块，保留文字部分。"""
        stripped = 0
        protected_indices: set = set()
        if keep_recent_user > 0:
            count = 0
            for i in range(len(messages) - 1, -1, -1):
                if messages[i].get('role') == 'user':
                    protected_indices.add(i)
                    count += 1
                    if count >= keep_recent_user:
                        break

        for idx, msg in enumerate(messages):
            content = msg.get('content')
            if not isinstance(content, list) or idx in protected_indices:
                continue

            text_parts = []
            has_image = False
            for part in content:
                if isinstance(part, dict):
                    if part.get('type') == 'text':
                        text_parts.append(part.get('text', ''))
                    elif part.get('type') in ('image_url', 'image'):
                        has_image = True
                        stripped += 1
                elif isinstance(part, str):
                    text_parts.append(part)

            if has_image:
                combined = '\n'.join(t for t in text_parts if t)
                combined = (combined + '\n[图片已移除以节省上下文空间]') if combined else '[图片已移除]'
                msg['content'] = combined

        return stripped

    # 旧截图分批淡出：每次请求都会把历史里的全部图片重新上传（真实会话 29 张 = 19.5 MB / 次）。
    # 超过 IMAGE_AGE_TRIGGER 张时，只留最新 IMAGE_KEEP 张，其余换成文字占位。分批做，缓存每批只断一次。
    IMAGE_KEEP = 4
    IMAGE_AGE_TRIGGER = 8
    _IMAGE_AGED_NOTE = "[较早的图片已省略，不再随请求发送]"

    @staticmethod
    def _image_parts(msg: dict) -> int:
        c = msg.get('content')
        if not isinstance(c, list):
            return 0
        return sum(1 for p in c if isinstance(p, dict) and p.get('type') in ('image_url', 'image'))

    def _age_out_images(self, messages: list) -> int:
        """图片总数超过阈值时，把最新 IMAGE_KEEP 张以外的图片换成占位（按整条消息处理，就地替换列表项）。
        返回去掉的图片张数。"""
        counts = [self._image_parts(m) for m in messages]
        if sum(counts) <= self.IMAGE_AGE_TRIGGER:
            return 0
        kept = removed = 0
        for i in range(len(messages) - 1, -1, -1):
            n = counts[i]
            if not n:
                continue
            if kept == 0 or kept + n <= self.IMAGE_KEEP:     # 最新一条带图消息总是整条保留
                kept += n
                continue
            texts = [p.get('text', '') for p in messages[i]['content']
                     if isinstance(p, dict) and p.get('type') == 'text' and p.get('text')]
            messages[i] = dict(messages[i], content='\n'.join(texts + [self._IMAGE_AGED_NOTE]))
            removed += n
            kept = max(kept, self.IMAGE_KEEP)   # 更早的一律淡出
        if removed:
            agent_events.log_event("images_aged_out", removed=removed, kept=kept)
        return removed

    # ------------------------------------------------------------------
    # Token 估算（UTF-8 CJK/ASCII 快速估算）
    # ------------------------------------------------------------------

    @staticmethod
    def _estimate_text_tokens(text: Any) -> int:
        """快速区分 ASCII 与中文/非 ASCII 字符估算 token 数。"""
        if not text:
            return 0
        if not isinstance(text, str):
            text = str(text)
        n_chars = len(text)
        if n_chars == 0:
            return 0
        n_bytes = len(text.encode('utf-8'))
        if n_bytes == n_chars:
            return max(1, int(n_chars / 3.8))
        non_ascii = min(n_chars, (n_bytes - n_chars) // 2)
        ascii_n = n_chars - non_ascii
        return max(1, int(ascii_n / 3.8 + non_ascii * 0.75))

    @classmethod
    def _estimate_messages_tokens(cls, messages: list, tools: Optional[list] = None) -> int:
        """快速估算消息列表 + 工具定义的 token 数。
        tools 部分一轮对话内不变（schema 很大，json.dumps 占大头），按对象 id 缓存。"""
        tools_key = id(tools) if tools else None
        if tools_key is not None:
            cached = cls._tools_tok_cache.get(tools_key)
            if cached is not None:
                tools_total = cached
            else:
                tools_total = cls._compute_tools_tokens(tools)
                if len(cls._tools_tok_cache) > 8:
                    cls._tools_tok_cache.clear()
                cls._tools_tok_cache[tools_key] = tools_total
        else:
            tools_total = 0

        total = tools_total
        for msg in messages:
            content = msg.get('content') or ''
            if isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get('type') == 'text':
                        total += cls._estimate_text_tokens(part.get('text', ''))
                    elif isinstance(part, dict) and part.get('type') in ('image_url', 'image'):
                        total += 765
                    elif isinstance(part, str):
                        total += cls._estimate_text_tokens(part)
            else:
                total += cls._estimate_text_tokens(content)

            tcs = msg.get('tool_calls')
            if tcs:
                for tc in tcs:
                    fn = tc.get('function', {})
                    total += cls._estimate_text_tokens(fn.get('name', ''))
                    total += cls._estimate_text_tokens(fn.get('arguments', ''))
                    total += 8
            total += 4

        return total

    _tools_tok_cache: dict = {}

    @classmethod
    def _compute_tools_tokens(cls, tools: list) -> int:
        total = 0
        for t in tools:
            fn = t.get("function", {})
            total += cls._estimate_text_tokens(fn.get("name", ""))
            total += cls._estimate_text_tokens(fn.get("description", ""))
            params = fn.get("parameters", {})
            if params:
                try:
                    total += cls._estimate_text_tokens(json.dumps(params, ensure_ascii=False))
                except Exception:
                    total += cls._estimate_text_tokens(str(params))
            total += 24
        return total

    @staticmethod
    def _compaction_threshold(context_limit: int) -> int:
        """自动压缩的触发点。默认：上下文上限减去输出预留（最多 85%，大窗口留 16k 给输出）。
        用户在设置里定了比例（COMPACT_AT_RANGE 内的百分比）时按它算，但不超过默认触发点（再晚就放不下输出了）。"""
        limit = max(1, int(context_limit or 128000))
        ratio_cap = int(limit * 0.85)
        auto = min(ratio_cap, max(int(limit * 0.5), limit - 16000)) if limit >= 32000 else ratio_cap
        pct = compact_at()
        return min(auto, int(limit * pct / 100)) if pct else auto

    # ------------------------------------------------------------------
    # 上下文压缩（对齐 Claude Code 的 compact）
    #   - 摘要看到的是完整对话：把原请求原样发过去、末尾加一条总结指令（前缀命中提示缓存）
    #   - 压缩后 = 摘要 + 最近若干原子步原文（预算 COMPACT_TAIL_RATIO），当前这一轮同样被压缩
    #   - 自动压缩、超限恢复、手动 /compact 走同一个 _compact_messages
    # ------------------------------------------------------------------

    COMPACT_TAIL_RATIO = 0.15       # 压缩后原样保留的最近内容，占上下文上限的比例
    COMPACT_SUMMARY_TOKENS = 20000  # 摘要输出上限（与 Claude Code 一致；8000 时长会话摘要会被截断）
    _CLEARED_TOOL_OUTPUT = "[旧的工具输出已清除，以便生成压缩摘要]"
    _SUMMARY_HEADER = (
        "[Compacted Context Summary]\n"
        "本段对话较长，此前的内容已压缩为下面的摘要；摘要之后是最近的原始消息。"
        "接着当前任务继续，不要提及压缩。\n\n"
    )

    COMPACT_INSTRUCTION = """[系统指令：上下文压缩] 上面的对话太长，接下来要压缩。不要调用任何工具，只输出一份详细摘要，它会替换掉之前的全部历史（最近几步会在摘要之后原样保留）。摘要要让你在不看原历史的情况下无缝接着干活。用对话所用的语言，按下面的小节写：

1. 主要请求与意图：用户明确提出的全部要求，写详细。
2. 用户消息：逐条列出用户发过的所有消息原文（不含工具结果、系统提示、记忆片段）。
3. 关键技术点：用到的 Houdini 概念、节点类型、上下文（SOP/DOP/LOP…）、约束与已验证的事实。
4. 场景与文件：创建 / 修改过的节点完整路径、改过的参数名与取值、写过的 VEX / Python 要点、读写过的文件路径，以及各自为什么这么做。
5. 错误与修复：遇到的错误、怎么修的；用户纠正过你的地方。
6. 已完成的工作与发现。
7. 待办：用户要求了但还没做完的事。
8. 当前工作：压缩前最后在做什么，精确到节点 / 文件 / 参数。
9. 下一步：紧接当前工作、并且符合用户最近一次要求的下一步；引用用户最近的指令原文，确认没有偏离。

只输出摘要正文，不要寒暄，不要提到“压缩”或本指令。"""

    @staticmethod
    def _split_leading_system(messages: list) -> Tuple[list, list]:
        """分离头部所有连续的 role='system' 消息与正文消息。"""
        idx = 0
        n = len(messages)
        while idx < n and messages[idx].get('role') == 'system':
            idx += 1
        return list(messages[:idx]), list(messages[idx:])

    @staticmethod
    def _split_into_atomic_steps(body: list) -> list:
        """正文拆成不可分割的原子步：assistant.tool_calls 与紧随其后的 tool 结果绑成一步，其余每条一步。"""
        steps = []
        i, n = 0, len(body)
        while i < n:
            m = body[i]
            if m.get('role') == 'assistant' and m.get('tool_calls'):
                group = [m]
                i += 1
                while i < n and body[i].get('role') == 'tool':
                    group.append(body[i])
                    i += 1
                steps.append(group)
            else:
                steps.append([m])
                i += 1
        return steps

    def _take_recent_steps(self, body: list, budget_tokens: int, tools: Optional[list] = None) -> Tuple[list, list]:
        """从末尾往前取原子步，总量不超过 budget（至少取 1 步）。返回 (较早部分, 最近部分)。"""
        steps = self._split_into_atomic_steps(body)
        kept, used = [], 0
        for st in reversed(steps):
            t = self._estimate_messages_tokens(st)
            if kept and used + t > budget_tokens:
                break
            kept.insert(0, st)
            used += t
        older = steps[:len(steps) - len(kept)]
        return [m for st in older for m in st], [m for st in kept for m in st]

    @staticmethod
    def _make_summary_messages(summary_text: str, next_role: Optional[str]) -> list:
        """摘要作为一条 user 消息（不插 mid-conversation system）；后面紧跟 user 时补一条 assistant 承接。"""
        msgs = [{'role': 'user', 'content': summary_text}]
        if next_role == 'user' or next_role is None:
            msgs.append({'role': 'assistant', 'content': '已了解上述摘要，接着当前任务继续。'})
        return msgs

    def _pick_summary_model(self, model: str = '', provider: str = '') -> Tuple[str, str]:
        """压缩摘要用当前会话正在用的模型（前缀与对话请求一致才能命中提示缓存）。"""
        prov = (provider or '').strip().lower()
        mdl = (model or '').strip()
        if prov and mdl:
            return mdl, prov
        if hasattr(self, '_get_api_key') and self._get_api_key('deepseek'):
            return 'deepseek-v4-flash', 'deepseek'
        return mdl or 'gpt-5.2', prov or 'openai'

    def _summary_out_tokens(self, context_limit: int) -> int:
        """摘要输出预算：通常 20k；小上下文模型按上下文的 1/4 给，留出放对话的空间。"""
        return min(self.COMPACT_SUMMARY_TOKENS, max(4000, int(context_limit) // 4))

    def _fit_for_summary(self, messages: list, context_limit: int, tools: Optional[list]) -> list:
        """摘要请求本身放不进上下文时（超限恢复），从最旧的工具输出开始清成占位符，直到放得下。"""
        budget = int(context_limit) - self._summary_out_tokens(context_limit) - 2000
        if self._estimate_messages_tokens(messages, tools) <= budget:
            return messages
        msgs = copy.deepcopy(messages)
        self._strip_image_content(msgs, keep_recent_user=0)
        for m in msgs:
            if self._estimate_messages_tokens(msgs, tools) <= budget:
                break
            if m.get('role') == 'tool' and m.get('content') != self._CLEARED_TOOL_OUTPUT:
                m['content'] = self._CLEARED_TOOL_OUTPUT
        # 仍然放不下（极长的用户 / 助手文本）：从头部丢原子步
        leading_sys, body = self._split_leading_system(msgs)
        steps = self._split_into_atomic_steps(body)
        while len(steps) > 1 and self._estimate_messages_tokens(
                leading_sys + [m for st in steps for m in st], tools) > budget:
            steps.pop(0)
        return leading_sys + [m for st in steps for m in st]

    def _generate_compact_summary(self, request_messages: list, context_limit: int,
                                  tools: Optional[list], model: str, provider: str,
                                  enable_thinking: bool, usage_out: dict) -> Optional[str]:
        """把对话原样发给当前模型 + 末尾一条总结指令，取回摘要正文。失败返回 None。"""
        # 摘要只需要文字：历史里的截图（一张常有几百 KB）全部换成占位。真实会话里 29 张截图让请求
        # 达到 19.5 MB，上传超时；去掉后 0.4 MB。代价是第一张图之后的部分不再命中缓存。
        msgs = copy.deepcopy(self._sanitize_working_messages(request_messages))
        self._strip_image_content(msgs, keep_recent_user=0)
        msgs = self._fit_for_summary(msgs, context_limit, tools)
        msgs = msgs + [{'role': 'user', 'content': self.COMPACT_INSTRUCTION}]
        full = self._summary_out_tokens(context_limit)
        attempts = [(tools, enable_thinking, full)]
        if tools:
            attempts.append((None, enable_thinking, full))      # 个别代理不接受 tool_choice=none
        if enable_thinking:
            attempts.append((None, False, full))                # 思考把输出预算用光时
        if full > 8000:
            attempts.append((None, False, 8000))                # 输出上限低于 20k 的模型会直接 400
        for a_tools, a_think, a_max in attempts:
            chunks, failed, finish = [], False, ''
            try:
                for ch in self.chat_stream(
                    messages=msgs, model=model, provider=provider, temperature=0.1,
                    max_tokens=a_max + (8000 if a_think else 0),
                    tools=a_tools, tool_choice='none' if a_tools else None,
                    enable_thinking=a_think,
                ):
                    if not isinstance(ch, dict):
                        continue
                    t = ch.get('type')
                    if t == 'content':
                        chunks.append(ch.get('content', ''))
                    elif t == 'done':
                        finish = str(ch.get('finish_reason') or '')
                        u = ch.get('usage')
                        if isinstance(u, dict) and u:
                            usage_out.clear()
                            usage_out.update(u)
                    elif t == 'error':
                        failed = True
                        print(f"[AI Client] 压缩摘要请求失败: {str(ch.get('error'))[:200]}")
                        agent_events.log_event("compaction_summary_failed", error=str(ch.get('error'))[:500],
                                               model=model, provider=provider, with_tools=bool(a_tools),
                                               thinking=a_think)
                        break
            except Exception as e:
                failed = True
                print(f"[AI Client] 压缩摘要请求异常: {e}")
                agent_events.log_event("compaction_summary_failed", error=repr(e)[:500], model=model,
                                       provider=provider, with_tools=bool(a_tools), thinking=a_think)
            text = ''.join(chunks)
            text = re.sub(r'<think>[\s\S]*?</think>', '', text).strip()
            if not failed and (not text or finish in ('length', 'max_tokens')):
                agent_events.log_event("compaction_summary_incomplete", finish=finish, chars=len(text),
                                       with_tools=bool(a_tools), thinking=a_think)
            if text and not failed:
                if a_tools is not tools or a_think != enable_thinking or a_max != full:
                    agent_events.log_event("compaction_summary_fallback", with_tools=bool(a_tools), thinking=a_think)
                return text
        return None

    def _compact_messages(self, working_messages: list,
                          context_limit: int,
                          supports_vision: bool = True,
                          tools: Optional[list] = None,
                          model: str = '',
                          provider: str = '',
                          use_llm: bool = True,
                          state_context: str = '',
                          enable_thinking: bool = False,
                          tail_ratio: Optional[float] = None,
                          meta_out: Optional[dict] = None,
                          reason: str = 'auto') -> Tuple[list, bool]:
        """压缩一次：摘要（看完整对话）+ 最近若干原子步原文。返回 (新消息列表, 是否用了模型摘要)。"""
        leading_sys, body = self._split_leading_system(copy.deepcopy(working_messages))
        if not body:
            return working_messages, False
        before_tokens = self._estimate_messages_tokens(working_messages, tools)
        ratio = self.COMPACT_TAIL_RATIO if tail_ratio is None else tail_ratio
        older, recent = self._take_recent_steps(body, int(context_limit * ratio), tools)
        if not older:
            return working_messages, False      # 全在最近预算内：没有可压缩的部分
        if not supports_vision:
            self._strip_image_content(recent, keep_recent_user=0)

        summary_usage: Dict[str, Any] = {}
        s_model, s_prov = self._pick_summary_model(model, provider)
        summary = None
        if use_llm:
            summary = self._generate_compact_summary(
                leading_sys + body, context_limit, tools, s_model, s_prov, enable_thinking, summary_usage)

        state_suffix = ("\n\n# Active Plan / Todo State\n" + state_context.strip()) if (state_context or '').strip() else ""
        next_role = recent[0].get('role') if recent else None
        if summary:
            new_body = self._make_summary_messages(self._SUMMARY_HEADER + summary + state_suffix, next_role) + recent
        else:
            # 模型摘要不可用：丢弃较早的部分，只留一条说明（不编造内容）
            dropped = len(self._split_into_atomic_steps(older))
            note = (self._SUMMARY_HEADER.split("\n", 1)[0] + "\n"
                    f"摘要生成失败，较早的 {dropped} 步对话已省略。请根据下面保留的最近消息继续当前任务；"
                    "需要早先的信息时重新查询场景。" + state_suffix)
            new_body = self._make_summary_messages(note, next_role) + recent
        result = self._sanitize_working_messages(leading_sys + new_body)
        after_tokens = self._estimate_messages_tokens(result, tools)
        print(f"[AI Client] 🗜️ 上下文压缩完成 ({'LLM' if summary else 'Fallback'}): "
              f"{len(working_messages)} → {len(result)} 条消息, ~{before_tokens} → ~{after_tokens} tokens")
        agent_events.log_event(
            "compaction", reason=reason, used_llm=bool(summary), model=s_model, provider=s_prov,
            context_limit=context_limit, before_tokens=before_tokens, after_tokens=after_tokens,
            before_count=len(working_messages), after_count=len(result), kept_recent=len(recent),
            summary_chars=len(summary or ''), usage=summary_usage)
        if isinstance(meta_out, dict):
            meta_out.update({
                'before_tokens': before_tokens, 'after_tokens': after_tokens,
                'before_count': len(working_messages), 'after_count': len(result),
                'used_llm': bool(summary), 'usage': summary_usage,
                'model': s_model, 'provider': s_prov,
            })
        return result, bool(summary)

    def _smart_compress_in_loop(self, working_messages: list,
                                context_limit: int,
                                supports_vision: bool = True,
                                tools: Optional[list] = None,
                                model: str = '',
                                provider: str = '',
                                current_tokens: Optional[int] = None,
                                state_context: str = '',
                                enable_thinking: bool = False,
                                meta_out: Optional[dict] = None) -> list:
        """Agent 循环内自动压缩：没到阈值原样返回（不动前缀），到了就压缩一次。"""
        if not working_messages:
            return working_messages
        threshold = self._compaction_threshold(context_limit)
        est = self._estimate_messages_tokens(working_messages, tools)
        cur = max(int(current_tokens or 0), est)
        if cur < threshold:
            return working_messages
        compacted, _ = self._compact_messages(
            working_messages, context_limit, supports_vision=supports_vision, tools=tools,
            model=model, provider=provider, use_llm=True, state_context=state_context,
            enable_thinking=enable_thinking, meta_out=meta_out,
        )
        if isinstance(meta_out, dict) and cur > meta_out.get('before_tokens', 0):
            meta_out['before_tokens'] = cur
        return compacted

    def _recover_from_overflow(self, working_messages: list, attempt: int,
                               context_limit: int, supports_vision: bool = True,
                               tools: Optional[list] = None, model: str = '', provider: str = '',
                               state_context: str = '', enable_thinking: bool = False) -> list:
        """API 报上下文超限：第 1 次走正常压缩（摘要请求会先清掉旧工具输出以便放得下）；
        之后只留更少的最近步骤再压缩（实际上限可能比配置的小）。"""
        ratio = self.COMPACT_TAIL_RATIO / (2 ** max(0, attempt - 1))
        compacted, _ = self._compact_messages(
            working_messages, context_limit, supports_vision=supports_vision, tools=tools,
            model=model, provider=provider, use_llm=True, state_context=state_context,
            enable_thinking=enable_thinking, tail_ratio=ratio, reason='overflow',
        )
        if compacted is working_messages:
            # 没有可压缩的较早部分（单条消息本身就超限）：剥掉图片再试
            compacted = copy.deepcopy(working_messages)
            self._strip_image_content(compacted, keep_recent_user=0)
        return compacted

    def compress_history(self, history: list,
                         context_limit: int = 128000,
                         model: str = '',
                         provider: str = '',
                         supports_vision: bool = True,
                         tools: Optional[list] = None,
                         use_llm: bool = True,
                         state_context: str = '',
                         system_prompt: str = '') -> Tuple[list, Dict[str, Any]]:
        """手动压缩会话历史（/compact）：与自动压缩同一套逻辑，只保留最后一步原文。"""
        if not history:
            return [], {'compressed': False, 'reason': '当前会话为空，无需压缩'}
        before_tokens = self._estimate_messages_tokens(history, None)
        before_count = len(history)
        msgs = ([{'role': 'system', 'content': system_prompt}] if system_prompt else []) + list(history)
        meta: Dict[str, Any] = {}
        compacted, used_llm = self._compact_messages(
            msgs, context_limit, supports_vision=supports_vision, tools=tools,
            model=model, provider=provider, use_llm=bool(use_llm and model and provider),
            state_context=state_context, tail_ratio=0.0, meta_out=meta, reason='manual',
        )
        if compacted is not msgs and not used_llm:
            # 手动压缩时摘要没生成出来：不丢历史（自动压缩才需要靠丢弃较早部分继续跑）
            return history, {
                'compressed': False, 'reason': '摘要生成失败，没有压缩（历史保持不变），稍后再试',
                'before_tokens': before_tokens, 'after_tokens': before_tokens,
                'before_count': before_count, 'after_count': before_count,
            }
        result = [m for m in compacted if m.get('role') != 'system'] if system_prompt else compacted
        after_tokens = self._estimate_messages_tokens(result, None)
        if compacted is msgs or after_tokens >= before_tokens:
            return history, {
                'compressed': False, 'reason': '上下文已较精简，无需压缩',
                'before_tokens': before_tokens, 'after_tokens': before_tokens,
                'before_count': before_count, 'after_count': before_count,
            }
        return result, {
            'compressed': True,
            'before_tokens': before_tokens, 'after_tokens': after_tokens,
            'before_count': before_count, 'after_count': len(result),
            'used_llm': used_llm, 'usage': meta.get('usage') or {},
        }
