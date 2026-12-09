# -*- coding: utf-8 -*-
"""连接器凭据跟着社区账号走（community/vault_sync.py）：
本机授权交给账号、清空本机后重新登录自动恢复、退出账号清掉本机副本、状态区分账号有没有授权。
账号一侧用内存里的假保险库（真实服务端的测试在私有仓库）；OAuth 用 test_mcp_remote 的本机假授权服务器。"""

import json
import time
import urllib.parse
import urllib.request

import pytest

from houdini_agent import plugins
from houdini_agent.community import client, vault_sync
from houdini_agent.core import mcp_oauth
from houdini_agent.core.app_tools import mcp_external as mx
from houdini_agent.utils import secret_store

from test_mcp_remote import _OAuthServer, _browser, _cfg, _plugin_with_inputs, _serve


class FakeVault:
    """模拟社区后端的 /connectors 接口（行为对齐私有仓库 vault.py）。"""

    def __init__(self):
        self.oauth, self.inputs, self.calls = {}, {}, []

    def install(self, monkeypatch):
        def req(fn):
            def wrap(*a, **k):
                if not client.saved_token():
                    raise client.CommunityError("未登录", "unauthorized", 401)
                self.calls.append(fn.__name__)
                return fn(*a, **k)
            return wrap

        monkeypatch.setattr(client, "connectors_list", req(self.connectors_list))
        monkeypatch.setattr(client, "connector_oauth_put", req(self.connector_oauth_put))
        monkeypatch.setattr(client, "connector_oauth_token", req(self.connector_oauth_token))
        monkeypatch.setattr(client, "connector_oauth_delete", req(self.connector_oauth_delete))
        monkeypatch.setattr(client, "connector_inputs", req(self.connector_inputs))
        monkeypatch.setattr(client, "connector_inputs_put", req(self.connector_inputs_put))

    def connectors_list(self):
        return {"oauth": [{"url": u} for u in self.oauth],
                "inputs": [{"plugin": p, "keys": sorted(v)} for p, v in self.inputs.items()]}

    def connector_oauth_put(self, url, record):
        assert record.get("refresh_token") and record.get("token_endpoint")
        self.oauth[mcp_oauth.canonical(url)] = dict(record)
        return {"ok": True}

    def connector_oauth_token(self, url, force=False):
        rec = self.oauth.get(mcp_oauth.canonical(url))
        if rec is None:
            raise client.CommunityError("没有", "not_found", 404)
        if force or float(rec.get("expires_at") or 0) - time.time() < 120:
            data = urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": rec["refresh_token"],
                                           "client_id": rec["client_id"]}).encode()
            with urllib.request.urlopen(urllib.request.Request(rec["token_endpoint"], data=data), timeout=5) as r:
                tok = json.loads(r.read())
            rec.update(access_token=tok["access_token"], expires_at=time.time() + tok["expires_in"])
        return {"access_token": rec["access_token"], "expires_at": rec["expires_at"]}

    def connector_oauth_delete(self, url):
        self.oauth.pop(mcp_oauth.canonical(url), None)

    def connector_inputs(self):
        return {p: dict(v) for p, v in self.inputs.items()}

    def connector_inputs_put(self, plugin, values):
        cur = self.inputs.setdefault(plugin, {})
        for k, v in values.items():
            if v:
                cur[k] = v
            else:
                cur.pop(k, None)
        if not cur:
            self.inputs.pop(plugin)
        return {"plugin": plugin, "keys": sorted(cur)}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("DEMO_API_KEY", raising=False)
    monkeypatch.setattr(vault_sync, "run_bg", lambda fn, name="": fn())
    monkeypatch.setattr(vault_sync, "_listeners", [])
    vault_sync._state.update(listing=None, time=0.0, error="", busy=False)
    vault = FakeVault()
    vault.install(monkeypatch)
    srv, base = _serve(_OAuthServer)
    _OAuthServer.base = base
    mx.shutdown()
    plugins.bump()
    yield vault, base + "/mcp"
    mx.shutdown()
    srv.shutdown()
    plugins.bump()


def _login():
    client.store_login("community-token", {"id": 1, "name": "tester"})


def _clear_local_data():
    """模拟换电脑 / 重装：本机机密存储和社区登录全部没了（账号那边不动）。"""
    mx.shutdown()
    secret_store.store_file().unlink()
    cfg = client._load()
    cfg.clear()
    client._save(cfg)
    vault_sync._state.update(listing=None, time=0.0)
    plugins.bump()


def test_grants_and_keys_follow_account(env, tmp_path):
    vault, url = env
    _plugin_with_inputs(tmp_path)
    _cfg(tmp_path, {"remote": {"url": url}})
    _login()

    # 本机浏览器授权 → 记录交给账号，本机不留 refresh token
    assert mx.login("remote", open_url=_browser)["status"] == "已连接"
    assert vault.oauth[mcp_oauth.canonical(url)]["refresh_token"] == "r1"
    assert "refresh_token" not in mcp_oauth.record(url)
    # 填 key → 存到账号
    plugins.set_inputs("keyed", {"DEMO_API_KEY": "sk-demo-1"})
    assert vault.inputs == {"keyed": {"DEMO_API_KEY": "sk-demo-1"}}
    st = {s["name"]: s for s in mx.server_states()}
    assert st["remote"]["account"] == "authorized" and st["keyed"]["account"] == "authorized"

    # 清空本机 → 没登录账号时什么都没有
    _clear_local_data()
    st = {s["name"]: s for s in mx.server_states(connect=True)}
    assert st["remote"]["status"] == "需要登录" and st["remote"]["account"] == ""
    assert st["keyed"]["status"] == "需要配置"

    # 重新登录账号 → 自动恢复，不用再授权 / 填 key
    _login()
    assert plugins.input_values("keyed") == {"DEMO_API_KEY": "sk-demo-1"}
    st = {s["name"]: s for s in mx.server_states(connect=True)}
    assert st["remote"]["status"] == "已连接" and st["remote"]["signed_in"]
    assert mx.handle(None, "mcp__remote__echo", {"x": "b"})["result"] == "echo b"
    assert plugins.mcp_servers()["keyed"].get("_missing") in (None, [])

    # 连接器拒绝当前 token → 向账号要强制刷新过的
    _OAuthServer.tokens.discard("tok1")
    try:
        assert mx.handle(None, "mcp__remote__echo", {"x": "c"})["result"] == "echo c"
        assert mcp_oauth.record(url)["access_token"] == "tok2"
    finally:
        _OAuthServer.tokens.add("tok1")

    # 退出社区账号 → 本机来自账号的凭据清掉，账号里的保留
    client.clear_login()
    assert plugins.input_values("keyed") == {}
    assert not mcp_oauth.signed_in(url)
    assert vault.oauth and vault.inputs


def test_local_grant_uploaded_on_login(env, tmp_path):
    vault, url = env
    _cfg(tmp_path, {"remote": {"url": url}})
    mx.mcp_schemas(force=True)
    mx.login("remote", open_url=_browser)                   # 没登录账号：只存本机
    assert mcp_oauth.record(url)["refresh_token"] == "r1" and not vault.oauth
    assert mx.server_states()[0]["account"] == ""
    _login()                                                 # 登录后交给账号
    assert vault.oauth[mcp_oauth.canonical(url)]["refresh_token"] == "r1"
    assert "refresh_token" not in mcp_oauth.record(url)


def test_status_distinguishes_account_grant(env, tmp_path):
    vault, url = env
    _cfg(tmp_path, {"remote": {"url": url}})
    _login()
    rows = mx.connector_rows(wait=5)
    assert rows[0]["status"] == "needs_auth" and rows[0]["account"] == "none"
    # 账号里有一个这台电脑没装的连接器
    vault.oauth["https://mcp.linear.app/mcp"] = {"refresh_token": "x", "token_endpoint": "https://x/t", "client_id": "c"}
    vault_sync.refresh_listing()
    extra = mx.account_only_rows()
    assert extra == [{"url": "https://mcp.linear.app/mcp", "account": "authorized", "installed_here": False}]
    out = mx.handle(type("C", (), {"app_session": None})(), "connectors_status", {})["result"]
    assert "installed_here" in out and "account=authorized" in out


def test_disconnect_removes_account_grant(env, tmp_path):
    vault, url = env
    _cfg(tmp_path, {"remote": {"url": url}})
    _login()
    mx.mcp_schemas(force=True)
    mx.login("remote", open_url=_browser)
    assert vault.oauth
    mx.logout("remote")
    assert not vault.oauth and not mcp_oauth.signed_in(url)
