# -*- coding: utf-8 -*-
"""Houdini 版本选择框（独立 App 启动 / 连接 Houdini 时弹出；Web 前端 #picker 路由）。

    sel = pick_houdini(installs, parent)   # 返回所选 install dict，取消返回 None
"""

try:
    from PySide6.QtCore import QObject, Signal, Slot, Property, Qt, QSettings
    from PySide6.QtWidgets import QDialog, QVBoxLayout
except ImportError:  # Houdini <= 20.5 (Qt5)
    from PySide2.QtCore import QObject, Signal, Slot, Property, Qt, QSettings
    from PySide2.QtWidgets import QDialog, QVBoxLayout

from . import web_host
from .controller import ChatModel


class _PickerBridge(QObject):
    """页面里的 controller target：安装列表 + 外观设置（与主界面同一份 QSettings）。"""

    accepted = Signal(int)
    cancelled = Signal()

    def __init__(self, installs, dialog):
        super().__init__()
        self._installs = list(installs or [])
        self._dialog = dialog
        s = QSettings("HoudiniAI", "Assistant")
        self._theme = str(s.value("app_theme", "graphite") or "graphite")
        self._accent = str(s.value("accent_key", "clay") or "clay")
        self._type_key = str(s.value("font_family_key", "editorial") or "editorial")
        self._density = str(s.value("density_key", "standard") or "standard")
        try:
            self._scale = float(s.value("font_scale", 1.0) or 1.0)
        except Exception:
            self._scale = 1.0
        from houdini_agent.utils.lang import get_language
        self._lang = get_language()

    @Property(list, constant=True)
    def installs(self):
        return self._installs

    @Property(str, constant=True)
    def appTheme(self):
        return self._theme

    @Property(str, constant=True)
    def accentKey(self):
        return self._accent

    @Property(str, constant=True)
    def fontFamilyKey(self):
        return self._type_key

    @Property(str, constant=True)
    def densityKey(self):
        return self._density

    @Property(float, constant=True)
    def fontScale(self):
        return self._scale

    @Property(str, constant=True)
    def lang(self):
        return self._lang

    @Slot(int)
    def choose(self, index):
        self.accepted.emit(index)

    @Slot()
    def cancel(self):
        self.cancelled.emit()

    @Slot()
    def beginMove(self):
        try:
            wh = self._dialog.windowHandle()
            if wh is not None:
                wh.startSystemMove()
        except Exception:
            pass


def pick_houdini(installs, parent=None):
    """模态显示选择框；返回所选 install dict 或 None。"""
    dlg = QDialog(parent)
    dlg.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
    dlg.setAttribute(Qt.WA_TranslucentBackground, True)
    dlg.setModal(True)
    dlg.resize(520, 420)
    dlg.setMinimumSize(460, 360)

    installs = list(installs or [])
    bridge = _PickerBridge(installs, dlg)
    chosen = {"sel": None}

    def _on_accept(index):
        if 0 <= index < len(installs):
            chosen["sel"] = installs[index]
            dlg.accept()

    bridge.accepted.connect(_on_accept)
    bridge.cancelled.connect(dlg.reject)

    view = web_host.create_view(parent=dlg, controller=bridge, model=ChatModel(),
                                route="picker", transparent=True)
    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(view)
    dlg._picker_bridge = bridge
    dlg._picker_view = view
    try:
        dlg.exec_()
    except AttributeError:  # PySide6 renamed exec_ -> exec
        dlg.exec()
    return chosen["sel"]
