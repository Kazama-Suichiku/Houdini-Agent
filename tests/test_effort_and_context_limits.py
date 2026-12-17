# -*- coding: utf-8 -*-
"""API 渠道的思考强度来源与下发、手动指定的上下文上限。"""
import json

import pytest

from houdini_agent.utils import context_overrides as co
from houdini_agent.utils import model_catalog as mc


def _catalog(tmp_path):
    cp = str(tmp_path / "catalog.json")
    data = {"data": [
        {"id": "anthropic/claude-opus-5.5", "context_length": 1000000,
         "reasoning": {"supported_efforts": ["max", "high", "low"], "default_effort": "high"}},
        {"id": "x/optional", "reasoning": {"default_enabled": False, "supported_efforts": ["high", "none"], "default_effort": "high"}},
        {"id": "x/plain", "reasoning": {"mandatory": False}},
    ]}

    class _Resp:
        status = 200
        def read(self): return json.dumps(data).encode()
    mc.set_transport(lambda *a: _Resp())
    try:
        mc.fetch_provider_models("openrouter", cache_path=cp)
    finally:
        mc.reset_transport()
    return cp


def test_effort_options_per_channel(tmp_path):
    cp = _catalog(tmp_path)
    assert mc.effort_options("openrouter", "anthropic/claude-opus-5.5", cp) == (["low", "high", "max"], "high")
    assert mc.effort_options("openrouter", "x/optional", cp) == (["none", "high"], "none")
    assert mc.effort_options("openrouter", "x/plain", cp) == ([], "")
    # 中转的裸名字也认得出是同一个模型；默认「自动」= 不发参数
    assert mc.effort_options("custom", "claude-opus-5-5", cp) == (["auto", "low", "high", "max"], "auto")
    assert mc.effort_options("custom", "my-local-model", cp) == ([], "")
    assert mc.effort_options("deepseek", "deepseek-v4-pro", cp) == (["none", "low", "high", "max"], "high")


def test_old_openrouter_cache_without_efforts_is_refetched(tmp_path):
    import time
    cp = str(tmp_path / "c.json")
    mc.save_cache({"version": 1, "providers": {"openrouter": {"fetched_at": time.time(), "models": ["a"],
                                                              "meta": {"a": {"context": 1, "vision": None}}}}}, cp)
    assert mc.is_stale("openrouter", cp) is True
    assert mc.is_stale("openrouter", _catalog(tmp_path)) is False


@pytest.mark.parametrize("provider,effort,expect", [
    ("openrouter", "max", {"reasoning": {"effort": "max"}}),
    ("openrouter", "", {}),
    ("custom", "", {}),                                   # 自动：一个多余参数都不发
    ("custom", "xhigh", {"reasoning_effort": "xhigh"}),
    ("openai", "low", {"reasoning_effort": "low"}),
])
def test_effort_payload(provider, effort, expect):
    from houdini_agent.utils.ai_client import AIClient
    c = AIClient()
    c.set_reasoning(effort)
    payload = {}
    c._apply_effort(payload, provider, "some-model")
    assert payload == expect


def test_context_limits_file(tmp_path):
    assert co.get("codex", "gpt-6.3-astra") is None
    path = co.ensure_file()
    assert co.error() == "" and co.get("codex", "gpt-6.3-astra") is None      # 模板本身不改任何上限
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"_说明": ["x"], "codex": {"gpt-6.3-astra": "1005k", "*": 500000}, "claude_sub": {"m": "很大"}}, f)
    assert co.get("codex", "gpt-6.3-astra") == 1005000 and co.get("codex", "gpt-6-sol") == 500000
    assert co.get("claude_sub", "m") is None and "很大" in co.error()
    assert co.ensure_file() == path and co.get("codex", "gpt-6-sol") == 500000  # 再打开不覆盖用户写的
    with open(path, "w", encoding="utf-8") as f:
        f.write("{ 坏的")
    assert co.get("codex", "gpt-6-sol") is None and "JSON" in co.error()


@pytest.mark.parametrize("value,expect", [(1005000, 1005000), ("1.05m", 1050000), ("272K", 272000), ("1,005,000", 1005000),
                                          (True, None), (12, None), ("abc", None), (None, None)])
def test_parse_limit(value, expect):
    assert co.parse_limit(value) == expect


def test_set_limit_keeps_the_rest_of_the_file(tmp_path):
    path = co.ensure_file()
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"_说明": ["保留"], "codex": {"*": "500k"}, "deepseek": {"deepseek-v4-pro": 200000}}, f)
    assert co.set_limit("codex", "gpt-6.3-astra", "1005k") == 1005000
    assert co.get("codex", "gpt-6.3-astra") == 1005000 and co.get("codex", "gpt-5.5") == 500000
    assert co.set_limit("codex", "gpt-6.3-astra", "") is None
    assert co.get("codex", "gpt-6.3-astra") == 500000
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    assert data["_说明"] == ["保留"] and data["deepseek"] == {"deepseek-v4-pro": 200000}
    with pytest.raises(ValueError, match="8k"):
        co.set_limit("codex", "gpt-5.5", "很多")
    with pytest.raises(ValueError):
        co.set_limit("nope", "m", "1m")
    with open(path, "w", encoding="utf-8") as f:
        f.write("{ 坏的")
    with pytest.raises(ValueError, match="格式有误"):
        co.set_limit("codex", "gpt-5.5", "1m")
    with open(path, encoding="utf-8") as f:
        assert f.read() == "{ 坏的"                 # 不覆盖用户写坏的文件
