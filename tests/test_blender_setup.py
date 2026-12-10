# -*- coding: utf-8 -*-
"""Blender 配套插件：按用户实际用的 Blender 版本安装，而不是版本号最新的配置目录。"""
from pathlib import Path

from houdini_agent.core.app_tools import blender_setup as bs


def _fake_blender(root: Path, version: str) -> str:
    (root / version).mkdir(parents=True)
    exe = root / "blender.exe"
    exe.write_text("", encoding="utf-8")
    return str(exe)


def test_exe_version_from_resource_dir(tmp_path):
    assert bs.exe_version(_fake_blender(tmp_path / "b45", "4.5")) == "4.5"


def _setup(monkeypatch, tmp_path, blenders, prefs=()):
    monkeypatch.setattr(bs, "_uvx", lambda: "uvx")
    monkeypatch.setattr(bs, "find_blenders", lambda extra="": blenders)
    monkeypatch.setattr(bs, "config_base", lambda: tmp_path / "cfg")
    for v in prefs:
        (tmp_path / "cfg" / v / "config").mkdir(parents=True)
        (tmp_path / "cfg" / v / "config" / "userpref.blend").write_bytes(b"")
    installed, enabled = [], []

    def fake_install(addons_dir, uvx):
        installed.append(Path(addons_dir).parent.parent.name)
        return {"ok": True, "path": str(Path(addons_dir) / bs.ADDON_FILE)}
    monkeypatch.setattr(bs, "install_into", fake_install)
    monkeypatch.setattr(bs, "enable_headless", lambda exe: enabled.append(exe) or {"enabled": True, "already": []})
    return installed, enabled


def test_installs_for_running_blender_not_newest(monkeypatch, tmp_path):
    installed, enabled = _setup(monkeypatch, tmp_path, [
        {"exe": "D:/Blender/blender.exe", "version": "4.5", "running": True},
        {"exe": "C:/PF/Blender 5.1/blender.exe", "version": "5.1", "running": False},
    ], prefs=("4.5", "5.1"))
    r = bs.install()
    assert r["success"] and installed == ["4.5"] and enabled == []     # 运行中的不在后台改偏好
    assert "偏好设置" in r["result"] and "5.1" in r["result"]


def test_not_running_installs_all_and_enables_only_with_saved_prefs(monkeypatch, tmp_path):
    installed, enabled = _setup(monkeypatch, tmp_path, [
        {"exe": "a/blender.exe", "version": "4.5", "running": False},
        {"exe": "b/blender.exe", "version": "5.1", "running": False},
    ], prefs=("4.5",))
    r = bs.install()
    assert r["success"] and sorted(installed) == ["4.5", "5.1"] and enabled == ["a/blender.exe"]
    assert "还没保存过偏好设置" in r["result"]


def test_explicit_version_and_missing(monkeypatch, tmp_path):
    installed, _ = _setup(monkeypatch, tmp_path, [{"exe": "a/blender.exe", "version": "4.5", "running": True}])
    assert bs.install(version="5.1")["success"] is False
    assert bs.install(version="4.5")["success"] and installed == ["4.5"]
    monkeypatch.setattr(bs, "find_blenders", lambda extra="": [])
    assert "没找到 Blender" in bs.install()["error"]
