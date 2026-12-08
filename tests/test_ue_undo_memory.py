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
    fake.UnrealEditorSubsystem = object          # 没有辅助插件：编辑器世界从子系统取，不追踪新建的 actor
    fake.get_editor_subsystem = lambda cls: types.SimpleNamespace(get_editor_world=lambda: "editor-world")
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


def test_static_functions_left_in_globals_are_detached(monkeypatch):
    """UE 5.7：unreal.SomeLibrary.func 这种静态函数对象活过这次调用，下一次 Python 垃圾回收会让 UE 崩溃 → 调用结束时换成等价函数。"""
    mem = [10.0]
    t, _ = _load(monkeypatch, mem)

    class _Lib:
        @staticmethod
        def version(x=0):
            return "5.7+%d" % x

    # 和 UE 的静态函数对象同名的类型（__self__ 是类，__name__ 是函数名）
    Static = type(t._UE_STATIC_FN, (), {"__init__": lambda s, o, n: (setattr(s, "__self__", o), setattr(s, "__name__", n)) and None,
                                         "__call__": lambda s, *a, **k: getattr(s.__self__, s.__name__)(*a, **k)})
    g = {"f": Static(_Lib, "version"), "fs": [Static(_Lib, "version"), 3], "d": {"k": Static(_Lib, "version")},
         "tup": (Static(_Lib, "version"),), "keep": 1}
    exec("def helper(fn=f):\n    return fn(2)\n", g)
    t._detach_static_fns(g)
    leftover = [v for v in [g["f"], *g["fs"], g["d"]["k"], *g["tup"], *g["helper"].__defaults__] if type(v).__name__ == t._UE_STATIC_FN]
    assert not leftover
    assert g["f"](1) == "5.7+1" and g["fs"][0]() == "5.7+0" and g["fs"][1] == 3 and g["helper"]() == "5.7+2"
    assert g["f"].__name__ == "version" and g["keep"] == 1
