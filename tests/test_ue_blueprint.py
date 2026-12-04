# -*- coding: utf-8 -*-
"""蓝图节点图工具（UE 侧）里不依赖编辑器的部分：节点一行摘要、执行流概要、残留节点自检、检查点、值转 UE 文本、类查找。"""
import importlib
import sys
import types

import pytest


@pytest.fixture
def bpm(monkeypatch):
    fake = types.ModuleType("unreal")
    classes = {"/Script/Engine.KismetSystemLibrary": "KSL", "/Script/BlueprintGraph.K2Node_IfThenElse": "IfThenElse"}
    fake.load_class = lambda outer, path: classes.get(path)
    fake.Actor = types.SimpleNamespace(static_class=lambda: "ActorClass")
    monkeypatch.setitem(sys.modules, "unreal", fake)
    sys.modules.pop("houdini_agent.plugins.unreal.ue_blueprint", None)
    mod = importlib.import_module("houdini_agent.plugins.unreal.ue_blueprint")
    mod._CHECKPOINTS.clear()
    return mod


def _pin(name, d, t="exec", links=(), **kw):
    return dict(kw, name=name, dir=d, type=t, links=list(links))


def _node(name, cls="K2Node_CallFunction", title=None, pins=(), **kw):
    return dict(kw, name=name, title=title or name, pins=list(pins), **{"class": cls})


def _graph():
    return {"nodes": [
        _node("Ev", "K2Node_Event", "Event BeginPlay", [_pin("then", "out", links=["Br.execute"])], event="ReceiveBeginPlay"),
        _node("Get", "K2Node_VariableGet", "Get bOpen", [_pin("bOpen", "out", "bool", ["Br.Condition"])], variable="bOpen"),
        _node("Br", "K2Node_IfThenElse", "Branch", [
            _pin("execute", "in", links=["Ev.then"]), _pin("Condition", "in", "bool", ["Get.bOpen"]),
            _pin("then", "out", links=["P.execute"], label="True"), _pin("else", "out", links=["D.execute"], label="False")]),
        _node("P", title="Print String", pins=[_pin("execute", "in", links=["Br.then"]),
                                                _pin("InString", "in", "string", default="hi")],
              function="KismetSystemLibrary.PrintString", development_only=True),
        _node("D", title="Delay", pins=[_pin("execute", "in", links=["Br.else"]), _pin("Duration", "in", "float")]),
        _node("Tick", "K2Node_Event", "Event Tick", [_pin("then", "out")], event="ReceiveTick"),
        _node("Lost", title="Destroy Actor", pins=[_pin("execute", "in")]),
        _node("Pure", title="Make Vector", pins=[_pin("X", "in", "float", default="1.0"), _pin("ReturnValue", "out", "struct")]),
        _node("Box", "EdGraphNode_Comment", text="Door", nodes=["Ev", "Br"]),
    ]}


def test_outline_follows_exec_with_branch_labels(bpm):
    assert bpm._outline(_graph()) == ["Event BeginPlay → Branch[True: Print String; False: Delay]",
                                      "Event Tick（没接任何节点）"]


def test_outline_marks_loops(bpm):
    g = {"nodes": [_node("Ev", "K2Node_Event", "Ev", [_pin("then", "out", links=["A.execute"])], event="X"),
                   _node("A", title="A", pins=[_pin("then", "out", links=["B.execute"])]),
                   _node("B", title="B", pins=[_pin("then", "out", links=["A.execute"])])]}
    assert bpm._outline(g) == ["Ev → A → B → ↺A"]


def test_unused_finds_dangling_exec_and_pure_nodes(bpm):
    assert bpm._unused(_graph()) == ["Lost", "Pure"]


def test_compact(bpm):
    g = {n["name"]: n for n in _graph()["nodes"]}
    br = bpm._compact(g["Br"])
    assert br["exec"] == ["then→P", "else→D"] and br["in"] == ["Condition←Get.bOpen"]
    p = bpm._compact(g["P"])
    assert p["function"] == "KismetSystemLibrary.PrintString" and p["defaults"] == {"InString": "hi"}
    assert p["development_only"] is True
    assert bpm._compact(g["D"])["open_inputs"] == ["Duration:float"]
    assert bpm._compact(g["Pure"])["outputs"] == ["ReturnValue:struct"]
    assert bpm._compact(g["Box"]) == {"name": "Box", "comment_box": "Door", "nodes": ["Ev", "Br"]}


def test_json_text(bpm):
    assert bpm._json_text(True) == "true"
    assert bpm._json_text([1, 2, 3]) == "1.0,2.0,3.0"
    assert bpm._json_text(0.5) == "0.5"


def test_class_lookup(bpm):
    assert bpm._owner_class("Actor") == "ActorClass"
    assert bpm._owner_class("KismetSystemLibrary") == "KSL"   # Python 里叫 SystemLibrary，按 /Script 路径兜底
    assert bpm._owner_class("NoSuchThing") is None
    assert bpm._node_class("IfThenElse") == "IfThenElse"
    with pytest.raises(ValueError):
        bpm._node_class("Nope")


def test_checkpoint_once_per_turn_and_capped(bpm, monkeypatch):
    lib = types.SimpleNamespace(snapshot_graphs=lambda bp: "T3D")
    monkeypatch.setattr(bpm, "_lib", lambda: lib)
    bp = types.SimpleNamespace(get_path_name=lambda: "/Game/BP/BP_Door.BP_Door")
    assert bpm._checkpoint(bp, "t1", "a")
    assert bpm._checkpoint(bp, "t1", "b") is None
    for i in range(bpm.KEEP_CHECKPOINTS + 3):
        bpm._checkpoint(bp, "t%d" % (i + 2), "x")
    assert len(bpm._CHECKPOINTS["/Game/BP/BP_Door.BP_Door"]) == bpm.KEEP_CHECKPOINTS


def test_tools_registered(bpm):
    assert set(bpm.TOOLS) == {"blueprint_graph", "blueprint_edit", "blueprint_restore", "blueprint_node_types"}
