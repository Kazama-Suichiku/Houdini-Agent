# -*- coding: utf-8 -*-
"""工具返回 → 给模型的文字：正文之外的字段不丢，图片不漏进去，纯文字结果一字不变。"""
import json

import pytest

from houdini_agent.utils.ai_client_context import AIClientContextMixin


@pytest.fixture
def show(tmp_path, monkeypatch):
    import houdini_agent.utils.app_dirs as ad
    monkeypatch.setattr(ad, "data_path", lambda *p: tmp_path.joinpath(*p))
    c = AIClientContextMixin.__new__(AIClientContextMixin)
    return c._compress_tool_result


def test_text_only_results_are_unchanged(show):
    assert show("create_node", {"success": True, "result": "已创建 /obj/a", "error": ""}) == "已创建 /obj/a"
    assert show("create_node", {"success": True, "result": "ok", "_cook_note": "note", "_undo_snapshot": {"a": 1}}) == "ok\nnote"
    assert show("execute_python", {"success": False, "error": "[部分输出]\nabc\n\nboom", "result": "abc\n"}) == "[部分输出]\nabc\n\nboom"
    assert show("x", {"success": False, "error": "忙", "busy": True, "result": "", "data": {}}) == "忙"
    assert show("x", {"success": True, "result": "下载到 C:/a/b.glb", "data": {"glb": "C:/a/b.glb"}, "id": 3}) == "下载到 C:/a/b.glb"
    assert show("x", {"success": True, "result": "已写入 C:/a/b.md", "path": "C:/a/b.md"}) == "已写入 C:/a/b.md"
    assert show("x", {"success": False}) == "未知错误"


def test_flat_unity_result_reaches_the_model(show):
    out = json.loads(show("unity_get_editor_state", {"success": True, "scene": "Main", "playing": False, "dirty": 0,
                                                     "selection": [], "note": None}))
    assert out == {"scene": "Main", "playing": False, "dirty": 0}


def test_side_fields_and_failure_details(show):
    out = show("blender_modify_objects", {"success": True, "result": "改了 1 个", "property_errors": {"Cube": {"foo": "没有这个属性"}}})
    assert out == '改了 1 个\n{"property_errors":{"Cube":{"foo":"没有这个属性"}}}'
    out = show("ue_cpp_build", {"success": False, "error": "编译失败（1 个错误）",
                                "result": {"errors": [{"file": "A.cpp", "line": 3, "text": "C2065"}]}})
    assert out.startswith("编译失败（1 个错误）\n") and "C2065" in out


def test_no_image_data(show):
    b64 = "iVBORw0KGgo" * 400
    out = show("x", {"success": True, "result": "截图", "_viewport_image": b64, "image": b64, "thumb": "data:image/png;base64,AAAA",
                     "nested": {"_b64": b64, "raw": b"\0" * 99, "width": 5}})
    assert "iVBORw0KGgo" not in out and "AAAA" not in out and '"width":5' in out and "已省略" in out


def test_side_fields_are_capped(show):
    rows = {"success": True, "items": [{"name": "物体%d" % i} for i in range(5000)]}
    assert len(show("unity_list_objects", rows)) < 8300
    assert len(show("unity_x", dict(rows, result="y" * 9000))) < 10600
    assert len(show("unity_x", dict(rows, success=False, error="y" * 9000))) < 8600
