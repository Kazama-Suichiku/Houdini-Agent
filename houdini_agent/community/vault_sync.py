# -*- coding: utf-8 -*-
"""连接器凭据跟着社区账号走：换电脑、重装后登录账号，远程连接器的授权和插件 key 自动回来。

服务端是社区后端的凭据保险库（接口见私有仓库 API.md「连接器凭据」）。分工：
- 远程连接器 OAuth：本机浏览器登录拿到 token 后，整条记录（含 refresh token）交给账号，
  本机只留 client 注册信息和短期 access token；过期时向账号要新的（服务器代为刷新）。
  没登录社区账号时退回纯本机：refresh token 存本机、本机自己刷新。
- 插件 key：本机运行的连接器要用原值，所以账号和本机各存一份（本机用 secret_store / DPAPI）。
  填写 / 清空时推给账号；登录（含每次启动校验登录）时合并：账号里有的覆盖本机，本机独有的推上去。
- 退出社区账号：清掉本机里来自账号的凭据（OAuth token 和同步过的插件 key），本机回到“未授权”。
网络请求都不在 UI 线程里做；查询账号清单只读缓存，过期时后台刷新。
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Dict, List, Optional

from houdini_agent.utils import secret_store

TTL = 120.0
META_NS = "vault_sync"
PLUGIN_NS = "plugin:"
OAUTH_NS = "mcp_oauth"

_lock = threading.Lock()
_state = {"listing": None, "time": 0.0, "error": "", "busy": False}
_listeners: List[Callable[[], None]] = []


def _client():
    from houdini_agent.community import client
    return client


def active() -> bool:
    return _client().is_logged_in()


def on_change(fn: Callable[[], None]) -> None:
    """账号凭据同步完 / 退出后回调（UI 刷新连接器状态）。"""
    if fn not in _listeners:
        _listeners.append(fn)


def _changed() -> None:
    from houdini_agent import plugins
    plugins.bump()
    for fn in list(_listeners):
        try:
            fn()
        except Exception as e:
            print("[vault] 通知失败: %s" % e)


def run_bg(fn: Callable[[], object], name: str = "vault") -> None:
    """后台执行（测试里会替换成同步执行）。"""
    def go():
        try:
            fn()
        except Exception as e:
            print("[vault] %s 失败: %s" % (name, e))
    threading.Thread(target=go, name=name, daemon=True).start()


# ─────────────────────────── 账号清单 ───────────────────────────

def _canon(url: str) -> str:
    from houdini_agent.core import mcp_oauth
    return mcp_oauth.canonical(url)


def refresh_listing() -> Optional[dict]:
    """同步读一次账号清单（后台线程里调）。"""
    if not active():
        return None
    c = _client()
    try:
        d = c.connectors_list()
    except c.CommunityError as e:
        with _lock:
            _state["error"] = str(e)
        return None
    lst = {"oauth": {_canon(i.get("url", "")) for i in d.get("oauth") or [] if i.get("url")},
           "inputs": {str(i.get("plugin")): list(i.get("keys") or []) for i in d.get("inputs") or []}}
    with _lock:
        _state.update(listing=lst, time=time.time(), error="")
    return lst


def listing() -> Optional[dict]:
    """缓存的账号清单（不等网络）；没登录返回 None。过期时后台刷新，刷新完通知界面。"""
    if not active():
        return None
    with _lock:
        lst, age, busy = _state["listing"], time.time() - _state["time"], _state["busy"]
        stale = age > TTL and not busy
        if stale:
            _state["busy"] = True
    if stale:
        def go():
            try:
                before = listing_snapshot()
                after = refresh_listing()
                if after is not None and after != before:
                    for fn in list(_listeners):
                        fn()
            finally:
                with _lock:
                    _state["busy"] = False
        run_bg(go, "vault-listing")
    return lst


def listing_snapshot() -> Optional[dict]:
    with _lock:
        return _state["listing"]


def account_state(url: str = "", plugin: str = "") -> str:
    """"authorized"：账号里有这个连接器的授权 / 这个插件的 key；"none"：账号里没有；
    ""：没登录社区账号或还没读到账号清单。"""
    lst = listing()
    if lst is None:
        return ""
    if url:
        return "authorized" if _canon(url) in lst["oauth"] else "none"
    return "authorized" if lst["inputs"].get(plugin) else "none"


# ─────────────────────────── OAuth ───────────────────────────

def push_oauth(url: str, rec: dict) -> bool:
    """把本机刚拿到的授权交给账号。成功返回 True（调用方随后删掉本机的 refresh token）。"""
    if not active():
        return False
    c = _client()
    record = {k: rec.get(k) for k in ("client_id", "client_secret", "token_endpoint", "issuer", "resource",
                                      "refresh_token", "access_token", "expires_at") if rec.get(k)}
    if rec.get("scope"):
        record["scopes"] = rec["scope"]
    if rec.get("client_secret"):
        record["token_auth"] = rec.get("auth_method") or "client_secret_post"
    try:
        c.connector_oauth_put(url, record)
    except c.CommunityError as e:
        print("[vault] 授权没能存到账号（%s），先只存本机" % e)
        return False
    with _lock:
        if _state["listing"] is not None:
            _state["listing"]["oauth"].add(_canon(url))
    return True


def fetch_token(url: str, force: bool = False) -> Optional[dict]:
    """向账号要 access token：{access_token, expires_at}；账号里没有 / 需要重新授权 / 网络不通返回 None。"""
    if not active():
        return None
    c = _client()
    try:
        return c.connector_oauth_token(url, force=force)
    except c.CommunityError as e:
        if e.status in (404, 409):
            with _lock:
                if _state["listing"] is not None:
                    _state["listing"]["oauth"].discard(_canon(url))
        else:
            print("[vault] 没能从账号拿到 %s 的授权: %s" % (_canon(url), e))
        return None


def drop_oauth(url: str) -> None:
    """用户在本机断开（退出）一个连接器：账号里的授权一起删。"""
    if not active():
        return
    with _lock:
        if _state["listing"] is not None:
            _state["listing"]["oauth"].discard(_canon(url))
    c = _client()
    run_bg(lambda: c.connector_oauth_delete(url), "vault-oauth-delete")


# ─────────────────────────── 插件 key ───────────────────────────

def _synced_plugins() -> set:
    return set(secret_store.get(META_NS, "plugins") or [])


def _mark_synced(pids) -> None:
    secret_store.put(META_NS, "plugins", sorted(set(pids)))


def push_inputs(pid: str, values: Dict[str, Optional[str]]) -> None:
    """本机改了插件 key（None = 清掉）：推给账号。"""
    if not active() or not values:
        return
    c = _client()

    def go():
        res = c.connector_inputs_put(pid, values)
        keys = list(res.get("keys") or [])
        with _lock:
            if _state["listing"] is not None:
                if keys:
                    _state["listing"]["inputs"][pid] = keys
                else:
                    _state["listing"]["inputs"].pop(pid, None)
        _mark_synced(_synced_plugins() | {pid})
    run_bg(go, "vault-inputs")


# ─────────────────────────── 登录 / 退出 ───────────────────────────

def sync_all() -> dict:
    """登录后（以及启动时校验登录后）做一次完整同步。返回统计，测试和日志用。"""
    if not active():
        return {}
    c = _client()
    from houdini_agent.core import mcp_oauth
    stats = {"oauth_up": 0, "inputs_down": 0, "inputs_up": 0}
    # 1) 本机独有的 OAuth 授权（没登录时拿到的）交给账号
    for key, rec in (secret_store.get_all(OAUTH_NS) or {}).items():
        if isinstance(rec, dict) and rec.get("refresh_token") and push_oauth(key, rec):
            mcp_oauth.drop_refresh_token(key)
            stats["oauth_up"] += 1
    # 2) 插件 key：账号覆盖本机，本机独有的推上去
    remote = c.connector_inputs()
    for pid, vals in remote.items():
        ns = PLUGIN_NS + pid
        if vals and secret_store.get_all(ns) != vals:
            secret_store.update(ns, {k: v for k, v in vals.items()})
            stats["inputs_down"] += 1
    for ns in secret_store.namespaces(PLUGIN_NS):
        pid = ns[len(PLUGIN_NS):]
        local = secret_store.get_all(ns)
        extra = {k: v for k, v in local.items() if k not in (remote.get(pid) or {}) and v}
        if extra:
            c.connector_inputs_put(pid, extra)
            stats["inputs_up"] += 1
    _mark_synced(set(remote) | {ns[len(PLUGIN_NS):] for ns in secret_store.namespaces(PLUGIN_NS)})
    refresh_listing()
    _changed()
    print("[vault] 账号凭据已同步: %s" % stats)
    return stats


def after_login() -> None:
    with _lock:
        _state.update(listing=None, time=0.0)
    run_bg(sync_all, "vault-sync")


def after_logout() -> None:
    """退出社区账号：本机里来自账号的凭据清掉（账号里的不动，下次登录再回来）。"""
    from houdini_agent.core import mcp_oauth
    for key, rec in (secret_store.get_all(OAUTH_NS) or {}).items():
        if isinstance(rec, dict) and not rec.get("refresh_token") and rec.get("access_token"):
            mcp_oauth.logout(key, local_only=True)
    for pid in _synced_plugins():
        secret_store.drop(PLUGIN_NS + pid)
    secret_store.drop(META_NS)
    with _lock:
        _state.update(listing=None, time=0.0, error="")
    _changed()
