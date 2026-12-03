# -*- coding: utf-8 -*-
"""UE execute_python：撤销事务按内存增长决定保留还是丢弃（不需要 UE）。"""
import sys
import threading
import types


def _load(monkeypatch, mem):
    log = []
    fake = types.ModuleType("unreal")
    fake.SystemLibrary = types.SimpleNamespace(
        begin_transaction=lambda *a: log.append("begin") or 0,
        end_transaction=lambda: log.append("end") or 1,
        cancel_transaction=lambda i: log.append("cancel"),
        collect_garbage=lambda: (log.append("gc"), mem.__setitem__(0, 10.0)))
    fake.log = fake.log_warning = lambda *a: None
    monkeypatch.setitem(sys.modules, "unreal", fake)
    from houdini_agent.plugins.unreal import ue_tools
    monkeypatch.setattr(ue_tools, "unreal", fake)
    monkeypatch.setattr(ue_tools, "_process_gb", lambda: mem[0])
    monkeypatch.setattr(ue_tools, "_free_commit_gb", lambda: 30.0)
    return ue_tools, log


def test_light_call_keeps_undo(monkeypatch):
    mem = [10.0]
    t, log = _load(monkeypatch, mem)
    r = t.execute_python({"code": "x = 1"}, threading.Event())
    assert r["success"] and log == ["begin", "end"]


def test_heavy_call_drops_undo_and_collects(monkeypatch):
    mem = [10.0]
    t, log = _load(monkeypatch, mem)
    code = "import builtins\nbuiltins._m[0] = 14.0"
    import builtins
    builtins._m = mem
    try:
        r = t.execute_python({"code": code}, threading.Event())
    finally:
        del builtins._m
    assert r["success"] and log == ["begin", "cancel", "gc"]
    assert "撤销记录已丢弃" in r["result"]["memory_note"]


def test_error_still_closes_transaction(monkeypatch):
    mem = [10.0]
    t, log = _load(monkeypatch, mem)
    r = t.execute_python({"code": "raise ValueError('x')"}, threading.Event())
    assert not r["success"] and log == ["begin", "end"]
