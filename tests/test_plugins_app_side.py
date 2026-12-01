# -*- coding: utf-8 -*-
"""plugins/ 插件在 App 侧加载、工具进入 app_tools、工具走确认门；语言持久化。"""

import importlib

import pytest


PLUGIN = '''
PLUGIN_INFO = {"name": "Greeter", "version": "1.0", "author": "t", "description": "d"}

def register(ctx):
    ctx.register_tool(
        name="greet_tool", description="say hi",
        schema={"type": "object", "properties": {"name": {"type": "string"}}},
        handler=lambda args: {"success": True, "result": "hi " + args.get("name", "")},
    )
'''


@pytest.fixture
def hooks_env(tmp_path, monkeypatch):
    import houdini_agent.utils.hooks as hooks
    (tmp_path / "greeter.py").write_text(PLUGIN, encoding="utf-8")
    monkeypatch.setattr(hooks, "_get_plugins_dir", lambda: tmp_path)
    monkeypatch.setattr(hooks, "_CONFIG_FILE", tmp_path / "plugins.json")
    monkeypatch.setattr(hooks, "_plugins_loaded", False)
    monkeypatch.setattr(hooks, "_loaded_plugins", {})
    hooks.get_hook_manager().reset()
    yield hooks
    hooks.get_hook_manager().reset()


def test_plugin_tool_exposed_confirmed_and_runs(hooks_env):
    from houdini_agent.core.app_tools import plugin_tools
    names = [t["function"]["name"] for t in plugin_tools.TOOLS()]
    assert names == ["greet_tool"]
    assert "greet_tool" in plugin_tools.CONFIRM
    r = plugin_tools.handle(None, "greet_tool", {"name": "Bo"})
    assert r == {"success": True, "result": "hi Bo"}
    assert plugin_tools.handle(None, "not_a_plugin_tool", {}) is None
    from houdini_agent.core import app_tools
    assert "greet_tool" in app_tools.confirm_names()


def test_hooks_has_no_qt_widget_api():
    import houdini_agent.utils.hooks as hooks
    assert not hasattr(hooks, "ui_button")
    assert not hasattr(hooks, "PluginUIBridge")
    assert not hasattr(hooks.PluginContext, "register_button")


def test_legacy_ui_is_gone():
    for m in ("houdini_agent.ui.ai_tab", "houdini_agent.ui_qml", "houdini_agent.ui.host",
              "houdini_agent.ui.mathrender", "houdini_agent.core.main_window",
              "houdini_agent.core.agent_runner", "houdini_agent.utils.ultra_optimizer"):
        with pytest.raises(ImportError):
            importlib.import_module(m)


def test_language_roundtrip(monkeypatch):
    import houdini_agent.utils.lang as lang
    store = {}

    class FakeSettings:
        def value(self, k, d=None):
            return store.get(k, d)

        def setValue(self, k, v):
            store[k] = v

    monkeypatch.setattr(lang, "_settings", lambda: FakeSettings())
    monkeypatch.setattr(lang, "_current", None)
    assert lang.get_language() == "zh"
    lang.set_language("en")
    assert store["language"] == "en"
    monkeypatch.setattr(lang, "_current", None)    # 模拟重启
    assert lang.get_language() == "en"
