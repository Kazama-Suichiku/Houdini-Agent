# -*- coding: utf-8 -*-
"""对话标题：占位 → 模型生成的标题替换；用户这期间改过名则不覆盖。"""
import pytest

from houdini_agent.core import session_title as st


def test_clean_and_placeholder():
    assert st.placeholder("使用 blender创建一段\n精致的动画") == "使用 blender创建一段"
    assert st.clean("<think>x</think>标题：鹈鹕骑车动画。\n多余") == "鹈鹕骑车动画"
    assert st.clean("「Blender 鹈鹕骑车」") == "Blender 鹈鹕骑车"


def test_generate_reads_stream(monkeypatch):
    import importlib
    gen = importlib.reload(st).generate      # conftest 把 generate 换成了空实现
    class C:
        def chat_stream(self, **kw):
            assert kw["tools"] is None and kw["enable_thinking"] is False
            assert "鹈鹕" in kw["messages"][0]["content"]
            yield {"type": "content", "content": "Blender 鹈鹕"}
            yield {"type": "content", "content": "骑车动画"}
    assert gen(C(), "做一只鹈鹕骑车", "m", "p") == "Blender 鹈鹕骑车动画"


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtCore import QCoreApplication
    return QCoreApplication.instance() or QCoreApplication([])


def test_title_replaces_placeholder_unless_renamed(qapp):
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    c = Controller(ChatModel())
    s = c._sessions[c._active]
    s["title"] = "新对话"
    c._title_start(s, "使用 blender创建一段精致的 3D 动画")
    hold = s["title"]
    assert hold == "使用 blender创建一段"
    c._ui_title(s["id"], hold, "鹈鹕骑车动画")
    assert s["title"] == "鹈鹕骑车动画"
    c._ui_title(s["id"], hold, "别的标题")        # 标题已经不是占位（用户改过名）：不动
    assert s["title"] == "鹈鹕骑车动画"
