# -*- coding: utf-8 -*-
"""流式响应的异常情形：中途断线不重发工具调用、流内报错、SSE 空格可选、空字段；以及错误分类。"""

import json

import pytest
import requests

from houdini_agent.utils.ai_client import AIClient


class _Resp:
    status_code = 200
    encoding = "utf-8"

    def __init__(self, parts):
        self.parts = parts

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def iter_content(self, **_k):
        for p in self.parts:
            if isinstance(p, Exception):
                raise p
            yield p


def _sse(obj, sep=" ", event=""):
    body = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return ((("event:%s%s\n" % (sep, event)) if event else "") + "data:%s%s\n\n" % (sep, body)).encode("utf-8")


def _delta(delta, fin=None):
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": fin}]}


def _tool(i, name, args):
    return _delta({"tool_calls": [{"index": i, "id": "c%d" % i, "function": {"name": name, "arguments": args}}]})


def _stream(monkeypatch, responses, anthropic=False):
    c = AIClient()
    c._retry_delay = 0
    posts = []

    def post(*_a, **_k):
        r = responses[min(len(posts), len(responses) - 1)]
        posts.append(1)
        if isinstance(r, Exception):
            raise r
        return _Resp(r)

    monkeypatch.setattr(c, "_http_session", type("S", (), {"post": staticmethod(post)})())
    monkeypatch.setattr(c, "_get_api_url", lambda *_a, **_k: "http://x")
    monkeypatch.setattr(c, "_is_anthropic_protocol", lambda *_a, **_k: anthropic)
    out = list(c.chat_stream(messages=[{"role": "user", "content": "x"}], model="m", provider="custom"))
    return len(posts), [o for o in out if o["type"] != "tool_args_delta"]


BROKEN = requests.exceptions.ChunkedEncodingError("Response ended prematurely")
FINISH = [_sse(_delta({}, "tool_calls")), _sse("[DONE]")]


@pytest.mark.parametrize("exc", [BROKEN, requests.exceptions.ConnectionError("Read timed out")])
def test_disconnect_after_a_tool_call_is_not_replayed(monkeypatch, exc):
    two = [_sse(_tool(0, "create_node", '{"a":1}')), _sse(_tool(1, "create_node", '{"a":2}'))]
    n, out = _stream(monkeypatch, [two + [exc], two + FINISH])
    assert n == 1 and [o["type"] for o in out] == ["tool_call", "error"]
    assert AIClient._classify_stream_error(out[-1]["error"], 1)["server_transient"]     # 外层会作废本轮后重试


def test_disconnect_before_any_output_is_retried(monkeypatch):
    ok = [_sse(_delta({"content": "这是一段足够长的正常回复内容"})), _sse("[DONE]")]
    n, out = _stream(monkeypatch, [[BROKEN], ok])
    assert n == 2 and [o["type"] for o in out] == ["content", "done"]


@pytest.mark.parametrize("err,want", [
    ({"message": "upstream overloaded", "code": 529}, "HTTP 529: upstream overloaded"),
    ({"message": "bad", "code": "server_error"}, "bad"),
    ("plain text", "plain text"),
])
def test_error_inside_a_200_stream_is_reported(monkeypatch, err, want):
    _n, out = _stream(monkeypatch, [[_sse({"error": err}), _sse("[DONE]")]])
    assert out == [{"type": "error", "error": want}]


def test_sse_without_space_after_colon(monkeypatch):
    _n, out = _stream(monkeypatch, [[_sse(_delta({"content": "你好"}), ""), _sse("[DONE]", "")]])
    assert [o.get("content") for o in out] == ["你好", None]
    events = [("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text"}}),
              ("content_block_delta", {"type": "content_block_delta", "index": 0,
                                       "delta": {"type": "text_delta", "text": "你好"}}),
              ("message_stop", {"type": "message_stop"})]
    _n, out = _stream(monkeypatch, [[_sse(d, "", e) for e, d in events]], anthropic=True)
    assert [o["type"] for o in out] == ["content", "done"] and out[0]["content"] == "你好"


def test_null_fields_are_tolerated(monkeypatch):
    _n, out = _stream(monkeypatch, [[_sse(_tool(0, "list_skills", None)), _sse(_tool(0, None, "{}")),
                                     _sse(_delta(None, "tool_calls")), _sse("[DONE]")]])
    assert [o["type"] for o in out] == ["tool_call", "done"]
    assert out[0]["tool_call"]["function"] == {"name": "list_skills", "arguments": "{}"}


@pytest.mark.parametrize("msg,kind", [
    ("Overloaded", "server_transient"),
    ("HTTP 429: Rate limit reached", "server_transient"),
    ("HTTP 400: prompt is too long: 210000 tokens > 200000 maximum", "context_exceeded"),
    ("HTTP 400: input length and `max_tokens` exceed context limit: 190000 + 64000 > 200000", "context_exceeded"),
])
def test_error_classification(msg, kind):
    assert AIClient._classify_stream_error(msg, 1)[kind]


def test_output_cap_error_does_not_compact_history():
    msg = "HTTP 400: max_tokens: 64000 > 32000, which is the maximum allowed number of output tokens"
    assert not AIClient._classify_stream_error(msg, 1)["context_exceeded"]
