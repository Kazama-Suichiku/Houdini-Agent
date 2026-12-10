# -*- coding: utf-8 -*-
"""外部 MCP：配置解析、工具名清洗、stdio 端到端（假服务器）、Streamable HTTP（SSE）。"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from houdini_agent.core.app_tools import mcp_external as mx

FAKE_SERVER = r'''
import json, sys
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
TOOLS = [
    {"name": "echo", "description": "回声", "inputSchema": {"type": "object",
     "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "snap.shot", "description": "图片", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "fail", "description": "总是失败", "inputSchema": {"type": "object", "properties": {}}},
]
def send(o):
    sys.stdout.write(json.dumps(o, ensure_ascii=False) + "\n"); sys.stdout.flush()
print("log line that is not json", flush=True)
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    m = json.loads(line)
    mid, meth, p = m.get("id"), m.get("method"), m.get("params") or {}
    if mid is None:
        continue
    if meth == "initialize":
        assert p["protocolVersion"] == "2025-06-18"
        send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2025-06-18",
              "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "0"}}})
    elif meth == "tools/list":
        if p.get("cursor") == "page2":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS[2:]}})
        else:
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS[:2], "nextCursor": "page2"}})
    elif meth == "tools/call":
        n, a = p["name"], p.get("arguments") or {}
        if n == "echo":
            r = {"content": [{"type": "text", "text": "echo:" + a.get("text", "")}]}
        elif n == "snap.shot":
            r = {"content": [{"type": "text", "text": "截图"},
                             {"type": "image", "data": PNG, "mimeType": "image/png"}]}
        else:
            r = {"content": [{"type": "text", "text": "坏了"}], "isError": True}
        send({"jsonrpc": "2.0", "id": mid, "result": r})
    else:
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "nope"}})
'''


@pytest.fixture
def mcp_env(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    mx.shutdown()
    yield tmp_path
    mx.shutdown()


def _write_cfg(tmp_path, servers):
    p = tmp_path / "HoudiniAgent" / "mcp_servers.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"mcpServers": servers}, ensure_ascii=False), encoding="utf-8")
    return p


def test_config_parsing(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"mcpServers": {
        "a": {"command": "x", "args": ["1"]},
        "b": {"url": "http://h/mcp"},
        "bad": {"foo": 1},
        "nd": "str"}}), encoding="utf-8")
    cfgs, err = mx.load_config(p)
    assert err == "" and set(cfgs) == {"a", "b"}
    assert mx.load_config(tmp_path / "missing.json") == ({}, "")
    p.write_text("{not json", encoding="utf-8")
    assert mx.load_config(p)[1]
    p.write_text('{"x": 1}', encoding="utf-8")
    assert "mcpServers" in mx.load_config(p)[1]


def test_config_path_uses_localappdata(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert mx.config_path() == tmp_path / "HoudiniAgent" / "mcp_servers.json"


def test_name_sanitizing():
    assert mx.make_tool_name("my server", "snap.shot") == "mcp__my_server__snap_shot"
    assert mx.make_tool_name("服务器", "工具") == "mcp__x__x"
    long = mx.make_tool_name("s" * 40, "t" * 60)
    assert len(long) <= 64 and long.startswith("mcp__")
    import re
    assert re.fullmatch(r"[A-Za-z0-9_-]+", long)
    taken = {"mcp__a__b_c"}
    n2 = mx.make_tool_name("a", "b.c", taken)
    assert n2 != "mcp__a__b_c" and len(n2) <= 64


def test_no_config_is_fast_and_empty(mcp_env):
    schemas = (mx.TOOLS() + mx.mcp_schemas())
    assert [t["function"]["name"] for t in schemas] == ["connectors_status", "set_connector_enabled", "reconnect_connector"]
    r = mx.handle(None, "connectors_status", {})
    assert r["success"] and "没有安装任何连接器" in r["result"]
    assert mx.handle(None, "read_file", {}) is None


def test_stdio_end_to_end(mcp_env):
    script = mcp_env / "fake_mcp.py"
    script.write_text(FAKE_SERVER, encoding="utf-8")
    _write_cfg(mcp_env, {
        "fake srv": {"command": sys.executable, "args": ["-u", str(script)], "env": {"X": "1"}},
        "off": {"command": sys.executable, "args": [str(script)], "disabled": True},
        "broken": {"command": "definitely-not-a-command-xyz"},
    })
    schemas = (mx.TOOLS() + mx.mcp_schemas())
    names = [t["function"]["name"] for t in schemas]
    assert set(names) == {"connectors_status", "set_connector_enabled", "reconnect_connector", "mcp__fake_srv__echo",
                          "mcp__fake_srv__snap_shot", "mcp__fake_srv__fail"}   # 分页拿全 3 个
    echo = next(t for t in schemas if t["function"]["name"] == "mcp__fake_srv__echo")["function"]
    assert echo["description"].startswith("[MCP:fake srv]")
    assert echo["parameters"]["required"] == ["text"]
    assert mx.CONFIRM == {"mcp__fake_srv__echo", "mcp__fake_srv__snap_shot", "mcp__fake_srv__fail"}
    assert set(mx.deferred_candidates()) == mx.CONFIRM

    r = mx.handle(None, "mcp__fake_srv__echo", {"text": "你好"})
    assert r == {"success": True, "result": "echo:你好"}
    r = mx.handle(None, "mcp__fake_srv__snap_shot", {})
    assert r["success"] and r["_image_media_type"] == "image/png" and r["_viewport_image"].startswith("iVBOR")
    r = mx.handle(None, "mcp__fake_srv__fail", {})
    assert r["success"] is False and "坏了" in r["error"]
    assert mx.handle(None, "mcp__fake_srv__nope", {})["success"] is False

    # 并发调用（读线程按 id 分发）
    out = []
    ths = [threading.Thread(target=lambda i=i: out.append(
        mx.handle(None, "mcp__fake_srv__echo", {"text": str(i)})["result"])) for i in range(8)]
    [t.start() for t in ths]
    [t.join(10) for t in ths]
    assert sorted(out) == sorted("echo:%d" % i for i in range(8))

    rows = {json.loads(l)["name"]: json.loads(l) for l in mx.handle(None, "connectors_status", {})["result"].splitlines()
            if l.startswith("{")}
    assert rows["fake srv"]["status"] == "connected" and rows["fake srv"]["tool_count"] == 3
    assert rows["off"]["status"] == "disabled" and rows["fake srv"]["kind"] == "user_config"
    assert rows["broken"]["status"] == "failed" and rows["broken"]["error"]

    # 进程被杀 → 下次调用自动重连
    proc = mx._servers["fake srv"].transport.proc
    proc.kill()
    proc.wait(5)
    r = mx.handle(None, "mcp__fake_srv__echo", {"text": "again"})
    assert r["success"] and r["result"] == "echo:again"

    mx.shutdown()
    assert proc.poll() is not None


def test_convert_result_variants():
    r = mx.convert_result({"content": [], "structuredContent": {"a": 1}})
    assert r["success"] and '"a": 1' in r["result"]
    r = mx.convert_result({"content": [{"type": "resource", "resource": {"uri": "file:///x", "text": "T"}}]})
    assert "file:///x" in r["result"] and "T" in r["result"]
    assert mx.convert_result({"content": [], "isError": True})["success"] is False


class _SseHandler(BaseHTTPRequestHandler):
    sessions = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _SseHandler.sessions.append(self.headers.get("Mcp-Session-Id"))
        if "id" not in body:
            self.send_response(202)
            self.end_headers()
            return
        meth, mid = body["method"], body["id"]
        if meth == "initialize":
            res = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "h"}}
        elif meth == "tools/list":
            res = {"tools": [{"name": "ping_tool", "inputSchema": {"type": "object", "properties": {}}}]}
        else:
            res = {"content": [{"type": "text", "text": "pong " + str(self.headers.get("Authorization"))}]}
        if meth == "tools/call":   # SSE 流：先来一条通知，再来结果
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Mcp-Session-Id", "sess-1")
            self.end_headers()
            note = {"jsonrpc": "2.0", "method": "notifications/progress", "params": {}}
            self.wfile.write(("event: message\ndata: %s\n\n" % json.dumps(note)).encode())
            self.wfile.write(("data: %s\n\n" % json.dumps({"jsonrpc": "2.0", "id": mid, "result": res})).encode())
            return
        data = json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Mcp-Session-Id", "sess-1")
        self.end_headers()
        self.wfile.write(data)

    def do_DELETE(self):
        self.send_response(200)
        self.end_headers()


def test_http_transport_sse(mcp_env):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _SseHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        _write_cfg(mcp_env, {"web": {"url": "http://127.0.0.1:%d/mcp" % srv.server_address[1],
                                     "headers": {"Authorization": "Bearer t"}}})
        names = [t["function"]["name"] for t in (mx.TOOLS() + mx.mcp_schemas())]
        assert "mcp__web__ping_tool" in names
        r = mx.handle(None, "mcp__web__ping_tool", {})
        assert r == {"success": True, "result": "pong Bearer t"}
        assert _SseHandler.sessions[0] is None and _SseHandler.sessions[-1] == "sess-1"
    finally:
        mx.shutdown()
        srv.shutdown()


def test_sync_tools_never_connects(monkeypatch):
    """会话创建路径上的 TOOLS() 不得连接外部服务器（防启动卡 25s）。"""
    import houdini_agent.core.app_tools.mcp_external as mx2
    called = []
    monkeypatch.setattr(mx2, "mcp_schemas", lambda: called.append(1) or [])
    names = [t["function"]["name"] for t in mx2.TOOLS()]
    assert names == ["connectors_status", "set_connector_enabled", "reconnect_connector"] and not called


class _Sess:
    def __init__(self):
        self.tools, self.deferred_tools, self.connectors_off = [], {}, set()


class _Ctx:
    def __init__(self):
        self.app_session = _Sess()
        self.blocks = []

    def app_model_info(self):
        return {"mode": "Agent"}

    def app_add_block(self, b):
        self.blocks.append(b)


def test_session_connector_flow(mcp_env):
    """查状态 → 本会话启用 → tool_search 加载 → 调用 → 停用后拒绝。"""
    from houdini_agent.core import app_tools
    from houdini_agent.core.app_tools import tool_search as ts
    script = mcp_env / "fake_mcp.py"
    script.write_text(FAKE_SERVER, encoding="utf-8")
    _write_cfg(mcp_env, {"fake": {"command": sys.executable, "args": ["-u", str(script)]}})
    ctx = _Ctx()
    sess = ctx.app_session
    sess.tools = list(app_tools.all_schemas())
    ts.apply(sess)
    sess.connectors_off = {"fake"}
    try:
        row = json.loads(app_tools.dispatch(ctx, "connectors_status", {})["result"].splitlines()[0])
        assert row["status"] == "connected" and row["enabled_in_session"] is False and row["tool_count"] == 3
        mx.apply_session(sess)
        assert "mcp__fake__echo" not in sess.deferred_tools
        assert "已停用" in app_tools.dispatch(ctx, "mcp__fake__echo", {"text": "x"})["error"]

        r = app_tools.dispatch(ctx, "set_connector_enabled", {"name": "fake", "enabled": True})
        assert r["success"] and "mcp__fake__echo" in r["result"] and "fake" not in sess.connectors_off
        desc = next(t for t in sess.tools if t["function"]["name"] == "tool_search")["function"]["description"]
        assert "连接器 fake（mcp__fake__<工具>，3 个）" in desc
        r = app_tools.dispatch(ctx, "tool_search", {"query": "select:mcp__fake__echo"})
        assert [t["function"]["name"] for t in r["_add_tools"]] == ["mcp__fake__echo"]
        assert "mcp__fake__echo" in app_tools.confirm_names()
        assert app_tools.dispatch(ctx, "mcp__fake__echo", {"text": "hi"})["result"] == "echo:hi"

        app_tools.dispatch(ctx, "set_connector_enabled", {"name": "fake", "enabled": False})
        assert not any(t["function"]["name"].startswith("mcp__fake") for t in sess.tools)
        assert not any(n.startswith("mcp__fake") for n in sess.deferred_tools)
        assert app_tools.dispatch(ctx, "set_connector_enabled", {"name": "nope", "enabled": True})["success"] is False

        r = app_tools.dispatch(ctx, "reconnect_connector", {"name": "fake"})
        assert '"status": "connected"' in r["result"]
    finally:
        mx.shutdown()


def test_new_connector_usable_in_current_session(mcp_env):
    """会话建好之后才装的连接器：不用新开对话，tool_search 当场连上并加载。"""
    from houdini_agent.core import app_tools
    from houdini_agent.core.app_tools import tool_search as ts
    ctx = _Ctx()
    sess = ctx.app_session
    sess.tools = list(app_tools.all_schemas())
    ts.apply(sess)
    mx.mcp_schemas()
    mx.apply_session(sess)
    assert not any(n.startswith("mcp__") for n in sess.deferred_tools)
    script = mcp_env / "fake_mcp.py"
    script.write_text(FAKE_SERVER, encoding="utf-8")
    _write_cfg(mcp_env, {"fake": {"command": sys.executable, "args": ["-u", str(script)]}})
    try:
        r = app_tools.dispatch(ctx, "tool_search", {"query": "select:mcp__fake__echo"})
        assert r["success"] and "_missing" not in r
        assert [t["function"]["name"] for t in r["_add_tools"]] == ["mcp__fake__echo"]
        assert app_tools.dispatch(ctx, "mcp__fake__echo", {"text": "hi"})["result"] == "echo:hi"
    finally:
        mx.shutdown()


def test_plugin_tools_search_and_suggest(mcp_env):
    from houdini_agent.core import app_tools
    ctx = _Ctx()
    r = app_tools.dispatch(ctx, "search_plugins", {"query": "fetch"})
    first = json.loads(r["result"].splitlines()[0])
    assert first["id"] == "fetch" and first["installed"] is False and first["verify"] == "connected"
    rows = [json.loads(l) for l in app_tools.dispatch(ctx, "list_plugins", {})["result"].splitlines()]
    assert {"core", "houdini"} <= {x["id"] for x in rows}
    r = app_tools.dispatch(ctx, "suggest_plugins", {"ids": ["fetch"], "reason": "读网页"})
    assert r["success"] and ctx.blocks == [{"kind": "plugin_suggest", "ids": ["fetch"], "reason": "读网页"}]
    assert app_tools.dispatch(ctx, "suggest_plugins", {"ids": ["no-such"]})["success"] is False


def test_plugin_tools_include_registry(mcp_env, monkeypatch):
    from houdini_agent.core import app_tools
    from test_plugin_install import _reg_item, fake_registry
    fake_registry(monkeypatch, [_reg_item("io.github.qq/qq-render-farm",
                                          remotes=[{"type": "streamable-http", "url": "https://qq.example/mcp"}])])
    ctx = _Ctx()
    rows = [json.loads(l) for l in app_tools.dispatch(ctx, "search_plugins", {"query": "qq render"})["result"].splitlines()]
    assert rows[-1]["id"] == "reg-io-github-qq-qq-render-farm" and rows[-1]["verify"] == "unverified"
    r = app_tools.dispatch(ctx, "suggest_plugins", {"ids": ["reg-io-github-qq-qq-render-farm"], "reason": "未验证"})
    assert r["success"] and ctx.blocks[0]["cards"][0]["id"] == "reg-io-github-qq-qq-render-farm"
