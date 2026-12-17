# -*- coding: utf-8 -*-
"""Houdini Agent 社区接口客户端（接口约定在私有仓库 houdini-agent-community 的 API.md）。

- 地址：默认 https://houdini-agent.com/api/community；环境变量 HA_COMMUNITY_URL 可改（本地联调用
  http://127.0.0.1:8001/api/community）。
- 登录：邮箱验证码，或 GitHub（浏览器打开 /auth/github/start?state=…，App 轮询 /auth/poll）。
- token 存在用户配置目录的 config/community.ini（save_config），不在安装目录。
- 发布 / 更新：multipart（meta = JSON，bundle = zip），带上传进度回调。
- 帖子（讨论区）：列表 / 详情 / 回复 / 点赞 / 关注 / 已解决 / 举报、图片和附件上传（POST /media）、
  附件下载取件码、站内通知、个人主页、@ 找人。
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
                 should_stop: Optional[Callable[[], bool]] = None, file_type: str = "application/zip"):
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
                               + b"\"; filename=\"" + file_name.encode("utf-8") + b"\"\r\nContent-Type: "
                               + file_type.encode() + b"\r\n\r\n")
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


# ---------------- 帖子（讨论区） ----------------

THREAD_CATEGORIES = ("question", "share", "works", "feedback", "announce")
THREAD_TITLE = (5, 120)
THREAD_BODY_MAX = 20000
REPLY_BODY_MAX = 10000
IMAGE_MAX = 5 * 1024 * 1024
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
               ".webp": "image/webp"}


def thread_url(thread_id: Any, reply_id: Any = None) -> str:
    return "%s/community/thread.html?id=%s%s" % (site_base(), thread_id, "#r%s" % reply_id if reply_id else "")


def user_url(user_id: Any) -> str:
    return "%s/community/user.html?id=%s" % (site_base(), user_id)


def absolute_url(path: str) -> str:
    """服务器给的本站相对地址（/api/community/…、/community/…）补上站点地址。"""
    p = str(path or "")
    return site_base() + p if p.startswith("/") else p


def _id(v: Any, what: str) -> str:
    s = str(v if v is not None else "").strip()
    if not s or "/" in s or "?" in s or "#" in s:
        raise CommunityError("%s不正确" % what, "invalid")
    return s


def _toggle_body(on: Optional[bool]) -> Dict[str, Any]:
    return {} if on is None else {"on": bool(on)}


def thread_categories() -> Dict[str, Any]:
    return _request("GET", "/threads/categories", auth=False)


def list_threads(category: str = "", sort: str = "active", q: str = "", page: int = 1, per: int = 20,
                 tag: str = "", author: Any = "", following: bool = False) -> Dict[str, Any]:
    """{items, total, page, per}。登录时带上 token，列表里有 liked / following。"""
    params: Dict[str, Any] = {"sort": sort if sort in ("active", "new", "top") else "active",
                              "page": max(1, int(page or 1)), "per": max(1, min(int(per or 20), 50))}
    for k, v in (("category", category), ("q", (q or "").strip()), ("tag", (tag or "").strip()),
                 ("author", str(author or "").strip())):
        if v:
            params[k] = v
    if following:
        params["following"] = 1
    return _request("GET", "/threads", auth=is_logged_in(), params=params)


def get_thread(thread_id: Any) -> Dict[str, Any]:
    d = _request("GET", "/threads/%s" % _id(thread_id, "帖子"), auth=is_logged_in())
    return d.get("thread") if isinstance(d.get("thread"), dict) else d


def _thread_fields(data: Dict[str, Any], partial: bool) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k in ("category", "title", "body", "tags", "attachments", "post_id"):
        if k in data and data[k] is not None:
            out[k] = data[k]
    if "title" in out or not partial:
        title = str(out.get("title") or "").strip()
        if not (THREAD_TITLE[0] <= len(title) <= THREAD_TITLE[1]):
            raise CommunityError("标题需要 %d–%d 个字" % THREAD_TITLE, "invalid")
        out["title"] = title
    if "body" in out or not partial:
        body = str(out.get("body") or "").strip()
        if not body:
            raise CommunityError("正文不能为空", "invalid")
        if len(body) > THREAD_BODY_MAX:
            raise CommunityError("正文不能超过 %d 字（现在 %d 字）" % (THREAD_BODY_MAX, len(body)), "invalid")
        out["body"] = body
    if ("category" in out or not partial) and out.get("category") not in THREAD_CATEGORIES:
        raise CommunityError("请选择分区", "invalid")
    if "tags" in out:
        out["tags"] = [str(t).strip().lower() for t in (out["tags"] or []) if str(t).strip()]
    return out


def create_thread(data: Dict[str, Any]) -> Dict[str, Any]:
    """data: {category, title, body, tags?, attachments? [media id], post_id?} → 帖子（含 html）。"""
    d = _request("POST", "/threads", json_body=_thread_fields(data, partial=False))
    t = d.get("thread") if isinstance(d.get("thread"), dict) else d
    if not t.get("id"):
        raise CommunityError("服务器没有返回帖子信息", "bad_response")
    return t


def update_thread(thread_id: Any, data: Dict[str, Any]) -> Dict[str, Any]:
    d = _request("PUT", "/threads/%s" % _id(thread_id, "帖子"), json_body=_thread_fields(data, partial=True))
    return d.get("thread") if isinstance(d.get("thread"), dict) else d


def delete_thread(thread_id: Any) -> Dict[str, Any]:
    return _request("DELETE", "/threads/%s" % _id(thread_id, "帖子"))


def like_thread(thread_id: Any, on: Optional[bool] = None) -> Dict[str, Any]:
    return _request("POST", "/threads/%s/like" % _id(thread_id, "帖子"), json_body=_toggle_body(on))


def follow_thread(thread_id: Any, on: Optional[bool] = None) -> Dict[str, Any]:
    return _request("POST", "/threads/%s/follow" % _id(thread_id, "帖子"), json_body=_toggle_body(on))


def report_thread(thread_id: Any, reason: str = "") -> Dict[str, Any]:
    return _request("POST", "/threads/%s/report" % _id(thread_id, "帖子"), json_body={"reason": str(reason or "")[:500]})


def solve_thread(thread_id: Any, reply_id: Any = None) -> Dict[str, Any]:
    """把某条回复标为已解决（reply_id=None 取消）。"""
    rid = int(reply_id) if reply_id not in (None, "", 0) else None
    d = _request("POST", "/threads/%s/solve" % _id(thread_id, "帖子"), json_body={"reply_id": rid})
    return d.get("thread") if isinstance(d.get("thread"), dict) else d


def list_replies(thread_id: Any, page: int = 1, per: int = 50) -> Dict[str, Any]:
    """{items, total, page, per, solved}，按楼层。"""
    return _request("GET", "/threads/%s/replies" % _id(thread_id, "帖子"), auth=is_logged_in(),
                    params={"page": max(1, int(page or 1)), "per": max(1, min(int(per or 50), 100))})


def _reply_body(body: str) -> str:
    b = str(body or "").strip()
    if not b:
        raise CommunityError("回复内容不能为空", "invalid")
    if len(b) > REPLY_BODY_MAX:
        raise CommunityError("回复不能超过 %d 字（现在 %d 字）" % (REPLY_BODY_MAX, len(b)), "invalid")
    return b


def add_reply(thread_id: Any, body: str, quote_id: Any = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"body": _reply_body(body)}
    if quote_id not in (None, "", 0):
        payload["quote_id"] = int(quote_id)
    d = _request("POST", "/threads/%s/replies" % _id(thread_id, "帖子"), json_body=payload)
    return d.get("reply") if isinstance(d.get("reply"), dict) else d


def update_reply(reply_id: Any, body: str) -> Dict[str, Any]:
    d = _request("PUT", "/replies/%s" % _id(reply_id, "回复"), json_body={"body": _reply_body(body)})
    return d.get("reply") if isinstance(d.get("reply"), dict) else d


def delete_reply(reply_id: Any) -> Dict[str, Any]:
    return _request("DELETE", "/replies/%s" % _id(reply_id, "回复"))


def like_reply(reply_id: Any, on: Optional[bool] = None) -> Dict[str, Any]:
    return _request("POST", "/replies/%s/like" % _id(reply_id, "回复"), json_body=_toggle_body(on))


def report_reply(reply_id: Any, reason: str = "") -> Dict[str, Any]:
    return _request("POST", "/replies/%s/report" % _id(reply_id, "回复"), json_body={"reason": str(reason or "")[:500]})


def check_media(path: str, kind: str) -> Dict[str, Any]:
    """上传前在本地检查：文件存在、不是空的、图片格式和大小。返回 {name, size, type}。"""
    if kind not in ("image", "file"):
        raise CommunityError("上传类型不正确", "invalid")
    p = str(path or "").strip()
    if not p or not os.path.isfile(p):
        raise CommunityError("找不到文件：%s" % (p or "（没有选择文件）"), "invalid")
    size = os.path.getsize(p)
    name = os.path.basename(p)
    if size <= 0:
        raise CommunityError("文件是空的：%s" % name, "invalid")
    ext = os.path.splitext(name)[1].lower()
    if kind == "image":
        if ext not in IMAGE_TYPES:
            raise CommunityError("只能上传 PNG、JPG、GIF、WebP 图片（%s 是 %s）" % (name, ext or "没有扩展名"), "invalid")
        if size > IMAGE_MAX:
            raise CommunityError("图片不能超过 5 MB（%s 有 %.1f MB），请压缩或缩小后再传" % (name, size / 1048576.0),
                                 "too_large")
        ctype = IMAGE_TYPES[ext]
    else:
        ctype = "application/octet-stream"
    return {"name": name, "size": size, "type": ctype}


def upload_media(path: str, kind: str = "image", on_progress=None, should_stop=None) -> Dict[str, Any]:
    """POST /media（multipart：kind、file）→ {media, quota}。media.url 是本站相对地址，正文里原样引用。"""
    info = check_media(path, kind)
    safe = info["name"].replace('"', "_").replace("\r", "_").replace("\n", "_")
    body = _MultipartBody({"kind": kind}, "file", path, file_name=safe, on_progress=on_progress,
                          should_stop=should_stop, file_type=info["type"])
    d = _request("POST", "/media", data=body, headers={"Content-Type": body.content_type}, timeout=UPLOAD_TIMEOUT)
    if not isinstance(d.get("media"), dict) or not d["media"].get("id"):
        raise CommunityError("服务器没有返回上传结果", "bad_response")
    return d


def media_markdown(media: Dict[str, Any], alt: str = "") -> str:
    """图片在正文里的写法：![说明](/api/community/media/<id>)。"""
    text = (alt or os.path.splitext(str(media.get("name") or "图片"))[0]).replace("[", "(").replace("]", ")")
    return "![%s](/api/community/media/%s)" % (text, media.get("id"))


def media_download(media_id: Any) -> Dict[str, Any]:
    """附件取件链接（计入下载额度，1 小时有效）→ {url（绝对地址）, quota}。额度不够抛 code=quota_download。"""
    d = _request("POST", "/media/%s/download" % _id(media_id, "附件"))
    if not d.get("url"):
        raise CommunityError("服务器没有返回下载地址", "bad_response")
    return dict(d, url=absolute_url(d["url"]))


def notifications(before: int = 0, per: int = 30, unread_only: bool = False) -> Dict[str, Any]:
    """{items, unread, more}；before = 上一页最后一条的 id。"""
    params: Dict[str, Any] = {"per": max(1, min(int(per or 30), 100))}
    if before:
        params["before"] = int(before)
    if unread_only:
        params["unread"] = 1
    return _request("GET", "/notifications", params=params)


def notifications_unread() -> int:
    return int(_request("GET", "/notifications/unread").get("unread") or 0)


def notifications_read(ids: Optional[list] = None, all_: bool = False) -> int:
    body: Dict[str, Any] = {"all": True} if all_ else {"ids": [int(i) for i in (ids or [])]}
    return int(_request("POST", "/notifications/read", json_body=body).get("unread") or 0)


def user_profile(user_id: Any) -> Dict[str, Any]:
    """{user: {id, name, avatar, bio, github, created_at, is_admin}, stats: {threads, replies, posts, likes}}"""
    return _request("GET", "/users/%s" % _id(user_id, "用户"), auth=False)


def user_replies(user_id: Any, page: int = 1, per: int = 20) -> Dict[str, Any]:
    return _request("GET", "/users/%s/replies" % _id(user_id, "用户"), auth=is_logged_in(),
                    params={"page": max(1, int(page or 1)), "per": max(1, min(int(per or 20), 50))})


def search_users(q: str, thread_id: Any = 0) -> list:
    """@ 补全：按昵称前缀找人（最多 8 个），给了帖子时帖子里的人排前面。"""
    q = (q or "").strip()
    if not q:
        return []
    params: Dict[str, Any] = {"q": q}
    if thread_id:
        params["thread"] = int(thread_id)
    return list(_request("GET", "/users", auth=False, params=params).get("items") or [])


def set_bio(bio: str) -> Dict[str, Any]:
    bio = (bio or "").strip()
    if len(bio) > 200:
        raise CommunityError("简介不能超过 200 字", "invalid")
    d = _request("POST", "/me", json_body={"bio": bio})
    u = d.get("user") if isinstance(d.get("user"), dict) else d
    if u.get("id"):
        store_user(dict(saved_user(), **u))         # POST /me 不带额度：合并进已存的用户信息
    return saved_user()
