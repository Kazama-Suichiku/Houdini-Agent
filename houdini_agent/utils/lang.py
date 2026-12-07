# -*- coding: utf-8 -*-
"""界面 / 回复语言（'zh' | 'en'），持久化在 QSettings("HoudiniAgent", "Settings") 的 language 键。"""

_current = None


def _settings():
    from PySide6.QtCore import QSettings
    return QSettings("HoudiniAgent", "Settings")


def get_language(default: str = "zh") -> str:
    global _current
    fallback = default if default in ("zh", "en") else "zh"
    if _current is None:
        try:
            saved = str(_settings().value("language", fallback) or fallback)
        except Exception:
            saved = fallback
        _current = saved if saved in ("zh", "en") else fallback
    return _current


def set_language(lang: str) -> None:
    global _current
    lang = str(lang or "").lower()
    _current = lang if lang in ("zh", "en") else "zh"
    try:
        _settings().setValue("language", _current)
    except Exception:
        pass
