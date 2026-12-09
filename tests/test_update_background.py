# -*- coding: utf-8 -*-
"""更新流程（对齐 Claude 桌面版）：暂存落后时替换、后台下载失败不打扰、到期自动重启的门槛、清单总开关。"""

import time

import pytest

from houdini_agent.ui.mixins import updater_mixin as um
from houdini_agent.utils import updater as up


class _Sig:
    def __init__(self, fn):
        self.fn = fn

    def emit(self, *a):
        self.fn(*a)


class _Ctl(um.ControllerUpdaterMixin):
    def __init__(self):
        self._update_state = ""
        self._update_version = ""
        self._update_detail = ""
        self._update_progress = 0
        self._update_go = False
        self._update_force = False
        self._update_applying = False
        self._staged_update = None
        self._silent_checking = False
        self._auto_silent_update = True
        self._busy = False
        self.proceeded = 0
        self.toasts = []
        self.updateAvailableChanged = _Sig(lambda: None)
        self.toast = _Sig(self.toasts.append)
        self._sigUpdateState = _Sig(self._on_update_state)

    def tr(self, s):
        return s

    def _agent_busy(self):
        return self._busy

    def _proceed_update(self):
        self.proceeded += 1


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(um.sys, "frozen", True, raising=False)

    class _T:
        def __init__(self, target=None, args=(), daemon=None, **kw):
            self.t, self.a = target, args

        def start(self):
            self.t(*self.a)
    monkeypatch.setattr(um.threading, "Thread", _T)
    st = {"staged": None, "check": {}, "stage": {}, "stage_calls": []}
    monkeypatch.setattr(up, "get_staged_update", lambda: st["staged"])
    monkeypatch.setattr(up, "failed_update", lambda: None)
    monkeypatch.setattr(up, "check_update", lambda: dict(st["check"]))

    def _stage(progress_callback=None):
        st["stage_calls"].append(1)
        return dict(st["stage"])
    monkeypatch.setattr(up, "stage_update", _stage)
    return st


def test_newer_release_replaces_staged(env):
    env["staged"] = {"version": "2.1.9", "mode": "patch"}
    env["check"] = {"has_update": True, "remote_version": "2.1.10", "source": "manifest", "local_version": "2.1.8"}
    env["stage"] = {"success": True, "staged": {"version": "2.1.10", "mode": "patch"}}
    c = _Ctl()
    c._run_update_check(manual=False)
    assert env["stage_calls"] and c._update_state == "staged" and c._update_version == "2.1.10"


def test_staged_still_current_no_download(env):
    env["staged"] = {"version": "2.1.9", "mode": "patch"}
    env["check"] = {"has_update": True, "remote_version": "2.1.9", "source": "manifest", "local_version": "2.1.8"}
    c = _Ctl()
    c._run_update_check(manual=False)
    assert not env["stage_calls"] and c._update_state == "staged"


def test_failed_install_of_staged_shows_reason_not_restart(env, monkeypatch):
    """上次装暂存版本失败（例如文件被 UE 占用）：重启后显示原因和"重启以重试更新"，不再是"重启以更新"。"""
    env["staged"] = {"version": "2.1.9", "mode": "patch"}
    env["check"] = {"has_update": True, "remote_version": "2.1.9", "source": "manifest", "local_version": "2.1.8"}
    monkeypatch.setattr(up, "failed_update", lambda: {"version": "2.1.9", "reason": "文件正被 UnrealEditor 占用"})
    c = _Ctl()
    c._run_update_check(manual=False)
    assert not env["stage_calls"] and c._update_state == "failed"
    assert "UnrealEditor" in c._update_detail and c._update_version == "2.1.9"


def test_background_download_failure_is_silent(env):
    env["check"] = {"has_update": True, "remote_version": "2.1.9", "source": "manifest", "local_version": "2.1.8"}
    env["stage"] = {"success": False, "error": "timeout"}
    c = _Ctl()
    c._run_update_check(manual=False)
    assert c._update_state == "" and not c.toasts


def test_user_initiated_download_failure_is_shown(env):
    env["stage"] = {"success": False, "error": "timeout"}
    c = _Ctl()
    c._update_go = True
    c._download_update("2.1.9")
    assert c._update_state == "failed" and "timeout" in c._update_detail


def test_kill_switch_only_notifies(env):
    env["check"] = {"has_update": True, "remote_version": "2.1.9", "source": "manifest",
                    "local_version": "2.1.8", "auto_update": False}
    c = _Ctl()
    c._run_update_check(manual=False)
    assert not env["stage_calls"] and c._update_state == "available"
    assert c._update_auto_allowed is False


def test_auto_restart_gates(env, monkeypatch):
    monkeypatch.setattr(up, "can_apply_silently_on_exit", lambda st=None: True)
    c = _Ctl()
    c._update_state = "staged"
    old = time.time() - (um.AUTO_RESTART_HOURS + 1) * 3600
    c._staged_update = {"version": "2.1.9", "mode": "patch", "staged_at": old}
    monkeypatch.setattr(um, "_user_idle_seconds", lambda: 3600)
    c._busy = True
    c._maybe_auto_restart()
    assert c.proceeded == 0                      # Agent 在工作：延后
    c._busy = False
    monkeypatch.setattr(um, "_user_idle_seconds", lambda: 30)
    c._maybe_auto_restart()
    assert c.proceeded == 0                      # 用户在用电脑：延后
    monkeypatch.setattr(um, "_user_idle_seconds", lambda: 3600)
    c._staged_update["staged_at"] = time.time() - 3600
    c._maybe_auto_restart()
    assert c.proceeded == 0                      # 还没到期
    c._staged_update["staged_at"] = old
    c._maybe_auto_restart()
    assert c.proceeded == 1
    monkeypatch.setattr(up, "can_apply_silently_on_exit", lambda st=None: False)
    c._maybe_auto_restart()
    assert c.proceeded == 1                      # 需要 UAC 的安装包不自动重启
