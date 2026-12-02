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


def test_silent_but_listening_bridge_is_alive_not_lost(tmp_path, monkeypatch):
    """端口收连接但不回话（旧 Bridge 的 ping 排主线程、Houdini 在长 cook）：算在线且忙，不算断开。"""
    import json
    import socket
    from houdini_agent.bridge import client as bc
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)
    port = srv.getsockname()[1]
    (tmp_path / "HoudiniAgent" / "bridges").mkdir(parents=True)
    (tmp_path / "HoudiniAgent" / "bridges" / "123.json").write_text(
        json.dumps({"pid": 123, "port": port, "houdini": "21.0.440"}), encoding="utf-8")
    try:
        p = bc.BridgeClient(port=port).ping(timeout=0.3)
        assert p["status"] == "ok" and p["unresponsive"] and p["pid"] == 123
        with pytest.raises(bc.BridgeNoReplyError):
            bc.BridgeClient(port=port).request("execute_tool", timeout=0.3)
    finally:
        srv.close()
    assert bc.BridgeClient(port=port).ping(timeout=0.3) is None      # 端口关了才是断开


def test_ping_reports_bridge_rev():
    from houdini_agent.bridge.client import BRIDGE_REV
    assert server._ping_info()["bridge_rev"] == BRIDGE_REV


def test_stop_sets_flag_cancels_pdg_and_reports_running_tool(monkeypatch):
    import sys
    import types
    cancelled = []

    class Ctx:
        def __init__(self, name, cooking):
            self.name, self.cooking = name, cooking

        def cancelCook(self):
            cancelled.append(self.name)

    ctxs = {"topnet1": Ctx("topnet1", True), "idle": Ctx("idle", False)}
    fake = types.SimpleNamespace(GraphContext=types.SimpleNamespace(
        names=lambda: list(ctxs), byName=lambda n: ctxs[n]))
    monkeypatch.setitem(sys.modules, "pdg", fake)
    monkeypatch.setattr(server, "_INFLIGHT_INFO", {"name": "execute_python", "since": time.time()})
    server._STOP.clear()
    r = server._stop_running()
    for _ in range(100):
        if cancelled:
            break
        time.sleep(0.01)
    assert server._STOP.is_set() and cancelled == ["topnet1"]
    assert r == {"running_tool": "execute_python", "cancelled_pdg": ["topnet1"]}
    server._STOP.clear()


def test_execute_python_watchdog_fires_stop(monkeypatch):
    fired = []
    monkeypatch.setattr(server, "_TOOL_INFLIGHT", server.threading.Semaphore(1))
    monkeypatch.setattr(server, "_stop_running", lambda reason="": fired.append(reason))
    monkeypatch.setattr(server, "_main_thread", lambda fn: (time.sleep(0.1), {"success": True})[1])
    timers = []
    real = server.threading.Timer

    def timer(t, fn, kwargs=None):
        timers.append(t)
        return real(0.01, fn, kwargs=kwargs)
    monkeypatch.setattr(server.threading, "Timer", timer)
    server._execute_tool({"name": "execute_python", "args": {"code": "x", "timeout": 50}})
    assert timers == [51.0] and fired == ["execute_python 超时"]


pytest.importorskip("PySide6")


class FakeBridge:
    def __init__(self, pings):
        self.pings = list(pings)

    def ping(self):
        return self.pings.pop(0) if len(self.pings) > 1 else self.pings[0]


def _ctl(monkeypatch, bridge):
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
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


SILENT = {"status": "ok", "unresponsive": True, "port": 45180, "pid": 7, "main_lag": None}


def test_silent_houdini_waits_and_reports_busy(monkeypatch):
    c = _ctl(monkeypatch, FakeBridge([SILENT, SILENT, OK]))
    assert c._wait_main_thread(c._session.bridge)[0] == "ok"
    c = _ctl(monkeypatch, FakeBridge([SILENT]))
    monkeypatch.setattr(type(c), "MAIN_BUSY_WAIT", 0.0)
    assert c._wait_main_thread(c._session.bridge)[0] == "busy"
    r = c._after_bridge_error(TimeoutError("x"))
    assert r["busy"] and "不是断开" in r["error"]
    c._turn_bridge_target = {"port": 45180, "pid": 7, "hip_path": "C:/a.hip", "hip_name": "a.hip"}
    assert c._probe_current_bridge_target()["hip_path"] == "C:/a.hip"   # 仍是锁定的那个场景


def test_old_bridge_rev_warns_once(monkeypatch):
    c = _ctl(monkeypatch, FakeBridge([OK]))
    seen = []
    c.toast.connect(seen.append)
    c._check_bridge_rev({"pid": 9})
    c._check_bridge_rev({"pid": 9})
    assert len(seen) == 1 and "重启" in seen[0]


def test_session_stop_reaches_houdini(monkeypatch):
    from houdini_agent.ui.bridge_session import BridgeAgentSession
    sent = []
    s = BridgeAgentSession.__new__(BridgeAgentSession)
    s.client = type("C", (), {"request_stop": lambda self: sent.append("app")})()
    s.bridge = type("B", (), {"stop": lambda self: sent.append("houdini")})()
    s.stop()
    for _ in range(50):
        if "houdini" in sent:
            break
        time.sleep(0.01)
    assert sent == ["app", "houdini"]
