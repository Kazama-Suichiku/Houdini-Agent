# -*- coding: utf-8 -*-
"""UE 插件：扫描引擎 / 工程插件，改 .uproject 的 Plugins 列表（与编辑器「插件」窗口相同的做法）。"""

import json
from pathlib import Path

import pytest

from houdini_agent.plugins.unreal import ue_plugins as pl


def _plugin(root: Path, rel: str, **desc):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(dict({"FileVersion": 3, "FriendlyName": p.stem}, **desc)), encoding="utf-8")
    return p


@pytest.fixture
def env(tmp_path):
    eng = tmp_path / "UE_5.7" / "Engine"
    _plugin(eng / "Plugins", "PCG/PCG.uplugin", FriendlyName="Procedural Content Generation Framework (PCG)",
            Category="Editor", Modules=[{"Name": "PCG"}], Plugins=[{"Name": "ComputeFramework", "Enabled": True}])
    _plugin(eng / "Plugins", "Experimental/Water/Water.uplugin", Category="Rendering", Description="Water bodies")
    _plugin(eng / "Plugins", "Editor/ModelingToolsEditorMode/ModelingToolsEditorMode.uplugin", EnabledByDefault=True)
    proj_dir = tmp_path / "Proj"
    _plugin(proj_dir / "Plugins", "MyTool/MyTool.uplugin", Modules=[{"Name": "MyTool"}])       # 没有 Binaries
    proj = proj_dir / "Proj.uproject"
    proj.write_bytes(b'{\r\n\t"FileVersion": 3,\r\n\t"EngineAssociation": "5.7",\r\n\t"Plugins": [\r\n\t\t{\r\n'
                     b'\t\t\t"Name": "PythonScriptPlugin",\r\n\t\t\t"Enabled": true\r\n\t\t}\r\n\t]\r\n}\r\n')
    pl._CACHE.clear()
    return str(eng), str(proj)


def test_scan_engine_and_project_plugins(env):
    eng, proj = env
    allp = pl.available(eng, proj)
    assert {"PCG", "Water", "ModelingToolsEditorMode", "MyTool"} <= set(allp)
    assert allp["PCG"]["dependencies"] == ["ComputeFramework"] and allp["PCG"]["source"] == "engine"
    assert allp["Water"]["experimental"] and allp["MyTool"]["needs_build"]
    assert [p["name"] for p in pl.search(allp, "procedural")] == ["PCG"]


def test_enable_disable_keeps_file_style(env):
    eng, proj = env
    allp = pl.available(eng, proj)
    changes, errors = pl.set_enabled(proj, ["PCG", "Water"], ["ModelingToolsEditorMode"], allp)
    assert not errors and changes == ["启用 PCG", "启用 Water", "禁用 ModelingToolsEditorMode"]
    raw = Path(proj).read_bytes()
    assert b"\r\n\t" in raw and b"\r\r\n" not in raw          # 保留 CRLF 与制表符缩进，不重复 \r
    d = json.loads(raw.decode("utf-8"))
    entries = {x["Name"]: x["Enabled"] for x in d["Plugins"]}
    # 默认启用的插件要禁用，必须显式写一条 Enabled=false
    assert entries == {"PythonScriptPlugin": True, "PCG": True, "Water": True, "ModelingToolsEditorMode": False}
    assert d["EngineAssociation"] == "5.7"
    state = pl.enabled_now(proj, allp)
    assert state["PCG"] and not state["ModelingToolsEditorMode"]
    # 已经是目标状态：不改文件
    assert pl.set_enabled(proj, ["PCG"], [], allp) == ([], [])


def test_unknown_plugin_suggests_close_names(env):
    eng, proj = env
    allp = pl.available(eng, proj)
    changes, errors = pl.set_enabled(proj, ["Wat"], [], allp)
    assert not changes and "Water" in errors[0]
    _, errors = pl.set_enabled(proj, ["PCG"], ["PCG"], allp)
    assert "既启用又禁用" in errors[-1]


def test_restart_refuses_with_untitled_map(env, monkeypatch):
    """有未保存的未命名关卡：改了文件但不自动重启（UE 会弹另存为对话框卡住）。"""
    eng, proj = env
    from houdini_agent.plugins.unreal import agent_tools as u
    from houdini_agent.plugins.unreal import client
    calls = []

    def fake_call(name, args=None, timeout=None):
        calls.append(name)
        if name == "project_info":
            return {"success": True, "result": {"project": proj, "engine_dir": eng, "loaded_plugins": [],
                                                "unsaved_packages": ["/Temp/Untitled_1"]}}
        raise AssertionError("不该调用 %s" % name)
    monkeypatch.setattr(client, "call", fake_call)
    r = u.handle(None, "ue_set_plugins", {"enable": ["PCG"]})
    assert r["success"] and "未命名关卡" in r["result"] and calls == ["project_info"]
    assert {x["Name"] for x in json.loads(Path(proj).read_text(encoding="utf-8"))["Plugins"]} >= {"PCG"}
