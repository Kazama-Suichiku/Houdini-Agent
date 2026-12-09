# -*- coding: utf-8 -*-
"""远程 MCP：旧式 SSE 传输、OAuth 登录（本机假授权服务器）、插件 inputs（key 填写）、机密存储。"""

import base64
import hashlib
import json
import re
from pathlib import Path
import queue
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from houdini_agent import plugins
from houdini_agent.core import mcp_oauth
from houdini_agent.core.app_tools import mcp_external as mx
from houdini_agent.utils import secret_store


@pytest.fixture
def mcp_env(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    mx.shutdown()
    plugins.bump()
    yield tmp_path
    mx.shutdown()
    plugins.bump()


def _cfg(tmp_path, servers):
    p = tmp_path / "HoudiniAgent" / "mcp_servers.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")


def _serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


def _rpc_result(body):
    meth = body["method"]
    if meth == "initialize":
        return {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "fake"}}
    if meth == "tools/list":
        return {"tools": [{"name": "echo", "inputSchema": {"type": "object", "properties": {"x": {"type": "string"}}}}]}
    if meth == "tools/call":
        return {"content": [{"type": "text", "text": "echo " + str(body["params"]["arguments"].get("x"))}]}
    return {}


# ─────────────────────────── 机密存储 ───────────────────────────

def test_secret_store_roundtrip(mcp_env):
    secret_store.put("ns", "a", "s3cret-value")
    secret_store.update("ns", {"b": "2", "a": None})
    assert secret_store.get_all("ns") == {"b": "2"}
    assert b"s3cret" not in secret_store.store_file().read_bytes()
    secret_store.put("ns", "c", "visible-token")
    assert b"visible-token" not in secret_store.store_file().read_bytes()
    secret_store.drop("ns")
    assert secret_store.get_all("ns") == {}


# ─────────────────────────── 旧式 HTTP+SSE ───────────────────────────

class _LegacySse(BaseHTTPRequestHandler):
    streams = {}
    path_prefix = "/sse"

    def log_message(self, *a):
        pass

    def do_GET(self):
        if not self.path.startswith(type(self).path_prefix):
            self.send_response(404)
            self.end_headers()
            return
        q = queue.Queue()
        sid = str(len(_LegacySse.streams) + 1)
        _LegacySse.streams[sid] = q
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(("event: endpoint\ndata: /messages?sid=%s\n\n" % sid).encode())
        self.wfile.flush()
        while True:
            try:
                msg = q.get(timeout=10)
            except queue.Empty:
                return
            if msg is None:
                return
            self.wfile.write(("event: message\ndata: %s\n\n" % json.dumps(msg)).encode())
            self.wfile.flush()

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if not self.path.startswith("/messages"):
            self.send_response(405)          # 不是 Streamable HTTP：让客户端退回 SSE
            self.end_headers()
            return
        sid = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)["sid"][0]
        self.send_response(202)
        self.end_headers()
        if "id" in body and "method" in body:
            _LegacySse.streams[sid].put({"jsonrpc": "2.0", "id": body["id"], "result": _rpc_result(body)})


def test_legacy_sse_by_path(mcp_env):
    srv, base = _serve(_LegacySse)
    try:
        _cfg(mcp_env, {"old": {"url": base + "/sse"}})
        names = [t["function"]["name"] for t in mx.mcp_schemas(force=True)]
        assert names == ["mcp__old__echo"]
        assert mx._servers["old"].kind == "sse"
        assert mx.handle(None, "mcp__old__echo", {"x": "hi"}) == {"success": True, "result": "echo hi"}
    finally:
        mx.shutdown()
        for q in _LegacySse.streams.values():
            q.put(None)
        srv.shutdown()


def test_streamable_falls_back_to_sse(mcp_env, monkeypatch):
    monkeypatch.setattr(_LegacySse, "path_prefix", "/mcp")
    srv, base = _serve(_LegacySse)
    try:
        _cfg(mcp_env, {"auto": {"url": base + "/mcp"}})
        names = [t["function"]["name"] for t in mx.mcp_schemas(force=True)]
        assert names == ["mcp__auto__echo"], mx._servers["auto"].last_error
        assert mx.handle(None, "mcp__auto__echo", {"x": 1})["result"] == "echo 1"
    finally:
        mx.shutdown()
        for q in _LegacySse.streams.values():
            q.put(None)
        srv.shutdown()


# ─────────────────────────── OAuth ───────────────────────────

class _OAuthServer(BaseHTTPRequestHandler):
    base = ""
    codes = {}            # code → (challenge, redirect_uri)
    tokens = {"tok1", "tok2"}
    issued = []
    cimd = False          # True：只支持 CIMD，不支持动态注册

    def log_message(self, *a):
        pass

    def _json(self, code, obj, headers=None):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        b = type(self).base
        u = urllib.parse.urlsplit(self.path)
        if u.path == "/.well-known/oauth-protected-resource/mcp":
            return self._json(200, {"resource": b + "/mcp", "authorization_servers": [b],
                                    "scopes_supported": ["read"]})
        if u.path == "/.well-known/oauth-authorization-server":
            meta = {"issuer": b, "authorization_endpoint": b + "/authorize", "token_endpoint": b + "/token",
                    "code_challenge_methods_supported": ["S256"], "token_endpoint_auth_methods_supported": ["none"]}
            if type(self).cimd:
                meta["client_id_metadata_document_supported"] = True
            else:
                meta["registration_endpoint"] = b + "/register"
            return self._json(200, meta)
        if u.path == "/authorize":
            q = dict(urllib.parse.parse_qsl(u.query))
            assert q["code_challenge_method"] == "S256" and q["resource"] == b + "/mcp"
            if type(self).cimd:
                assert q["client_id"] == mcp_oauth.CLIENT_METADATA_URL
                assert q["redirect_uri"] in mcp_oauth.client_metadata()["redirect_uris"]
            else:
                assert q["client_id"] == "cid-1"
            assert q["scope"] == "read"
            code = "code-%d" % len(_OAuthServer.codes)
            _OAuthServer.codes[code] = (q["code_challenge"], q["redirect_uri"])
            self.send_response(302)
            self.send_header("Location", q["redirect_uri"] + "?" + urllib.parse.urlencode(
                {"code": code, "state": q["state"]}))
            self.end_headers()
            return
        self.send_response(404)
        self.end_headers()

    def do_DELETE(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        b = type(self).base
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n)
        u = urllib.parse.urlsplit(self.path)
        if u.path == "/register":
            body = json.loads(raw)
            assert body["redirect_uris"][0].startswith(("http://127.0.0.1:", mcp_oauth.RELAY_REDIRECT))
            return self._json(201, {"client_id": "cid-1", "token_endpoint_auth_method": "none"})
        if u.path == "/token":
            f = dict(urllib.parse.parse_qsl(raw.decode()))
            if f["grant_type"] == "authorization_code":
                challenge, redirect = _OAuthServer.codes.pop(f["code"])
                calc = base64.urlsafe_b64encode(hashlib.sha256(f["code_verifier"].encode()).digest()).rstrip(b"=").decode()
                assert calc == challenge and f["redirect_uri"] == redirect
                _OAuthServer.issued.append("tok1")
                return self._json(200, {"access_token": "tok1", "refresh_token": "r1", "expires_in": 3600,
                                        "token_type": "Bearer"})
            if f["grant_type"] == "refresh_token" and f["refresh_token"] == "r1":
                _OAuthServer.issued.append("tok2")
                return self._json(200, {"access_token": "tok2", "expires_in": 3600, "token_type": "Bearer"})
            return self._json(400, {"error": "invalid_grant"})
        if u.path == "/mcp":
            auth = self.headers.get("Authorization") or ""
            if auth.replace("Bearer ", "") not in _OAuthServer.tokens:
                return self._json(401, {"error": "unauthorized"}, {
                    "WWW-Authenticate": 'Bearer resource_metadata="%s/.well-known/oauth-protected-resource/mcp"' % b})
            body = json.loads(raw)
            if "id" not in body:
                self.send_response(202)
                self.end_headers()
                return
            return self._json(200, {"jsonrpc": "2.0", "id": body["id"], "result": _rpc_result(body)})
        self.send_response(404)
        self.end_headers()


def _browser(url):
    """代替浏览器：请求授权页，跟随 302 到本机回调。"""
    threading.Thread(target=lambda: urllib.request.urlopen(url, timeout=10).read(), daemon=True).start()


def test_oauth_login_flow(mcp_env):
    srv, base = _serve(_OAuthServer)
    _OAuthServer.base = base
    try:
        _cfg(mcp_env, {"remote": {"url": base + "/mcp"}})
        assert mx.mcp_schemas(force=True) == []
        st = mx.server_states()
        assert st[0]["status"] == "需要登录" and st[0]["oauth"] and not st[0]["signed_in"]
        assert "resource_metadata" in mx._servers["remote"].auth_www

        state = mx.login("remote", open_url=_browser)
        assert state["status"] == "已连接" and state["tools"] == ["echo"] and state["signed_in"]
        assert mx.handle(None, "mcp__remote__echo", {"x": "a"})["result"] == "echo a"
        assert b"tok1" not in secret_store.store_file().read_bytes()

        # 过期 → 自动续期
        url = base + "/mcp"
        rec = mcp_oauth.record(url)
        rec["expires_at"] = time.time() - 5
        secret_store.put(mcp_oauth.NS, mcp_oauth.canonical(url), rec)
        assert mcp_oauth.access_token(url) == "tok2"

        mx.logout("remote")
        assert not mcp_oauth.signed_in(url) and mcp_oauth.record(url)["client_id"] == "cid-1"
        assert mx.server_states()[0]["status"] == "需要登录"
    finally:
        mx.shutdown()
        srv.shutdown()


def test_oauth_login_cimd(mcp_env):
    """授权服务器只支持 CIMD：client_id 用官网描述文件地址，回调用登记的端口，不做动态注册。"""
    class Srv(_OAuthServer):
        cimd = True
    srv, base = _serve(Srv)
    Srv.base = base
    try:
        _cfg(mcp_env, {"remote": {"url": base + "/mcp"}})
        mx.mcp_schemas(force=True)
        state = mx.login("remote", open_url=_browser)
        assert state["status"] == "已连接" and state["signed_in"]
        rec = mcp_oauth.record(base + "/mcp")
        assert rec["client_id"] == mcp_oauth.CLIENT_METADATA_URL
        assert rec["redirect_uri"] in mcp_oauth.client_metadata()["redirect_uris"]
    finally:
        mx.shutdown()
        srv.shutdown()


def test_use_cimd_order():
    """默认动态注册；不支持动态注册或配置指定 cimd 时才用 CIMD；固定 client_id 优先于两者。"""
    both = {"cimd": True, "registration_endpoint": "https://a/register"}
    assert not mcp_oauth.use_cimd(both)
    assert mcp_oauth.use_cimd(both, {"client": "cimd"})
    assert mcp_oauth.use_cimd({"cimd": True, "registration_endpoint": ""})
    assert not mcp_oauth.use_cimd({"cimd": False, "registration_endpoint": ""}, {"client": "cimd"})
    assert not mcp_oauth.use_cimd({"cimd": True, "registration_endpoint": ""}, {"client_id": "x"})


def test_cimd_document_matches_client():
    """官网上的 CIMD 描述文件必须和客户端用的一致（改了端口或名字要重新部署官网）。"""
    doc = json.loads((Path(__file__).resolve().parents[1] / "website" / "oauth" / "client.json").read_text("utf-8"))
    assert doc == mcp_oauth.client_metadata()
    assert doc["client_id"] == mcp_oauth.CLIENT_METADATA_URL
    page = (Path(__file__).resolve().parents[1] / "website" / "oauth" / "callback" / "index.html").read_text("utf-8")
    ports = re.search(r"var PORTS = \[([^\]]*)\]", page).group(1)
    assert [int(x.strip(' "')) for x in ports.split(",")] == list(mcp_oauth.CIMD_PORTS)
    assert mcp_oauth.RELAY_REDIRECT.endswith("/oauth/callback/")


def test_oauth_login_https_relay(mcp_env):
    """oauth.redirect = "https"：注册和授权用官网中转页地址，state 开头是本机回调端口，换 token 也用中转地址。"""
    seen = {}

    class Srv(_OAuthServer):
        pass

    def relay(url):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        seen.update(q)
        assert q["redirect_uri"] == mcp_oauth.RELAY_REDIRECT
        port = int(q["state"].split(".")[0])
        assert port in mcp_oauth.CIMD_PORTS
        code = "code-relay"
        _OAuthServer.codes[code] = (q["code_challenge"], q["redirect_uri"])
        cb = "http://127.0.0.1:%d/callback?%s" % (port, urllib.parse.urlencode({"code": code, "state": q["state"]}))
        threading.Thread(target=lambda: urllib.request.urlopen(cb, timeout=10).read(), daemon=True).start()

    srv, base = _serve(Srv)
    Srv.base = base
    try:
        _cfg(mcp_env, {"remote": {"url": base + "/mcp", "oauth": {"redirect": "https"}}})
        mx.mcp_schemas(force=True)
        state = mx.login("remote", open_url=relay)
        assert state["status"] == "已连接" and state["signed_in"]
        assert mcp_oauth.record(base + "/mcp")["redirect_uri"] == mcp_oauth.RELAY_REDIRECT
    finally:
        mx.shutdown()
        srv.shutdown()


def test_static_header_skips_oauth(mcp_env):
    cfg = {"url": "http://x/mcp", "headers": {"Authorization": "Bearer abc"}}
    assert not mx._uses_oauth(cfg)
    assert mx._uses_oauth({"url": "http://x/mcp", "headers": {"Authorization": "Bearer "}})
    h = mx.remote_headers({"url": "http://x/mcp", "headers": {"Authorization": "Bearer ", "X": "1"}, "oauth": False})
    assert h.pop("User-Agent").startswith("HoudiniAgent/") and h == {"X": "1"}


def test_www_authenticate_parse():
    d = mcp_oauth.parse_www_authenticate('Bearer realm="r", resource_metadata="https://a/b", scope="x y", error=invalid_token')
    assert d == {"realm": "r", "resource_metadata": "https://a/b", "scope": "x y", "error": "invalid_token"}


# ─────────────────────────── 插件 inputs ───────────────────────────

def _plugin_with_inputs(tmp_path):
    d = plugins.installed_root() / "keyed"
    d.mkdir(parents=True)
    (d / "plugin.json").write_text(json.dumps({
        "id": "keyed", "name": "Keyed",
        "inputs": [{"key": "DEMO_API_KEY", "label": "API Key", "url": "https://example.com/keys"},
                   {"key": "DEMO_REGION", "label": "Region", "secret": False, "required": False, "default": "us"}],
        "mcpServers": {"keyed": {"command": "demo", "args": ["--region", "${DEMO_REGION}"],
                                 "env": {"API_KEY": "${DEMO_API_KEY}", "ROOT": "${PLUGIN_ROOT}"}}},
    }), encoding="utf-8")
    plugins.bump()
    return d


def test_plugin_inputs_fill_and_missing(mcp_env, monkeypatch):
    monkeypatch.delenv("DEMO_API_KEY", raising=False)
    d = _plugin_with_inputs(mcp_env)
    cfg = plugins.mcp_servers()["keyed"]
    assert cfg["_missing"] == ["API Key"] and cfg["args"] == ["--region", "us"]
    assert cfg["env"]["ROOT"] == str(d)
    s = mx.Server("keyed", cfg)
    assert s.ensure() is False and s.status == "需要配置"

    plugins.set_inputs("keyed", {"DEMO_API_KEY": "sk-abcdef123456", "NOT_DECLARED": "x"})
    cfg = plugins.mcp_servers()["keyed"]
    assert "_missing" not in cfg and cfg["env"]["API_KEY"] == "sk-abcdef123456"
    assert "NOT_DECLARED" not in plugins.input_values("keyed")
    st = {i["key"]: i for i in plugins.input_state(plugins.get("keyed"))}
    assert st["DEMO_API_KEY"]["set"] and st["DEMO_API_KEY"]["value"] == "" and st["DEMO_API_KEY"]["hint"] == "…3456"
    assert st["DEMO_REGION"]["placeholder"] == "us" and not st["DEMO_REGION"]["set"]
    assert b"sk-abcdef" not in secret_store.store_file().read_bytes()
    assert "sk-abcdef" not in (d / "plugin.json").read_text(encoding="utf-8")

    plugins.set_inputs("keyed", {"DEMO_API_KEY": ""})
    assert plugins.mcp_servers()["keyed"]["_missing"] == ["API Key"]

    from houdini_agent.plugins import install
    plugins.set_inputs("keyed", {"DEMO_API_KEY": "k2"})
    install.uninstall("keyed")
    assert secret_store.get_all("plugin:keyed") == {}


def test_plugin_inputs_from_env(mcp_env, monkeypatch):
    monkeypatch.setenv("DEMO_API_KEY", "from-env")
    _plugin_with_inputs(mcp_env)
    cfg = plugins.mcp_servers()["keyed"]
    assert "_missing" not in cfg and cfg["env"]["API_KEY"] == "from-env"
    assert plugins.input_state(plugins.get("keyed"))[0]["from_env"]


def test_optional_inputs_dropped_from_env():
    from houdini_agent import plugins
    cfg = {"command": "npx", "args": ["${DIR}"], "env": {"GODOT_PATH": "${GODOT_PATH}", "X": "1"},
           "headers": {"Authorization": "Bearer ${TOK}"}}
    out = plugins._fill(cfg, {"DIR": "D:/p", "GODOT_PATH": "", "TOK": ""})
    assert out["args"] == ["D:/p"] and out["env"] == {"X": "1"} and out["headers"] == {}


def test_exit_reason_keeps_first_error_line():
    t = mx.StdioTransport.__new__(mx.StdioTransport)
    t._stderr_tail = ('{"level":"fatal","message":"Authentication failed - check your Slack tokens"}\n'
                      + "    at frame (x.js:1:1)\n" * 60)
    r = t.exit_reason()
    assert r.startswith('{"level":"fatal"') and "Authentication failed" in r and len(r) < 1000
