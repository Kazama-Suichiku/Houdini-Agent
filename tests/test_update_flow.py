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
    assert up.whats_new() == {"version": "2.2.0"}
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


def test_declined_install_stays_open_with_reason(ctrl, monkeypatch):
    """授权被拒绝：应用不退出，卡片上是具体原因，「查看原因」能拿到安装位置和日志。"""
    from PySide6.QtCore import QCoreApplication
    import time
    quits = []
    monkeypatch.setattr(ctrl, "_quit_for_update", lambda: quits.append(1))
    monkeypatch.setattr(up, "apply_staged_update", lambda st, relaunch=True: {"started": False, "error": "授权窗口里选了「否」"})
    ctrl._staged_update = {"version": "9.9.9", "mode": "installer"}
    ctrl._set_update_state("staged", version="9.9.9")
    ctrl._begin_install()
    end = time.time() + 10
    while ctrl.updateState != "failed" and time.time() < end:
        QCoreApplication.processEvents()
        time.sleep(0.01)
    assert ctrl.updateState == "failed" and not quits and not ctrl._update_applying
    info = ctrl.updateFailure()
    assert "选了「否」" in info["reason"] and info["to_version"] == "9.9.9" and info["app_dir"]


def test_effort_is_remembered_per_provider(ctrl, monkeypatch):
    """同名模型在订阅和中转上可选档位不同：各记各的；旧的只按模型名记的选择归到订阅。"""
    from PySide6.QtCore import QSettings
    from houdini_agent.utils import model_catalog as mc
    QSettings("HoudiniAI", "Assistant").setValue("reasoning_effort", json.dumps({"gpt-6-sol": "ultra", "claude-opus-5-5": "max"}))
    ctrl._effort_by_model = ctrl._load_effort_prefs()
    assert ctrl._effort_by_model == {"codex|gpt-6-sol": "ultra", "claude_sub|claude-opus-5-5": "max"}
    monkeypatch.setattr(mc, "_effort_index", lambda cache_path=None: {"gpt-6-sol": ["low", "high"]})
    ctrl._model_name = "gpt-6-sol"
    ctrl._provider = "codex"
    assert ctrl._current_effort() == "ultra" and [i["label"] for i in ctrl.effortItems()][-1] == "极限"
    ctrl._provider = "openai"
    assert ctrl._current_effort() == "auto"
    ctrl.setReasoningEffort("high")
    assert ctrl._current_effort() == "high"
    ctrl._provider = "codex"
    assert ctrl._current_effort() == "ultra"


def test_manual_context_limit_applies_to_subscription(ctrl):
    from houdini_agent.utils import context_overrides as co
    ctrl._provider, ctrl._model_name = "codex", "gpt-6.3-astra"
    assert ctrl._active_model_context() == 272000
    with open(co.file_path(), "w", encoding="utf-8") as f:
        json.dump({"codex": {"gpt-6.3-astra": "1005k"}}, f)
    assert ctrl._active_model_context() == 1005000


def test_context_limits_panel_lists_and_saves(ctrl, monkeypatch):
    """设置页「上下文上限」：列出能用的供应商的模型和默认值，改了马上按新值算。"""
    from houdini_agent.subscription import manager
    monkeypatch.setattr(ctrl, "_provider_ready", lambda k: k == "codex")
    monkeypatch.setattr(manager, "cached_models", lambda kind: ["gpt-6.3-astra", "gpt-5.5"])
    ctrl._provider, ctrl._model_name = "codex", "gpt-6.3-astra"
    data = ctrl.contextLimitItems()
    assert [g["key"] for g in data["groups"]] == ["codex"]
    rows = {r["model"]: r for r in data["groups"][0]["rows"]}
    assert rows["gpt-6.3-astra"] == {"model": "gpt-6.3-astra", "default": 272000, "override": 0}
    assert ctrl.setContextLimit("codex", "gpt-6.3-astra", "1m") == {"ok": True, "override": 1000000}
    assert ctrl._active_model_context() == 1000000
    assert ctrl.contextLimitItems()["groups"][0]["rows"][0]["override"] == 1000000
    bad = ctrl.setContextLimit("codex", "gpt-6.3-astra", "abc")
    assert bad["ok"] is False and "8k" in bad["error"]
    assert ctrl.setContextLimit("codex", "gpt-6.3-astra", "")["ok"] and ctrl._active_model_context() == 272000
