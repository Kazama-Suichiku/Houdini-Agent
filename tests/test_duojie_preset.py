# -*- coding: utf-8 -*-
"""Duojie 预置为自定义供应商：首次写入、旧版内置 Duojie 的 Key / 选择迁移、删除后不再加回、默认不选供应商。
QSettings 与 config 目录都由 conftest 重定向到临时目录。"""
import json

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings  # noqa: E402  （conftest 已改成 IniFormat + 临时目录）

from houdini_agent.ui import controller as C  # noqa: E402
from houdini_agent.utils import model_catalog as mc  # noqa: E402
from shared import common_utils as cu  # noqa: E402


@pytest.fixture(autouse=True)
def _no_duojie_env(monkeypatch):
    for var in ("DUOJIE_API_KEY", "DCC_AI_DUOJIE_API_KEY"):
        monkeypatch.delenv(var, raising=False)


def _settings():
    return QSettings("HoudiniAI", "Assistant")


def _bare():
    c = C.Controller.__new__(C.Controller)
    c._custom_providers = []
    c._provider = ""
    c._model_name = ""
    return c


def _load(c=None):
    c = c or _bare()
    c._load_custom_providers()
    return c


def _entry(c):
    return next((p for p in c._custom_providers if p.get("id") == "duojie"), None)


def test_fresh_install_adds_preset_without_selecting_it():
    c = _load()
    e = _entry(c)
    assert e is not None and e["api_key"] == ""
    assert e["base_url"] == mc.DUOJIE_PRESET["base_url"]
    assert [m["name"] for m in e["models"]] == [m["name"] for m in mc.DUOJIE_PRESET["models"]]
    s = _settings()
    assert str(s.value("last_provider", "") or "") == ""
    stored = json.loads(s.value("custom_providers"))
    assert [p["id"] for p in stored] == ["duojie"]
    # 默认不选任何供应商
    c._load_prefs()
    assert c._provider == "" and c._model_name == ""


def test_upgrade_moves_key_and_selection(isolated_paths):
    cu.save_config("ai", {"duojie_api_key": "dj-key", "openai_api_key": "oa"}, dcc_type="houdini")
    s = _settings()
    s.setValue("last_provider", "duojie")
    s.setValue("last_model", "gpt-6-sol")
    c = _load()
    assert _entry(c)["api_key"] == "dj-key"
    assert str(_settings().value("last_provider")) == "custom:duojie"
    cfg, _ = cu.load_config("ai", dcc_type="houdini")
    assert "duojie_api_key" not in cfg and cfg["openai_api_key"] == "oa"
    c._load_prefs()
    assert c._provider == "custom:duojie" and c._model_name == "gpt-6-sol"


def test_upgrade_keeps_model_missing_from_preset(isolated_paths):
    cu.save_config("ai", {"duojie_api_key": "dj-key"}, dcc_type="houdini")
    s = _settings()
    s.setValue("last_provider", "duojie")
    s.setValue("last_model", "brand-new-model")
    c = _load()
    assert "brand-new-model" in [m["name"] for m in _entry(c)["models"]]
    c._load_prefs()
    assert c._provider == "custom:duojie" and c._model_name == "brand-new-model"


def test_upgrade_env_key_is_migrated(monkeypatch):
    monkeypatch.setenv("DUOJIE_API_KEY", "env-key")
    _settings().setValue("last_provider", "duojie")
    c = _load()
    assert _entry(c)["api_key"] == "env-key"
    assert str(_settings().value("last_provider")) == "custom:duojie"


def test_old_duojie_selection_without_key_is_cleared():
    s = _settings()
    s.setValue("last_provider", "duojie")
    s.setValue("last_model", "claude-opus-5-5")
    c = _load()
    assert _entry(c)["api_key"] == ""
    c._load_prefs()
    assert c._provider == "" and c._model_name == ""


def test_existing_custom_providers_kept_and_deleted_preset_not_readded():
    mine = {"id": "lan", "name": "LAN", "base_url": "http://10.0.0.8:8000/v1", "api_key": "",
            "anthropic": False, "models": [{"name": "qwen", "context": 32768, "vision": False}]}
    _settings().setValue("custom_providers", json.dumps([mine]))
    c = _load()
    assert [p["id"] for p in c._custom_providers] == ["lan", "duojie"]
    # 用户删掉预置条目后，下次启动不再加回
    c._custom_providers = [p for p in c._custom_providers if p["id"] != "duojie"]
    c._save_custom_providers()
    c2 = _load()
    assert [p["id"] for p in c2._custom_providers] == ["lan"]


def test_duojie_is_not_a_builtin_provider():
    assert "duojie" not in C.MODEL_MAP
    c = _bare()
    c.tr = lambda s: s
    assert all(it["key"] != "duojie" for it in c.builtinProviderItems())
