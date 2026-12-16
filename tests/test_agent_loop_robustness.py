# -*- coding: utf-8 -*-
"""主循环：查询缓存何时失效、坏参数不执行、工具异常不炸整轮；JSON 模式的重试与解析；save_as_hda 换节点后不碰旧节点。"""

import json
import types

import pytest

from houdini_agent.core.app_tools import houdini_extra as hx
from houdini_agent.utils.ai_client import AIClient

DONE = {"type": "done", "finish_reason": "stop", "usage": {}}


def _text(s):
    return {"type": "content", "content": s}


def _call(name, args, cid="t1"):
    return {"type": "tool_call", "tool_call": {"id": cid, "type": "function", "function": {
        "name": name, "arguments": args if isinstance(args, str) else json.dumps(args)}}}


class _Client(AIClient):
    def __init__(self, rounds, executor):
        super().__init__()
        self.rounds, self.requests = rounds, 0
        self.set_tool_executor(executor)
        self._stop_event.wait = lambda *_a: False      # 重试不真的等

    def chat_stream(self, **kw):
        r = self.rounds[min(self.requests, len(self.rounds) - 1)]
        self.requests += 1
        yield from r


def _run(rounds, executor):
    c = _Client(rounds, executor)
    return c.agent_loop_stream(messages=[{"role": "user", "content": "hi"}], model="gpt-x", provider="openai")


def _run_json(rounds, executor):
    c = _Client(rounds, executor)
    return c, c.agent_loop_json_mode(messages=[{"role": "user", "content": "hi"}], model="m", provider="custom")


QUERY = {"node_path": "/obj/a"}


@pytest.mark.parametrize("writer", ["set_parm_expression", "rename_node", "save_as_hda", "import_3d_asset"])
@pytest.mark.parametrize("same_batch", [False, True])
def test_scene_query_is_not_stale_after_any_write(writer, same_batch):
    state = {"v": 1}

    def ex(name, **_a):
        if name == writer:
            state["v"] += 1
        return {"success": True, "result": "v=%d" % state["v"]}

    first = [_call("get_node_parameters", QUERY), DONE]
    if same_batch:
        rounds = [first, [_call(writer, {"x": 1}, "a"), _call("get_node_parameters", QUERY, "b"), DONE]]
    else:
        rounds = [first, [_call(writer, {"x": 1}), DONE], [_call("get_node_parameters", QUERY), DONE]]
    hist = _run(rounds + [[_text("ok"), DONE]], ex)["tool_calls_history"]
    assert hist[-1]["result"]["result"] == "v=2"


def test_repeated_query_without_writes_is_still_cached():
    n = []

    def ex(name, **_a):
        n.append(name)
        return {"success": True, "result": "x"}

    _run([[_call("get_node_parameters", QUERY), DONE]] * 2 + [[_text("ok"), DONE]], ex)
    assert len(n) == 1


def test_failed_query_is_not_cached():
    res = iter([{"success": False, "error": "断开"}, {"success": True, "result": "good"}])
    hist = _run([[_call("get_node_parameters", QUERY), DONE]] * 2 + [[_text("ok"), DONE]],
                lambda name, **_a: next(res))["tool_calls_history"]
    assert hist[-1]["result"]["success"]


def test_type_error_inside_a_tool_becomes_a_failed_result():
    def ex(name, **_a):
        raise TypeError("int() argument must be a string")

    r = _run([[_call("create_node", {"a": 1}), DONE], [_text("ok"), DONE]], ex)
    assert r["ok"] and "int() argument" in r["tool_calls_history"][0]["result"]["error"]


@pytest.mark.parametrize("bad", ['{"code": "print(1)', '["a"]'])
def test_unparseable_arguments_are_reported_not_executed(bad):
    ran = []
    r = _run([[_call("execute_python", bad), DONE], [_text("ok"), DONE]], lambda name, **a: ran.append(a) or {})
    assert not ran
    assert "JSON" in r["tool_calls_history"][0]["result"]["error"]
    args = [tc["function"]["arguments"] for m in r["new_messages"] for tc in m.get("tool_calls") or []]
    assert args == ["{}"]           # 历史里必须是合法 JSON


def test_parse_tool_args():
    p = AIClient._parse_tool_args
    assert p("") == p(None) == p("null") == p("{}") == {}
    assert p('{"a": 1}{"a": 2}') == {"a": 1}
    assert p(json.dumps({"code": "﻿import bpy"})) == {"code": "import bpy"}
    assert p("{oops") is None


def test_json_mode_retries_after_server_error():
    c, r = _run_json([[_text("半截"), {"type": "error", "error": "HTTP 503 Service Unavailable"}],
                      [_text("真正的回复"), DONE]], lambda *_a, **_k: {})
    assert c.requests == 2 and r["ok"] and r["content"] == "真正的回复"


@pytest.mark.parametrize("code", [
    "if(@P.y<0.5 && @P.x>0) @Cd=1;", "#include <math.h>\nfor(;;){ if(1){ } }", "s = `chs('a')`;", "a,}",
])
@pytest.mark.parametrize("fmt", ["```json\n%s\n```", "先建节点：%s 然后看结果"])
def test_json_mode_keeps_code_intact(code, fmt):
    got = []
    body = json.dumps({"tool": "create_wrangle_node", "args": {"vex_code": code}})
    _run_json([[_text(fmt % body), DONE], [_text("ok"), DONE]],
              lambda name, **a: got.append((name, a)) or {"success": True, "result": ""})
    assert got == [("create_wrangle_node", {"vex_code": code})]


def test_json_mode_parser_edges():
    p = _Client([[DONE]], lambda *_a, **_k: {})._parse_json_tool_calls
    assert p('```json\n{"name": "a", "arguments": {"x": [1, 2,],},}\n```') == [{"name": "a", "arguments": {"x": [1, 2]}}]
    assert p('{"tool": "a", "args": {}} {"tool": "b", "args": {"k": {"n": 1}}}') == [
        {"name": "a", "arguments": {}}, {"name": "b", "arguments": {"k": {"n": 1}}}]
    assert p('普通文字 {x} 和 {"name": "只是数据"}') == []


class _Node:
    """createDigitalAsset 换掉原节点后，再碰原节点就抛错（和 Houdini 一致）。"""

    def __init__(self, path, tname):
        self._p, self._t, self.dead = path, tname, False

    def _alive(self):
        if self.dead:
            raise RuntimeError("ObjectWasDeleted")

    def path(self):
        self._alive()
        return self._p

    def type(self):
        self._alive()
        return types.SimpleNamespace(name=lambda: self._t,
                                     category=lambda: types.SimpleNamespace(name=lambda: "Sop"))

    def canCreateDigitalAsset(self):
        return True

    def inputs(self):
        return ()

    def createDigitalAsset(self, name, change_node_type, **_k):
        if not change_node_type:
            return None
        self.dead = True
        return _Node(self._p, name)


@pytest.mark.parametrize("install,tname", [(True, "me::t::1.0"), (False, "me::t::1.0")])
def test_save_as_hda_does_not_touch_the_replaced_node(tmp_path, install, tname):
    hou = types.SimpleNamespace(node=lambda p: _Node(p, "subnet"),
                                text=types.SimpleNamespace(expandString=lambda s: s))
    ns = {"hou": hou}
    exec(hx.hda_code({"node_path": "/obj/g/s", "collapse_nodes": [], "type_name": "me::t::1.0", "label": "",
                      "hda_path": str(tmp_path / "t.hda"), "version": "", "min_inputs": None, "max_inputs": None,
                      "install": install}), ns)
    assert ns["_result"]["type_name"] == tname and ns["_result"]["node"] == "/obj/g/s"
    assert ns["_result"]["category"] == "Sop" and ns["_result"]["installed"] is install
