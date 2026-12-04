# -*- coding: utf-8 -*-
"""开发者菜单：打开日志 / 配置位置、不重启重新加载配置、复制诊断信息、导出线程现场。"""

from __future__ import annotations

import platform
import sys
import threading
from pathlib import Path

from PySide6.QtCore import Slot

from houdini_agent.utils import diagnostics
from houdini_agent.utils.app_dirs import data_root


def _cache_dir() -> Path:
    from shared.common_utils import get_cache_dir
    return Path(get_cache_dir())


def _config_dir() -> Path:
    from shared.common_utils import get_config_dir
    return Path(get_config_dir())


class ControllerDevMixin:
    def _dev_paths(self):
        return {
            "data": data_root(),
            "chat_log": data_root() / "chat.log",
            "launcher_log": data_root() / "launcher.log",
            "tool_calls": _cache_dir() / "telemetry" / "tool_calls.jsonl",
            "bridge_log": _cache_dir() / "houdini_mcp.log",
            "config": _config_dir(),
            "diagnostics": diagnostics.diag_dir(),
        }

    @Slot(str)
    def openDevPath(self, kind):
        """在资源管理器 / 默认程序里打开开发用的文件或目录。"""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        p = self._dev_paths().get(str(kind))
        if p is None:
            return
        if not p.exists():
            self.toast.emit(self.tr("还没有这个文件：") + str(p))
            p = p.parent
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    @Slot()
    def reloadDevConfig(self):
        """不重启：重新读取 Skill、重连外部 MCP 服务器、刷新模型目录。MCP 重连在后台做。"""
        try:
            from houdini_agent.skills import reload_skills
            reload_skills()
        except Exception as e:
            print("[dev] reload skills failed:", e)
        self.refreshModels()

        def _mcp():
            try:
                from houdini_agent.core.app_tools import mcp_external
                mcp_external.reconnect()
            except Exception as e:
                print("[dev] reload mcp failed:", e)
        threading.Thread(target=_mcp, name="dev-reload-mcp", daemon=True).start()
        self.toast.emit(self.tr("已重新加载 Skill，正在重连 MCP 并刷新模型列表"))

    def _diagnostics_text(self):
        try:
            from houdini_agent.meshy.telemetry import app_version
            ver = app_version()
        except Exception:
            ver = "?"
        try:
            from PySide6 import __version__ as pyside
        except Exception:
            pyside = "?"
        inst = []
        for h in getattr(self, "_houdini_instances", None) or []:
            inst.append("port %s pid %s %s %s%s" % (h.get("port", "?"), h.get("pid", "?"), h.get("houdini") or "",
                                                     h.get("hip_path") or h.get("hip_name") or "",
                                                     " (active)" if h.get("active") else ""))
        bridge = getattr(getattr(self, "_session", None), "bridge", None)
        lines = [
            "Houdini Agent %s" % ver,
            "OS: %s" % platform.platform(),
            "Python %s · PySide6 %s" % (sys.version.split()[0], pyside),
            "Provider / model: %s / %s" % (self._provider, self._model_name),
            "Language: %s · mode: %s" % (self._lang, getattr(self, "_mode", "")),
            "Houdini instances: %s" % ("; ".join(inst) or "none"),
            "Active bridge: %s" % ("%s:%s" % (bridge.host, bridge.port) if bridge is not None else "none"),
            "Sessions: %d" % len(getattr(self, "_sessions", []) or []),
        ]
        for k, p in self._dev_paths().items():
            lines.append("Path %s: %s" % (k, p))
        log = diagnostics.tail(self._dev_paths()["launcher_log"], 40)
        if log:
            lines += ["", "launcher.log (tail):", log]
        return "\n".join(lines)

    @Slot()
    def copyDiagnostics(self):
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(self._diagnostics_text())
        self.toast.emit(self.tr("诊断信息已复制"))

    @Slot()
    def dumpThreads(self):
        """把所有线程此刻在做什么写进 diagnostics/threads_*.txt 并打开。"""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        p = diagnostics.write_dump("threads", "手动导出")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
