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


def _ctl(instances):
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    from PySide6.QtCore import Qt
    c = Controller(ChatModel())
    c._houdini_instances = instances
    calls = {"focus": [], "select": [], "confirm": [], "toasts": []}
    c._focus_node_now = lambda p: calls["focus"].append(p)
    c.selectHoudiniInstance = lambda v: calls["select"].append(v) or [
        i.update(active=str(i["port"]) == v) for i in instances]
    c._request_confirm = lambda title, body, fn: calls["confirm"].append((body, fn))
    c.toast.connect(calls["toasts"].append, Qt.DirectConnection)
    return c, calls


def test_node_in_current_hip_jumps_directly():
    c, calls = _ctl([{"port": 1, "active": True, "hip_path": "D:/scenes/a.hip"}])
    c.focusNode("/obj/geo1", r"D:\scenes\A.hip")     # 同一个文件：分隔符 / 大小写不同也算
    assert calls["focus"] == ["/obj/geo1"] and not calls["confirm"]


def test_node_in_other_open_instance_switches_to_it():
    inst = [{"port": 1, "active": True, "hip_path": "D:/scenes/a.hip"},
            {"port": 2, "active": False, "hip_path": "D:/scenes/b.hip"}]
    c, calls = _ctl(inst)
    c.focusNode("/obj/geo1", "D:/scenes/b.hip")
    assert calls["select"] == ["2"] and calls["focus"] == ["/obj/geo1"]


def test_node_in_closed_hip_asks_to_open_it(tmp_path):
    hip = tmp_path / "b.hip"
    hip.write_text("x")
    c, calls = _ctl([{"port": 1, "active": True, "hip_path": "D:/scenes/a.hip"}])
    c.focusNode("/obj/geo1", str(hip))
    assert not calls["focus"] and len(calls["confirm"]) == 1
    assert "b.hip" in calls["confirm"][0][0] and "a.hip" in calls["confirm"][0][0]


def test_node_in_missing_hip_only_explains(tmp_path):
    c, calls = _ctl([{"port": 1, "active": True, "hip_path": "D:/scenes/a.hip"}])
    c.focusNode("/obj/geo1", str(tmp_path / "gone.hip"))
    assert not calls["focus"] and not calls["confirm"]
    assert any("gone.hip" in t for t in calls["toasts"])


def test_reply_records_hip_and_follows_scene_switch():
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    c = Controller(ChatModel())
    c._houdini_instances = [{"port": 1, "active": True, "hip_path": "D:/scenes/a.hip"}]
    c._session = None
    c._start_run("hi", tools=None, max_iter=None)
    pay = c._model._items[c._ai_row]["payload"]
    assert pay["hip"] == "D:/scenes/a.hip"
    c._retarget_turn_hip({"hip_path": "D:/scenes/b.hip"})
    assert pay["hip"] == "D:/scenes/b.hip"
