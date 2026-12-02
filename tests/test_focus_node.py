# -*- coding: utf-8 -*-
"""点击节点路径定位：经 Bridge 在 Houdini 里选中节点并让网络编辑器跳过去（独立程序是唯一形态）。"""
import threading
import types

import pytest

pytest.importorskip("PySide6")


class _Ed:
    def __init__(self):
        self.path = None
        self.homed = False

    def cd(self, p):
        self.path = p

    def homeToSelection(self):
        self.homed = True


def _fake_hou(ed, nodes):
    class _N:
        def __init__(self, p):
            self._p = p
            self.current = False

        def path(self):
            return self._p

        def parent(self):
            return _N(self._p.rsplit("/", 1)[0] or "/")

        def setCurrent(self, on, clear_all_selected=False):
            self.current = on

    desk = types.SimpleNamespace(paneTabOfType=lambda t: ed)
    return types.SimpleNamespace(
        node=lambda p: _N(p) if p in nodes else None,
        ui=types.SimpleNamespace(curDesktop=lambda: desk),
        paneTabType=types.SimpleNamespace(NetworkEditor="NetworkEditor"),
    )


def _run(path, nodes):
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    c = Controller(ChatModel())
    ed = _Ed()
    toasts = []
    from PySide6.QtCore import Qt
    c.toast.connect(toasts.append, Qt.DirectConnection)
    done = threading.Event()

    def fake_exec(code, timeout=None, undo_label=""):
        g = {"hou": _fake_hou(ed, nodes), "_result": None}
        exec(code, g)
        done.set()
        return {"success": True, "value": g["_result"], "stdout": "", "error": ""}

    c.app_houdini_python = fake_exec
    c.focusNode(path)
    assert done.wait(5)
    for _ in range(50):          # 结果在工作线程里处理，toast 稍后才发
        if toasts or ed.homed:
            break
        threading.Event().wait(0.02)
    return ed, toasts


def test_focus_existing_node_jumps_network_editor():
    ed, toasts = _run("/obj/CAM_VILLAGE", {"/obj/CAM_VILLAGE"})
    assert ed.path == "/obj" and ed.homed
    assert not toasts


def test_focus_missing_node_reports_it():
    ed, toasts = _run("/obj/nope", set())
    assert ed.path is None
    assert any("/obj/nope" in t for t in toasts)
