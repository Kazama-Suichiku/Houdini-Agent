# -*- coding: utf-8 -*-
"""hagent update：按安装方式认出升级路线；已是最新 / 检查失败 / npm 升级的行为。"""
import sys

import pytest

from houdini_agent.cli import app, update
from houdini_agent.utils import updater


def _exe(d):
    d.mkdir(parents=True, exist_ok=True)
    (d / "hagent.exe").write_bytes(b"")
    return str(d / "hagent.exe")


def test_detect_install_channels(tmp_path, monkeypatch):
    monkeypatch.setenv("HAGENT_NPM_CACHE", str(tmp_path / "npmcache"))
    assert update.detect(exe=_exe(tmp_path / "npmcache" / "3.0.0"), frozen=True)[0] == "npm"
    assert update.detect(exe=_exe(tmp_path / "scoop" / "apps" / "hagent" / "current"), frozen=True)[0] == "scoop"
    desk = tmp_path / "Programs" / "Houdini Agent"
    _exe(desk)
    (desk / "Houdini Agent.exe").write_bytes(b"")
    assert update.detect(exe=str(desk / "hagent.exe"), frozen=True) == ("desktop", desk.resolve())
    assert update.detect(exe=_exe(tmp_path / "Programs" / "hagent"), frozen=True)[0] == "script"
    # Linux 独立包：<安装目录>/_internal 里跑源码，旁边有 python/
    pkg = tmp_path / "HoudiniAgent-CLI"
    (pkg / "python").mkdir(parents=True)
    (pkg / "_internal").mkdir()
    assert update.detect(frozen=False, root=pkg / "_internal") == ("script", pkg.resolve())
    assert update.detect(frozen=False, root=tmp_path / "repo")[0] == "source"


def _fake_check(monkeypatch, **r):
    base = {"has_update": False, "local_version": "3.0.0", "remote_version": "3.0.1", "release_notes": "", "error": ""}
    base.update(r)
    monkeypatch.setattr(updater, "check_update", lambda timeout=8.0: base)
    monkeypatch.setattr(updater, "get_local_version", lambda: "3.0.0")


def test_up_to_date_and_check_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(update, "detect", lambda: ("script", tmp_path))
    out = []
    _fake_check(monkeypatch)
    assert update.run(out.append) == 0 and "已是最新" in out[-1]
    _fake_check(monkeypatch, error="无法连接更新服务器")
    assert update.run(out.append) == 1 and "无法连接" in out[-1]


def test_npm_channel_installs_the_new_version(monkeypatch, tmp_path):
    monkeypatch.setattr(update, "detect", lambda: ("npm", tmp_path))
    _fake_check(monkeypatch, has_update=True)
    monkeypatch.delenv("HAGENT_LAUNCHER", raising=False)
    monkeypatch.setattr(update.shutil, "which", lambda name: "/usr/bin/npm" if name == "npm" else None)
    monkeypatch.setattr(update, "_npm_registry_version", lambda npm: "3.0.1")
    calls = []
    monkeypatch.setattr(update.subprocess, "call", lambda cmd, **k: calls.append(cmd) or 0)
    out = []
    assert update.run(out.append) == 0
    assert calls == [["/usr/bin/npm", "install", "-g", "houdini-agent@3.0.1"]] and "3.0.1" in out[-1]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 上等 hagent 退出再替换")
def test_windows_script_channel_waits_for_exit_in_new_window(monkeypatch, tmp_path):
    monkeypatch.setattr(update, "detect", lambda: ("script", tmp_path))
    monkeypatch.setattr(update, "fetch_info", lambda v, p: None)          # 没有补丁说明 → 完整更新
    _fake_check(monkeypatch, has_update=True)
    spawned = []
    monkeypatch.setattr(update.subprocess, "Popen", lambda cmd, **k: spawned.append((cmd, k)))
    out = []
    assert update.run(out.append) == 0
    cmd, kw = spawned[0]
    script = cmd[-1]
    assert "Wait-Process -Id %d" % __import__("os").getpid() in script
    assert "HAGENT_INSTALL_DIR" in script and str(tmp_path) in script and update.INSTALL_PS1 in script
    assert kw["creationflags"] & update.subprocess.CREATE_NEW_CONSOLE


def test_update_flag_alias(monkeypatch):
    seen = []
    monkeypatch.setattr(update, "run", lambda: seen.append(1) or 0)
    assert app.main(["--update"]) == 0 and app.main(["update"]) == 0 and seen == [1, 1]
