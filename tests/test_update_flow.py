# -*- coding: utf-8 -*-
"""应用更新：更新说明（What's new）、失败记录、控制器状态机与"忙碌时先询问"。"""
import json
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from houdini_agent.utils import updater as up


def test_whats_new_after_upgrade(monkeypatch):
    monkeypatch.setattr(up, "get_local_version", lambda: "2.1.8")
    assert up.whats_new() is None                    # 首次安装：只记下版本
    monkeypatch.setattr(up, "get_local_version", lambda: "2.2.0")
    up.remember_release_notes("2.2.0", "- 新的更新卡片\n- 修复")
    wn = up.whats_new()
    assert wn == {"version": "2.2.0", "notes": "- 新的更新卡片\n- 修复"}
    up.mark_whats_new_seen()
    assert up.whats_new() is None


def test_failed_update_record(monkeypatch):
    monkeypatch.setattr(up, "get_local_version", lambda: "2.1.8")
    up.record_update_failed("2.2.0", "没能启动")
    assert up.failed_update()["version"] == "2.2.0"
    monkeypatch.setattr(up, "get_local_version", lambda: "2.2.0")   # 之后装上了
    assert up.failed_update() is None


@pytest.fixture
def ctrl():
    from PySide6.QtWidgets import QApplication
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    QApplication.instance() or QApplication([])
    return Controller(ChatModel())


def test_state_machine(ctrl):
    ctrl._on_update_state("downloading", 40, "2.2.0")
    assert (ctrl.updateState, ctrl.updateVersion, ctrl.updateProgress) == ("downloading", "2.2.0", 40)
    ctrl._on_update_state("staged", 100, json.dumps({"version": "2.2.0"}))
    assert ctrl.updateState == "staged" and ctrl._staged_update == {"version": "2.2.0"}
    # 手动检查失败：回到检查前的状态，不丢已就绪的更新
    ctrl._update_prev = ("staged", "2.2.0", "")
    ctrl._on_update_state("check_error", 0, "网络不通")
    assert ctrl.updateState == "staged"
    ctrl._on_update_state("failed", 0, json.dumps({"version": "2.2.0", "reason": "新版本没能启动"}))
    assert ctrl.updateState == "failed" and ctrl.updateDetail == "新版本没能启动"
    ctrl._on_update_state("uptodate", 100, "2.2.0")
    assert ctrl.updateState == ""


def test_start_update_asks_when_agent_busy(ctrl, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    ctrl._set_update_state("staged", version="2.2.0")
    ctrl._running = True
    assert ctrl.startUpdate() == "busy"              # 前端弹窗：取消 / 等它完成 / 仍然更新
    assert ctrl.updateState == "staged"
    installed = []
    monkeypatch.setattr(ctrl, "_begin_install", lambda: installed.append(1))
    monkeypatch.setattr(up, "get_staged_update", lambda: {"version": "2.2.0"})
    ctrl.updateAfterTasks()                          # 等任务结束
    assert ctrl.updateState == "waiting" and not installed
    ctrl._running = False
    ctrl._try_install()
    assert installed == [1]
    ctrl._stop_update_timers()
