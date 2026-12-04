# -*- coding: utf-8 -*-
"""渲染排查：图层视图第一次用要编译着色器时 Agent 侧自动重试；hide 别名 / 图层数值解码；工具定义。"""
import importlib
import sys
import types
from types import SimpleNamespace


def _ue_tools(monkeypatch):
    monkeypatch.setitem(sys.modules, "unreal", sys.modules.get("unreal") or types.ModuleType("unreal"))
    return importlib.import_module("houdini_agent.plugins.unreal.ue_tools")


def test_retries_while_view_shaders_compile(monkeypatch):
    from houdini_agent.plugins.unreal import agent_tools, client
    replies = [{"success": False, "compiling": True, "error": "编译中"}] * 2 + [{"success": True, "result": "ok"}]
    sent = []
    monkeypatch.setattr(client, "call", lambda name, args=None, timeout=None: sent.append(name) or replies[len(sent) - 1])
    monkeypatch.setattr(agent_tools.time, "sleep", lambda s: None)
    r = agent_tools.handle(None, "ue_probe_pixel", {"u": 0.5, "v": 0.5})
    assert r == {"success": True, "result": "ok"} and sent == ["probe_pixel"] * 3


def test_hide_aliases_and_decode(monkeypatch):
    t = _ue_tools(monkeypatch)
    flags, unknown = t._show_flags("unlit", ["fog", "Bloom", "3x"])
    assert flags == {"Fog": False, "VolumetricFog": False, "Bloom": False, "Lighting": False} and unknown == ["3x"]
    c = SimpleNamespace(r=0.5, g=1.0, b=0.75)
    assert t._decode("normal", c) == [0.0, 1.0, 0.5]
    assert t._decode("roughness", c) == 0.5
    assert t._decode("depth", SimpleNamespace(r=10 / 20.0, g=0, b=0)) == 1024.0
    assert t._decode("depth", SimpleNamespace(r=1.0, g=0, b=0)) == "无穷远（天空）"
    assert t._decode("basecolor", c) == [0.5, 1.0, 0.75]


def test_tool_definitions_share_view_names(monkeypatch):
    t = _ue_tools(monkeypatch)
    from houdini_agent.plugins.unreal import agent_tools
    from houdini_agent.utils import tool_concurrency
    assert tuple(agent_tools._VIEWS) == t.VIEWS
    probe = next(x for x in agent_tools.TOOLS if x["function"]["name"] == "ue_probe_pixel")
    assert {"x", "y", "u", "v", "views", "hide", "camera", "frame"} <= set(probe["function"]["parameters"]["properties"])
    assert "ue_probe_pixel" in agent_tools.READONLY and "probe_pixel" in t.TOOLS
    assert "ue_probe_pixel" in tool_concurrency.CONCURRENCY_SAFE
