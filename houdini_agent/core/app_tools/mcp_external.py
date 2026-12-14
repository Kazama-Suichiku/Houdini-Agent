# -*- coding: utf-8 -*-
"""外部 MCP 服务器接入（无第三方依赖的最小 MCP 客户端）。

配置：<用户数据目录>/mcp_servers.json（utils/app_dirs），
与 Claude Desktop / Claude Code 同格式：
    {"mcpServers": {
        "fs":  {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:/work"],
                "env": {}, "cwd": ""},
        "web": {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer ..."}},
        "off": {"command": "uvx", "args": ["x"], "disabled": true}}}

传输：
- stdio：JSON-RPC 2.0，按行分隔；后台读线程 + 每请求 id 的等待槽。
- Streamable HTTP：POST JSON-RPC，响应可为 application/json 或 text/event-stream，
  保持 Mcp-Session-Id。
- 旧式 HTTP+SSE：GET 事件流拿 endpoint，再往 endpoint POST。"type": "sse" 指定；没写 type 时
  地址以 /sse 结尾按 SSE，Streamable HTTP 回 400/404/405 也退回 SSE。

远程服务器的认证：headers 里写死 Authorization 就用它；否则走 OAuth（core/mcp_oauth.py，
回 401 时状态变“需要登录”，用户在插件页登录）。"oauth": {"client_id", "client_secret", "scopes",
"callback_port"} 给不支持动态注册的服务器；"oauth": false 关掉。

工具名：mcp__<server>__<tool>（只含 [A-Za-z0-9_-]，≤64 字符）。全部需确认（外部副作用）。
"""

from __future__ import annotations

import atexit
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait as _fwait
from pathlib import Path
from houdini_agent.utils.app_dirs import data_path
from typing import Dict, List, Optional, Tuple

PROTOCOL_VERSION = "2025-06-18"
INIT_TIMEOUT = 20.0
CALL_TIMEOUT = 120.0
LIST_TIMEOUT = 30.0
CONNECT_BUDGET = 25.0        # TOOLS() 里连接全部服务器的总等待上限
CACHE_TTL = 60.0             # schema 缓存；配置文件变动立即失效
CLIENT_INFO = {"name": "houdini-agent", "version": "1.0"}

_lock = threading.RLock()


# ─────────────────────────── 配置 ───────────────────────────

def config_path() -> Path:
    return data_path("mcp_servers.json")


def load_config(path: Optional[Path] = None) -> Tuple[Dict[str, dict], str]:
    """返回 ({name: cfg}, error)。文件不存在 → ({}, "")。"""
    p = Path(path) if path else config_path()
    if not p.is_file():
        return {}, ""
    try:
        raw = json.loads(p.read_text(encoding="utf-8-sig") or "{}")
    except Exception as e:
        return {}, "配置文件解析失败: %s" % e
    servers = raw.get("mcpServers") if isinstance(raw, dict) else None
    if servers is None and isinstance(raw, dict):
        servers = raw.get("servers")
    if not isinstance(servers, dict):
        return {}, "配置文件缺少 mcpServers 对象"
    out = {}
    for name, cfg in servers.items():
        if not isinstance(cfg, dict):
            continue
        if not (cfg.get("command") or cfg.get("url")):
            continue
        out[str(name)] = dict(cfg)
    return out, ""


_SAN = re.compile(r"[^A-Za-z0-9_-]")


def sanitize(s: str) -> str:
    s = _SAN.sub("_", str(s or "")).strip("_")
    return s or "x"


def make_tool_name(server: str, tool: str, taken: Optional[set] = None) -> str:
    base = "mcp__%s__%s" % (sanitize(server), sanitize(tool))
    name = base
    if len(name) > 64:
        h = hashlib.sha1(base.encode("utf-8")).hexdigest()[:8]
        name = base[:64 - 9] + "_" + h
    if taken is not None and name in taken:
        h = hashlib.sha1(("%s/%s" % (server, tool)).encode("utf-8")).hexdigest()[:6]
        name = name[:64 - 7] + "_" + h
        i = 2
        while name in taken:
            name = name[:64 - 3] + "_%02d" % i
            i += 1
    return name


# ─────────────────────────── 传输：stdio ───────────────────────────

class McpError(Exception):
    pass


class _Waiter:
    __slots__ = ("event", "msg")

    def __init__(self):
        self.event = threading.Event()
        self.msg = None


def _resolve_command(cmd: str, env: dict) -> str:
    """npx/uvx 在 Windows 上是 .cmd/.exe，shutil.which 按 PATHEXT 解析。"""
    if os.path.isabs(cmd) and os.path.exists(cmd):
        return cmd
    found = shutil.which(cmd, path=env.get("PATH") or env.get("Path"))
    return found or cmd


class StdioTransport:
    def __init__(self, name: str, cfg: dict):
        self.name = name
        self.cfg = cfg
        self.proc: Optional[subprocess.Popen] = None
        self._ids = itertools.count(1)
        self._pending: Dict[int, _Waiter] = {}
        self._plock = threading.Lock()
        self._wlock = threading.Lock()
        self._stderr_tail = ""

    def start(self):
        env = dict(os.environ)
        # MCP 规定 stdio 消息是 UTF-8；Python 写的服务器在英文等非 UTF-8 系统上默认按 ANSI 代码页输出，遇到中文直接崩
        env.setdefault("PYTHONIOENCODING", "utf-8")
        for k, v in (self.cfg.get("env") or {}).items():
            env[str(k)] = str(v)
        cmd = _resolve_command(str(self.cfg["command"]), env)
        args = [str(a) for a in (self.cfg.get("args") or [])]
        cwd = str(self.cfg.get("cwd") or "") or None
        if cwd and not os.path.isdir(cwd):
            raise McpError("cwd 不存在: %s" % cwd)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        try:
            self.proc = subprocess.Popen(
                [cmd] + args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, cwd=cwd, env=env, bufsize=0, creationflags=flags,
                start_new_session=sys.platform != "win32")   # Unix：自成进程组，关闭时整组结束（npx 等会再起子进程）
        except FileNotFoundError:
            raise McpError("找不到命令: %s（检查是否已安装并在 PATH 中）" % self.cfg["command"])
        threading.Thread(target=self._read_loop, daemon=True,
                         name="mcp-%s-out" % self.name).start()
        threading.Thread(target=self._err_loop, daemon=True,
                         name="mcp-%s-err" % self.name).start()

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _err_loop(self):
        p = self.proc
        try:
            for line in iter(p.stderr.readline, b""):
                self._stderr_tail = (self._stderr_tail + line.decode("utf-8", "replace"))[-4000:]
        except Exception:
            pass

    def _read_loop(self):
        p = self.proc
        try:
            for line in iter(p.stdout.readline, b""):
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line.decode("utf-8", "replace"))
                except Exception:
                    continue   # 非 JSON 输出（有些服务器往 stdout 打日志）
                for m in (msg if isinstance(msg, list) else [msg]):
                    self._on_message(m)
        except Exception:
            pass
        finally:
            with self._plock:
                waiters = list(self._pending.values())
                self._pending.clear()
            for w in waiters:
                w.msg = {"error": {"code": -32000, "message": "服务器进程已退出。%s"
                                   % self.exit_reason()}}
                w.event.set()

    def _on_message(self, m: dict):
        if not isinstance(m, dict):
            return
        if "method" in m:
            if "id" in m:   # 服务器发来的请求：ping 回空，其它一律不支持
                if m.get("method") == "ping":
                    self._send({"jsonrpc": "2.0", "id": m["id"], "result": {}})
                else:
                    self._send({"jsonrpc": "2.0", "id": m["id"],
                                "error": {"code": -32601, "message": "client does not support %s"
                                          % m.get("method")}})
            return
        mid = m.get("id")
        with self._plock:
            w = self._pending.pop(mid, None)
        if w is not None:
            w.msg = m
            w.event.set()

    def _send(self, obj: dict):
        data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
        with self._wlock:
            if not self.alive():
                raise McpError("服务器进程未运行。%s" % self.exit_reason())
            self.proc.stdin.write(data)
            self.proc.stdin.flush()

    def stderr_tail(self) -> str:
        return self._stderr_tail.strip()

    def exit_reason(self) -> str:
        """进程退出时给用户看的原因：stderr 末尾常是一大段调用栈，真正的原因（"Authentication failed"）在前面，
        所以把第一条像错误的行放在最前面。"""
        tail = self.stderr_tail()
        if len(tail) <= 800:
            return tail
        first = next((ln.strip() for ln in tail.splitlines()
                      if _ERR_LINE.search(ln) and not ln.strip().startswith("at ")), "")
        end = tail[-600:]
        return (first[:300] + " … " + end) if first and first not in end else tail[-800:]

    def request(self, method: str, params: Optional[dict], timeout: float) -> dict:
        mid = next(self._ids)
        w = _Waiter()
        with self._plock:
            self._pending[mid] = w
        msg = {"jsonrpc": "2.0", "id": mid, "method": method}
        if params is not None:
            msg["params"] = params
        try:
            self._send(msg)
        except (OSError, ValueError) as e:
            with self._plock:
                self._pending.pop(mid, None)
            raise McpError("写入服务器失败: %s" % e)
        if not w.event.wait(timeout):
            with self._plock:
                self._pending.pop(mid, None)
            try:
                self._send({"jsonrpc": "2.0", "method": "notifications/cancelled",
                            "params": {"requestId": mid, "reason": "timeout"}})
            except Exception:
                pass
            raise McpError("%s 超时（%.0fs）" % (method, timeout))
        return _unwrap(w.msg)

    def notify(self, method: str, params: Optional[dict] = None):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)

    def close(self):
        p = self.proc
        self.proc = None
        if p is None:
            return
        try:
            p.stdin.close()
        except Exception:
            pass
        try:
            p.wait(timeout=1.5)
        except Exception:
            try:
                if sys.platform == "win32":
                    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                   timeout=5)
                else:
                    import signal
                    os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass


def _unwrap(msg: Optional[dict]) -> dict:
    if not isinstance(msg, dict):
        raise McpError("无效响应")
    if msg.get("error"):
        err = msg["error"]
        if isinstance(err, dict):
            raise McpError("%s (code %s)" % (err.get("message") or "error", err.get("code")))
        raise McpError(str(err))
    res = msg.get("result")
    return res if isinstance(res, dict) else {}


# ─────────────────────────── 远程服务器的认证 ───────────────────────────

_ERR_LINE = re.compile(r"fatal|error|failed|denied|invalid|not found|exception", re.I)


class McpAuthRequired(McpError):
    """服务器回 401：需要登录（OAuth）或者 token 不对。www 是 WWW-Authenticate 头。"""

    def __init__(self, msg: str, www: str = ""):
        super().__init__(msg)
        self.www = www


def _http_error(e: urllib.error.HTTPError) -> McpError:
    body = ""
    try:
        body = e.read().decode("utf-8", "replace")[:500]
    except Exception:
        pass
    www = (e.headers.get("WWW-Authenticate") if e.headers else "") or ""
    if e.code == 401 or (e.code == 403 and "insufficient_scope" in www):
        return McpAuthRequired("HTTP %s：需要登录或 token 无效 %s" % (e.code, body[:200]), www)
    err = McpError("HTTP %s %s" % (e.code, body))
    err.status = e.code
    return err


def remote_headers(cfg: dict) -> dict:
    """配置里的 headers（丢掉没填的空值，如未填 key 时的 "Bearer "）；没写 Authorization 时带上 OAuth token。"""
    from houdini_agent.core import mcp_oauth
    h = {"User-Agent": mcp_oauth.user_agent()}
    for k, v in (cfg.get("headers") or {}).items():
        v = str(v).strip()
        if v and v.lower() not in ("bearer", "token", "basic"):
            h[str(k)] = v
    if _uses_oauth(cfg) and not any(k.lower() == "authorization" for k in h):
        tok = mcp_oauth.access_token(str(cfg["url"]))
        if tok:
            h["Authorization"] = "Bearer " + tok
    return h


def _uses_oauth(cfg: dict) -> bool:
    """没在 headers 里写死 Authorization（且没写 "oauth": false）的远程服务器走 OAuth。"""
    if cfg.get("oauth") is False:
        return False
    return not any(k.lower() == "authorization" and str(v).strip().lower() not in ("", "bearer", "token")
                   for k, v in (cfg.get("headers") or {}).items())


# ─────────────────────────── 传输：Streamable HTTP ───────────────────────────

class HttpTransport:
    def __init__(self, name: str, cfg: dict):
        self.name = name
        self.cfg = cfg
        self.url = str(cfg["url"])
        self.session_id = ""
        self.protocol = ""
        self._expired = False
        self._ids = itertools.count(1)

    def start(self):
        pass

    def alive(self) -> bool:
        return not self._expired

    def stderr_tail(self) -> str:
        return ""

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json",
             "Accept": "application/json, text/event-stream"}
        h.update(remote_headers(self.cfg))
        if self.session_id:
            h["Mcp-Session-Id"] = self.session_id
        if self.protocol:
            h["MCP-Protocol-Version"] = self.protocol
        return h

    def _post(self, obj: dict, timeout: float, want_id=None, _retry: bool = True) -> Optional[dict]:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        headers = self._headers()
        req = urllib.request.Request(self.url, data=data, headers=headers, method="POST")
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            err = _http_error(e)
            if isinstance(err, McpAuthRequired) and _retry and _uses_oauth(self.cfg):
                from houdini_agent.core import mcp_oauth
                if mcp_oauth.refresh(self.url):        # token 过期：续一次再试
                    return self._post(obj, timeout, want_id, _retry=False)
            if e.code == 404 and self.session_id:
                self.session_id = ""   # 会话过期：下次需重新 initialize
                self._expired = True
            raise err
        except Exception as e:
            raise McpError("连接失败: %s" % e)
        with resp:
            sid = resp.headers.get("Mcp-Session-Id")
            if sid:
                self.session_id = sid
            if want_id is None:
                return None
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "text/event-stream" in ctype:
                return self._read_sse(resp, want_id)
            raw = resp.read().decode("utf-8", "replace").strip()
            if not raw:
                raise McpError("空响应")
            msg = json.loads(raw)
            for m in (msg if isinstance(msg, list) else [msg]):
                if isinstance(m, dict) and m.get("id") == want_id and "method" not in m:
                    return m
            raise McpError("响应中没有对应 id 的结果")

    @staticmethod
    def _read_sse(resp, want_id) -> dict:
        buf: List[str] = []
        for raw in resp:
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line.startswith("data:"):
                buf.append(line[5:].lstrip(" "))
                continue
            if line == "" and buf:
                payload = "\n".join(buf)
                buf = []
                try:
                    m = json.loads(payload)
                except Exception:
                    continue
                for x in (m if isinstance(m, list) else [m]):
                    if isinstance(x, dict) and x.get("id") == want_id and "method" not in x:
                        return x
        if buf:
            try:
                m = json.loads("\n".join(buf))
                if isinstance(m, dict) and m.get("id") == want_id:
                    return m
            except Exception:
                pass
        raise McpError("SSE 流结束但没有收到结果")

    def request(self, method: str, params: Optional[dict], timeout: float) -> dict:
        mid = next(self._ids)
        msg = {"jsonrpc": "2.0", "id": mid, "method": method}
        if params is not None:
            msg["params"] = params
        return _unwrap(self._post(msg, timeout, want_id=mid))

    def notify(self, method: str, params: Optional[dict] = None):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        try:
            self._post(msg, 15.0, want_id=None)
        except McpError:
            pass

    def close(self):
        if self.session_id:
            try:
                req = urllib.request.Request(self.url, headers=self._headers(), method="DELETE")
                urllib.request.urlopen(req, timeout=3).close()
            except Exception:
                pass
        self.session_id = ""


# ─────────────────────────── 传输：旧式 HTTP+SSE（2024-11-05） ───────────────────────────

class SseTransport:
    """GET 打开事件流，第一条 endpoint 事件给出 POST 地址；响应都从事件流回来。"""

    def __init__(self, name: str, cfg: dict):
        self.name = name
        self.cfg = cfg
        self.url = str(cfg["url"])
        self.endpoint = ""
        self._resp = None
        self._ids = itertools.count(1)
        self._pending: Dict[int, _Waiter] = {}
        self._plock = threading.Lock()
        self._ready = threading.Event()
        self._closed = False
        self._error = ""

    def start(self):
        h = {"Accept": "text/event-stream", "Cache-Control": "no-cache"}
        h.update(remote_headers(self.cfg))
        req = urllib.request.Request(self.url, headers=h, method="GET")
        try:
            self._resp = urllib.request.urlopen(req, timeout=INIT_TIMEOUT)
        except urllib.error.HTTPError as e:
            raise _http_error(e)
        except Exception as e:
            raise McpError("连接失败: %s" % e)
        ctype = (self._resp.headers.get("Content-Type") or "").lower()
        if "text/event-stream" not in ctype:
            self._resp.close()
            raise McpError("不是 SSE 端点（Content-Type: %s）" % ctype)
        try:   # 事件流可能长时间没数据：去掉读超时
            self._resp.fp.raw._sock.settimeout(None)
        except Exception:
            pass
        threading.Thread(target=self._read_loop, daemon=True, name="mcp-%s-sse" % self.name).start()
        if not self._ready.wait(INIT_TIMEOUT):
            self.close()
            raise McpError("SSE 流没有发来 endpoint 事件")
        if not self.endpoint:
            raise McpError(self._error or "SSE 流已关闭")

    def alive(self) -> bool:
        return not self._closed and bool(self.endpoint)

    def stderr_tail(self) -> str:
        return self._error

    def _read_loop(self):
        event, buf = "message", []
        try:
            for raw in self._resp:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line.startswith(":"):
                    continue
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    buf.append(line[5:].lstrip(" "))
                elif line == "":
                    if buf:
                        self._dispatch(event, "\n".join(buf))
                    event, buf = "message", []
        except Exception as e:
            self._error = str(e)
        finally:
            self._closed = True
            self._ready.set()
            with self._plock:
                waiters = list(self._pending.values())
                self._pending.clear()
            for w in waiters:
                w.msg = {"error": {"code": -32000, "message": "SSE 连接已断开"}}
                w.event.set()

    def _dispatch(self, event: str, data: str):
        if event == "endpoint":
            self.endpoint = urllib.parse.urljoin(self.url, data.strip())
            self._ready.set()
            return
        try:
            msg = json.loads(data)
        except Exception:
            return
        for m in (msg if isinstance(msg, list) else [msg]):
            if not isinstance(m, dict):
                continue
            if "method" in m:
                if "id" in m:
                    reply = {"jsonrpc": "2.0", "id": m["id"], "result": {}} if m.get("method") == "ping" else \
                        {"jsonrpc": "2.0", "id": m["id"],
                         "error": {"code": -32601, "message": "client does not support %s" % m.get("method")}}
                    threading.Thread(target=self._safe_post, args=(reply,), daemon=True).start()
                continue
            with self._plock:
                w = self._pending.pop(m.get("id"), None)
            if w is not None:
                w.msg = m
                w.event.set()

    def _post(self, obj: dict, timeout: float = 30.0):
        h = {"Content-Type": "application/json"}
        h.update(remote_headers(self.cfg))
        req = urllib.request.Request(self.endpoint, data=json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                                     headers=h, method="POST")
        try:
            urllib.request.urlopen(req, timeout=timeout).close()
        except urllib.error.HTTPError as e:
            raise _http_error(e)
        except Exception as e:
            raise McpError("发送失败: %s" % e)

    def _safe_post(self, obj: dict):
        try:
            self._post(obj)
        except Exception:
            pass

    def request(self, method: str, params: Optional[dict], timeout: float) -> dict:
        if not self.alive():
            raise McpError("SSE 连接已断开")
        mid = next(self._ids)
        w = _Waiter()
        with self._plock:
            self._pending[mid] = w
        msg = {"jsonrpc": "2.0", "id": mid, "method": method}
        if params is not None:
            msg["params"] = params
        try:
            self._post(msg, min(timeout, 30.0))
        except McpError:
            with self._plock:
                self._pending.pop(mid, None)
            raise
        if not w.event.wait(timeout):
            with self._plock:
                self._pending.pop(mid, None)
            raise McpError("%s 超时（%.0fs）" % (method, timeout))
        return _unwrap(w.msg)

    def notify(self, method: str, params: Optional[dict] = None):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        try:
            self._post(msg, 15.0)
        except McpError:
            pass

    def close(self):
        self._closed = True
        r, self._resp = self._resp, None
        if r is not None:
            try:
                import socket as _socket
                r.fp.raw._sock.shutdown(_socket.SHUT_RDWR)
            except Exception:
                pass
            try:
                r.close()
            except Exception:
                pass


def _transport_type(cfg: dict) -> str:
    """stdio / http（Streamable HTTP）/ sse（旧式）。type 没写时：地址以 /sse 结尾按 sse，否则先试 http。"""
    if not cfg.get("url"):
        return "stdio"
    t = str(cfg.get("type") or cfg.get("transport") or "").lower().replace("_", "-")
    if t == "sse":
        return "sse"
    if t in ("http", "streamable-http", "streamablehttp"):
        return "http"
    return "sse" if urllib.parse.urlsplit(str(cfg["url"])).path.rstrip("/").endswith("/sse") else "http"


# ─────────────────────────── 服务器 ───────────────────────────

class Server:
    def __init__(self, name: str, cfg: dict):
        self.name = name
        self.cfg = cfg
        self.transport = None
        self.tools: List[dict] = []
        self.status = "未连接"       # 未连接 / 已连接 / 失败 / 需要登录 / 需要配置
        self.last_error = ""
        self.auth_www = ""           # 需要登录时服务器给的 WWW-Authenticate（OAuth 发现用）
        self.server_info: dict = {}
        self.last_attempt = 0.0
        self.connecting = False
        self._lock = threading.RLock()

    @property
    def disabled(self) -> bool:
        return bool(self.cfg.get("disabled"))

    @property
    def kind(self) -> str:
        return _transport_type(self.cfg)

    @property
    def missing(self) -> List[str]:
        """插件里还没填的必填项（这时不连接）。"""
        return list(self.cfg.get("_missing") or [])

    def connected(self) -> bool:
        return self.status == "已连接" and self.transport is not None and self.transport.alive()

    def _open(self, kind: str, timeout: float):
        t = {"http": HttpTransport, "sse": SseTransport}.get(kind, StdioTransport)(self.name, self.cfg)
        self.transport = t
        t.start()
        init = t.request("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": CLIENT_INFO,
        }, timeout)
        if isinstance(t, HttpTransport):
            t.protocol = str(init.get("protocolVersion") or PROTOCOL_VERSION)
        return init

    def ensure(self, timeout: float = INIT_TIMEOUT, retry_after: float = 0.0) -> bool:
        self.connecting = True
        try:
            return self._ensure(timeout, retry_after)
        finally:
            self.connecting = False

    def _ensure(self, timeout: float, retry_after: float) -> bool:
        with self._lock:
            if self.connected():
                return True
            if self.missing:
                self.status = "需要配置"
                self.last_error = "还没填写：" + "、".join(self.missing)
                return False
            if retry_after and self.status in ("失败", "需要登录") and time.time() - self.last_attempt < retry_after:
                return False
            self.last_attempt = time.time()
            self.close()
            kind = self.kind
            try:
                try:
                    init = self._open(kind, timeout)
                except McpError as e:
                    # 没写 type 的远程地址：Streamable HTTP 不认（400/404/405）时按旧式 SSE 再试一次
                    explicit = self.cfg.get("type") or self.cfg.get("transport")
                    if kind != "http" or explicit or getattr(e, "status", 0) not in (400, 404, 405):
                        raise
                    self.close()
                    init = self._open("sse", timeout)
                self.server_info = init.get("serverInfo") or {}
                self.transport.notify("notifications/initialized")
                self.tools = self._list_tools()
                self.status = "已连接"
                self.last_error = ""
                self.auth_www = ""
                return True
            except McpAuthRequired as e:
                self.status = "需要登录"
                self.auth_www = e.www
                self.last_error = str(e)
                self.tools = []
                self.close(keep_status=True)
                return False
            except Exception as e:
                tail = ""
                try:
                    tail = self.transport.stderr_tail() if self.transport else ""
                except Exception:
                    pass
                self.last_error = str(e) + (("\nstderr: " + tail[-600:]) if tail else "")
                self.status = "失败"
                self.tools = []
                print("[mcp] %s 连接失败: %s" % (self.name, self.last_error))
                self.close(keep_status=True)
                return False

    def _list_tools(self) -> List[dict]:
        out: List[dict] = []
        cursor = None
        for _ in range(50):
            params = {"cursor": cursor} if cursor else {}
            res = self.transport.request("tools/list", params, LIST_TIMEOUT)
            out.extend(t for t in (res.get("tools") or []) if isinstance(t, dict) and t.get("name"))
            cursor = res.get("nextCursor")
            if not cursor:
                break
        return out

    def call(self, tool: str, args: dict, timeout: float = CALL_TIMEOUT) -> dict:
        if not self.ensure():
            raise McpError("服务器 %s 不可用: %s" % (self.name, self.last_error))
        return self.transport.request("tools/call", {"name": tool, "arguments": args or {}}, timeout)

    def close(self, keep_status: bool = False):
        t = self.transport
        self.transport = None
        if t is not None:
            try:
                t.close()
            except Exception:
                pass
        if not keep_status and self.status == "已连接":
            self.status = "未连接"


# ─────────────────────────── 注册表 ───────────────────────────

_servers: Dict[str, Server] = {}
_name_map: Dict[str, Tuple[str, str]] = {}   # 工具名 → (server, mcp tool name)
_read_only: set = set()                       # 服务器在 annotations 里声明 readOnlyHint 的工具名（可并行执行）
_cache = {"time": 0.0, "sig": None, "schemas": [], "config_error": ""}


def _config_sig(p: Path):
    try:
        st = p.stat()
        return (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(p), None, None)


def _sync_servers(cfgs: Dict[str, dict]) -> None:
    """按配置增删服务器；配置变化的服务器关闭重连。"""
    for name in list(_servers):
        if name not in cfgs or _servers[name].cfg != cfgs[name]:
            _servers.pop(name).close()
    for name, cfg in cfgs.items():
        if name not in _servers:
            _servers[name] = Server(name, cfg)


def _connect_all(budget: float = CONNECT_BUDGET) -> None:
    todo = [s for s in _servers.values() if not s.disabled and not s.connected()]
    if not todo:
        return
    pool = ThreadPoolExecutor(max_workers=min(8, len(todo)), thread_name_prefix="mcp-connect")
    futs = [pool.submit(s.ensure, INIT_TIMEOUT, CACHE_TTL) for s in todo]
    _fwait(futs, timeout=budget)
    pool.shutdown(wait=False)


def server_of(name: str) -> Optional[str]:
    """mcp__* 工具属于哪个服务器（未知返回 None）。"""
    with _lock:
        v = _name_map.get(name)
    return v[0] if v else None


def is_read_only(name: str) -> bool:
    """服务器声明了 readOnlyHint=true：可以和同轮其它只读调用一起执行（同一服务器内仍排队）。"""
    with _lock:
        return name in _read_only


def _build_schemas() -> List[dict]:
    _name_map.clear()
    _read_only.clear()
    taken: set = set()
    out = []
    for s in _servers.values():
        if s.disabled or not s.connected():
            continue
        for t in s.tools:
            full = make_tool_name(s.name, t["name"], taken)
            taken.add(full)
            _name_map[full] = (s.name, t["name"])
            ann = t.get("annotations")
            if isinstance(ann, dict) and ann.get("readOnlyHint") is True:
                _read_only.add(full)
            desc = str(t.get("description") or t.get("title") or t["name"]).strip()
            if len(desc) > 1500:
                desc = desc[:1500] + "…"
            params = t.get("inputSchema")
            if not isinstance(params, dict) or params.get("type") != "object":
                params = {"type": "object", "properties": {}}
            params = dict(params)
            params.setdefault("properties", {})
            out.append({"type": "function", "function": {
                "name": full,
                "description": "[MCP:%s] %s" % (s.name, desc),
                "parameters": params,
            }})
    CONFIRM.clear()
    CONFIRM.update(_name_map)
    return out


def mcp_schemas(force: bool = False) -> List[dict]:
    """加载配置、连接启用的服务器，返回 mcp__* 工具 schema（带短缓存）。"""
    with _lock:
        from houdini_agent import plugins
        p = config_path()
        sig = (_config_sig(p), plugins.generation())
        now = time.time()
        if (not force and sig == _cache["sig"] and now - _cache["time"] < CACHE_TTL
                and all(s.connected() for s in _servers.values() if not s.disabled
                        and s.status == "已连接")):
            return list(_cache["schemas"])
        _sync_config()                                # 启用的插件带的服务器 + 用户配置（同名时用户配置优先）
        if _servers:
            _connect_all()
        schemas = _build_schemas()
        _cache.update(time=now, sig=sig, schemas=schemas)
        return list(schemas)


def deferred_candidates() -> List[str]:
    """供 tool_search 模块延迟加载用：当前全部 MCP 工具名。"""
    return list(_name_map.keys())


def shutdown() -> None:
    with _lock:
        for s in list(_servers.values()):
            s.close()
        _servers.clear()
        _name_map.clear()
        _cache.update(time=0.0, sig=None, schemas=[])


atexit.register(shutdown)


# ─────────────────────────── 结果转换 ───────────────────────────

def convert_result(res: dict) -> dict:
    texts: List[str] = []
    image = None
    n_img = 0
    for b in (res.get("content") or []):
        if not isinstance(b, dict):
            continue
        typ = b.get("type")
        if typ == "text":
            texts.append(str(b.get("text") or ""))
        elif typ == "image":
            n_img += 1
            if image is None and b.get("data"):
                image = (str(b["data"]), str(b.get("mimeType") or "image/png"))
        elif typ == "audio":
            texts.append("[音频内容 %s，已省略]" % (b.get("mimeType") or ""))
        elif typ == "resource":
            r = b.get("resource") or {}
            if r.get("text") is not None:
                texts.append("[资源 %s]\n%s" % (r.get("uri", ""), r.get("text")))
            else:
                texts.append("[二进制资源 %s %s]" % (r.get("uri", ""), r.get("mimeType", "")))
        elif typ == "resource_link":
            texts.append("[资源链接] %s %s" % (b.get("name") or "", b.get("uri") or ""))
    if not any(t.strip() for t in texts) and res.get("structuredContent") is not None:
        texts.append(json.dumps(res["structuredContent"], ensure_ascii=False, indent=1))
    if n_img > 1:
        texts.append("[共 %d 张图片，仅回传第 1 张]" % n_img)
    text = "\n".join(t for t in texts if t is not None).strip()
    if len(text) > 30000:
        text = text[:30000] + "\n…（已截断 %d 字符）" % (len(text) - 30000)
    if res.get("isError"):
        return {"success": False, "error": text or "MCP 工具返回错误"}
    out = {"success": True, "result": text or ("（返回了图片）" if image else "（无输出）")}
    if image:
        out["_viewport_image"] = image[0]
        out["_image_media_type"] = image[1]
    return out


# ─────────────────────────── 工具层 ───────────────────────────

STATUS_CODE = {"已连接": "connected", "需要登录": "needs_auth", "需要配置": "needs_setup", "失败": "failed",
               "未连接": "pending", "已禁用": "disabled"}


# ─────────────────────────── 会话级开关 ───────────────────────────
# 装好（全局）≠ 在这段对话里启用。每段对话自己记一份停用的服务器名（session.connectors_off），
# 随对话保存（agent_session.context_state）；停用的服务器的工具不进这段对话的工具列表，调用也会被拒。

def session_off(session) -> set:
    return set(getattr(session, "connectors_off", None) or ())


def apply_session(session) -> None:
    """按全局已连接的服务器 + 本会话开关，重建会话里的 MCP 工具（全部是延迟工具，tool_search 加载）。"""
    if session is None:
        return
    from houdini_agent.core.app_tools import tool_search as _ts
    _ts.apply(session)
    off = session_off(session)
    with _lock:
        schemas = list(_cache["schemas"])
        owner = dict(_name_map)
    live = {(t.get("function") or {}).get("name") for t in schemas}

    def keep(n: str) -> bool:
        if not n.startswith("mcp__"):
            return True
        return n in live and owner.get(n, ("",))[0] not in off

    nm = lambda t: (t.get("function") or {}).get("name", "")
    tools = [t for t in (session.tools or []) if nm(t) != "tool_search" and keep(nm(t))]
    deferred = {n: t for n, t in (getattr(session, "deferred_tools", None) or {}).items() if keep(n)}
    have = {nm(t) for t in tools}
    for t in schemas:
        n = nm(t)
        if keep(n) and n not in have:
            deferred.setdefault(n, t)
    session.deferred_tools = deferred
    session.tools = tools + ([_ts.build_schema(deferred)] if deferred else [])


def refresh_session(session) -> None:
    """同步重读配置、连上新装 / 新启用的服务器，再重建会话的 MCP 延迟工具。
    在工具线程里用：刚装好的插件不必等后台连接，当前对话马上能 tool_search 到。"""
    mcp_schemas()
    apply_session(session)


def set_session_enabled(session, name: str, on: bool) -> None:
    off = session_off(session)
    (off.discard if on else off.add)(name)
    session.connectors_off = off
    apply_session(session)


# ─────────────────────────── 状态 ───────────────────────────

def _sync_config() -> None:
    """读配置、增删服务器，不连接。"""
    with _lock:
        from houdini_agent import plugins
        cfgs, err = load_config(config_path())
        cfgs = {**plugins.mcp_servers(), **cfgs}
        _cache["config_error"] = err
        _sync_servers(cfgs)


def _row(s: Server, off: set) -> dict:
    st = _state(s)
    code = "pending" if s.connecting else STATUS_CODE.get(st["status"], "pending")
    row = {"name": s.name, "kind": "plugin" if s.cfg.get("plugin") else "user_config",
           "plugin": s.cfg.get("plugin") or "", "transport": s.kind, "status": code,
           "tool_count": len(st["tools"]), "enabled_in_session": s.name not in off}
    if st["server"]:
        row["server"] = st["server"]
    if code == "failed":
        row["error"] = st["error"][:300]
    if code == "needs_setup":
        row["missing"] = st["missing"]
    if st["account"]:
        row["account"] = st["account"]
    return row


def account_only_rows() -> List[dict]:
    """社区账号里有授权 / key、但本机没装对应插件的连接器。"""
    from houdini_agent.community import vault_sync
    lst = vault_sync.listing()
    if not lst:
        return []
    from houdini_agent.core import mcp_oauth
    with _lock:
        servers = list(_servers.values())
    urls = {mcp_oauth.canonical(str(s.cfg["url"])) for s in servers if s.cfg.get("url")}
    pids = {s.cfg.get("plugin") for s in servers if s.cfg.get("plugin")}
    rows = [{"url": u, "account": "authorized", "installed_here": False} for u in sorted(lst["oauth"] - urls)]
    rows += [{"plugin": p, "account": "authorized", "keys": k, "installed_here": False}
             for p, k in sorted(lst["inputs"].items()) if p not in pids]
    return rows


def connector_rows(session=None, wait: float = 0.0) -> List[dict]:
    """全部连接器的状态。wait>0 时先在后台连一遍还没试过的服务器，最多等 wait 秒（剩下的报 pending）。"""
    _sync_config()
    if wait > 0:
        t = threading.Thread(target=mcp_schemas, name="mcp-status", daemon=True)
        t.start()
        t.join(wait)
    off = session_off(session)
    with _lock:
        servers = list(_servers.values())
    return [_row(s, off) for s in servers]


# ─────────────────────────── Agent 工具 ───────────────────────────

_STATUS_SCHEMA = {"type": "function", "function": {
    "name": "connectors_status",
    "description": "列出本会话能用的全部连接器（MCP 服务器）和实时状态：name、kind（plugin=插件带的 / user_config=用户配置文件）、"
                   "transport、status（connected / needs_auth / needs_setup / failed / pending / disabled）、tool_count、"
                   "enabled_in_session。用户问“X 连上了吗 / 能不能用 X / 为什么没有 X 的工具”时先调用它，按结果回答，不要凭记忆。",
    "parameters": {"type": "object", "properties": {}, "required": []}}}

_ENABLE_SCHEMA = {"type": "function", "function": {
    "name": "set_connector_enabled",
    "description": "在当前会话里启用或停用一个已安装的连接器（不影响安装，也不影响别的会话）。启用后它的工具进入延迟列表，"
                   "用 tool_search 加载再调用。只能开关 connectors_status 里列出的连接器；安装新连接器要用户在卡片里确认。",
    "parameters": {"type": "object", "properties": {
        "name": {"type": "string", "description": "connectors_status 返回的 name"},
        "enabled": {"type": "boolean"},
    }, "required": ["name", "enabled"]}}}

_RECONNECT_SCHEMA = {"type": "function", "function": {
    "name": "reconnect_connector",
    "description": "重连一个 failed 或 pending 的连接器（重新读配置、重启进程或重新握手），返回新状态和工具数。"
                   "needs_auth / needs_setup 重连没用，要用户登录或填 key。",
    "parameters": {"type": "object", "properties": {
        "name": {"type": "string", "description": "connectors_status 返回的 name"},
    }, "required": ["name"]}}}

_GUIDE = ("account=authorized：社区账号里已有授权或 key（换电脑也在）；account=none：账号里没有。"
          "needs_auth 且 account=authorized：账号已授权但这台电脑还没连上，先 reconnect_connector。"
          "needs_auth：只能由用户登录——请用户打开「插件」页里这个连接器所在的插件，点“登录”（agent 不能代为授权）。"
          "needs_setup：请用户在同一处的“配置”里填 key。disabled：插件或配置里停用了，请用户在「插件」页启用。"
          "enabled_in_session=false：本会话停用了，可以用 set_connector_enabled 打开。"
          "连接器的工具是延迟工具：用 tool_search(query=\"select:mcp__<name>__<tool>\") 或关键词加载后调用，每次调用都要用户确认。"
          "没有合适的连接器时用 search_plugins 找，再用 suggest_plugins 给用户一张安装卡片。")


def TOOLS() -> List[dict]:
    """连接器管理工具。外部服务器的 mcp__* 工具由 load_external_async() 在后台连上后注入，不卡会话创建。"""
    return [_STATUS_SCHEMA, _ENABLE_SCHEMA, _RECONNECT_SCHEMA]


def load_external_async(on_ready) -> None:
    """后台连接全部已启用服务器，完成后 on_ready(schemas)。"""
    def _go():
        try:
            schemas = mcp_schemas()
        except Exception as e:
            print("[mcp] 加载外部工具失败: %s" % e)
            schemas = []
        try:
            on_ready(schemas)
        except Exception as e:
            print("[mcp] 注入外部工具失败: %s" % e)
    threading.Thread(target=_go, name="mcp-connect", daemon=True).start()


READONLY = {"connectors_status", "set_connector_enabled", "reconnect_connector"}
CONFIRM: set = set()        # 运行时填入全部 mcp__* 工具名
DEFERRED: set = set()


def reconnect() -> list:
    """重新读取配置并重连全部服务器（开发者菜单“重新加载配置”）。"""
    with _lock:
        for s in _servers.values():
            s.close()
            s.status = "未连接"
            s.last_attempt = 0.0
    return mcp_schemas(force=True)


def reconnect_one(name: str) -> Optional[Server]:
    _sync_config()
    s = _servers.get(name)
    if s is None:
        return None
    with s._lock:
        s.close()
        s.status, s.last_attempt = "未连接", 0.0
    s.ensure()
    with _lock:
        _cache.update(schemas=_build_schemas(), time=time.time())
    return s


def _state(s: Server) -> dict:
    from houdini_agent.core import mcp_oauth
    remote = bool(s.cfg.get("url"))
    return {
        "name": s.name, "plugin": s.cfg.get("plugin") or "", "kind": s.kind,
        "status": "已禁用" if s.disabled else s.status,
        "error": "" if s.connected() else s.last_error[:800],
        "tools": [t["name"] for t in s.tools] if s.connected() else [],
        "server": (s.server_info or {}).get("name", ""),
        "missing": s.missing,
        "oauth": remote and _uses_oauth(s.cfg),
        "signed_in": remote and _uses_oauth(s.cfg) and mcp_oauth.signed_in(str(s.cfg["url"])),
        "account": _account_state(s),
    }


def _account_state(s: "Server") -> str:
    """社区账号里有没有这个连接器的凭据："authorized" / "none" / ""（没登录社区账号，只存本机）。
    只看要用户授权或填 key 的连接器。"""
    from houdini_agent.community import vault_sync
    if s.cfg.get("url") and _uses_oauth(s.cfg):
        return vault_sync.account_state(url=str(s.cfg["url"]))
    pid = s.cfg.get("plugin") or ""
    if pid:
        from houdini_agent import plugins
        p = plugins.get(pid)
        if p is not None and p.inputs:
            return vault_sync.account_state(plugin=pid)
    return ""


def server_states(plugin: str = "", connect: bool = False) -> List[dict]:
    """服务器状态（插件详情页用）。connect=True 时先强制重连这些服务器（“测试连接”）。"""
    with _lock:
        mcp_schemas()
        targets = [s for s in _servers.values() if not plugin or s.cfg.get("plugin") == plugin]
    if connect:
        for s in targets:
            with s._lock:
                s.close()
                s.status, s.last_attempt = "未连接", 0.0
        pool = ThreadPoolExecutor(max_workers=max(1, min(8, len(targets))), thread_name_prefix="mcp-test")
        _fwait([pool.submit(s.ensure, INIT_TIMEOUT) for s in targets if not s.disabled], timeout=CONNECT_BUDGET + 20)
        pool.shutdown(wait=False)
        with _lock:
            _cache.update(schemas=_build_schemas(), time=time.time())
    return [_state(s) for s in targets]


def login(name: str, open_url=None) -> dict:
    """浏览器 OAuth 登录一个远程服务器，成功后立即重连。阻塞（最多 5 分钟），在后台线程里调。"""
    from houdini_agent.core import mcp_oauth
    with _lock:
        mcp_schemas()
        s = _servers.get(name)
    if s is None or not s.cfg.get("url"):
        raise McpError("没有这个远程 MCP 服务器: %s" % name)
    oauth_cfg = s.cfg.get("oauth") if isinstance(s.cfg.get("oauth"), dict) else {}
    kw = {"open_url": open_url} if open_url else {}
    try:
        mcp_oauth.login(str(s.cfg["url"]), s.auth_www, oauth_cfg, **kw)
    except mcp_oauth.OAuthError as e:
        raise McpError(str(e))
    with s._lock:
        s.close()
        s.status, s.last_attempt = "未连接", 0.0
    s.ensure()
    with _lock:
        _cache.update(schemas=_build_schemas(), time=time.time())
    return _state(s)


def logout(name: str) -> None:
    from houdini_agent.core import mcp_oauth
    s = _servers.get(name)
    if s is None or not s.cfg.get("url"):
        return
    mcp_oauth.logout(str(s.cfg["url"]))
    with s._lock:
        s.close()
        s.status, s.last_attempt, s.tools = "需要登录", time.time(), []
    with _lock:
        _cache.update(schemas=_build_schemas(), time=time.time())


def _tool_list(name: str, limit: int = 40) -> List[str]:
    with _lock:
        names = [n for n, (srv, _) in _name_map.items() if srv == name]
    return names[:limit] + (["…（共 %d 个）" % len(names)] if len(names) > limit else [])


def _status_tool(ctx) -> dict:
    sess = getattr(ctx, "app_session", None)
    from houdini_agent.community import vault_sync
    if vault_sync.active() and vault_sync.listing_snapshot() is None:
        vault_sync.refresh_listing()
    rows = connector_rows(sess, wait=12.0)
    apply_session(sess)          # 刚连上的服务器的工具立刻进这段对话
    lines = [json.dumps(r, ensure_ascii=False) for r in rows]
    if not rows:
        lines.append("没有安装任何连接器。用 search_plugins 找合适的，再用 suggest_plugins 推荐给用户安装。")
    from houdini_agent.community import vault_sync
    if not vault_sync.active():
        lines.append("社区账号未登录：授权和 key 只存在这台电脑；登录后会同步到账号，换电脑自动带上。")
    else:
        extra = account_only_rows()
        for r in extra:
            lines.append(json.dumps(r, ensure_ascii=False))
        if extra:
            lines.append("installed_here=false：账号里已授权 / 存了 key，但这台电脑没装对应插件——装上就能直接用，不用重新登录或填 key。")
    if _cache.get("config_error"):
        lines.append("用户配置文件 %s 有错：%s" % (config_path(), _cache["config_error"]))
    lines.append(_GUIDE)
    return {"success": True, "result": "\n".join(lines)}


def _enable_tool(ctx, kw: dict) -> dict:
    sess = getattr(ctx, "app_session", None)
    name = str(kw.get("name") or "")
    on = bool(kw.get("enabled"))
    _sync_config()
    s = _servers.get(name)
    if s is None:
        return {"success": False, "error": "没有叫 %s 的连接器。先调用 connectors_status 看名字；没装的要用户安装。" % name}
    if sess is None:
        return {"success": False, "error": "当前没有会话"}
    set_session_enabled(sess, name, on)
    _notify(ctx)
    if not on:
        return {"success": True, "result": "已在本会话停用 %s，它的工具不再出现在这段对话里。" % name}
    if not s.disabled and not s.connected():
        s.ensure()
        with _lock:
            _cache.update(schemas=_build_schemas(), time=time.time())
        apply_session(sess)
    row = _row(s, session_off(sess))
    msg = "已在本会话启用 %s：%s" % (name, json.dumps(row, ensure_ascii=False))
    if row["status"] == "connected":
        msg += "\n工具（延迟加载，先 tool_search 再调用）：" + ", ".join(_tool_list(name))
    else:
        msg += "\n" + _GUIDE
    return {"success": True, "result": msg}


def _reconnect_tool(ctx, kw: dict) -> dict:
    name = str(kw.get("name") or "")
    s = reconnect_one(name)
    if s is None:
        return {"success": False, "error": "没有叫 %s 的连接器" % name}
    sess = getattr(ctx, "app_session", None)
    apply_session(sess)
    _notify(ctx)
    row = _row(s, session_off(sess))
    msg = json.dumps(row, ensure_ascii=False)
    if row["status"] == "connected":
        msg += "\n工具：" + ", ".join(_tool_list(name))
    elif s.last_error:
        msg += "\n错误：" + s.last_error[:800]
    return {"success": True, "result": msg}


def _notify(ctx) -> None:
    fn = getattr(ctx, "app_connectors_changed", None)
    if fn:
        try:
            fn()
        except Exception:
            pass


def handle(ctx, name: str, kw: dict):
    if name == "connectors_status":
        return _status_tool(ctx)
    if name == "set_connector_enabled":
        return _enable_tool(ctx, kw or {})
    if name == "reconnect_connector":
        return _reconnect_tool(ctx, kw or {})
    if not name.startswith("mcp__"):
        return None
    target = _name_map.get(name)
    if target is None:
        mcp_schemas(force=True)
        target = _name_map.get(name)
    if target is None:
        return {"success": False, "error": "未知的 MCP 工具 %s（服务器未连接或工具已不存在，用 connectors_status 查看）" % name}
    if target[0] in session_off(getattr(ctx, "app_session", None)):
        return {"success": False, "error": "连接器 %s 在本会话已停用，用 set_connector_enabled 启用后再调用" % target[0]}
    server = _servers.get(target[0])
    if server is None:
        return {"success": False, "error": "MCP 服务器 %s 已从配置中移除" % target[0]}
    args = {k: v for k, v in (kw or {}).items()}
    try:
        res = server.call(target[1], args)
    except McpError as e:
        return {"success": False, "error": "[MCP:%s] %s" % (server.name, e)}
    except Exception as e:
        return {"success": False, "error": "[MCP:%s] 调用异常: %s" % (server.name, e)}
    return convert_result(res)
