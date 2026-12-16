# -*- coding: utf-8 -*-
"""core/app_tools/checkpoints：快照代码、每轮首个改场景工具、裁剪、回滚顺序。"""
import json
import os
from pathlib import Path

import pytest

from houdini_agent.core.app_tools import checkpoints as cp


@pytest.fixture(autouse=True)
def _reset_turns():
    cp._turns.clear()
    yield
    cp._turns.clear()


class FakeCtx:
    def __init__(self, tmp, hip="D:/proj/shot.hip"):
        self.tmp = Path(tmp)
        self.hip = hip
        self.calls = []          # (kind, code)
        self.app_session = object()
        self._houdini_instances = [{"active": True, "port": 1, "houdini": "20.5.410", "hip_path": hip}]
        self.fail_restore = False

    def app_cache_dir(self):
        return self.tmp

    def app_active_hip(self):
        return self.hip

    def app_active_instance(self):
        return dict(self._houdini_instances[0]) if self._houdini_instances else {}

    def app_houdini_python(self, code, timeout=None, undo_label=""):
        compile(code, "<test>", "exec")
        if code.strip() == "_result = hou.hipFile.path()":
            self.calls.append(("path", code))
            return {"success": True, "value": self.hip, "stdout": "", "error": ""}
        g = {}
        exec(code.split("\n", 2)[0] + "\n" + code.split("\n", 2)[1], g)  # 只执行 prelude 拿 _A
        a = g["_A"]
        if "saveAsBackup" in code:
            self.calls.append(("snapshot", code))
            os.makedirs(a["dest_dir"], exist_ok=True)
            f = os.path.join(a["dest_dir"], a["file_name"])
            Path(f).write_bytes(b"HIP" * 10)
            return {"success": True, "stdout": "", "error": "", "value": {
                "file": f, "size": 30, "hip_path": self.hip, "hip_name": self.hip,
                "version": "20.5.410", "method": "saveAsBackup"}}
        if "hipFile.load" in code:
            self.calls.append(("restore", code))
            if self.fail_restore:
                return {"success": False, "error": "boom", "stdout": "", "value": None}
            return {"success": True, "stdout": "", "error": "", "value": {"hip_path": a["orig"]}}
        raise AssertionError("unexpected code")


def test_snapshot_code_compiles_and_escapes():
    evil = 'C:/x"y\'z\n");import os;os.system("calc")#'
    code = cp.snapshot_code(evil, 'a"b\n.hip')
    compile(code, "<t>", "exec")
    g = {}
    exec(code.split("\n")[0] + "\n" + code.split("\n")[1], g)
    assert g["_A"]["dest_dir"] == evil
    assert g["_A"]["file_name"] == 'a"b\n.hip'
    assert "os.system" not in code.replace(json.dumps(json.dumps({"dest_dir": evil, "file_name": 'a"b\n.hip'})), "")
    code2 = cp.restore_code(evil, evil, "id\"\n")
    compile(code2, "<t>", "exec")


def test_scene_key_untitled_and_stable():
    assert cp.scene_key("").startswith("untitled_")
    assert cp.scene_key("C:/a/b/shot v1.hip").startswith("shot_v1_")
    assert cp.scene_key("C:/a/b/x.hip") == cp.scene_key("C:/a/b/x.hip")
    assert cp.scene_key("C:/a/b/x.hip") != cp.scene_key("C:/a/c/x.hip")


def test_first_mutating_tool_per_turn(tmp_path):
    ctx = FakeCtx(tmp_path)
    assert cp.maybe_auto_checkpoint(ctx, "get_node_parameters", "turnA") is None
    e1 = cp.maybe_auto_checkpoint(ctx, "create_node", "turnA")
    assert e1 and Path(e1["file"]).is_file()
    assert cp.maybe_auto_checkpoint(ctx, "set_node_parameter", "turnA") is None
    e2 = cp.maybe_auto_checkpoint(ctx, "delete_node", "turnB")
    assert e2 and e2["id"] != e1["id"]
    snaps = [c for c in ctx.calls if c[0] == "snapshot"]
    assert len(snaps) == 2
    d = Path(e1["file"]).parent
    assert d.name == cp.scene_key(ctx.hip)
    assert not list((tmp_path / "checkpoints" / "_incoming").glob("*.hip"))


def test_progress_snapshots_during_long_turn(tmp_path, monkeypatch):
    ctx = FakeCtx(tmp_path)
    monkeypatch.setattr(cp, "PROGRESS_INTERVAL", 0)
    pre = cp.maybe_auto_checkpoint(ctx, "create_node", "long")
    assert pre["note"] == "改动前"
    p1 = cp.maybe_auto_checkpoint(ctx, "set_node_parameter", "long")
    assert p1 and p1["note"] == "进度"
    p2 = cp.maybe_auto_checkpoint(ctx, "connect_nodes", "long")
    assert p2 and not Path(p1["file"]).exists()          # 每轮只留最新一份进度快照
    final = cp.finish_turn(ctx, "long")                   # 最后一个工具之后的改动
    assert final and not Path(p2["file"]).exists()
    assert cp.finish_turn(ctx, "long") is None             # 没有新改动不再存
    d = Path(pre["file"]).parent
    assert sorted(e["note"] for e in cp._load_index(d)) == ["改动前", "进度"]


def test_progress_snapshot_waits_for_interval_and_readonly_turns(tmp_path):
    ctx = FakeCtx(tmp_path)
    assert cp.finish_turn(ctx, "readonly") is None         # 本轮没改场景
    cp.maybe_auto_checkpoint(ctx, "create_node", "t")
    assert cp.maybe_auto_checkpoint(ctx, "set_node_parameter", "t") is None   # 未到间隔
    assert len([c for c in ctx.calls if c[0] == "snapshot"]) == 1
    assert cp.finish_turn(ctx, "t")["note"] == "进度"


def test_new_tools_are_mutating():
    for n in ("save_as_hda", "set_node_flags", "rename_node", "set_parm_expression",
              "set_keyframes", "import_3d_asset", "execute_python", "undo_redo"):
        assert n in cp.MUTATING_TOOLS


def test_no_houdini_returns_quietly(tmp_path):
    ctx = FakeCtx(tmp_path)
    ctx.app_session = None
    assert cp.maybe_auto_checkpoint(ctx, "create_node", "t1") is None
    assert ctx.calls == []

    class Broken:
        app_session = object()

        def app_houdini_python(self, *a, **k):
            raise RuntimeError("disconnected")

        def app_cache_dir(self):
            return tmp_path
    assert cp.maybe_auto_checkpoint(Broken(), "create_node", "t2") is None


def test_prune_keeps_20(tmp_path):
    ctx = FakeCtx(tmp_path)
    for i in range(25):
        assert cp.maybe_auto_checkpoint(ctx, "create_node", "turn%d" % i)
    d = tmp_path / "checkpoints" / cp.scene_key(ctx.hip)
    idx = json.loads((d / "index.json").read_text(encoding="utf-8"))
    assert len(idx) == 20
    assert len(list(d.glob("*.hip"))) == 20
    res = cp.handle(ctx, "list_checkpoints", {})
    assert res["success"] and "共 20 个" in res["result"]


def test_restore_saves_pre_restore_first(tmp_path):
    ctx = FakeCtx(tmp_path)
    e = cp.maybe_auto_checkpoint(ctx, "create_node", "t1")
    ctx.calls.clear()
    res = cp.handle(ctx, "restore_checkpoint", {"checkpoint_id": e["id"]})
    assert res["success"], res
    kinds = [k for k, _ in ctx.calls if k != "path"]
    assert kinds == ["snapshot", "restore"]
    code = [c for k, c in ctx.calls if k == "restore"][0]
    assert "suppress_save_prompt=True" in code and "setName" in code
    assert "尚未保存" in res["result"]
    # pre-restore 检查点进了索引
    lst = cp.handle(ctx, "list_checkpoints", {})["result"]
    assert "restore_checkpoint" in lst


def test_restore_unknown_and_failure(tmp_path):
    ctx = FakeCtx(tmp_path)
    assert not cp.handle(ctx, "restore_checkpoint", {"checkpoint_id": "nope"})["success"]
    e = cp.maybe_auto_checkpoint(ctx, "create_node", "t1")
    ctx.fail_restore = True
    res = cp.handle(ctx, "restore_checkpoint", {"checkpoint_id": e["id"]})
    assert not res["success"] and "回滚前状态已存为" in res["error"]


def test_untitled_scene(tmp_path):
    ctx = FakeCtx(tmp_path, hip="C:/Users/me/untitled.hip")
    e = cp.maybe_auto_checkpoint(ctx, "create_node", "t1")
    assert Path(e["file"]).parent.name.startswith("untitled_")


def test_handle_ignores_other_tools(tmp_path):
    assert cp.handle(FakeCtx(tmp_path), "create_node", {}) is None


class OpenCtx(FakeCtx):
    def __init__(self, tmp, dirty):
        super().__init__(tmp)
        self.dirty = dirty

    def app_houdini_python(self, code, timeout=None, undo_label=""):
        if "hasUnsavedChanges" in code and "saveAsBackup" not in code:
            self.calls.append(("state", code))
            return {"success": True, "value": {"path": self.hip, "dirty": self.dirty}, "stdout": "", "error": ""}
        if "_A[\"file\"]" in code and "hipFile.load" in code and "orig" not in code:
            g = {}
            exec(code.split("\n", 2)[0] + "\n" + code.split("\n", 2)[1], g)
            self.calls.append(("open", g["_A"]["file"]))
            return {"success": True, "value": {"hip_path": g["_A"]["file"], "nodes": 3}, "stdout": "", "error": ""}
        return super().app_houdini_python(code, timeout, undo_label)


def test_open_hip_checkpoints_unsaved_scene_first(tmp_path):
    hip = tmp_path / "forest.hip"
    hip.write_bytes(b"x")
    ctx = OpenCtx(tmp_path, dirty=True)
    res = cp.handle(ctx, "open_hip", {"file_path": str(hip)})
    assert res["success"], res
    kinds = [k for k, _ in ctx.calls if k != "path"]
    assert kinds == ["state", "snapshot", "open"] and "检查点" in res["result"]
    ctx2 = OpenCtx(tmp_path, dirty=False)
    assert cp.handle(ctx2, "open_hip", {"file_path": str(hip)})["success"]
    assert [k for k, _ in ctx2.calls] == ["state", "open"]


def test_open_hip_rejects_bad_paths(tmp_path):
    ctx = OpenCtx(tmp_path, dirty=False)
    assert "不存在" in cp.handle(ctx, "open_hip", {"file_path": str(tmp_path / "no.hip")})["error"]
    (tmp_path / "a.txt").write_text("x")
    assert "只能打开" in cp.handle(ctx, "open_hip", {"file_path": str(tmp_path / "a.txt")})["error"]
    assert ctx.calls == []


def test_first_checkpoint_is_retried(tmp_path, monkeypatch):
    """首个改场景工具执行时没连上 / Houdini 正忙：之后的工具还会再试，并如实标注不是改动前。"""
    ctx = FakeCtx(tmp_path)
    inst, ctx._houdini_instances = ctx._houdini_instances, []
    assert cp.maybe_auto_checkpoint(ctx, "create_node", "late") is None
    ctx._houdini_instances = inst                          # 工具执行时自动重连上了
    assert cp.maybe_auto_checkpoint(ctx, "set_node_parameter", "late")["note"] == "本轮中途"
    assert cp.maybe_auto_checkpoint(ctx, "set_node_parameter", "late") is None      # 存成了就不再存

    real, tries = cp.save_checkpoint, []

    def busy(*a, **k):
        tries.append(1)
        return {"success": False, "error": "Houdini 正忙"}
    monkeypatch.setattr(cp, "save_checkpoint", busy)
    assert cp.maybe_auto_checkpoint(ctx, "create_node", "busy") is None
    assert cp.maybe_auto_checkpoint(ctx, "create_node", "busy") is None and len(tries) == 1     # 刚失败不立刻重试
    monkeypatch.setattr(cp, "RETRY_INTERVAL", 0)
    monkeypatch.setattr(cp, "save_checkpoint", real)
    assert cp.maybe_auto_checkpoint(ctx, "create_node", "busy")["note"] == "本轮中途"
