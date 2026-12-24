# -*- coding: utf-8 -*-
"""QtWebEngine 宿主：加载 houdini_agent/ui_web/dist/index.html（单文件构建），
通过 QWebChannel 把 WebBridge 暴露为 window.hagent。

- 独立 App 的主窗口、快速指令窗与 Houdini 版本选择框共用。
- 开发模式：环境变量 HAGENT_WEB_DEV=http://localhost:5173 时加载 Vite 开发服务器（热更新）。
- qwebchannel.js 从 Qt 资源读出后以 QWebEngineScript 注入（不依赖页面能否访问 qrc:）。
"""

import os
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, QFile, QIODevice, Qt, QTimer
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings, QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtGui import QColor, QDesktopServices

from houdini_agent.utils.agent_events import log_event

from .controller import Controller
from .controller_shared import ChatModel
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


def _is_preview_url(url):
    if url.scheme() != "http" or url.host() != "127.0.0.1":
        return False
    from houdini_agent.community import preview_server
    return url.port() == preview_server.port()


class _Page(QWebEnginePage):
    """外链在系统浏览器打开；页面内只允许本地内容导航。"""

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        scheme = url.scheme()
        if not is_main_frame and _is_preview_url(url):
            # 社区发布卡的预览 iframe（本机预览服务器），在卡片里显示
            return True
        if scheme in ("http", "https", "mailto") and not os.environ.get("HAGENT_WEB_DEV"):
            QDesktopServices.openUrl(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def javaScriptConsoleMessage(self, level, message, line, source):
        if os.environ.get("HAGENT_WEB_DEBUG") or int(getattr(level, "value", level) or 0) >= 2:
            print("[web] %s:%s %s" % (Path(str(source)).name if source else "", line, message))


# 与 ui_web/src/styles/theme.css 的 --bg 一致。拖动缩放窗口时网页会晚一帧重绘，
# 新露出的区域显示的是这里的底色——必须和页面背景同色，否则会闪黑边。
THEME_BG = {"day": "#faf9f5", "graphite": "#262624", "noir": "#161615", "midnight": "#1a1d24"}


def apply_background(view, theme):
    """网页底色 + 视图与所在窗口的底色都设成当前主题的背景色。"""
    color = QColor(THEME_BG.get(str(theme or ""), THEME_BG["graphite"]))
    try:
        view.page().setBackgroundColor(color)
    except Exception:
        pass
    for w in (view, view.window()):
        if w is None:
            continue
        pal = w.palette()
        pal.setColor(w.backgroundRole(), color)
        w.setPalette(pal)
        w.setAutoFillBackground(True)
    # 网页实际画在 WebEngine 的 GPU 子表面（QQuickWidget）上：窗口变大时它先被拉大并清成黑色，
    # 等 Chromium 出下一帧才有内容——把它的清屏色设成主题底色，拖动缩放时就不会闪黑。
    try:
        from PySide6.QtQuickWidgets import QQuickWidget
        for qw in view.findChildren(QQuickWidget):
            qw.setClearColor(color)
    except Exception:
        pass


class _RenderRecovery(QObject):
    """渲染进程退出（内存耗尽、显卡驱动重置…）后重新加载页面：不处理的话窗口会一直白屏。
    对话都在 Controller 里，页面重新加载就能恢复显示。内存还没腾出来时会再次失败，隔久一点再试。"""

    DELAYS_MS = (500, 2000, 5000, 15000, 30000)
    STABLE_MS = 60000       # 恢复后稳定这么久，下次再从最短的间隔开始

    def __init__(self, view, url):
        super().__init__(view)
        self._view, self._url, self._tries, self._recovering = view, url, 0, False
        self._retry = QTimer(self, singleShot=True)
        self._retry.timeout.connect(lambda: self._view.load(self._url))
        self._stable = QTimer(self, singleShot=True, interval=self.STABLE_MS)
        self._stable.timeout.connect(self._reset)
        view.page().renderProcessTerminated.connect(self._on_terminated)
        view.page().loadFinished.connect(self._on_loaded)

    def _reset(self):
        self._tries = 0

    def _on_terminated(self, status, code):
        self._recovering = True
        self._schedule(getattr(status, "name", str(status)), code)

    def _on_loaded(self, ok):
        if not self._recovering:
            return
        if ok:
            self._recovering = False
            self._retry.stop()
            self._stable.start()
        elif not self._retry.isActive():
            self._schedule("load_failed", 0)

    def _schedule(self, reason, code):
        self._stable.stop()
        delay = self.DELAYS_MS[min(self._tries, len(self.DELAYS_MS) - 1)]
        self._tries += 1
        print("[web_host] 界面进程退出（%s, %s），%.1f 秒后重新加载" % (reason, code, delay / 1000))
        log_event("ui_render_gone", reason=reason, code=code, attempt=self._tries)
        self._retry.start(delay)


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
    if transparent:
        page.setBackgroundColor(QColor(0, 0, 0, 0))
    s = page.settings()
    # LocalContentCanAccessRemoteUrls：社区发布卡的预览 iframe 要加载本机预览服务器（http://127.0.0.1）
    for attr in ("LocalContentCanAccessFileUrls", "LocalContentCanAccessRemoteUrls", "JavascriptCanAccessClipboard",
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
        _RenderRecovery(view, url)

    # 视频的全屏按钮：页面请求全屏时接受，并让所在窗口跟着全屏 / 还原（不处理时 Qt 默认拒绝，按钮无反应）
    def _on_fullscreen(req, v=view):
        req.accept()
        win = v.window()
        if win is None:
            return
        if req.toggleOn():
            v._fs_prev_state = win.windowState()
            win.showFullScreen()
        elif win.isFullScreen():
            prev = getattr(v, "_fs_prev_state", Qt.WindowNoState)
            if prev & Qt.WindowMaximized:
                win.showMaximized()
            else:
                win.showNormal()
    page.fullScreenRequested.connect(_on_fullscreen)

    try:
        view.setContextMenuPolicy(Qt.NoContextMenu)
    except Exception:
        pass
    if not transparent:
        apply_background(view, getattr(controller, "_app_theme", ""))
        # WebEngine 的渲染子表面在页面加载时才创建：加载完成后再设一次清屏色
        page.loadFinished.connect(lambda _ok, v=view, c=controller: apply_background(v, getattr(c, "_app_theme", "")))
        sig = getattr(controller, "appearanceChanged", None)
        if sig is not None:
            # 换主题时同步底色；窗口被重新挂到 QMainWindow 后 view.window() 也随之更新
            sig.connect(lambda v=view, c=controller: apply_background(v, getattr(c, "_app_theme", "")))
    # keep python refs alive
    view._controller = controller
    view._model = model
    view._window_host = window_host
    view._bridge = bridge
    view._channel = channel
    return view
