# -*- coding: utf-8 -*-
"""QtWebEngine 宿主：加载 houdini_agent/ui_web/dist/index.html（单文件构建），
通过 QWebChannel 把 WebBridge 暴露为 window.hagent。

- 嵌入 Houdini 与独立 App 共用（Houdini 21 自带 QtWebEngine）。
- 开发模式：环境变量 HAGENT_WEB_DEV=http://localhost:5173 时加载 Vite 开发服务器（热更新）。
- qwebchannel.js 从 Qt 资源读出后以 QWebEngineScript 注入（不依赖页面能否访问 qrc:）。
"""

import os
from pathlib import Path

try:
    from PySide6.QtCore import QUrl, QFile, QIODevice, Qt
    from PySide6.QtWebChannel import QWebChannel
    from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings, QWebEnginePage
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtGui import QColor, QDesktopServices
except ImportError:  # Houdini <= 20.5 (Qt5)
    from PySide2.QtCore import QUrl, QFile, QIODevice, Qt
    from PySide2.QtWebChannel import QWebChannel
    from PySide2.QtWebEngineWidgets import (QWebEngineView, QWebEngineScript,
                                            QWebEngineSettings, QWebEnginePage)
    from PySide2.QtGui import QColor, QDesktopServices

from .controller import ChatModel, Controller
from .web_bridge import WebBridge

WEB_DIR = Path(__file__).resolve().parents[1] / "ui_web"
DIST_INDEX = WEB_DIR / "dist" / "index.html"


def _qwebchannel_js():
    f = QFile(":/qtwebchannel/qwebchannel.js")
    if f.open(QIODevice.ReadOnly):
        try:
            return bytes(f.readAll()).decode("utf-8")
        finally:
            f.close()
    return ""


class _Page(QWebEnginePage):
    """外链在系统浏览器打开；页面内只允许本地内容导航。"""

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        scheme = url.scheme()
        if scheme in ("http", "https", "mailto") and not os.environ.get("HAGENT_WEB_DEV"):
            QDesktopServices.openUrl(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def javaScriptConsoleMessage(self, level, message, line, source):
        if os.environ.get("HAGENT_WEB_DEBUG") or int(getattr(level, "value", level) or 0) >= 2:
            print("[web] %s:%s %s" % (Path(str(source)).name if source else "", line, message))


def create_view(parent=None, controller=None, model=None, window_host=None,
                extra_targets=None, route="", transparent=False):
    """Build the QWebEngineView. Returns the widget (with ._controller/._model).
    route: 页面路由（URL hash），如 "quick" 打开快速指令窗；extra_targets: 额外暴露给页面的对象。"""
    if model is None:
        model = ChatModel()
    if controller is None:
        controller = Controller(model)

    view = QWebEngineView(parent)
    page = _Page(view)
    view.setPage(page)
    page.setBackgroundColor(QColor(0, 0, 0, 0) if transparent else QColor("#262624"))
    s = page.settings()
    for attr in ("LocalContentCanAccessFileUrls", "JavascriptCanAccessClipboard",
                 "JavascriptCanPaste", "FullScreenSupportEnabled"):
        try:
            s.setAttribute(getattr(QWebEngineSettings, attr), True)
        except Exception:
            try:
                s.setAttribute(getattr(QWebEngineSettings.WebAttribute, attr), True)
            except Exception:
                pass

    bridge = WebBridge(controller, model, window_host, parent=view, extra_targets=extra_targets)
    channel = QWebChannel(page)
    channel.registerObject("hagent", bridge)
    page.setWebChannel(channel)

    js = _qwebchannel_js()
    if js:
        script = QWebEngineScript()
        script.setName("qwebchannel")
        script.setSourceCode(js)
        script.setInjectionPoint(QWebEngineScript.DocumentCreation)
        script.setWorldId(QWebEngineScript.MainWorld)
        script.setRunsOnSubFrames(False)
        page.scripts().insert(script)
    else:
        print("[web_host] qwebchannel.js not found in Qt resources")

    dev = os.environ.get("HAGENT_WEB_DEV")
    if dev:
        url = QUrl(dev)
    elif DIST_INDEX.exists():
        url = QUrl.fromLocalFile(str(DIST_INDEX))
    else:
        url = None
        view.setHtml("<body style='background:#262624;color:#eee;font-family:sans-serif'>"
                     "<h3>ui_web/dist/index.html 不存在</h3><p>在 houdini_agent/ui_web 下运行 "
                     "<code>npm install &amp;&amp; npm run build</code>。</p></body>")
    if url is not None:
        if route:
            url.setFragment(route)
        view.load(url)

    try:
        view.setContextMenuPolicy(Qt.NoContextMenu)
    except Exception:
        pass
    # keep python refs alive
    view._controller = controller
    view._model = model
    view._window_host = window_host
    view._bridge = bridge
    view._channel = channel
    return view
