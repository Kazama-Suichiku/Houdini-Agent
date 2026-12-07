# -*- coding: utf-8 -*-
"""语言设置持久化。"""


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


def test_language_can_use_a_cli_specific_default(monkeypatch):
    import houdini_agent.utils.lang as lang

    class EmptySettings:
        def value(self, key, default=None):
            return default

    monkeypatch.setattr(lang, "_settings", lambda: EmptySettings())
    monkeypatch.setattr(lang, "_current", None)

    assert lang.get_language(default="en") == "en"
