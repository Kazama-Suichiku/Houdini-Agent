# -*- coding: utf-8 -*-
"""上下文/用量统计：以 API 返回的真实 usage 为准（锚点 + 增量估算），并随会话保存。"""
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from houdini_agent.ui.controller import Controller  # noqa: E402


class _Client:
    @staticmethod
    def _estimate_messages_tokens(msgs, tools):
        return 10 * len(msgs)


def _fake(history):
    sess = {"usage": {}}
    f = SimpleNamespace(_session=SimpleNamespace(history=history, client=_Client()),
                        _sessions=[sess], _active=0, _pending_images=[], _ctx_anchor=None,
                        _ctx_ratio=1.0, _new_token_stats=Controller._new_token_stats,
                        _record_ctx_tokens=Controller._record_ctx_tokens)
    f._rt_session = lambda rt=None: sess
    return f, sess


def test_anchor_uses_last_call_and_drops_reasoning():
    f, sess = _fake([{}, {}, {}, {}])
    recs = [{"input_tokens": 100, "output_tokens": 50, "reasoning_tokens": 0},
            {"input_tokens": 900, "output_tokens": 300, "reasoning_tokens": 200}]
    Controller._update_ctx_anchor(f, recs)
    assert f._ctx_anchor == {"tokens": 1000, "hist_len": 4}
    assert sess["usage"]["ctx"] is f._ctx_anchor


def test_anchored_ctx_adds_only_new_messages():
    f, _ = _fake([{}, {}])
    f._ctx_anchor = {"tokens": 5000, "hist_len": 2}
    assert Controller._anchored_ctx(f) == 5000
    f._session.history += [{"role": "user", "content": "x"}]
    assert Controller._anchored_ctx(f) == 5010


def test_anchored_ctx_falls_back_when_history_shrinks():
    f, _ = _fake([{}])
    f._ctx_anchor = {"tokens": 5000, "hist_len": 3}
    assert Controller._anchored_ctx(f) is None


def test_bind_usage_is_per_session_and_restores_ratio():
    f, _ = _fake([])
    a = {"stats": {"input": 7, "total": 9}, "ctx": {"tokens": 42, "hist_len": 1, "ratio": 0.7}}
    s = {"usage": a}
    Controller._bind_usage(f, s)
    assert f._token_stats is a["stats"] and f._token_stats["output"] == 0
    assert f._ctx_anchor["tokens"] == 42 and f._ctx_ratio == 0.7
    Controller._bind_usage(f, s, reset=True)
    assert f._token_stats["total"] == 0 and f._ctx_anchor is None


def _rec(inp, out, reason=0, **kw):
    return {"input_tokens": inp, "output_tokens": out, "reasoning_tokens": reason, "cache_hit": 0,
            "cache_write": 0, "cache_miss": inp, "total_tokens": inp + out, **kw}


def test_anchor_ignores_compaction_call():
    f, _ = _fake([{}])
    Controller._update_ctx_anchor(f, [_rec(900, 100), _rec(5000, 300, is_compaction=True)])
    assert f._ctx_anchor["tokens"] == 1000


def test_usage_updates_during_turn_and_is_counted_once():
    """长回合：每次请求一返回，用量条就更新；整轮结束不再重复累加。"""
    import threading
    from PySide6.QtCore import QCoreApplication
    from houdini_agent.ui.controller_shared import ChatModel
    app = QCoreApplication.instance() or QCoreApplication([])
    c = Controller(ChatModel())
    seen = []
    c.tokensChanged.connect(lambda: seen.append((c._ctx_live, c._token_stats["requests"], c._ctx_text)))
    recs = [_rec(100_000, 500), _rec(9_000, 900, is_compaction=True), _rec(200_000, 3_000, 1_000)]
    got = []

    class _S:
        history = [{"role": "user", "content": "x"}]
        client = _Client()
        system_prompt = ""
        tools = []
        bridge = None
        last_recalled = 0

        def context_block(self, memory):
            return ""

        def build_messages(self, _):
            return list(self.history)

        def run(self, *a, **kw):
            cb = a[4]["on_usage"]
            for r in recs:
                cb(r)
                got.append((c._ctx_live, c._token_stats["requests"]))
            return {"ok": True, "call_records": recs, "usage": {"prompt_tokens": 309_000}}

    c._session = _S()
    done = []
    c._sigDone = SimpleNamespace(emit=lambda *a: done.append(a))
    c._apps_turn_start = c._panels_turn_start = lambda: None
    c._finish_turn_checkpoint = lambda turn_id: None
    base = dict(c._token_stats)
    t = threading.Thread(target=c._worker, args=("x", "m", "openai", "Agent", [], 5))
    t.start()
    t.join(20)
    app.processEvents()
    assert done == [("", False)]
    # 压缩摘要只计费，不当成上下文大小
    assert got == [(100_500, base["requests"] + 1), (100_500, base["requests"] + 2),
                   (202_000, base["requests"] + 3)]
    assert c._token_stats["input"] - base["input"] == 309_000
    assert c._token_stats["requests"] - base["requests"] == 3
    assert seen and seen[-1][2].startswith("202k")
    assert c._ctx_anchor["tokens"] == 202_000
