# -*- coding: utf-8 -*-
"""主线程忙 ≠ 连接断开：ping 在 socket 线程回答并带 main_lag / running_tool；
派发前等主线程空下来，超时后 ping 得通就报「忙」，ping 不通才报断开。"""

import time

import pytest

from houdini_agent.bridge import server


def test_ping_answers_without_main_thread_and_reports_running_tool(monkeypatch):
    monkeypatch.setitem(server._MAIN_TICK, "t", time.time() - 12.0)
    monkeypatch.setattr(server, "_INFLIGHT_INFO", {"name": "execute_python", "since": time.time() - 30})
    p = server._ping_info()
    assert p["status"] == "ok" and p["main_lag"] >= 12 and p["running_tool"] == "execute_python"
    assert p["running_for"] >= 30


def test_busy_rejection_names_running_tool(monkeypatch):
    monkeypatch.setattr(server, "_TOOL_INFLIGHT", server.threading.Semaphore(0))   # 已被占用
    monkeypatch.setattr(server, "_INFLIGHT_INFO", {"name": "capture_viewport", "since": time.time() - 8})
    r = server._execute_tool({"name": "get_node_parameters", "args": {}})
    assert r["busy"] and "capture_viewport" in r["error"]


pytest.importorskip("PySide6")


class FakeBridge:
    def __init__(self, pings):
        self.pings = list(pings)

    def ping(self):
        return self.pings.pop(0) if len(self.pings) > 1 else self.pings[0]


def _ctl(monkeypatch, bridge):
    from houdini_agent.ui.controller import ChatModel, Controller
    c = Controller(ChatModel())
    c._session = type("S", (), {"bridge": bridge})()
    monkeypatch.setattr(c, "_heal_bridge", lambda: False)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    return c


OK = {"status": "ok", "main_lag": 0.2}
BUSY = {"status": "ok", "main_lag": 40.0, "running_tool": "execute_python", "running_for": 41.0}


def test_wait_returns_when_main_thread_frees_up(monkeypatch):
    c = _ctl(monkeypatch, FakeBridge([BUSY, BUSY, OK]))
    state, p = c._wait_main_thread(c._session.bridge)
    assert state == "ok"


def test_wait_gives_up_as_busy_not_lost(monkeypatch):
    c = _ctl(monkeypatch, FakeBridge([BUSY]))
    monkeypatch.setattr(type(c), "MAIN_BUSY_WAIT", 0.0)
    state, p = c._wait_main_thread(c._session.bridge)
    assert state == "busy" and "execute_python" in c._busy_text(p)


def test_old_bridge_without_main_lag_counts_as_idle(monkeypatch):
    c = _ctl(monkeypatch, FakeBridge([{"status": "ok"}]))
    assert c._wait_main_thread(c._session.bridge)[0] == "ok"


def test_timeout_while_busy_is_reported_as_busy(monkeypatch):
    c = _ctl(monkeypatch, FakeBridge([BUSY]))
    r = c._after_bridge_error(TimeoutError("timed out"))
    assert r["busy"] and "不是断开" in r["error"]


def test_no_ping_is_lost(monkeypatch):
    from houdini_agent.ui.controller_shared import _BRIDGE_LOST_MSG
    c = _ctl(monkeypatch, FakeBridge([None]))
    assert c._after_bridge_error(TimeoutError("x"))["error"] == _BRIDGE_LOST_MSG
    assert c._wait_main_thread(c._session.bridge)[0] == "lost"
