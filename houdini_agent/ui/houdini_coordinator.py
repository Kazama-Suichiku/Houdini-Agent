# -*- coding: utf-8 -*-
"""连接 Houdini 的协调器：建聊天后端、轮询 Bridge、断线重连、启动 Houdini。

桌面窗口（external_app）和命令行（cli）共用。不依赖任何窗口：选择 Houdini 版本的方式由
调用方传入 pick(installs) -> install dict | None（桌面版弹选择框，命令行在终端里选）。
"""

import threading
import time
import traceback

from PySide6.QtCore import QObject, QTimer, Signal

from houdini_agent.bridge.client import BridgeClient
from houdini_agent.launcher.houdini_discovery import (
    find_houdini_installs, install_all_packages, is_houdini_running, launch_houdini
)
from houdini_agent.core.apps import houdini_enabled
from houdini_agent.ui.bridge_session import BridgeAgentSession
from houdini_agent.utils.app_dirs import data_root, display


class HoudiniCoordinator(QObject):
    # 后台探测线程通过此信号把结果回传到主线程（跨线程 emit 默认走队列连接）。
    _probe_done = Signal(object)
    # 后台构建好的聊天后端（BridgeAgentSession，失败为 None）回传到主线程挂载。
    _session_ready = Signal(object)
    # 聊天后端已挂上（命令行等它就绪再发第一条消息）
    sessionAttached = Signal()

    def __init__(self, parent, controller, repo_root, pick, hint_bridge=True):
        super().__init__(parent)
        self.controller = controller
        self.repo_root = str(repo_root)
        self.pick = pick
        self.hint_bridge = hint_bridge      # Houdini 开着却没连上时弹提示（命令行版自己提示）
        self.bridge = BridgeClient()
        self.connected = False
        self.installs = []
        self._running_seen_at_start = False
        self._probing = False
        self._building_session = False
        self._session_build_fails = 0
        self._misses = 0            # 已连接状态下心跳连续失败次数
        self._ever_connected = False
        self.poll = QTimer(self)
        self.poll.setInterval(1500)
        # 周期探测改走非阻塞路径：在后台线程 ping，避免冻结主线程。
        self.poll.timeout.connect(self._poll_tick)
        self._probe_done.connect(self._on_poll_result)
        self._session_ready.connect(self._on_session_ready)

    def _log(self, msg):
        try:
            p = data_root() / "launcher.log"
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8") as f:
                f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + str(msg).rstrip() + "\n")
        except Exception:
            pass

    def start(self):
        """建聊天后端，Houdini 开着时探测并连接它。不弹窗让人打开 Houdini：需要时用户从首页 /
        设置「软件」页打开，或者 Agent 用启动工具打开（对话里出确认卡片）。"""
        # ★ 不等 Bridge：先把聊天后端建好。没有 Houdini 也必须能正常聊天/用 Meshy，
        #   场景工具在 Bridge 连上后自动生效（BridgeClient 每次请求现连、端口动态解析）。
        self._start_session_build()
        if houdini_enabled():
            self._enable()

    def _enable(self):
        self.installs = find_houdini_installs()
        self._ensure_packages()
        self._running_seen_at_start = is_houdini_running()
        self.poll.setInterval(1500)
        self.poll.start()
        self._poll_tick()  # 立即非阻塞探测一次（结果异步回来）
        if self.hint_bridge and self._running_seen_at_start:
            QTimer.singleShot(8000, self._hint_bridge_missing)

    def set_enabled(self, on):
        """设置「软件」页开关 Houdini：关掉时停止探测、断开（Houdini 本身不受影响），开启时重新探测。"""
        if on:
            if not self.poll.isActive():
                self._enable()
            return
        self.poll.stop()
        self.connected = False
        self._misses = 0
        try:
            self.controller.update_houdini_instances([])
            self.controller.refreshContext()
        except Exception:
            pass

    def _hint_bridge_missing(self):
        """Houdini 开着但一直没连上（多半是在装好连接组件之前打开的）：只提示，不弹窗。"""
        if not self.connected and houdini_enabled():
            self.controller.toast.emit("Houdini 已打开但还没连上：重启 Houdini 后会自动连接")

    def _ensure_packages(self):
        """给所有相关 Houdini 版本装集成包：写全部候选用户目录（注册表 Documents /
        USERPROFILE / env），并覆盖安装扫描漏掉但用户目录存在的版本。"""
        try:
            written = install_all_packages(self.repo_root, self.installs)
            self._log("packages installed: %s" % written)
        except Exception as exc:
            print("[coordinator] package install failed:", exc)
            self._log("package install failed: %s" % exc)

    @staticmethod
    def _probe():
        """并发扫描所有候选端口发现全部在线 Houdini 实例（支持同版本多开与跨版本）。
        若当前活跃端口已断开但仍有其它活实例，自动切换过去并上报。
        只允许在后台线程调用。返回 {"instances": [...], "switched_to": dict|None}。"""
        try:
            from houdini_agent.bridge import doctor
            # 心跳只用 ping（socket 线程回答）；scene_context 要排主线程，长 cook 时会把在线的 Houdini 误判成断开
            instances = doctor.discover_all_bridges(include_context=False)
            if not instances:
                return {"instances": [], "switched_to": None}
            switched_to = None
            if not any(i.get("active") for i in instances):
                doctor.adopt_port(instances[0]["port"])
                instances[0]["active"] = True
                switched_to = instances[0]
            return {"instances": instances, "switched_to": switched_to}
        except Exception:
            return {"instances": [], "switched_to": None}

    def check_bridge(self):
        """同步探测一次（仅用于用户主动触发的 prompt_relaunch；周期探测走 _poll_tick）。"""
        if self.connected:
            return True
        res = self._probe()
        instances = (res or {}).get("instances") or []
        if not instances:
            return False
        try:
            self.controller.update_houdini_instances(instances)
        except Exception:
            pass
        return self._attach()

    def _attach(self):
        """Bridge 已响应：标记连接并广播。聊天后端在启动时就已异步构建（不依赖 Bridge），
        BridgeClient 每次请求现连，场景工具自此自动生效。轮询不停止而是降频为心跳，
        这样 Houdini 关闭/重启能被发现，恢复后自动重连。"""
        if self.connected:
            return True
        self.connected = True
        self._misses = 0
        self.poll.setInterval(5000)     # 心跳档：已连接时低频巡检
        if self.controller._session is not None:
            self.controller.toast.emit("已重新连接 Houdini Bridge" if self._ever_connected
                                       else "已连接 Houdini Bridge")
            try:
                self.controller.refreshContext()
            except Exception:
                pass
        else:
            # 后端还没建好/上次构建失败：现在重试，建好后 _on_session_ready 会补报连接
            self._start_session_build()
        self._ever_connected = True
        return True

    def _on_bridge_lost(self):
        """心跳连续丢失：进入断开状态并提速轮询等待恢复（恢复后 _attach 自动重连）。"""
        self.connected = False
        self._misses = 0
        self.poll.setInterval(1500)     # 恢复快轮询
        self.controller.toast.emit("Houdini 连接已断开——聊天不受影响，重新打开 Houdini 后会自动重连")
        try:
            self.controller.refreshContext()
        except Exception:
            pass

    def _start_session_build(self):
        """后台线程构建聊天后端（LLM 会话）。构建含系统提示词/文档索引，可能耗时数秒，
        放后台线程避免卡主线程；完成后经 _session_ready 信号回主线程挂载。"""
        if (self._building_session or self.controller._session is not None
                or self._session_build_fails >= 3):
            return
        self._building_session = True

        def worker():
            session = None
            try:
                session = BridgeAgentSession(self.bridge)
            except Exception as exc:
                self._log("Chat backend init failed: %s\n%s" % (exc, traceback.format_exc()))
            try:
                self._session_ready.emit(session)   # 跨线程：队列连接，槽在主线程执行
            except Exception:
                pass

        threading.Thread(target=worker, name="HAgentSessionBuild", daemon=True).start()

    def _on_session_ready(self, session):
        """运行在主线程：挂载后台构建好的聊天后端。"""
        self._building_session = False
        if session is None:
            self._session_build_fails += 1
            if self._session_build_fails == 1:
                self.controller.toast.emit("AI 后端初始化失败，正在自动重试…")
            elif self._session_build_fails >= 3:
                self.controller.toast.emit(
                    "AI 后端多次初始化失败，聊天暂不可用。请反馈日志：" + display("launcher.log"))
            return
        if self.controller._session is not None:
            return
        self._session_build_fails = 0
        self.controller.attach_backend_session(session, announce=False)
        self.sessionAttached.emit()
        if self.connected:
            self.controller.toast.emit("已连接 Houdini Bridge")

    def _poll_tick(self):
        """周期触发：在【后台线程】做可能阻塞的探测（ping+必要时扫描，最长约 1 秒），
        避免冻结主线程——这是之前端口被占用时 GUI 卡死的根因。
        未连接时是 1.5s 快轮询等待接入；已连接时是 5s 心跳巡检断线。"""
        if self.controller._session is None:
            self._start_session_build()   # 构建失败后的自动重试（最多 3 次）
        if self._probing:
            return
        self._probing = True

        def worker():
            info = self._probe()
            try:
                self._probe_done.emit(info)   # 跨线程：队列连接，槽在主线程执行
            except Exception:
                pass

        threading.Thread(target=worker, name="HAgentBridgeProbe", daemon=True).start()

    def _on_poll_result(self, data):
        """运行在主线程：应用后台探测结果（多实例列表刷新 + 连接/断开状态机）。"""
        self._probing = False
        instances = (data or {}).get("instances") if isinstance(data, dict) else []
        switched_to = (data or {}).get("switched_to") if isinstance(data, dict) else None
        try:
            self.controller.update_houdini_instances(instances)
        except Exception:
            pass
        if instances:
            self._misses = 0
            if not self.connected:
                self._attach()
            elif switched_to:
                self.controller.toast.emit(
                    "原 Houdini 实例已关闭，已自动切换到 %s" % switched_to.get("label", "Houdini"))
                try:
                    self.controller.refreshContext()
                except Exception:
                    pass
            return
        if self.connected:
            self._misses += 1
            if self._misses >= 2:      # 连续两次心跳失败（约 10 秒）才判断开，避免抖动误报
                self._on_bridge_lost()

    def _launch(self, selected, msg):
        try:
            launch_houdini(self.repo_root, selected)
            self.controller.toast.emit(msg)
            return True
        except Exception as exc:
            self.controller.toast.emit("启动 Houdini 失败：%s" % exc)
            return False

    def show_launcher(self):
        """弹 Houdini 版本选择并启动（用户从首页 / 设置页点「打开 Houdini」时）。"""
        if not self.installs:
            self.installs = find_houdini_installs()
        selected = self.pick(self.installs)
        if selected and self._launch(selected, "已启动 Houdini，正在等待 Bridge 连接…"):
            self.poll.start()

    def launch_another(self):
        """允许在已连接一个 Houdini 的情况下再启动另一个同版本或不同版本 Houdini。"""
        if not self.installs:
            self.installs = find_houdini_installs()
        selected = self.pick(self.installs)
        if selected and self._launch(selected, "正在启动 Houdini %s，就绪后会自动出现在实例列表中…"
                                     % selected.get("version", "")):
            self.poll.setInterval(2000)
            self.poll.start()

    def prompt_relaunch(self):
        """界面上点「打开 Houdini」：先探一次 Bridge，已经能连就直接连上，否则弹版本选择启动。"""
        if not houdini_enabled():
            return
        if not self.poll.isActive():
            self._enable()
        self.connected = False
        if self.check_bridge():
            self.controller.toast.emit("已重新连接到 Houdini。")
            return
        self.show_launcher()
