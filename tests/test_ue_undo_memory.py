# -*- coding: utf-8 -*-
"""UE execute_python：不开撤销事务（不进撤销栈）；一次调用涨内存多时结束后回收（不需要 UE）。"""
import builtins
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
    fake.ScopedEditorTransaction = lambda *a: log.append("scoped")
    fake.log = fake.log_warning = lambda *a: None
    monkeypatch.setitem(sys.modules, "unreal", fake)
    from houdini_agent.plugins.unreal import ue_tools
    monkeypatch.setattr(ue_tools, "unreal", fake)
    monkeypatch.setattr(ue_tools, "_process_gb", lambda: mem[0])
    monkeypatch.setattr(ue_tools, "_free_commit_gb", lambda: 30.0)
    return ue_tools, log


def test_no_transaction_light_call(monkeypatch):
    mem = [10.0]
    t, log = _load(monkeypatch, mem)
    r = t.execute_python({"code": "x = 1"}, threading.Event())
    assert r["success"] and log == []


def test_heavy_call_collects(monkeypatch):
    mem = [10.0]
    t, log = _load(monkeypatch, mem)
    builtins._m = mem
    try:
        r = t.execute_python({"code": "import builtins\nbuiltins._m[0] = 14.0"}, threading.Event())
    finally:
        del builtins._m
    assert r["success"] and log == ["gc"]
    assert "涨了 4.0 GB" in r["result"]["memory_note"]


def test_error_reported_without_transaction(monkeypatch):
    mem = [10.0]
    t, log = _load(monkeypatch, mem)
    r = t.execute_python({"code": "raise ValueError('x')"}, threading.Event())
    assert not r["success"] and "ValueError" in r["error"] and log == []
