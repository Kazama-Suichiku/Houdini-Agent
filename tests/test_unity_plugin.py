# -*- coding: utf-8 -*-
"""Unity 插件：找编辑器 / 工程、装 Bridge 包、发现实例（含脚本重载中）、启动确认卡片、C# 包能编译。"""
import json
import re
import subprocess
from pathlib import Path

import pytest

from houdini_agent.plugins.unity import agent_tools, client, setup


def _project(root: Path, version="2022.3.62f2c1") -> Path:
    (root / "Assets").mkdir(parents=True)
    (root / "Packages").mkdir()
    (root / "ProjectSettings").mkdir()
    (root / "ProjectSettings" / "ProjectVersion.txt").write_text(
        "m_EditorVersion: %s\nm_EditorVersionWithRevision: %s (abc)\n" % (version, version), encoding="utf-8")
    return root


def test_bridge_rev_matches_csharp():
    cs = (setup.package_source() / "Editor" / "Bridge.cs").read_text(encoding="utf-8")
    assert int(re.search(r"public const int Rev = (\d+);", cs).group(1)) == setup.BRIDGE_REV


def test_install_package_deterministic_meta(tmp_path):
    proj = _project(tmp_path / "P")
    assert setup.installed_rev(str(proj)) == 0
    dest = setup.install_package(str(proj))
    assert setup.installed_rev(str(proj)) == setup.BRIDGE_REV
    metas = {p.relative_to(dest).as_posix(): p.read_text(encoding="utf-8") for p in dest.rglob("*.meta")}
    assert "package.json.meta" in metas and "Editor.meta" in metas and "Editor/Bridge.cs.meta" in metas
    assert "folderAsset: yes" in metas["Editor.meta"] and "MonoImporter" in metas["Editor/Bridge.cs.meta"]
    guids = [re.search(r"guid: (\w+)", m).group(1) for m in metas.values()]
    assert len(set(guids)) == len(guids) and all(len(g) == 32 for g in guids)
    (dest / "Editor" / "Stale.cs").write_text("old", encoding="utf-8")
    setup.install_package(str(proj))                           # 再装：整个目录替换，GUID 不变
    assert not (dest / "Editor" / "Stale.cs").exists()
    again = {p.relative_to(dest).as_posix(): p.read_text(encoding="utf-8") for p in dest.rglob("*.meta")}
    assert again == metas


def test_install_rejects_non_project(tmp_path):
    with pytest.raises(FileNotFoundError):
        setup.install_package(str(tmp_path))


def test_find_editors_and_recent_projects(monkeypatch, tmp_path):
    hub = tmp_path / "hub"
    hub.mkdir()
    sec = tmp_path / "Editors"
    exe = sec / "2022.3.10f1" / "Editor" / "Unity.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    exe6 = sec / "6000.0.30f1" / "Editor" / "Unity.exe"
    exe6.parent.mkdir(parents=True)
    exe6.write_bytes(b"")
    (hub / "secondaryInstallPath.json").write_text(json.dumps(str(sec)), encoding="utf-8")
    proj = _project(tmp_path / "Game")
    (hub / "projects-v1.json").write_text(json.dumps({"schema_version": "v1", "data": {
        str(proj): {"path": str(proj), "title": "Game", "lastModified": 1768908285524, "version": "x"},
        str(tmp_path / "gone"): {"path": str(tmp_path / "gone"), "title": "Gone", "lastModified": 1}}}), encoding="utf-8")
    monkeypatch.setattr(setup, "hub_dir", lambda: hub)
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "pf"))
    monkeypatch.setenv("ProgramFiles(x86)", "")
    eds = setup.find_editors()
    assert [e["version"] for e in eds] == ["6000.0.30f1", "2022.3.10f1"]
    assert setup.editor_for_version("2022.3.10f1", eds)["editor"] == str(exe)
    rec = setup.recent_projects()
    assert [r["name"] for r in rec] == ["Game"] and rec[0]["version"] == "2022.3.62f2c1" and rec[0]["bridge"] == 0
    assert setup.supported("2022.3.0f1") and setup.supported("6000.1.2f1") and not setup.supported("2021.3.30f1")


def test_discover_keeps_reloading_and_prunes_dead(monkeypatch, tmp_path):
    monkeypatch.setenv("HAGENT_STATE_DIR", str(tmp_path))
    d = tmp_path / "unity_bridges"
    d.mkdir()
    for pid, port in ((111, 45400), (222, 45401), (333, 45402)):
        (d / ("%d.json" % pid)).write_text(json.dumps({"pid": pid, "port": port, "started_at": pid, "project": "P%d" % pid}),
                                           encoding="utf-8")
    live = {45400: {"status": "ok", "pid": 111, "unity": "2022.3"}}
    monkeypatch.setattr(client.BridgeClient, "ping", lambda self, timeout=2.0: live.get(self.port))
    monkeypatch.setattr(client, "pid_alive", lambda pid: pid == 222)
    monkeypatch.setattr(client, "_SELECTED", {"port": None})
    found = {x["pid"]: x for x in client.discover()}
    assert set(found) == {111, 222}
    assert found[222]["reloading"] and not found[111]["reloading"]
    assert found[111]["active"]                                 # 在线的优先于重载中的
    assert not (d / "333.json").exists()


def test_launch_card_for_unity():
    from houdini_agent.core import apps
    card = apps.launch_card("unity_setup", {"action": "launch", "project": r"D:\Proj\Game"})
    assert card["app"] == "unity" and "Game" in card["title"] and "Bridge" in card["detail"]
    assert apps.launch_card("unity_setup", {"action": "install", "project": "x"}) is None
    assert apps.launch_card("unity_setup", {"action": "create_project", "path": r"D:\New\Demo"})["title"].endswith("Demo？")


def test_tool_schemas_consistent():
    names = [t["function"]["name"] for t in agent_tools.TOOLS]
    assert len(names) == len(set(names)) and all(n.startswith("unity_") for n in names)
    assert agent_tools.CONFIRM | agent_tools.READONLY == set(names)
    manifest = json.loads((Path(agent_tools.__file__).parent / "plugin.json").read_text(encoding="utf-8"))
    assert set(manifest["core_tools"]) <= set(names)
    # 每个转发到 Unity 的工具在 C# 的工具表或某个功能区的 Tools.Register 里都有实现
    cs = "\n".join(p.read_text(encoding="utf-8") for p in (setup.package_source() / "Editor").rglob("*.cs"))
    remote = set(names) - {"unity_status", "unity_setup", "unity_compile", "unity_execute_csharp",
                          "unity_build_info"}     # areas/build.py 转给 C# 的 build(action=describe/status)
    for n in remote:
        short = n[len("unity_"):]
        assert '["%s"]' % short in cs or 'Tools.Register("%s"' % short in cs, n


def _unity_data_dir():
    for e in setup.find_editors():
        data = Path(e["editor"]).parent / "Data"
        if (data / "DotNetSdkRoslyn" / "csc.dll").is_file():
            return data
    return None


@pytest.mark.skipif(_unity_data_dir() is None, reason="本机没有装 Unity 2022.3+")
def test_bridge_package_compiles(tmp_path):
    data = _unity_data_dir()
    api = data / "MonoBleedingEdge" / "lib" / "mono" / "4.7.1-api"
    refs = [api / "mscorlib.dll", api / "System.dll", api / "System.Core.dll", api / "Facades" / "netstandard.dll"]
    refs += sorted((data / "Managed" / "UnityEngine").glob("*.dll"))
    srcs = sorted((setup.package_source() / "Editor").glob("*.cs"))
    rsp = tmp_path / "b.rsp"
    rsp.write_text("\n".join(["/nologo /nostdlib+ /target:library /langversion:9 /warnaserror- /out:\"%s\"" % (tmp_path / "t.dll")]
                             + ['/reference:"%s"' % r for r in refs] + ['"%s"' % s for s in srcs]), encoding="utf-8")
    p = subprocess.run([str(data / "NetCoreRuntime" / "dotnet.exe"), str(data / "DotNetSdkRoslyn" / "csc.dll"), "/noconfig", "@" + str(rsp)],
                       capture_output=True, timeout=300)
    out = p.stdout.decode("utf-8", "replace")
    assert p.returncode == 0, out[-3000:]
