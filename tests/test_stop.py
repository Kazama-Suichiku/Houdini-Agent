# -*- coding: utf-8 -*-
"""停止（对齐 Claude Code）：立即生效；保留已写出的文字；告诉模型被打断；工具行 / 卡片标成已停止。"""
import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_turn_guard import _ScriptedAgent
from houdini_agent.utils.ai_client_agent import AIClientAgentMixin as M


def _stop_after(agent, sec):
    threading.Timer(sec, agent._stop_event.set).start()


def _run(agent, max_iter=4):
    t0 = time.monotonic()
    res = agent.agent_loop_stream(
        messages=[{"role": "system", "content": "s"}, {"role": "user", "content": "做个地形"}],
        model="m", provider="openai", max_iterations=max_iter, enable_thinking=False,
        supports_vision=False, tools_override=[])
    return res, time.monotonic() - t0


class _SlowStream(_ScriptedAgent):
    """先吐一段文字，然后长时间没有数据（模型在想 / 网络卡住）。"""

    def chat_stream(self, **kwargs):
        yield {"type": "content", "content": "先看一下网络结构，"}
        time.sleep(5)
        yield {"type": "content", "content": "不该出现"}
        yield {"type": "done", "finish_reason": "stop", "usage": {}}


def test_stop_mid_stream_is_immediate_and_keeps_partial_text():
    a = _SlowStream([])
    _stop_after(a, 0.3)
    res, dt = _run(a)
    assert res["stopped"] and dt < 1.5
    msgs = res["new_messages"]
    assert msgs[-2] == {"role": "assistant", "content": "先看一下网络结构，"}
    assert msgs[-1] == {"role": "user", "content": M._INTERRUPT_MSG}


class _SlowTool(_ScriptedAgent):
    def _exec(self, tool_name, **kwargs):
        self.executed.append(tool_name)
        if tool_name == "slow":
            time.sleep(5)
        return {"success": True, "result": "ok"}


def _tc(i, name):
    return {"id": "c%d" % i, "type": "function", "function": {"name": name, "arguments": "{}"}}


def test_stop_during_tool_returns_at_once_and_tells_the_model():
    a = _SlowTool([{"tools": [_tc(0, "fast"), _tc(1, "slow"), _tc(2, "later")]}])
    _stop_after(a, 0.4)
    res, dt = _run(a)
    assert res["stopped"] and dt < 1.5
    tools = {m["tool_call_id"]: m["content"] for m in res["new_messages"] if m.get("role") == "tool"}
    assert tools["c0"] == "ok"                                              # 已完成：照常
    assert tools["c1"].startswith(M._TOOL_STOPPED_RUNNING)                  # 执行中被打断
    assert tools["c2"].startswith(M._TOOL_NOT_RUN)                          # 没来得及执行
    assert "later" not in a.executed
    assert res["new_messages"][-1] == {"role": "user", "content": M._INTERRUPT_TOOL_MSG}


def test_stop_before_first_byte():
    class _NoData(_ScriptedAgent):
        def chat_stream(self, **kwargs):
            time.sleep(5)
            yield {"type": "done", "finish_reason": "stop", "usage": {}}
    a = _NoData([])
    _stop_after(a, 0.3)
    res, dt = _run(a)
    assert res["stopped"] and dt < 1.5
    assert res["new_messages"][-1] == {"role": "user", "content": M._INTERRUPT_MSG}


def test_controller_marks_running_things_stopped():
    from PySide6.QtWidgets import QApplication
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    QApplication.instance() or QApplication([])
    c = Controller(ChatModel())
    c._blocks = [
        {"kind": "exec", "tools": [{"state": "ok", "name": "a"}, {"state": "run", "name": "b"}]},
        {"kind": "confirm", "cid": "c1", "state": "pending"},
        {"kind": "askq", "qid": "q1", "state": "answered"},
        {"kind": "meshy", "op": "img1", "done": False},
    ]
    c._exec_block = c._blocks[0]
    c._mark_stopped()
    assert [r["state"] for r in c._blocks[0]["tools"]] == ["ok", "stopped"]
    assert c._blocks[1]["state"] == "stopped" and c._blocks[2]["state"] == "answered"
    assert c._blocks[3]["done"] and c._blocks[3]["summary"] == "已停止"
    c._ui_meshy_progress('{"op": "img1", "progress": 80}')     # 迟到的进度不覆盖
    assert c._blocks[3]["summary"] == "已停止"


def test_tool_row_appears_while_arguments_stream():
    """对齐 Claude：模型写工具参数时过程组里就有这个工具的运行行；执行沿用同一行；
    参数写到一半就没下文的调用（被截断 / 停止）在回合结束时拿掉。不再出现参数 JSON 代码块。"""
    from PySide6.QtWidgets import QApplication
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    QApplication.instance() or QApplication([])
    c = Controller(ChatModel())
    c._blocks, c._exec_block, c._think_block = [], None, None
    c._streaming, c._streamed_rows = None, []
    c._ui_preview("glob_files", '{"pattern": "**/bld_te')
    c._ui_preview("glob_files", '{"pattern": "**/bld_tex_process.py", "path": "D:/Hou')
    rows = c._blocks[0]["tools"]
    assert len(rows) == 1 and rows[0]["state"] == "run" and rows[0]["arg"].startswith("D:/Hou")
    assert not any(b.get("kind") == "codepreview" for b in c._blocks)
    c._ui_tool_call("glob_files", "**/bld_tex_process.py")
    assert len(rows) == 1 and rows[0]["arg"] == "**/bld_tex_process.py"
    c._ui_tool_result("glob_files", True, "1 个文件")
    assert rows[0]["state"] == "ok"
    c._ui_preview("execute_python", '{"code": "import hou')     # 写到一半被截断，没有执行
    assert len(rows) == 2
    c._drop_unclaimed_rows()
    assert [r["name"] for r in rows] == ["glob_files"]


def test_stop_while_waiting_to_retry_rate_limit():
    """429 后等几秒再重试；等待期间按停止应立即结束，也不再发下一次请求。"""
    class _RateLimited(_ScriptedAgent):
        calls = 0

        def chat_stream(self, **kwargs):
            type(self).calls += 1
            yield {"type": "error", "error": "HTTP 429: rate limit"}
    a = _RateLimited([])
    _stop_after(a, 0.5)
    res, dt = _run(a)
    assert res["stopped"] and dt < 1.5
    assert _RateLimited.calls == 1


class _StreamingReads(_ScriptedAgent):
    """先生成两个只读调用，再停顿一会儿才生成一个写调用并结束输出。"""

    def __init__(self):
        super().__init__([])
        self.t_done = None
        self.started = {}
        self.ui = []
        self._round = 0

    def chat_stream(self, **kwargs):
        self._round += 1
        if self._round > 1:
            yield {"type": "content", "content": "好了"}
            yield {"type": "done", "finish_reason": "stop", "usage": {}}
            return
        yield {"type": "tool_call", "tool_call": _tc(0, "read_file")}
        yield {"type": "tool_call", "tool_call": _tc(1, "get_node_parameters")}
        time.sleep(0.4)
        yield {"type": "tool_call", "tool_call": _tc(2, "create_node")}
        yield {"type": "tool_call", "tool_call": _tc(3, "list_children")}
        self.t_done = time.monotonic()
        yield {"type": "done", "finish_reason": "tool_use", "usage": {}}

    def _exec(self, tool_name, **kwargs):
        self.started[tool_name] = time.monotonic()
        self.executed.append(tool_name)
        return {"success": True, "result": tool_name}


def test_safe_calls_start_while_model_is_still_streaming():
    a = _StreamingReads()
    res = a.agent_loop_stream(
        messages=[{"role": "system", "content": "s"}, {"role": "user", "content": "看看"}],
        model="m", provider="openai", max_iterations=3, enable_thinking=False,
        supports_vision=False, tools_override=[],
        on_tool_call=lambda n, args: a.ui.append(n))
    assert res["ok"]
    assert a.started["read_file"] < a.t_done and a.started["get_node_parameters"] < a.t_done   # 输出没结束就已在跑
    assert a.started["create_node"] >= a.t_done and a.started["list_children"] >= a.started["create_node"]
    assert a.executed.index("list_children") > a.executed.index("create_node")   # 时钟精度粗（Windows CI 约 16ms）时时刻可能相等
    assert a.ui == ["read_file", "get_node_parameters", "create_node", "list_children"]          # 界面顺序不乱
    tools = [m for m in res["new_messages"] if m.get("role") == "tool"]
    assert [m["tool_call_id"] for m in tools] == ["c0", "c1", "c2", "c3"]
    assert [m["content"] for m in tools] == ["read_file", "get_node_parameters", "create_node", "list_children"]
