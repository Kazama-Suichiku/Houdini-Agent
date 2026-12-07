# -*- coding: utf-8 -*-
"""UMG 控件树工具（UE 侧）里不依赖编辑器的部分：值转 UE 文本（按属性当前值的字段理解列表、颜色、边距）、
控件树概要、画布锚点换算、检查点、工具注册。实机行为见 skills/ue-umg 的验证记录。"""
import importlib
import json
import sys
import types

import pytest


class _Lib:
    """假的 HoudiniAgentWidgetLibrary：属性存在字典里，记下 set 的文本。"""

    def __init__(self):
        self.values = {}
        self.sets = []
        self.slot = "CanvasPanelSlot"
        self.snaps = []
        self.released = []

    def get_widget_property(self, bp, w, path):
        return self.values.get((w, path), "")

    def set_widget_property(self, bp, w, path, text):
        self.sets.append((w, path, text))
        self.values[(w, path)] = text
        return True

    def describe_widget(self, bp, w):
        return json.dumps({"name": w, "slot_class": self.slot})

    def snapshot_widget_tree(self, bp):
        self.snaps.append(len(self.snaps))
        return "snap%d" % len(self.snaps)

    def release_widget_snapshot(self, h):
        self.released.append(h)


@pytest.fixture
def wm(monkeypatch):
    fake = types.ModuleType("unreal")
    lib = _Lib()
    fake.HoudiniAgentWidgetLibrary = lib
    fake.HoudiniAgentBlueprintGraphLibrary = types.SimpleNamespace(snapshot_graphs=lambda bp: "graphs")
    monkeypatch.setitem(sys.modules, "unreal", fake)
    sys.modules.pop("houdini_agent.plugins.unreal.ue_widget", None)
    mod = importlib.import_module("houdini_agent.plugins.unreal.ue_widget")
    mod._CHECKPOINTS.clear()
    mod._test_lib = lib
    return mod


MARGIN = "(Left=0.000000,Top=0.000000,Right=0.000000,Bottom=0.000000)"
LINEAR = "(R=1.000000,G=1.000000,B=1.000000,A=1.000000)"
SLATE = "(SpecifiedColor=(R=1.000000,G=1.000000,B=1.000000,A=1.000000),ColorUseRule=UseColor_Specified)"


def test_fields_top_level_only(wm):
    assert wm._fields(MARGIN) == ["Left", "Top", "Right", "Bottom"]
    assert wm._fields("(Minimum=(X=0,Y=0),Maximum=(X=1,Y=1))") == ["Minimum", "Maximum"]
    assert wm._fields(SLATE) == ["SpecifiedColor", "ColorUseRule"]
    assert wm._fields("Visible") == []


def test_text_by_current_shape(wm):
    t = wm._text
    assert t(True) == "true"
    assert t(42, "24.000000") == "42"
    assert t(0.5) == "0.5"
    assert t("Hello") == "Hello"
    assert t(8, MARGIN) == "(Left=8,Top=8,Right=8,Bottom=8)"
    assert t([4, 8], MARGIN) == "(Left=4,Top=8,Right=4,Bottom=8)"
    assert t([1, 2, 3, 4], MARGIN) == "(Left=1,Top=2,Right=3,Bottom=4)"
    assert t([64, 32], "(X=32.000000,Y=32.000000)") == "(X=64,Y=32)"
    assert t([0.2, 0.8, 0.3], LINEAR) == "(R=0.2,G=0.8,B=0.3,A=1)"
    assert t({"Value": 1, "SizeRule": "Fill"}) == "(Value=1,SizeRule=Fill)"
    with pytest.raises(ValueError):
        t([1, 2, 3], "(X=0,Y=0)")


def test_hex_colours_are_srgb(wm):
    # #FFFFFF → 线性 1；#808080 → 线性约 0.2159（取色器里的 sRGB 值，不是直接除 255）
    assert wm._text("#FFFFFF", LINEAR) == "(R=1,G=1,B=1,A=1)"
    r = wm._text("#80808080", LINEAR)
    assert r.startswith("(R=0.215861,G=0.215861,B=0.215861,A=0.50196")
    slate = wm._text("#FFFFFF", SLATE)
    assert slate == "(SpecifiedColor=(R=1,G=1,B=1,A=1),ColorUseRule=UseColor_Specified)"
    assert wm._text("#nothex", LINEAR) == "#nothex"


def test_tidy_and_outline(wm):
    assert wm._tidy("(Left=0.000000,Top=12.500000,A=1.000000,B=100)") == "(Left=0,Top=12.5,A=1,B=100)"
    node = {"name": "Root", "class": "CanvasPanel", "children": [
        {"name": "Title", "class": "TextBlock", "variable": True, "props": {"Text": "Hi"},
         "slot": {"ZOrder": "2"}, "children": []}]}
    assert wm._outline(node) == ["Root (CanvasPanel)", "  Title (TextBlock, var) | Text=Hi; slot: ZOrder=2"]


def test_canvas_layout_point_anchor(wm):
    lib = wm._test_lib
    lib.values[("Box", "Slot.LayoutData.Offsets")] = "(Left=0,Top=0,Right=100,Bottom=30)"
    done = wm._layout(None, "Box", {"anchor": "center", "size": [420, 360]})
    assert done["anchors"] == "(Minimum=(X=0.5,Y=0.5),Maximum=(X=0.5,Y=0.5))"
    assert done["offsets"] == "(Left=0,Top=0,Right=420,Bottom=360)"     # 点锚点：Right / Bottom 是宽高
    assert done["alignment"] == "(X=0.5,Y=0.5)"                          # 对齐点默认跟锚点一致


def test_canvas_layout_stretch_keeps_other_axis(wm):
    lib = wm._test_lib
    lib.values[("Bar", "Slot.LayoutData.Offsets")] = "(Left=0,Top=0,Right=100,Bottom=30)"
    done = wm._layout(None, "Bar", {"anchor": "bottom_stretch", "margin": [40, 0, 40, 0], "position": [0, -40], "size": [0, 16]})
    # 水平拉伸：Left / Right 是离边距离；竖直是点锚点：Top 是位置、Bottom 是高
    assert done["offsets"] == "(Left=40,Top=-40,Right=40,Bottom=16)"
    assert "alignment" not in done


def test_box_layout_and_wrong_slot_keys(wm):
    lib = wm._test_lib
    lib.slot = "VerticalBoxSlot"
    lib.values[("T", "Slot.Padding")] = MARGIN
    done = wm._layout(None, "T", {"padding": [0, 12], "h_align": "center", "fill": True})
    assert done == {"padding": "(Left=0,Top=12,Right=0,Bottom=12)", "h_align": "HAlign_Center",
                    "size_rule": "(Value=1,SizeRule=Fill)"}
    with pytest.raises(ValueError, match="CanvasPanel"):
        wm._layout(None, "T", {"anchor": "center"})
    with pytest.raises(ValueError, match="h_align"):
        wm._layout(None, "T", {"h_align": "middle"})
    lib.slot = ""
    with pytest.raises(ValueError, match="根控件"):
        wm._layout(None, "Root", {"padding": 4})


def test_checkpoint_once_per_turn_and_capped(wm, monkeypatch):
    bp = types.SimpleNamespace(get_path_name=lambda: "/Game/UI/WBP_A.WBP_A")
    assert wm._checkpoint(bp, "t1", "a")
    assert wm._checkpoint(bp, "t1", "again") is None
    monkeypatch.setattr(wm, "KEEP_CHECKPOINTS", 3)
    for i in range(5):
        wm._checkpoint(bp, "t%d" % (i + 2), "x")
    items = wm._CHECKPOINTS["/Game/UI/WBP_A.WBP_A"]
    assert len(items) == 3
    assert len(wm._test_lib.released) == 3            # 被挤掉的检查点释放 C++ 那边的控件树副本
    assert all(c["graphs"] == "graphs" for c in items)


def test_tools_registered(wm):
    assert set(wm.TOOLS) == {"widget_tree", "widget_edit", "widget_restore"}


def test_agent_specs():
    from houdini_agent.plugins.unreal import agent_tools
    names = {t["function"]["name"] for t in agent_tools.TOOLS}
    assert {"ue_widget_tree", "ue_widget_edit", "ue_widget_restore"} <= names
    assert "ue_widget_tree" in agent_tools.READONLY
    assert "ue_widget_edit" in agent_tools.CONFIRM and "ue_widget_restore" in agent_tools.CONFIRM
