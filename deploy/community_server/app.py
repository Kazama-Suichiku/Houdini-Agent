# -*- coding: utf-8 -*-
"""
Houdini Agent 社区后端（FastAPI + SQLite）。接口约定见同目录 API.md。

监听 127.0.0.1:8001，Nginx 把 /api/community/ 与 /c/ 反代过来。

本地开发（Windows，数据放 D: 盘临时目录；在 deploy/community_server 目录下运行）：
    PowerShell:
        $env:HA_COMMUNITY_DATA="D:/ha_community_dev"; $env:HA_COMMUNITY_ADMINS="admin@example.com"
        python -m uvicorn app:app --port 8001
    Git Bash:
        HA_COMMUNITY_DATA=D:/ha_community_dev HA_COMMUNITY_ADMINS=admin@example.com python -m uvicorn app:app --port 8001
    没配置 SMTP 时邮箱验证码打印在服务日志里（"[dev] 验证码"）。

环境变量：
    HA_COMMUNITY_DATA        数据根目录（默认 /var/lib/ha-community），作品存 <DATA>/posts/<id>/{site,files}
    HA_COMMUNITY_DB          SQLite 文件（默认 <DATA>/community.db）
    HA_COMMUNITY_ADMINS      管理员邮箱，逗号分隔（登录时自动设为管理员）
    HA_SMTP_HOST / HA_SMTP_PORT / HA_SMTP_USER / HA_SMTP_PASS / HA_SMTP_FROM   发验证码邮件
    HA_GITHUB_CLIENT_ID / HA_GITHUB_CLIENT_SECRET    GitHub App 的用户登录（回调地址按请求的 Host 拼：
                                                     https://houdini-agent.com/... 与 http://127.0.0.1:8001/... 都已登记）
    HA_COMMUNITY_MAX_BUNDLE_MB(300) / _MAX_SITE_MB(150) / _MAX_SITE_FILES(500) /
    HA_COMMUNITY_MAX_FILE_MB(200) / _MAX_FILES(10)                            作品包限制（MB 可为小数）
    HA_COMMUNITY_FREE_STORAGE_MB(2048) / _MEMBER_STORAGE_MB(20480)           每个账号的作品总空间
    HA_COMMUNITY_FREE_DOWNLOAD_MB(2048) / _MEMBER_DOWNLOAD_MB(51200)         每个账号每月（北京时间自然月）可下载量

配额：作品空间按账号已公开作品解压后的总大小算（更新作品时旧版本不计）；下载需要登录，
每月第一次下载某个文件按文件大小计入当月额度（同月重复下载、作者下载自己的作品、管理员不计），
当月额度用完后扣「下载流量包」余额（dl_credit，不随月份清零）。会员（plan=member，可带到期时间）
和加购（extra_storage 永久加空间、dl_credit 流量包）目前由管理员在管理页开通。
"""

import calendar
import hashlib
import hmac
import html
import json
import logging
import os
import random
import re
import secrets
import shutil
import smtplib
import sqlite3
import ssl
import stat
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from collections import defaultdict, deque
from contextlib import asynccontextmanager, contextmanager
from email.message import EmailMessage
from pathlib import Path
from typing import Optional

from fastapi import Body, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

VERSION = "1.0.0"
log = logging.getLogger("ha-community")
if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

DAY = 86400
TOKEN_TTL = 30 * DAY
CODE_TTL = 600
OAUTH_TTL = 600
CSP = ("sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox allow-forms allow-modals; "
       "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob: https:;")
MB = 1024 * 1024

CONTENT_TYPES = {
    ".html": "text/html", ".htm": "text/html", ".css": "text/css", ".js": "text/javascript",
    ".mjs": "text/javascript", ".json": "application/json", ".map": "application/json",
    ".txt": "text/plain", ".md": "text/markdown", ".xml": "application/xml", ".csv": "text/csv",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".webp": "image/webp", ".avif": "image/avif", ".svg": "image/svg+xml", ".ico": "image/x-icon",
    ".bmp": "image/bmp", ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
    ".mov": "video/quicktime", ".ogv": "video/ogg", ".ogg": "audio/ogg", ".mp3": "audio/mpeg",
    ".wav": "audio/wav", ".m4a": "audio/mp4", ".flac": "audio/flac", ".woff": "font/woff",
    ".woff2": "font/woff2", ".ttf": "font/ttf", ".otf": "font/otf", ".wasm": "application/wasm",
    ".glb": "model/gltf-binary", ".gltf": "model/gltf+json", ".pdf": "application/pdf",
}
COVER_NAMES = ("cover.png", "cover.jpg", "cover.jpeg", "cover.webp")
APPS = ("houdini", "unreal", "other")
TAG_RE = re.compile(r"^[a-z0-9-]{1,32}$")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
STATE_RE = re.compile(r"^[A-Za-z0-9_\-]{8,128}$")
POST_ID_RE = re.compile(r"^[a-z0-9]{8}$")


# ============================================================
# 配置（每次读环境变量，测试里可直接 monkeypatch.setenv）
# ============================================================

def _env(name, default=""):
    return os.environ.get(name, default).strip()


def data_root() -> Path:
    return Path(_env("HA_COMMUNITY_DATA", "/var/lib/ha-community"))


def db_path() -> Path:
    p = _env("HA_COMMUNITY_DB")
    return Path(p) if p else data_root() / "community.db"


def limit_bytes(name, default_mb) -> int:
    try:
        return int(float(_env(name, str(default_mb))) * MB)
    except ValueError:
        return int(default_mb * MB)


def limit_int(name, default) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def max_bundle():
    return limit_bytes("HA_COMMUNITY_MAX_BUNDLE_MB", 300)


def max_site():
    return limit_bytes("HA_COMMUNITY_MAX_SITE_MB", 150)


def max_site_files():
    return limit_int("HA_COMMUNITY_MAX_SITE_FILES", 500)


def max_file():
    return limit_bytes("HA_COMMUNITY_MAX_FILE_MB", 200)


def max_files():
    return limit_int("HA_COMMUNITY_MAX_FILES", 10)


def free_storage():
    return limit_bytes("HA_COMMUNITY_FREE_STORAGE_MB", 2048)


def member_storage():
    return limit_bytes("HA_COMMUNITY_MEMBER_STORAGE_MB", 20480)


def free_download():
    return limit_bytes("HA_COMMUNITY_FREE_DOWNLOAD_MB", 2048)


def member_download():
    return limit_bytes("HA_COMMUNITY_MEMBER_DOWNLOAD_MB", 51200)


def admin_emails():
    return {e.strip().lower() for e in _env("HA_COMMUNITY_ADMINS").split(",") if e.strip()}


def github_configured():
    return bool(_env("HA_GITHUB_CLIENT_ID") and _env("HA_GITHUB_CLIENT_SECRET"))


# ============================================================
# 错误
# ============================================================

class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def err_unauthorized():
    return ApiError(401, "unauthorized", "请先登录")


def err_not_found(what="内容"):
    return ApiError(404, "not_found", "%s不存在或已被删除" % what)


def err_invalid(message):
    return ApiError(400, "invalid", message)


def err_forbidden(message="没有权限执行此操作"):
    return ApiError(403, "forbidden", message)


def err_banned():
    return ApiError(403, "banned", "账号已被封禁，不能执行此操作")


def err_rate(message="操作太频繁，请稍后再试"):
    return ApiError(429, "rate_limited", message)


def err_too_large(message):
    return ApiError(413, "too_large", message)


def err_quota(code, message):
    return ApiError(402, code, message)


# ============================================================
# 数据库
# ============================================================

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE,
    name TEXT NOT NULL,
    avatar TEXT NOT NULL DEFAULT '',
    github TEXT,
    github_id INTEGER UNIQUE,
    created_at INTEGER NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    banned INTEGER NOT NULL DEFAULT 0,
    avatar_custom INTEGER NOT NULL DEFAULT 0,
    deleted INTEGER NOT NULL DEFAULT 0,
    plan TEXT NOT NULL DEFAULT 'free',
    plan_until INTEGER NOT NULL DEFAULT 0,
    extra_storage INTEGER NOT NULL DEFAULT 0,
    dl_credit INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tokens (
    hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tokens_user ON tokens(user_id);
CREATE TABLE IF NOT EXISTS email_codes (
    email TEXT PRIMARY KEY,
    code_hash TEXT NOT NULL,
    sent_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS oauth_states (
    state TEXT PRIMARY KEY,
    return_url TEXT,
    created_at INTEGER NOT NULL,
    token TEXT,
    user_id INTEGER,
    link_user INTEGER,
    created INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS posts (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]',
    app TEXT NOT NULL DEFAULT 'other',
    app_version TEXT NOT NULL DEFAULT '',
    agent_version TEXT NOT NULL DEFAULT '',
    provenance TEXT NOT NULL DEFAULT '{}',
    cover TEXT,
    status TEXT NOT NULL,
    bytes INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_posts_status ON posts(status, created_at);
CREATE INDEX IF NOT EXISTS idx_posts_user ON posts(user_id);
CREATE TABLE IF NOT EXISTS post_files (
    post_id TEXT NOT NULL,
    name TEXT NOT NULL,
    size INTEGER NOT NULL,
    downloads INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (post_id, name)
);
CREATE TABLE IF NOT EXISTS likes (
    post_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (post_id, user_id)
);
CREATE TABLE IF NOT EXISTS feedback (
    post_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    works INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (post_id, user_id)
);
CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id TEXT NOT NULL,
    parent_id INTEGER,
    user_id INTEGER NOT NULL,
    body TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_comments_post ON comments(post_id, created_at);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    target_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    UNIQUE (kind, target_id, user_id)
);
CREATE TABLE IF NOT EXISTS dl_hits (
    key TEXT PRIMARY KEY,
    ts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS dl_usage (
    user_id INTEGER NOT NULL,
    month TEXT NOT NULL,
    post_id TEXT NOT NULL,
    name TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    from_credit INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, month, post_id, name)
);
CREATE TABLE IF NOT EXISTS dl_tickets (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    post_id TEXT NOT NULL,
    name TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
"""

MIGRATIONS = (
    ("users", "avatar_custom", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "deleted", "INTEGER NOT NULL DEFAULT 0"),
    ("oauth_states", "link_user", "INTEGER"),
    ("oauth_states", "created", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "plan", "TEXT NOT NULL DEFAULT 'free'"),
    ("users", "plan_until", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "extra_storage", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "dl_credit", "INTEGER NOT NULL DEFAULT 0"),
    ("posts", "bytes", "INTEGER NOT NULL DEFAULT 0"),
)

_init_lock = threading.Lock()
_initialized = set()


def init_storage():
    """建目录、建表、开 WAL；按数据库路径只做一次。"""
    path = str(db_path())
    if path in _initialized:
        return
    with _init_lock:
        if path in _initialized:
            return
        for sub in ("posts", "tmp", "avatars"):
            (data_root() / sub).mkdir(parents=True, exist_ok=True)
        db_path().parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=30)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            for table, col, decl in MIGRATIONS:
                cols = {r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)}
                if col not in cols:
                    conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, col, decl))
            # 发布不再审核：旧库里待审核的作品直接公开，被驳回的按下架处理
            conn.execute("UPDATE posts SET status='published' WHERE status='pending'")
            conn.execute("UPDATE posts SET status='removed' WHERE status='rejected'")
            # 配额上线前的作品：按磁盘上的实际大小补上 bytes
            for (pid,) in conn.execute("SELECT id FROM posts WHERE status='published' AND bytes=0").fetchall():
                conn.execute("UPDATE posts SET bytes=? WHERE id=?", (dir_bytes(post_dir(pid)), pid))
            conn.commit()
        finally:
            conn.close()
        _initialized.add(path)


@contextmanager
def db():
    """一次请求一个连接；正常结束提交，异常回滚。"""
    init_storage()
    conn = sqlite3.connect(str(db_path()), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def now():
    return int(time.time())


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


# ============================================================
# 限流（进程内滑动窗口）
# ============================================================

class RateLimiter:
    def __init__(self):
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key, limit, window):
        """记一次；超过 limit 返回 False（不计入）。"""
        t = time.time()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= t - window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(t)
            return True

    def clear(self):
        with self._lock:
            self._hits.clear()


RATE = RateLimiter()


def rate(key, limit, window, message="操作太频繁，请稍后再试"):
    if not RATE.hit(key, limit, window):
        raise err_rate(message)


def client_ip(request: Request) -> str:
    ip = request.headers.get("x-real-ip", "").strip()
    if ip:
        return ip
    return request.client.host if request.client else "unknown"


# ============================================================
# 用户与 token
# ============================================================

def dir_bytes(d: Path) -> int:
    if not d.is_dir():
        return 0
    return sum(f.stat().st_size for f in d.rglob("*") if f.is_file())


BJ = 8 * 3600       # 下载额度按北京时间自然月


def month_key(t=None):
    return time.strftime("%Y-%m", time.gmtime((now() if t is None else t) + BJ))


def month_reset(t=None):
    """下个月 1 日 00:00（北京时间）的时间戳。"""
    y, m = map(int, month_key(t).split("-"))
    y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return calendar.timegm((y, m, 1, 0, 0, 0, 0, 0, 0)) - BJ


def is_member(u):
    return u["plan"] == "member" and (not u["plan_until"] or u["plan_until"] > now())


def storage_limit(u):
    return (member_storage() if is_member(u) else free_storage()) + (u["extra_storage"] or 0)


def storage_used(conn, uid, exclude_post=None):
    q, args = "SELECT COALESCE(SUM(bytes), 0) FROM posts WHERE user_id=? AND status='published'", [uid]
    if exclude_post:
        q += " AND id<>?"
        args.append(exclude_post)
    return conn.execute(q, args).fetchone()[0]


def download_limit(u):
    return member_download() if is_member(u) else free_download()


def download_used(conn, uid, month=None):
    return conn.execute("SELECT COALESCE(SUM(bytes - from_credit), 0) FROM dl_usage WHERE user_id=? AND month=?",
                        (uid, month or month_key())).fetchone()[0]


def quota_json(conn, u):
    member = is_member(u)
    return {
        "plan": "member" if member else "free",
        "plan_until": u["plan_until"] if member else 0,
        "unlimited": bool(u["is_admin"]),
        "storage": {"used": storage_used(conn, u["id"]), "limit": storage_limit(u),
                    "extra": u["extra_storage"] or 0},
        "download": {"used": download_used(conn, u["id"]), "limit": download_limit(u),
                     "credit": u["dl_credit"] or 0, "resets_at": month_reset()},
    }


def fmt_mb(n):
    if n >= 1024 * MB:
        return "%.1f GB" % (n / 1024 / MB)
    if n >= MB:
        return "%d MB" % round(n / MB)
    if n >= 1024:
        return "%d KB" % round(n / 1024)
    return "%d B" % n


def user_json(u, include_email=False):
    d = {
        "id": u["id"], "name": u["name"], "avatar": u["avatar"] or "", "github": u["github"],
        "created_at": u["created_at"], "is_admin": bool(u["is_admin"]), "banned": bool(u["banned"]),
    }
    if include_email:      # 只给本人：账号页要显示登录方式
        d["email"] = u["email"]
        d["avatar_custom"] = bool(u["avatar_custom"])
    return d


def author_json(u):
    return {"id": u["id"], "name": u["name"], "avatar": u["avatar"] or ""}


def issue_token(conn, user_id) -> str:
    token = secrets.token_urlsafe(32)
    t = now()
    conn.execute("INSERT INTO tokens(hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
                 (sha256(token), user_id, t, t + TOKEN_TTL))
    if random.random() < 0.05:
        conn.execute("DELETE FROM tokens WHERE expires_at < ?", (t,))
    return token


def user_by_token(conn, token):
    if not token:
        return None
    h = sha256(token)
    row = conn.execute("SELECT u.*, t.expires_at AS t_exp FROM tokens t JOIN users u ON u.id=t.user_id "
                       "WHERE t.hash=?", (h,)).fetchone()
    if not row:
        return None
    t = now()
    if row["t_exp"] < t:
        conn.execute("DELETE FROM tokens WHERE hash=?", (h,))
        return None
    if row["t_exp"] - t < TOKEN_TTL - 3600:     # 顺延（最多每小时写一次）
        conn.execute("UPDATE tokens SET expires_at=? WHERE hash=?", (t + TOKEN_TTL, h))
    return row


def bearer(request: Request):
    auth = request.headers.get("authorization", "")
    if auth[:7].lower() == "bearer ":
        return auth[7:].strip()
    return ""


def current_user(conn, request: Request):
    return user_by_token(conn, bearer(request))


def require_user(conn, request: Request, active=False):
    u = current_user(conn, request)
    if not u:
        raise err_unauthorized()
    if active and u["banned"]:
        raise err_banned()
    return u


def require_admin(conn, request: Request):
    u = require_user(conn, request)
    if not u["is_admin"]:
        raise err_forbidden("需要管理员权限")
    return u


def login_user(conn, email=None, github=None, github_id=None, default_name=None):
    """按 GitHub id / 邮箱找账号，没有就建（第一次登录即注册）；同一邮箱合并。返回 (用户行, 是否新建)。"""
    row = None
    if github_id is not None:
        row = conn.execute("SELECT * FROM users WHERE github_id=?", (github_id,)).fetchone()
    if row is None and email:
        row = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    t = now()
    if row is None:
        name = (default_name or (email or "user").split("@")[0])[:32] or "user"
        cur = conn.execute("INSERT INTO users(email, name, github, github_id, created_at) "
                           "VALUES (?,?,?,?,?)", (email, name, github, github_id, t))
        uid = cur.lastrowid
    else:
        uid = row["id"]
        if github_id is not None:
            conn.execute("UPDATE users SET github=?, github_id=? WHERE id=?", (github, github_id, uid))
            if email and not row["email"]:
                taken = conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone()
                if not taken:
                    conn.execute("UPDATE users SET email=? WHERE id=?", (email, uid))
    u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if u["email"] and u["email"].lower() in admin_emails() and not u["is_admin"]:
        conn.execute("UPDATE users SET is_admin=1 WHERE id=?", (uid,))
        u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return u, row is None


# ============================================================
# 头像：存在本站（GitHub 的头像地址在国内经常打不开），/api/community/avatars/<uid>?v=<内容哈希>
# ============================================================

AVATAR_MAX = 1 * MB
AVATAR_TYPES = ((b"\x89PNG\r\n\x1a\n", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"GIF87a", ".gif"), (b"GIF89a", ".gif"))


def avatar_ext(data: bytes):
    for magic, ext in AVATAR_TYPES:
        if data.startswith(magic):
            return ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def avatar_files(uid):
    d = data_root() / "avatars"
    return [d / ("%d%s" % (uid, ext)) for ext in (".png", ".jpg", ".gif", ".webp")]


def store_avatar(conn, uid, data: bytes, custom: bool):
    ext = avatar_ext(data)
    if not ext:
        raise err_invalid("头像只支持 PNG / JPG / GIF / WebP 图片")
    if len(data) > AVATAR_MAX:
        raise err_too_large("头像不能超过 1 MB")
    for f in avatar_files(uid):
        f.unlink(missing_ok=True)
    path = data_root() / "avatars" / ("%d%s" % (uid, ext))
    tmp = path.with_suffix(ext + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    url = "/api/community/avatars/%d?v=%s" % (uid, hashlib.sha256(data).hexdigest()[:10])
    conn.execute("UPDATE users SET avatar=?, avatar_custom=? WHERE id=?", (url, int(custom), uid))
    return url


def clear_avatar(conn, uid):
    for f in avatar_files(uid):
        f.unlink(missing_ok=True)
    conn.execute("UPDATE users SET avatar='', avatar_custom=0 WHERE id=?", (uid,))


def _http_bytes(url):
    """下载头像（测试里 monkeypatch 这个函数）。"""
    req = urllib.request.Request(url, headers={"User-Agent": "houdini-agent-community"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read(AVATAR_MAX + 1)


def mirror_github_avatar(conn, uid, github_id):
    """用户没自己传头像时，把 GitHub 头像拷一份到本站。失败不影响登录（显示首字母）。"""
    u = conn.execute("SELECT avatar_custom FROM users WHERE id=?", (uid,)).fetchone()
    if not u or u["avatar_custom"] or not github_id:
        return
    try:
        data = _http_bytes("https://avatars.githubusercontent.com/u/%d?s=160&v=4" % int(github_id))
        store_avatar(conn, uid, data, custom=False)
    except Exception as e:                       # noqa: BLE001
        log.warning("mirror github avatar for user %s failed: %s", uid, e)


def mirror_legacy_avatars():
    """早期版本把 GitHub 头像地址直接存进库；启动时改成本站的副本。"""
    with db() as conn:
        rows = conn.execute("SELECT id, github_id FROM users WHERE avatar LIKE 'http%' AND deleted=0").fetchall()
        for r in rows:
            mirror_github_avatar(conn, r["id"], r["github_id"])
            conn.execute("UPDATE users SET avatar='' WHERE id=? AND avatar LIKE 'http%'", (r["id"],))


# ============================================================
# 邮件
# ============================================================

def smtp_configured():
    return bool(_env("HA_SMTP_HOST"))


def send_mail(to, subject, text):
    host = _env("HA_SMTP_HOST")
    port = int(_env("HA_SMTP_PORT", "465") or 465)
    user, pw = _env("HA_SMTP_USER"), os.environ.get("HA_SMTP_PASS", "")
    sender = _env("HA_SMTP_FROM") or user
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, sender, to
    msg.set_content(text)
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=ctx, timeout=20) as s:
            if user:
                s.login(user, pw)
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=20) as s:
            s.starttls(context=ctx)
            if user:
                s.login(user, pw)
            s.send_message(msg)


# ============================================================
# GitHub
# ============================================================

def _http_json(url, data=None, headers=None):
    """GitHub HTTP 调用（测试里 monkeypatch 这个函数）。data 非空时 POST 表单。"""
    h = {"Accept": "application/json", "User-Agent": "houdini-agent-community"}
    h.update(headers or {})
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers=h, method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def github_redirect_uri(request: Request):
    """按请求的 Host 拼回调地址（Nginx 反代时用 X-Forwarded-Proto）；GitHub 只接受已登记的地址。"""
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip() or request.url.scheme
    host = request.headers.get("host") or request.url.netloc
    return "%s://%s/api/community/auth/github/callback" % (proto, host)


def valid_return_url(url):
    """只允许本站 /community/ 下的地址（本地开发允许 localhost / 127.0.0.1）。"""
    if not url or len(url) > 1000 or any(c in url for c in "\r\n\\"):
        return False
    p = urllib.parse.urlsplit(url)
    if not p.path.startswith("/community/") or ".." in p.path:
        return False
    if not p.scheme and not p.netloc:
        return url.startswith("/community/")
    host = (p.hostname or "").lower()
    if p.scheme == "https" and host in ("houdini-agent.com", "www.houdini-agent.com") and p.port in (None, 443):
        return True
    return p.scheme in ("http", "https") and host in ("localhost", "127.0.0.1")


def simple_page(title, text, status=200):
    body = ("<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><title>%s</title>"
            "<style>body{font-family:system-ui,sans-serif;background:#111;color:#eee;display:flex;"
            "align-items:center;justify-content:center;height:100vh;margin:0}div{text-align:center}"
            "</style></head><body><div><h2>%s</h2><p>%s</p></div></body></html>"
            % (html.escape(title), html.escape(title), html.escape(text)))
    return HTMLResponse(body, status_code=status)


# ============================================================
# 作品
# ============================================================

POST_SELECT = """
SELECT p.*, u.name AS a_name, u.avatar AS a_avatar,
  (SELECT COUNT(*) FROM likes l WHERE l.post_id=p.id) AS n_likes,
  (SELECT COUNT(*) FROM comments c WHERE c.post_id=p.id AND c.deleted=0) AS n_comments,
  (SELECT COUNT(*) FROM feedback f WHERE f.post_id=p.id AND f.works=1) AS n_works,
  (SELECT COUNT(*) FROM feedback f WHERE f.post_id=p.id AND f.works=0) AS n_not_works,
  (SELECT COALESCE(SUM(downloads),0) FROM post_files pf WHERE pf.post_id=p.id) AS n_downloads
FROM posts p JOIN users u ON u.id=p.user_id
"""


def post_dir(post_id) -> Path:
    return data_root() / "posts" / post_id


def can_manage(post_row, viewer):
    return viewer is not None and (viewer["id"] == post_row["user_id"] or bool(viewer["is_admin"]))


def can_view(post_row, viewer):
    return post_row["status"] == "published" or can_manage(post_row, viewer)


def post_json(conn, r, viewer, liked=None, my_fb="unset"):
    files = [{"name": f["name"], "size": f["size"], "downloads": f["downloads"]}
             for f in conn.execute("SELECT name, size, downloads FROM post_files WHERE post_id=? ORDER BY name",
                                   (r["id"],))]
    if viewer is not None and liked is None:
        liked = conn.execute("SELECT 1 FROM likes WHERE post_id=? AND user_id=?",
                             (r["id"], viewer["id"])).fetchone() is not None
    if my_fb == "unset":
        my_fb = None
        if viewer is not None:
            fb = conn.execute("SELECT works FROM feedback WHERE post_id=? AND user_id=?",
                              (r["id"], viewer["id"])).fetchone()
            my_fb = None if fb is None else bool(fb["works"])
    cover = r["cover"]
    d = {
        "id": r["id"], "title": r["title"], "summary": r["summary"], "tags": json.loads(r["tags"]),
        "app": r["app"], "app_version": r["app_version"], "agent_version": r["agent_version"],
        "provenance": json.loads(r["provenance"]),
        "cover": "/c/%s/%s" % (r["id"], cover) if cover else None,
        "files": files,
        "author": {"id": r["user_id"], "name": r["a_name"], "avatar": r["a_avatar"] or ""},
        "status": r["status"],
        "likes": r["n_likes"], "liked": bool(liked),
        "comments": r["n_comments"],
        "works": r["n_works"], "not_works": r["n_not_works"], "my_feedback": my_fb,
        "downloads": r["n_downloads"],
        "created_at": r["created_at"], "updated_at": r["updated_at"],
    }
    return d


def load_post(conn, post_id):
    if not POST_ID_RE.match(post_id or ""):
        return None
    return conn.execute(POST_SELECT + " WHERE p.id=?", (post_id,)).fetchone()


def visible_post(conn, post_id, viewer):
    r = load_post(conn, post_id)
    if r is None or r["status"] == "removed" and not (viewer and viewer["is_admin"]) or not can_view(r, viewer):
        raise err_not_found("作品")
    return r


def new_post_id(conn):
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    while True:
        pid = "".join(secrets.choice(alphabet) for _ in range(8))
        if not conn.execute("SELECT 1 FROM posts WHERE id=?", (pid,)).fetchone() and not post_dir(pid).exists():
            return pid


def _short_str(meta, key, maxlen, label):
    v = meta.get(key, "")
    if v is None:
        v = ""
    if not isinstance(v, str):
        raise err_invalid("%s 必须是文本" % label)
    v = v.strip()
    if len(v) > maxlen:
        raise err_invalid("%s 不能超过 %d 个字符" % (label, maxlen))
    return v


def validate_meta(raw, partial_base=None):
    """校验 meta JSON。partial_base 为已有作品（PUT 时缺省字段沿用旧值）。"""
    try:
        meta = json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        raise err_invalid("meta 不是合法的 JSON")
    if not isinstance(meta, dict):
        raise err_invalid("meta 必须是 JSON 对象")
    out = {}
    base = partial_base

    def has(k):
        return k in meta or base is None

    if has("title"):
        out["title"] = _short_str(meta, "title", 80, "标题")
        if not out["title"]:
            raise err_invalid("标题不能为空")
    if has("summary"):
        out["summary"] = _short_str(meta, "summary", 140, "简介")
    for k in ("app_version", "agent_version"):
        if has(k):
            out[k] = _short_str(meta, k, 32, k)
    if has("app"):
        app_ = (meta.get("app") or "other")
        if app_ not in APPS:
            raise err_invalid("app 只能是 houdini / unreal / other")
        out["app"] = app_
    if has("tags"):
        tags = meta.get("tags") or []
        if not isinstance(tags, list) or len(tags) > 6:
            raise err_invalid("标签最多 6 个")
        clean = []
        for t in tags:
            if not isinstance(t, str) or not TAG_RE.match(t.strip().lower()):
                raise err_invalid("标签只能包含小写字母、数字和 -（每个不超过 32 字符）")
            t = t.strip().lower()
            if t not in clean:
                clean.append(t)
        out["tags"] = json.dumps(clean, ensure_ascii=False)
    if "provenance" in meta or base is None:
        prov = meta.get("provenance") or {}
        if not isinstance(prov, dict):
            raise err_invalid("provenance 必须是 JSON 对象")
        s = json.dumps(prov, ensure_ascii=False)
        if len(s) > 8192:
            raise err_invalid("provenance 太大")
        out["provenance"] = s
    return out


# ---------- 作品包 ----------

def save_upload(upload, dest: Path):
    """把上传的 zip 分块拷到数据盘，超过上限立即中止。"""
    limit = max_bundle()
    total = 0
    src = upload.file
    src.seek(0)
    with open(dest, "wb") as f:
        while True:
            chunk = src.read(MB)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise err_too_large("作品包超过 %d MB" % (limit // MB))
            f.write(chunk)
    if total == 0:
        raise err_invalid("作品包是空的")


def _safe_member(name):
    """规范化 zip 内路径；拒绝绝对路径、..、盘符。返回 posix 路径片段列表。"""
    n = name.replace("\\", "/")
    if n.startswith("/") or re.match(r"^[A-Za-z]:", n):
        raise err_invalid("作品包里不能有绝对路径：%s" % name[:100])
    parts = [p for p in n.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise err_invalid("作品包里不能有 .. 路径：%s" % name[:100])
    if any(ord(ch) < 32 for ch in n):
        raise err_invalid("作品包里的文件名含有控制字符")
    return parts


def _clean_filename(name):
    name = name.strip()
    if not name or name.startswith(".") or len(name) > 128 or any(c in name for c in '<>:"|?*') \
            or any(ord(c) < 32 for c in name):
        raise err_invalid("工程文件名不合法：%s" % name[:100])
    return name


def _copy_member(zf, info, dest: Path, budget):
    """解出单个成员，按实际字节计数（防止 zip 头谎报大小）。返回写入字节数。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with zf.open(info) as src, open(dest, "wb") as out:
        while True:
            chunk = src.read(MB)
            if not chunk:
                break
            written += len(chunk)
            if written > budget:
                raise err_too_large("解压后的内容超过限制")
            out.write(chunk)
    return written


def extract_bundle(zip_path: Path, out_dir: Path, room=None):
    """校验并解出作品包到 out_dir/{site,files}。返回 (cover, [(name, size)], 解压后总字节)。

    room：账号剩余空间（None 不限）；解压后总大小超过时在写盘前拒绝。"""
    try:
        zf = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError):
        raise err_invalid("作品包不是有效的 zip 文件")
    with zf:
        infos = zf.infolist()
        if len(infos) > max_site_files() + max_files() + 2000:
            raise err_invalid("作品包里的文件太多")
        entries = []
        for info in infos:
            parts = _safe_member(info.filename)
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise err_invalid("作品包里不能有链接：%s" % info.filename[:100])
            if info.flag_bits & 0x1:
                raise err_invalid("作品包不能加密")
            if info.is_dir() or not parts:
                continue
            if parts[0] == "__MACOSX" or parts[-1] in (".DS_Store", "Thumbs.db"):
                continue
            entries.append((parts, info))
        # 允许整个包外面多包一层目录（xxx/site/index.html）
        if not any(p == ["site", "index.html"] for p, _ in entries):
            tops = {p[0] for p, _ in entries}
            if len(tops) == 1 and any(p[1:] == ["site", "index.html"] for p, _ in entries):
                entries = [(p[1:], i) for p, i in entries if len(p) > 1]
        if not any(p == ["site", "index.html"] for p, _ in entries):
            raise err_invalid("作品包里缺少 site/index.html")

        site = [(p[1:], i) for p, i in entries if p[0] == "site" and len(p) > 1]
        files = [(p[-1], i) for p, i in entries if p[0] == "files" and len(p) > 1]
        if len(site) > max_site_files():
            raise err_too_large("site/ 里的文件超过 %d 个" % max_site_files())
        if sum(i.file_size for _, i in site) > max_site():
            raise err_too_large("site/ 解压后超过 %d MB" % (max_site() // MB))
        if len(files) > max_files():
            raise err_too_large("files/ 里的文件超过 %d 个" % max_files())
        seen = set()
        for name, info in files:
            _clean_filename(name)
            if name.lower() in seen:
                raise err_invalid("files/ 里有重名文件：%s" % name)
            seen.add(name.lower())
            if info.file_size > max_file():
                raise err_too_large("工程文件 %s 超过 %d MB" % (name, max_file() // MB))
        total = sum(i.file_size for _, i in site) + sum(i.file_size for _, i in files)
        if room is not None and total > room:
            raise err_quota("quota_storage", "作品空间不够：这个作品解压后 %s，账号剩余 %s" % (
                fmt_mb(total), fmt_mb(max(0, room))))

        site_dir, files_dir = out_dir / "site", out_dir / "files"
        site_dir.mkdir(parents=True)
        files_dir.mkdir(parents=True)
        budget = max_site()
        for parts, info in site:
            budget -= _copy_member(zf, info, site_dir.joinpath(*parts), budget)
        result = []
        for name, info in files:
            size = _copy_member(zf, info, files_dir / name, max_file())
            result.append((name, size))
        cover = next((c for c in COVER_NAMES if (site_dir / c).is_file()), None)
        return cover, result, dir_bytes(out_dir)


def install_bundle(post_id, zip_path: Path, room=None):
    """解到临时目录，成功后整体替换 posts/<id>/。返回 (cover, files, bytes)。"""
    tmp = data_root() / "tmp" / ("x_%s_%s" % (post_id, secrets.token_hex(4)))
    try:
        cover, files, size = extract_bundle(zip_path, tmp, room)
        final = post_dir(post_id)
        old = None
        if final.exists():
            old = data_root() / "tmp" / ("old_%s_%s" % (post_id, secrets.token_hex(4)))
            final.rename(old)
        tmp.rename(final)
        if old is not None:
            shutil.rmtree(old, ignore_errors=True)
        return cover, files, size
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)


async def read_post_form(request: Request):
    """解析 multipart（meta + bundle）；bundle 落到 <DATA>/tmp/*.zip。返回 (meta_raw, zip_path|None)。"""
    ctype = request.headers.get("content-type", "")
    if not ctype.startswith("multipart/form-data"):
        raise err_invalid("需要 multipart/form-data（字段 meta、bundle）")
    try:
        clen = int(request.headers.get("content-length", "0") or 0)
    except ValueError:
        clen = 0
    if clen > max_bundle() + MB:
        raise err_too_large("作品包超过 %d MB" % (max_bundle() // MB))
    try:
        form = await request.form(max_files=2, max_fields=10, max_part_size=256 * 1024)
    except Exception:
        raise err_invalid("表单解析失败")
    try:
        meta_raw = form.get("meta")
        if meta_raw is not None and not isinstance(meta_raw, str):
            meta_raw = (await meta_raw.read()).decode("utf-8", "replace")
        bundle = form.get("bundle")
        zip_path = None
        if bundle is not None and not isinstance(bundle, str):
            init_storage()
            zip_path = data_root() / "tmp" / ("up_%s.zip" % secrets.token_hex(8))
            try:
                await run_in_threadpool(save_upload, bundle, zip_path)
            except BaseException:
                zip_path.unlink(missing_ok=True)
                raise
        return meta_raw, zip_path
    finally:
        await form.close()


def sync_files(conn, post_id, files):
    """作品包替换后同步文件表：同名文件保留下载计数，不再存在的删掉。"""
    names = [n for n, _ in files]
    for name, size in files:
        conn.execute("INSERT INTO post_files(post_id, name, size) VALUES (?,?,?) "
                     "ON CONFLICT(post_id, name) DO UPDATE SET size=excluded.size", (post_id, name, size))
    q = "DELETE FROM post_files WHERE post_id=?"
    if names:
        q += " AND name NOT IN (%s)" % ",".join("?" * len(names))
    conn.execute(q, [post_id] + names)


def resolve_reports(conn, kind, target_id):
    conn.execute("UPDATE reports SET status='resolved' WHERE kind=? AND target_id=? AND status='open'",
                 (kind, str(target_id)))


# ============================================================
# 应用
# ============================================================

@asynccontextmanager
async def lifespan(_app):
    init_storage()
    log.info("community server %s, data=%s", VERSION, data_root())
    threading.Thread(target=mirror_legacy_avatars, daemon=True, name="avatars").start()
    yield


app = FastAPI(title="Houdini Agent Community", version=VERSION, lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware, allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/c/"):
        resp.headers["Content-Security-Policy"] = CSP
    return resp


def error_response(status, code, message):
    return JSONResponse({"error": code, "message": message}, status_code=status)


@app.exception_handler(ApiError)
async def _api_error(_req, exc: ApiError):
    return error_response(exc.status, exc.code, exc.message)


@app.exception_handler(RequestValidationError)
async def _validation_error(_req, _exc):
    return error_response(400, "invalid", "请求格式不正确")


@app.exception_handler(StarletteHTTPException)
async def _http_error(_req, exc: StarletteHTTPException):
    if exc.status_code == 404:
        return error_response(404, "not_found", "接口或内容不存在")
    if exc.status_code == 405:
        return error_response(405, "method_not_allowed", "不支持的请求方法")
    return error_response(exc.status_code, "error", str(exc.detail))


def body_dict(body):
    if body is None:
        return {}
    if not isinstance(body, dict):
        raise err_invalid("请求体必须是 JSON 对象")
    return body


# ---------- 基础 ----------

@app.get("/api/community/health")
def health():
    with db() as conn:
        n = conn.execute("SELECT COUNT(*) FROM posts WHERE status='published'").fetchone()[0]
    return {"ok": True, "version": VERSION, "posts": n}


@app.get("/api/community/config")
def config():
    return {"github": github_configured(), "max_bundle_mb": max_bundle() // MB, "max_file_mb": max_file() // MB,
            "quota": {"free_storage": free_storage(), "member_storage": member_storage(),
                      "free_download": free_download(), "member_download": member_download()}}


# ---------- 账号 ----------

@app.post("/api/community/auth/email/start")
def email_start(request: Request, body: Optional[dict] = Body(None)):
    b = body_dict(body)
    email = str(b.get("email") or "").strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 254:
        raise err_invalid("邮箱格式不正确")
    t = now()
    with db() as conn:
        row = conn.execute("SELECT sent_at FROM email_codes WHERE email=?", (email,)).fetchone()
        if row and t - row["sent_at"] < 60:
            raise err_rate("验证码已发送，请 %d 秒后再试" % (60 - (t - row["sent_at"])))
        rate("email_ip:" + client_ip(request), 10, 3600, "发送验证码太频繁，请一小时后再试")
        code = "%06d" % secrets.randbelow(1000000)
        conn.execute("INSERT OR REPLACE INTO email_codes(email, code_hash, sent_at, expires_at, attempts) "
                     "VALUES (?,?,?,?,0)", (email, sha256(email + ":" + code), t, t + CODE_TTL))
    if not smtp_configured():
        log.warning("[dev] 验证码 %s: %s", email, code)
        return {"ok": True, "dev": True}
    try:
        send_mail(email, "Houdini Agent 社区登录验证码",
                  "你的验证码是 %s ，10 分钟内有效。\n如果不是你本人操作，请忽略这封邮件。" % code)
    except Exception as e:                       # noqa: BLE001
        log.error("send mail to %s failed: %s", email, e)
        with db() as conn:
            conn.execute("DELETE FROM email_codes WHERE email=?", (email,))
        raise ApiError(502, "mail_failed", "验证码邮件发送失败，请稍后再试")
    return {"ok": True}


@app.post("/api/community/auth/email/verify")
def email_verify(request: Request, body: Optional[dict] = Body(None)):
    b = body_dict(body)
    email = str(b.get("email") or "").strip().lower()
    code = str(b.get("code") or "").strip()
    rate("verify_ip:" + client_ip(request), 60, 3600)
    with db() as conn:
        row = conn.execute("SELECT * FROM email_codes WHERE email=?", (email,)).fetchone()
        if not row or not row["code_hash"] or row["expires_at"] < now():
            raise err_invalid("验证码已过期，请重新获取")
        if not hmac.compare_digest(row["code_hash"], sha256(email + ":" + code)):
            if row["attempts"] + 1 >= 5:          # 作废（保留 sent_at，60 秒重发限制仍有效）
                conn.execute("UPDATE email_codes SET code_hash='' WHERE email=?", (email,))
                conn.commit()
                raise err_invalid("验证码错误次数过多，请重新获取")
            conn.execute("UPDATE email_codes SET attempts=attempts+1 WHERE email=?", (email,))
            conn.commit()
            raise err_invalid("验证码不正确")
        conn.execute("UPDATE email_codes SET code_hash='' WHERE email=?", (email,))
        u, created = login_user(conn, email=email)
        if u["banned"] and u["deleted"]:
            raise err_invalid("这个账号已注销")
        token = issue_token(conn, u["id"])
        return {"token": token, "user": user_json(u, include_email=True), "created": created}


@app.get("/api/community/auth/github/start")
def github_start(request: Request):
    if not github_configured():
        raise ApiError(503, "github_not_configured", "GitHub 登录未开启")
    state = request.query_params.get("state") or secrets.token_urlsafe(16)
    ret = request.query_params.get("return") or None
    if not STATE_RE.match(state):
        raise err_invalid("state 不合法")
    if ret is not None and not valid_return_url(ret):
        raise err_invalid("return 地址不合法")
    rate("gh_ip:" + client_ip(request), 30, 3600)
    t = now()
    with db() as conn:
        conn.execute("DELETE FROM oauth_states WHERE created_at < ?", (t - OAUTH_TTL,))
        old = conn.execute("SELECT token FROM oauth_states WHERE state=?", (state,)).fetchone()
        if old and old["token"]:
            raise err_invalid("state 已被使用")
        conn.execute("INSERT OR REPLACE INTO oauth_states(state, return_url, created_at) VALUES (?,?,?)",
                     (state, ret, t))
    return _github_redirect(request, state)


def _github_redirect(request, state):
    q = urllib.parse.urlencode({"client_id": _env("HA_GITHUB_CLIENT_ID"), "redirect_uri": github_redirect_uri(request),
                                "state": state, "allow_signup": "true"})
    return RedirectResponse("https://github.com/login/oauth/authorize?" + q, status_code=302)


@app.post("/api/community/auth/github/link")
def github_link(request: Request, body: Optional[dict] = Body(None)):
    """已登录用户绑定 GitHub：返回一个一次性的授权地址（登录 token 不进地址栏）。"""
    if not github_configured():
        raise ApiError(503, "github_not_configured", "GitHub 登录未开启")
    b = body_dict(body)
    ret = b.get("return") or None
    if ret is not None and not valid_return_url(str(ret)):
        raise err_invalid("return 地址不合法")
    with db() as conn:
        u = require_user(conn, request, active=True)
        state = secrets.token_urlsafe(16)
        conn.execute("INSERT INTO oauth_states(state, return_url, created_at, link_user) VALUES (?,?,?,?)",
                     (state, ret, now(), u["id"]))
    return {"url": "/api/community/auth/github/go?state=" + state}


@app.get("/api/community/auth/github/go")
def github_go(request: Request, state: str = ""):
    with db() as conn:
        st = conn.execute("SELECT * FROM oauth_states WHERE state=?", (state,)).fetchone()
    if not st or st["created_at"] < now() - OAUTH_TTL or not st["link_user"]:
        return simple_page("链接已失效 / Link expired", "请回到原页面重新点击绑定 GitHub。/ Go back and try again.", 400)
    return _github_redirect(request, state)


def _github_fail(ret, code, text):
    if ret:
        return RedirectResponse(ret.split("#")[0] + "#error=" + code, status_code=302)
    return simple_page("登录失败", text, 400)


@app.get("/api/community/auth/github/callback")
def github_callback(request: Request):
    if not github_configured():
        raise ApiError(503, "github_not_configured", "GitHub 登录未开启")
    state = request.query_params.get("state", "")
    code = request.query_params.get("code", "")
    with db() as conn:
        st = conn.execute("SELECT * FROM oauth_states WHERE state=?", (state,)).fetchone()
    if not st or st["created_at"] < now() - OAUTH_TTL or st["token"]:
        return simple_page("登录失败", "登录请求已过期，请回到原页面重新登录。", 400)
    ret = st["return_url"]
    if not code:
        return _github_fail(ret, "denied", "已取消 GitHub 授权。")
    try:
        tok = _http_json("https://github.com/login/oauth/access_token",
                         data={"client_id": _env("HA_GITHUB_CLIENT_ID"),
                               "client_secret": _env("HA_GITHUB_CLIENT_SECRET"),
                               "code": code, "redirect_uri": github_redirect_uri(request)})
        access = tok.get("access_token")
        if not access:
            return _github_fail(ret, "github_failed", "GitHub 授权失败，请重试。")
        hdr = {"Authorization": "Bearer " + access, "Accept": "application/vnd.github+json"}
        gu = _http_json("https://api.github.com/user", headers=hdr)
        emails = _http_json("https://api.github.com/user/emails", headers=hdr)
    except Exception as e:                       # noqa: BLE001
        log.error("github oauth failed: %s", e)
        return _github_fail(ret, "github_failed", "连接 GitHub 失败，请稍后重试。")
    email = None
    if isinstance(emails, list):
        prim = [e for e in emails if isinstance(e, dict) and e.get("primary") and e.get("verified")]
        if prim:
            email = str(prim[0].get("email") or "").strip().lower() or None
    gid, login = gu.get("id"), str(gu.get("login") or "")
    if not isinstance(gid, int) or not login:
        return _github_fail(ret, "github_failed", "读取 GitHub 账号信息失败。")
    if st["link_user"]:
        with db() as conn:
            other = conn.execute("SELECT id FROM users WHERE github_id=? AND id<>?", (gid, st["link_user"])).fetchone()
            conn.execute("DELETE FROM oauth_states WHERE state=?", (state,))
            if other:
                return _github_fail(ret, "github_taken", "这个 GitHub 账号已经绑定了另一个社区账号。")
            conn.execute("UPDATE users SET github=?, github_id=? WHERE id=?", (login, gid, st["link_user"]))
            mirror_github_avatar(conn, st["link_user"], gid)
        if ret:
            return RedirectResponse(ret.split("#")[0] + "#linked=github", status_code=302)
        return simple_page("已绑定 GitHub / GitHub linked", "可以回到 Houdini Agent 了。/ You can go back to Houdini Agent.")
    with db() as conn:
        u, created = login_user(conn, email=email, github=login, github_id=gid, default_name=login)
        if u["banned"] and u["deleted"]:
            return _github_fail(ret, "account_deleted", "这个账号已注销。")
        mirror_github_avatar(conn, u["id"], gid)
        token = issue_token(conn, u["id"])
        if ret:
            conn.execute("DELETE FROM oauth_states WHERE state=?", (state,))
        else:
            conn.execute("UPDATE oauth_states SET token=?, user_id=?, created=? WHERE state=?",
                         (token, u["id"], int(created), state))
    if ret:
        return RedirectResponse(ret.split("#")[0] + "#token=" + token + ("&created=1" if created else ""),
                                status_code=302)
    return simple_page("登录成功 / Signed in", "可以回到 Houdini Agent 了。/ You can go back to Houdini Agent.")


@app.get("/api/community/auth/poll")
def auth_poll(state: str = ""):
    with db() as conn:
        conn.execute("DELETE FROM oauth_states WHERE created_at < ?", (now() - OAUTH_TTL,))
        st = conn.execute("SELECT * FROM oauth_states WHERE state=?", (state,)).fetchone()
        if not st or not st["token"]:
            return {"pending": True}
        conn.execute("DELETE FROM oauth_states WHERE state=?", (state,))
        u = conn.execute("SELECT * FROM users WHERE id=?", (st["user_id"],)).fetchone()
        return {"token": st["token"], "user": user_json(u, include_email=True), "created": bool(st["created"])}


@app.get("/api/community/me")
def me_get(request: Request):
    with db() as conn:
        u = require_user(conn, request)
        return dict(user_json(u, include_email=True), quota=quota_json(conn, u))


@app.post("/api/community/me")
def me_set(request: Request, body: Optional[dict] = Body(None)):
    b = body_dict(body)
    name = b.get("name")
    if not isinstance(name, str) or not (2 <= len(name.strip()) <= 32):
        raise err_invalid("昵称需要 2–32 个字符")
    with db() as conn:
        u = require_user(conn, request)
        conn.execute("UPDATE users SET name=? WHERE id=?", (name.strip(), u["id"]))
        return user_json(conn.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone(), include_email=True)


@app.post("/api/community/auth/logout")
def logout(request: Request):
    token = bearer(request)
    with db() as conn:
        if token:
            conn.execute("DELETE FROM tokens WHERE hash=?", (sha256(token),))
    return {"ok": True}


@app.post("/api/community/auth/logout_all")
def logout_all(request: Request):
    """退出所有设备（网页、各台电脑上的 App）。"""
    with db() as conn:
        u = require_user(conn, request)
        conn.execute("DELETE FROM tokens WHERE user_id=?", (u["id"],))
    return {"ok": True}


@app.post("/api/community/me/avatar")
async def avatar_upload(request: Request):
    """上传头像：multipart 字段 file，PNG / JPG / GIF / WebP，≤ 1 MB。"""
    form = await request.form(max_files=1, max_fields=2)
    f = form.get("file")
    if f is None or not hasattr(f, "read"):
        raise err_invalid("缺少图片（字段 file）")
    data = await f.read(AVATAR_MAX + 1)
    with db() as conn:
        u = require_user(conn, request, active=True)
        store_avatar(conn, u["id"], data, custom=True)
        return user_json(conn.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone(), include_email=True)


@app.delete("/api/community/me/avatar")
def avatar_delete(request: Request):
    """去掉自己传的头像：绑定了 GitHub 就换回 GitHub 头像，否则显示首字母。"""
    with db() as conn:
        u = require_user(conn, request)
        clear_avatar(conn, u["id"])
        mirror_github_avatar(conn, u["id"], u["github_id"])
        return user_json(conn.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone(), include_email=True)


@app.post("/api/community/me/unlink_github")
def unlink_github(request: Request):
    with db() as conn:
        u = require_user(conn, request)
        if not u["github_id"]:
            raise err_invalid("没有绑定 GitHub")
        if not u["email"]:
            raise err_invalid("这个账号只能用 GitHub 登录，解绑后将无法登录")
        conn.execute("UPDATE users SET github=NULL, github_id=NULL WHERE id=?", (u["id"],))
        if not u["avatar_custom"]:
            clear_avatar(conn, u["id"])
        return user_json(conn.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone(), include_email=True)


@app.post("/api/community/me/delete")
def account_delete(request: Request, body: Optional[dict] = Body(None)):
    """注销账号：作品下架并删除文件，评论显示"已删除"，点赞 / 反馈 / 举报 / 登录全部清掉，
    邮箱和 GitHub 解除关联（以后用同一邮箱登录会建新账号）。需要 {confirm: 当前昵称}。"""
    b = body_dict(body)
    with db() as conn:
        u = require_user(conn, request)
        if str(b.get("confirm") or "").strip() != u["name"]:
            raise err_invalid("请输入你的昵称确认注销")
        uid = u["id"]
        posts = [r["id"] for r in conn.execute("SELECT id FROM posts WHERE user_id=?", (uid,))]
        t = now()
        conn.execute("UPDATE posts SET status='removed', updated_at=? WHERE user_id=?", (t, uid))
        conn.execute("UPDATE comments SET deleted=1 WHERE user_id=?", (uid,))
        for table in ("likes", "feedback", "reports", "tokens", "dl_usage", "dl_tickets"):
            conn.execute("DELETE FROM %s WHERE user_id=?" % table, (uid,))
        clear_avatar(conn, uid)
        conn.execute("UPDATE users SET email=NULL, github=NULL, github_id=NULL, name=?, banned=1, deleted=1, "
                     "is_admin=0 WHERE id=?", ("已注销用户", uid))
    for pid in posts:
        shutil.rmtree(post_dir(pid), ignore_errors=True)
    return {"ok": True}


@app.get("/api/community/avatars/{uid}")
def avatar_get(uid: int):
    for f in avatar_files(uid):
        if f.is_file():
            return FileResponse(str(f), media_type=CONTENT_TYPES[f.suffix],
                                headers={"Cache-Control": "public, max-age=2592000, immutable"})
    raise err_not_found("头像")


# ---------- 作品 ----------

@app.get("/api/community/posts")
def list_posts(request: Request, tag: str = "", q: str = "", sort: str = "new",
               page: int = 1, per: int = 24, author: str = ""):
    app_filter = request.query_params.get("app", "").strip()
    page = max(1, page)
    per = min(max(1, per), 60)
    where, args = [], []
    with db() as conn:
        viewer = current_user(conn, request)
        if author == "me":
            if viewer is None:
                raise err_unauthorized()
            where.append("p.user_id=? AND p.status='published'")
            args.append(viewer["id"])
        else:
            where.append("p.status='published'")
            if author:
                if not author.isdigit():
                    raise err_invalid("author 参数不正确")
                where.append("p.user_id=?")
                args.append(int(author))
        if app_filter:
            where.append("p.app=?")
            args.append(app_filter)
        if tag:
            where.append("EXISTS (SELECT 1 FROM json_each(p.tags) j WHERE j.value=?)")
            args.append(tag.strip().lower())
        if q.strip():
            like = "%" + q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append("(lower(p.title) LIKE ? ESCAPE '\\' OR lower(p.summary) LIKE ? ESCAPE '\\' "
                         "OR lower(p.tags) LIKE ? ESCAPE '\\' OR lower(u.name) LIKE ? ESCAPE '\\')")
            args += [like] * 4
        order = {"top": "n_likes DESC, p.created_at DESC",
                 "works": "(n_works - n_not_works) DESC, n_works DESC, p.created_at DESC"
                 }.get(sort, "p.created_at DESC")
        wsql = " WHERE " + " AND ".join(where)
        total = conn.execute("SELECT COUNT(*) FROM posts p JOIN users u ON u.id=p.user_id" + wsql,
                             args).fetchone()[0]
        rows = conn.execute(POST_SELECT + wsql + " ORDER BY " + order + ", p.id DESC LIMIT ? OFFSET ?",
                            args + [per, (page - 1) * per]).fetchall()
        liked, fbs = set(), {}
        if viewer is not None and rows:
            ids = [r["id"] for r in rows]
            ph = ",".join("?" * len(ids))
            liked = {r[0] for r in conn.execute("SELECT post_id FROM likes WHERE user_id=? AND post_id IN (%s)" % ph,
                                                [viewer["id"]] + ids)}
            fbs = {r[0]: bool(r[1]) for r in conn.execute(
                "SELECT post_id, works FROM feedback WHERE user_id=? AND post_id IN (%s)" % ph, [viewer["id"]] + ids)}
        items = [post_json(conn, r, viewer, liked=r["id"] in liked, my_fb=fbs.get(r["id"])) for r in rows]
        return {"items": items, "total": total, "page": page, "per": per}


@app.get("/api/community/posts/{post_id}")
def get_post(post_id: str, request: Request):
    with db() as conn:
        viewer = current_user(conn, request)
        r = visible_post(conn, post_id, viewer)
        return post_json(conn, r, viewer)


@app.post("/api/community/posts")
async def create_post(request: Request):
    with db() as conn:
        u = require_user(conn, request, active=True)
    rate("publish:%d" % u["id"], 20, 3600, "发布太频繁，请稍后再试")
    precheck_room(request, u["id"])
    meta_raw, zip_path = await read_post_form(request)
    try:
        return await run_in_threadpool(_create_post, u["id"], meta_raw, zip_path)
    finally:
        if zip_path is not None:
            zip_path.unlink(missing_ok=True)


def room_for(conn, uid, exclude_post=None):
    """账号剩余作品空间（字节）；管理员不限，返回 None。"""
    u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if u["is_admin"]:
        return None
    return storage_limit(u) - storage_used(conn, uid, exclude_post)


def precheck_room(request, uid, exclude_post=None):
    try:
        clen = int(request.headers.get("content-length", "0") or 0)
    except ValueError:
        return
    with db() as conn:
        room = room_for(conn, uid, exclude_post)
    if room is not None and clen > room + 64 * 1024:
        raise err_quota("quota_storage", "作品空间不够：上传的作品包有 %s，账号剩余 %s" % (
            fmt_mb(clen), fmt_mb(max(0, room))))


def _create_post(uid, meta_raw, zip_path):
    meta = validate_meta(meta_raw)
    if zip_path is None:
        raise err_invalid("缺少作品包（字段 bundle）")
    with db() as conn:
        pid = new_post_id(conn)
        room = room_for(conn, uid)
    cover, files, size = install_bundle(pid, zip_path, room)
    try:
        with db() as conn:
            u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            t = now()
            conn.execute("INSERT INTO posts(id, user_id, title, summary, tags, app, app_version, agent_version, "
                         "provenance, cover, status, bytes, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (pid, uid, meta["title"], meta["summary"], meta["tags"], meta["app"], meta["app_version"],
                          meta["agent_version"], meta["provenance"], cover, "published", size, t, t))
            sync_files(conn, pid, files)
            return {"post": post_json(conn, load_post(conn, pid), u)}
    except BaseException:
        shutil.rmtree(post_dir(pid), ignore_errors=True)
        raise


@app.put("/api/community/posts/{post_id}")
async def update_post(post_id: str, request: Request):
    with db() as conn:
        u = require_user(conn, request, active=True)
        r = load_post(conn, post_id)
        if r is None or r["status"] == "removed":
            raise err_not_found("作品")
        if r["user_id"] != u["id"]:
            raise err_forbidden("只有作者可以修改作品")
    rate("publish:%d" % u["id"], 20, 3600, "更新太频繁，请稍后再试")
    precheck_room(request, u["id"], post_id)
    meta_raw, zip_path = await read_post_form(request)
    try:
        return await run_in_threadpool(_update_post, u["id"], post_id, meta_raw, zip_path)
    finally:
        if zip_path is not None:
            zip_path.unlink(missing_ok=True)


def _update_post(uid, post_id, meta_raw, zip_path):
    with db() as conn:
        r = load_post(conn, post_id)
    meta = validate_meta(meta_raw, partial_base=r)
    if zip_path is None:
        meta.pop("provenance", None)             # 出处只随作品包一起更新
    cover = files = size = None
    if zip_path is not None:
        with db() as conn:
            room = room_for(conn, uid, post_id)
        cover, files, size = install_bundle(post_id, zip_path, room)
    with db() as conn:
        u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        sets = dict(meta)
        sets["updated_at"] = now()
        if zip_path is not None:
            sets["cover"] = cover
            sets["bytes"] = size
            sync_files(conn, post_id, files)
        conn.execute("UPDATE posts SET %s WHERE id=?" % ", ".join("%s=?" % k for k in sets),
                     list(sets.values()) + [post_id])
        return {"post": post_json(conn, load_post(conn, post_id), u)}


@app.delete("/api/community/posts/{post_id}")
def delete_post(post_id: str, request: Request):
    with db() as conn:
        u = require_user(conn, request)
        r = load_post(conn, post_id)
        if r is None or r["status"] == "removed":
            raise err_not_found("作品")
        if not can_manage(r, u):
            raise err_forbidden()
        conn.execute("UPDATE posts SET status='removed', updated_at=? WHERE id=?", (now(), post_id))
        resolve_reports(conn, "post", post_id)
    shutil.rmtree(post_dir(post_id), ignore_errors=True)
    return {"ok": True}


@app.post("/api/community/posts/{post_id}/like")
def like_post(post_id: str, request: Request):
    with db() as conn:
        u = require_user(conn, request, active=True)
        visible_post(conn, post_id, u)
        if conn.execute("DELETE FROM likes WHERE post_id=? AND user_id=?", (post_id, u["id"])).rowcount:
            liked = False
        else:
            conn.execute("INSERT INTO likes(post_id, user_id, created_at) VALUES (?,?,?)", (post_id, u["id"], now()))
            liked = True
        n = conn.execute("SELECT COUNT(*) FROM likes WHERE post_id=?", (post_id,)).fetchone()[0]
        return {"liked": liked, "likes": n}


@app.post("/api/community/posts/{post_id}/feedback")
def feedback_post(post_id: str, request: Request, body: Optional[dict] = Body(None)):
    b = body_dict(body)
    if "works" not in b or b["works"] not in (True, False, None):
        raise err_invalid("works 只能是 true / false / null")
    works = b["works"]
    with db() as conn:
        u = require_user(conn, request, active=True)
        visible_post(conn, post_id, u)
        if works is None:
            conn.execute("DELETE FROM feedback WHERE post_id=? AND user_id=?", (post_id, u["id"]))
        else:
            conn.execute("INSERT INTO feedback(post_id, user_id, works, created_at) VALUES (?,?,?,?) "
                         "ON CONFLICT(post_id, user_id) DO UPDATE SET works=excluded.works",
                         (post_id, u["id"], int(works), now()))
        c = conn.execute("SELECT SUM(works=1), SUM(works=0) FROM feedback WHERE post_id=?", (post_id,)).fetchone()
        return {"works": c[0] or 0, "not_works": c[1] or 0, "my_feedback": works}


TICKET_TTL = 3600


def charge_download(conn, u, post_row, f):
    """计入下载额度；不够时抛 quota_download。作者本人、管理员、同月重复下载不计。"""
    if u["id"] == post_row["user_id"] or u["is_admin"]:
        return
    month = month_key()
    if conn.execute("SELECT 1 FROM dl_usage WHERE user_id=? AND month=? AND post_id=? AND name=?",
                    (u["id"], month, post_row["id"], f["name"])).fetchone():
        return
    size = f["size"]
    free_left = max(0, download_limit(u) - download_used(conn, u["id"], month))
    from_credit = max(0, size - free_left)
    if from_credit > (u["dl_credit"] or 0):
        raise err_quota("quota_download", "本月下载额度不够：这个文件 %s，本月还剩 %s%s，%s 重置" % (
            fmt_mb(size), fmt_mb(free_left),
            "（流量包余额 %s）" % fmt_mb(u["dl_credit"]) if u["dl_credit"] else "",
            "%d 月 %d 日" % time.gmtime(month_reset() + BJ)[1:3]))
    conn.execute("INSERT INTO dl_usage(user_id, month, post_id, name, bytes, from_credit, created_at) "
                 "VALUES (?,?,?,?,?,?,?)", (u["id"], month, post_row["id"], f["name"], size, from_credit, now()))
    if from_credit:
        conn.execute("UPDATE users SET dl_credit=dl_credit-? WHERE id=?", (from_credit, u["id"]))


@app.post("/api/community/posts/{post_id}/files/{name}/download")
def download_ticket(post_id: str, name: str, request: Request):
    """下载需要登录：计入额度后发一个 1 小时内有效的取件链接（浏览器直接打开，支持断点续传）。"""
    with db() as conn:
        u = require_user(conn, request, active=True)
        r = visible_post(conn, post_id, u)
        f = conn.execute("SELECT * FROM post_files WHERE post_id=? AND name=?", (post_id, name)).fetchone()
        if f is None or not (post_dir(post_id) / "files" / name).is_file():
            raise err_not_found("文件")
        charge_download(conn, u, r, f)
        t = now()
        key = "u%d|%s|%s" % (u["id"], post_id, name)
        hit = conn.execute("SELECT ts FROM dl_hits WHERE key=?", (key,)).fetchone()
        if hit is None or hit["ts"] <= t - 3600:
            conn.execute("INSERT OR REPLACE INTO dl_hits(key, ts) VALUES (?,?)", (key, t))
            conn.execute("UPDATE post_files SET downloads=downloads+1 WHERE post_id=? AND name=?", (post_id, name))
        token = secrets.token_urlsafe(24)
        conn.execute("INSERT INTO dl_tickets(token, user_id, post_id, name, expires_at) VALUES (?,?,?,?,?)",
                     (token, u["id"], post_id, name, t + TICKET_TTL))
        if random.random() < 0.05:
            conn.execute("DELETE FROM dl_tickets WHERE expires_at <= ?", (t,))
            conn.execute("DELETE FROM dl_hits WHERE ts <= ?", (t - 3600,))
        u2 = conn.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()
        return {"url": "/api/community/dl/" + token, "quota": quota_json(conn, u2)}


@app.api_route("/api/community/dl/{token}", methods=["GET", "HEAD"])
def download_file(token: str):
    with db() as conn:
        tk = conn.execute("SELECT * FROM dl_tickets WHERE token=? AND expires_at>?", (token, now())).fetchone()
        r = load_post(conn, tk["post_id"]) if tk else None
    if tk is None or r is None or r["status"] != "published":
        raise ApiError(410, "expired", "下载链接已失效，请回到作品页重新下载")
    base = (post_dir(tk["post_id"]) / "files").resolve()
    path = base / tk["name"]
    if not path.is_file() or path.resolve().parent != base:
        raise err_not_found("文件")
    return FileResponse(path, media_type="application/octet-stream", filename=tk["name"],
                        content_disposition_type="attachment", headers={"Cache-Control": "no-store"})


@app.post("/api/community/posts/{post_id}/report")
def report_post(post_id: str, request: Request, body: Optional[dict] = Body(None)):
    reason = _reason(body)
    with db() as conn:
        u = require_user(conn, request, active=True)
        visible_post(conn, post_id, u)
        conn.execute("INSERT OR IGNORE INTO reports(kind, target_id, user_id, reason, created_at) VALUES (?,?,?,?,?)",
                     ("post", post_id, u["id"], reason, now()))
    return {"ok": True}


def _reason(body):
    reason = body_dict(body).get("reason") or ""
    if not isinstance(reason, str) or len(reason) > 500:
        raise err_invalid("举报理由不能超过 500 字")
    return reason.strip()


# ---------- 作品内容 /c/ ----------

def _serve_site_file(post_id, rel):
    base = (post_dir(post_id) / "site").resolve()
    if not rel or rel.endswith("/"):
        rel += "index.html"
    try:
        target = (base / rel).resolve()
        target.relative_to(base)
    except (ValueError, OSError):
        raise err_not_found("文件")
    if target.is_dir():
        target = target / "index.html"
    if not target.is_file():
        raise err_not_found("文件")
    ctype = CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
    return FileResponse(target, media_type=ctype, content_disposition_type="inline",
                        headers={"Cache-Control": "no-cache"})


@app.api_route("/c/{post_id}/{rel:path}", methods=["GET", "HEAD"])
def serve_content(post_id: str, rel: str):
    with db() as conn:
        r = load_post(conn, post_id)
    if r is None or r["status"] != "published":
        raise err_not_found("作品")
    return _serve_site_file(post_id, rel)


@app.get("/c/{post_id}")
def serve_content_root(post_id: str):
    return RedirectResponse("/c/%s/" % post_id, status_code=301)


# ---------- 评论 ----------

def comment_json(c):
    deleted = bool(c["deleted"])
    return {
        "id": c["id"], "post_id": c["post_id"], "parent_id": c["parent_id"],
        "author": None if deleted else {"id": c["user_id"], "name": c["a_name"], "avatar": c["a_avatar"] or ""},
        "body": "" if deleted else c["body"], "created_at": c["created_at"], "deleted": deleted,
    }


COMMENT_SELECT = ("SELECT c.*, u.name AS a_name, u.avatar AS a_avatar FROM comments c "
                  "JOIN users u ON u.id=c.user_id ")


@app.get("/api/community/posts/{post_id}/comments")
def list_comments(post_id: str, request: Request):
    with db() as conn:
        visible_post(conn, post_id, current_user(conn, request))
        rows = conn.execute(COMMENT_SELECT + "WHERE c.post_id=? ORDER BY c.created_at, c.id", (post_id,))
        return {"items": [comment_json(c) for c in rows]}


@app.post("/api/community/posts/{post_id}/comments")
def add_comment(post_id: str, request: Request, body: Optional[dict] = Body(None)):
    b = body_dict(body)
    text = b.get("body")
    if not isinstance(text, str) or not text.strip():
        raise err_invalid("评论内容不能为空")
    text = text.strip()
    if len(text) > 2000:
        raise err_invalid("评论不能超过 2000 字")
    parent_id = b.get("parent_id")
    with db() as conn:
        u = require_user(conn, request, active=True)
        visible_post(conn, post_id, u)
        if parent_id is not None:
            if not isinstance(parent_id, int) or isinstance(parent_id, bool):
                raise err_invalid("parent_id 不正确")
            parent = conn.execute("SELECT id, parent_id FROM comments WHERE id=? AND post_id=?",
                                  (parent_id, post_id)).fetchone()
            if parent is None:
                raise err_not_found("要回复的评论")
            parent_id = parent["parent_id"] or parent["id"]   # 只有一层回复
        rate("comment:%d" % u["id"], 5, 60, "评论太频繁，请一分钟后再试")
        cid = conn.execute("INSERT INTO comments(post_id, parent_id, user_id, body, created_at) VALUES (?,?,?,?,?)",
                           (post_id, parent_id, u["id"], text, now())).lastrowid
        return {"comment": comment_json(conn.execute(COMMENT_SELECT + "WHERE c.id=?", (cid,)).fetchone())}


@app.delete("/api/community/comments/{cid}")
def delete_comment(cid: int, request: Request):
    with db() as conn:
        u = require_user(conn, request)
        c = conn.execute("SELECT c.*, p.user_id AS post_owner FROM comments c JOIN posts p ON p.id=c.post_id "
                         "WHERE c.id=?", (cid,)).fetchone()
        if c is None or c["deleted"]:
            raise err_not_found("评论")
        if u["id"] not in (c["user_id"], c["post_owner"]) and not u["is_admin"]:
            raise err_forbidden()
        conn.execute("UPDATE comments SET deleted=1 WHERE id=?", (cid,))
        resolve_reports(conn, "comment", cid)
    return {"ok": True}


@app.post("/api/community/comments/{cid}/report")
def report_comment(cid: int, request: Request, body: Optional[dict] = Body(None)):
    reason = _reason(body)
    with db() as conn:
        u = require_user(conn, request, active=True)
        c = conn.execute("SELECT * FROM comments WHERE id=? AND deleted=0", (cid,)).fetchone()
        if c is None:
            raise err_not_found("评论")
        visible_post(conn, c["post_id"], u)
        conn.execute("INSERT OR IGNORE INTO reports(kind, target_id, user_id, reason, created_at) VALUES (?,?,?,?,?)",
                     ("comment", str(cid), u["id"], reason, now()))
    return {"ok": True}


# ---------- 管理 ----------

@app.get("/api/community/admin/queue")
def admin_queue(request: Request):
    with db() as conn:
        require_admin(conn, request)
        reports = []
        for rp in conn.execute("SELECT r.*, u.name AS a_name, u.avatar AS a_avatar FROM reports r "
                               "JOIN users u ON u.id=r.user_id WHERE r.status='open' ORDER BY r.created_at"):
            if rp["kind"] == "post":
                p = load_post(conn, rp["target_id"])
                target = None if p is None else {"id": p["id"], "title": p["title"], "status": p["status"],
                                                 "author": {"id": p["user_id"], "name": p["a_name"],
                                                            "avatar": p["a_avatar"] or ""}}
            else:
                c = conn.execute(COMMENT_SELECT + "WHERE c.id=?", (int(rp["target_id"]),)).fetchone()
                target = None if c is None else dict(comment_json(c), body=c["body"],
                                                     author={"id": c["user_id"], "name": c["a_name"],
                                                             "avatar": c["a_avatar"] or ""})
            reports.append({"id": rp["id"], "kind": rp["kind"], "target": target, "reason": rp["reason"],
                            "reporter": {"id": rp["user_id"], "name": rp["a_name"], "avatar": rp["a_avatar"] or ""},
                            "created_at": rp["created_at"]})
        return {"reports": reports}


def _admin_post(conn, request, post_id):
    admin = require_admin(conn, request)
    r = load_post(conn, post_id)
    if r is None:
        raise err_not_found("作品")
    return admin, r


@app.post("/api/community/admin/posts/{post_id}/remove")
def admin_remove(post_id: str, request: Request):
    with db() as conn:
        admin, r = _admin_post(conn, request, post_id)
        conn.execute("UPDATE posts SET status='removed' WHERE id=?", (post_id,))
        resolve_reports(conn, "post", post_id)
        return {"post": post_json(conn, load_post(conn, post_id), admin)}


@app.post("/api/community/admin/comments/{cid}/remove")
def admin_remove_comment(cid: int, request: Request):
    with db() as conn:
        require_admin(conn, request)
        if not conn.execute("UPDATE comments SET deleted=1 WHERE id=?", (cid,)).rowcount:
            raise err_not_found("评论")
        resolve_reports(conn, "comment", cid)
    return {"ok": True}


@app.post("/api/community/admin/reports/{rid}/dismiss")
def admin_dismiss(rid: int, request: Request):
    with db() as conn:
        require_admin(conn, request)
        if not conn.execute("UPDATE reports SET status='dismissed' WHERE id=?", (rid,)).rowcount:
            raise err_not_found("举报")
    return {"ok": True}


@app.get("/api/community/admin/users/{uid}")
def admin_user(uid: int, request: Request):
    with db() as conn:
        require_admin(conn, request)
        u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if u is None:
            raise err_not_found("用户")
        n = conn.execute("SELECT COUNT(*) FROM posts WHERE user_id=? AND status='published'", (uid,)).fetchone()[0]
        return {"user": dict(user_json(u, include_email=True), posts=n), "quota": quota_json(conn, u)}


def _mb_arg(b, key, lo, hi):
    v = b.get(key)
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not (lo <= v <= hi):
        raise err_invalid("%s 需要 %s 到 %s 之间的数字（MB）" % (key, lo, hi))
    return int(v * MB)


@app.post("/api/community/admin/users/{uid}/plan")
def admin_plan(uid: int, request: Request, body: Optional[dict] = Body(None)):
    """{plan: "member"|"free", days: 会员天数（0 = 不过期）, extra_storage_mb: 永久加购空间（设为该值）,
    add_credit_mb: 往下载流量包里加（可为负，余额不低于 0）}；字段都可省。"""
    b = body_dict(body)
    sets = {}
    if "plan" in b:
        if b["plan"] not in ("member", "free"):
            raise err_invalid("plan 只能是 member / free")
        days = b.get("days", 0)
        if not isinstance(days, int) or isinstance(days, bool) or not (0 <= days <= 3650):
            raise err_invalid("days 需要 0–3650 的整数")
        sets["plan"] = b["plan"]
        sets["plan_until"] = (now() + days * DAY) if (b["plan"] == "member" and days) else 0
    if "extra_storage_mb" in b:
        sets["extra_storage"] = _mb_arg(b, "extra_storage_mb", 0, 10 * 1024 * 1024)
    add = _mb_arg(b, "add_credit_mb", -10 * 1024 * 1024, 10 * 1024 * 1024) if "add_credit_mb" in b else 0
    with db() as conn:
        require_admin(conn, request)
        u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if u is None:
            raise err_not_found("用户")
        if sets:
            conn.execute("UPDATE users SET %s WHERE id=?" % ", ".join("%s=?" % k for k in sets),
                         list(sets.values()) + [uid])
        if add:
            conn.execute("UPDATE users SET dl_credit=MAX(0, dl_credit+?) WHERE id=?", (add, uid))
        u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        return {"user": user_json(u, include_email=True), "quota": quota_json(conn, u)}


@app.post("/api/community/admin/users/{uid}/ban")
def admin_ban(uid: int, request: Request, body: Optional[dict] = Body(None)):
    b = body_dict(body)
    if not isinstance(b.get("banned"), bool):
        raise err_invalid("banned 只能是 true / false")
    with db() as conn:
        admin = require_admin(conn, request)
        u = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if u is None:
            raise err_not_found("用户")
        if u["id"] == admin["id"] and b["banned"]:
            raise err_invalid("不能封禁自己")
        conn.execute("UPDATE users SET banned=? WHERE id=?", (int(b["banned"]), uid))
        if b["banned"]:
            conn.execute("UPDATE posts SET status='removed' WHERE user_id=? AND status='published'",
                         (uid,))
        return {"user": user_json(conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())}
