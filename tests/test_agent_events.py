# -*- coding: utf-8 -*-
"""agent_events：压缩、请求出错、清洗丢弃工具配对都要留下记录，出错时附当时的请求快照（不含图片）。"""

import json
import os
from pathlib import Path

from houdini_agent.utils import agent_events
from test_token_and_compression import _DummyContextClient, _long_round, _loop_agent


def _events():
    p = Path(os.environ["LOCALAPPDATA"]) / "HoudiniAgent" / "agent_events.log"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def test_compaction_is_logged():
    c = _DummyContextClient(summary_reply="checkpoint")
    msgs = [{"role": "system", "content": "sys"}] + _long_round(20, 2000)
    c._smart_compress_in_loop(msgs, context_limit=8000, model="m", provider="p")
    ev = [e for e in _events() if e["kind"] == "compaction"]
    assert ev and ev[-1]["reason"] == "auto" and ev[-1]["used_llm"] is True
    assert ev[-1]["after_tokens"] < ev[-1]["before_tokens"]


def test_request_error_dumps_request_without_images():
    agent = _loop_agent(["HTTP 400: bad request"])
    msgs = [{"role": "system", "content": "s"},
            {"role": "user", "content": [{"type": "text", "text": "看图"},
                                         {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]}]
    agent.agent_loop_stream(messages=msgs, model="m", provider="p", context_limit=200000,
                            tools_override=[], enable_thinking=False, supports_vision=True)
    ev = [e for e in _events() if e["kind"] == "request_error"]
    assert ev and ev[-1]["error_kind"] == "format_error" and ev[-1]["dump"]
    dump = json.loads(Path(ev[-1]["dump"]).read_text(encoding="utf-8"))
    assert dump["meta"]["error"].startswith("HTTP 400") and dump["message_count"] == 2
    assert "AAAA" not in json.dumps(dump) and dump["messages"][1]["content"][1]["omitted"]


def test_transient_error_logged_without_dump(monkeypatch):
    import time as _t
    monkeypatch.setattr(_t, "sleep", lambda s: None)
    agent = _loop_agent(["HTTP 503 Service Unavailable", "ok"])
    agent.agent_loop_stream(messages=[{"role": "system", "content": "s"}, {"role": "user", "content": "u"}],
                            model="m", provider="p", context_limit=200000, tools_override=[], enable_thinking=False)
    ev = [e for e in _events() if e["kind"] == "request_error"]
    assert ev[-1]["error_kind"] == "server_transient" and ev[-1]["dump"] == ""


def test_sanitize_drop_leaves_evidence():
    c = _DummyContextClient()
    tc = {"id": "a", "type": "function", "function": {"name": "x", "arguments": "{}"}}
    msgs = [{"role": "user", "content": "u"},
            {"role": "assistant", "content": "", "tool_calls": [tc]},
            {"role": "assistant", "content": "between"},
            {"role": "tool", "tool_call_id": "a", "content": "r"}]
    c._sanitize_working_messages(msgs)
    ev = [e for e in _events() if e["kind"] == "sanitize_dropped"]
    assert ev and ev[-1]["dropped_calls"][0]["ids"] == ["a"] and ev[-1]["dropped_calls"][0]["next_role"] == "assistant"
    assert json.loads(Path(ev[-1]["dump"]).read_text(encoding="utf-8"))["message_count"] == 4


def test_dumps_are_capped(monkeypatch):
    monkeypatch.setattr(agent_events, "MAX_DUMPS", 3)
    for i in range(6):
        agent_events.dump_request([{"role": "user", "content": str(i)}], kind="k%d" % i)
    d = Path(os.environ["LOCALAPPDATA"]) / "HoudiniAgent" / "debug_requests"
    assert len(list(d.glob("*.json"))) == 3
