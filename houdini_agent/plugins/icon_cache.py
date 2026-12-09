# -*- coding: utf-8 -*-
"""插件 / 连接器图标。

- ``brand:<名字>``：随程序打包的官方 logo（本目录 icons/<名字>.webp，来源见 icons/SOURCES.md），离线可用。
- ``https://…``：MCP Registry 长尾条目的图标，按顺序是条目自带的 icons、GitHub 仓库所有者头像、网站 favicon。
  运行时取第一个能用的，存进 <用户数据>/icon_cache/，之后从缓存读；取不到的记下来，一周内不再试。
- 都没有时界面用通用图标（lucide 图标或首字母）。

``uri()`` 只读本地（打包的或缓存的），不联网，返回 file:/// 地址（界面本身从 file:// 加载，目录上千条时
不必把图片塞进每次的列表数据）；联网由 ``warm()`` / ``warm_bg()`` 在后台线程里做。
"""

from __future__ import annotations

import concurrent.futures as cf
import hashlib
import json
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from houdini_agent.utils.app_dirs import data_path

ICONS = Path(__file__).resolve().parent / "icons"
MAX_BYTES = 256 * 1024
FAIL_TTL = 7 * 86400
TIMEOUT = 6

_lock = threading.Lock()
_index: Dict[str, dict] = {}
_loaded = [False]
_pending: set = set()
_listeners: List[Callable[[], None]] = []


def on_change(cb: Callable[[], None]) -> None:
    """新图标进了缓存时回调（在后台线程里）。"""
    if cb not in _listeners:
        _listeners.append(cb)


def cache_dir() -> Path:
    return data_path("icon_cache")


def _index_file() -> Path:
    return cache_dir() / "index.json"


def _load() -> None:
    if _loaded[0]:
        return
    _loaded[0] = True
    try:
        data = json.loads(_index_file().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            _index.update({k: v for k, v in data.items() if isinstance(v, dict)})
    except Exception:
        pass


def _save() -> None:
    try:
        cache_dir().mkdir(parents=True, exist_ok=True)
        _index_file().write_text(json.dumps(_index, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _mime(b: bytes) -> str:
    if b.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if b.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if b.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "image/webp"
    if b.startswith(b"\x00\x00\x01\x00"):
        return "image/x-icon"
    head = b[:1024].lstrip().lower()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head):
        return "image/svg+xml"
    return ""


_EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp",
        "image/x-icon": ".ico", "image/svg+xml": ".svg"}


def brand_uri(name: str) -> str:
    f = ICONS / (name + ".webp")
    if not name or "/" in name or "\\" in name or not f.is_file():
        return ""
    return f.as_uri()


def _cached(url: str) -> str:
    rec = _index.get(url)
    if not rec or not rec.get("file"):
        return ""
    f = cache_dir() / rec["file"]
    return f.as_uri() if f.is_file() else ""


def uri(icon, alts: Iterable[str] = ()) -> str:
    """界面直接能用的图标：file:/// 地址、data URI、``lucide:<名字>`` 或空串（通用图标）。不联网。"""
    ic = str(icon or "").strip()
    if ic.startswith("brand:"):
        return brand_uri(ic[6:])
    if ic.startswith(("lucide:", "data:image/")):
        return ic
    urls = [u for u in [ic, *alts] if str(u).startswith("https://")]
    if not urls:
        return ""
    with _lock:
        _load()
        for u in urls:
            got = _cached(u)
            if got:
                return got
        want = any(_want(u) for u in urls)
    if want:
        warm_bg([urls])
    return ""


def _fetch(url: str) -> Optional[tuple]:
    from houdini_agent.core import mcp_oauth
    req = urllib.request.Request(url, headers={"User-Agent": mcp_oauth.user_agent(), "Accept": "image/*"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        if not str(r.geturl()).startswith("https://"):
            return None
        b = r.read(MAX_BYTES + 1)
    mime = _mime(b) if 0 < len(b) <= MAX_BYTES else ""
    return (mime, b) if mime else None


def _want(url: str) -> bool:
    rec = _index.get(url)
    return rec is None or (not rec.get("file") and time.time() - float(rec.get("at") or 0) > FAIL_TTL)


def _warm_one(urls: List[str]) -> None:
    for u in urls:
        with _lock:
            if _cached(u):
                return
            if not _want(u):
                continue
        try:
            got = _fetch(u)
        except Exception:
            got = None
        with _lock:
            if got:
                name = hashlib.sha1(u.encode("utf-8")).hexdigest()[:20] + _EXT[got[0]]
                try:
                    cache_dir().mkdir(parents=True, exist_ok=True)
                    (cache_dir() / name).write_bytes(got[1])
                    _index[u] = {"file": name, "mime": got[0], "at": time.time()}
                    return
                except OSError:
                    pass
            _index[u] = {"file": "", "at": time.time()}


def warm(entries: Iterable[List[str]]) -> bool:
    """每项是一个条目的候选地址（按优先级）；没缓存的并发去取，取完写索引。返回有没有新取到的。会联网，别在界面线程调。"""
    with _lock:
        _load()
        todo = [[u for u in urls if u.startswith("https://")] for urls in entries]
        todo = [urls for urls in todo if urls and not any(_cached(u) for u in urls) and any(_want(u) for u in urls)]
    if not todo:
        return False
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(_warm_one, todo))
    with _lock:
        _save()
        return any(_cached(u) for urls in todo for u in urls)


def warm_bg(entries: Iterable[List[str]]) -> None:
    """后台取；取到新图标就通知 on_change 的回调（界面据此重新读插件列表）。同一组地址同时只取一次。"""
    with _lock:
        todo = [list(urls) for urls in entries if urls and tuple(urls) not in _pending]
        _pending.update(tuple(urls) for urls in todo)
    if not todo:
        return

    def run() -> None:
        try:
            got = warm(todo)
        finally:
            with _lock:
                _pending.difference_update(tuple(urls) for urls in todo)
        if got:
            for cb in list(_listeners):
                try:
                    cb()
                except Exception:
                    pass

    threading.Thread(target=run, name="icon-cache", daemon=True).start()


def candidates(icons, repository: str = "", website: str = "") -> List[str]:
    """Registry 条目的图标候选：自带的 icons（浅色或不分主题、最大的优先）、GitHub 所有者头像、网站 favicon。"""
    out: List[str] = []
    rows = [i for i in (icons or []) if isinstance(i, dict) and str(i.get("src") or "").startswith("https://")]

    def size(i: dict) -> int:
        best = 0
        for s in i.get("sizes") or []:
            try:
                best = max(best, int(str(s).lower().split("x")[0]))
            except ValueError:
                best = max(best, 512 if str(s).lower() == "any" else 0)
        return best

    rows.sort(key=lambda i: (i.get("theme") == "dark", -size(i)))
    out += [str(i["src"]) for i in rows]
    repo = urllib.parse.urlparse(repository or "")
    parts = [p for p in repo.path.split("/") if p]
    if repo.scheme == "https" and repo.netloc.lower() == "github.com" and parts:
        out.append("https://github.com/%s.png?size=128" % parts[0])
    site = urllib.parse.urlparse(website or "")
    if site.scheme == "https" and site.netloc and site.netloc.lower() not in ("github.com", "www.github.com"):
        out.append("https://%s/favicon.ico" % site.netloc)
    seen: set = set()
    return [u for u in out if not (u in seen or seen.add(u))]
