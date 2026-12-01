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
