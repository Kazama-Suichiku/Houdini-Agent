# -*- coding: utf-8 -*-
"""
Houdini 内入口：在 Houdini 主窗口下打开 Agent 窗口（QtWebEngine 加载 Web 界面）。

`launcher.show_tool()` 走到这里。重复打开会关掉旧窗口，并从磁盘重载会话/控制器模块
（改代码后不用重启 Houdini）。
"""

_GEO_ORG = ("HoudiniAI", "HoudiniPanel")
_AGENT_WIN_CLS = None


def _agent_window_class():
    """QMainWindow 子类：移动/缩放/关闭时保存几何。"""
    global _AGENT_WIN_CLS
    if _AGENT_WIN_CLS is not None:
        return _AGENT_WIN_CLS
    try:
        from PySide6.QtWidgets import QMainWindow
        from PySide6.QtCore import QTimer, QSettings
    except ImportError:
        from PySide2.QtWidgets import QMainWindow
        from PySide2.QtCore import QTimer, QSettings

    class _AgentWindow(QMainWindow):
        def __init__(self, parent=None):
            super().__init__(parent)
            self._geo_timer = QTimer(self)
            self._geo_timer.setSingleShot(True)
            self._geo_timer.timeout.connect(self._save_geo)

        def _save_geo(self):
            try:
                if not self.isMinimized():
                    QSettings(*_GEO_ORG).setValue("geometry", self.saveGeometry())
            except Exception:
                pass

        def moveEvent(self, e):
            super().moveEvent(e)
            self._geo_timer.start(500)

        def resizeEvent(self, e):
            super().resizeEvent(e)
            self._geo_timer.start(500)

        def closeEvent(self, e):
            self._save_geo()
            super().closeEvent(e)

    _AGENT_WIN_CLS = _AgentWindow
    return _AGENT_WIN_CLS


def show_tool():
    import importlib
    import sys as _sys
    # 开发热重载：叶子模块先重载（meshy 子模块 → meshy → 会话 → 控制器 → 宿主）
    for _name in (
        "houdini_agent.meshy.config", "houdini_agent.meshy.client",
        "houdini_agent.meshy.schemas", "houdini_agent.meshy.network_ops",
        "houdini_agent.meshy.houdini_io", "houdini_agent.meshy",
        "houdini_agent.ui.agent_session", "houdini_agent.ui.bridge_session",
    ):
        _m = _sys.modules.get(_name)
        if _m is not None:
            try:
                importlib.reload(_m)
            except Exception as _e:
                print("[app] reload failed for %s: %s" % (_name, _e))

    from houdini_agent.ui import controller as ctrl_mod
    from houdini_agent.ui import web_bridge as bridge_mod
    from houdini_agent.ui import web_host as host_mod
    importlib.reload(ctrl_mod)
    importlib.reload(bridge_mod)
    importlib.reload(host_mod)

    try:
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt, QSettings, QTimer
    except ImportError:  # Houdini <= 20.5
        from PySide2.QtWidgets import QApplication
        from PySide2.QtCore import Qt, QSettings, QTimer
    app = QApplication.instance() or QApplication([])

    parent = None
    try:
        import hou
        parent = hou.qt.mainWindow()
    except Exception:
        pass

    prev = getattr(app, "_hagent_window", None)
    if prev is not None:
        try:
            prev.close()
            prev.deleteLater()
        except Exception:
            pass
        app._hagent_window = None

    model = ctrl_mod.ChatModel()
    controller = ctrl_mod.Controller(model, use_backend=True)
    try:
        controller.restore()
    except Exception:
        pass

    view = host_mod.create_view(controller=controller, model=model)

    Win = _agent_window_class()
    win = Win(parent)
    win.setWindowTitle("Houdini Agent")
    win.setWindowFlags(Qt.Window)
    win.setCentralWidget(view)
    host_mod.apply_background(view, getattr(controller, "_app_theme", ""))

    geo = QSettings(*_GEO_ORG).value("geometry")
    restored = False
    if geo is not None:
        try:
            restored = bool(win.restoreGeometry(geo))
        except Exception:
            restored = False
    if not restored:
        win.resize(520, 860)

    # 场景切换前保存会话
    try:
        import hou

        def _on_hip(event_type):
            try:
                if event_type in (hou.hipFileEventType.BeforeClear, hou.hipFileEventType.BeforeLoad):
                    controller._save_all()
            except Exception:
                pass
        hou.hipFile.addEventCallback(_on_hip)
    except Exception:
        pass

    win.show()
    win.raise_()
    win.activateWindow()

    QTimer.singleShot(4000, controller.silentUpdateCheck)

    app._hagent_window = win
    return win
