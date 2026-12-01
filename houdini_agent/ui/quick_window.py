# -*- coding: utf-8 -*-
"""全局快速指令窗（Ctrl+Shift+Space 唤起的悬浮输入条，Web 前端 #quick 路由）。"""

try:
    from PySide6.QtCore import QObject, Signal, Slot, Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QWidget, QVBoxLayout
except ImportError:
    from PySide2.QtCore import QObject, Signal, Slot, Qt
    from PySide2.QtGui import QGuiApplication
    from PySide2.QtWidgets import QWidget, QVBoxLayout

from . import web_host
from .controller import ChatModel


class _QuickBridge(QObject):
    """页面里的 target "quick"。"""
    focusRequested = Signal()

    def __init__(self, widget, controller, main_win):
        super().__init__(widget)
        self._widget = widget
        self._controller = controller
        self._main_win = main_win

    @Slot(str, bool)
    def submitPrompt(self, text, raise_main):
        self._widget.hide()
        if self._controller is not None:
            self._controller.send(text)
        if raise_main and self._main_win is not None:
            try:
                if self._main_win.isMinimized():
                    self._main_win.showNormal()
                self._main_win.show()
                self._main_win.raise_()
                self._main_win.activateWindow()
            except Exception:
                pass

    @Slot()
    def dismiss(self):
        self._widget.hide()

    @Slot()
    def beginMove(self):
        try:
            wh = self._widget.windowHandle()
            if wh is not None:
                wh.startSystemMove()
        except Exception:
            pass


class QuickPromptWindow(QWidget):
    """无边框半透明悬浮输入条，浮在 Houdini 上方。"""

    def __init__(self, controller, main_win=None):
        super().__init__(None)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.resize(600, 112)
        self._bridge = _QuickBridge(self, controller, main_win)
        self._view = web_host.create_view(
            parent=self, controller=controller, model=ChatModel(),
            extra_targets={"quick": self._bridge}, route="quick", transparent=True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._view)

    def toggle_summon(self):
        if self.isVisible():
            self.hide()
            return
        try:
            screen = QGuiApplication.primaryScreen()
            if screen is not None:
                geo = screen.availableGeometry()
                self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + int(geo.height() * 0.22))
        except Exception:
            pass
        self.show()
        self.raise_()
        self.activateWindow()
        self._view.setFocus()
        self._bridge.focusRequested.emit()
