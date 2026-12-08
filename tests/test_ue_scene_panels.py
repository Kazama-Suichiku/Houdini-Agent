# -*- coding: utf-8 -*-
"""UE 场景面板（App 侧）：定义校验、存进工程文件、按关卡显示、规范化 actor 路径、Agent 工具与界面路由。"""

import json
import threading

import pytest

from houdini_agent.core import scene_panels as sp
from houdini_agent.plugins.unreal import panels as uep

LEVEL = "/Game/Maps/Main"
SUN = LEVEL + ".Main:PersistentLevel.DirectionalLight_0"


class FakeUE:
    """假的 UE 客户端：panel_inspect 按 node 给状态，panel_set 记下写入。"""

    class BridgeBusyError(Exception):
        pass

    class BridgeNoReplyError(Exception):
        pass

    def __init__(self, project, level=LEVEL, old_bridge=False):
        self.project, self.level, self.old_bridge = project, level, old_bridge
        self.sets = []

    def discover(self, prune=True):
        return [{"active": True, "project": self.project, "port": 45300}]

    def registrations(self):
        return [{"port": 45300}]

    def call(self, name, args=None, timeout=None):
        if self.old_bridge:
            return {"success": False, "error": "UE 侧没有工具 %s" % name}
        if name == "panel_set":
            self.sets.append(args)
            return {"success": True, "result": {"done": [s["node"] for s in args["sets"]], "errors": []}}
        out = {}
        for c in args.get("controls") or []:
            if c["node"] == "Sun":
                out[c["id"]] = {"ok": True, "kind": "float", "value": 8.0, "target_name": "Sun", "canonical": SUN,
                                "target_kind": "actor"}
            elif c["node"].startswith("/Game/"):
                out[c["id"]] = {"ok": True, "kind": "float", "value": 2.0, "target_name": "MI_Trail",
                                "canonical": c["node"], "target_kind": "asset"}
            elif c["node"] == SUN:
                out[c["id"]] = {"ok": True, "kind": "float", "value": 8.0, "target_name": "Sun", "canonical": SUN,
                                "target_kind": "actor"}
            else:
                out[c["id"]] = {"ok": False, "reason": "找不到 %s" % c["node"]}
        return {"success": True, "result": {"controls": out, "level": self.level}}


@pytest.fixture
def ue(tmp_path, monkeypatch):
    proj = tmp_path / "Demo" / "Demo.uproject"
    proj.parent.mkdir()
    proj.write_text("{}", encoding="utf-8")
    fake = FakeUE(str(proj))
    monkeypatch.setattr(uep, "_client", lambda: fake)
    return fake


def _panel(**over):
    p = {"id": "look", "title": "画面", "groups": [{"title": "光", "controls": [
        {"id": "sun", "label": "太阳亮度", "node": "Sun", "parm": "intensity", "min": 0, "max": 20}]}]}
    p.update(over)
    return p


def test_normalize_unreal_takes_labels_and_asset_paths():
    p, problems = sp.normalize_panel(_panel(), app="unreal")
    assert not problems and p["scope"] == [] and sp.controls_of(p)[0]["node"] == "Sun"
    bad = _panel(groups=[{"title": "x", "controls": [{"label": "a", "node": "", "parm": ""}]}])
    _, problems = sp.normalize_panel(bad, app="unreal")
    assert any("node" in x for x in problems) and any("parm" in x for x in problems)
    _, problems = sp.normalize_panel(_panel())          # Houdini 仍要求完整节点路径
    assert any("完整路径" in x for x in problems)
    assert sp.panel_link({"id": "look", "title": "画面"}, "unreal") == "[打开《画面》面板](hagent://panel/unreal/look)"


def test_save_stores_canonical_actor_path_and_level(ue):
    res = uep.save_panel(_panel())
    assert res["success"] and "hagent://panel/unreal/look" in res["result"]
    stored = json.loads(uep.spec_file(ue.project).read_text(encoding="utf-8"))["panels"][0]
    assert stored["level"] == LEVEL and sp.controls_of(stored)[0]["node"] == SUN      # 改 label 不失效


def test_asset_only_panel_is_project_wide_and_levels_filter(ue):
    mat = {"id": "mat", "title": "材质", "groups": [{"title": "m", "controls": [
        {"id": "glow", "label": "发光", "node": "/Game/FX/MI_Trail", "parm": "Glow"}]}]}
    assert uep.save_panel(mat)["success"] and uep.save_panel(_panel())["success"]
    spec, level, err = uep.load_spec()
    assert level == LEVEL and {p["id"] for p in spec["panels"]} == {"mat", "look"}
    ue.level = "/Game/Maps/Other"
    spec, level, _ = uep.load_spec()
    assert [p["id"] for p in spec["panels"]] == ["mat"] and [p["id"] for p in spec["_hidden"]] == ["look"]
    assert uep.save_spec(None, spec) == ""         # 别的关卡的面板原样写回，不丢
    assert {p["id"] for p in uep.read_file(ue.project)["panels"]} == {"mat", "look"}
    assert "属于关卡" in uep.handle("ue_get_panel", {"panel": "look"})["error"]


def test_bad_binding_rejects_the_whole_panel(ue):
    p = _panel(groups=[{"title": "光", "controls": [
        {"id": "sun", "label": "太阳", "node": "Sun", "parm": "intensity"},
        {"id": "gone", "label": "没了", "node": "Ghost", "parm": "intensity"}]}])
    res = uep.save_panel(p)
    assert not res["success"] and "Ghost" in res["error"] and not uep.spec_file(ue.project).exists()


def test_old_bridge_and_no_editor_explain_themselves(ue, monkeypatch):
    ue.old_bridge = True
    spec, _, err = uep.load_spec()
    assert spec is None and "重启 UE" in err
    monkeypatch.setattr(FakeUE, "discover", lambda self, prune=True: [])
    assert uep.NOT_CONNECTED in uep.handle("ue_list_panels", {})["error"]


def test_delete_last_panel_removes_the_file(ue):
    uep.save_panel(_panel())
    assert uep.handle("ue_delete_panel", {"panel": "画面"})["success"]
    assert not uep.spec_file(ue.project).exists()


def test_agent_tool_saves_and_refreshes_the_side_bar(ue):
    from houdini_agent.plugins.unreal import agent_tools
    seen = []

    class Ctx:
        def app_scene_panels_changed(self, spec, updated_id="", app="houdini"):
            seen.append(app)
    res = agent_tools.handle(Ctx(), "ue_save_panel", {"panel": _panel()})
    assert res["success"] and "_panels_changed" not in res and seen == ["unreal"]
    assert "ue_save_panel" in agent_tools.CONFIRM and "ue_get_panel" in agent_tools.READONLY


def test_side_bar_writes_go_to_unreal_in_one_step(ue):
    from houdini_agent.ui.mixins.scene_panel_mixin import ControllerScenePanelMixin as M

    class Sig:
        def __init__(self):
            self.calls = []

        def emit(self, x):
            self.calls.append(x)

    o = type("O", (), {})()
    for n in ("setScenePanelValues", "refreshScenePanels", "_emit_panels", "_panels_async", "_panels_online",
              "_panels_cached", "_panels_backend", "_panels_load", "_panels_refresh_now"):
        setattr(o, n, getattr(M, n).__get__(o))
    o.scenePanelsData, o._panels_lock, o._panels_hip = Sig(), threading.RLock(), ""
    o._panels_spec, o._ue_panels_level = sp.empty_spec(), ""
    uep.save_panel(_panel())
    o._ue_panels_spec, _, _ = uep.load_spec()
    o.setScenePanelValues("unreal", "look", json.dumps({"sun": 12}))
    for _ in range(100):
        if o.scenePanelsData.calls:
            break
        threading.Event().wait(0.02)
    assert ue.sets and ue.sets[0]["sets"] == [{"node": SUN, "parm": "intensity", "value": 12}]
    assert ue.sets[0]["label"] == "scene panel: 太阳亮度"
    payload = json.loads(o.scenePanelsData.calls[-1])
    assert payload["app"] == "unreal" and payload["hip"] == LEVEL and payload["status"]["sun"]["ok"]
