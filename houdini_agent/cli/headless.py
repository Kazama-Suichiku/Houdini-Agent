# -*- coding: utf-8 -*-
"""没有界面、不经过模型的工具执行环境：hagent tool / py（一次一个调用）和 hagent mcp（常驻）共用。

用的是桌面版同一个 Controller 的执行链（hooks、断连自愈、写入目标保护、检查点、Meshy、记忆、插件……），
只去掉属于界面和「自己发起一轮对话」的部分：不读写会话文件，不跑定时任务，后台任务完成后不会让模型接着干活，
而是攒进 notes，由调用方交给外部 Agent。

确认：外部 Agent 自己有权限确认，这里不再弹卡；发布到社区仍然只能在桌面版里由用户点。
"""

import base64
import contextlib
import sys
import threading
import time
import uuid

from houdini_agent.bridge.client import BridgeClient
from houdini_agent.ui.bridge_session import BridgeAgentSession
from houdini_agent.ui.controller import Controller
from houdini_agent.ui.controller_shared import ChatModel, _app_tools, _is_readonly_tool
from houdini_agent.utils.image_type import sniff

APPS = ("houdini", "unreal", "unity", "blender", "general")
# 依赖 Houdini Agent 自己的对话界面，或只对它自己的模型有意义：外部 Agent 用不上
UI_ONLY = frozenset({"add_todo", "update_todo", "ask_question", "create_plan", "update_plan_step",
                     "tool_search", "suggest_plugins", "show_video"})
TURN_IDLE_S = 600           # 常驻时隔这么久没有调用，就当作新的一轮（重新存改动前的检查点、重新锁定目标场景）


class _Muted:
    """界面信号的空实现：没有聊天行可写。"""
    def emit(self, *args):
        pass


class HeadlessController(Controller):
    RUNS_SCHEDULES = False           # 定时任务留给桌面版 / 交互式命令行执行
    # 工具按「有没有这个能力」决定怎么回答：没有对话界面，就没有卡片
    app_community_card = None
    app_community_thread_card = None
    app_add_block = None
    app_show_video = None

    def __init__(self, persistent):
        super().__init__(ChatModel())
        for n in self._ROUTED_SIGNALS:
            setattr(self, n, _Muted())
        self._watch_timer.stop()
        self._confirm_mode = False
        self.app_auto_checkpoint = persistent       # 一次一个调用时每次都是新进程，自动存档会每次都存一份
        self.notes = []
        self._notes_lock = threading.Lock()

    def _save_all(self, flush=False):
        pass

    def _await_confirm(self, tool_name, kwargs, launch=None):
        return True

    def _enqueue_bg_feedback(self, text, label="", sid=None):
        with self._notes_lock:
            self.notes.append(str(text))

    def take_notes(self):
        with self._notes_lock:
            out, self.notes = self.notes, []
        return out


class Host:
    """建好执行环境并调用工具。persistent=False：只为一个调用而开。"""

    def __init__(self, persistent=False, port=None, timeout=180.0, connectors=False):
        from PySide6.QtCore import QCoreApplication
        self.qt = QCoreApplication.instance() or QCoreApplication(["hagent"])
        self.persistent = persistent
        self.port = port
        self.ctl = HeadlessController(persistent)
        self.session = BridgeAgentSession(BridgeClient(port=port, request_timeout=timeout), connectors=connectors)
        self.session.set_tool_executor(self.ctl._tool_executor)
        self.ctl._primary_backend = self.ctl._session = self.session
        self.ctl._reset_run_state()
        self._lock = threading.Lock()
        self._active = 0
        self._last = 0.0

    def _begin(self):
        with self._lock:
            idle = not self._active
            self._active += 1
            if not idle:
                return
            self.session.client.reset_stop()
            if time.monotonic() - self._last > TURN_IDLE_S or not self._last:
                self.ctl._turn_id = uuid.uuid4().hex[:10] if self.persistent else ""
                self.ctl._meshy_turn_cache = {}
                self.ctl._turn_bridge_target = None

    def _end(self):
        with self._lock:
            self._active -= 1
            self._last = time.monotonic()

    def refresh_instances(self):
        """当前连着的 Houdini（检查点、记忆、说明文件按它找 .hip）。"""
        from houdini_agent.bridge import doctor
        items = doctor.discover_all_bridges(include_context=False)
        if self.port is not None:
            for i in items:
                i["active"] = i.get("port") == self.port
        elif items and not any(i.get("active") for i in items):
            doctor.adopt_port(items[0]["port"])
            items[0]["active"] = True
        self.ctl.update_houdini_instances(items)

    def call(self, name, args):
        if name in UI_ONLY:
            return {"success": False, "error": "%s 只在 Houdini Agent 自己的对话里可用。" % name}
        known = tool_app(name)
        if known is None and not name.startswith("mcp__"):
            return {"success": False, "error": "工具不存在或所属插件已停用：%s（用 hagent tools 查看）" % name}
        if not self.persistent and (args.get("background") or args.get("run_in_background")):
            return {"success": False, "error": "后台运行需要常驻的进程来跟踪：去掉后台参数，或通过 hagent mcp 调用。"}
        if self.port is not None and known in APPS[1:4]:
            import importlib
            importlib.import_module("houdini_agent.plugins.%s.client" % known).select(self.port)
        self._begin()
        try:
            if known in ("houdini", "general"):
                self.refresh_instances()
            res = self.ctl._tool_executor(name, **args)
        except TypeError as e:
            res = {"success": False, "error": "参数不对：%s" % e}
        finally:
            self._end()
        return res if isinstance(res, dict) else {"success": True, "result": res}

    def stop(self):
        """中断正在执行的调用（等同在界面里点停止）。"""
        self.session.stop()

    def close(self):
        from houdini_agent.core.app_tools import bg_jobs
        for job in bg_jobs.manager().list():
            if job.running:
                bg_jobs.manager().stop(job.id)


# ─────────────────────────── 工具清单 ───────────────────────────

def catalog(app=None):
    """[(软件, schema 的 function 部分)]，软件见 APPS；停用的插件不列。"""
    from houdini_agent import plugins
    from houdini_agent.bridge.doctor import CONNECTION_TOOLS
    from houdini_agent.core import apps as _apps
    from houdini_agent.ui.agent_session import _base_tools
    owner = dict.fromkeys(_apps.houdini_tool_names(), "houdini")
    for pid in APPS[1:4]:
        mod = plugins.tool_module(pid) if plugins.is_enabled(pid) else None
        owner.update({t["function"]["name"]: pid for t in getattr(mod, "TOOLS", None) or []})
    tools = _base_tools("hagent") + _app_tools.all_schemas(include_deferred=True)
    if _apps.houdini_enabled():
        tools += list(CONNECTION_TOOLS)
    seen, out = set(UI_ONLY), []
    for t in _apps.drop_disabled_tools(tools):
        fn = t["function"]
        if fn["name"] in seen:
            continue
        seen.add(fn["name"])
        where = owner.get(fn["name"], "general")
        if app is None or where == app:
            out.append((where, fn))
    return sorted(out, key=lambda x: APPS.index(x[0]))


def tool_app(name):
    return next((a for a, f in catalog() if f["name"] == name), None)


def is_readonly(name):
    return _is_readonly_tool(name) or name in _app_tools.readonly_names()


# ─────────────────────────── 结果 ───────────────────────────

def split_images(res):
    """(去掉内部字段的结果, [(base64, media type)])：截图类工具把图片放在 _viewport_image(s) 里给模型看。"""
    raw = ([res["_viewport_image"]] if res.get("_viewport_image") else []) + list(res.get("_viewport_images") or [])
    # 类型按内容认：多图的格式可以不同，标错类型模型接口会拒收
    images = [(b64, sniff(base64.b64decode(b64)) or res.get("_image_media_type") or "image/png") for b64 in raw]
    return {k: v for k, v in res.items() if not k.startswith("_")}, images


def quiet():
    """模块里的日志 print 转到标准错误：标准输出只有结果，调用方可以直接解析。"""
    return contextlib.redirect_stdout(sys.stderr)
