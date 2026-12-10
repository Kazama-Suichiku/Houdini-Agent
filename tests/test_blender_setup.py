# -*- coding: utf-8 -*-
"""Blender 配套插件自动部署：按每个 Blender 版本放插件 + 启动脚本，连接器停用时清掉。"""
from pathlib import Path

from houdini_agent.core.app_tools import blender_setup as bs


def _fake_blender(root: Path, version: str) -> str:
    (root / version).mkdir(parents=True)
    exe = root / "blender.exe"
    exe.write_text("", encoding="utf-8")
    return str(exe)


def test_exe_version_from_resource_dir(tmp_path):
    assert bs.exe_version(_fake_blender(tmp_path / "b45", "4.5")) == "4.5"


def _setup(monkeypatch, tmp_path, blenders, config_versions=(), serving=False):
    cfg = tmp_path / "cfg"
    for v in config_versions:
        (cfg / v / "config").mkdir(parents=True)
    (cfg / "not-a-version").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(bs, "_uvx", lambda: "uvx")
    monkeypatch.setattr(bs, "find_blenders", lambda extra="": blenders)
    monkeypatch.setattr(bs, "config_base", lambda: cfg)
    monkeypatch.setattr(bs, "serving", lambda: serving)

    def fake_fetch(uvx, dest):
        (dest / bs.ADDON_FILE).write_text("addon v1", encoding="utf-8")
        return {"ok": True, "path": dest / bs.ADDON_FILE}
    monkeypatch.setattr(bs, "fetch_addon", fake_fetch)
    return cfg


def _deployed(cfg: Path):
    return sorted(d.name for d in cfg.iterdir()
                  if (d / "scripts" / "startup" / bs.STARTUP_FILE).is_file()
                  and (d / "scripts" / "addons" / bs.ADDON_FILE).read_text(encoding="utf-8") == "addon v1")


def test_deploys_every_version_including_config_only(monkeypatch, tmp_path):
    cfg = _setup(monkeypatch, tmp_path, [
        {"exe": "D:/Blender/blender.exe", "version": "4.5", "running": True},
        {"exe": "C:/PF/Blender 5.1/blender.exe", "version": "5.1", "running": False},
    ], config_versions=("5.0",))
    r = bs.deploy()
    assert r["success"] and _deployed(cfg) == ["4.5", "5.0", "5.1"]
    assert "重启一次" in r["result"] and "D:/Blender/blender.exe" in r["result"]


def test_redeploy_skips_identical_files_and_reports_serving(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, [{"exe": "a/blender.exe", "version": "4.5", "running": True}], serving=True)
    bs.deploy()
    src = tmp_path / "addon.py"
    src.write_text("addon v1", encoding="utf-8")
    assert bs.deploy_files(src, ["4.5"]) == [{"version": "4.5", "changed": False}]
    src.write_text("addon v2", encoding="utf-8")
    assert bs.deploy_files(src, ["4.5"]) == [{"version": "4.5", "changed": True}]
    assert "已有服务在听" in bs.deploy()["result"]


def test_remove_only_touches_deployed_versions(monkeypatch, tmp_path):
    cfg = _setup(monkeypatch, tmp_path, [{"exe": "a/blender.exe", "version": "4.5", "running": False}],
                 config_versions=("5.1",))
    bs.deploy()
    own = cfg / "3.6" / "scripts" / "addons" / bs.ADDON_FILE          # 用户自己装的，没有启动脚本
    own.parent.mkdir(parents=True)
    own.write_text("mine", encoding="utf-8")
    assert sorted(bs.remove_files()) == ["4.5", "5.1"]
    assert _deployed(cfg) == [] and own.is_file()


def test_no_blender_and_no_uvx(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, [])
    assert "没找到 Blender" in bs.deploy()["error"]
    monkeypatch.setattr(bs, "_uvx", lambda: None)
    assert "uvx" in bs.deploy()["error"]


def test_sync_follows_connector_state(monkeypatch):
    calls = []
    monkeypatch.setattr(bs, "_synced", None)
    monkeypatch.setattr(bs, "_had_files", lambda: False)

    class _T:
        def __init__(self, target, args, **kw):
            self.on = args[0]

        def start(self):
            calls.append(self.on)
    monkeypatch.setattr(bs.threading, "Thread", _T)
    state = {"on": False}
    monkeypatch.setattr(bs, "_installed", lambda: state["on"])
    bs.sync_async()                     # 没装、也没部署过：什么都不做
    state["on"] = True
    bs.sync_async()
    bs.sync_async()                     # 装上：只部署一次
    state["on"] = False
    bs.sync_async()                     # 卸载：清掉
    assert calls == [True, False]
