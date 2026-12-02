# -*- coding: utf-8 -*-
"""插件框架（houdini_agent/plugins）：发现、启停、工具只按需注入、skill 归属、上下文归类。"""

from houdini_agent import plugins
from houdini_agent.core import app_tools
from houdini_agent.core.app_tools import tool_search


class FakeSession:
    def __init__(self, tools):
        self.tools = tools


class FakeCtx:
    def __init__(self, session):
        self.app_session = session

    def app_model_info(self):
        return {"mode": "Agent"}


def _names(tools):
    return {(t.get("function") or {}).get("name") for t in tools}


def _session_tools():
    """与 BaseAgentSession._init_common 相同的组装方式。"""
    from houdini_agent.utils.ai_client import HOUDINI_TOOLS
    from houdini_agent import meshy
    tools = list(HOUDINI_TOOLS) + list(meshy.MESHY_TOOLS)
    have = _names(tools)
    return tools + [t for t in app_tools.all_schemas() if t["function"]["name"] not in have]


def _ue():
    return set(plugins.tool_names("unreal"))


def test_unreal_plugin_discovered():
    p = plugins.get("unreal")
    assert p and p.default_enabled and plugins.is_enabled("unreal")
    assert len(_ue()) >= 20 and all(n.startswith("ue_") for n in _ue())
    assert {"ue-editor-core", "ue-pcg", "ue-world"} <= set(plugins.skill_names("unreal"))
    d = plugins.describe("en")[0]
    assert d["id"] == "unreal" and d["enabled"] and d["name"] == "Unreal Engine"


def test_plugin_tools_only_sent_after_tool_search():
    ue = _ue()
    sess = FakeSession(_session_tools())
    assert not _names(sess.tools) & ue                      # 初始列表里没有插件工具的定义
    tool_search.apply(sess)
    assert not _names(sess.tools) & ue                      # 请求里也没有
    index = sess.tools[-1]["function"]["description"]
    assert all(n in index for n in ue)                      # 只在 tool_search 索引里各占一行
    r = tool_search.handle(FakeCtx(sess), "tool_search", {"query": "select:ue_status,ue_list_actors"})
    assert r["success"]
    assert _names(sess.tools) & ue == {"ue_status", "ue_list_actors"}


def test_disable_removes_tools_skills_and_index(tmp_path):
    from houdini_agent.skills import list_skills, reload_skills
    ue = _ue()
    sess = FakeSession(_session_tools())
    tool_search.apply(sess)
    tool_search.handle(FakeCtx(sess), "tool_search", {"query": "select:ue_status"})
    try:
        plugins.set_enabled("unreal", False)
        assert not plugins.is_enabled("unreal") and plugins.state_file().is_file()
        assert not set(app_tools.names(app_tools.all_schemas(include_deferred=True))) & ue
        assert not app_tools.deferred_names() & ue
        assert app_tools.dispatch(object(), "ue_status", {}) is None
        reload_skills()
        assert not any(s["name"].startswith("ue-") for s in list_skills())
        tool_search.refresh_plugins(sess)
        assert not _names(sess.tools) & ue                          # 已加载的也被移除
        assert "ue_status" not in sess.tools[-1]["function"]["description"]

        plugins.set_enabled("unreal", True)
        reload_skills()
        assert any(s["name"] == "ue-editor-core" and s["source"] == "plugin:unreal" for s in list_skills())
        tool_search.refresh_plugins(sess)
        assert not _names(sess.tools) & ue                          # 重新启用：回到只在索引里
        assert all(n in sess.tools[-1]["function"]["description"] for n in ue)
        assert [t["function"]["name"] for t in sess.tools].count("tool_search") == 1
    finally:
        plugins.set_enabled("unreal", True)
        reload_skills()


def test_plugin_skills_not_in_system_prompt():
    from houdini_agent.core.system_prompt import build_system_prompt
    assert "`ue-" not in build_system_prompt()


def test_context_tool_buckets():
    from houdini_agent.ui.controller_shared import tool_bucket
    assert tool_bucket("mcp__fs__read") == "mcp"
    assert tool_bucket("ue_execute_python") == "plugin"
    assert tool_bucket("create_node") == tool_bucket("tool_search") == "system"


def test_stop_reaches_enabled_plugins(monkeypatch):
    from houdini_agent.plugins.unreal import client
    called = []
    monkeypatch.setattr(client, "stop_all", lambda: called.append(1))
    plugins.stop_all()
    assert called == [1]
