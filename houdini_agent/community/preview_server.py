# -*- coding: utf-8 -*-
"""发布卡页面预览用的本机静态服务器。

发布卡里的预览是带 sandbox 的 iframe（不给 allow-same-origin，草稿页面碰不到 app）。
sandbox 页面的来源是不透明的，直接加载 file:// 时它引用的本地图片 / CSS 会被 WebEngine 拦掉，
所以改由 127.0.0.1 上的只读服务器提供草稿目录（只服务 drafts 根目录，按需启动，进程内常驻）。
"""

import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import quote, unquote, urlparse

from . import bundle

_lock = threading.Lock()
_server: Optional[ThreadingHTTPServer] = None


class _Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):  # 不往控制台刷访问日志
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def _ensure() -> ThreadingHTTPServer:
    global _server
    with _lock:
        if _server is None:
            root = bundle.drafts_root()
            root.mkdir(parents=True, exist_ok=True)
            handler = functools.partial(_Handler, directory=str(root.resolve()))
            srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            srv.daemon_threads = True
            threading.Thread(target=srv.serve_forever, name="community-preview", daemon=True).start()
            _server = srv
        return _server


def port() -> int:
    """预览服务器端口；还没启动时为 0。"""
    srv = _server
    return srv.server_address[1] if srv is not None else 0


def http_url(file_url: str) -> str:
    """草稿里的 file:///…/drafts/<slug>/site/index.html → http://127.0.0.1:<port>/<slug>/site/index.html。

    不在 drafts 目录下的地址原样返回。
    """
    u = str(file_url or "")
    if not u.startswith("file:"):
        return u
    p = urlparse(u)
    path = unquote(p.path)
    if len(path) > 2 and path[0] == "/" and path[2] == ":":  # /C:/… → C:/…
        path = path[1:]
    try:
        rel = Path(path).resolve().relative_to(bundle.drafts_root().resolve())
    except (ValueError, OSError):
        return u
    port = _ensure().server_address[1]
    return "http://127.0.0.1:%d/%s" % (port, quote(rel.as_posix()))
