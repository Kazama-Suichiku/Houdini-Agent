# -*- coding: utf-8 -*-
"""run_subagent：工具集过滤 / 禁止嵌套 / Ask 模式拒绝 general / 并行 tasks / 停止传播。"""
import sys
import threading
import time
import types

import pytest

from houdini_agent.core.app_tools import subagent as sa


def _schema(name):
    return {"type": "function", "function": {"name": name, "description": name,
                                             "parameters": {"type": "object", "properties": {}}}}


ALL_TOOLS = [_schema(n) for n in (
    "get_node_parameters", "create_node", "execute_python", "run_subagent", "read_file",
    "glob_files", "run_skill", "mcp__srv__do", "write_file", "web_search", "capture_viewport")]


class ParentClient:
    def __init__(self):
        self._stop_event = threading.Event()
        self._api_keys = {"openai": "k1", "custom": "ck"}
        self._CUSTOM_API_URL = "https://custom.example/v1"
        self._CUSTOM_ANTHROPIC_PROTOCOL = True
        self._REASONING_EFFORT = "high"

    def is_stop_requested(self):
        return self._stop_event.is_set()


class FakeCtx:
    def __init__(self, mode="Agent"):
        self.app_session = types.SimpleNamespace(client=ParentClient(), tools=list(ALL_TOOLS))
        self.mode = mode
        self.calls = []

    def app_model_info(self):
        return {"model": "m1", "provider": "custom", "context_limit": 64000,
                "supports_vision": True, "think_tags": True, "mode": self.mode}

    def app_run_tool(self, name, **kw):
        self.calls.append((name, kw))
        return {"success": True, "result": "ran %s" % name}

    def app_stop_requested(self):
        return self.app_session.client.is_stop_requested()


class FakeClient:
    instances = []
    script = None

    def __init__(self, api_key=None):
        self._api_keys = {}
        self._stop_event = threading.Event()
        self.executor = None
        FakeClient.instances.append(self)

    def set_tool_executor(self, fn):
        self.executor = fn

    def agent_loop_auto(self, messages, model, provider, **kw):
        self.messages, self.model, self.provider, self.kw = messages, model, provider, kw
        return FakeClient.script(self, kw)


def _ok(text="报告", iterations=2):
    return {"ok": True, "content": text, "final_content": text, "iterations": iterations,
            "usage": {"total_tokens": 1234}}


@pytest.fixture
def fake_client(monkeypatch):
    mod = types.ModuleType("houdini_agent.utils.ai_client")
    mod.AIClient = FakeClient
    monkeypatch.setitem(sys.modules, "houdini_agent.utils.ai_client", mod)
    FakeClient.instances = []
    FakeClient.script = lambda self, kw: _ok()
    return FakeClient


def _names(tools):
    return {t["function"]["name"] for t in tools}


def test_filter_explore_is_readonly_and_no_nesting():
    ex = _names(sa.filter_tools(ALL_TOOLS, "explore", supports_vision=True))
    assert {"get_node_parameters", "read_file", "glob_files", "run_skill", "web_search"} <= ex
    assert not ex & {"create_node", "execute_python", "run_subagent", "mcp__srv__do", "write_file"}
    gen = _names(sa.filter_tools(ALL_TOOLS, "general"))
    assert "run_subagent" not in gen
    assert {"create_node", "execute_python", "mcp__srv__do", "write_file"} <= gen
    assert "capture_viewport" not in _names(sa.filter_tools(ALL_TOOLS, "general", supports_vision=False))


def test_explore_run_routes_tools_and_copies_config(fake_client):
    ctx = FakeCtx()
    seen = {}

    def script(self, kw):
        seen["tools"] = _names(kw["tools_override"])
        seen["read"] = self.executor("read_file", path="a.txt")
        seen["write"] = self.executor("create_node", type="box")
        seen["nest"] = self.executor("run_subagent", prompt="x")
        return _ok("找到 /obj/geo1/box1", iterations=3)

    fake_client.script = script
    r = sa.handle(ctx, "run_subagent", {"prompt": "查一下 box", "subagent_type": "explore"})
    assert r["success"] is True
    assert "/obj/geo1/box1" in r["result"] and "3 轮" in r["result"] and "1234 tokens" in r["result"]
    assert "run_subagent" not in seen["tools"] and "create_node" not in seen["tools"]
    assert seen["read"]["success"] and not seen["write"]["success"] and not seen["nest"]["success"]
    assert ctx.calls == [("read_file", {"path": "a.txt"})]
    c = fake_client.instances[0]
    assert c._stop_event is ctx.app_session.client._stop_event
    assert c._api_keys == {"openai": "k1", "custom": "ck"}
    assert c._CUSTOM_API_URL == "https://custom.example/v1" and c._CUSTOM_ANTHROPIC_PROTOCOL is True
    assert c._REASONING_EFFORT == "high"
    assert c.model == "m1" and c.provider == "custom"
    assert c.kw["max_iterations"] == 40 and c.kw["context_limit"] == 64000
    assert "子代理" in c.messages[0]["content"] and c.messages[1]["content"] == "查一下 box"


def test_general_rejected_in_ask_and_plan(fake_client):
    for mode in ("Ask", "Plan"):
        r = sa.handle(FakeCtx(mode=mode), "run_subagent", {"prompt": "改场景", "subagent_type": "general"})
        assert r["success"] is False and mode in r["error"]
    assert fake_client.instances == []
    r = sa.handle(FakeCtx(mode="Ask"), "run_subagent", {"prompt": "只读", "subagent_type": "explore"})
    assert r["success"] is True


def test_general_gets_write_tools_and_80_iterations(fake_client):
    ctx = FakeCtx()
    fake_client.script = lambda self, kw: (self.executor("create_node", type="box"), _ok())[1]
    r = sa.handle(ctx, "run_subagent", {"prompt": "建个 box", "subagent_type": "general"})
    assert r["success"]
    assert fake_client.instances[0].kw["max_iterations"] == 80
    assert ctx.calls == [("create_node", {"type": "box"})]


def test_nested_handle_rejected_inside_subagent_thread(fake_client):
    ctx = FakeCtx()
    inner = {}
    fake_client.script = lambda self, kw: (inner.setdefault(
        "r", sa.handle(ctx, "run_subagent", {"prompt": "x"})), _ok())[1]
    sa.handle(ctx, "run_subagent", {"prompt": "outer"})
    assert inner["r"]["success"] is False and "嵌套" in inner["r"]["error"]


def test_parallel_tasks(fake_client):
    ctx = FakeCtx()
    threads = set()

    def script(self, kw):
        threads.add(threading.current_thread().name)
        time.sleep(0.4)
        return _ok("结果:" + self.messages[1]["content"][-2:])

    fake_client.script = script
    t0 = time.monotonic()
    r = sa.handle(ctx, "run_subagent", {"prompt": "共享背景", "subagent_type": "general",
                                        "tasks": ["任务A1", "任务B2", "任务C3", "任务D4", "任务E5"]})
    elapsed = time.monotonic() - t0
    assert r["success"]
    assert len(fake_client.instances) == 4          # 上限 4
    assert elapsed < 1.2                            # 并行而非串行（4×0.4=1.6s）
    assert len(threads) == 4
    for c in fake_client.instances:                 # tasks 一律 explore
        assert c.kw["max_iterations"] == 40
        assert "create_node" not in _names(c.kw["tools_override"])
        assert c.messages[1]["content"].startswith("共享背景")
    assert "子任务 1" in r["result"] and "子任务 4" in r["result"] and "E5" not in r["result"]


def test_stop_propagates_to_subagents(fake_client):
    ctx = FakeCtx()

    def script(self, kw):
        # 子代理 loop 观察到的是父会话的停止事件
        assert self._stop_event.wait(3)
        blocked = self.executor("read_file", path="x")
        return {"ok": False, "error": "用户停止了请求", "content": "", "final_content": "",
                "iterations": 1, "blocked": blocked}

    fake_client.script = script
    threading.Timer(0.2, ctx.app_session.client._stop_event.set).start()
    r = sa.handle(ctx, "run_subagent", {"prompt": "长任务"})
    assert r["success"] is False and "停止" in r["result"]
    assert ctx.calls == []                          # 停止后不再执行工具
    # 已停止时直接拒绝新子代理
    r2 = sa.handle(ctx, "run_subagent", {"prompt": "再来"})
    assert r2["success"] is False and len(fake_client.instances) == 1


def test_result_truncated(fake_client):
    fake_client.script = lambda self, kw: _ok("长" * 20000)
    r = sa.handle(FakeCtx(), "run_subagent", {"prompt": "x"})
    assert len(r["result"]) < 12500 and "截断" in r["result"]


def test_not_my_tool_and_bad_args():
    assert sa.handle(FakeCtx(), "read_file", {}) is None
    assert sa.handle(FakeCtx(), "run_subagent", {})["success"] is False
    assert sa.handle(FakeCtx(), "run_subagent", {"prompt": "x", "subagent_type": "bogus"})["success"] is False
