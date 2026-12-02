# -*- coding: utf-8 -*-
"""UE 工程：最近工程（EditorSettings.ini）、纯蓝图模板列表、从模板新建工程（复制模板 + 共享内容包 + 改名）。"""

import json

import pytest

from houdini_agent.plugins.unreal import projects

DEFS = """[/Script/GameProjectGeneration.TemplateProjectDefs]
LocalizedDisplayNames=(Language="en", Text="Test")
LocalizedDisplayNames=(Language="zh-Hans",Text="测试模板")
LocalizedDescriptions=(Language="zh-Hans",Text="一个测试模板。第二句。")
FoldersToIgnore=Media
FilesToIgnore="%TEMPLATENAME%.uproject"
SharedContentPacks=(MountName="Chars",DetailLevels=("High"))
;SharedContentPacks=(MountName="Commented",DetailLevels=("High"))
Variants=(Name="Combat",LocalizedDisplayNames=((Language="en",Text="Combat")),SharedContentPacks=((DetailLevels=(Standard),MountName="Var_Combat")))
"""


@pytest.fixture
def engine(tmp_path):
    root = tmp_path / "UE_5.7"
    tpl = root / "Templates" / "TP_TestBP"
    (tpl / "Config").mkdir(parents=True)
    (tpl / "Content" / "Maps").mkdir(parents=True)
    (tpl / "Media").mkdir()
    (tpl / "Media" / "shot.png").write_bytes(b"x")
    (tpl / "TP_TestBP.uproject").write_text(json.dumps({"FileVersion": 3, "EngineAssociation": "",
                                                        "Plugins": [{"Name": "X", "Enabled": True}]}), encoding="utf-8")
    (tpl / "Config" / "TemplateDefs.ini").write_text(DEFS, encoding="utf-8")
    (tpl / "Config" / "config.ini").write_text("+Files=Templates/TP_TestBP/Content/*.*", encoding="utf-8")
    (tpl / "Config" / "DefaultEngine.ini").write_text("[URL]\nGameName=TP_TestBP\n", encoding="utf-8")
    (tpl / "Config" / "DefaultGame.ini").write_text("[x]\nProjectID=0123456789ABCDEF0123456789ABCDEF\n", encoding="utf-8")
    (tpl / "Content" / "Maps" / "Lvl.umap").write_bytes(b"map")
    cpp = root / "Templates" / "TP_Cpp"
    (cpp / "Source").mkdir(parents=True)
    (cpp / "TP_Cpp.uproject").write_text("{}", encoding="utf-8")
    for level, mount, f in (("High", "Chars", "Mannequin.uasset"), ("Standard", "Var_Combat", "Combat.uasset")):
        d = root / "Templates" / "TemplateResources" / level / mount / "Content" / "Sub"
        d.mkdir(parents=True)
        (d / f).write_bytes(b"a")
    return {"version": "5.7", "path": str(root), "editor": "", "source": "launcher", "key": "5.7"}


def test_templates_lists_blueprint_only_with_names_and_variants(engine):
    ts = projects.templates(engine["path"])
    assert [t["template"] for t in ts] == ["TP_TestBP"]                 # C++ 模板不列
    assert ts[0]["name"] == "测试模板" and ts[0]["description"] == "一个测试模板。" and ts[0]["variants"] == ["Combat"]


def test_create_project_copies_template_packs_and_renames(engine, tmp_path):
    up = projects.create_project("MyGame", str(tmp_path / "out"), engine, "TP_TestBP", "Combat")
    d = up.parent
    assert up.name == "MyGame.uproject" and json.loads(up.read_text(encoding="utf-8"))["EngineAssociation"] == "5.7"
    assert b"\r\r\n" not in up.read_bytes()
    assert (d / "Content" / "Maps" / "Lvl.umap").is_file()
    assert (d / "Content" / "Chars" / "Sub" / "Mannequin.uasset").is_file()    # 共享内容包挂在 /Game/<包名>
    assert (d / "Content" / "Var_Combat" / "Sub" / "Combat.uasset").is_file()  # 变体内容包
    assert not (d / "Media").exists() and not (d / "TP_TestBP.uproject").exists()
    assert not (d / "Config" / "TemplateDefs.ini").exists() and not (d / "Config" / "config.ini").exists()
    assert "GameName=MyGame" in (d / "Config" / "DefaultEngine.ini").read_text(encoding="utf-8")
    assert "0123456789ABCDEF" not in (d / "Config" / "DefaultGame.ini").read_text(encoding="utf-8")


def test_create_project_rejects_bad_input(engine, tmp_path):
    with pytest.raises(ValueError):
        projects.create_project("1bad name", str(tmp_path), engine, "TP_TestBP")
    with pytest.raises(ValueError):
        projects.create_project("Cpp", str(tmp_path), engine, "TP_Cpp")
    with pytest.raises(FileNotFoundError):
        projects.create_project("X", str(tmp_path), engine, "TP_Nope")
    (tmp_path / "Busy").mkdir()
    (tmp_path / "Busy" / "f.txt").write_text("x")
    with pytest.raises(FileExistsError):
        projects.create_project("Busy", str(tmp_path), engine, "TP_TestBP")
    with pytest.raises(ValueError):
        projects.create_project("V", str(tmp_path), engine, "TP_TestBP", "NoSuchVariant")
    assert not (tmp_path / "V").exists()


def test_recent_projects_merges_versions_newest_first_and_skips_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    a = tmp_path / "A" / "A.uproject"
    b = tmp_path / "B" / "B.uproject"
    for p, assoc in ((a, "5.7"), (b, "")):
        p.parent.mkdir()
        p.write_text(json.dumps({"EngineAssociation": assoc}), encoding="utf-8")
    for ver, lines in (("5.6", [(b, "2025.11.01-10.00.00"), (a, "2025.10.01-10.00.00")]),
                       ("5.7", [(a, "2026.01.02-08.30.00"), (tmp_path / "Gone" / "G.uproject", "2026.02.01-00.00.00")])):
        ini = tmp_path / "UnrealEngine" / ver / "Saved" / "Config" / "WindowsEditor" / "EditorSettings.ini"
        ini.parent.mkdir(parents=True)
        ini.write_text("[/Script/UnrealEd.EditorSettings]\n" + "\n".join(
            'RecentlyOpenedProjectFiles=(ProjectName="%s",LastOpenTime=%s)' % (str(p).replace("\\", "/"), t)
            for p, t in lines), encoding="utf-8")
    r = projects.recent_projects()
    assert [x["name"] for x in r] == ["A", "B"]
    assert r[0]["engine"] == "5.7" and r[0]["last_opened"] == "2026-01-02 08:30"
    assert r[1]["engine"] == "5.6"                       # 工程没写 EngineAssociation：用打开它的版本


def test_setup_tool_create_project_without_launch(engine, tmp_path, monkeypatch):
    from houdini_agent.plugins.unreal import agent_tools, setup
    monkeypatch.setattr(setup, "find_engines", lambda: [engine])
    r = agent_tools.handle(None, "ue_setup", {"action": "create_project", "name": "Proj", "location": str(tmp_path / "p"),
                                              "template": "TP_TestBP", "launch": False})
    assert r["success"] and (tmp_path / "p" / "Proj" / "Proj.uproject").is_file()
    r = agent_tools.handle(None, "ue_setup", {"action": "list_templates"})
    assert r["success"] and r["result"]["templates"][0]["template"] == "TP_TestBP"


# ---------------- Houdini Agent 辅助插件（C++，预编译）----------------

def _fake_bin(tmp_path, monkeypatch, versions=("5.7",)):
    from houdini_agent.plugins.unreal import setup
    root = tmp_path / "plugdir"
    for v in versions:
        d = root / "ue_plugin_bin" / v / "HoudiniAgentUE"
        (d / "Binaries" / "Win64").mkdir(parents=True)
        (d / "HoudiniAgentUE.uplugin").write_text(json.dumps({"VersionName": "1.1"}), encoding="utf-8")
        (d / "Binaries" / "Win64" / "UnrealEditor-HoudiniAgentUE.dll").write_bytes(b"MZ")
    monkeypatch.setattr(setup, "__file__", str(root / "setup.py"))
    return root


def test_helper_plugin_lookup_by_engine_minor_version(tmp_path, monkeypatch):
    from houdini_agent.plugins.unreal import setup
    _fake_bin(tmp_path, monkeypatch, ("5.5", "5.7"))
    assert setup.plugin_key("5.7.1-48512491+++UE5+Release-5.7") == "5.7"
    assert setup.helper_plugin({"version": "5.7"}).name == "HoudiniAgentUE.uplugin"
    assert setup.helper_plugin({"version": "5.6"}) is None
    assert setup.helper_versions() == ["5.5", "5.7"]


def test_launch_adds_plugin_argument_only_when_built(tmp_path, monkeypatch):
    import subprocess
    from houdini_agent.plugins.unreal import setup
    _fake_bin(tmp_path, monkeypatch, ("5.7",))
    seen = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, cwd=None, env=None: seen.append(args))
    setup.launch("", {"version": "5.7", "editor": str(tmp_path / "UnrealEditor.exe")})
    setup.launch("", {"version": "5.6", "editor": str(tmp_path / "UnrealEditor.exe")})
    assert any(a.startswith("-PLUGIN=") and a.endswith("HoudiniAgentUE.uplugin") for a in seen[0])
    assert not any(a.startswith("-PLUGIN=") for a in seen[1])


def test_install_helper_copies_into_project(tmp_path, monkeypatch):
    from houdini_agent.plugins.unreal import agent_tools, setup
    _fake_bin(tmp_path, monkeypatch, ("5.7",))
    proj = tmp_path / "Game" / "Game.uproject"
    proj.parent.mkdir()
    proj.write_text(json.dumps({"EngineAssociation": "5.7"}), encoding="utf-8")
    monkeypatch.setattr(setup, "find_engines", lambda: [{"version": "5.7", "path": "x", "editor": "x", "source": "launcher", "key": "5.7"}])
    r = agent_tools.handle(None, "ue_setup", {"action": "install_helper", "project": str(proj)})
    assert r["success"] and (proj.parent / "Plugins" / "HoudiniAgentUE" / "Binaries" / "Win64" / "UnrealEditor-HoudiniAgentUE.dll").is_file()
    proj.write_text(json.dumps({"EngineAssociation": "5.6"}), encoding="utf-8")
    monkeypatch.setattr(setup, "find_engines", lambda: [{"version": "5.6", "path": "x", "editor": "x", "source": "launcher", "key": "5.6"}])
    r = agent_tools.handle(None, "ue_setup", {"action": "install_helper", "project": str(proj)})
    assert not r["success"] and "5.6" in r["error"] and "5.7" in r["error"]


def test_status_advises_helper_when_missing(monkeypatch):
    from houdini_agent.plugins.unreal import agent_tools, client, setup
    monkeypatch.setattr(setup, "find_engines", lambda: [])
    monkeypatch.setattr(setup, "running_editors", lambda: [1])
    monkeypatch.setattr(setup, "env_installed", lambda: True)
    monkeypatch.setattr(client, "discover", lambda: [{"port": 45300, "active": True, "project": "D:/p/P.uproject", "helper_plugin": ""}])
    assert "install_helper" in agent_tools.handle(None, "ue_status", {})["result"]["advice"]
    monkeypatch.setattr(client, "discover", lambda: [{"port": 45300, "active": True, "project": "D:/p/P.uproject", "helper_plugin": "1.0"}])
    adv = agent_tools.handle(None, "ue_status", {})["result"]["advice"]
    assert "install_helper" not in adv and "HoudiniAgentLandscapeLibrary" in adv and "ue-landscape" in adv
    desc = next(t for t in agent_tools.TOOLS if t["function"]["name"] == "ue_execute_python")["function"]["description"]
    assert "HoudiniAgentLandscapeLibrary" in desc and "HoudiniAgentEditorLibrary" in desc and "ue-pcg" in desc


def test_status_flags_stale_helper(tmp_path, monkeypatch):
    from houdini_agent.plugins.unreal import agent_tools, client, setup
    _fake_bin(tmp_path, monkeypatch, ("5.7",))
    monkeypatch.setattr(setup, "find_engines", lambda: [])
    monkeypatch.setattr(setup, "running_editors", lambda: [1])
    monkeypatch.setattr(setup, "env_installed", lambda: True)
    bridge = {"port": 45300, "active": True, "project": "D:/p/P.uproject", "engine": "5.7.1-48512491+++UE5+Release-5.7"}
    monkeypatch.setattr(client, "discover", lambda: [dict(bridge, helper_plugin="1.0")])
    adv = agent_tools.handle(None, "ue_status", {})["result"]["advice"]
    assert "旧版" in adv and "1.1" in adv and "install_helper" in adv
    monkeypatch.setattr(client, "discover", lambda: [dict(bridge, helper_plugin="1.1")])
    assert "旧版" not in agent_tools.handle(None, "ue_status", {})["result"]["advice"]


def test_bundled_helper_version_matches_cpp():
    """.uplugin 的 VersionName 与 C++ GetVersion() 一致（ue_status 用它判断编辑器里加载的是否旧版）。"""
    import re
    from pathlib import Path
    from houdini_agent.plugins.unreal import setup
    root = Path(setup.__file__).resolve().parent / "ue_plugin" / "HoudiniAgentUE"
    cpp = (root / "Source" / "HoudiniAgentUE" / "Private" / "HoudiniAgentLandscapeLibrary.cpp").read_text(encoding="utf-8")
    src = json.loads((root / "HoudiniAgentUE.uplugin").read_text(encoding="utf-8"))["VersionName"]
    assert re.search(r'GetVersion\(\)\s*\{\s*return TEXT\("%s"\);' % re.escape(src), cpp)
    for v in setup.helper_versions():
        assert setup.bundled_helper_version(v) == src, v


def test_built_helper_binaries_present():
    """仓库里随 Agent 分发的预编译辅助插件：至少有一个版本，且每个版本都带 DLL。"""
    from pathlib import Path
    from houdini_agent.plugins.unreal import setup
    vers = setup.helper_versions()
    assert vers, "ue_plugin_bin 里没有预编译的辅助插件（python tools/build_ue_plugin.py）"
    for v in vers:
        d = Path(setup.__file__).resolve().parent / "ue_plugin_bin" / v / "HoudiniAgentUE" / "Binaries" / "Win64"
        assert list(d.glob("*.dll")), v
