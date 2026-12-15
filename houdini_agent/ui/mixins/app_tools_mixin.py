# -*- coding: utf-8 -*-
"""ControllerAppToolsMixin — core/app_tools 模块所需的 ctx 适配层。

core/app_tools/__init__.py 文档里约定的 ctx.app_* 成员都在这里实现；
功能模块只依赖这些方法，不直接摸 Controller 的私有状态。
"""

from pathlib import Path
from houdini_agent.utils.app_dirs import data_root

from ...bridge.client import BridgeBusyError


from .. import session_runtime as _srt

_ORIGIN = object()


class ControllerAppToolsMixin:
    # ---- 调用其它工具（走完整执行链：确认门/bridge/主线程）----
    def app_run_tool(self, name, **kwargs):
        return self._tool_executor(name, **kwargs)

    # ---- 在 Houdini 主线程跑 App 受信模板代码 ----
    def app_houdini_python(self, code, timeout=None, undo_label=""):
        """在 Houdini 里执行一段 Python（经 BridgeClient.app_exec）。返回 {"success","stdout","value","error"}。"""
        sess = getattr(self, "_session", None)
        if sess is None:
            return {"success": False, "error": "没有可用的 Agent 会话", "stdout": "", "value": None}
        bridge = getattr(sess, "bridge", None)
        if bridge is not None:
            from houdini_agent.bridge import lanes
            # 多会话：与 Houdini 工具同一个按实例排队的通道（检查 + 执行整体拿住）
            try:
                with lanes.hold(bridge.host, bridge.port, should_stop=self.app_stop_requested):
                    return self._app_houdini_python_locked(bridge, code, timeout, undo_label)
            except lanes.LaneStopped:
                return {"success": False, "error": "用户已停止", "stdout": "", "value": None}
            except lanes.LaneWaitTimeout as e:
                return {"success": False, "busy": True, "error": str(e), "stdout": "", "value": None}
        return {"success": False, "error": "Houdini 未连接", "stdout": "", "value": None}

    def _app_houdini_python_locked(self, bridge, code, timeout, undo_label):
        # 与 Houdini 工具同一道检查：主线程忙就等，卡住就直接报，绝不把代码排进主线程队列干等
        state, p = self._wait_main_thread(bridge)
        if state != "ok":
            err = {"lost": "Houdini 未连接", "stopped": "用户已停止"}.get(state)
            if state == "stalled":
                err = self._stalled_result(p)["error"]
            elif state == "busy":
                err = self._busy_text(p)
            return {"success": False, "busy": state in ("busy", "stalled"), "error": err, "stdout": "", "value": None}
        try:
            res = bridge.app_exec(code, timeout=timeout or 120.0, undo_label=undo_label)
        except BridgeBusyError as e:
            return {"success": False, "busy": True, "error": str(e), "stdout": "", "value": None}
        except Exception as e:
            msg = str(e)
            if "unknown action" in msg:
                msg = ("Houdini 侧集成包版本过旧，不支持该功能。请让用户重启 Houdini"
                       "（或调用 repair_houdini_connection(action='reinstall_package') 后重启）。")
            return {"success": False, "error": msg, "stdout": "", "value": None}
        return res if isinstance(res, dict) else {
            "success": False, "error": "bridge 返回异常", "stdout": "", "value": None}

    # ---- 后台完成 → 投递给 Agent ----
    def app_enqueue_feedback(self, text, label="", sid=_ORIGIN):
        """后台完成的结果投给发起它的会话（默认按调用线程记下的会话；sid=None 投前台）。"""
        fn = getattr(self, "_enqueue_bg_feedback", None)
        if fn is not None:
            fn(text, label, _srt.current_sid() if sid is _ORIGIN else sid)

    def app_active_hip(self):
        for inst in (getattr(self, "_houdini_instances", None) or []):
            if inst.get("active") and inst.get("hip_path"):
                return inst["hip_path"]
        return ""

    def app_active_instance(self):
        for inst in (getattr(self, "_houdini_instances", None) or []):
            if inst.get("active"):
                return dict(inst)
        return {}

    def app_cache_dir(self):
        d = getattr(self, "_cache_dir", None)
        base = Path(d).parent if d else data_root()
        base.mkdir(parents=True, exist_ok=True)
        return base

    @property
    def app_session(self):
        return getattr(self, "_session", None)

    def app_model_info(self):
        info = dict(getattr(self, "_run_model_info", None) or {})
        if not info:
            info = {"model": getattr(self, "_model_name", ""),
                    "provider": getattr(self, "_provider", ""),
                    "context_limit": 128000, "supports_vision": False,
                    "mode": getattr(self, "_mode", "Agent")}
        return info

    def app_tool_progress(self, name, text):
        """工具运行中（后台线程）报一句进度；排到主线程更新那一行。"""
        try:
            self._sigToolProgress.emit(str(name), str(text or ""))
        except Exception:
            pass

    def app_stop_requested(self):
        sess = getattr(self, "_session", None)
        try:
            return bool(sess and sess.client.is_stop_requested())
        except Exception:
            return False

    def app_toast(self, text):
        try:
            self.toast.emit(text)
        except Exception:
            pass

    def _is_memory_write(self, tool_name, kwargs):
        """记忆目录内的 write_file / edit_file 不弹确认（与 Claude Code 一致）。"""
        if tool_name not in ("write_file", "edit_file"):
            return False
        try:
            from houdini_agent.core.memory_files import is_memory_path
            return is_memory_path(str((kwargs or {}).get("path") or ""))
        except Exception:
            return False

