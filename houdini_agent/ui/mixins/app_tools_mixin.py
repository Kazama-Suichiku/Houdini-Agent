# -*- coding: utf-8 -*-
"""ControllerAppToolsMixin — core/app_tools 模块所需的 ctx 适配层。

core/app_tools/__init__.py 文档里约定的 ctx.app_* 成员都在这里实现；
功能模块只依赖这些方法，不直接摸 Controller 的私有状态。
"""

import json
import time
from pathlib import Path


class ControllerAppToolsMixin:
    # ---- 调用其它工具（走完整执行链：确认门/bridge/主线程）----
    def app_run_tool(self, name, **kwargs):
        return self._tool_executor(name, **kwargs)

    # ---- 在 Houdini 主线程跑 App 受信模板代码 ----
    def app_houdini_python(self, code, timeout=None, undo_label=""):
        """返回 {"success","stdout","value","error"}。
        bridge 模式：BridgeClient.app_exec；嵌入模式：Qt 主线程槽执行 __app_exec__。"""
        sess = getattr(self, "_session", None)
        if sess is None:
            return {"success": False, "error": "没有可用的 Agent 会话", "stdout": "", "value": None}
        bridge = getattr(sess, "bridge", None)
        if bridge is not None:
            try:
                res = bridge.app_exec(code, timeout=timeout or 120.0, undo_label=undo_label)
            except Exception as e:
                msg = str(e)
                if "unknown action" in msg:
                    msg = ("Houdini 侧集成包版本过旧，不支持该功能。请让用户重启 Houdini"
                           "（或调用 repair_houdini_connection(action='reinstall_package') 后重启）。")
                return {"success": False, "error": msg, "stdout": "", "value": None}
            self._last_activity = time.monotonic()
            return res if isinstance(res, dict) else {
                "success": False, "error": "bridge 返回异常", "stdout": "", "value": None}
        # 嵌入模式（App 跑在 Houdini 进程里）：复用主线程投递通道
        res = self._tool_executor("__app_exec__", code=code, undo_label=undo_label)
        return res if isinstance(res, dict) else {
            "success": False, "error": "执行失败", "stdout": "", "value": None}

    # ---- 后台完成 → 投递给 Agent ----
    def app_enqueue_feedback(self, text, label=""):
        fn = getattr(self, "_enqueue_bg_feedback", None)
        if fn is not None:
            fn(text, label)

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
        base = Path(d).parent if d else Path.home() / ".houdini_agent"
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
                    "think_tags": True, "mode": getattr(self, "_mode", "Agent")}
        return info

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

    # ---- 主线程侧：__app_exec__ 伪工具 ----
    @staticmethod
    def _app_exec_main(kwargs):
        from houdini_agent.bridge import app_exec
        return app_exec.run(str(kwargs.get("code") or ""), str(kwargs.get("undo_label") or ""))

    @staticmethod
    def _app_dump(obj):
        return json.dumps(obj, ensure_ascii=False, default=str)
