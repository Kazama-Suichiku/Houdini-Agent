# -*- coding: utf-8 -*-
"""命令行版增量更新：构建补丁、暂存、应用（含失败回滚）、hagent update 各安装方式的增量路径。"""
import json
import os
import sys
import zipfile
from pathlib import Path

import pytest

from houdini_agent.cli import update
from houdini_agent.utils import cli_patch


def make_pkg(root: Path, ver: str, code: str = "print(1)\n", runtime: bytes = b"EXE1") -> Path:
    (root / "_internal" / "houdini_agent" / "cli").mkdir(parents=True)
    (root / "hagent.exe").write_bytes(runtime)
    (root / "_internal" / "python314.dll").write_bytes(b"DLL")
    (root / "_internal" / "VERSION").write_text(ver + "\n", encoding="utf-8")
    (root / "_internal" / "houdini_agent" / "cli" / "app.py").write_text(code, encoding="utf-8")
    (root / "_internal" / "shared").mkdir()
    (root / "_internal" / "shared" / "x.txt").write_text(ver, encoding="utf-8")
    return root


def test_runtime_hash_ignores_app_layer_and_user_data(tmp_path):
    a = make_pkg(tmp_path / "a", "1.0.0")
    b = make_pkg(tmp_path / "b", "1.0.1", code="print(2)\n")
    items = cli_patch.LAYERS["win64"]
    assert cli_patch.runtime_hash(str(a), items) == cli_patch.runtime_hash(str(b), items)
    (b / ".hagent-ready").write_text("x")
    (b / "_update_staged").mkdir()
    (b / "_update_staged" / "junk").write_text("x")
    (b / "_internal" / "__pycache__").mkdir()
    (b / "_internal" / "__pycache__" / "m.pyc").write_bytes(b"x")
    assert cli_patch.runtime_hash(str(a), items) == cli_patch.runtime_hash(str(b), items)
    (b / "hagent.exe").write_bytes(b"EXE2")
    assert cli_patch.runtime_hash(str(a), items) != cli_patch.runtime_hash(str(b), items)


@pytest.mark.parametrize("plat", ["win64", "linux-x64"])
def test_build_stage_apply_roundtrip(tmp_path, plat):
    old = make_pkg(tmp_path / "old", "1.0.0")
    new = make_pkg(tmp_path / "new", "1.0.1", code="print('new')\n")
    cli_patch.build(str(old), plat, "1.0.0", str(tmp_path / "out0"))
    info = cli_patch.build(str(new), plat, "1.0.1", str(tmp_path / "out"))
    assert info["runtime_hash"] == cli_patch.local_runtime_hash(str(old)) == cli_patch.local_runtime_hash(str(new))
    assert json.loads((tmp_path / "out" / cli_patch.info_name("1.0.1", plat)).read_text())["patch"] == info["patch"]
    archive = tmp_path / "out" / info["patch"]["name"]
    assert archive.stat().st_size == info["patch"]["size"]
    (old / "_internal" / "houdini_agent" / "gone.py").write_text("old only")
    cli_patch.stage(str(old), str(archive), info)
    assert (old / "_update_staged" / "ready.json").is_file()
    ver, err = cli_patch.apply_staged(str(old))
    assert (ver, err) == ("1.0.1", None)
    assert cli_patch.read_version(str(old)) == "1.0.1"
    assert (old / "_internal" / "houdini_agent" / "cli" / "app.py").read_text() == "print('new')\n"
    assert not (old / "_internal" / "houdini_agent" / "gone.py").exists()
    assert (old / "hagent.exe").read_bytes() == b"EXE1" and (old / "_internal" / "python314.dll").exists()
    assert not (old / "_update_staged").exists()
    assert cli_patch.apply_staged(str(old)) == (None, None)


def test_apply_rolls_back_when_a_move_fails(tmp_path, monkeypatch):
    old = make_pkg(tmp_path / "old", "1.0.0")
    new = make_pkg(tmp_path / "new", "1.0.1", code="print('new')\n")
    info = cli_patch.build(str(new), "win64", "1.0.1", str(tmp_path / "out"))
    cli_patch.stage(str(old), str(tmp_path / "out" / info["patch"]["name"]), info)
    real = os.replace

    def flaky(a, b):
        if str(b).endswith(os.path.join("_internal", "shared")) and "new" in str(a):
            raise PermissionError("in use")
        return real(a, b)
    monkeypatch.setattr(cli_patch.os, "replace", flaky)
    ver, err = cli_patch.apply_staged(str(old))
    assert ver is None and "in use" in err
    monkeypatch.setattr(cli_patch.os, "replace", real)
    assert cli_patch.read_version(str(old)) == "1.0.0"
    assert (old / "_internal" / "houdini_agent" / "cli" / "app.py").read_text() == "print(1)\n"
    assert (old / "_internal" / "shared" / "x.txt").read_text() == "1.0.0"
    assert cli_patch.apply_staged(str(old)) == ("1.0.1", None)          # 下次启动再试成功


def test_stage_rejects_wrong_version_and_unsafe_paths(tmp_path):
    root = make_pkg(tmp_path / "old", "1.0.0")
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../evil.txt", "x")
    with pytest.raises(ValueError):
        cli_patch.stage(str(root), str(bad), {"version": "1.0.1", "items": ["_internal/VERSION"]})
    other = tmp_path / "other.zip"
    with zipfile.ZipFile(other, "w") as zf:
        zf.writestr("_internal/VERSION", "9.9.9\n")
    with pytest.raises(ValueError):
        cli_patch.stage(str(root), str(other), {"version": "1.0.1", "items": ["_internal/VERSION"]})
    assert not (root / "_update_staged").exists()


def test_hagent_entry_applies_staged_patch_before_import(tmp_path, monkeypatch):
    old = make_pkg(tmp_path / "old", "1.0.0")
    new = make_pkg(tmp_path / "new", "1.0.1", code="print('new')\n")
    util = Path(cli_patch.__file__)
    for d in (old, new):
        (d / "_internal" / "houdini_agent" / "utils").mkdir()
        (d / "_internal" / "houdini_agent" / "utils" / "cli_patch.py").write_bytes(util.read_bytes())
    info = cli_patch.build(str(new), "win64", "1.0.1", str(tmp_path / "out"))
    cli_patch.stage(str(old), str(tmp_path / "out" / info["patch"]["name"]), info)
    import runpy
    g = runpy.run_path(str(Path(update.__file__).resolve().parents[2] / "hagent.py"), run_name="hagent_entry")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(old / "hagent.exe"))
    g["_apply_pending_update"]()
    assert cli_patch.read_version(str(old)) == "1.0.1"


# ------------------------------------------------------------------ hagent update

def _fake_check(monkeypatch, new="1.0.1", local="1.0.0"):
    from houdini_agent.utils import updater
    monkeypatch.setattr(updater, "check_update", lambda timeout=8.0: {"has_update": True, "remote_version": new})
    monkeypatch.setattr(updater, "get_local_version", lambda: local)


def _serve(monkeypatch, out_dir: Path):
    """download / fetch_info 改成从本地目录取，不联网。"""
    def fake_download(name, dest, sha256, out):
        src = out_dir / name
        import hashlib
        if hashlib.sha256(src.read_bytes()).hexdigest() != sha256:
            raise ValueError("校验失败")
        Path(dest).write_bytes(src.read_bytes())
    monkeypatch.setattr(update, "download", fake_download)

    def fake_info(version, plat):
        p = out_dir / cli_patch.info_name(version, plat)
        return json.loads(p.read_text()) if p.exists() else None
    monkeypatch.setattr(update, "fetch_info", fake_info)


def test_script_channel_patches_in_place(monkeypatch, tmp_path):
    old = make_pkg(tmp_path / "old", "1.0.0")
    new = make_pkg(tmp_path / "new", "1.0.1", code="print('new')\n")
    plat = cli_patch.platform_key()
    cli_patch.build(str(old), plat, "1.0.0", str(tmp_path / "o0"))
    cli_patch.build(str(new), plat, "1.0.1", str(tmp_path / "out"))
    _fake_check(monkeypatch)
    _serve(monkeypatch, tmp_path / "out")
    monkeypatch.setattr(update, "detect", lambda: ("script", old))
    spawned = []
    monkeypatch.setattr(update.subprocess, "Popen", lambda *a, **k: spawned.append(a))
    msgs = []
    assert update.run(out=msgs.append) == 0
    assert cli_patch.read_version(str(old)) == "1.0.1" and not spawned
    assert any("增量补丁" in m for m in msgs) and msgs[-1] == "已更新到 1.0.1。"


def test_script_channel_without_apply_now_stages_for_next_start(monkeypatch, tmp_path):
    old = make_pkg(tmp_path / "old", "1.0.0")
    new = make_pkg(tmp_path / "new", "1.0.1")
    plat = cli_patch.platform_key()
    cli_patch.build(str(old), plat, "1.0.0", str(tmp_path / "o0"))
    cli_patch.build(str(new), plat, "1.0.1", str(tmp_path / "out"))
    _fake_check(monkeypatch)
    _serve(monkeypatch, tmp_path / "out")
    monkeypatch.setattr(update, "detect", lambda: ("script", old))
    msgs = []
    assert update.run(out=msgs.append, apply_now=False) == 0
    assert cli_patch.read_version(str(old)) == "1.0.0" and (old / "_update_staged" / "ready.json").is_file()
    assert "下次启动" in msgs[-1]


def test_script_channel_falls_back_to_full_when_runtime_changed(monkeypatch, tmp_path):
    old = make_pkg(tmp_path / "old", "1.0.0")
    new = make_pkg(tmp_path / "new", "1.0.1", runtime=b"EXE2")
    plat = cli_patch.platform_key()
    cli_patch.build(str(old), plat, "1.0.0", str(tmp_path / "o0"))
    cli_patch.build(str(new), plat, "1.0.1", str(tmp_path / "out"))
    _fake_check(monkeypatch)
    _serve(monkeypatch, tmp_path / "out")
    monkeypatch.setattr(update, "detect", lambda: ("script", old))
    monkeypatch.setattr(update.sys, "platform", "win32")
    spawned = []
    monkeypatch.setattr(update.subprocess, "Popen", lambda cmd, **k: spawned.append(cmd))
    msgs = []
    assert update.run(out=msgs.append) == 0
    assert spawned and "install.ps1" in spawned[0][-1] and "运行时" in msgs[2]
    assert cli_patch.read_version(str(old)) == "1.0.0"


def test_npm_new_launcher_installs_into_cache(monkeypatch, tmp_path):
    cache = tmp_path / "cache"
    old = make_pkg(cache / "1.0.0", "1.0.0")
    (old / ".hagent-ready").write_text("1.0.0\n")
    new = make_pkg(tmp_path / "new", "1.0.1", code="print('new')\n")
    plat = cli_patch.platform_key()
    cli_patch.build(str(old), plat, "1.0.0", str(tmp_path / "o0"))
    cli_patch.build(str(new), plat, "1.0.1", str(tmp_path / "out"))
    _fake_check(monkeypatch)
    _serve(monkeypatch, tmp_path / "out")
    monkeypatch.setattr(update, "detect", lambda: ("npm", old))
    monkeypatch.setenv("HAGENT_LAUNCHER", "2")
    msgs = []
    assert update.run(out=msgs.append) == 0
    d = cache / "1.0.1"
    assert (d / ".hagent-ready").read_text().strip() == "1.0.1" and cli_patch.read_version(str(d)) == "1.0.1"
    assert (d / "_internal" / "houdini_agent" / "cli" / "app.py").read_text() == "print('new')\n"
    assert (d / "hagent.exe").read_bytes() == b"EXE1"
    assert cli_patch.read_version(str(old)) == "1.0.0"              # 正在运行的那份不动
    assert not [p for p in cache.iterdir() if p.name.startswith(".tmp-")]


def test_npm_old_launcher_uses_registry_version(monkeypatch, tmp_path):
    _fake_check(monkeypatch, new="1.0.2")
    monkeypatch.delenv("HAGENT_LAUNCHER", raising=False)
    monkeypatch.setattr(update, "detect", lambda: ("npm", tmp_path))
    monkeypatch.setattr(update, "fetch_info", lambda v, p: None)
    monkeypatch.setattr(update.shutil, "which", lambda name: "/usr/bin/npm" if name == "npm" else None)
    monkeypatch.setattr(update, "_npm_registry_version", lambda npm: "1.0.1")
    calls = []
    monkeypatch.setattr(update.subprocess, "call", lambda cmd, **k: calls.append(cmd) or 0)
    assert update.run(out=lambda m: None) == 0
    assert calls == [["/usr/bin/npm", "install", "-g", "houdini-agent@1.0.1"]]
    monkeypatch.setattr(update, "_npm_registry_version", lambda npm: "1.0.0")
    msgs, calls[:] = [], []
    assert update.run(out=msgs.append) == 1 and not calls
    assert "还没发布到 npm" in msgs[-1]
