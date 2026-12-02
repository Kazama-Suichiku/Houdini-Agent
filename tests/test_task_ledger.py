# -*- coding: utf-8 -*-
"""任务台账（task_ledger）：压缩/重启后长任务状态不丢。"""

import os

from houdini_agent.core import task_ledger

_HIP = "C:/proj/_test_ledger_scene.hip"


def setup_function(fn):
    task_ledger.reset(_HIP)


def teardown_function(fn):
    task_ledger.reset(_HIP)


def test_record_and_reflect_deletions():
    task_ledger.record(_HIP, {
        "created": [{"path": "/obj/box1", "type": "geometry"}], "deleted": []}, "create_node")
    task_ledger.record(_HIP, {
        "created": [], "deleted": [{"path": "/obj/box1", "type": "geometry"}]}, "delete_node")
    data = task_ledger.load(_HIP)
    assert data["created"] == []          # 已删的从 created 里移除
    assert data["turns"] == 2


def test_summary_and_reset():
    task_ledger.record(_HIP, {
        "created": [{"path": "/obj/t1", "type": "geometry"}], "deleted": []}, "create_node")
    s = task_ledger.summary(_HIP)
    assert "/obj/t1" in s and "[场景台账]" in s
    task_ledger.reset(_HIP)
    assert task_ledger.summary(_HIP) == ""


def test_per_hip_isolation():
    other = "C:/proj/_other.hip"
    try:
        task_ledger.record(_HIP, {
            "created": [{"path": "/obj/a", "type": "geo"}], "deleted": []}, "t")
        assert task_ledger.summary(other) == ""
    finally:
        task_ledger.reset(other)


def test_controller_state_summary_includes_ledger(qtbot=None):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    ctl = Controller(ChatModel())
    ctl._houdini_instances = [{"active": True, "hip_path": _HIP}]
    task_ledger.record(_HIP, {
        "created": [{"path": "/obj/led_node", "type": "geometry"}], "deleted": []}, "t")
    try:
        state = ctl._active_task_state_summary()
        assert "[场景台账]" in state and "/obj/led_node" in state
    finally:
        task_ledger.reset(_HIP)
