# -*- coding: utf-8 -*-
"""OpenAI 直连走 Responses 接口：GPT-5.4 起 Chat Completions 带工具时不能推理（HTTP 400）。"""
import json

import pytest

from houdini_agent.utils import openai_responses as R
from houdini_agent.utils.ai_client import AIClient

TOOL = {"type": "function", "function": {"name": "create_node", "description": "d",
                                         "parameters": {"type": "object", "properties": {"a": {"type": "integer"}}}}}
USE_RESPONSES = ("Function tools with reasoning_effort are not supported for gpt-6.3-astra in "
                 "/v1/chat/completions. Please use /v1/responses instead.")


class _Resp:
    encoding = "utf-8"

    def __init__(self, events=(), status=200, error="", obj=None):
        self.status_code, self.events = status, events
        self.obj = obj if obj is not None else {"error": {"message": error}}
        self.text = json.dumps(self.obj)

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def json(self):
        return self.obj

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("HTTP %d" % self.status_code)

    def iter_content(self, **_k):
        for e in self.events:
            yield ("event: %s\ndata: %s\n\n" % (e.get("type"), json.dumps(e, ensure_ascii=False))).encode("utf-8")


def _client(monkeypatch, replies, url=None):
    c = AIClient()
    c._retry_delay = 0
    c._api_keys.update(openai="k", custom="k")
    monkeypatch.setattr(AIClient, "_RESPONSES_REQUIRED", set())
    monkeypatch.setattr(AIClient, "_NO_REASONING_SUMMARY", set())
    if url:
        c.set_custom_provider(url)
    posts, queue = [], list(replies)

    def post(u, json=None, **_k):
        posts.append((u, json))
        return queue.pop(0)

    monkeypatch.setattr(c, "_http_session", type("S", (), {"post": staticmethod(post)})())
    return c, posts


def _done(status="completed", **extra):
    return {"type": "response." + status, "response": {"status": status, "usage": {
        "input_tokens": 1000, "output_tokens": 50, "total_tokens": 1050,
        "input_tokens_details": {"cached_tokens": 600, "cache_write_tokens": 100},
        "output_tokens_details": {"reasoning_tokens": 20}}, **extra}}


REASONING = {"id": "rs_1", "type": "reasoning", "summary": [{"type": "summary_text", "text": "想"}],
             "encrypted_content": "ENC"}
CALLS = [
    {"type": "response.output_item.added", "output_index": 0, "item": {"type": "reasoning"}},
    {"type": "response.reasoning_summary_text.delta", "output_index": 0, "summary_index": 0, "delta": "想"},
    {"type": "response.output_item.done", "output_index": 0, "item": REASONING},
    {"type": "response.output_item.added", "output_index": 1, "item": {"type": "message"}},
    {"type": "response.output_text.delta", "output_index": 1, "delta": "先创建两个需要的节点看看效果。"},
    {"type": "response.output_item.added", "output_index": 2,
     "item": {"type": "function_call", "call_id": "c1", "name": "create_node", "arguments": ""}},
    {"type": "response.function_call_arguments.delta", "output_index": 2, "delta": '{"a"'},
    {"type": "response.function_call_arguments.delta", "output_index": 2, "delta": ":1}"},
    {"type": "response.output_item.done", "output_index": 2,
     "item": {"type": "function_call", "call_id": "c1", "name": "create_node", "arguments": '{"a":1}'}},
    # 没有参数增量，只在结束时一次给出
    {"type": "response.output_item.added", "output_index": 3,
     "item": {"type": "function_call", "call_id": "c2", "name": "create_node", "arguments": ""}},
    {"type": "response.output_item.done", "output_index": 3,
     "item": {"type": "function_call", "call_id": "c2", "name": "create_node", "arguments": '{"a":2}'}},
    _done(),
]
ANSWER = [{"type": "response.output_text.delta", "output_index": 0, "delta": "两个节点都建好了，可以继续。"}, _done()]


def _ask(c, provider="openai", model="gpt-6.3-astra", **kw):
    return list(c.chat_stream(messages=[{"role": "user", "content": "x"}], model=model, provider=provider,
                              tools=[TOOL], **kw))


def test_stream_with_reasoning_and_tools(monkeypatch):
    c, posts = _client(monkeypatch, [_Resp(CALLS)])
    c.set_reasoning("high")
    out = _ask(c)
    url, body = posts[0]
    assert url == "https://api.openai.com/v1/responses"
    assert body["reasoning"] == {"effort": "high", "summary": "auto"} and body["store"] is False
    assert body["tools"] == [{"type": "function", "strict": False, **TOOL["function"]}]
    assert not {"messages", "temperature", "reasoning_effort", "stream_options"} & set(body)
    calls = [o["tool_call"] for o in out if o["type"] == "tool_call"]
    assert [(t["id"], t["function"]["arguments"]) for t in calls] == [("c1", '{"a":1}'), ("c2", '{"a":2}')]
    assert "".join(o["content"] for o in out if o["type"] == "thinking") == "想"
    end = out[-1]
    assert end["type"] == "done" and end["finish_reason"] == "tool_calls"
    u = end["usage"]
    assert (u["prompt_tokens"], u["cache_hit_tokens"], u["cache_write_tokens"], u["cache_miss_tokens"],
            u["reasoning_tokens"]) == (1000, 600, 100, 300, 20)


def test_agent_loop_sends_reasoning_back(monkeypatch):
    c, posts = _client(monkeypatch, [_Resp(CALLS), _Resp(ANSWER)])
    ran = []
    c.set_tool_executor(lambda name, **kw: ran.append(kw) or {"success": True, "result": "ok"})
    res = c.agent_loop_auto(messages=[{"role": "system", "content": "sys"}, {"role": "user", "content": "建节点"}],
                            model="gpt-6.3-astra", provider="openai", tools_override=[TOOL], context_limit=200000)
    assert res["ok"] and ran == [{"a": 1}, {"a": 2}] and "都建好了" in res["final_content"]
    items = posts[1][1]["input"]
    assert [i.get("type") or i["role"] for i in items] == [
        "developer", "user", "reasoning", "assistant", "function_call", "function_call",
        "function_call_output", "function_call_output"]
    assert items[2] == REASONING
    assert items[3]["phase"] == "commentary"
    assert [i["call_id"] for i in items[4:]] == ["c1", "c2", "c1", "c2"]
    assert not any("_thinking_blocks" in m for m in res["new_messages"])


def test_relay_switches_when_told_to(monkeypatch):
    c, posts = _client(monkeypatch, [_Resp(status=400, error=USE_RESPONSES), _Resp(ANSWER), _Resp(ANSWER)],
                       url="https://relay.example.com/v1")
    assert _ask(c, "custom")[-1]["type"] == "done"
    assert _ask(c, "custom")[-1]["type"] == "done"
    assert [u.rsplit("/v1", 1)[1] for u, _b in posts] == ["/chat/completions", "/responses", "/responses"]


@pytest.mark.parametrize("url,path", [("https://api.openai.com/v1", "/responses"),
                                      ("https://relay.example.com/v1/responses", "/responses")])
def test_custom_endpoints_that_always_use_responses(monkeypatch, url, path):
    c, posts = _client(monkeypatch, [_Resp(ANSWER)], url=url)
    assert _ask(c, "custom")[-1]["type"] == "done"
    assert posts[0][0].endswith("/v1" + path)


def test_ordinary_relay_is_untouched(monkeypatch):
    c, posts = _client(monkeypatch, [_Resp(status=400, error="bad request")], url="https://relay.example.com/v1")
    assert _ask(c, "custom")[-1]["type"] == "error"
    assert len(posts) == 1 and "messages" in posts[0][1]


def test_unverified_org_drops_summary_only(monkeypatch):
    c, posts = _client(monkeypatch, [
        _Resp(status=400, error="Your organization must be verified to generate reasoning summaries."),
        _Resp(ANSWER)])
    c.set_reasoning("high")
    assert _ask(c)[-1]["type"] == "done"
    assert posts[1][1]["reasoning"] == {"effort": "high"}


def test_errors_and_cut_off_stream(monkeypatch):
    failed = {"type": "response.failed", "response": {"error": {"code": "server_error", "message": "boom"}}}
    c, _ = _client(monkeypatch, [_Resp([failed]), _Resp(ANSWER[:1]),
                                 _Resp([_done("incomplete", incomplete_details={"reason": "max_output_tokens"})])])
    err = _ask(c)[-1]
    assert err["type"] == "error" and AIClient._classify_stream_error(err["error"], 1)["server_transient"]
    err = _ask(c)[-1]
    assert err["type"] == "error" and AIClient._classify_stream_error(err["error"], 1)["server_transient"]
    assert _ask(c)[-1]["finish_reason"] == "length"


def test_non_stream_chat(monkeypatch):
    obj = {"status": "completed", "output": [REASONING, {"type": "message", "content": [
        {"type": "output_text", "text": "摘要"}]}], "usage": {"input_tokens": 10, "output_tokens": 5}}
    c, posts = _client(monkeypatch, [_Resp(obj=obj)])
    r = c.chat([{"role": "user", "content": "x"}], model="gpt-6.3-astra", provider="openai", max_tokens=500)
    assert r["ok"] and r["content"] == "摘要" and r["usage"]["prompt_tokens"] == 10
    assert posts[0][0].endswith("/v1/responses") and posts[0][1]["max_output_tokens"] == 500


def test_images_and_older_models():
    msgs = [{"role": "user", "content": [{"type": "text", "text": "看"},
                                         {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA"}}]}]
    p = R.to_payload({"model": "gpt-4.1", "messages": msgs, "temperature": 0.1}, True)
    assert p["input"][0]["content"] == [{"type": "input_text", "text": "看"},
                                        {"type": "input_image", "image_url": "data:image/png;base64,AA"}]
    assert p["temperature"] == 0.1 and "reasoning" not in p and "include" not in p
    assert R.is_reasoning("o4-mini") and R.is_reasoning("gpt-5.1") and not R.is_reasoning("gpt-5-chat-latest")
