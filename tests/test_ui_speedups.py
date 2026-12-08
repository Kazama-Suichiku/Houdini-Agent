# -*- coding: utf-8 -*-
"""场景面板先查连接 + 批量写值、资产库列表缓存、应用内编辑记忆文件、斜杠命令菜单。"""
import json
import threading
import time

import pytest

pytest.importorskip("PySide6")


class _Sig:
    def __init__(self):
        self.calls = []

    def emit(self, *a):
        self.calls.append(a)


def _bind(obj, cls, *names):
    for n in names:
        setattr(obj, n, getattr(cls, n).__get__(obj))
    return obj


# ---------------- 场景面板 ----------------

class _Panels:
    pass


def _panels_obj():
    from houdini_agent.ui.mixins.scene_panel_mixin import ControllerScenePanelMixin as M
    o = _Panels()
    o.scenePanelsData = _Sig()
    o._panels_hip = ""
    o._panels_lock = threading.Lock()
    return _bind(o, M, "refreshScenePanels", "setScenePanelValues", "_emit_panels", "_panels_async", "_panels_online",
                 "_panels_cached", "_panels_backend")


def test_refresh_offline_answers_at_once_without_asking_houdini():
    o = _panels_obj()
    o._houdini_instances = {}
    o._panels_refresh_now = lambda *a, **k: pytest.fail("offline refresh must not query Houdini")
    o.refreshScenePanels("houdini")
    payload = json.loads(o.scenePanelsData.calls[-1][0])
    assert payload["error"] == "未连接 Houdini"


def test_refresh_is_coalesced_while_one_is_running():
    o = _panels_obj()
    o._houdini_instances = {"h": 1}
    gate, runs = threading.Event(), []
    o._panels_refresh_now = lambda *a, **k: (runs.append(1), gate.wait(2))
    o.refreshScenePanels("houdini")
    time.sleep(0.05)
    o.refreshScenePanels("houdini")          # 上一次还没回来：不再排队
    gate.set()
    time.sleep(0.1)
    assert runs == [1] and o._panels_refreshing_houdini is False


def test_set_values_writes_in_one_undo_step(monkeypatch):
    from houdini_agent.ui.mixins import scene_panel_mixin as m
    o = _panels_obj()
    o._panels_spec = {"panels": [{"id": "p", "controls": [
        {"id": "a", "node": "/obj/n", "parm": "x", "label": "密度"},
        {"id": "b", "node": "/obj/n", "parm": "y", "label": "高度"}]}]}
    monkeypatch.setattr(m.sp, "find_panel", lambda spec, pid: spec["panels"][0] if pid == "p" else None)
    monkeypatch.setattr(m.sp, "controls_of", lambda p: p["controls"])
    seen, done = [], threading.Event()
    monkeypatch.setattr(m.spt, "set_values", lambda ctl, sets, label: (seen.append((sets, label)), (None, []))[1])
    o._panels_refresh_now = lambda *a, **k: done.set()
    o.setScenePanelValues("houdini", "p", json.dumps({"a": 0.4, "b": 2, "gone": 1}))
    assert done.wait(2)
    sets, label = seen[0]
    assert [s["parm"] for s in sets] == ["x", "y"] and label == "scene panel: 2 个参数"


# ---------------- 资产库缓存 ----------------

def _lib_obj(monkeypatch, build):
    from houdini_agent.ui.mixins import meshy_mixin as m
    monkeypatch.setattr(m, "_meshy", object())
    o = _Panels()
    o.libraryChanged = _Sig()
    o._lib_cache, o._lib_rebuilding, o._lib_rebuild_again, o._lib_jobs = None, False, False, {}
    o._library_build = build
    return _bind(o, m.ControllerMeshyMixin, "libraryItems", "_library_rebuild")


def test_library_items_come_from_cache(monkeypatch):
    built = threading.Event()
    o = _lib_obj(monkeypatch, lambda: (built.set(), [{"id": "a", "name": "rock"}])[1])
    assert o.libraryItems() == []            # 没有缓存：先回空，后台算
    assert built.wait(2)
    time.sleep(0.05)
    assert o.libraryChanged.calls
    o._lib_jobs = {"a": "下载中…"}
    o._library_build = lambda: pytest.fail("cached list must not rebuild")
    assert o.libraryItems() == [{"id": "a", "name": "rock", "job": "下载中…"}]


def test_library_rebuild_requests_coalesce(monkeypatch):
    gate, runs = threading.Event(), []

    def build():
        runs.append(1)
        gate.wait(2)
        return []
    o = _lib_obj(monkeypatch, build)
    o._library_rebuild()
    time.sleep(0.05)
    for _ in range(5):
        o._library_rebuild()
    gate.set()
    for _ in range(40):
        if not o._lib_rebuilding:
            break
        time.sleep(0.05)
    assert len(runs) == 2 and len(o.libraryChanged.calls) == 1


# ---------------- 记忆文件 ----------------

def _mem_obj(monkeypatch, tmp_path):
    monkeypatch.setenv("HAGENT_HOME", str(tmp_path))
    from houdini_agent.ui.mixins.management_mixin import ControllerManagementMixin as M
    o = _Panels()
    o.toast, o.managementChanged = _Sig(), _Sig()
    o.tr = lambda s: s
    o._info = lambda *a: None
    o.app_active_hip = lambda: ""
    return _bind(o, M, "_editable_memory_path", "readMemoryFile", "writeMemoryFile", "editInstructions")


def test_memory_file_read_write_inside_app(monkeypatch, tmp_path):
    from houdini_agent.core import memory_files
    o = _mem_obj(monkeypatch, tmp_path)
    d = memory_files.global_dir()
    d.mkdir(parents=True, exist_ok=True)
    f = d / "units.md"
    f.write_text("旧", encoding="utf-8")
    r = o.readMemoryFile(str(f))
    assert r["ok"] and r["text"] == "旧" and r["name"] == "units.md"
    assert o.writeMemoryFile(str(f), "新内容") is True
    assert f.read_text(encoding="utf-8") == "新内容" and not list(d.glob("*.part"))
    assert o.managementChanged.calls


def test_memory_file_edit_refuses_other_paths(monkeypatch, tmp_path):
    o = _mem_obj(monkeypatch, tmp_path)
    other = tmp_path.parent / ("x_%d.md" % id(o))
    other.write_text("keep", encoding="utf-8")
    try:
        assert o.readMemoryFile(str(other))["ok"] is False
        assert o.writeMemoryFile(str(other), "evil") is False
        assert other.read_text(encoding="utf-8") == "keep"
    finally:
        other.unlink()


def test_edit_instructions_returns_editable_path(monkeypatch, tmp_path):
    o = _mem_obj(monkeypatch, tmp_path)
    p = o.editInstructions("user")
    assert p and o.readMemoryFile(p)["ok"]
    assert o.writeMemoryFile(p, "# 说明") is True


# ---------------- 斜杠命令菜单 ----------------

def test_slash_menu_hides_internal_skills_and_uses_short_titles():
    from houdini_agent.ui.mixins import slash_mixin as m
    o = _Panels()
    o._lang = "zh"
    o._slash_table = m.ControllerSlashMixin._slash_table.__get__(o)
    rows = o._slash_table()
    names = {r["cmd"][1:] for r in rows}
    assert not names & m._HIDDEN_SKILLS
    skills = [r for r in rows if r["kind"] == "skill"]
    assert skills and all(len(r["desc"]) <= 48 for r in skills)
    pyro = next(r for r in skills if r["cmd"] == "/pyro")
    assert pyro["desc"] == m._SKILL_TITLES["pyro"][0]
    o._lang = "en"
    pyro = next(r for r in o._slash_table() if r["cmd"] == "/pyro")
    assert pyro["desc"] == m._SKILL_TITLES["pyro"][1]


def test_unknown_skill_title_takes_first_clause():
    from houdini_agent.ui.mixins.slash_mixin import _skill_title
    assert _skill_title("my-skill", "Bake lightmaps — long reference text", False) == "Bake lightmaps"
    assert _skill_title("my-skill", "", True) == ""
