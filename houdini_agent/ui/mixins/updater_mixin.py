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

和 Claude 桌面版一样的后台行为：
- 定时检查（默认 4 小时，官网清单 check_interval_hours 可调），有新版本就静默下载暂存；
- 已暂存的版本落后时，下载更新的版本替换它；
- 后台下载失败不打扰用户（记日志，下次检查再试），只有用户点了更新才显示失败；
- 更新暂存超过 AUTO_RESTART_HOURS 仍没重启：等 Agent 没在工作、用户 10 分钟没操作电脑时，
  自动保存并重启到新版（会话、当前会话、窗口位置都会恢复）；需要管理员授权的安装包不自动重启；
- 清单 auto_update=false 是总开关：只提示有新版本，不自动下载、不自动重启。
每一步都记到 agent_events.log（app_update 事件）。
"""

import json
import sys
import threading
import time
from PySide6.QtCore import QTimer, Slot

DEFAULT_CHECK_HOURS = 4.0
AUTO_RESTART_HOURS = 72.0
AUTO_RESTART_IDLE_S = 600


def _user_idle_seconds():
    """系统级无操作时长（秒）；拿不到返回 None（此时不自动重启）。"""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _LII(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
        info = _LII()
        info.cbSize = ctypes.sizeof(_LII)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return None


def _update_log(event, **kw):
    try:
        from houdini_agent.utils import agent_events
        agent_events.log_event("app_update", event=event, **kw)
    except Exception:
        pass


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
        """启动后与定时（默认 4 小时）：后台检查；开启静默更新时直接下载校验，就绪后提示重启。"""
        if getattr(self, "_periodic_update_timer", None) is None:
            t = QTimer(self)
            t.setInterval(int(DEFAULT_CHECK_HOURS * 3600 * 1000))
            t.timeout.connect(self.silentUpdateCheck)
            t.start()
            self._periodic_update_timer = t
            # 到期自动重启：半小时看一次（只在有暂存更新时才可能动作）
            self._update_timer("_update_restart_timer", 30 * 60 * 1000, self._maybe_auto_restart).start()
        self._run_update_check(manual=False)

    def _apply_update_policy(self, policy):
        """UI 线程：清单里的检查间隔 / 总开关。"""
        self._update_auto_allowed = policy.get("auto_update", True) is not False
        hrs = float(policy.get("check_interval_hours") or DEFAULT_CHECK_HOURS)
        t = getattr(self, "_periodic_update_timer", None)
        ms = int(hrs * 3600 * 1000)
        if t is not None and t.interval() != ms:
            t.setInterval(ms)

    def _maybe_auto_restart(self):
        """更新暂存超过 AUTO_RESTART_HOURS 还没重启：Agent 不忙、用户离开时自动重启到新版。"""
        if self._update_state != "staged" or not getattr(sys, "frozen", False):
            return
        if not self._auto_silent_update or not getattr(self, "_update_auto_allowed", True):
            return
        try:
            from houdini_agent.utils.updater import can_apply_silently_on_exit, get_staged_update
            st = self._staged_update or get_staged_update()
        except Exception:
            return
        if not st or not st.get("staged_at"):
            return
        hours = (time.time() - float(st["staged_at"])) / 3600.0
        if hours < AUTO_RESTART_HOURS:
            return
        if not can_apply_silently_on_exit(st):
            return                       # 要管理员授权的安装包：不在无人值守时弹 UAC
        if self._agent_busy():
            return _update_log("auto_restart_deferred", reason="working", pending_hours=round(hours, 1))
        idle = _user_idle_seconds()
        if idle is None or idle < AUTO_RESTART_IDLE_S:
            return _update_log("auto_restart_deferred", reason="user_active", pending_hours=round(hours, 1))
        _update_log("auto_restart", version=st.get("version"), pending_hours=round(hours, 1))
        self._proceed_update()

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
                from houdini_agent.utils.updater import (
                    _version_gt, check_update, failed_update, get_staged_update)
                staged = get_staged_update()
                failed = failed_update()
                _update_log("check_started", manual=bool(manual), staged=(staged or {}).get("version"))
                r = check_update()
                ok = isinstance(r, dict) and not r.get("error")
                if ok and r.get("source") == "manifest":
                    self._sigUpdateState.emit("policy", 0, json.dumps({
                        "auto_update": r.get("auto_update", True),
                        "check_interval_hours": r.get("check_interval_hours") or DEFAULT_CHECK_HOURS}))
                can_auto = auto_stage and not (ok and r.get("auto_update") is False)
                if staged:
                    rver = str(r.get("remote_version") or "") if ok else ""
                    if can_auto and rver and _version_gt(rver, str(staged.get("version") or "")):
                        # 暂存的版本已经落后：下载更新的版本替换它（和 Claude 一样）
                        _update_log("replacing_staged", staged=staged.get("version"), latest=rver)
                        self._download_update(rver)
                    elif failed and failed.get("version") == staged.get("version"):
                        # 上次装这个版本没成功（例如文件被 UE 占用）：显示原因，等用户点"重启以重试"
                        self._sigUpdateState.emit("failed", 0, json.dumps(failed, ensure_ascii=False))
                    else:
                        self._sigUpdateState.emit("staged", 100, json.dumps(staged, ensure_ascii=False))
                    return
                if not ok:
                    _update_log("error", stage="check", error=str((r or {}).get("error") or "")[:200])
                    if failed:
                        self._sigUpdateState.emit("failed", 0, json.dumps(failed, ensure_ascii=False))
                    elif manual:
                        self._sigUpdateState.emit("check_error", 0, str((r or {}).get("error") or "未知错误"))
                    return
                rver = str(r.get("remote_version") or "")
                if not r.get("has_update"):
                    _update_log("not_available", local=r.get("local_version"), remote=rver)
                    if manual:
                        self._sigUpdateState.emit("uptodate", 100, str(r.get("local_version") or ""))
                    return
                if failed and failed.get("version") == rver:
                    # 这个版本上次没装成功：等用户手动重试，不自动再下
                    self._sigUpdateState.emit("failed", 0, json.dumps(failed, ensure_ascii=False))
                    return
                _update_log("available", remote=rver, auto=bool(can_auto))
                if can_auto:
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
            _update_log("downloaded", version=r["staged"].get("version"), mode=r["staged"].get("mode"))
            self._sigUpdateState.emit("staged", 100, json.dumps(r["staged"], ensure_ascii=False))
        elif r.get("up_to_date"):
            self._sigUpdateState.emit("uptodate", 100, "")
        else:
            err = r.get("error") or "下载失败"
            _update_log("error", stage="download", version=version, error=str(err)[:200])
            if self._update_go:
                self._sigUpdateState.emit("download_error", 0, err)
            else:
                # 后台静默下载失败：不打扰用户，回到原状态（还有旧的暂存就保留），下次检查再试
                from houdini_agent.utils.updater import get_staged_update
                st = get_staged_update()
                self._sigUpdateState.emit("bg_download_error", 0, json.dumps(st or {}, ensure_ascii=False))

    def _on_update_state(self, state, percent, message):
        """UI 线程：工作线程发来的状态。"""
        if state == "policy":
            try:
                self._apply_update_policy(json.loads(message) or {})
            except (ValueError, TypeError):
                pass
        elif state == "bg_download_error":
            try:
                st = json.loads(message) if message else {}
            except ValueError:
                st = {}
            if st:
                self._staged_update = st
                self._set_update_state("staged", version=st.get("version", ""), progress=100)
            else:
                self._set_update_state("", progress=0)
        elif state == "downloading":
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
        elif state == "installing":
            self._quit_for_update()          # 更新脚本已在等本进程退出
        elif state == "install_error":
            self._install_failed(message)
        elif state == "download_error":
            self._update_go = False
            self._set_update_state("failed", detail="下载失败：%s" % (message or ""))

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
        self._stop_all_sessions()
        self._proceed_update()

    def _agent_busy(self):
        if self._any_running():
            return True
        if getattr(self, "_update_force", False):
            return False
        try:
            with self._meshy_bg_lock:
                return any(not (v or {}).get("done") for v in self._meshy_bg.values())
        except Exception:
            return False

    # ---- 安装阶段（主线程） ----
    # 1) Agent 正在回答或还有后台 Meshy 任务时不安装（安装要退出应用，会打断它们），
    #    进入 waiting，空闲后自动继续；
    # 2) 免安装器原子替换（mode='swap'）或用户目录静默安装直接保存退出，1 秒内无窗口换新重启；
    # 3) 装在 Program Files 等要授权的位置：后台线程里等用户处理授权窗口，通过才退出，拒绝时保持运行并可重试。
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
        t = getattr(self, "_update_wait_timer", None)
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
        _update_log("install_failed", version=self._update_version, reason=str(reason)[:200])
        self._update_applying = False
        self._update_go = False
        self._update_force = False
        self._set_update_state("failed", detail=reason)

    def _begin_install(self):
        self._update_applying = True
        self._set_update_state("installing", progress=100)
        st = self._staged_update

        def work():
            try:
                from houdini_agent.utils.updater import apply_staged_update, get_staged_update
                res = apply_staged_update(st or get_staged_update(), relaunch=True)
            except Exception as e:
                res = {"started": False, "error": "更新没有开始：%s" % e}
            _update_log("install_started" if res.get("started") else "install_not_started",
                        version=(st or {}).get("version"), mode=res.get("mode"))
            if res.get("started"):
                self._sigUpdateState.emit("installing", 100, "")
            else:
                self._sigUpdateState.emit("install_error", 0, str(res.get("error") or "未知错误"))

        threading.Thread(target=work, daemon=True).start()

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

    def _quit_for_update(self):
        """保存会话后退出，让更新器替换文件（完成后由更新器重启应用）。"""
        try:
            self._snapshot_all()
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
    def updateFailure(self):
        """更新失败的详情（原因、安装位置、日志…），「查看原因」对话框用。"""
        try:
            from houdini_agent.utils.updater import failure_report
            return failure_report(self._update_detail, self._update_version)
        except Exception as e:
            return {"reason": self._update_detail, "log": str(e)}

    @Slot()
    def openUpdateLog(self):
        from houdini_agent.utils.app_dirs import data_path
        p = data_path("update_apply.log")
        self._open_path(str(p if p.is_file() else p.parent))

    @Slot(result="QVariantMap")
    def whatsNew(self):
        """升级后首次启动：{"version"}；否则空。"""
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
