# -*- coding: utf-8 -*-
"""工具调用观测（jsonl）：记录、统计、controller 自动埋点。"""

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from houdini_agent.core import tool_observability as obs


def test_record_and_summarize(tmp_path):
    obs.record("create_node", True, 120.0)
    obs.record("create_node", False, 300.0, "TypeError: bad parm")
    s = obs.summarize(lines=2)
    assert s["total"] == 2
    d = s["tools"]["create_node"]
    assert d["calls"] == 2 and d["fails"] == 1
    assert d["fail_rate"] == 0.5
    assert d["last_err"].startswith("TypeError")


def test_err_class_first_line_and_redaction():
    assert "\n" not in obs.err_class("line1\nline2")
    assert "..." in obs.err_class('path "C:/x/y" leaked')
    assert obs.err_class("") == ""


def test_fail_rate_ordering():
    obs.record("always_ok", True, 1.0)
    obs.record("always_fails", False, 2.0, "x")
    s = obs.summarize(lines=2)
    names = list(s["tools"])
    assert names[0] == "always_fails"


def test_controller_wrapper_records(qtbot=None):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from houdini_agent.ui_qml.controller import Controller, ChatModel
    ctl = Controller(ChatModel(), use_backend=False)
    ctl._tool_executor_inner = lambda name, **kw: {"success": name != "bad", "result": "x"}
    r = ctl._tool_executor("ok_tool")
    assert r["success"] is True
    s = obs.summarize(lines=1)
    assert s["tools"].get("ok_tool", {}).get("calls") == 1
