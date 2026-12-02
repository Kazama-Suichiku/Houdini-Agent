# -*- coding: utf-8 -*-
"""应用更新（对齐 Claude 桌面端）。

状态 _update_state：
  ""          无更新
  checking    手动检查中
  available   有新版本、还没下载（关闭了后台静默更新）
  downloading 下载 / 解压校验中（_update_progress）
  staged      已就绪，重启即更新
  waiting     等 Agent 当前任务结束后自动重启更新
  installing  正在替换文件并重启
  failed      上次更新没有完成（_update_detail 说明原因）
界面：侧栏底部的更新卡片（侧栏收起时标题栏小按钮）；点击时 Agent 正在工作 → 前端弹窗
选择 取消 / 等它完成（updateAfterTasks）/ 仍然更新（updateNow）。
升级后首次启动用 whatsNew() 展示这一版的更新说明。
"""

import json
import sys
import threading
from ..controller_shared import QTimer, Slot


class ControllerUpdaterMixin:
    # ---------------- 状态 ----------------

    def _set_update_state(self, state, version=None, detail="", progress=None):
        self._update_state = state
        if version is not None:
            self._update_version = str(version or "").lstrip("vV")
        self._update_detail = detail
        if progress is not None:
            self._update_progress = int(progress)
        self.updateAvailableChanged.emit()

    @Slot()
    def dismissUpdate(self):
        """取消"等任务结束后更新"；其它状态无操作（就绪的更新保留，下次退出时静默应用）。"""
        if self._update_state == "waiting":
            self._stop_update_timers()
            self._update_force = False
            self._set_update_state("staged")

    # ---------------- 检查 ----------------

    @Slot()
    def silentUpdateCheck(self):
        """启动后与每 4 小时一次：后台检查；开启静默更新时直接下载校验，就绪后提示重启。"""
        if getattr(self, "_periodic_update_timer", None) is None:
            t = QTimer(self)
            t.setInterval(4 * 3600 * 1000)
            t.timeout.connect(self.silentUpdateCheck)
            t.start()
            self._periodic_update_timer = t
        self._run_update_check(manual=False)

    @Slot()
    def checkForUpdates(self):
        """菜单 / 设置里的"检查更新"：结果反映在更新卡片上，或用提示告知已是最新 / 失败。"""
        if self._update_state in ("downloading", "staged", "waiting", "installing", "checking"):
            return
        self._run_update_check(manual=True)

    def _run_update_check(self, manual):
        if self._silent_checking or self._update_state in ("downloading", "waiting", "installing"):
            return
        self._silent_checking = True
        if manual:
            self._update_prev = (self._update_state, self._update_version, self._update_detail)
            self._set_update_state("checking")
        auto_stage = bool(self._auto_silent_update and getattr(sys, "frozen", False))

        def work():
            try:
                from houdini_agent.utils.updater import check_update, failed_update, get_staged_update
                staged = get_staged_update()
                if staged:
                    self._sigUpdateState.emit("staged", 100, json.dumps(staged, ensure_ascii=False))
                    return
                failed = failed_update()
                r = check_update()
                if not isinstance(r, dict) or r.get("error"):
                    if failed:
                        self._sigUpdateState.emit("failed", 0, json.dumps(failed, ensure_ascii=False))
                    elif manual:
                        self._sigUpdateState.emit("check_error", 0, str((r or {}).get("error") or "未知错误"))
                    return
                rver = str(r.get("remote_version") or "")
                if not r.get("has_update"):
                    if manual:
                        self._sigUpdateState.emit("uptodate", 100, str(r.get("local_version") or ""))
                    return
                if failed and failed.get("version") == rver:
                    # 这个版本上次没装成功：等用户手动重试，不自动再下
                    self._sigUpdateState.emit("failed", 0, json.dumps(failed, ensure_ascii=False))
                    return
                if auto_stage:
                    self._download_update(rver)
                else:
                    self._sigUpdateState.emit("available", 0, rver)
            except Exception as e:
                if manual:
                    self._sigUpdateState.emit("check_error", 0, str(e))
            finally:
                self._silent_checking = False

        threading.Thread(target=work, daemon=True).start()

    def _download_update(self, version=""):
        """工作线程里调用：下载并预解压校验，完成后进入 staged（或继续安装）。"""
        from houdini_agent.utils.updater import stage_update
        last = [-1]

        def prog(pct):
            if pct != last[0]:
                last[0] = pct
                self._sigUpdateState.emit("downloading", int(pct), version)

        prog(0)
        r = stage_update(progress_callback=prog)
        if r.get("success") and r.get("staged"):
            self._sigUpdateState.emit("staged", 100, json.dumps(r["staged"], ensure_ascii=False))
        elif r.get("up_to_date"):
            self._sigUpdateState.emit("uptodate", 100, "")
        else:
            self._sigUpdateState.emit("download_error", 0, r.get("error") or "下载失败")

    def _on_update_state(self, state, percent, message):
        """UI 线程：工作线程发来的状态。"""
        if state == "downloading":
            self._set_update_state("downloading", version=message or None, progress=percent)
        elif state == "available":
            self._set_update_state("available", version=message, progress=0)
        elif state == "staged":
            try:
                st = json.loads(message) if message else {}
            except ValueError:
                st = {}
            if isinstance(st, dict):
                self._staged_update = st
            self._set_update_state("staged", version=(st or {}).get("version", self._update_version), progress=100)
            if self._update_go:          # 用户已点了更新：下载完直接安装
                self._try_install()
        elif state == "failed":
            try:
                d = json.loads(message) if message else {}
            except ValueError:
                d = {}
            self._set_update_state("failed", version=d.get("version", ""),
                                   detail=d.get("reason") or "上次更新没有完成")
        elif state == "uptodate":
            self._set_update_state("", progress=0)
            if message:
                self.toast.emit(self.tr("已是最新版本（v%s）") % message.lstrip("vV"))
            else:
                self.toast.emit(self.tr("已是最新版本"))
        elif state == "check_error":
            prev, ver, detail = getattr(self, "_update_prev", ("", "", ""))
            self._set_update_state(prev, version=ver, detail=detail)
            self.toast.emit(self.tr("检查更新失败：%s") % (message or "")[:120])
        elif state == "download_error":
            self._update_go = False
            self._set_update_state("failed", detail="下载失败：%s" % (message or "")[:120])

    # ---------------- 更新 ----------------

    @Slot(result=str)
    def startUpdate(self):
        """点更新卡片 / "重启以更新"。Agent 或 Meshy 后台任务正在进行时返回 "busy"，
        由前端询问：取消 / 等它完成（updateAfterTasks）/ 仍然更新（updateNow）。"""
        if self._update_state in ("downloading", "waiting", "installing", "checking"):
            return "pending"
        if not getattr(sys, "frozen", False):
            try:
                import webbrowser
                webbrowser.open("https://houdini-agent.com")
            except Exception:
                pass
            self.toast.emit(self.tr("源码运行无法就地更新，请 git pull 或从官网安装"))
            return "source"
        if self._agent_busy():
            return "busy"
        self._proceed_update()
        return "ok"

    @Slot()
    def updateAfterTasks(self):
        """等当前任务结束后自动重启更新。"""
        self._update_force = False
        self._proceed_update()

    @Slot()
    def updateNow(self):
        """仍然更新：停止 Agent，停下后立即重启更新（Meshy 后台任务不再等）。"""
        self._update_force = True
        if self._running and self._session:
            self._session.stop()
        self._proceed_update()

    def _agent_busy(self):
        if self._running:
            return True
        if getattr(self, "_update_force", False):
            return False
        try:
            with self._meshy_bg_lock:
                return any(not (v or {}).get("done") for v in self._meshy_bg.values())
        except Exception:
            return False

    def _proceed_update(self):
        from houdini_agent.utils.updater import clear_update_failed, get_staged_update
        if self._update_state == "failed":
            clear_update_failed()
        self._update_go = True
        st = (self._staged_update if self._update_state == "staged" else None) or get_staged_update()
        if st:
            self._staged_update = st
            self._try_install()
            return
        version = self._update_version
        self._set_update_state("downloading", progress=0)
        threading.Thread(target=self._download_update, args=(version,), daemon=True).start()

    def _stop_update_timers(self):
        for name in ("_update_wait_timer", "_update_watch_timer"):
            t = getattr(self, name, None)
            if t is not None:
                t.stop()

    def _update_timer(self, name, interval, slot):
        t = getattr(self, name, None)
        if t is None:
            t = QTimer(self)
            t.setInterval(interval)
            t.timeout.connect(slot)
            setattr(self, name, t)
        return t

    def _try_install(self):
        if self._agent_busy():
            if self._update_state != "waiting":
                self._set_update_state("waiting", progress=100)
            self._update_timer("_update_wait_timer", 1500, self._try_install).start()
            return
        self._stop_update_timers()
        self._begin_install()

    def _install_failed(self, reason):
        self._update_applying = False
        self._update_go = False
        self._update_force = False
        self._set_update_state("failed", detail=reason)

    def _begin_install(self):
        try:
            from houdini_agent.utils.updater import apply_staged_update, get_staged_update
            st = self._staged_update or get_staged_update()
            res = apply_staged_update(st, relaunch=True)
        except Exception as e:
            self._install_failed("应用更新失败：%s" % e)
            return
        if not res.get("started"):
            self._install_failed("应用更新失败：%s" % (res.get("error") or "未知错误"))
            return
        self._update_applying = True
        self._set_update_state("installing", progress=100)
        if not res.get("needs_watch"):
            # 免安装程序原子替换 / 无 UAC 静默安装：保存并退出，随后以新版重启
            self._quit_for_update()
            return
        # 走安装程序：可能弹管理员授权
        self._update_proc = res.get("proc")
        self._update_timer("_update_watch_timer", 300, self._install_watch).start()

    def apply_staged_on_exit(self):
        """用户正常关闭应用时（ExternalWindow.closeEvent）：后台已下载好且无需 UAC，
        则退出后静默替换且不重开窗口，下次打开即是新版。"""
        if self._update_applying or not getattr(sys, "frozen", False):
            return False
        try:
            from houdini_agent.utils.updater import (
                apply_staged_update, can_apply_silently_on_exit, get_staged_update,
            )
            st = self._staged_update or get_staged_update()
            if not st or not can_apply_silently_on_exit(st):
                return False
            self._update_applying = True
            res = apply_staged_update(st, relaunch=False)
            return bool(res.get("started"))
        except Exception:
            return False

    def _install_watch(self):
        from houdini_agent.utils.updater import install_watch_step, installer_window_visible
        proc = getattr(self, "_update_proc", None)
        code = proc.poll() if proc is not None else 0
        action, reason = install_watch_step(installer_window_visible(), code)
        if action == "wait":
            return
        self._stop_update_timers()
        self._update_proc = None
        if action == "quit":
            self._quit_for_update()
        else:
            self._install_failed(reason)

    def _quit_for_update(self):
        """保存会话后退出，让更新器替换文件（完成后由更新器重启应用）。"""
        try:
            self._snapshot_active()
            self._save_all()
        except Exception:
            pass

        def _quit():
            from PySide6.QtWidgets import QApplication
            app = QApplication.instance()
            if app is not None:
                app.closeAllWindows()
                QTimer.singleShot(200, app.quit)
        QTimer.singleShot(300, _quit)

    # ---------------- 更新说明 ----------------

    @Slot(result="QVariantMap")
    def whatsNew(self):
        """升级后首次启动：{"version", "notes"}；否则空。"""
        try:
            from houdini_agent.utils.updater import whats_new
            return whats_new() or {}
        except Exception:
            return {}

    @Slot()
    def dismissWhatsNew(self):
        try:
            from houdini_agent.utils.updater import mark_whats_new_seen
            mark_whats_new_seen()
        except Exception:
            pass

    @Slot(result=str)
    def releasesUrl(self):
        from houdini_agent.utils.updater import GITHUB_OWNER, GITHUB_REPO
        return "https://github.com/%s/%s/releases" % (GITHUB_OWNER, GITHUB_REPO)
