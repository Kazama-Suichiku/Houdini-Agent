# -*- coding: utf-8 -*-
"""界面杂项动作：右侧 Inspector 状态、溢出菜单、信息 / 确认对话框、导出聊天、剪贴板与外链。"""

import os
import sys
import uuid
from pathlib import Path

from PySide6.QtCore import Slot


class ControllerUiActionsMixin:
    # 信号与属性声明在 Controller 上（Qt 要求在 QObject 类里）

    @Slot(result="QVariantMap")
    def inspectorState(self):
        """聚合右侧 Claude-Desktop 风格 Inspector 面板所需的全部实时数据。"""
        active_inst = None
        for inst in (self._houdini_instances or []):
            if inst.get("active"):
                active_inst = inst
                break
        hip_path = (active_inst.get("hip_path") if active_inst else "") or ""
        hip_name = (active_inst.get("hip_name") if active_inst else "") or ""
        hip_dir = ""
        if hip_path:
            try:
                hip_dir = str(Path(hip_path).parent)
            except Exception:
                hip_dir = ""

        tstats = self.tokenStats() or {}
        ctx_pct = float(tstats.get("ctx_pct") or 0.0)

        meshy_acct = {}
        try:
            meshy_acct = self.meshyAccount() or {}
        except Exception:
            pass
        meshy_connected = bool(meshy_acct.get("connected"))
        meshy_balance = int(meshy_acct.get("balance", -1)) if meshy_acct.get("balance") is not None else -1

        skills_cnt = 0
        try:
            skills_cnt = len(self.skillItems() or [])
        except Exception:
            pass

        h_conn = self._get_houdini_connected_prop()
        try:
            from ...core.app_tools import mcp_external as _mcp
            mcp_cnt = sum(1 for _s in list(_mcp._servers.values()) if _s.connected())
        except Exception:
            mcp_cnt = 0
        connector_count = (1 if h_conn else 0) + (1 if meshy_connected else 0) + mcp_cnt

        bg_running = []
        bg_done = 0
        bg_fail = 0
        bg_history = []
        try:
            self._meshy_ledger_ensure()
            for t in list(self._meshy_bg.values()):
                if not isinstance(t, dict):
                    continue
                if t.get("done"):
                    bg_done += 1
                    if t.get("ok") is False:
                        bg_fail += 1
                    bg_history.append({
                        "op": str(t.get("op") or ""),
                        "label": str(t.get("label") or t.get("tool") or "Meshy"),
                        "tool": str(t.get("tool") or ""),
                        "stage": str(t.get("stage") or ""),
                        "ok": t.get("ok") is not False,
                        "summary": str(t.get("summary") or "")[:4000],
                        "started": float(t.get("started") or 0),
                        "ended": float(t.get("ended") or 0),
                    })
                else:
                    bg_running.append({
                        "op": str(t.get("op") or ""),
                        "label": str(t.get("label") or t.get("tool") or "Meshy"),
                        "stage": str(t.get("stage") or ""),
                        "progress": int(t.get("progress") or 0),
                    })
        except Exception:
            pass

        shell_running = []
        try:
            from ...core.app_tools import bg_jobs as _bg_jobs
            done_jobs = 0
            for j in _bg_jobs.manager().list():
                if j.running:
                    shell_running.append({"id": j.id, "label": j.label, "command": j.command[:400],
                                          "started": j.started})
                    continue
                if (j.ended or 0) <= getattr(self, "_bg_cleared_at", 0):
                    continue
                done_jobs += 1
                if done_jobs > 20:
                    continue
                st = j.status()
                bg_done += 1
                if st != "ok":
                    bg_fail += 1
                bg_history.append({
                    "op": j.id, "label": j.label, "tool": "execute_shell",
                    "stage": {"ok": "", "stopped": "已停止", "timeout": "超时", "oom": "内存不足被终止"}.get(st, "退出码 %s" % j.returncode),
                    "ok": st == "ok", "summary": j.tail(3000), "started": j.started, "ended": j.ended or 0,
                    "command": j.command[:400],
                })
        except Exception as e:
            print("[inspector] 读取后台命令失败:", e)

        return {
            "houdiniConnected": h_conn,
            "instanceLabel": self._get_active_instance_label(),
            "instanceCount": self._get_houdini_instance_count(),
            "hipName": hip_name,
            "hipPath": hip_path,
            "hipDir": hip_dir,
            "scenePath": self._scene_path,
            "sceneSelection": self.tr(self._scene_sel),
            "ctxPct": max(0.0, min(1.0, ctx_pct)),
            "ctxText": self._ctx_text,
            "tokenText": self._token_text,
            "meshyConnected": meshy_connected,
            "meshyBalance": meshy_balance,
            "skillsCount": skills_cnt,
            "connectorCount": connector_count,
            "running": self._running,
            "statusPhase": self._status_phase,
            "pendingOps": len(self._session_ops()),
            "bgRunning": bg_running,
            "shellRunning": shell_running,
            "bgDone": bg_done,
            "bgFail": bg_fail,
            "bgHistory": sorted(bg_history, key=lambda x: -(x["ended"] or x["started"])),
        }

    @Slot(str, result=bool)
    def stopBgJob(self, job_id):
        """任务页「停止」：终止一个后台命令（连同子进程树）。"""
        from ...core.app_tools import bg_jobs as _bg_jobs
        ok = _bg_jobs.manager().stop(job_id)
        self.bgTasksChanged.emit()
        return ok

    @Slot(str, result=str)
    def bgJobOutput(self, job_id):
        """任务页展开一条后台命令：输出尾部。"""
        from ...core.app_tools import bg_jobs as _bg_jobs
        j = _bg_jobs.manager().get(job_id)
        return j.tail(20000) if j else ""

    @Slot()
    def openHipFolder(self):
        """在系统文件管理器中打开当前 .hip 工程目录（未打开工程时打开本地缓存目录）。"""
        target = None
        for inst in (self._houdini_instances or []):
            if inst.get("active") and inst.get("hip_path"):
                p = Path(inst["hip_path"]).parent
                if p.exists():
                    target = p
                    break
        if target is None and self._cache_dir and self._cache_dir.exists():
            target = self._cache_dir
        if target is None:
            self.toast.emit(self.tr("未找到可打开的工程目录"))
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(target))
            else:
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
        except Exception as e:
            self.toast.emit(str(e))

    @Slot(result="QVariantList")
    def overflowItems(self):
        # ⋯ 菜单只保留「一次性动作」+「设置…」入口；所有配置/开关/管理器已迁到设置浮窗，
        # 不在此重复出现（迁移 = 移过去，不是复制）。
        t = self.tr
        return [
            {"label": t("设置…"), "val": "settings"},
            {"sep": True},
            {"label": self.tr("Meshy 资产库"), "val": "library"},
            {"label": t("导出对话"), "val": "export"},
            {"label": t("Token 分析"), "val": "tokens"},
            {"label": t("压缩上下文"), "val": "optimize"},
            {"label": t("缓存位置"), "val": "cache"},
            {"sep": True},
            {"label": t("清空对话"), "val": "clear"},
        ]

    @Slot(str)
    def menuAction(self, action):
        if action == "settings":
            self.openSettingsDialog.emit()
        elif action == "clear":
            self.clearChat()
        elif action == "confirm":
            self._confirm_mode = not self._confirm_mode
            self._set_pref("confirm_mode", self._confirm_mode)
            self.confirmModeChanged.emit()
            self.toast.emit(self.tr("执行前确认") + (" ON" if self._confirm_mode else " OFF"))
        elif action == "memory":
            self._memory_enabled = not self._memory_enabled
            self._set_pref("memory_enabled", self._memory_enabled)
            self.memoryChanged.emit()
            self.toast.emit(self.tr("长期记忆") + (" ON" if self._memory_enabled else " OFF"))
        elif action == "font":
            self.openFontDialog.emit()
        elif action in ("lang_zh", "lang_en"):
            self._set_language("zh" if action == "lang_zh" else "en")
        elif action == "lang_toggle":
            self._set_language("en" if self._lang == "zh" else "zh")
        elif action == "apikey":
            self._open_api_key()
        elif action == "meshy_key":
            try:
                self.openApiKeyDialog.emit("meshy")
            except Exception as e:
                print("[controller] open meshy key dialog failed:", e)
        elif action == "library":
            self.setLibraryOpen(True)
        elif action == "export":
            self._export_chat()
        elif action == "tokens":
            self._open_token_panel()
        elif action == "cache":
            self._info("缓存位置", str(self._cache_dir or "(unavailable)"))
        elif action == "update":
            self.checkForUpdates()
        elif action == "skills":
            self.openSkillsDialog.emit()
        elif action == "memory_mgr":
            self.openMemoryDialog.emit()
        elif action == "optimize":
            self._start_optimize_context()

    # ---- overflow helpers ----

    def _info(self, title, text):
        try:
            self.openInfoDialog.emit(self.tr(title), str(text)[:3000])
        except Exception as e:
            print("[controller] info:", title, text, e)

    def _request_confirm(self, title, body, fn):
        token = uuid.uuid4().hex[:10]
        self._confirm_actions[token] = fn
        self.openConfirmDialog.emit(self.tr(title), str(body), token)

    @Slot(str)
    def acceptDialogConfirm(self, token):
        fn = self._confirm_actions.pop(token, None)
        if fn:
            try:
                fn()
            except Exception as e:
                self._info("操作失败", str(e))

    @Slot(str)
    def cancelDialogConfirm(self, token):
        self._confirm_actions.pop(token, None)

    def _export_chat(self):
        # 优先用活动会话的实时历史；未连接 / 重启后会话未挂载时，回退到已恢复/已保存的会话历史，
        # 这样"看得到历史却导不出"（_session 尚为空）的情况也能正常导出。
        hist = list(self._session.history) if (self._session and getattr(self._session, "history", None)) else []
        if not hist and self._sessions and 0 <= self._active < len(self._sessions):
            hist = self._sessions[self._active].get("history", []) or []
        if not hist:
            self._info("导出对话", "当前会话没有可导出的内容。")
            return
        try:
            from houdini_agent.utils.training_data_exporter import export_chat_training_data
            # 用会话真实的系统提示导出（带 thinking 版本，与历史里注入的 <think> 引导一致）；
            # 取不到时传 None，由导出器回退到默认提示。
            sys_prompt = getattr(self._session, "system_prompt", None) if self._session else None
            path = export_chat_training_data(hist, system_prompt=sys_prompt)
            self._info("导出对话", "已导出到：\n%s" % path)
        except Exception as e:
            self._info("导出对话", "导出失败：%s" % e)

    @Slot(str, result=bool)
    def copyToClipboard(self, text):
        try:
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.clipboard().setText(text or "")
            self.toast.emit("已复制")
            return True
        except Exception as e:
            print("[controller] copy failed:", e)
            self.toast.emit("复制失败：%s" % e)
            return False

    @Slot(str, result=bool)
    def createWrangle(self, code):
        if not self._session or not (code or "").strip():
            self.toast.emit("无法创建 Wrangle：后端不可用或代码为空")
            return False
        try:
            res = self._session.mcp.execute_tool("create_wrangle_node", {"vex_code": code})
            ok = isinstance(res, dict) and res.get("success")
            self.toast.emit("已创建 Wrangle 节点" if ok else "创建 Wrangle 失败")
            self.refreshContext()
            return bool(ok)
        except Exception as e:
            self.toast.emit("创建 Wrangle 失败：%s" % e)
            return False

    @Slot(str)
    def openExternalUrl(self, url):
        try:
            import webbrowser
            if url:
                webbrowser.open(url)
        except Exception:
            pass

    # ---- external browser / Meshy 网页入口 ----
    def _open_browser(self, url):
        """在系统默认浏览器打开一个 URL（PySide6/2 兼容）。"""
        try:
            from PySide6.QtGui import QDesktopServices
            from PySide6.QtCore import QUrl
            QDesktopServices.openUrl(QUrl(url))
        except Exception as e:
            print("[controller] open url failed:", e)
            try:
                self.toast.emit(self.tr("无法打开链接：") + str(url))
            except Exception:
                pass
