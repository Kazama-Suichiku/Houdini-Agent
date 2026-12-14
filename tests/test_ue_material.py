# -*- coding: utf-8 -*-
"""材质节点图工具（UE 侧）里不依赖编辑器的部分：孤立节点自检、节点一行摘要、材质输出别名、属性值转 UE 文本、工具注册。"""
import importlib
import sys
import types

import pytest


@pytest.fixture
def mat(monkeypatch):
    fake = types.ModuleType("unreal")
    fake.MaterialProperty = types.SimpleNamespace(MP_BASE_COLOR=1, MP_ROUGHNESS=2, MP_WORLD_POSITION_OFFSET=3,
                                                  MP_EMISSIVE_COLOR=4)
    monkeypatch.setitem(sys.modules, "unreal", fake)
    sys.modules.pop("houdini_agent.plugins.unreal.ue_material", None)
    return importlib.import_module("houdini_agent.plugins.unreal.ue_material")


def _n(name, cls, inputs=(), **kw):
    return dict(kw, name=name, **{"class": "MaterialExpression" + cls},
                inputs=[{"input": i, "from": f, "from_output": ""} for i, f in inputs])


def test_orphans_and_unused_parameters(mat):
    graph = {"outputs": [{"property": "BaseColor", "from": "Mul"}], "nodes": [
        _n("Mul", "Multiply", [("A", "Tex"), ("B", "")]),
        _n("Tex", "TextureSample"),
        _n("Lost", "ScalarParameter", props={"ParameterName": "Lost"}),
        _n("Decl", "NamedRerouteDeclaration", [("", "Src")], caption="Mask"),
        _n("Src", "Constant"),
        _n("Use", "NamedRerouteUsage", caption="Mask"),
        _n("Add", "Add", [("A", "Use")]),
        _n("Out", "FunctionOutput", [("", "Add")]),
        _n("In", "FunctionInput")]}
    chk = mat._check(graph)
    assert chk == {"orphans": ["Lost"], "unused_parameters": ["Lost"]}


def test_compact_names_unnamed_inputs(mat):
    node = {"name": "Out", "class": "MaterialExpressionFunctionOutput", "caption": "Output X",
            "props": {"OutputName": "X", "Bias": "0.000000", "A": "None"},
            "inputs": [{"input": "None", "from": "Mul", "from_output": "RGB"}, {"input": "B", "from": ""}]}
    c = mat._compact(node)
    assert c["class"] == "FunctionOutput" and c["props"] == {"OutputName": "X"}
    assert c["in"] == ["(default)←Mul.RGB"] and c["open_inputs"] == ["B"]


def test_material_property_aliases(mat):
    assert mat._material_property("BaseColor") == 1
    assert mat._material_property("roughness") == 2
    assert mat._material_property("WPO") == 3 and mat._material_property("emissive") == 4
    with pytest.raises(ValueError):
        mat._material_property("Sparkle")


def test_prop_text(mat):
    assert mat._prop_text(True) == "True" and mat._prop_text(0.5) == "0.5" and mat._prop_text(3) == "3"
    assert mat._prop_text("(R=1,G=0,B=0,A=1)") == "(R=1,G=0,B=0,A=1)"
    with pytest.raises(ValueError):
        mat._prop_text([1, 2])


def test_material_tools_registered():
    from houdini_agent.plugins.unreal import agent_tools
    from houdini_agent.utils import tool_concurrency
    names = {t["function"]["name"] for t in agent_tools.TOOLS}
    assert {"ue_material_graph", "ue_material_edit", "ue_material_restore", "ue_material_node_types"} <= names
    assert {"ue_material_graph", "ue_material_node_types"} <= agent_tools.READONLY
    assert "ue_material_edit" in agent_tools.CONFIRM and "ue_material_restore" in agent_tools.CONFIRM
    assert tool_concurrency.is_safe("ue_material_graph") and not tool_concurrency.is_safe("ue_material_edit")


def test_edit_passes_turn_for_checkpoints(monkeypatch):
    from houdini_agent.plugins.unreal import agent_tools, client
    sent = []
    monkeypatch.setattr(client, "call", lambda name, args=None, timeout=None: sent.append((name, args)) or {"success": True})
    ctx = types.SimpleNamespace(_turn_id="abc123")
    agent_tools.handle(ctx, "ue_material_edit", {"asset": "/Game/M", "ops": []})
    assert sent == [("material_edit", {"asset": "/Game/M", "ops": [], "_turn": "abc123"})]
