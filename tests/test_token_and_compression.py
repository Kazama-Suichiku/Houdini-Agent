# -*- coding: utf-8 -*-
"""Token 统计与上下文压缩全链路回归测试。"""
import copy
import threading

import pytest

from houdini_agent.utils.ai_client_providers import AIClientProvidersMixin
from houdini_agent.utils.ai_client_context import AIClientContextMixin
from houdini_agent.utils.ai_client_agent import AIClientAgentMixin
from houdini_agent.utils.token_optimizer import (
    calculate_cost,
    _match_pricing,
    _DEFAULT_PRICING,
)


class _DummyContextClient(AIClientContextMixin):
    _QUERY_TOOLS = frozenset({
        'get_network_structure', 'get_node_parameters', 'list_children',
        'check_errors', 'get_node_inputs', 'read_selection',
    })
    _OP_TOOLS = frozenset({'create_node', 'set_node_parameter'})

    def __init__(self, summary_reply=None):
        self.summary_calls = []
        self._summary_reply = summary_reply

    def _get_api_key(self, provider):
        return ''

    def chat_stream(self, **kwargs):
        self.summary_calls.append((kwargs.get('provider'), kwargs.get('model')))
        self.summary_kwargs = kwargs
        if self._summary_reply:
            yield {'type': 'content', 'content': self._summary_reply}
            yield {'type': 'done', 'usage': {}}
        else:
            yield {'type': 'error', 'error': 'offline'}


# ── 1. Usage parsing & cost calculation ─────────────────────────────────────

def test_parse_usage_anthropic_native_includes_cache_in_prompt_tokens():
    raw = {
        'input_tokens': 500,
        'cache_read_input_tokens': 80000,
        'cache_creation_input_tokens': 19500,
        'output_tokens': 1200,
    }
    parsed = AIClientProvidersMixin._parse_usage(raw)
    assert parsed['prompt_tokens'] == 100000
    assert parsed['cache_hit_tokens'] == 80000
    assert parsed['cache_write_tokens'] == 19500
    assert parsed['cache_miss_tokens'] == 500
    assert parsed['completion_tokens'] == 1200
    assert parsed['total_tokens'] == 101200
    assert abs(parsed['cache_hit_rate'] - 0.8) < 1e-6


def test_parse_usage_openai_cached_tokens_computes_miss_and_rate():
    raw = {
        'prompt_tokens': 10000,
        'completion_tokens': 500,
        'total_tokens': 10500,
        'prompt_tokens_details': {'cached_tokens': 2500},
        'completion_tokens_details': {'reasoning_tokens': 200},
    }
    parsed = AIClientProvidersMixin._parse_usage(raw)
    assert parsed['prompt_tokens'] == 10000
    assert parsed['cache_hit_tokens'] == 2500
    assert parsed['cache_write_tokens'] == 0
    assert parsed['cache_miss_tokens'] == 7500
    assert parsed['reasoning_tokens'] == 200
    assert abs(parsed['cache_hit_rate'] - 0.25) < 1e-6


def test_parse_usage_deepseek_keeps_cache_write_zero():
    raw = {
        'prompt_tokens': 10000,
        'completion_tokens': 300,
        'prompt_cache_hit_tokens': 6000,
        'prompt_cache_miss_tokens': 4000,
    }
    parsed = AIClientProvidersMixin._parse_usage(raw)
    assert parsed['cache_hit_tokens'] == 6000
    assert parsed['cache_write_tokens'] == 0
    assert parsed['cache_miss_tokens'] == 4000
    assert abs(parsed['cache_hit_rate'] - 0.6) < 1e-6


def test_calculate_cost_does_not_undercharge_when_cache_miss_omitted():
    # OpenAI / CPA style: 1M prompt tokens, 200k cached, cache_miss=0
    # Uncached 800k must still be billed at full input rate ($2.00/M), cached 200k at $0.10/M
    cost = calculate_cost(
        model='gpt-6.2-sol',
        input_tokens=1_000_000,
        output_tokens=0,
        cache_hit=200_000,
        cache_miss=0,
    )
    expected = (200_000 * 0.10 + 800_000 * 2.00) / 1_000_000
    assert abs(cost - expected) < 1e-6


def test_calculate_cost_bills_anthropic_cache_write_at_creation_rate():
    # claude-fable-5-2: input=8, cache_read=0.8, cache_write=10
    cost = calculate_cost(
        model='claude-fable-5-2',
        input_tokens=1_000_000,
        output_tokens=0,
        cache_hit=500_000,
        cache_write=300_000,
        cache_miss=200_000,
    )
    expected = (500_000 * 0.80 + 300_000 * 10.00 + 200_000 * 8.00) / 1_000_000
    assert abs(cost - expected) < 1e-6


def test_newest_models_match_pricing():
    for model in (
        'claude-fable-5-2',
        'gpt-6.2-sol',
        'gpt-6.2-astra',
        'gpt-6.1-terra',
        'gemini-4-neon-xhigh',
        'gemini-4-hydrogen-xhigh',
        'kiro-auto',
    ):
        assert _match_pricing(model) is not _DEFAULT_PRICING, model


# ── 2. Token estimation accuracy ────────────────────────────────────────────

def test_estimate_messages_tokens_handles_cjk_and_chinese_tool_schema():
    c = _DummyContextClient()
    cn_text = '在胡迪尼里创建一个程序化地形节点网络并添加噪声与侵蚀效果' * 200  # ~5400 Chinese chars
    est_cn = c._estimate_messages_tokens([{'role': 'user', 'content': cn_text}])
    # ~0.75 tokens/char -> ~4050 tokens (old // 3 gave only ~1800)
    assert est_cn > 3500

    tool = [{
        'type': 'function',
        'function': {
            'name': 'create_node',
            'description': '在指定网络路径中创建节点',
            'parameters': {
                'type': 'object',
                'properties': {'path': {'type': 'string', 'description': '父网络路径'}},
            },
        },
    }]
    est_tool = c._estimate_messages_tokens([], tool)
    assert 30 < est_tool < 150


# ── 3. Compaction threshold & Claude Agent SDK-style compaction ─────────────

def test_compaction_threshold_reserves_buffer_on_large_windows():
    c = _DummyContextClient()
    # 128k -> 85% is 108.8k, 128k - 16k is 112k -> min is 108.8k
    assert c._compaction_threshold(128000) == int(128000 * 0.85)
    # 200k -> 85% is 170k, 200k - 16k is 184k -> min is 170k
    assert c._compaction_threshold(200000) == int(200000 * 0.85)
    # 40k -> 85% is 34k, 40k - 16k is 24k -> reserves 16k buffer
    assert c._compaction_threshold(40000) == 24000


def test_smart_compress_preserves_prefix_when_below_target():
    c = _DummyContextClient()
    msgs = [
        {'role': 'system', 'content': 'sys'},
        {'role': 'user', 'content': 'hi'},
        {'role': 'assistant', 'content': '', 'tool_calls': [
            {'id': 'c1', 'type': 'function', 'function': {'name': 'list_children', 'arguments': '{"path": "/obj"}'}},
        ]},
        {'role': 'tool', 'tool_call_id': 'c1', 'content': 'old_result'},
    ]
    before = copy.deepcopy(msgs)
    out = c._smart_compress_in_loop(msgs, context_limit=100000)
    assert out is msgs and msgs == before   # 没到阈值：原样返回，前缀不动


def _long_round(n_steps, size=3000, first='build complex procedural city'):
    msgs = [{'role': 'user', 'content': first}]
    for i in range(n_steps):
        msgs.append({'role': 'assistant', 'content': f'step {i}', 'tool_calls': [
            {'id': f'call_{i}', 'type': 'function', 'function': {'name': 'execute_python', 'arguments': '{"code": "x=1"}'}}]})
        msgs.append({'role': 'tool', 'tool_call_id': f'call_{i}', 'content': f'output {i} ' + 'd' * size})
    return msgs


def _assert_valid_pairs(out):
    for i, m in enumerate(out):
        if m['role'] == 'assistant' and m.get('tool_calls'):
            ids = [tc['id'] for tc in m['tool_calls']]
            got = [x.get('tool_call_id') for x in out[i + 1:i + 1 + len(ids)]]
            assert got == ids                       # 结果紧跟在调用之后
        if m['role'] == 'tool':
            prev = next(x for x in reversed(out[:i]) if x['role'] != 'tool')
            assert prev['role'] == 'assistant' and m['tool_call_id'] in [tc['id'] for tc in prev['tool_calls']]


def test_summary_sees_whole_conversation_and_current_round_is_compacted():
    c = _DummyContextClient(summary_reply='# 当前工作\n在 /obj/city 第 59 步')
    msgs = [{'role': 'system', 'content': 'base sys'}] + _long_round(34)
    tools = [{'type': 'function', 'function': {'name': 'execute_python', 'description': 'd', 'parameters': {}}}]
    out = c._smart_compress_in_loop(msgs, context_limit=40000, tools=tools, model='claude-fable-5-2', provider='anthropic')
    sent = c.summary_kwargs['messages']
    # 摘要请求 = 原对话原样（同一前缀，命中缓存）+ 末尾一条总结指令；最近的第 59 步也在里面
    assert sent[:len(msgs)] == msgs and '上下文压缩' in sent[-1]['content']
    assert c.summary_kwargs['tools'] == tools and c.summary_kwargs['tool_choice'] == 'none'
    assert c._estimate_messages_tokens(out, tools) < c._compaction_threshold(40000)
    assert out[0]['content'] == 'base sys' and all(m['role'] != 'system' for m in out[1:])
    assert '[Compacted Context Summary]' in out[1]['content'] and '/obj/city' in out[1]['content']
    assert out[-1]['content'].startswith('output 33')        # 最近几步原样保留
    _assert_valid_pairs(out)


def test_offline_fallback_keeps_recent_steps_with_valid_pairs():
    c = _DummyContextClient()      # 摘要不可用
    msgs = [{'role': 'system', 'content': 'base sys'}, {'role': 'system', 'content': 'rag'}] + _long_round(25, 1200)
    out = c._smart_compress_in_loop(msgs, context_limit=4000, model='gpt-6.2-sol', provider='codex')
    assert c._estimate_messages_tokens(out) < c._estimate_messages_tokens(msgs)
    assert [m['role'] for m in out[:2]] == ['system', 'system'] and all(m['role'] != 'system' for m in out[2:])
    assert '摘要生成失败' in out[2]['content']
    _assert_valid_pairs(out)


def test_smart_compress_uses_active_model_and_provider():
    c = _DummyContextClient(summary_reply='# 任务\nCreated /obj/geo1')
    msgs = [{'role': 'system', 'content': 'sys'}]
    for i in range(6):
        msgs.append({'role': 'user', 'content': f'request {i} ' + ('中文需求说明' * 120)})
        msgs.append({'role': 'assistant', 'content': f'answer {i} ' + ('中文详细回复' * 120)})
    out = c._smart_compress_in_loop(msgs, context_limit=2000, model='gpt-6.2-sol', provider='codex')
    assert ('codex', 'gpt-6.2-sol') in c.summary_calls
    assert any('/obj/geo1' in str(m.get('content', '')) for m in out)
    assert all(m['role'] != 'system' for m in out[1:])


def test_smart_compress_triggers_from_actual_api_token_count():
    c = _DummyContextClient(summary_reply='checkpoint')
    msgs = [{'role': 'system', 'content': 'sys'}] + _long_round(8, 400)
    out = c._smart_compress_in_loop(msgs, context_limit=128000, current_tokens=120000,
                                    model='claude-fable-5-2', provider='anthropic')
    assert out is msgs      # 实际用量过阈值，但全部内容都在保留预算内：没有可压缩的部分
    out = c._smart_compress_in_loop(msgs, context_limit=6000, current_tokens=6000,
                                    model='claude-fable-5-2', provider='anthropic')
    assert ('anthropic', 'claude-fable-5-2') in c.summary_calls and 'checkpoint' in out[1]['content']


def test_overflow_recovery_clears_old_tool_output_so_summary_request_fits():
    c = _DummyContextClient(summary_reply='checkpoint')
    msgs = [{'role': 'system', 'content': 'sys'}] + _long_round(40, 4000)
    limit = 20000
    out = c._recover_from_overflow(msgs, 1, limit, model='m', provider='p')
    sent = c.summary_kwargs['messages']
    assert c._estimate_messages_tokens(sent) <= limit - c._summary_out_tokens(limit)
    assert any(m.get('content') == c._CLEARED_TOOL_OUTPUT for m in sent)       # 最旧的工具输出被清掉
    assert sent[-2]['content'].startswith('output 39')                          # 最近的保留
    assert out[0]['role'] == 'system' and all(m['role'] != 'system' for m in out[1:])
    _assert_valid_pairs(out)


def test_sanitize_enforces_results_immediately_after_calls():
    c = _DummyContextClient()

    def tc(i):
        return {'id': i, 'type': 'function', 'function': {'name': 'x', 'arguments': '{}'}}
    msgs = [
        {'role': 'user', 'content': 'u'},
        {'role': 'assistant', 'content': '', 'tool_calls': [tc('a'), tc('b')]},
        {'role': 'assistant', 'content': '插进来的一段'},          # 结果没有紧跟调用
        {'role': 'tool', 'tool_call_id': 'a', 'content': 'ra'},
        {'role': 'tool', 'tool_call_id': 'b', 'content': 'rb'},
        {'role': 'assistant', 'content': '', 'tool_calls': [tc('c')]},
        {'role': 'tool', 'tool_call_id': 'c', 'content': 'rc'},
        {'role': 'tool', 'tool_call_id': 'c', 'content': 'rc dup'},
        {'role': 'user', 'content': 'next'},
    ]
    out = c._sanitize_working_messages(msgs)
    assert [m['role'] for m in out] == ['user', 'assistant', 'assistant', 'assistant', 'tool', 'user']
    assert 'tool_calls' not in out[1] and out[4]['content'] == 'rc'
    _assert_valid_pairs(out)


def test_error_classification():
    from houdini_agent.utils.ai_client_agent import AIClientAgentMixin as A
    assert A._classify_stream_error('HTTP 429: rate limit', 1)['server_transient']
    assert A._classify_stream_error('HTTP 529 overloaded', 1)['server_transient']
    e = A._classify_stream_error('HTTP 400: tool_use ids were found without tool_result blocks', 1)
    assert e['format_error'] and e['recoverable']
    assert not A._classify_stream_error('HTTP 401: invalid key', 3)['recoverable']


# ── 5. Manual compress_history & TokenOptimizer safety ──────────────────────

def test_manual_compress_history_handles_short_but_heavy_history():
    c = _DummyContextClient(summary_reply='# Task Overview\nOptimize node\n# Current State\nCreated /obj/geo1')
    history = [
        {'role': 'user', 'content': [
            {'type': 'text', 'text': '看下这张参考图'},
            {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,AAAA'}},
        ]},
        {'role': 'assistant', 'content': '', 'tool_calls': [
            {'id': 't1', 'type': 'function', 'function': {'name': 'execute_python', 'arguments': '{}'}},
        ]},
        {'role': 'tool', 'tool_call_id': 't1', 'content': 'verbose output\n' * 300},
        {'role': 'assistant', 'content': '创建完成'},
        {'role': 'user', 'content': '继续优化'},
        {'role': 'assistant', 'content': '好的'},
    ]
    new_hist, stats = c.compress_history(
        history, context_limit=128000, model='gpt-6.2-sol', provider='codex', use_llm=True
    )
    assert stats['compressed'] is True
    assert stats['used_llm'] is True
    assert stats['after_tokens'] < stats['before_tokens']
    assert all(m['role'] != 'system' for m in new_hist)
    assert any('[Compacted Context Summary]' in str(m.get('content', '')) for m in new_hist)


# ── 6. Agent loop iteration-1 proactive compress + history write-back ───────

class _CompressingLoopAgent(AIClientContextMixin, AIClientAgentMixin):
    _QUERY_TOOLS = frozenset({'list_children'})
    _OP_TOOLS = frozenset({'create_node'})

    def __init__(self):
        self._stop_event = threading.Event()
        self._RE_CLEAN_PATTERNS = []
        self._tool_executor = lambda name, **kw: {'success': True, 'result': 'ok'}
        self.seen_msg_counts = []

    def is_reasoning_model(self, model):
        return False

    def chat_stream(self, **kwargs):
        self.seen_msg_counts.append(len(kwargs['messages']))
        yield {'type': 'content', 'content': '收到，已处理完成。'}
        yield {'type': 'done', 'usage': {'prompt_tokens': 1000, 'completion_tokens': 50, 'total_tokens': 1050}}


def test_agent_loop_proactively_compresses_on_iteration_1_and_writes_back():
    from houdini_agent.ui.agent_session import BaseAgentSession as AgentSession

    agent = _CompressingLoopAgent()
    messages = [{'role': 'system', 'content': 'sys'}]
    for i in range(8):
        messages.append({'role': 'user', 'content': f'old user {i} ' + ('中文内容' * 150)})
        messages.append({'role': 'assistant', 'content': f'old assistant {i} ' + ('中文回复' * 150)})
    messages.append({'role': 'user', 'content': 'latest question'})

    res = agent.agent_loop_stream(
        messages=messages,
        model='gpt-6.2-sol',
        provider='codex',
        context_limit=2000,
        tools_override=[],
        enable_thinking=False,
    )
    assert res['ok'] is True
    # Triggered BEFORE first API call (iteration == 1)!
    assert agent.seen_msg_counts[0] < len(messages)
    assert isinstance(res.get('compressed_history'), list)
    assert len(res['compressed_history']) < len(messages) - 1

    # Verify BaseAgentSession._absorb replaces self.history with compressed_history
    sess = object.__new__(AgentSession)
    sess.history = copy.deepcopy(messages[1:])
    sess._absorb(res)
    assert len(sess.history) == len(res['compressed_history']) + 1
    assert sess.history[-1] == {'role': 'assistant', 'content': '收到，已处理完成。'}


# ── 7. Controller tokenStats cache hit rate & total fallback ────────────────

def test_controller_token_stats_hit_rate_and_no_reasoning_double_count():
    pytest.importorskip('PySide6')
    from types import SimpleNamespace
    from houdini_agent.ui.controller import Controller

    fake = SimpleNamespace(
        _token_stats={
            'input': 10000,
            'output': 500,
            'reasoning': 300,
            'cache_read': 2500,
            'cache_write': 0,
            'cache_miss': 7500,
            'total': 0,  # force fallback
            'requests': 2,
        },
        _model_name='gpt-6.2-sol',
        _ctx_text='',
        _estimate_ctx=lambda: 1000,
        _context_limit=lambda: 128000,
        _fmt_k=Controller._fmt_k,
        _estimate_breakdown=lambda: None,
    )
    st = Controller.tokenStats(fake)
    assert st['total'] == 10500  # NOT 10800 (reasoning is subset of output)
    assert abs(st['cache_hit_rate'] - 0.25) < 1e-6  # NOT 1.0!


# ── 8. Claude Agent SDK alignment (Items 1-4) ───────────────────────────────

class _RecordingClient:
    """记录每轮发出的 messages；每轮模拟一次工具调用 + 一段超长工具结果。"""

    def __init__(self):
        self.sent = []

    def reset_stop(self):
        pass

    def agent_loop_auto(self, messages, **kw):
        self.sent.append(copy.deepcopy(messages))
        n = len(self.sent)
        return {
            "new_messages": [
                {"role": "assistant", "content": "", "tool_calls": [
                    {"id": "c%d" % n, "type": "function", "function": {"name": "get_x", "arguments": "{}"}}]},
                {"role": "tool", "tool_call_id": "c%d" % n, "content": ("R%d " % n) * 3000},
            ],
            "final_content": "answer %d" % n,
        }


def _bare_session(ctx):
    from houdini_agent.ui.agent_session import BaseAgentSession
    s = BaseAgentSession.__new__(BaseAgentSession)
    s.system_prompt = "SYS"
    s.tools = []
    s.client = _RecordingClient()
    s.history = []
    s.context_block = lambda memory: ctx[0]
    return s


def test_every_turn_resends_previous_request_byte_identical(monkeypatch):
    """前缀稳定：上一轮发出的全部消息 = 下一轮请求的开头（逐字一致），
    哪怕中途说明文件 / 记忆变了、切到 Ask 模式、召回了记忆、工具结果很长。"""
    from houdini_agent.core import memory_files
    monkeypatch.setattr(memory_files, "recall",
                        lambda q, hip="", exclude=(), **k: ("" if "karma" in exclude else
                                                            "<recalled_memories>karma</recalled_memories>",
                                                            [] if "karma" in exclude else ["karma"]))
    ctx = ["INDEX v1"]
    s = _bare_session(ctx)
    s.run("turn 1", "m", "p", "Agent", {}, memory=True)
    ctx[0] = "INDEX v2"                       # 中途保存了一条记忆
    s.run("turn 2", "m", "p", "Ask", {}, memory=True)
    s.run("turn 3", "m", "p", "Agent", {}, memory=True)
    sent = s.client.sent
    for prev, nxt in zip(sent, sent[1:]):
        assert nxt[:len(prev)] == prev
    assert sent[0][0]["content"] == sent[2][0]["content"] == "SYS\n\nINDEX v1"
    u1, u2, u3 = sent[0][-1]["content"], sent[1][-1]["content"], sent[2][-1]["content"]
    assert "<recalled_memories>" in u1 and "<recalled_memories>" not in u2 + u3   # 只附一次
    assert "INDEX v2" in u2 and "Ask (read-only)" in u2 and "INDEX v2" not in u3   # 变化只提示一次
    # 工具结果原样保留（产生时已截断，之后不再改写）
    tools = [m for m in s.history if m["role"] == "tool"]
    assert len(tools[0]["content"]) == len("R1 ") * 3000


def test_context_state_survives_conversation_switch():
    ctx = ["INDEX v1"]
    s = _bare_session(ctx)
    s.run("hi", "m", "p", "Agent", {})
    saved_hist, saved_state = copy.deepcopy(s.history), s.context_state()
    ctx[0] = "INDEX v2"
    s.load_conversation([], None)               # 切到别的对话
    s.run("other", "m", "p", "Agent", {})
    assert s.client.sent[-1][0]["content"] == "SYS\n\nINDEX v2"
    s.load_conversation(saved_hist, saved_state)  # 切回来：系统提示仍是当初那版
    s.run("again", "m", "p", "Agent", {})
    assert s.client.sent[-1][0]["content"] == "SYS\n\nINDEX v1"
    assert "INDEX v2" in s.client.sent[-1][-1]["content"]


def test_persisted_history_keeps_what_model_saw():
    agent = _CompressingLoopAgent()
    msgs = [{'role': 'system', 'content': 'sys'},
            {'role': 'user', 'content': 'q\n\n<recalled_memories>m</recalled_memories>'},
            {'role': 'tool', 'tool_call_id': 'a', 'content': 'out\n（同样的调用已失败 2 次：改参数或换工具，不要原样重试）'}]
    assert agent._extract_persisted_history(msgs) == msgs[1:]
    assert agent._extract_new_messages(msgs, 1)[1]['content'] == msgs[2]['content']


def test_anthropic_cache_control_marks_system_tools_and_messages():
    from houdini_agent.utils.ai_client_streaming import AIClientStreamingMixin

    payload = {
        'system': 'You are a Houdini TA.',
        'tools': [{'name': 't1', 'input_schema': {}}, {'name': 't2', 'input_schema': {}}],
        'messages': [
            {'role': 'user', 'content': 'u1'},
            {'role': 'assistant', 'content': [
                {'type': 'thinking', 'thinking': 'hmm'},
                {'type': 'text', 'text': 'a1'},
            ]},
            {'role': 'user', 'content': 'u2'},
            {'role': 'assistant', 'content': [
                {'type': 'text', 'text': 'a2'},
                {'type': 'thinking', 'thinking': 'trailing think'},
            ]},
        ],
    }
    AIClientStreamingMixin._apply_anthropic_cache_control(payload)
    assert payload['system'] == [{
        'type': 'text', 'text': 'You are a Houdini TA.',
        'cache_control': {'type': 'ephemeral'},
    }]
    assert 'cache_control' not in payload['tools'][0]
    assert payload['tools'][1]['cache_control'] == {'type': 'ephemeral'}
    # messages[-1]: skipped trailing thinking block, marked text block 'a2'
    assert payload['messages'][-1]['content'][0]['cache_control'] == {'type': 'ephemeral'}
    assert 'cache_control' not in payload['messages'][-1]['content'][1]
    # messages[-3] (index 1): marked text block 'a1', not thinking
    assert payload['messages'][1]['content'][1]['cache_control'] == {'type': 'ephemeral'}
    assert 'cache_control' not in payload['messages'][1]['content'][0]


def test_compaction_preserves_state_accounts_usage_notifies_and_guards_loop():
    class _UsageLoopAgent(AIClientContextMixin, AIClientAgentMixin):
        _QUERY_TOOLS = frozenset({'list_children'})
        _OP_TOOLS = frozenset({'create_node'})

        def __init__(self):
            self._stop_event = threading.Event()
            self._RE_CLEAN_PATTERNS = []
            self._tool_executor = lambda name, **kw: {'success': True, 'result': 'ok'}
            self.calls = 0

        def is_reasoning_model(self, model):
            return False

        def chat_stream(self, **kwargs):
            self.calls += 1
            # First call is compaction LLM summary (prompt contains 'Conversation to compact:')
            if '上下文压缩' in str(kwargs['messages'][-1].get('content', '')):
                yield {'type': 'content', 'content': '# Task Overview\nTerrain done'}
                yield {'type': 'done', 'usage': {
                    'prompt_tokens': 500, 'completion_tokens': 80,
                    'total_tokens': 580, 'cache_hit_tokens': 0,
                    'cache_write_tokens': 0, 'cache_miss_tokens': 500,
                }}
                return
            # Second call is actual agent reply
            yield {'type': 'content', 'content': '继续完成步骤 2。'}
            yield {'type': 'done', 'usage': {
                'prompt_tokens': 1200, 'completion_tokens': 60,
                'total_tokens': 1260, 'cache_hit_tokens': 0,
                'cache_write_tokens': 0, 'cache_miss_tokens': 1200,
            }}

    agent = _UsageLoopAgent()
    events = []
    used = []
    messages = [
        {'role': 'system', 'content': 'sys'},
        {'role': 'user', 'content': 'u1 ' + 'x' * 60000},
        {'role': 'assistant', 'content': 'a1 ' + 'x' * 60000},
        {'role': 'user', 'content': 'u2 ' + 'x' * 60000},
        {'role': 'assistant', 'content': 'a2 ' + 'x' * 60000},
        {'role': 'user', 'content': 'u3'},
        {'role': 'assistant', 'content': 'a3'},
        {'role': 'user', 'content': 'u4'},
    ]
    res = agent.agent_loop_stream(
        messages=messages,
        model='claude-fable-5-2',
        provider='anthropic',
        context_limit=128000,
        tools_override=[],
        enable_thinking=False,
        initial_actual_tokens=115000,  # cross-turn real token anchor triggers compaction on iter 1!
        state_context='Plan: Build Terrain\n  1. [done] Base heightfield\n  2. [pending] Erosion',
        on_compaction=lambda m: events.append(m),
        on_usage=lambda r: used.append(r),
    )
    assert res['ok'] is True
    assert [e['state'] for e in events] == ['running', 'done']      # UI: 一行状态，压缩中 → 已压缩
    assert events[1]['used_llm'] is True and events[1]['after_tokens'] < events[1]['before_tokens']
    # Compaction's own 500+80 tokens accounted in total_usage & call_records!
    assert res['usage']['prompt_tokens'] == 500 + 1200
    assert res['usage']['completion_tokens'] == 80 + 60
    assert used == res['call_records'] and len(used) == 2      # 每次调用当场上报
    assert any(r.get('is_compaction') for r in res['call_records'])
    # Active Plan state preserved inside compacted history!
    joined = '\n'.join(str(m.get('content', '')) for m in res['compressed_history'])
    assert '# Active Plan / Todo State' in joined
    assert 'Erosion' in joined



def _loop_agent(replies):
    class _A(AIClientContextMixin, AIClientAgentMixin):
        _QUERY_TOOLS = frozenset()
        _OP_TOOLS = frozenset()

        def __init__(self):
            self._stop_event = threading.Event()
            self._RE_CLEAN_PATTERNS = []
            self._tool_executor = lambda name, **kw: {'success': True}
            self.sent = []

        def is_reasoning_model(self, model):
            return False

        def chat_stream(self, **kwargs):
            self.sent.append(copy.deepcopy(kwargs['messages']))
            r = replies.pop(0)
            if r.startswith('HTTP'):
                yield {'type': 'error', 'error': r}
                return
            yield {'type': 'content', 'content': r}
            yield {'type': 'done', 'usage': {}}
    return _A()


def test_transient_server_error_waits_and_keeps_context(monkeypatch):
    import time as _t
    monkeypatch.setattr(_t, 'sleep', lambda s: None)
    agent = _loop_agent(['HTTP 503 Service Unavailable', 'HTTP 503 Service Unavailable', 'ok'])
    msgs = [{'role': 'system', 'content': 'sys'}] + _long_round(10, 500) + [{'role': 'user', 'content': 'go'}]
    res = agent.agent_loop_stream(messages=msgs, model='m', provider='p', context_limit=200000,
                                  tools_override=[], enable_thinking=False)
    assert res['ok'] and len(agent.sent) == 3
    assert agent.sent[0] == agent.sent[1] == agent.sent[2]       # 重试不删上下文


def test_broken_tool_pairing_is_cleaned_before_sending_and_400_is_not_resent():
    agent = _loop_agent(['ok'])
    tc = {'id': 'a', 'type': 'function', 'function': {'name': 'x', 'arguments': '{}'}}
    msgs = [{'role': 'system', 'content': 'sys'}, {'role': 'user', 'content': 'u'},
            {'role': 'assistant', 'content': '', 'tool_calls': [tc]},
            {'role': 'assistant', 'content': 'between'},          # 结果没有紧跟调用（会触发真实的 400）
            {'role': 'tool', 'tool_call_id': 'a', 'content': 'r'},
            {'role': 'user', 'content': 'go'}]
    res = agent.agent_loop_stream(messages=msgs, model='m', provider='p', context_limit=200000,
                                  tools_override=[], enable_thinking=False)
    assert res['ok'] and len(agent.sent) == 1
    assert not any(m.get('role') == 'tool' or m.get('tool_calls') for m in agent.sent[0])
    # 已经是干净请求还报 400：不再原样重发三次
    agent = _loop_agent(['HTTP 400: bad request', 'ok'])
    res = agent.agent_loop_stream(messages=[{'role': 'system', 'content': 's'}, {'role': 'user', 'content': 'u'}],
                                  model='m', provider='p', context_limit=200000, tools_override=[], enable_thinking=False)
    assert not res['ok'] and len(agent.sent) == 1


def test_manual_compact_keeps_history_when_summary_fails():
    c = _DummyContextClient()          # 摘要不可用
    hist = _long_round(30, 2000)
    new_hist, stats = c.compress_history(hist, context_limit=20000, model='m', provider='p')
    assert new_hist is hist and stats['compressed'] is False and '摘要生成失败' in stats['reason']


def test_summary_request_carries_no_images():
    c = _DummyContextClient(summary_reply='checkpoint')
    shot = {'role': 'user', 'content': [{'type': 'text', 'text': 'viewport'},
                                         {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + 'A' * 5000}}]}
    msgs = [{'role': 'system', 'content': 'sys'}] + _long_round(10, 2000) + [shot] + _long_round(10, 2000, first='more')
    c._smart_compress_in_loop(msgs, context_limit=6000, model='m', provider='p')
    sent = c.summary_kwargs['messages']
    assert not any(isinstance(m.get('content'), list) and any(p.get('type') == 'image_url' for p in m['content'])
                   for m in sent)


def _shot(i):
    return {'role': 'user', 'content': [{'type': 'text', 'text': f'shot {i}'},
                                         {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + 'A' * 100}}]}


def _n_images(msgs):
    return sum(_DummyContextClient._image_parts(m) for m in msgs)


def test_old_images_age_out_in_batches():
    c = _DummyContextClient()
    msgs = []
    for i in range(8):
        msgs += [_shot(i), {'role': 'assistant', 'content': f'saw {i}'}]
    assert c._age_out_images(msgs) == 0 and _n_images(msgs) == 8        # 没到阈值：不动
    msgs += [_shot(8), {'role': 'assistant', 'content': 'saw 8'}]
    assert c._age_out_images(msgs) == 5 and _n_images(msgs) == 4         # 一次淡出到最新 4 张
    assert msgs[0]['content'].startswith('shot 0') and '较早的图片已省略' in msgs[0]['content']
    assert c._age_out_images(msgs) == 0                                    # 之后稳定，不再改动


def test_loop_ages_images_and_writes_history_back():
    agent = _loop_agent(['ok'])
    msgs = [{'role': 'system', 'content': 'sys'}]
    for i in range(9):
        msgs += [_shot(i), {'role': 'assistant', 'content': f'saw {i}'}]
    msgs.append({'role': 'user', 'content': 'go'})
    res = agent.agent_loop_stream(messages=msgs, model='m', provider='p', context_limit=200000,
                                  tools_override=[], enable_thinking=False, supports_vision=True)
    assert res['ok'] and _n_images(agent.sent[0]) == 4
    assert _n_images(res['compressed_history']) == 4        # 写回历史：下一轮发出的内容与这次一致


def test_absorb_keeps_frozen_system_context():
    ctx = ['INDEX v1']
    s = _bare_session(ctx)
    s.run('hi', 'm', 'p', 'Agent', {})
    ctx[0] = 'INDEX v2'
    s._absorb({'compressed_history': [{'role': 'user', 'content': 'x'}, {'role': 'assistant', 'content': 'y'}],
               'final_content': 'z'})
    s.run('again', 'm', 'p', 'Agent', {})
    assert s.client.sent[-1][0]['content'] == 'SYS\n\nINDEX v1'       # 系统提示没变，缓存不从头断


def test_newest_multi_image_message_is_kept_whole():
    c = _DummyContextClient()
    gallery = {'role': 'user', 'content': [{'type': 'text', 'text': 'concepts'}] + [
        {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,B'}} for _ in range(6)]}
    msgs = [_shot(i) for i in range(5)] + [gallery]
    c._age_out_images(msgs)
    assert _n_images(msgs) == 6 and _n_images([msgs[-1]]) == 6        # 最新的概念图整组保留


def test_tool_result_cap_is_smaller_for_non_doc_tools(tmp_path, monkeypatch):
    from houdini_agent.utils.ai_client_context import AIClientContextMixin as C
    import houdini_agent.utils.app_dirs as ad
    monkeypatch.setattr(ad, "data_path", lambda *p: tmp_path.joinpath(*p))
    c = C.__new__(C)
    big = "x" * 12000
    assert len(c._compress_tool_result("ue_execute_python", {"success": True, "result": big})) < 8300
    assert c._compress_tool_result("run_skill", {"success": True, "result": big}) == big
