# -*- coding: utf-8 -*-
"""自定义供应商「测试连接并获取模型」：从 Base URL 推 /models 地址、解析各家返回格式、报清楚错误。"""
import io
import json

import pytest

from houdini_agent.utils import model_catalog as cat


class _Resp(io.BytesIO):
    def __init__(self, body, status=200):
        super().__init__(json.dumps(body).encode("utf-8") if not isinstance(body, bytes) else body)
        self.status = status


@pytest.fixture
def calls():
    seen = []
    yield seen
    cat.reset_transport()


def test_base_url_variants_map_to_models_endpoint():
    assert cat._probe_model_urls("https://api.x.com/v1/") == ["https://api.x.com/v1/models"]
    assert cat._probe_model_urls("https://api.x.com/v1/chat/completions") == ["https://api.x.com/v1/models"]
    assert cat._probe_model_urls("https://api.x.com") == ["https://api.x.com/models", "https://api.x.com/v1/models"]
    assert cat._probe_model_urls("  ") == []


def test_openai_style_list_keeps_chat_models_with_meta(calls):
    body = {"data": [
        {"id": "kimi-k3", "context_length": 262144},
        {"id": "text-embedding-3-large"},
        {"id": "qwen-vl-max", "architecture": {"input_modalities": ["text", "image"]}},
        {"id": "kimi-k3"},
    ]}

    def transport(url, headers, timeout):
        calls.append((url, headers))
        return _Resp(body)
    cat.set_transport(transport)
    r = cat.probe_custom_models("https://api.x.com/v1", "sk-1")
    assert r["ok"] and [m["name"] for m in r["models"]] == ["kimi-k3", "qwen-vl-max"]
    assert r["models"][0]["context"] == 262144 and r["models"][1]["vision"] is True
    assert calls[0][1]["Authorization"] == "Bearer sk-1"


def test_anthropic_headers_and_fallback_to_v1(calls):
    def transport(url, headers, timeout):
        calls.append(url)
        if "/v1/models" not in url:
            return _Resp(b"not found", 404)
        assert headers["x-api-key"] == "k" and headers["anthropic-version"]
        return _Resp({"data": [{"id": "claude-opus-5-5", "type": "model"}], "has_more": False})
    cat.set_transport(transport)
    r = cat.probe_custom_models("https://relay.example.com", "k", anthropic=True)
    assert r["ok"] and r["models"][0]["name"] == "claude-opus-5-5"
    assert calls == ["https://relay.example.com/models?limit=1000", "https://relay.example.com/v1/models?limit=1000"]


def test_bad_key_is_reported(calls):
    cat.set_transport(lambda url, headers, timeout: _Resp({"error": "unauthorized"}, 401))
    r = cat.probe_custom_models("https://api.x.com/v1", "bad")
    assert not r["ok"] and "API Key" in r["error"]


def test_unreachable_and_non_json(calls):
    def boom(url, headers, timeout):
        raise OSError("connection refused")
    cat.set_transport(boom)
    r = cat.probe_custom_models("http://localhost:9/v1")
    assert not r["ok"] and "连不上" in r["error"]
    cat.set_transport(lambda url, headers, timeout: _Resp(b"<html>", 200))
    assert "不是 JSON" in cat.probe_custom_models("https://x.com/v1")["error"]
