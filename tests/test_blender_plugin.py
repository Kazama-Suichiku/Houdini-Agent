# -*- coding: utf-8 -*-
"""Blender 插件：工具表与 Bridge 对得上、提示词点名的都存在、部署 / 清理只动自己的文件。"""

import ast
import json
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
    app_side = ("blender_status", "blender_setup", "blender_transfer", "blender_list_checkpoints",
                "blender_restore_checkpoint")
    remote = {n for n in at._NAMES if n not in app_side}
    internal = {"snapshot", "bake_material"}      # 只给检查点 / 后台任务用，不直接给 Agent
    assert {"blender_" + t for t in _bridge_tools() - internal} == remote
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
    r = at.handle(None, "blender_list_checkpoints", {})
    assert not r["success"] and "blender_status" in r["error"]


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


class _FakeBlender:
    """模拟桥接：snapshot 写一个文件；open_file 记录打开的路径。"""
    def __init__(self, file=""):
        self.file, self.opened, self.calls = file, [], []

    def __call__(self, tool, args):
        self.calls.append(tool)
        if tool == "snapshot":
            Path(args["path"]).parent.mkdir(parents=True, exist_ok=True)
            Path(args["path"]).write_bytes(b"BLENDER" + str(len(self.calls)).encode())
            return {"success": True, "result": {"path": args["path"], "bytes": 8, "file": self.file, "dirty": True}}
        if tool == "open_file":
            self.opened.append(args["path"])
            self.file = args["path"]
            return {"success": True, "result": "ok"}
        return {"success": True, "result": {}}


def test_checkpoints_once_per_turn_and_restore_keeps_original(tmp_path, monkeypatch):
    from houdini_agent.plugins.blender import checkpoints as cp
    monkeypatch.setattr(cp, "root", lambda: tmp_path / "cp")
    orig = str(tmp_path / "proj.blend")
    bl = _FakeBlender(orig)
    inst = {"port": 1, "pid": 9, "file": orig}

    class Ctx:
        _turn_id = "a"
    assert cp.auto(Ctx, bl, inst, "blender_modify_objects")["success"]
    assert cp.auto(Ctx, bl, inst, "blender_delete_objects") is None      # 同一轮只存一次
    Ctx._turn_id = "b"
    assert cp.auto(Ctx, bl, inst, "blender_delete_objects")["success"]
    es = cp.entries_for(inst)
    assert [e["tool"] for e in es] == ["blender_delete_objects", "blender_modify_objects"]
    r = cp.restore(bl, inst, es[-1]["id"])
    assert r["success"] and orig in r["result"]
    opened = bl.opened[-1]
    assert opened != es[-1]["path"] and Path(opened).read_bytes() == Path(es[-1]["path"]).read_bytes()
    # 回滚后打开的是副本，检查点仍按原文件归类
    inst2 = dict(inst, file=opened)
    assert cp.origin(opened) == orig and len(cp.entries_for(inst2)) == 3
    for i in range(cp.KEEP + 3):
        cp.save(bl, inst, "t%d" % i)
    assert len(cp.entries_for(inst)) == cp.KEEP
    assert len(list((tmp_path / "cp").glob("proj_*/*.blend"))) == cp.KEEP


def test_background_job_command_and_bridge_reuse(tmp_path):
    from houdini_agent.plugins.blender import jobs
    cmd = jobs._cmd("C:/B/blender.exe", tmp_path / "scene.blend", tmp_path / "job.json")
    assert cmd.startswith("C:/B/blender.exe -b ") and "--python" in cmd and str(jobs.JOB_SCRIPT) in cmd
    src = jobs.JOB_SCRIPT.read_text(encoding="utf-8")
    assert src.splitlines()[0] == "# SPDX-License-Identifier: GPL-3.0-or-later"
    assert "bridge.t_render(" in src and "bridge.t_bake(" in src
    ast.parse(src)


def test_transfer_to_engines_and_from_meshy(tmp_path, monkeypatch):
    from houdini_agent.plugins.blender import transfer
    from houdini_agent.meshy import library as lib
    calls, ran = [], []

    def blender(tool, args):
        calls.append((tool, args))
        if tool == "execute_python":
            return {"success": True, "result": {"output": "", "result": "Rig" in args["code"]}}
        return {"success": True, "result": {"path": args.get("path")}}

    class Ctx:
        def app_cache_dir(self):
            return str(tmp_path)

        def app_run_tool(self, name, **kw):
            ran.append((name, kw))
            return {"success": True, "result": "ok"}

    r = transfer.run(Ctx(), {"direction": "blender_to_unity", "objects": ["Rock"], "destination": "Assets/X"}, blender)
    assert r["success"] and ran[-1][0] == "unity_import_files" and ran[-1][1]["destination"] == "Assets/X"
    opts = calls[-1][1]["options"]
    assert opts["apply_scale_options"] == "FBX_SCALE_ALL" and opts["bake_space_transform"] is True
    r = transfer.run(Ctx(), {"direction": "blender_to_unity", "objects": ["Rig"]}, blender)
    assert r["success"] and "bake_space_transform" not in calls[-1][1]["options"]
    assert calls[-1][1]["options"]["apply_scale_options"] == "FBX_SCALE_ALL"
    r = transfer.run(Ctx(), {"direction": "blender_to_ue", "objects": ["Rock"]}, blender)
    assert r["success"] and ran[-1][0] == "ue_import_files" and "apply_scale_options" not in calls[-1][1]["options"]
    assert calls[-1][1]["path"].endswith("Rock.fbx")
    monkeypatch.setattr(lib, "ensure_model", lambda aid, fmt="glb", textures=True, should_stop=None:
                        {"model": str(tmp_path / ("%s.glb" % aid))})
    r = transfer.run(object(), {"direction": "meshy_to_blender", "meshy_id": "abc"}, blender)
    assert r["success"] and calls[-1] == ("import_files", {"files": [str(tmp_path / "abc.glb")], "collection": "From_Meshy"})
    assert not transfer.run(object(), {"direction": "meshy_to_blender"}, blender)["success"]


def test_transfer_names_update_and_report(tmp_path):
    """不同物体不共用文件名，再传一次更新同一个资产，引擎没导入就不算成功。"""
    from houdini_agent.plugins.blender import transfer
    files, reply = [], {}

    class Ctx:
        def app_cache_dir(self):
            return str(tmp_path)

        def app_run_tool(self, name, **kw):
            files.append((name, Path(kw["files"][0]).name, kw))
            return dict({"success": True}, **reply)

    def send(engine, *objs, **kw):
        return transfer.run(Ctx(), dict(kw, direction="blender_to_" + engine, objects=list(objs)),
                            lambda tool, args: {"success": True, "result": {}})

    reply = {"imported": [{"path": "Assets/Imported/x.fbx"}]}
    for objs in (["椅子"], ["桌子"], ["椅子"], ["a", "b"], ["a", "c"], ["b", "a"], ["a/b"], ["a:b"]):
        assert send("unity", *objs)["success"]
    n = [f[1] for f in files]
    assert n[0] == n[2] == "椅子.fbx" and n[1] == "桌子.fbx"
    assert n[3] == n[5] != n[4] and n[6] != n[7]
    assert all(f[2]["overwrite"] is True for f in files)
    assert send("unity", "椅子")["result"]["imported"] == reply
    reply = {"imported": [], "skipped": {"D:/x.fbx": "目标已存在"}}
    r = send("unity", "椅子")
    assert not r["success"] and "目标已存在" in r["error"]
    reply = {"result": {"destination": "/Game/Imported", "results": [], "failed": ["D:/x.fbx"]}}
    r = send("ue", "Cube.001")
    assert not r["success"] and files[-1][2]["replace"] is True
    reply = {"result": {"results": [{"file": "x", "imported": ["/Game/Imported/x"]}]}}
    assert send("ue", "Cube_001")["success"] and files[-1][1] == "Cube_001.fbx" != files[-2][1]


def _run_job(tmp_path, monkeypatch, args):
    """用假的 bpy 和桥执行后台渲染脚本，返回 [(相机, 文件名)] 和结果。"""
    import sys
    import types
    from houdini_agent.plugins.blender import jobs
    job = tmp_path / "job.json"
    job.write_text(json.dumps({"kind": "render", "args": dict(args, output_dir=str(tmp_path / "out"))}), encoding="utf-8")
    cam = types.SimpleNamespace(name="MainCam")
    bpy = types.SimpleNamespace(context=types.SimpleNamespace(scene=types.SimpleNamespace(camera=cam, frame_current=1)))
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    monkeypatch.setattr(sys, "argv", ["blender", "--", str(job)])
    shots = []

    def t_render(a):
        shots.append((a["camera"], Path(a["output"]).name))
        return {"success": True, "result": {"path": a["output"]}}
    src = jobs.JOB_SCRIPT.read_text(encoding="utf-8").replace("spec.loader.exec_module(bridge)", "")
    g = {"__file__": str(jobs.JOB_SCRIPT), "__name__": "job"}
    body, call = src.rsplit("main()", 1)
    exec(compile(body, "job", "exec"), g)
    g["bridge"].t_render = t_render
    g["main"]()
    return shots, json.loads(Path(str(job) + ".result.json").read_text(encoding="utf-8"))


def test_background_render_cameras(tmp_path, monkeypatch):
    shots, res = _run_job(tmp_path, monkeypatch, {"camera": "CloseUp"})
    assert res["success"] and shots == [("CloseUp", "render.png")]
    assert _run_job(tmp_path, monkeypatch, {})[0] == [("MainCam", "render.png")]
    shots, _ = _run_job(tmp_path, monkeypatch, {"cameras": ["正面", "侧面", "a/b", "a:b"]})
    assert [s[0] for s in shots] == ["正面", "侧面", "a/b", "a:b"] and len({s[1] for s in shots}) == 4
    assert shots[0][1] == "正面_0001.png"
