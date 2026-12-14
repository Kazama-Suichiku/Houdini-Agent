# -*- coding: utf-8 -*-
"""Blender 插件：工具表与 Bridge 对得上、提示词点名的都存在、部署 / 清理只动自己的文件。"""

import ast
import re
from pathlib import Path

from houdini_agent import plugins
from houdini_agent.core import apps
from houdini_agent.plugins.blender import agent_tools as at
from houdini_agent.plugins.blender import setup

BRIDGE = Path(setup.BRIDGE_SRC)


def _bridge_tools():
    tree = ast.parse(BRIDGE.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "TOOLS":
            return {k.value for k in node.value.keys}
    raise AssertionError("TOOLS not found")


def test_every_bridge_tool_has_a_schema_and_back():
    remote = {n for n in at._NAMES if n not in ("blender_status", "blender_setup", "blender_transfer")}
    assert {"blender_" + t for t in _bridge_tools()} == remote
    assert at.PARALLEL <= at.READONLY and at.CONFIRM == at._NAMES - at.READONLY
    assert "blender_execute_python" in at.CONFIRM and "blender_capture_view" in at.PARALLEL


def test_bridge_is_gpl_and_versioned():
    head = BRIDGE.read_text(encoding="utf-8").splitlines()[0]
    assert head == "# SPDX-License-Identifier: GPL-3.0-or-later"
    assert setup.BRIDGE_REV >= 1


def test_prompt_and_core_tools_name_real_things():
    p = plugins.get("blender")
    assert p and p.is_app and p.default_enabled
    text = plugins.prompt_text("blender")
    skills = set(plugins.skill_names("blender"))
    assert {"blender-editor-core", "blender-modeling", "blender-geometry-nodes", "blender-materials", "blender-uv-bake",
            "blender-animation-rigging", "blender-render", "blender-pipeline"} <= skills
    for name in set(re.findall(r"`(blender_[a-z_]+)", text)):
        assert name in at._NAMES, name
    for name in set(re.findall(r"(blender-[a-z-]+)", text)):
        assert name in skills, name
    assert set(p.core_tools) <= at._NAMES


def test_skills_reference_only_real_tools():
    root = Path(plugins.get("blender").path) / "skills"
    for f in root.glob("*/SKILL.md"):
        for name in set(re.findall(r"\b(blender_[a-z_]+)\(", f.read_text(encoding="utf-8"))):
            assert name in at._NAMES, (f.parent.name, name)


def test_launch_needs_a_card():
    c = apps.launch_card("blender_setup", {"action": "launch", "file": "D:/p/scene.blend"}, "en")
    assert c["app"] == "blender" and c["title"] == "Open scene.blend in Blender?"
    assert apps.launch_card("blender_setup", {"action": "deploy"}) is None


def test_deploy_and_remove_touch_only_bridge_files(tmp_path, monkeypatch):
    base = tmp_path / "Blender"
    for v in ("4.1", "4.5", "5.1"):
        (base / v / "scripts" / "startup").mkdir(parents=True)
    legacy = base / "4.5" / "scripts"
    (legacy / "startup" / "houdini_agent_blender_mcp.py").write_text("x")
    (legacy / "addons").mkdir()
    (legacy / "addons" / "blender_mcp.py").write_text("x")
    other = legacy / "startup" / "someone_else.py"
    other.write_text("keep")
    monkeypatch.setattr(setup, "config_base", lambda: base)
    monkeypatch.setattr(setup, "find_blenders", lambda extra="": [{"exe": "x", "version": "4.5", "running": False}])
    r = setup.deploy()
    assert r["success"], r
    assert setup.deployed_versions() == ["4.5", "5.1"]                       # 4.1 太旧，不部署
    assert not (legacy / "startup" / "houdini_agent_blender_mcp.py").exists()
    assert not (legacy / "addons" / "blender_mcp.py").exists() and other.exists()
    assert sorted(setup.remove_files()) == ["4.5", "5.1"] and setup.deployed_versions() == [] and other.exists()


def test_recent_files_keep_existing_ones(tmp_path, monkeypatch):
    base = tmp_path / "Blender"
    (base / "4.5" / "config").mkdir(parents=True)
    real = tmp_path / "a.blend"
    real.write_text("x")
    (base / "4.5" / "config" / "recent-files.txt").write_text("%s\n%s\n" % (real, tmp_path / "gone.blend"))
    monkeypatch.setattr(setup, "config_base", lambda: base)
    assert [f["name"] for f in setup.recent_files()] == ["a.blend"]


def test_not_connected_message(monkeypatch):
    from houdini_agent.plugins.blender import client
    monkeypatch.setattr(client, "active", lambda: None)
    r = at.handle(None, "blender_get_state", {})
    assert not r["success"] and "blender_status" in r["error"]
    r = at.handle(None, "blender_import_files", {"files": ["Z:/nope.glb"]})
    assert not r["success"] and "文件不存在" in r["error"]


def test_transfer_houdini_code_compiles_and_needs_houdini():
    from houdini_agent.plugins.blender import transfer
    for fmt in transfer.H2B_FORMATS:
        compile(transfer.houdini_export_code(["/obj/a/OUT"], "D:/x", fmt, [1, 24] if fmt == "abc" else None), "h", "exec")
    for fmt in transfer.B2H_FORMATS:
        compile(transfer.houdini_import_code(["D:/x/a.%s" % fmt], fmt, "/obj", "from_blender"), "h", "exec")
    r = at.handle(object(), "blender_transfer", {"direction": "houdini_to_blender", "houdini_nodes": ["/obj/a"]})
    assert not r["success"] and "Houdini" in r["error"]


def test_transfer_routes_both_ways(tmp_path):
    from houdini_agent.plugins.blender import transfer
    calls = []

    class Ctx:
        def app_cache_dir(self):
            return str(tmp_path)

        def app_houdini_python(self, code, timeout=120, undo_label=""):
            calls.append(("houdini", code))
            if "createNode(\"geo\"" in code:
                return {"success": True, "value": {"node": "/obj/from_blender", "points": 8}}
            return {"success": True, "value": {"files": ["D:/x/a.glb"], "errors": []}}

    def blender(tool, args):
        calls.append((tool, args))
        return {"success": True, "result": {"new_count": 1}}

    r = transfer.run(Ctx(), {"direction": "houdini_to_blender", "houdini_nodes": ["/obj/a/OUT"]}, blender)
    assert r["success"] and calls[-1] == ("import_files", {"files": ["D:/x/a.glb"], "collection": "From_Houdini"})
    r = transfer.run(Ctx(), {"direction": "blender_to_houdini", "objects": ["Ball"], "format": "usd"}, blender)
    exp = next(c for c in calls if c[0] == "export")[1]
    assert r["success"] and exp["path"].endswith("Ball.usdc") and exp["options"]["export_global_up_selection"] == "Y"
    assert exp["objects"] == ["Ball"] and r["result"]["node"] == "/obj/from_blender"
    assert not transfer.run(Ctx(), {"direction": "blender_to_houdini", "format": "fbx"}, blender)["success"]
