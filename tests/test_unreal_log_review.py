# -*- coding: utf-8 -*-
"""UE 日志读取（ue_read_log）、PIE 等待、UE 改动进入改动列表。"""

from pathlib import Path

from houdini_agent.plugins.unreal import agent_tools, ue_log
from houdini_agent.ui.mixins.bridge_mixin import ControllerBridgeMixin

LOG = (
    "Log file open, 12/08/26 10:00:00\n"
    "[2026.12.08-10.00.01:001][  0]LogInit: Display: Engine is initialized.\n"
    "[2026.12.08-10.00.02:002][  1]LogBlueprint: Warning: BP_Door node has no target\n"
    "[2026.12.08-10.00.03:003][  2]LogScript: Error: Accessed None trying to read property Door\n"
    "\tBP_Player_C /Game/Maps/Main.Main:PersistentLevel.BP_Player_C_0\n"
    "\tFunction /Game/BP/BP_Player.BP_Player_C:ExecuteUbergraph\n"
    "[2026.12.08-10.00.04:004][  3]LogTemp: hello from python\n"
)


def _project(tmp_path: Path, text: str) -> str:
    proj = tmp_path / "Demo" / "Demo.uproject"
    (proj.parent / "Saved" / "Logs").mkdir(parents=True)
    proj.write_text("{}", encoding="utf-8")
    (proj.parent / "Saved" / "Logs" / "Demo.log").write_text(text, encoding="utf-8")
    return str(proj)


def test_read_log_parses_levels_categories_and_continuations(tmp_path):
    ue_log._OFFSETS.clear()
    project = _project(tmp_path, LOG)
    r = ue_log.read(project, mode="all")["result"]
    assert r["errors_in_range"] == 1 and r["warnings_in_range"] == 1
    assert len(r["lines"]) == 5
    err = ue_log.read(project, mode="all", level="error")["result"]["lines"]
    assert len(err) == 1 and err[0].startswith("[10.00.03:003] LogScript: Error: Accessed None")
    assert "ExecuteUbergraph" in err[0]                      # 调用栈续行跟着这一条
    warn = ue_log.read(project, mode="all", level="warning")["result"]["lines"]
    assert [x.split(": ")[0][-12:] for x in warn] == ["LogBlueprint", "LogScript"] or len(warn) == 2
    cats = ue_log.read(project, mode="all", categories=["logtemp"])["result"]["lines"]
    assert cats == ["[10.00.04:004] LogTemp: hello from python"]
    rx = ue_log.read(project, mode="all", pattern="door", exclude="Accessed")["result"]["lines"]
    assert len(rx) == 1 and "BP_Door" in rx[0]
    assert "error" in ue_log.read(project, mode="all", pattern="(")         # 正则写错给出原因


def test_read_log_new_mode_returns_only_what_was_added(tmp_path):
    ue_log._OFFSETS.clear()
    project = _project(tmp_path, LOG)
    first = ue_log.read(project)["result"]
    assert len(first["lines"]) == 5 and first["range"] == "从编辑器启动开始"
    again = ue_log.read(project)["result"]
    assert again["lines"] == [] and again["note"]
    log = Path(project).parent / "Saved" / "Logs" / "Demo.log"
    with open(log, "a", encoding="utf-8") as f:
        f.write("[2026.12.08-10.00.05:005][  4]LogNiagara: Warning: Emitter has no renderer\n[2026.12.08-10.00.06:0")
    new = ue_log.read(project)["result"]
    assert new["lines"] == ["[10.00.05:005] LogNiagara: Warning: Emitter has no renderer"]   # 没写完的行下次再读
    log.write_text("[2026.12.08-11.00.00:000][  0]LogInit: Display: restarted\n", encoding="utf-8")
    assert ue_log.read(project)["result"]["lines"] == ["[11.00.00:000] LogInit: restarted"]   # 编辑器重启，日志变短


def test_read_log_limit_and_missing_file(tmp_path):
    ue_log._OFFSETS.clear()
    lines = "".join("[2026.12.08-10.00.%02d:000][  0]LogTemp: line %d\n" % (i % 60, i) for i in range(30))
    project = _project(tmp_path, lines)
    r = ue_log.read(project, mode="all", limit=5)["result"]
    assert r["lines"][-1].endswith("line 29") and len(r["lines"]) == 5 and "25" in r["omitted"]
    assert not ue_log.read(str(tmp_path / "Nope" / "Nope.uproject"))["success"]


def test_read_log_tool_uses_given_or_last_project(tmp_path, monkeypatch):
    from houdini_agent.plugins.unreal import client
    ue_log._OFFSETS.clear()
    project = _project(tmp_path, LOG)
    monkeypatch.setattr(client, "discover", lambda prune=True: [])
    agent_tools._LAST["project"] = ""
    assert "project" in agent_tools.handle(None, "ue_read_log", {})["error"]
    assert agent_tools.handle(None, "ue_read_log", {"project": project, "level": "error"})["success"]
    # 编辑器崩溃 / 关掉后：记得刚才的工程
    assert agent_tools.handle(None, "ue_read_log", {"mode": "all"})["result"]["file"].endswith("Demo.log")


def test_play_waits_until_pie_state_changes(monkeypatch):
    calls = []

    class FakeClient:
        class BridgeBusyError(Exception):
            pass

        @staticmethod
        def call(name, args):
            calls.append(args)
            return {"success": True, "result": {"playing": len(calls) >= 2, "game_time_s": 0.5}}

    monkeypatch.setattr(agent_tools.time, "sleep", lambda s: None)
    res = agent_tools._await_play(FakeClient, {"success": True, "result": {"requested": "start", "mode": "play"}})
    assert res["success"] and res["result"]["playing"] and "pie=true" in res["result"]["note"]
    assert agent_tools._await_play(FakeClient, {"success": True, "result": {"playing": True}})["result"] == {"playing": True}


class _Ctl(ControllerBridgeMixin):
    def __init__(self):
        self._op_seq, self._op_ctx, self.emitted = 0, {}, []

        class Sig:
            def __init__(s, out):
                s.out = out

            def emit(s, x):
                s.out.append(x)
        self._sigNodeOp = Sig(self.emitted)


def test_ue_changes_become_reviewable_ops():
    ctl = _Ctl()
    ctl._emit_node_ops("ue_spawn_actor", {"success": True, "result": {}, "_ue_changes": [
        {"op": "spawned", "actors": ["/Game/Map.Map:PersistentLevel.Cube_1"], "labels": ["Cube"]}]})
    ctl._emit_node_ops("ue_material_edit", {"success": True, "result": {"checkpoint": "c3"}}, {"asset": "/Game/M/M_Rock"})
    ctl._emit_node_ops("ue_material_edit", {"success": True, "result": {}}, {"asset": "/Game/M/M_Rock"})   # 同一轮再改：没有新检查点
    ops = list(ctl._op_ctx.values())
    assert [o["op"] for o in ops] == ["ue_spawned", "ue_asset"] and all(o["app"] == "unreal" for o in ops)
    assert ops[1]["change"] == {"op": "asset", "kind": "material", "asset": "/Game/M/M_Rock", "checkpoint": "c3"}
    assert ctl.emitted == ["1", "2"]


def test_ue_undo_routes_to_the_editor(monkeypatch):
    from houdini_agent.plugins.unreal import client
    sent = []
    monkeypatch.setattr(client, "call", lambda name, args=None, timeout=None: sent.append((name, args)) or {"success": True})
    ctl = _Ctl()
    ctl.toast = type("T", (), {"emit": lambda self, x: None})()
    ctl._log_external = lambda m: None
    change = {"op": "deleted", "stash": "4", "labels": ["Lamp"]}
    assert ctl._do_undo({"app": "unreal", "op": "ue_deleted", "change": change})
    assert sent == [("undo_change", change)]
    monkeypatch.setattr(client, "call", lambda *a, **k: {"success": False, "error": "这些 actor 已经不在关卡里了"})
    assert not ctl._do_undo({"app": "unreal", "op": "ue_spawned", "change": {"op": "spawned"}})
