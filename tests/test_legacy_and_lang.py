# -*- coding: utf-8 -*-
"""旧界面模块已删除；语言设置持久化。"""

import importlib

import pytest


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
