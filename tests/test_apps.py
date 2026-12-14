# -*- coding: utf-8 -*-
"""软件开关（core/apps.py）：Houdini 和插件软件一视同仁地开关；工具、系统提示词、skill 路由、
启动确认卡片、首次选择都跟着开关走。"""

import json
import types

from houdini_agent import plugins
from houdini_agent.core import apps, hosts
from houdini_agent.core.system_prompt import build_system_prompt


def _names(tools):
    return {(t.get("function") or {}).get("name") for t in tools}


def _session():
    """真实的会话类，跳过 AIClient（不联网）。"""
    from houdini_agent.ui.agent_session import BaseAgentSession, _base_tools
    s = BaseAgentSession.__new__(BaseAgentSession)
    s._apps_gen = apps.generation()
    s.tools = _base_tools("test")
    s._system_note = "\nNOTE"
    s.history = []
    s.system_prompt = build_system_prompt("en") + s._system_note
    return s


def test_houdini_on_by_default_and_listed_first():
    assert apps.houdini_enabled() and not apps.onboarded()
    ids = [a["id"] for a in apps.all_apps()]
    assert ids[0] == "houdini" and "unreal" in ids


def test_state_file_keeps_both_kinds_of_keys():
    apps.set_enabled("houdini", False)
    plugins.set_enabled("unreal", False)            # 插件的写入不能把 Houdini 开关冲掉
    apps.choose(["unreal"])
    st = json.loads(plugins.state_file().read_text(encoding="utf-8"))
    assert "houdini" in st["disabled"] and "unreal" not in st["disabled"] and st["apps_chosen"] is True
    assert not apps.houdini_enabled() and plugins.is_enabled("unreal") and apps.onboarded()
    apps.choose(["houdini", "unreal"])
    assert apps.houdini_enabled() and plugins.is_enabled("unreal")


def test_generic_tools_survive_houdini_off():
    hn = apps.houdini_tool_names()
    assert {"create_node", "get_network_structure", "repair_houdini_connection", "save_hip"} <= hn
    assert not {"web_search", "read_file", "execute_shell", "run_skill", "add_todo"} & hn
    s = _session()
    assert "create_node" in _names(s.tools)
    try:
        apps.set_enabled("houdini", False)
        apps.refresh_session(s)
        names = _names(s.tools) | set(s.deferred_tools)
        assert not names & hn                                    # 立即生效，延迟列表里也没有
        assert {"web_search", "read_file", "execute_shell"} <= _names(s.tools)
        assert s.system_prompt.endswith("\nNOTE")                # 会话说明保留
        assert "Houdini (scene tools over the Houdini bridge)" not in s.system_prompt
        apps.set_enabled("houdini", True)
        apps.refresh_session(s)
        assert "create_node" in _names(s.tools)
        assert [t["function"]["name"] for t in s.tools].count("tool_search") == 1
    finally:
        apps.set_enabled("houdini", True)


def test_other_sessions_rebuild_at_next_turn():
    """开关变化时没在前台的会话：下一轮开始时（hosts.turn_start）按新状态重建。"""
    s = _session()
    ctl = types.SimpleNamespace(_session=s, _houdini_instances=[{"houdini": "21.0", "hip_path": "D:/a.hip"}])
    try:
        apps.set_enabled("houdini", False)
        assert "create_node" in _names(s.tools)                  # 还没轮到它
        got = hosts.turn_start(ctl)
        assert "create_node" not in _names(s.tools)
        assert [a["id"] for a in got] == [] and "Connected apps: none" in s.hosts_reminder   # 关掉的 Houdini 不算已连接
    finally:
        apps.set_enabled("houdini", True)


def test_prompt_follows_switches():
    p = build_system_prompt("en")
    assert "(Houdini, Blender, Unity and Unreal Engine)" in p and "`vex-language`" in p
    assert "assume Houdini" not in p
    assert "`launch_houdini` for Houdini" in p and "`ue_setup` action `launch` for Unreal" in p
    try:
        apps.set_enabled("houdini", False)
        p2 = build_system_prompt("en")
        assert "(Blender, Unity and Unreal Engine)" in p2 and "`vex-language`" not in p2 and "launch_houdini" not in p2
        assert "`meshy-3d-workflow`" in p2 and "`community-publish`" in p2   # 通用路由还在
        assert len(p2) < len(p) * 0.7
        plugins.set_enabled("unreal", False)
        plugins.set_enabled("unity", False)
        plugins.set_enabled("blender", False)
        p3 = build_system_prompt("en")
        assert "No 3D app is turned on" in p3 and "Plugins page" in p3
    finally:
        apps.set_enabled("houdini", True)
        plugins.set_enabled("unreal", True)
        plugins.set_enabled("unity", True)
        plugins.set_enabled("blender", True)


def test_launch_calls_need_a_card():
    assert apps.launch_card("repair_houdini_connection", {"action": "launch_houdini", "version": "21.0"})["title"] == "打开 Houdini 21.0？"
    assert apps.launch_card("repair_houdini_connection", {"action": "reconnect"}) is None
    c = apps.launch_card("ue_setup", {"action": "launch", "project": "D:/P/Forest/Forest.uproject"}, "en")
    assert c["app"] == "unreal" and c["title"] == "Open Forest in Unreal?"
    assert apps.launch_card("ue_setup", {"action": "create_project", "name": "Arena"})["title"] == "新建并打开 UE 工程 Arena？"
    assert apps.launch_card("ue_setup", {"action": "create_project", "name": "Arena", "launch": False}) is None
    assert apps.launch_card("ue_setup", {"action": "list_templates"}) is None
    assert apps.launch_card("create_node", {}) is None


def test_launch_card_shown_even_without_confirm_mode():
    """不开「每步确认」时，启动软件也要先出卡片；用户不同意就不执行，同意才往下走。"""
    from houdini_agent.ui.mixins.run_mixin import ControllerRunMixin

    class Ctl(ControllerRunMixin):
        _session = None
        _confirm_mode = False
        _lang = "zh"

        def __init__(self, answer):
            self.answer, self.cards = answer, []

        def _dispatch_ui_local_tool(self, name, kw):
            return None

        def _await_confirm(self, name, kw, launch=None):
            self.cards.append(launch)
            return self.answer

    no = Ctl(False)
    r = no._tool_executor_inner("repair_houdini_connection", action="launch_houdini")
    assert r["success"] is False and "没有同意" in r["error"] and no.cards[0]["title"] == "打开 Houdini？"

    class Stop(Exception):
        pass

    yes = Ctl(True)
    yes._dispatch_ui_local_tool = lambda n, k: None
    import houdini_agent.core.app_tools as apt
    orig = apt.dispatch
    apt.dispatch = lambda *a, **k: (_ for _ in ()).throw(Stop())      # 过了确认门就停
    try:
        try:
            yes._tool_executor_inner("ue_setup", action="launch", project="D:/F/Forest.uproject")
        except Stop:
            pass
    finally:
        apt.dispatch = orig
    assert yes.cards and yes.cards[0]["title"] == "用 Unreal 打开工程 Forest？"
    quiet = Ctl(False)
    try:
        apt.dispatch = lambda *a, **k: {"success": True}
        assert quiet._tool_executor_inner("ue_setup", action="list_templates") == {"success": True}
    finally:
        apt.dispatch = orig
    assert quiet.cards == []                                         # 不是启动：不出卡片


def test_unreal_host_open_targets(monkeypatch):
    from houdini_agent.plugins.unreal import host, projects
    monkeypatch.setattr(projects, "recent_projects", lambda limit=8: [
        {"name": "Forest", "path": "D:/F/Forest.uproject", "engine": "5.7", "last_opened": "2026-12-06 21:14"}])
    t = plugins.host_call("unreal", "open_targets", "zh")
    assert t[0] == {"id": "D:/F/Forest.uproject", "label": "Forest", "detail": "UE 5.7 · 2026-12-06 21:14"}
    assert t[-1]["id"] == ""
    assert plugins.host_call("unreal", "no_such_fn", default=7) == 7


def test_app_items_rpc(monkeypatch):
    """设置「软件」页的数据：状态、工具/skill 数；探测出错不能悄悄吞成「未打开」以外的东西。"""
    from houdini_agent.launcher import houdini_discovery
    from houdini_agent.ui.mixins.management_mixin import ControllerManagementMixin as M
    monkeypatch.setattr(houdini_discovery, "is_houdini_running", lambda: True)
    monkeypatch.setattr(plugins, "host_call", lambda pid, fn, *a, default=None: False if fn == "running" else default)
    monkeypatch.setattr(plugins, "host_status", lambda pid: [])
    import houdini_agent.ui.mixins.management_mixin as mm

    class _Sig:
        def __init__(self, fn=lambda *a: None):
            self.fn, self.n = fn, 0

        def emit(self, *a):
            self.n += 1
            self.fn(*a)

    class _Thread:                        # 后台查进程表：测试里同步跑
        def __init__(self, target=None, daemon=None):
            self.target = target

        def start(self):
            self.target()
    monkeypatch.setattr(mm.threading, "Thread", _Thread)

    class _Ctl(M):
        def __init__(self):
            self._lang, self._connected_apps, self._houdini_instances = "zh", [], []
            self.appStatusChanged = _Sig()
            self._sigAppRunning = _Sig(self._on_app_running)
    ctl = _Ctl()
    items = {a["id"]: a for a in M.appItems(ctl)}
    # 第一次读不等进程表（不卡界面）：先按未打开返回，后台查到 Houdini 在运行后通知页面重读
    assert items["houdini"]["status"] == "stopped" and ctl.appStatusChanged.n == 1
    items = {a["id"]: a for a in M.appItems(ctl)}
    assert items["houdini"]["status"] == "running" and items["houdini"]["tools"] > 30 and items["houdini"]["skills"] > 20
    assert ctl.appStatusChanged.n == 1    # 2 秒内不重复查
    assert items["unreal"]["status"] == "stopped" and items["unreal"]["skills"] > 10
    ctl._connected_apps = [{"id": "houdini"}]
    assert M.appItems(ctl)[0]["status"] == "connected"
    try:
        apps.set_enabled("houdini", False)
        h = M.appItems(ctl)[0]
        assert h["enabled"] is False and h["status"] == "stopped"
    finally:
        apps.set_enabled("houdini", True)
