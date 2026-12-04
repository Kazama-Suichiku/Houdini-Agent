# -*- coding: utf-8 -*-
"""开发者菜单：线程现场、卡顿看门狗、诊断信息、开发用路径。"""
import time

import pytest

pytest.importorskip("PySide6")


def test_thread_dump_marks_ui_thread_and_prunes(monkeypatch):
    from houdini_agent.utils import diagnostics as d
    text = d.thread_stacks("t")
    assert "← 界面线程" in text and "test_thread_dump_marks_ui_thread_and_prunes" in text
    monkeypatch.setattr(d, "KEEP_FILES", 2)
    for i in range(4):
        monkeypatch.setattr(d.time, "strftime", lambda fmt, *a, i=i: "x%d" % i if "%Y%m%d" in fmt else "now")
        d.write_dump("threads")
    assert sorted(p.name for p in d.diag_dir().glob("threads_*.txt")) == ["threads_x2.txt", "threads_x3.txt"]


def test_freeze_watchdog_records_a_stall_once(monkeypatch):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from houdini_agent.utils import diagnostics as d
    monkeypatch.setattr(d, "FREEZE_SECONDS", 0.5)
    hits = []
    wd = d.FreezeWatchdog(on_freeze=hits.append)
    time.sleep(2.6)                      # 界面线程不处理事件 = 卡住
    wd.stop()
    assert len(hits) == 1 and hits[0].name.startswith("freeze_")
    assert "界面线程" in hits[0].read_text(encoding="utf-8")
    app.processEvents()


def test_diagnostics_text_and_paths():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    c = Controller(ChatModel())
    c._houdini_instances = [{"port": 9876, "pid": 42, "houdini": "21.0", "hip_path": "D:/a.hip", "active": True}]
    text = c._diagnostics_text()
    assert "Houdini Agent" in text and "port 9876 pid 42" in text and "(active)" in text
    paths = c._dev_paths()
    assert {"data", "chat_log", "launcher_log", "tool_calls", "bridge_log", "config", "diagnostics"} <= set(paths)
