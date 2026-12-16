# -*- coding: utf-8 -*-
"""远程 MCP 服务器的 OAuth 2.1 登录（MCP 授权规范 2025-06-18）。

流程：
1. 服务器回 401 → 从 WWW-Authenticate 的 resource_metadata（或 /.well-known/oauth-protected-resource）
   找到授权服务器，再读它的元数据（oauth-authorization-server / openid-configuration）。
   都没有时按 2025-03-26 版的约定，把 MCP 地址的源站当授权服务器，端点用 /authorize /token /register。
2. 选客户端身份：配置里写了 client_id 就用它；否则做动态客户端注册（RFC 7591），回调地址是本机回环
   http://127.0.0.1:<端口>/callback。授权服务器不支持动态注册但声明支持 Client ID Metadata Document（CIMD），
   或配置里写了 oauth.client = "cimd"（插件目录给实测只有 CIMD 能用的服务器写上）时，client_id 就是官网上的
   公开描述文件地址 CLIENT_METADATA_URL，回调用描述文件里登记的几个固定端口。
   只接受 https 回调地址的服务器（配置 oauth.redirect = "https"）：回调地址是官网上的静态中转页
   RELAY_REDIRECT（website/oauth/callback/index.html），它按 state 开头的端口号把 code 原样转到本机回环端口；
   code 要配合只留在本机的 PKCE verifier 才能换 token。
3. 浏览器打开授权页（PKCE S256 + state + resource），本机小服务器收回调里的 code，换 token。
4. token 用 secret_store（Windows DPAPI）加密保存；快过期时用 refresh_token 自动续。
5. 登录了社区账号时授权跟着账号走（community/vault_sync.py）：拿到 token 后整条记录交给账号，
   本机只留 client 注册信息和短期 access token，过期向账号要新的；换电脑登录账号即可用。

一个 MCP 地址一条记录（键是规范化后的地址）。
"""

from __future__ import annotations

import base64
import hashlib
import html
import http.server
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from typing import Callable, Dict, List, Optional

from houdini_agent.utils import secret_store

NS = "mcp_oauth"
LOGIN_TIMEOUT = 300.0
HTTP_TIMEOUT = 15.0
CLIENT_NAME = "Houdini Agent"
# CIMD：client_id 是这个公开文件的地址，文件内容见 website/oauth/client.json（由 client_metadata() 生成，测试保证一致）
CLIENT_METADATA_URL = "https://houdini-agent.com/oauth/client.json"
CIMD_PORTS = (47619, 47620, 47621)
RELAY_REDIRECT = "https://houdini-agent.com/oauth/callback/"


def client_metadata() -> dict:
    """官网上 CIMD 描述文件的内容。"""
    return {
        "client_id": CLIENT_METADATA_URL,
        "client_name": CLIENT_NAME,
        "client_uri": "https://houdini-agent.com",
        "logo_uri": "https://houdini-agent.com/assets/logo-512.png",
        "redirect_uris": ["http://127.0.0.1:%d/callback" % p for p in CIMD_PORTS] + [RELAY_REDIRECT],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }

_lock = threading.RLock()
_active: Dict[str, "_Callback"] = {}     # 正在进行的登录（同一地址再点一次就取消旧的）


class OAuthError(Exception):
    pass


def canonical(url: str) -> str:
    """规范化资源地址：小写 scheme/host，去掉片段和末尾斜杠（RFC 8707 resource 参数也用它）。"""
    u = urllib.parse.urlsplit(str(url).strip())
    path = u.path.rstrip("/")
    return urllib.parse.urlunsplit((u.scheme.lower(), u.netloc.lower(), path, u.query, ""))


def _origin(url: str) -> str:
    u = urllib.parse.urlsplit(url)
    return "%s://%s" % (u.scheme, u.netloc)


def user_agent() -> str:
    """远程 MCP / OAuth 请求的 User-Agent：urllib 默认的 Python-urllib 会被 Cloudflare 等当成机器人直接拒（1010）。"""
    try:
        from houdini_agent.meshy.telemetry import app_version
        v = app_version() or "dev"
    except Exception:
        v = "dev"
    return "HoudiniAgent/%s (MCP client)" % v


def _get_json(url: str) -> Optional[dict]:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": user_agent(),
                                               "MCP-Protocol-Version": "2025-06-18"})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
            d = json.loads(r.read().decode("utf-8", "replace") or "null")
            return d if isinstance(d, dict) else None
    except Exception:
        return None


def _post_form(url: str, data: dict, auth: Optional[tuple] = None) -> dict:
    headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    if auth:
        cred = "%s:%s" % (urllib.parse.quote(auth[0], safe=""), urllib.parse.quote(auth[1], safe=""))
        headers["Authorization"] = "Basic " + base64.b64encode(cred.encode()).decode()
    body = urllib.parse.urlencode({k: v for k, v in data.items() if v not in (None, "")}).encode()
    headers["User-Agent"] = user_agent()
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise OAuthError("令牌端点返回 HTTP %s: %s" % (e.code, e.read().decode("utf-8", "replace")[:400]))
    except Exception as e:
        raise OAuthError("令牌端点连接失败: %s" % e)
    try:
        d = json.loads(raw)
    except Exception:
        d = dict(urllib.parse.parse_qsl(raw))     # 少数老服务器回 form 编码（GitHub）
    if not isinstance(d, dict) or d.get("error"):
        raise OAuthError("令牌请求失败: %s" % (d.get("error_description") or d.get("error") if isinstance(d, dict) else raw[:200]))
    return d


# ─────────────────────────── 发现 ───────────────────────────

def parse_www_authenticate(h: str) -> Dict[str, str]:
    """Bearer realm="x", resource_metadata="https://...", scope="a b" → dict。"""
    out = {}
    for k, v in re.findall(r'([A-Za-z_]+)\s*=\s*"([^"]*)"', h or ""):
        out[k.lower()] = v
    for k, v in re.findall(r'([A-Za-z_]+)\s*=\s*([^",\s]+)', h or ""):
        out.setdefault(k.lower(), v)
    return out


def _wellknown(base: str, name: str) -> List[str]:
    """RFC 8414 / 9728 的路径插入式地址，再加根路径兜底。"""
    u = urllib.parse.urlsplit(base)
    root = "%s://%s/.well-known/%s" % (u.scheme, u.netloc, name)
    path = u.path.rstrip("/")
    return [root + path, root] if path else [root]


def discover(url: str, www_authenticate: str = "") -> dict:
    """返回 {issuer, authorization_endpoint, token_endpoint, registration_endpoint, scopes, resource}。"""
    hint = parse_www_authenticate(www_authenticate)
    prm = None
    if hint.get("resource_metadata"):
        prm = _get_json(hint["resource_metadata"])
    if prm is None:
        for u in _wellknown(url, "oauth-protected-resource"):
            prm = _get_json(u)
            if prm:
                break
    servers = (prm or {}).get("authorization_servers") or []
    issuer = str(servers[0]) if servers else _origin(url)
    meta = None
    cands = _wellknown(issuer, "oauth-authorization-server") + _wellknown(issuer, "openid-configuration")
    if urllib.parse.urlsplit(issuer).path.strip("/"):
        cands.append(issuer.rstrip("/") + "/.well-known/openid-configuration")
    for u in cands:
        meta = _get_json(u)
        if meta and meta.get("authorization_endpoint") and meta.get("token_endpoint"):
            break
        meta = None
    if meta is None:
        if servers:
            raise OAuthError("读不到授权服务器 %s 的元数据" % issuer)
        o = _origin(url)
        meta = {"authorization_endpoint": o + "/authorize", "token_endpoint": o + "/token",
                "registration_endpoint": o + "/register"}
    scopes = hint.get("scope") or " ".join((prm or {}).get("scopes_supported") or [])
    return {
        "issuer": issuer,
        "authorization_endpoint": meta["authorization_endpoint"],
        "token_endpoint": meta["token_endpoint"],
        "registration_endpoint": meta.get("registration_endpoint") or "",
        "token_auth_methods": meta.get("token_endpoint_auth_methods_supported") or [],
        "cimd": meta.get("client_id_metadata_document_supported") is True,
        "scopes": scopes,
        "resource": str((prm or {}).get("resource") or canonical(url)),
    }


# ─────────────────────────── 回调服务器 ───────────────────────────

class _Callback:
    def __init__(self, port: int = 0):
        self.result: Dict[str, str] = {}
        self.done = threading.Event()
        cb = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                u = urllib.parse.urlsplit(self.path)
                if u.path != "/callback":
                    self.send_response(404)
                    self.end_headers()
                    return
                cb.result = dict(urllib.parse.parse_qsl(u.query))
                ok = "code" in cb.result
                page = ("<h3>%s</h3><p>%s</p>" % (
                    "登录成功 / Signed in" if ok else "登录失败 / Sign-in failed",
                    "可以关闭这个页面，回到 Houdini Agent。<br>You can close this tab and return to Houdini Agent."
                    if ok else html.escape(cb.result.get("error_description") or cb.result.get("error") or "")))
                body = ("<!doctype html><meta charset=utf-8><title>Houdini Agent</title>"
                        "<body style='font-family:sans-serif;padding:40px'>%s</body>" % page).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                cb.done.set()

            def log_message(self, *a):
                pass

        self.httpd = http.server.HTTPServer(("127.0.0.1", port), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="mcp-oauth-cb").start()

    @property
    def redirect_uri(self) -> str:
        return "http://127.0.0.1:%d/callback" % self.port

    def cancel(self):
        self.result = {"error": "cancelled"}
        self.done.set()

    def close(self):
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:
            pass


def _bind(port: int) -> _Callback:
    try:
        return _Callback(port)
    except OSError:
        return _Callback(0)


def _bind_cimd() -> _Callback:
    """CIMD 的回调只能用描述文件里登记的端口。"""
    for p in CIMD_PORTS:
        try:
            return _Callback(p)
        except OSError:
            continue
    raise OAuthError("登录回调端口 %s 都被占用了，关掉占用它们的程序后再试" % "、".join(map(str, CIMD_PORTS)))


# ─────────────────────────── 存储 ───────────────────────────

def record(url: str) -> dict:
    return dict(secret_store.get(NS, canonical(url)) or {})


def _save(url: str, rec: dict) -> None:
    secret_store.put(NS, canonical(url), rec)


def _vault():
    from houdini_agent.community import vault_sync
    return vault_sync


def logout(url: str, local_only: bool = False) -> None:
    """删掉 token（保留注册好的 client，下次登录不用重新注册）。local_only=False 时账号里的授权一起删。"""
    rec = record(url)
    if not local_only:
        _vault().drop_oauth(url)
    if not rec:
        return
    for k in ("access_token", "refresh_token", "expires_at", "scope"):
        rec.pop(k, None)
    _save(url, rec)


def forget(url: str) -> None:
    secret_store.drop(NS, canonical(url))


def drop_refresh_token(url: str) -> None:
    """授权已交给账号：本机不再留 refresh token。"""
    rec = record(url)
    if rec.pop("refresh_token", None) is not None:
        _save(url, rec)


def signed_in(url: str) -> bool:
    """本机有 token，或社区账号里有这个连接器的授权（本机第一次用时会向账号要 token）。"""
    rec = record(url)
    return bool(rec.get("access_token") or rec.get("refresh_token")) or _vault().account_state(url) == "authorized"


def _store_tokens(url: str, rec: dict, tok: dict) -> dict:
    if not tok.get("access_token"):
        raise OAuthError("令牌响应里没有 access_token")
    rec["access_token"] = tok["access_token"]
    if tok.get("refresh_token"):
        rec["refresh_token"] = tok["refresh_token"]
    try:
        rec["expires_at"] = time.time() + float(tok["expires_in"]) if tok.get("expires_in") else 0
    except (TypeError, ValueError):
        rec["expires_at"] = 0
    if tok.get("scope"):
        rec["scope"] = tok["scope"]
    if rec.get("refresh_token") and _vault().push_oauth(url, rec):
        rec.pop("refresh_token", None)
    _save(url, rec)
    return rec


def _from_account(url: str, force: bool = False) -> str:
    """向社区账号要 access token，存进本机缓存；拿不到返回空串。"""
    t = _vault().fetch_token(url, force=force)
    if not t or not t.get("access_token"):
        return ""
    rec = record(url)
    rec["access_token"] = str(t["access_token"])
    rec["expires_at"] = float(t.get("expires_at") or 0)
    _save(url, rec)
    return rec["access_token"]


def _client_auth(rec: dict, data: dict) -> Optional[tuple]:
    """按注册时定下的方式带上 client 凭据。"""
    if rec.get("client_secret") and rec.get("auth_method") == "client_secret_basic":
        return (rec["client_id"], rec["client_secret"])
    if rec.get("client_secret"):
        data["client_secret"] = rec["client_secret"]
    return None


def refresh(url: str) -> bool:
    """当前 token 被拒了：本机有 refresh token 就自己续，否则向账号要一个强制刷新过的。"""
    with _lock:
        rec = record(url)
        if not rec.get("refresh_token"):
            if _vault().active() and _from_account(url, force=True):
                return True
            if rec.get("access_token"):
                logout(url, local_only=True)
            return False
        if not rec.get("token_endpoint"):
            return False
        data = {"grant_type": "refresh_token", "refresh_token": rec["refresh_token"],
                "client_id": rec.get("client_id"), "resource": rec.get("resource")}
        try:
            tok = _post_form(rec["token_endpoint"], data, _client_auth(rec, data))
            _store_tokens(url, rec, tok)
            return True
        except OAuthError as e:
            print("[mcp-oauth] 续期失败 %s: %s" % (canonical(url), e))
            logout(url, local_only=True)
            return False


def access_token(url: str) -> str:
    """当前可用的 access token；快过期先续（本机续或向账号要），拿不到返回空串。"""
    rec = record(url)
    exp = float(rec.get("expires_at") or 0)
    if rec.get("access_token") and not (exp and exp - time.time() < 60):
        return str(rec["access_token"])
    if rec.get("refresh_token"):
        return str(record(url).get("access_token") or "") if refresh(url) else ""
    return _from_account(url) if _vault().active() else ""


# ─────────────────────────── 登录 ───────────────────────────

def _register(meta: dict, redirect_uri: str) -> dict:
    ep = meta.get("registration_endpoint")
    if not ep:
        raise OAuthError("这个服务器不支持动态注册客户端，需要在配置里写 oauth.client_id")
    methods = meta.get("token_auth_methods") or []
    method = "none" if (not methods or "none" in methods) else (
        "client_secret_post" if "client_secret_post" in methods else "client_secret_basic")
    body = {"client_name": CLIENT_NAME, "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "token_endpoint_auth_method": method}
    if meta.get("scopes"):
        body["scope"] = meta["scopes"]
    req = urllib.request.Request(ep, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json",
                                          "User-Agent": user_agent()})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        raise OAuthError("注册客户端失败 HTTP %s: %s" % (e.code, e.read().decode("utf-8", "replace")[:400]))
    except Exception as e:
        raise OAuthError("注册客户端失败: %s" % e)
    if not d.get("client_id"):
        raise OAuthError("注册响应里没有 client_id")
    return {"client_id": d["client_id"], "client_secret": d.get("client_secret") or "",
            "auth_method": d.get("token_endpoint_auth_method") or method, "redirect_uri": redirect_uri}


def _pkce() -> tuple:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def use_cimd(meta: dict, oauth_cfg: Optional[dict] = None) -> bool:
    """这次登录用 CIMD 还是动态注册（见模块说明第 2 步）。"""
    oauth_cfg = oauth_cfg or {}
    if oauth_cfg.get("client_id") or not meta.get("cimd"):
        return False
    return oauth_cfg.get("client") == "cimd" or not meta.get("registration_endpoint")


def login(url: str, www_authenticate: str = "", oauth_cfg: Optional[dict] = None,
          open_url: Callable[[str], object] = webbrowser.open, timeout: float = LOGIN_TIMEOUT) -> None:
    """完整的浏览器登录。阻塞直到回调、超时或被 cancel(url) 取消；失败抛 OAuthError。"""
    oauth_cfg = oauth_cfg or {}
    key = canonical(url)
    with _lock:
        old = _active.pop(key, None)
    if old:
        old.cancel()
    meta = discover(url, www_authenticate)
    rec = record(url)
    fixed_id = str(oauth_cfg.get("client_id") or "")
    cimd = use_cimd(meta, oauth_cfg)
    relay = oauth_cfg.get("redirect") == "https"
    # 动态注册的 client 绑定了完整回调地址：优先复用上次注册的回调端口
    prev_port = 0
    if not fixed_id and not cimd and not relay and rec.get("client_id") and rec.get("issuer") == meta["issuer"]:
        m = re.search(r":(\d+)/callback$", rec.get("redirect_uri") or "")
        prev_port = int(m.group(1)) if m else 0
    cb = _bind_cimd() if (cimd or relay) else _bind(int(oauth_cfg.get("callback_port") or prev_port))
    redirect = RELAY_REDIRECT if relay else cb.redirect_uri
    with _lock:
        _active[key] = cb
    try:
        if fixed_id:
            client = {"client_id": fixed_id, "client_secret": str(oauth_cfg.get("client_secret") or ""),
                      "auth_method": "client_secret_post", "redirect_uri": redirect}
        elif cimd:
            client = {"client_id": CLIENT_METADATA_URL, "client_secret": "", "auth_method": "none",
                      "redirect_uri": redirect}
        elif (rec.get("client_id") and rec.get("client_id") != CLIENT_METADATA_URL
              and rec.get("redirect_uri") == redirect and rec.get("issuer") == meta["issuer"]):
            client = {k: rec.get(k, "") for k in ("client_id", "client_secret", "auth_method", "redirect_uri")}
        else:
            client = _register(meta, redirect)
        rec = {**client, "issuer": meta["issuer"], "token_endpoint": meta["token_endpoint"],
               "resource": meta["resource"]}
        _save(url, rec)
        verifier, challenge = _pkce()
        state = "%d.%s" % (cb.port, secrets.token_urlsafe(24))     # 中转页按开头的端口转回本机
        scope = " ".join(oauth_cfg.get("scopes") or []) or meta.get("scopes") or ""
        q = {"response_type": "code", "client_id": client["client_id"], "redirect_uri": redirect,
             "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
             "resource": meta["resource"]}
        if scope:
            q["scope"] = scope
        ep = meta["authorization_endpoint"]
        auth_url = ep + ("&" if "?" in ep else "?") + urllib.parse.urlencode(q)
        open_url(auth_url)
        if not cb.done.wait(timeout):
            raise OAuthError("等待浏览器登录超时")
        res = cb.result
        if res.get("error"):
            raise OAuthError("已取消" if res["error"] == "cancelled" else
                             "授权失败: %s" % (res.get("error_description") or res["error"]))
        if res.get("state") != state:
            raise OAuthError("回调的 state 不匹配，已拒绝")
        data = {"grant_type": "authorization_code", "code": res.get("code"),
                "redirect_uri": redirect, "client_id": client["client_id"],
                "code_verifier": verifier, "resource": meta["resource"]}
        tok = _post_form(meta["token_endpoint"], data, _client_auth(rec, data))
        _store_tokens(url, rec, tok)
    finally:
        with _lock:
            if _active.get(key) is cb:
                _active.pop(key, None)
        cb.close()


def cancel(url: str) -> None:
    with _lock:
        cb = _active.pop(canonical(url), None)
    if cb:
        cb.cancel()
