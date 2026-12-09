# -*- coding: utf-8 -*-
"""Houdini Agent 社区接口客户端（接口约定在私有仓库 houdini-agent-community 的 API.md）。

- 地址：默认 https://houdini-agent.com/api/community；环境变量 HA_COMMUNITY_URL 可改（本地联调用
  http://127.0.0.1:8001/api/community）。
- 登录：邮箱验证码，或 GitHub（浏览器打开 /auth/github/start?state=…，App 轮询 /auth/poll）。
- token 存在用户配置目录的 config/community.ini（save_config），不在安装目录。
- 发布 / 更新：multipart（meta = JSON，bundle = zip），带上传进度回调。
"""

from __future__ import annotations

import json
import os
import secrets
import time
from typing import Any, Callable, Dict, Optional

import requests

DEFAULT_API = "https://houdini-agent.com/api/community"
CONFIG_NAME = "community"
TIMEOUT = 20
UPLOAD_TIMEOUT = (20, 600)          # (连接, 读)；大包上传读超时放宽

ERROR_TEXT = {
    "unauthorized": "登录已失效，请重新登录社区账号",
    "forbidden": "没有权限执行这个操作",
    "banned": "账号已被封禁，不能发布",
    "not_found": "作品不存在或已删除",
    "invalid": "提交的内容不符合要求",
    "too_large": "作品包超过大小限制",
    "rate_limited": "操作太频繁，请稍后再试",
    "github_not_configured": "社区暂未开放 GitHub 登录，请用邮箱验证码登录",
}


class CommunityError(Exception):
    def __init__(self, message: str, code: str = "", status: int = 0):
        super().__init__(message)
        self.code = code
        self.status = status


def api_base() -> str:
    return (os.environ.get("HA_COMMUNITY_URL") or DEFAULT_API).strip().rstrip("/")


def site_base() -> str:
    """官网根地址：接口地址去掉 /api/community。"""
    b = api_base()
    return b[: -len("/api/community")] if b.endswith("/api/community") else b


def post_url(post_id: str) -> str:
    return "%s/community/post.html?id=%s" % (site_base(), post_id)


def absolute_avatar(user: Dict[str, Any]) -> Dict[str, Any]:
    """服务器给的头像是本站相对地址（/api/community/avatars/…），App 里显示要补上站点地址。"""
    av = str((user or {}).get("avatar") or "")
    if av.startswith("/"):
        return dict(user, avatar=site_base() + av)
    return dict(user or {})


def my_posts_url(with_login: bool = False) -> str:
    """官网账号页的「作品」标签。with_login：把 App 的登录带过去（#token=…&tab=posts，不发给服务器），网页上不用再登录一次。"""
    url = "%s/community/login.html" % site_base()
    tok = saved_token() if with_login else ""
    return url + ("#token=" + tok + "&tab=posts" if tok else "#posts")


def buy_url(with_login: bool = False) -> str:
    """官网购买页（会员、加购空间、下载流量包）。with_login 时先经账号页带上 App 的登录再跳过去。"""
    if not with_login or not saved_token():
        return "%s/community/buy.html" % site_base()
    return "%s/community/login.html?return=%%2Fcommunity%%2Fbuy.html#token=%s" % (site_base(), saved_token())


# ---------------- token 持久化 ----------------

def _load() -> Dict[str, str]:
    from shared.common_utils import load_config
    cfg, _ = load_config(CONFIG_NAME)
    return cfg


def _save(cfg: Dict[str, str]) -> None:
    from shared.common_utils import save_config
    save_config(CONFIG_NAME, cfg)


def saved_token() -> str:
    return (_load().get("token") or "").strip()


def saved_user() -> Dict[str, Any]:
    raw = _load().get("user") or ""
    try:
        u = json.loads(raw) if raw else {}
        return absolute_avatar(u) if isinstance(u, dict) else {}
    except ValueError:
        return {}


def store_login(token: str, user: Dict[str, Any]) -> None:
    cfg = _load()
    cfg["token"] = token
    cfg["user"] = json.dumps(user or {}, ensure_ascii=False, separators=(",", ":"))
    _save(cfg)
    from houdini_agent.community import vault_sync
    vault_sync.after_login()


def store_user(user: Dict[str, Any]) -> None:
    cfg = _load()
    cfg["user"] = json.dumps(user or {}, ensure_ascii=False, separators=(",", ":"))
    _save(cfg)


def clear_login() -> None:
    cfg = _load()
    had = bool(cfg.get("token"))
    cfg.pop("token", None)
    cfg.pop("user", None)
    _save(cfg)
    if had:
        from houdini_agent.community import vault_sync
        vault_sync.after_logout()


def is_logged_in() -> bool:
    return bool(saved_token())


# ---------------- HTTP ----------------

def _raise_for(resp) -> None:
    if 200 <= resp.status_code < 300:
        return
    code, msg = "", ""
    try:
        d = resp.json()
        code = str(d.get("error") or "")
        msg = str(d.get("message") or "")
        if not msg and isinstance(d.get("detail"), str):
            msg = d["detail"]
    except Exception:
        pass
    if resp.status_code == 401:
        code = code or "unauthorized"
        clear_login()
    if not msg:
        msg = ERROR_TEXT.get(code) or "社区服务返回错误（HTTP %d）" % resp.status_code
    raise CommunityError(msg, code, resp.status_code)


def _request(method: str, path: str, *, auth: bool = True, json_body: Any = None, params: Any = None,
             data: Any = None, headers: Optional[Dict[str, str]] = None, timeout: Any = TIMEOUT):
    h = dict(headers or {})
    if auth:
        tok = saved_token()
        if not tok:
            raise CommunityError("还没有登录社区账号", "unauthorized", 401)
        h["Authorization"] = "Bearer " + tok
    url = api_base() + path
    try:
        resp = requests.request(method, url, json=json_body, params=params, data=data,
                                headers=h, timeout=timeout)
    except requests.exceptions.Timeout:
        raise CommunityError("连接社区服务超时，请检查网络后重试", "network")
    except requests.exceptions.RequestException as e:
        raise CommunityError("连不上社区服务（%s）" % type(e).__name__, "network")
    _raise_for(resp)
    if not resp.content:
        return {}
    try:
        return resp.json()
    except ValueError:
        raise CommunityError("社区服务返回了无法解析的内容", "bad_response", resp.status_code)


def server_config() -> Dict[str, Any]:
    return _request("GET", "/config", auth=False)


def health() -> Dict[str, Any]:
    return _request("GET", "/health", auth=False, timeout=5)


# ---------------- 账号 ----------------

def email_start(email: str) -> Dict[str, Any]:
    email = (email or "").strip()
    if "@" not in email or len(email) > 254:
        raise CommunityError("请输入有效的邮箱地址", "invalid")
    return _request("POST", "/auth/email/start", auth=False, json_body={"email": email})


def email_verify(email: str, code: str) -> Dict[str, Any]:
    """校验验证码并保存登录；没有账号时服务器会新建（第一次登录即注册）。返回 {user, created}。"""
    code = (code or "").strip()
    if not code:
        raise CommunityError("请输入邮件里的 6 位验证码", "invalid")
    d = _request("POST", "/auth/email/verify", auth=False,
                 json_body={"email": (email or "").strip(), "code": code})
    if not d.get("token"):
        raise CommunityError("登录失败：服务器没有返回 token", "bad_response")
    store_login(d["token"], d.get("user") or {})
    return {"user": saved_user(), "created": bool(d.get("created"))}


def new_github_state() -> str:
    return secrets.token_urlsafe(24)


def github_start_url(state: str) -> str:
    return "%s/auth/github/start?state=%s" % (api_base(), state)


def github_poll(state: str) -> Optional[Dict[str, Any]]:
    """一次轮询：登录完成返回 {user, created}（已保存 token），还在等返回 None。"""
    d = _request("GET", "/auth/poll", auth=False, params={"state": state})
    if d.get("token"):
        store_login(d["token"], d.get("user") or {})
        return {"user": saved_user(), "created": bool(d.get("created"))}
    return None


def github_wait(state: str, should_stop: Callable[[], bool] = lambda: False,
                timeout: float = 600, interval: float = 2.0, sleep=time.sleep) -> Optional[Dict[str, Any]]:
    """轮询直到登录完成 / 超时 / 被取消；超时或取消返回 None。"""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if should_stop():
            return None
        try:
            u = github_poll(state)
        except CommunityError as e:
            if e.code != "network":
                raise
            u = None
        if u is not None:
            return u
        sleep(interval)
    return None


def me() -> Dict[str, Any]:
    d = _request("GET", "/me")
    u = d.get("user") if isinstance(d.get("user"), dict) else d
    store_user(u)
    return saved_user()


def rename(name: str) -> Dict[str, Any]:
    name = (name or "").strip()
    if not (2 <= len(name) <= 32):
        raise CommunityError("昵称需要 2–32 个字符", "invalid")
    d = _request("POST", "/me", json_body={"name": name})
    u = d.get("user") if isinstance(d.get("user"), dict) else d
    if not u.get("name"):
        u = dict(saved_user(), name=name)
    store_user(u)
    return saved_user()


def logout() -> None:
    try:
        if saved_token():
            _request("POST", "/auth/logout")
    except CommunityError:
        pass
    finally:
        clear_login()


# ---------------- 作品 ----------------

class _MultipartBody:
    """流式 multipart 请求体：带 Content-Length（requests 会按 len() 设置），读到哪报到哪。"""

    CHUNK = 256 * 1024

    def __init__(self, fields: Dict[str, str], file_field: str = "", file_path: str = "",
                 file_name: str = "bundle.zip", on_progress: Optional[Callable[[int, int], None]] = None,
                 should_stop: Optional[Callable[[], bool]] = None):
        self.boundary = "----HAgentBoundary" + secrets.token_hex(12)
        b = self.boundary.encode()
        self._parts = []
        for k, v in fields.items():
            self._parts.append(b"--" + b + b"\r\nContent-Disposition: form-data; name=\"" + k.encode()
                               + b"\"\r\n\r\n"
                               + v.encode("utf-8") + b"\r\n")
        self._file = None
        if file_field:
            self._parts.append(b"--" + b + b"\r\nContent-Disposition: form-data; name=\"" + file_field.encode()
                               + b"\"; filename=\"" + file_name.encode() + b"\"\r\nContent-Type: application/zip\r\n\r\n")
            self._file = file_path
        self._tail = (b"\r\n" if file_field else b"") + b"--" + b + b"--\r\n"
        self.len = sum(len(p) for p in self._parts) + len(self._tail) + (os.path.getsize(file_path) if file_field else 0)
        self._sent = 0
        self._cb = on_progress
        self._stop = should_stop
        self._gen = self._iter()
        self._buf = b""

    @property
    def content_type(self) -> str:
        return "multipart/form-data; boundary=" + self.boundary

    def __len__(self):
        return self.len

    def _iter(self):
        for p in self._parts:
            yield p
        if self._file:
            with open(self._file, "rb") as f:
                while True:
                    chunk = f.read(self.CHUNK)
                    if not chunk:
                        break
                    yield chunk
        yield self._tail

    def read(self, n: int = -1) -> bytes:
        if self._stop and self._stop():
            raise CommunityError("已取消上传", "cancelled")
        while (n < 0 or len(self._buf) < n):
            try:
                self._buf += next(self._gen)
            except StopIteration:
                break
        if n < 0:
            out, self._buf = self._buf, b""
        else:
            out, self._buf = self._buf[:n], self._buf[n:]
        self._sent += len(out)
        if self._cb and out:
            try:
                self._cb(self._sent, self.len)
            except Exception:
                pass
        return out


def _post_payload(method: str, path: str, meta: Dict[str, Any], bundle_path: str = "",
                  on_progress=None, should_stop=None) -> Dict[str, Any]:
    body = _MultipartBody({"meta": json.dumps(meta, ensure_ascii=False)},
                          "bundle" if bundle_path else "", bundle_path,
                          on_progress=on_progress, should_stop=should_stop)
    d = _request(method, path, data=body, headers={"Content-Type": body.content_type},
                 timeout=UPLOAD_TIMEOUT)
    post = d.get("post") if isinstance(d.get("post"), dict) else d
    if not post.get("id"):
        raise CommunityError("服务器没有返回作品信息", "bad_response")
    return post


def publish(meta: Dict[str, Any], bundle_path: str, on_progress=None, should_stop=None) -> Dict[str, Any]:
    return _post_payload("POST", "/posts", meta, bundle_path, on_progress, should_stop)


def update(post_id: str, meta: Dict[str, Any], bundle_path: str = "", on_progress=None,
           should_stop=None) -> Dict[str, Any]:
    return _post_payload("PUT", "/posts/%s" % post_id, meta, bundle_path, on_progress, should_stop)


def get_post(post_id: str) -> Dict[str, Any]:
    d = _request("GET", "/posts/%s" % post_id, auth=is_logged_in())
    return d.get("post") if isinstance(d.get("post"), dict) else d


def my_posts(page: int = 1, per: int = 50) -> Dict[str, Any]:
    return _request("GET", "/posts", params={"author": "me", "sort": "new", "page": page, "per": per})


# ---------------- 连接器凭据（跟着账号走，同步逻辑在 vault_sync.py） ----------------

def connectors_list() -> Dict[str, Any]:
    """{oauth: [{url, issuer}], inputs: [{plugin, keys}]}，不含密钥。"""
    return _request("GET", "/connectors")


def connector_oauth_put(url: str, record: Dict[str, Any]) -> Dict[str, Any]:
    return _request("POST", "/connectors/oauth", json_body={"url": url, "record": record})


def connector_oauth_token(url: str, force: bool = False) -> Dict[str, Any]:
    return _request("POST", "/connectors/oauth/token", json_body={"url": url, "force": bool(force)})


def connector_oauth_delete(url: str) -> None:
    _request("POST", "/connectors/oauth/delete", json_body={"url": url})


def connector_inputs() -> Dict[str, Dict[str, str]]:
    return _request("GET", "/connectors/inputs").get("inputs") or {}


def connector_inputs_put(plugin: str, values: Dict[str, Any]) -> Dict[str, Any]:
    return _request("POST", "/connectors/inputs", json_body={"plugin": plugin, "values": values})
