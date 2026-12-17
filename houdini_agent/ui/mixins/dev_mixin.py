# -*- coding: utf-8 -*-
"""开发者菜单：打开日志 / 配置位置、不重启重新加载配置、复制诊断信息、导出线程现场。"""

from __future__ import annotations

import json
import os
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
            "update_log": data_root() / "update_apply.log",
            "update_setup_log": data_root() / "update_setup.log",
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
                tools = mcp_external.reconnect()
                servers = [s for s in mcp_external._servers.values() if not s.disabled]
                if not servers:
                    msg = self.tr("没有配置外部 MCP 服务器")
                else:
                    ok = sum(1 for s in servers if s.connected())
                    msg = self.tr("MCP 已重连：%d/%d 个服务器在线，%d 个工具") % (ok, len(servers), len(tools))
                    bad = [s.name for s in servers if not s.connected()]
                    if bad:
                        msg += self.tr("；连接失败：") + "、".join(bad)
            except Exception as e:
                msg = self.tr("MCP 重连失败：") + str(e)
            self.toast.emit(msg)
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

    # ---- 设置 → 隐私：匿名用量统计开关（写 houdini_ai.ini 的 telemetry_optout，立即生效） ----
    @Slot(result="QVariantMap")
    def telemetryState(self):
        from houdini_agent.meshy import telemetry
        env_off = any((os.environ.get(v) or "").strip().lower() in ("1", "true", "yes", "on") for v in telemetry._ENV_OFF)
        return {"enabled": bool(telemetry.is_enabled()), "env_off": env_off}

    @Slot(bool)
    def setTelemetryEnabled(self, on):
        from houdini_agent.meshy import telemetry
        if not telemetry.set_optout(not on):
            self.toast.emit(self.tr("保存设置失败"))
        else:
            self.toast.emit(self.tr("已开启匿名用量统计") if on else self.tr("已关闭匿名用量统计"))
        self.managementChanged.emit()

    # ---- 帮助 › 更新日志（「新功能」对话框） ----
    @Slot(result=str)
    def releaseNotes(self):
        from houdini_agent.utils import release_notes
        try:
            return json.dumps({"releases": release_notes.load(getattr(self, "_lang", "zh"))}, ensure_ascii=False)
        except Exception as e:
            print("[release notes] load failed:", e)
            return json.dumps({"releases": [], "error": str(e)}, ensure_ascii=False)

    # ---- 发送反馈（帮助菜单 → 发送反馈…） ----
    def _feedback_transcript(self):
        hist = list(self._session.history) if (getattr(self, "_session", None) and getattr(self._session, "history", None)) else []
        if not hist and getattr(self, "_sessions", None) and 0 <= getattr(self, "_active", -1) < len(self._sessions):
            hist = self._sessions[self._active].get("history", []) or []
        return hist

    @Slot(str, bool)
    def sendFeedback(self, text, include_chat):
        """后台打包并发送；结果经 feedbackResult(ok, message) 和 toast 告诉界面。"""
        from houdini_agent.utils import feedback
        text = str(text or "").strip()
        if not text:
            return
        try:
            from houdini_agent.meshy.telemetry import app_version, install_id
            ver, iid = app_version(), install_id()
        except Exception:
            ver, iid = "", ""
        paths = self._dev_paths()
        logs = {k: diagnostics.tail(paths[k], 300) for k in ("chat_log", "launcher_log", "bridge_log", "update_log", "update_setup_log")}
        logs.update(feedback.recent_dumps(diagnostics.diag_dir()))
        report = feedback.build_report(text, self._diagnostics_text(), logs,
                                       self._feedback_transcript() if include_chat else None, iid, ver)

        def run():
            ok, info = feedback.send(report)
            if ok:
                msg = self.tr("反馈已发送，谢谢！")
            else:
                try:
                    p = feedback.save_local(report)
                    msg = self.tr("发送失败（%s），报告已保存到：") % info + str(p)
                except OSError as e:
                    msg = self.tr("发送失败（%s）") % info + "：%s" % e
            self.feedbackResult.emit(bool(ok), msg)
            self.toast.emit(msg)
        threading.Thread(target=run, name="send-feedback", daemon=True).start()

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
