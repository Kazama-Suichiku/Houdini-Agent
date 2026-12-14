# -*- coding: utf-8 -*-
"""插件框架（houdini_agent/plugins）：发现、启停、工具只按需注入、skill 归属、上下文归类。"""

import re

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
    d = {x["id"]: x for x in plugins.describe("en")}
    assert [x["id"] for x in plugins.describe()][:5] == ["core", "houdini", "blender", "unity", "unreal"]
    assert d["unreal"]["enabled"] and d["unreal"]["name"] == "Unreal Engine" and d["unreal"]["kinds"] == ["app", "skills"]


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


def test_system_prompt_has_plugin_section_only_when_enabled():
    """插件启用时它的 prompt.md 拼进系统提示词（身份里也列出这个软件）；「其它 skill」索引永远不列插件 skill。"""
    from houdini_agent.core.system_prompt import build_system_prompt, _other_skills_text
    from houdini_agent.skills import reload_skills
    p = build_system_prompt("en")
    assert "(Houdini, Blender, Unity and Unreal Engine)" in p and "run_skill('ue-editor-core')" in p and "`ue-pcg`" in p and "`ue_import_files`" in p
    assert "Houdini (scene tools over the Houdini bridge)" in p
    assert "`ue-" not in _other_skills_text()
    try:
        plugins.set_enabled("unreal", False)
        reload_skills()
        p2 = build_system_prompt("en")
        assert "(Houdini, Blender and Unity)" in p2 and "`ue-" not in p2 and "`ue_" not in p2
    finally:
        plugins.set_enabled("unreal", True)
        reload_skills()


def test_plugin_prompt_names_real_tools_and_skills():
    """prompt.md 里点名的 ue_* 工具和 ue-* skill、plugin.json 的 core_tools 都必须真实存在。"""
    text = plugins.prompt_text("unreal")
    tools = set(re.findall(r"`(ue_[a-z_]+)`", text))
    skills = set(re.findall(r"`(ue-[a-z-]+)`", text))
    assert tools and tools <= _ue(), tools - _ue()
    assert skills and skills <= set(plugins.skill_names("unreal")), skills - set(plugins.skill_names("unreal"))
    assert set(plugins.get("unreal").core_tools) <= _ue()


def test_connected_app_promotes_core_tools_and_reminds(monkeypatch):
    """每轮开始：列出已连接的软件；连上的插件软件的常用工具直接进工具列表，其余仍在 tool_search 索引里。"""
    import types
    from houdini_agent.core import hosts
    ue_line = "Unreal Editor 5.7 — project Forest (D:/F/Forest.uproject)"
    monkeypatch.setattr(plugins, "host_status", lambda pid: [ue_line] if pid == "unreal" else [])
    sess = FakeSession(_session_tools())
    ctl = types.SimpleNamespace(_session=sess, _houdini_instances=[
        {"houdini": "21.0.440", "hip_path": "D:/p/forest.hip", "active": True}])
    apps = hosts.turn_start(ctl)
    assert [a["id"] for a in apps] == ["houdini", "unreal"]
    assert "- Houdini 21.0.440 — scene D:/p/forest.hip" in sess.hosts_reminder and ue_line in sess.hosts_reminder
    core = set(plugins.get("unreal").core_tools)
    assert core <= _names(sess.tools)
    assert "ue_blueprint_edit" not in _names(sess.tools) and "ue_blueprint_edit" in sess.deferred_tools
    assert "ue_blueprint_edit" in sess.tools[-1]["function"]["description"]
    hosts.turn_start(ctl)                                       # 幂等：不重复加工具 / 索引
    assert [t["function"]["name"] for t in sess.tools].count("tool_search") == 1
    assert len([t for t in sess.tools if t["function"]["name"] == "ue_status"]) == 1
    assert hosts.short_label(apps[1]) == "UE 5.7 · Forest"

    monkeypatch.setattr(plugins, "host_status", lambda pid: [])
    ctl._houdini_instances = []
    assert hosts.turn_start(ctl) == [] and "Connected apps: none" in sess.hosts_reminder


def test_hosts_reminder_sent_only_when_it_changes():
    from houdini_agent.ui.agent_session import BaseAgentSession
    s = BaseAgentSession.__new__(BaseAgentSession)
    s.history = []
    s.context_block = lambda memory: "CTX"
    s.hosts_reminder = "<system-reminder>\nConnected apps:\n- Houdini\n</system-reminder>"
    assert "Connected apps" in s._turn_context("hi", False, "Agent")[1]
    assert "Connected apps" not in s._turn_context("again", False, "Agent")[1]
    s.hosts_reminder = s.hosts_reminder.replace("- Houdini", "- Houdini\n- Unreal Editor 5.7")
    assert "Unreal Editor 5.7" in s._turn_context("ue now", False, "Agent")[1]
    s.history = []                                              # 换一段对话：重新告诉一次
    assert "Unreal Editor 5.7" in s._turn_context("new chat", False, "Agent")[1]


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
