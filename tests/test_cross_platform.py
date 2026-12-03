# -*- coding: utf-8 -*-
"""macOS / Linux 的路径逻辑（在 Windows 上通过替换平台标志模拟）：数据目录、Houdini 安装发现、用户目录、集成包。"""

import json
import os
from pathlib import Path

from houdini_agent.launcher import houdini_discovery as hd
from houdini_agent.utils import app_dirs


def test_data_root_per_platform(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(app_dirs.sys, "platform", "darwin")
    assert app_dirs.data_root() == tmp_path / "Library" / "Application Support" / "HoudiniAgent"
    monkeypatch.setattr(app_dirs.sys, "platform", "linux")
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert app_dirs.data_root() == tmp_path / ".local" / "share" / "HoudiniAgent"
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert app_dirs.data_path("bridges") == tmp_path / "xdg" / "HoudiniAgent" / "bridges"
    monkeypatch.setattr(app_dirs.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    assert app_dirs.data_root() == tmp_path / "la" / "HoudiniAgent"


def _platform(monkeypatch, tmp_path, name, roots):
    monkeypatch.delenv("HFS", raising=False)
    monkeypatch.delenv("HOUDINI_USER_PREF_DIR", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    monkeypatch.setattr(hd, "_IS_WIN", False)
    monkeypatch.setattr(hd, "_IS_MAC", name == "darwin")
    monkeypatch.setattr(hd, "_EXE_NAMES", ("houdini", "houdinifx", "houdinicore"))
    monkeypatch.setattr(hd, "_install_roots", lambda: roots)
    monkeypatch.setattr(hd, "_registry_dirs", lambda: [])


def _touch(p):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("", encoding="utf-8")


def test_linux_discovery_and_prefs(monkeypatch, tmp_path):
    opt = tmp_path / "opt"
    _touch(opt / "hfs21.0.440" / "bin" / "houdini")
    _touch(opt / "hfs19.0.383" / "bin" / "houdini")            # 低于 19.5，不要
    _platform(monkeypatch, tmp_path, "linux", [(opt, "hfs*")])
    inst = hd.find_houdini_installs()
    assert [i["version"] for i in inst] == ["21.0.440"]
    assert inst[0]["exe"].endswith(os.path.join("bin", "houdini"))
    assert hd.user_pref_dirs("21.0") == [tmp_path / "home" / "houdini21.0"]
    (tmp_path / "home" / "houdini20.5").mkdir(parents=True)
    assert hd.known_pref_versions() == {"20.5"}


def test_mac_discovery_and_prefs(monkeypatch, tmp_path):
    apps = tmp_path / "Applications" / "Houdini"
    hfs = apps / "Houdini21.0.440" / "Frameworks" / "Houdini.framework" / "Versions" / "Current" / "Resources"
    _touch(hfs / "bin" / "houdini")
    _platform(monkeypatch, tmp_path, "darwin", [(apps, "Houdini*")])
    inst = hd.find_houdini_installs()
    assert len(inst) == 1 and inst[0]["version"] == "21.0.440" and Path(inst[0]["path"]) == hfs
    prefs = tmp_path / "home" / "Library" / "Preferences" / "houdini"
    assert hd.user_pref_dirs("21.0") == [prefs / "21.0"]
    (prefs / "20.5").mkdir(parents=True)
    (prefs / "notes").mkdir()
    assert hd.known_pref_versions() == {"20.5"}


def test_package_uses_platform_separator(monkeypatch, tmp_path):
    _platform(monkeypatch, tmp_path, "linux", [])
    monkeypatch.setattr(hd.os, "pathsep", ":")
    written = hd.install_package_for_version(str(Path(__file__).resolve().parents[1]), "21.0")
    data = json.loads(Path(written[0]).read_text(encoding="utf-8"))
    env = {k: v for d in data["env"] for k, v in d.items()}
    assert env["PYTHONPATH"].endswith(":&") and env["HOUDINI_PATH"].endswith(":&")
    assert Path(written[0]) == tmp_path / "home" / "houdini21.0" / "packages" / "HoudiniAgent.json"
