# -*- coding: utf-8 -*-
"""Meshy 工具 schema 与工具集合的自洽性测试。"""
from houdini_agent.meshy import schemas as s


def _names():
    return {t["function"]["name"] for t in s.MESHY_TOOLS}


def test_all_tools_have_wellformed_schema():
    for t in s.MESHY_TOOLS:
        assert t.get("type") == "function"
        fn = t.get("function") or {}
        assert isinstance(fn.get("name"), str) and fn["name"]
        assert isinstance(fn.get("description"), str) and fn["description"]
        params = fn.get("parameters") or {}
        assert params.get("type") == "object"
        assert isinstance(params.get("properties"), dict)


def test_tool_names_unique():
    names = [t["function"]["name"] for t in s.MESHY_TOOLS]
    assert len(names) == len(set(names))


def test_expected_tool_count_and_membership():
    names = _names()
    assert names == s.ALL_TOOL_NAMES
    # 2.1+: 移除 meshy_text_to_3d / meshy_concept_to_3d（画廊）——
    # 文字→3D 统一走 meshy_text_to_image → agent 自看自选 → meshy_image_to_3d。
    # 对齐官网新增 meshy_multi_image_to_3d（1–4 视角照片 → 3D，几何更准）。
    assert len(names) == 14
    for expected in ("meshy_image_to_3d", "meshy_multi_image_to_3d",
                     "meshy_text_to_image",
                     "meshy_image_to_image", "meshy_retexture",
                     "meshy_remesh", "meshy_balance", "meshy_task_status",
                     "import_3d_asset", "export_node_to_glb",
                     "meshy_rig", "meshy_search_animations", "meshy_animate",
                     "import_rigged_character"):
        assert expected in names
    for removed in ("meshy_text_to_3d", "meshy_concept_to_3d"):
        assert removed not in names


def test_category_sets_are_subsets_of_all():
    for category in (s.NETWORK_TOOLS, s.VISION_RETURN_TOOLS, s.HOUDINI_TOOLS,
                     s.CONFIRM_TOOLS, s.MUTATING_TOOLS, s.LOCAL_TOOLS):
        assert category <= s.ALL_TOOL_NAMES


def test_network_and_houdini_tools_disjoint():
    # 网络工具(app 侧)与 Houdini 工具(主线程)不应重叠
    assert not (s.NETWORK_TOOLS & s.HOUDINI_TOOLS)


def test_vision_return_tools_are_plain_network_tools():
    # 生图工具已去画廊化：普通网络工具，结果以图片回传给 agent 自主决策
    assert s.VISION_RETURN_TOOLS == frozenset(
        {"meshy_text_to_image", "meshy_image_to_image"})
    assert s.VISION_RETURN_TOOLS <= s.NETWORK_TOOLS


def test_confirm_gate_removed_by_design():
    # 用户拍板：Meshy 全链路不拦（确认门整体移除）
    assert s.CONFIRM_TOOLS == frozenset()


def test_houdini_tools_exact():
    assert s.HOUDINI_TOOLS == frozenset(
        {"import_3d_asset", "import_rigged_character", "export_node_to_glb"})


def test_local_tools_free_and_isolated():
    # 本地检索工具：免费、不联网、与网络/Houdini 工具不重叠
    assert s.LOCAL_TOOLS == frozenset({"meshy_search_animations"})
    assert not (s.LOCAL_TOOLS & s.NETWORK_TOOLS)
    assert not (s.LOCAL_TOOLS & s.HOUDINI_TOOLS)
    assert not (s.LOCAL_TOOLS & s.CONFIRM_TOOLS)


def test_rig_animate_are_network_tools():
    # 绑定/套动作：烧 credits 的网络工具（确认门已按设计整体移除）
    for t in ("meshy_rig", "meshy_animate"):
        assert t in s.NETWORK_TOOLS
    # 套动作产物导入会建节点 → 计入会修改场景的工具
    assert "import_rigged_character" in s.MUTATING_TOOLS


def test_houdini_handler_dispatch():
    """Houdini 侧 Meshy 工具由 HoudiniMCP 经 houdini_handler() 分派（不再经工具注册表）。"""
    from houdini_agent import meshy
    from houdini_agent.meshy import houdini_io
    for name in meshy.HOUDINI_TOOLS:
        assert meshy.houdini_handler(name) is getattr(houdini_io, name)
    assert meshy.houdini_handler("meshy_text_to_3d") is None
    assert meshy.houdini_handler("create_node") is None
