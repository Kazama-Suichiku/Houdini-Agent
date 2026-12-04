# -*- coding: utf-8 -*-
"""@ 补全：nodePaths 不在界面线程上等 Houdini；离线直接返回，在线时后台刷新后发 nodePathsChanged。"""
import threading
import time

import pytest

pytest.importorskip("PySide6")


def _ctl():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    return Controller(ChatModel())


def test_offline_returns_at_once_without_calling_houdini(monkeypatch):
    c = _ctl()
    c._houdini_instances = []
    called = []
    monkeypatch.setattr(c, "app_houdini_python", lambda *a, **k: called.append(1) or {"success": False})
    c._node_name_map = {"box1": "/obj/geo1/box1"}
    assert c.nodePaths() == ["/obj/geo1/box1"]
    time.sleep(0.05)
    assert not called


def test_online_refreshes_in_background_and_signals(monkeypatch):
    c = _ctl()
    c._houdini_instances = [{"port": 1}]
    gate, done = threading.Event(), threading.Event()

    def slow(code, timeout=None, undo_label=""):
        gate.wait(2)
        return {"success": True, "value": ["/obj/geo1", "/obj/geo1/box1", "/obj/cam1"]}

    monkeypatch.setattr(c, "app_houdini_python", slow)
    from PySide6.QtCore import Qt
    c.nodePathsChanged.connect(done.set, Qt.DirectConnection)
    c._node_name_map = {"box1": "/obj/geo1/box1"}
    t = time.monotonic()
    assert c.nodePaths() == ["/obj/geo1/box1"]          # 不等 Houdini
    assert time.monotonic() - t < 0.5
    gate.set()
    assert done.wait(2)
    assert c.nodePaths() == ["/obj/geo1/box1", "/obj/geo1", "/obj/cam1"]   # 对话里的在前，去重
