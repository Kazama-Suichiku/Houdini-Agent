# -*- coding: utf-8 -*-
"""Standalone double-click entry point for Houdini Agent."""

import os
import threading
import traceback
from pathlib import Path
from houdini_agent.utils.app_dirs import data_root, display


from PySide6.QtCore import QSettings, QTimer, QObject, Signal, Slot, Property, Qt, QEvent, QCoreApplication
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMainWindow, QSystemTrayIcon, QMenu

from houdini_agent.bridge.client import BridgeClient
from houdini_agent.launcher.houdini_discovery import (
    find_houdini_installs, install_all_packages, is_houdini_running, launch_houdini
)
from houdini_agent.ui import web_host as host
from houdini_agent.ui.bridge_session import BridgeAgentSession
from houdini_agent.ui.controller import Controller
from houdini_agent.ui.controller_shared import ChatModel
from houdini_agent.ui.houdini_picker import pick_houdini


_GEO_ORG = ("HoudiniAI", "External")
_IS_WIN = (os.name == "nt")

# Win32 constants for native frameless window with Win11 DWM rounded corners & Aero Snap
_WM_NCCALCSIZE = 0x0083
_WM_NCHITTEST = 0x0084
_WM_NCLBUTTONDOWN = 0x00A1
_WM_HOTKEY = 0x0312
_HOTKEY_QUICK_ID = 0x4841
_MOD_CONTROL = 0x0002
_MOD_SHIFT = 0x0004
_MOD_NOREPEAT = 0x4000
_VK_SPACE = 0x20
_HWND_TOPMOST = -1
_HWND_NOTOPMOST = -2
_HTCAPTION = 2
_HTLEFT = 10
_HTRIGHT = 11
_HTTOP = 12
_HTTOPLEFT = 13
_HTTOPRIGHT = 14
_HTBOTTOM = 15
_HTBOTTOMLEFT = 16
_HTBOTTOMRIGHT = 17
_SM_CXSIZEFRAME = 32
_SM_CYSIZEFRAME = 33
_SM_CXPADDEDBORDER = 92
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_FRAMECHANGED = 0x0020
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20

if _IS_WIN:
    # 窗口消息处理每条消息都会进来（拖动缩放时成百上千条）：结构体与 user32 句柄只建一次
    import ctypes as _ct
    from ctypes import wintypes as _wt

    class _MSG(_ct.Structure):
        _fields_ = [("hWnd", _wt.HWND), ("message", _wt.UINT), ("wParam", _wt.WPARAM),
                    ("lParam", _wt.LPARAM), ("time", _wt.DWORD), ("pt", _wt.POINT)]

    class _NCCALCSIZE_PARAMS(_ct.Structure):
        _fields_ = [("rgrc", _wt.RECT * 3), ("lppos", _ct.c_void_p)]

    _user32 = _ct.windll.user32
    _HANDLED_MSGS = frozenset({_WM_HOTKEY, _WM_NCCALCSIZE, _WM_NCHITTEST})
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWCP_ROUND = 2


def _apply_win11_dwm(hwnd: int, dark: bool = True):
    """Apply Windows 11 native rounded corners, drop shadow, and dark/light border tint."""
    if not _IS_WIN or not hwnd:
        return
    try:
        import ctypes

        class _MARGINS(ctypes.Structure):
            _fields_ = [("cxLeftWidth", ctypes.c_int), ("cxRightWidth", ctypes.c_int),
                        ("cyTopHeight", ctypes.c_int), ("cyBottomHeight", ctypes.c_int)]

        dwmapi = ctypes.windll.dwmapi
        pref = ctypes.c_int(_DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), ctypes.c_uint(_DWMWA_WINDOW_CORNER_PREFERENCE),
            ctypes.byref(pref), ctypes.sizeof(pref),
        )
        dark_val = ctypes.c_int(1 if dark else 0)
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), ctypes.c_uint(_DWMWA_USE_IMMERSIVE_DARK_MODE),
            ctypes.byref(dark_val), ctypes.sizeof(dark_val),
        )
        # 1px bottom margin keeps native DWM drop shadow while WM_NCCALCSIZE removes title bar
        margins = _MARGINS(0, 0, 0, 1)
        dwmapi.DwmExtendFrameIntoClientArea(ctypes.c_void_p(hwnd), ctypes.byref(margins))
    except Exception:
        pass


class WindowBridge(QObject):
    """Window host exposed to the web UI (target "window") in standalone desktop mode."""

    maximizedChanged = Signal()
    pinnedOnTopChanged = Signal()
    miniModeChanged = Signal()

    def __init__(self, win=None, parent=None):
        super().__init__(parent)
        self._win = win
        self._pinned = False
        self._mini = False
        self._saved_geo = None
        self._quick_opener = None

    def attach(self, win):
        self._win = win
        self.maximizedChanged.emit()

    @Property(bool, constant=True)
    def frameless(self):
        return True

    def _is_maximized(self):
        return bool(self._win is not None and self._win.isMaximized())

    maximized = Property(bool, _is_maximized, notify=maximizedChanged)

    def _is_pinned(self):
        return bool(self._pinned)

    pinnedOnTop = Property(bool, _is_pinned, notify=pinnedOnTopChanged)

    def _is_mini(self):
        return bool(self._mini)

    miniMode = Property(bool, _is_mini, notify=miniModeChanged)

    @Slot()
    def startDrag(self):
        if self._win is None:
            return
        try:
            wh = self._win.windowHandle()
            if wh is not None and hasattr(wh, "startSystemMove") and wh.startSystemMove():
                return
        except Exception:
            pass
        if _IS_WIN:
            try:
                import ctypes
                hwnd = int(self._win.winId())
                ctypes.windll.user32.ReleaseCapture()
                ctypes.windll.user32.SendMessageW(hwnd, _WM_NCLBUTTONDOWN, _HTCAPTION, 0)
            except Exception:
                pass

    @Slot()
    def minimize(self):
        if self._win is not None:
            self._win.showMinimized()

    @Slot()
    def toggleMaximize(self):
        if self._win is None:
            return
        if self._win.isMaximized():
            self._win.showNormal()
        else:
            self._win.showMaximized()
        self.maximizedChanged.emit()

    @Slot()
    def closeWindow(self):
        if self._win is not None:
            self._win.close()

    @Slot(bool)
    def setDarkMode(self, dark):
        if self._win is not None and _IS_WIN:
            try:
                _apply_win11_dwm(int(self._win.winId()), dark=bool(dark))
            except Exception:
                pass

    @Slot()
    def togglePinOnTop(self):
        if self._win is None:
            return
        self._pinned = not self._pinned
        if _IS_WIN:
            try:
                import ctypes
                hwnd = int(self._win.winId())
                ctypes.windll.user32.SetWindowPos(
                    hwnd,
                    _HWND_TOPMOST if self._pinned else _HWND_NOTOPMOST,
                    0, 0, 0, 0,
                    _SWP_NOMOVE | _SWP_NOSIZE,
                )
            except Exception:
                pass
        else:
            self._win.setWindowFlag(Qt.WindowStaysOnTopHint, self._pinned)
            self._win.show()
        self.pinnedOnTopChanged.emit()

    @Slot()
    def toggleMiniMode(self):
        """Toggle 440px right-edge side-dock mode hugging Houdini viewport."""
        if self._win is None:
            return
        if not self._mini:
            if self._win.isMaximized():
                self._win.showNormal()
            self._saved_geo = self._win.saveGeometry()
            try:
                screen = QGuiApplication.primaryScreen()
                if screen is not None:
                    geo = screen.availableGeometry()
                    w = min(440, geo.width())
                    h = max(640, geo.height() - 24)
                    self._win.setGeometry(geo.x() + geo.width() - w - 12, geo.y() + 12, w, h)
                else:
                    self._win.resize(440, 780)
            except Exception:
                self._win.resize(440, 780)
            self._mini = True
        else:
            self._mini = False
            if self._saved_geo is not None:
                try:
                    self._win.restoreGeometry(self._saved_geo)
                except Exception:
                    self._win.resize(1180, 780)
            else:
                self._win.resize(1180, 780)
        self.miniModeChanged.emit()

    @Slot()
    def openQuickWindow(self):
        if callable(self._quick_opener):
            self._quick_opener()

    @Slot()
    def showDevTools(self):
        """主窗口网页的 Chromium 开发者工具（F12），单独一个窗口；再按一次把它提到前面。"""
        from PySide6.QtWebEngineWidgets import QWebEngineView
        view = self._win.centralWidget() if self._win is not None else None
        if not isinstance(view, QWebEngineView):
            return
        dev = getattr(self, "_devtools", None)
        if dev is None:
            dev = QWebEngineView()
            dev.setWindowTitle("Houdini Agent — DevTools")
            dev.setWindowIcon(_app_icon())
            dev.resize(1100, 760)
            view.page().setDevToolsPage(dev.page())
            self._devtools = dev
        dev.show()
        dev.raise_()
        dev.activateWindow()


class ExternalWindow(QMainWindow):
    """Native frameless desktop window (Windows 11 DWM rounded corners + Aero Snap + 8-edge resize)."""

    def __init__(self, window_bridge=None, parent=None):
        super().__init__(parent)
        self._window_bridge = window_bridge
        self._dwm_ready = False
        self._hotkey_ready = False
        self._on_quick_hotkey = None
        self._edge_cursor = False
        if not _IS_WIN:
            # macOS / Linux：无边框窗口没有系统边框可拖，自己判断鼠标是否在边缘，交给窗口管理器缩放。
            # 网页视图盖满整个窗口，鼠标事件落在它的子控件上，所以装在 QApplication 上过滤。
            self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)
            QApplication.instance().installEventFilter(self)

    _EDGE = 6

    def _edges_at(self, gpos):
        if self.isMaximized() or self.isFullScreen():
            return Qt.Edge(0)
        g = self.frameGeometry()
        x, y, m = gpos.x(), gpos.y(), self._EDGE
        if not (g.left() - 1 <= x <= g.right() + 1 and g.top() - 1 <= y <= g.bottom() + 1):
            return Qt.Edge(0)
        e = Qt.Edge(0)
        if x <= g.left() + m:
            e |= Qt.LeftEdge
        elif x >= g.right() - m:
            e |= Qt.RightEdge
        if y <= g.top() + m:
            e |= Qt.TopEdge
        elif y >= g.bottom() - m:
            e |= Qt.BottomEdge
        return e

    @staticmethod
    def _edge_shape(e):
        if e in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge):
            return Qt.SizeFDiagCursor
        if e in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge):
            return Qt.SizeBDiagCursor
        if e & (Qt.LeftEdge | Qt.RightEdge):
            return Qt.SizeHorCursor
        return Qt.SizeVerCursor

    def eventFilter(self, obj, event):
        t = event.type()
        if t in (QEvent.MouseMove, QEvent.MouseButtonPress) and hasattr(obj, "window")                 and callable(obj.window) and obj.isWidgetType() and obj.window() is self:
            try:
                e = self._edges_at(event.globalPosition().toPoint())
            except Exception:
                return False
            if t == QEvent.MouseMove and not event.buttons():
                if e and not self._edge_cursor:
                    QApplication.setOverrideCursor(self._edge_shape(e))
                    self._edge_cursor = True
                elif e and self._edge_cursor:
                    QApplication.changeOverrideCursor(self._edge_shape(e))
                elif not e and self._edge_cursor:
                    QApplication.restoreOverrideCursor()
                    self._edge_cursor = False
            elif t == QEvent.MouseButtonPress and event.button() == Qt.LeftButton and e:
                wh = self.windowHandle()
                if wh is not None and wh.startSystemResize(e):
                    return True
        return False

    def showEvent(self, event):
        super().showEvent(event)
        if _IS_WIN and not self._dwm_ready:
            self._dwm_ready = True
            try:
                import ctypes
                hwnd = int(self.winId())
                _apply_win11_dwm(hwnd, dark=True)
                ctypes.windll.user32.SetWindowPos(
                    hwnd, 0, 0, 0, 0, 0,
                    _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOZORDER | _SWP_FRAMECHANGED,
                )
            except Exception:
                pass
        if _IS_WIN and not self._hotkey_ready:
            try:
                import ctypes
                hwnd = int(self.winId())
                ok = ctypes.windll.user32.RegisterHotKey(
                    hwnd, _HOTKEY_QUICK_ID, _MOD_CONTROL | _MOD_SHIFT | _MOD_NOREPEAT, _VK_SPACE
                )
                self._hotkey_ready = bool(ok)
            except Exception:
                self._hotkey_ready = False

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and self._window_bridge is not None:
            self._window_bridge.maximizedChanged.emit()

    def nativeEvent(self, eventType, message):
        if _IS_WIN and eventType in (b"windows_generic_MSG", "windows_generic_MSG"):
            try:
                msg = _MSG.from_address(int(message))
                m = msg.message
                if m not in _HANDLED_MSGS:
                    return super().nativeEvent(eventType, message)
                if m == _WM_HOTKEY and msg.wParam == _HOTKEY_QUICK_ID:
                    if callable(self._on_quick_hotkey):
                        QTimer.singleShot(0, self._on_quick_hotkey)
                    return True, 0

                if m == _WM_NCCALCSIZE and msg.wParam:
                    if _user32.IsZoomed(msg.hWnd):
                        params = _NCCALCSIZE_PARAMS.from_address(msg.lParam)
                        pad = _user32.GetSystemMetrics(_SM_CXPADDEDBORDER)
                        fx = _user32.GetSystemMetrics(_SM_CXSIZEFRAME) + pad
                        fy = _user32.GetSystemMetrics(_SM_CYSIZEFRAME) + pad
                        params.rgrc[0].left += fx
                        params.rgrc[0].right -= fx
                        params.rgrc[0].top += fy
                        params.rgrc[0].bottom -= fy
                    return True, 0

                if m == _WM_NCHITTEST and not _user32.IsZoomed(msg.hWnd):
                    rect = _wt.RECT()
                    _user32.GetWindowRect(msg.hWnd, _ct.byref(rect))
                    # Signed 16-bit screen coords (supports multi-monitor negative coords)
                    x = _ct.c_short(msg.lParam & 0xFFFF).value
                    y = _ct.c_short((msg.lParam >> 16) & 0xFFFF).value
                    b = 6
                    left = x < rect.left + b
                    right = x >= rect.right - b
                    top = y < rect.top + b
                    bottom = y >= rect.bottom - b
                    if top and left:
                        return True, _HTTOPLEFT
                    if top and right:
                        return True, _HTTOPRIGHT
                    if bottom and left:
                        return True, _HTBOTTOMLEFT
                    if bottom and right:
                        return True, _HTBOTTOMRIGHT
                    if left:
                        return True, _HTLEFT
                    if right:
                        return True, _HTRIGHT
                    if top:
                        return True, _HTTOP
                    if bottom:
                        return True, _HTBOTTOM
            except Exception:
                pass
        return super().nativeEvent(eventType, message)

    def closeEvent(self, event):
        if _IS_WIN and self._hotkey_ready:
            try:
                import ctypes
                ctypes.windll.user32.UnregisterHotKey(int(self.winId()), _HOTKEY_QUICK_ID)
            except Exception:
                pass
            self._hotkey_ready = False
        try:
            qw = getattr(self, "_quick_window", None)
            if qw is not None:
                qw.close()
        except Exception:
            pass
        try:
            tray = getattr(self, "_tray", None)
            if tray is not None:
                tray.hide()
        except Exception:
            pass
        try:
            QSettings(*_GEO_ORG).setValue("geometry", self.saveGeometry())
        except Exception:
            pass
        try:
            ctrl = getattr(self, "_controller", None)
            if ctrl is not None:
                ctrl._snapshot_all()         # 前台 + 仍在后台跑的会话
                ctrl._save_all(flush=True)   # 同步落盘：后台在途写也会经 _save_lock 串行完成
                # 若后台已静默准备好新版更新且无需 UAC，退出后自动完成替换，下次打开即已是新版
                ctrl.apply_staged_on_exit()
        except Exception:
            pass
        super().closeEvent(event)


class ExternalCoordinator(QObject):
    # 后台探测线程通过此信号把结果回传到 UI 线程（跨线程 emit 默认走队列连接）。
    _probe_done = Signal(object)
    # 后台构建好的聊天后端（BridgeAgentSession，失败为 None）回传到 UI 线程挂载。
    _session_ready = Signal(object)

    def __init__(self, win, controller, repo_root):
        super().__init__(win)
        self.win = win
        self.controller = controller
        self.repo_root = str(repo_root)
        self.bridge = BridgeClient()
        self.connected = False
        self.prompted = False
        self.installs = []
        self._running_seen_at_start = False
        self._probing = False
        self._building_session = False
        self._session_build_fails = 0
        self._misses = 0            # 已连接状态下心跳连续失败次数
        self._ever_connected = False
        self.poll = QTimer(win)
        self.poll.setInterval(1500)
        # 周期探测改走非阻塞路径：在后台线程 ping，避免冻结 UI 主线程。
        self.poll.timeout.connect(self._poll_tick)
        self._probe_done.connect(self._on_poll_result)
        self._session_ready.connect(self._on_session_ready)

    def _log(self, msg):
        try:
            import time
            p = data_root() / "launcher.log"
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8") as f:
                f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + str(msg).rstrip() + "\n")
        except Exception:
            pass

    def start(self):
        self.installs = find_houdini_installs()
        self._ensure_packages()
        # ★ 不等 Bridge：先把聊天后端建好。没有 Houdini 也必须能正常聊天/用 Meshy，
        #   场景工具在 Bridge 连上后自动生效（BridgeClient 每次请求现连、端口动态解析）。
        self._start_session_build()
        self._running_seen_at_start = is_houdini_running()
        self.poll.start()
        self._poll_tick()  # 立即非阻塞探测一次（结果异步回来）
        if self._running_seen_at_start:
            self.controller.toast.emit("检测到 Houdini 已打开，正在连接 Bridge…")
            QTimer.singleShot(5000, self._maybe_prompt_for_bridge)
        else:
            QTimer.singleShot(300, self.show_launcher)

    def _ensure_packages(self):
        """给所有相关 Houdini 版本装集成包：写全部候选用户目录（注册表 Documents /
        USERPROFILE / env），并覆盖安装扫描漏掉但用户目录存在的版本。"""
        try:
            written = install_all_packages(self.repo_root, self.installs)
            self._log("packages installed: %s" % written)
        except Exception as exc:
            print("[external launcher] package install failed:", exc)
            self._log("package install failed: %s" % exc)

    @staticmethod
    def _probe():
        """并发扫描所有候选端口发现全部在线 Houdini 实例（支持同版本多开与跨版本）。
        若当前活跃端口已断开但仍有其它活实例，自动切换过去并上报。
        只允许在后台线程调用。返回 {"instances": [...], "switched_to": dict|None}。"""
        try:
            from houdini_agent.bridge import doctor
            # 心跳只用 ping（socket 线程回答）；scene_context 要排主线程，长 cook 时会把在线的 Houdini 误判成断开
            instances = doctor.discover_all_bridges(include_context=False)
            if not instances:
                return {"instances": [], "switched_to": None}
            switched_to = None
            if not any(i.get("active") for i in instances):
                doctor.adopt_port(instances[0]["port"])
                instances[0]["active"] = True
                switched_to = instances[0]
            return {"instances": instances, "switched_to": switched_to}
        except Exception:
            return {"instances": [], "switched_to": None}

    def check_bridge(self):
        """同步探测一次（仅用于用户主动触发的 prompt_relaunch；周期探测走 _poll_tick）。"""
        if self.connected:
            return True
        res = self._probe()
        instances = (res or {}).get("instances") or []
        if not instances:
            return False
        try:
            self.controller.update_houdini_instances(instances)
        except Exception:
            pass
        return self._attach()

    def _attach(self):
        """Bridge 已响应：标记连接并广播。聊天后端在启动时就已异步构建（不依赖 Bridge），
        BridgeClient 每次请求现连，场景工具自此自动生效。轮询不停止而是降频为心跳，
        这样 Houdini 关闭/重启能被发现，恢复后自动重连。"""
        if self.connected:
            return True
        self.connected = True
        self._misses = 0
        self.poll.setInterval(5000)     # 心跳档：已连接时低频巡检
        if self.controller._session is not None:
            self.controller.toast.emit("已重新连接 Houdini Bridge" if self._ever_connected
                                       else "已连接 Houdini Bridge")
            try:
                self.controller.refreshContext()
            except Exception:
                pass
        else:
            # 后端还没建好/上次构建失败：现在重试，建好后 _on_session_ready 会补报连接
            self._start_session_build()
        self._ever_connected = True
        return True

    def _on_bridge_lost(self):
        """心跳连续丢失：进入断开状态并提速轮询等待恢复（恢复后 _attach 自动重连）。"""
        self.connected = False
        self._misses = 0
        self.poll.setInterval(1500)     # 恢复快轮询
        self.controller.toast.emit("Houdini 连接已断开——聊天不受影响，重新打开 Houdini 后会自动重连")
        try:
            self.controller.refreshContext()
        except Exception:
            pass

    def _start_session_build(self):
        """后台线程构建聊天后端（LLM 会话）。构建含系统提示词/文档索引，可能耗时数秒，
        放后台线程避免卡 UI；完成后经 _session_ready 信号回 UI 线程挂载。"""
        if (self._building_session or self.controller._session is not None
                or self._session_build_fails >= 3):
            return
        self._building_session = True

        def worker():
            session = None
            try:
                session = BridgeAgentSession(self.bridge)
            except Exception as exc:
                self._log("Chat backend init failed: %s\n%s" % (exc, traceback.format_exc()))
            try:
                self._session_ready.emit(session)   # 跨线程：队列连接，槽在 UI 线程执行
            except Exception:
                pass

        threading.Thread(target=worker, name="HAgentSessionBuild", daemon=True).start()

    def _on_session_ready(self, session):
        """运行在 UI 线程：挂载后台构建好的聊天后端。"""
        self._building_session = False
        if session is None:
            self._session_build_fails += 1
            if self._session_build_fails == 1:
                self.controller.toast.emit("AI 后端初始化失败，正在自动重试…")
            elif self._session_build_fails >= 3:
                self.controller.toast.emit(
                    "AI 后端多次初始化失败，聊天暂不可用。请反馈日志：" + display("launcher.log"))
            return
        if self.controller._session is not None:
            return
        self._session_build_fails = 0
        self.controller.attach_backend_session(session, announce=False)
        if self.connected:
            self.controller.toast.emit("已连接 Houdini Bridge")

    def _poll_tick(self):
        """周期触发：在【后台线程】做可能阻塞的探测（ping+必要时扫描，最长约 1 秒），
        避免冻结 UI 主线程——这是之前端口被占用时 GUI 卡死的根因。
        未连接时是 1.5s 快轮询等待接入；已连接时是 5s 心跳巡检断线。"""
        if self.controller._session is None:
            self._start_session_build()   # 构建失败后的自动重试（最多 3 次）
        if self._probing:
            return
        self._probing = True

        def worker():
            info = self._probe()
            try:
                self._probe_done.emit(info)   # 跨线程：队列连接，槽在 UI 线程执行
            except Exception:
                pass

        threading.Thread(target=worker, name="HAgentBridgeProbe", daemon=True).start()

    def _on_poll_result(self, data):
        """运行在 UI 线程：应用后台探测结果（多实例列表刷新 + 连接/断开状态机）。"""
        self._probing = False
        instances = (data or {}).get("instances") if isinstance(data, dict) else []
        switched_to = (data or {}).get("switched_to") if isinstance(data, dict) else None
        try:
            self.controller.update_houdini_instances(instances)
        except Exception:
            pass
        if instances:
            self._misses = 0
            if not self.connected:
                self._attach()
            elif switched_to:
                self.controller.toast.emit(
                    "原 Houdini 实例已关闭，已自动切换到 %s" % switched_to.get("label", "Houdini"))
                try:
                    self.controller.refreshContext()
                except Exception:
                    pass
            return
        if self.connected:
            self._misses += 1
            if self._misses >= 2:      # 连续两次心跳失败（约 10 秒）才判断开，避免抖动误报
                self._on_bridge_lost()

    def _maybe_prompt_for_bridge(self):
        if not self.connected:
            self.controller.toast.emit("当前 Houdini 未加载 Bridge。已安装 Bridge，请从这里打开或重启 Houdini。")
            self.show_launcher()

    def show_launcher(self):
        if self.connected or self.prompted:
            return
        self.prompted = True
        if not self.installs:
            self.installs = find_houdini_installs()
        selected = pick_houdini(self.installs, self.win)
        if selected:
            try:
                launch_houdini(self.repo_root, selected)
                self.controller.toast.emit("已启动 Houdini，正在等待 Bridge 连接…")
                self.poll.start()
            except Exception as exc:
                self.controller.toast.emit("启动 Houdini 失败：%s" % exc)

    def launch_another(self):
        """允许在已连接一个 Houdini 的情况下再启动另一个同版本或不同版本 Houdini。"""
        if not self.installs:
            self.installs = find_houdini_installs()
        selected = pick_houdini(self.installs, self.win)
        if selected:
            try:
                launch_houdini(self.repo_root, selected)
                self.controller.toast.emit(
                    "正在启动 Houdini %s，就绪后会自动出现在实例列表中…" % selected.get("version", ""))
                self.poll.setInterval(2000)
                self.poll.start()
            except Exception as exc:
                self.controller.toast.emit("启动 Houdini 失败：%s" % exc)

    def prompt_relaunch(self):
        """断开后由 UI 触发（如配置需要会话的功能时）：先探一次 Bridge，
        已恢复就直接重连，否则重弹启动器让用户重新打开 Houdini。"""
        self.connected = False
        self.prompted = False
        if self.check_bridge():
            self.controller.toast.emit("已重新连接到 Houdini。")
            return
        self.show_launcher()


def _app_icon():
    """品牌应用图标（运行时窗口/任务栏）。打包后取 _MEIPASS/assets，开发时取仓库 assets。"""
    import os, sys
    from PySide6.QtGui import QIcon
    cands = []
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cands.append(os.path.join(base, "assets", "houdini-agent.ico"))
    cands.append(str(Path(__file__).resolve().parents[2] / "assets" / "houdini-agent.ico"))
    for c in cands:
        if os.path.isfile(c):
            return QIcon(c)
    return QIcon()


def show_tool():
    app = QApplication.instance() or QApplication([])
    app.setWindowIcon(_app_icon())
    repo_root = Path(__file__).resolve().parents[2]
    model = ChatModel()
    controller = Controller(model)
    try:
        controller.restore()
    except Exception:
        pass
    win_bridge = WindowBridge()
    view = host.create_view(controller=controller, model=model, window_host=win_bridge)

    prev = getattr(app, "_hagent_external_window", None)
    if prev is not None:
        try:
            prev.close()
            prev.deleteLater()
        except Exception:
            pass

    win = ExternalWindow(window_bridge=win_bridge)
    win_bridge.attach(win)
    win.setWindowTitle("Houdini Agent")
    win.setCentralWidget(view)
    host.apply_background(view, getattr(controller, "_app_theme", ""))
    win.setMinimumSize(420, 640)
    geo = QSettings(*_GEO_ORG).value("geometry")
    restored = False
    if geo is not None:
        try:
            restored = bool(win.restoreGeometry(geo))
        except Exception:
            restored = False
    if not restored:
        win.resize(1180, 780)

    coord = ExternalCoordinator(win, controller, repo_root)
    # 这两个请求都从页面的 RPC 里发出，而处理它们会弹模态的 Houdini 选择框（里面是另一个网页）。
    # 必须排队到 RPC 返回之后再弹：在 QWebChannel 调用里开嵌套事件循环，选择框页面永远加载不出来，
    # 透明无边框的模态框看不见又挡住主窗口，表现就是整个程序卡死。
    controller.requestOpenHoudini.connect(coord.prompt_relaunch, Qt.QueuedConnection)
    controller.requestLaunchAnotherHoudini.connect(coord.launch_another, Qt.QueuedConnection)
    win._controller = controller
    win._coordinator = coord
    win._quick_window = None

    def _summon_quick():
        try:
            if win._quick_window is None:
                from houdini_agent.ui.quick_window import QuickPromptWindow
                win._quick_window = QuickPromptWindow(controller, main_win=win)
            win._quick_window.toggle_summon()
        except Exception as exc:
            print("[external] quick window failed:", exc)

    def _bring_to_front():
        try:
            if win.isMinimized():
                win.showNormal()
            win.show()
            win.raise_()
            win.activateWindow()
        except Exception:
            pass

    win._on_quick_hotkey = _summon_quick
    win_bridge._quick_opener = _summon_quick

    # Native System Tray + Desktop Completion Notifications
    win._tray = None
    try:
        if QSystemTrayIcon.isSystemTrayAvailable():
            tray = QSystemTrayIcon(_app_icon(), win)
            tray.setToolTip("Houdini Agent")
            menu = QMenu()
            act_show = menu.addAction("显示 Houdini Agent")
            act_show.triggered.connect(_bring_to_front)
            act_quick = menu.addAction("快速提问 (Ctrl+Shift+Space)")
            act_quick.triggered.connect(_summon_quick)
            menu.addSeparator()
            act_pin = menu.addAction("切换窗口置顶")
            act_pin.triggered.connect(win_bridge.togglePinOnTop)
            act_mini = menu.addAction("切换迷你侧边停靠")
            act_mini.triggered.connect(win_bridge.toggleMiniMode)
            menu.addSeparator()
            act_quit = menu.addAction("退出")
            act_quit.triggered.connect(win.close)
            tray.setContextMenu(menu)
            tray.activated.connect(lambda reason: _bring_to_front() if reason == QSystemTrayIcon.Trigger else None)
            tray.messageClicked.connect(_bring_to_front)
            tray.show()
            win._tray = tray
            win._tray_menu = menu

            def _on_notify(title, body):
                try:
                    if not win.isActiveWindow() or win.isMinimized():
                        tray.showMessage(str(title or "Houdini Agent"), str(body or ""), _app_icon(), 4500)
                except Exception:
                    pass

            controller.desktopNotify.connect(_on_notify)
    except Exception:
        pass

    win.show()
    win.raise_()
    win.activateWindow()
    QTimer.singleShot(100, coord.start)
    QTimer.singleShot(4000, controller.silentUpdateCheck)

    def _mark_healthy():
        try:
            from houdini_agent.utils.updater import mark_update_healthy
            mark_update_healthy()
        except Exception:
            pass

    QTimer.singleShot(5000, _mark_healthy)
    # 界面卡顿看门狗：卡住超过几秒就把各线程的调用栈记进 diagnostics/freeze_*.txt
    try:
        from houdini_agent.utils.diagnostics import FreezeWatchdog
        app._hagent_watchdog = getattr(app, "_hagent_watchdog", None) or FreezeWatchdog(
            on_freeze=lambda p: controller._log_external("[freeze] 界面卡顿现场已记录：%s" % p))
    except Exception as exc:
        print("[external] freeze watchdog failed:", exc)
    app._hagent_external_window = win
    return win


def main():
    import sys
    if getattr(sys, "frozen", False):
        try:
            from houdini_agent.utils.updater import check_startup_health, wait_for_pending_update
            wait_for_pending_update(timeout=15.0)
            health = check_startup_health(max_failures=2)
            if health.get("rolled_back"):
                # 已自动回滚到上一健康版本，重新拉起当前 exe 并退出本次损坏进程
                import subprocess
                subprocess.Popen(
                    [sys.executable] + sys.argv[1:],
                    cwd=os.path.dirname(sys.executable),
                    close_fds=True,
                )
                return 0
        except Exception:
            pass
    # 窗口用 D3D11 合成。默认的 flip 交换链在拖动放大时，新露出的区域在下一帧之前是纯黑；
    # 改用 blt 交换链后 DWM 先沿用旧内容，黑边基本消失（实测缺口帧 27% → 3%），窗口边缘也更跟手。
    os.environ.setdefault("QT_D3D_NO_FLIP", "1")
    if QApplication.instance() is None:
        # QtWebEngine 要求在创建 QApplication 之前共享 OpenGL 上下文
        QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    show_tool()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
