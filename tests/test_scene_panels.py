# -*- coding: utf-8 -*-
"""场景面板：定义校验、覆盖范围、改名改写、给模型的概况与回合结束提醒。"""
from houdini_agent.core import scene_panels as sp

PANEL = {"title": "森林", "groups": [
    {"title": "地形", "controls": [
        {"label": "山的高度", "node": "/obj/terrain/noise1", "parm": "amp", "min": 0, "max": 500},
        {"label": "侵蚀", "node": "/obj/terrain/erode1", "parm": "rate"}]},
    {"title": "植被", "controls": [{"label": "密度", "node": "/obj/forest/scatter1", "parm": "density", "id": "dens"}]}],
    "presets": [{"name": "茂密", "values": {"dens": 3, "nope": 1}}]}


def _spec():
    p, problems = sp.normalize_panel(PANEL)
    assert not problems
    return {"version": 1, "panels": [p]}


def test_normalize_fills_ids_scope_and_filters_presets():
    p = _spec()["panels"][0]
    assert p["id"] == "panel"                    # 标题全是中文时退回默认 id
    assert p["scope"] == ["/obj"]                # 控件节点的公共父网络
    ids = [c["id"] for c in sp.controls_of(p)]
    assert len(set(ids)) == 3 and "dens" in ids
    assert p["presets"] == [{"name": "茂密", "values": {"dens": 3}}]


def test_normalize_rejects_bad_controls():
    bad = {"title": "x", "groups": [{"title": "g", "controls": [{"label": "", "node": "noise1", "parm": "", "min": 5, "max": 1}]}]}
    p, problems = sp.normalize_panel(bad)
    assert p is None and len(problems) >= 3


def test_covering_and_rename():
    spec = _spec()
    assert sp.covering_panels(spec, "/obj/terrain/new_node")
    assert not sp.covering_panels(spec, "/out/karma1")
    assert sp.rewrite_paths(spec, "/obj/terrain", "/obj/land") == 2
    nodes = [c["node"] for c in sp.controls_of(spec["panels"][0])]
    assert "/obj/land/noise1" in nodes and "/obj/terrain/noise1" not in nodes


def test_summary_and_nudges():
    spec = _spec()
    p = spec["panels"][0]
    dens = next(c["id"] for c in sp.controls_of(p) if c["label"] == "密度")
    status = {dens: {"ok": False, "reason": "节点不存在"}}
    text = sp.summary_text(spec, status)
    assert "森林" in text and "1 个失效" in text
    assert sp.summary_text(sp.empty_spec()) == ""
    # 改了覆盖范围却没更新 → 提醒；更新过 → 只剩失效绑定提醒；都没有 → None
    assert "没有更新" in sp.nudge_message(spec, [p["id"]], [], [], {})
    assert "失效" in sp.nudge_message(spec, [], [], [], status)
    assert sp.nudge_message(spec, [p["id"]], [p["id"]], [], {}) is None
    # 新建一批没有面板的节点 → 建议做面板
    created = ["/obj/city/n%d" % i for i in range(sp.UNPANELED_NODES_NUDGE)]
    assert "还没有场景面板" in sp.nudge_message(spec, [], [], created, {})


def test_parse_spec_tolerates_garbage():
    assert sp.parse_spec("not json") == sp.empty_spec()
    assert sp.parse_spec(None)["panels"] == []
