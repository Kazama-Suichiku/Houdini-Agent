# -*- coding: utf-8 -*-
"""Global floating Quick Window (Claude Desktop Spotlight bar over Houdini)."""

from pathlib import Path

try:
    from PySide6.QtCore import QObject, Signal, Slot, QUrl, Qt
    from PySide6.QtGui import QColor, QGuiApplication
    from PySide6.QtWidgets import QWidget, QVBoxLayout
    from PySide6.QtQuickWidgets import QQuickWidget
except ImportError:
    from PySide2.QtCore import QObject, Signal, Slot, QUrl, Qt
    from PySide2.QtGui import QColor, QGuiApplication
    from PySide2.QtWidgets import QWidget, QVBoxLayout
    from PySide2.QtQuickWidgets import QQuickWidget

from . import host

QML_DIR = Path(__file__).parent / "qml"
QUICK_QML = QML_DIR / "HAgent" / "QuickWindow.qml"


class _QuickBridge(QObject):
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
    """Frameless translucent floating command bar hovering over Houdini."""

    def __init__(self, controller, main_win=None):
        super().__init__(None)
        host.register_fonts()
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.resize(580, 96)

        self._bridge = _QuickBridge(self, controller, main_win)
        self._view = QQuickWidget(self)
        self._view.setAttribute(Qt.WA_TranslucentBackground, True)
        self._view.setClearColor(QColor(0, 0, 0, 0))
        self._view.engine().addImportPath(str(QML_DIR))
        self._view.rootContext().setContextProperty("controller", controller)
        self._view.rootContext().setContextProperty("quickHost", self._bridge)
        self._view.setResizeMode(QQuickWidget.SizeRootObjectToView)
        self._view.setSource(QUrl.fromLocalFile(str(QUICK_QML)))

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
                x = geo.x() + (geo.width() - self.width()) // 2
                y = geo.y() + int(geo.height() * 0.22)
                self.move(x, y)
        except Exception:
            pass
        self.show()
        self.raise_()
        self.activateWindow()
        self._bridge.focusRequested.emit()
