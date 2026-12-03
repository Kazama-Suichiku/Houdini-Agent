# -*- coding: utf-8 -*-
"""execute_python namespace semantics: exec must use ONE namespace so
module-level assignments are visible inside functions defined by the code."""
import pytest

pytest.importorskip('PySide6')

from houdini_agent.utils.mcp.tools.exec_ops import ExecOpsMixin


class _Bare(ExecOpsMixin):
    """exercise execute_python without Houdini: hou is None short-circuit..."""
    pass


def _run(monkeypatch, code):
    import houdini_agent.utils.mcp.tools.exec_ops as eo
    monkeypatch.setattr(eo, "hou", object(), raising=False)
    m = _Bare()
    m._stop_event = None          # no stop requested
    ok, res = m.execute_python(code, timeout=10)
    return ok, res


def test_exec_single_namespace_def_sees_module_vars(monkeypatch):
    """The forest-session killer: `geo=...` at top, function body uses geo."""
    ok, res = _run(monkeypatch,
                   "geo = 42\n"
                   "def f():\n"
                   "    return geo\n"
                   "print(f())\n")
    assert ok, res.get("error")
    assert "42" in res["output"]


def test_exec_single_namespace_nested_closure(monkeypatch):
    ok, res = _run(monkeypatch,
                   "base = 10\n"
                   "def outer():\n"
                   "    x = 5\n"
                   "    def inner():\n"
                   "        return base + x\n"
                   "    return inner()\n"
                   "print(outer())\n")
    assert ok, res.get("error")
    assert "15" in res["output"]


def test_eval_expression_still_returns_value(monkeypatch):
    ok, res = _run(monkeypatch, "1 + 1")
    assert ok, res.get("error")
    assert res["return_value"] == "2"


def test_multiline_last_local_return_value(monkeypatch):
    ok, res = _run(monkeypatch, "a = 7\nb = a * 2")
    assert ok, res.get("error")
    assert res["return_value"] == "14"


def test_syntax_error_reports_clean_single_error(monkeypatch):
    ok, res = _run(monkeypatch, "def f(:\n    pass")
    assert not ok
    assert "SyntaxError" in res.get("error", "")
    # single traceback: no 'During handling ... another exception'
    assert "another exception" not in res.get("error", "")


def test_runtime_error_still_reports(monkeypatch):
    ok, res = _run(monkeypatch, "x = 1\nraise ValueError('boom')")
    assert not ok
    assert "ValueError" in res.get("error", "")
    assert "boom" in res.get("error", "")


def test_namespace_persists_between_calls(monkeypatch):
    """模型在上一段定义、下一段接着用（以前是 NameError 的头号来源）。"""
    import houdini_agent.utils.mcp.tools.exec_ops as eo
    monkeypatch.setattr(eo, "hou", object(), raising=False)
    m = _Bare()
    m._stop_event = None
    ok, res = m.execute_python("geo = 5\ndef twice(v):\n    return v * 2", timeout=10)
    assert ok, res.get("error")
    ok, res = m.execute_python("print(twice(geo))", timeout=10)
    assert ok and "10" in res["output"]
    ok, res = m.execute_python("for _i in range(1):\n    pass", timeout=10)
    assert ok and res["return_value"] is None          # 旧变量不当本次的返回值
    ok, res = m.execute_python("print(undefined_thing)", timeout=10)
    assert not ok and "重新定义" in res["error"]
    m.reset_python_namespace()
    ok, res = m.execute_python("print(geo)", timeout=10)
    assert not ok
