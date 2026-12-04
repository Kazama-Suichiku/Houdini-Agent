# -*- coding: utf-8 -*-
"""UI Controller: state + slots + signals exposed to the web front end through
web_bridge.WebBridge (mixins under houdini_agent/ui/mixins/)."""

import base64
import collections
import copy
import hashlib
import json
import os
import re
import sys
import threading
import time
import uuid
from pathlib import Path
from houdini_agent.utils.app_dirs import data_root, display

from PySide6.QtCore import Property, QObject, QSettings, QTimer, Signal, Slot

from houdini_agent.utils import model_catalog as catalog
from .controller_shared import (
    CONFIRM_TOOLS, CONTEXT_LIMITS, MESHY_BATCH_TOOLS, MESHY_LOCAL_TOOLS, MESHY_NETWORK_TOOLS,
    MESHY_VISION_TOOLS, MODEL_MAP, PLAN_TOOL_ASK_QUESTION, PLAN_TOOL_CREATE, PLAN_TOOL_UPDATE_STEP,
    PROVIDER_LABELS, UI_EN, VISION_MODELS, BlockModel,
    _BRIDGE_LOST_MSG, _app_tools, _is_readonly_tool, _meshy, tool_bucket,
)
from ..bridge.client import BridgeBusyError
from ..bridge import lanes as _lanes
from . import session_runtime as _srt
from .controller_shared import ChatModel
from .mixins import (
    ControllerAppToolsMixin,
    ControllerBridgeMixin,
    ControllerDevMixin,
    ControllerFileToolsMixin,
    ControllerManagementMixin,
    ControllerMarkdownMixin,
    ControllerMeshyMixin,
    ControllerPlanMixin,
    ControllerScenePanelMixin,
    ControllerSlashMixin,
    ControllerSubscriptionMixin,
    ControllerSuggestMixin,
    ControllerUpdaterMixin,
    ControllerWorkbenchMixin,
)


class Controller(
    ControllerAppToolsMixin,
    ControllerBridgeMixin,
    ControllerDevMixin,
    ControllerFileToolsMixin,
    ControllerManagementMixin,
    ControllerMarkdownMixin,
    ControllerMeshyMixin,
    ControllerPlanMixin,
    ControllerScenePanelMixin,
    ControllerSlashMixin,
    ControllerSubscriptionMixin,
    ControllerSuggestMixin,
    ControllerUpdaterMixin,
    ControllerWorkbenchMixin,
    QObject,
):
    providerChanged = Signal()
    modelChanged = Signal()
    effortChanged = Signal()       # 推理强度可选项 / 当前值变化（换供应商、换模型、手动选择）
    promptSuggestionChanged = Signal()          # 输入框占位符里的"预测下一句"
    promptSuggestionEnabledChanged = Signal()
    _sigSuggest = Signal(str, int)              # (预测文本, 生成代号) → 主线程
    sceneChanged = Signal()
    runningChanged = Signal()
    stoppingChanged = Signal()   # 已请求停止、等待生效的过渡态
    sessionsChanged = Signal()
    confirmModeChanged = Signal()
    memoryChanged = Signal()
    imagesChanged = Signal()
    fontScaleChanged = Signal()
    langChanged = Signal()
    askDeleteSessionChanged = Signal()
    customProvidersChanged = Signal()
    appearanceChanged = Signal()
    _sigInfo = Signal(str, str)           # title, body -> info dialog
    _sigSub = Signal(str, str)            # worker -> main: ChatGPT 订阅状态事件 (kind, json)
    _sigModels = Signal(str)              # worker -> main: 模型目录刷新结果 (json -> _on_models_refreshed)
    _sigOptimizeDone = Signal(str)        # worker -> main: 手动上下文压缩结果 (json -> _on_optimize_done)
    tokensChanged = Signal()
    pendingOpsChanged = Signal()
    batchResolved = Signal(str)           # "kept"/"reverted" -> resolve all pending node-op rows
    statusChanged = Signal()              # running phase label
    updateAvailableChanged = Signal()
    autoSilentUpdateChanged = Signal()
    toast = Signal(str)                   # transient message
    nodePathsChanged = Signal()           # @ 补全的场景节点列表刷新完（后台线程）
    feedbackResult = Signal(bool, str)    # 发送反馈的结果（ok, 给用户看的说明）
    prefillComposer = Signal(str)         # text -> 预填输入框并聚焦（库里"+用 Meshy 生成"）
    requestOpenHoudini = Signal()         # 断开时请求外部协调器弹启动器/重连 Houdini
    requestLaunchAnotherHoudini = Signal()  # 多开：请求外部协调器再启动另一个 Houdini
    houdiniInstancesChanged = Signal()    # 在线 Houdini 实例列表或当前活跃实例变化
    _sigInstances = Signal(str)           # worker -> main: 扫描到的实例列表 JSON
    openFontDialog = Signal()             # request the font-size slider popup
    openTokenDialog = Signal()            # request the token analytics popup
    openInfoDialog = Signal(str, str)      # title, body
    openSubscriptionDialog = Signal()      # 打开「ChatGPT 订阅」登录对话框
    subscriptionChanged = Signal()         # 订阅状态变化（界面重新取 subscriptionStatus()）
    openApiKeyDialog = Signal(str)         # provider
    openConfirmDialog = Signal(str, str, str)  # title, body, token
    planExecutionStarted = Signal()
    planConfirmFailed = Signal(str)
    managementChanged = Signal()
    openSkillsDialog = Signal()
    openMemoryDialog = Signal()
    openSettingsDialog = Signal()         # request the unified settings window
    modelsChanged = Signal()              # 模型目录已更新（MODEL_MAP 被后台刷新改写）
    modelsRefreshingChanged = Signal()    # 刷新开始/结束
    imageModelChanged = Signal()          # 默认生图模型或 Codex 生图模型目录变化
    codexImageRefreshingChanged = Signal()
    _sigCodexImageRefresh = Signal(str)   # worker -> main: Codex 生图模型同步结果 JSON

    # worker -> main thread：本轮的流式输出 / 卡片 / 结束等走 RoutedSignal（__init__ 里创建，
    # 带上发出它的会话运行时，见 session_runtime）；_sigRouted 只负责把排队的调用唤到主线程。
    _ROUTED_SIGNALS = (
        "_sigThink", "_sigContent", "_sigSteered", "_sigToolCall", "_sigToolResult",
        "_sigToolProgress", "_sigDone", "_sigNodeOp", "_sigPlan", "_sigPlanStep",
        "_sigConfirm", "_sigAskQ", "_sigResolveCard", "_sigImage", "_sigTodo", "_sigShell",
        "_sigStatus", "_sigPreview", "_sigPlanStream", "_sigCompaction", "_sigMeshyProgress",
    )
    _sigRouted = Signal()
    _sigMeshyAccount = Signal(str)   # json {connected, balance, error} -> main thread
    _sigDeliverBg = Signal()         # a backgrounded Meshy task finished -> feed agent
    # 画廊已移除：无 _sigShowBgGallery（后台生图完成走 _enqueue_bg_feedback → MeshyCard）
    libraryOpenChanged = Signal()
    libraryChanged = Signal()        # items list changed
    libraryLoadingChanged = Signal()
    meshyAccountChanged = Signal()   # connection / balance changed
    navHistoryChanged = Signal()     # 会话前后导航栈变化
    bgTasksChanged = Signal()        # 后台任务状态变化（右侧 Inspector 实时更新）
    queueChanged = Signal()          # 运行中排队发送列表变化
    scenePanelsData = Signal(str)    # 场景面板：当前 .hip 的面板定义 + 控件状态 / 当前值（JSON）
    projectsChanged = Signal()       # 项目工作区（.hip 绑定）变化
    watchTasksChanged = Signal()     # 定时/值班任务变化
    paletteUiAction = Signal(str)    # 命令面板触发的纯 UI 动作
    desktopNotify = Signal(str, str) # (title, body) -> 桌面托盘通知
    # worker -> main thread, BLOCKING (Houdini tool execution)
    # worker -> main thread: 连接自愈/修复成功后刷新上下文条（场景路径/选择）
    _sigCtxRefresh = Signal()
    # worker -> main thread: 应用内更新状态机 (state, percent, message)
    _sigUpdateState = Signal(str, int, str)
    # worker -> main thread: 检查到新版本，显示更新横幅。必须走信号：在 Python 后台线程里
    # 调 QTimer.singleShot 回调永远不会执行（该线程没有事件循环），横幅因此从未出现过。

    def __init__(self, model, parent=None):
        super().__init__(parent)
        # 会话运行时：先于任何 RUN_ATTRS 字段建立（见 session_runtime）
        _srt.install_thread_context()
        self._view_model = model          # 界面绑定的聊天行模型（始终显示前台会话）
        self._bg_rts = {}                 # 会话 id -> 转入后台仍在跑的运行时
        self._backend_pool = []           # 空闲的后端会话（AIClient + 历史容器），新运行时复用
        self._primary_backend = None
        self._routed = collections.deque()
        self._routed_lock = threading.Lock()
        self._sigRouted.connect(self._drain_routed)
        for _n in self._ROUTED_SIGNALS:
            setattr(self, _n, _srt.RoutedSignal(self))
        self._fg_rt = self._new_rt(None)
        self._model = model
        self._provider = "duojie"
        self._model_name = MODEL_MAP["duojie"][0]
        # 自定义供应商列表（每个含 name/base_url/api_key/anthropic/models[]，
        # 每个模型带 name/context/vision）。激活键形如 "custom:<id>"。
        self._custom_providers = []
        self._mode = "Agent"
        self._confirm_mode = False
        self._memory_enabled = True
        self._ask_delete_session = True   # 删除会话前弹确认（可在设置里关）
        self._auto_silent_update = True   # 后台自动静默下载更新（类似 Claude 桌面版，重启即生效）
        self._staged_update = None        # 已后台下载校验就绪的暂存更新元数据
        self._update_applying = False     # 防止退出时重复拉起更新器
        self._silent_checking = False
        self._font_scale = 1.0
        # 外观（主题/强调色/字体方案/密度）——前端 ThemeSync 据此换肤
        self._app_theme = "noir"          # noir | graphite | midnight | day
        self._accent_key = "warm"         # warm | steel | celadon | clay | neutral
        self._font_family_key = "editorial"  # editorial | modern | mono
        self._density_key = "normal"      # compact | normal | roomy
        self._default_image_model = ""    # ""=自动（未配 Meshy Key 且已登录 Codex 时自动走 Codex，否则 Meshy GPT Image 2.6 Flare）
        self._codex_image_refreshing = False
        self._houdini_instances = []      # 多实例列表：[{port, pid, houdini, hip_name, hip_path, path, selection, active, label}]
        self._init_scene_panels()
        self._scanning_instances = False
        self._scene_path = "/obj"
        self._scene_sel = "未选择节点"
        self._running = False
        self._stopping = False      # stop 已请求、尚未生效（等当前工具完成/超时）
        self._pending_images = []   # [(b64, media_type)]，长边已缩到 IMAGE_MAX_EDGE
        self._pending_thumbs = []   # 与 _pending_images 一一对应的输入框缩略图 data URI
        self._last_attached_images = []  # 本轮用户附带图片(data URI)，供 meshy 图生图回退
        self._interactive = {}      # cid/qid -> queue.Queue (confirm / ask_question)
        self._confirm_actions = {}  # token -> callable
        self._int_seq = 0
        # Meshy 云资产库（侧滑抽屉）
        self._library_open = False
        self._library_loading = False
        # Meshy 账号（API Key 即登录凭证）
        self._meshy_balance = -1        # -1 = 未知/未校验
        self._meshy_account_busy = False
        # Meshy 后台任务
        self._meshy_bg = {}             # op -> 任务进度 dict（供 meshy_task_status 查询）
        from ..core.app_tools import bg_jobs as _bg_jobs
        _bg_jobs.manager().subscribe(self.bgTasksChanged.emit)   # 后台命令开始 / 结束 → 任务页刷新
        from ..utils import memguard as _memguard
        _memguard.start(lambda text: self.app_enqueue_feedback(text, "内存保护"))   # 连着的 Houdini / UE 不许吃光系统内存
        self._meshy_ledger_loaded = False
        self._meshy_bg_requests = {}    # op -> threading.Event（请求转入后台）
        self._meshy_bg_feedback = []    # 已完成、待投递给 agent 的结果文本
        self._meshy_bg_lock = threading.Lock()
        # 用量按会话记（随会话持久化），_load_active 时绑定到当前会话的 usage
        self._token_stats = self._new_token_stats()
        self._ctx_anchor = None     # 最近一次请求的真实上下文：{"tokens", "hist_len"}
        self._ctx_ratio = 1.0       # 字符估算的校准系数（真实 / 估算），每轮结束更新
        self._call_records = []
        self._ctx_text = "0 / 200k"
        self._token_text = "0 tokens"
        self._status_phase = ""      # "", thinking, generating, tool:<name>, planning
        self._pending_ops = 0
        self._update_state = ""        # 见 updater_mixin 模块说明
        self._update_version = ""      # 目标版本
        self._update_detail = ""       # failed 时的原因
        self._update_progress = 0
        self._update_go = False        # 用户已点更新：下载完直接安装
        self._update_force = False     # "仍然更新"：不再等 Meshy 后台任务
        # 模型目录刷新（refreshModels）：_models_updated_at 从磁盘缓存推断（"HH:MM" 或 ""）
        self._models_refreshing = False
        self._models_refresh_quiet = False
        self._models_updated_at = self._cached_models_updated_at()
        self._node_name_map = {}     # bare name -> full path (for resolve)
        from houdini_agent.utils.lang import get_language
        self._lang = get_language()

        # 模型目录：同步、无网络地从磁盘缓存回填（merge 策略下静态表 + live 缓存合并；
        # 无缓存/坏缓存时 catalog 返回静态表，此处回填等价于静态表本身）
        try:
            for _p in catalog.PROVIDER_SOURCES:
                _ids = catalog.provider_model_ids(_p)
                if _ids:
                    MODEL_MAP[_p] = list(_ids)
        except Exception:
            pass

        self._load_custom_providers()
        self._load_prefs()

        # Meshy 用量埋点：app 进程启动后台上传线程，补传上次遗留的 spool
        try:
            from houdini_agent.meshy import telemetry as _meshy_telemetry
            _meshy_telemetry.start()
        except Exception:
            pass

        # Bridge 会话由独立程序在后台建立后挂上（external_app）
        self._session = None

        # re-apply persisted custom-provider config; avoid a stranded provider state
        self._load_custom()
        if self._is_custom_key(self._provider):
            p = self._custom_provider(self._provider)
            names = self._provider_model_names(self._provider)
            if p is None or not names:
                # 该自定义供应商已被删除/无模型：回退到内置默认
                self._provider = "duojie"
                self._model_name = MODEL_MAP["duojie"][0]
            elif self._model_name not in names:
                self._model_name = names[0]

        # tool-exec marshalling

        # node-operation undo contexts: opId -> {op, paths, snapshot}
        self._op_ctx = {}
        self._op_seq = 0

        # plan mode state
        self._plan_phase = "idle"   # idle | planning | awaiting | executing
        self._plan_row = None
        self._plan_payload = None
        self._plan_idmap = {}
        self._pending_plan_confirm = False
        self._plan_revision_mode = False

        # multi-session + persistence
        self._cache_dir = self._session_cache_dir()
        self._saved_refs = {}   # session id -> 上次写盘时的签名（只重写有变化的会话）
        self._sessions = []     # [{id, title, rows, history, pinned, parent_id, updated}]
        self._active = 0
        self._nav_history = []
        self._nav_pos = -1
        self._add_session()
        self._fg_rt.sid = self._sessions[0]["id"]
        self._push_nav(self._sessions[0]["id"])
        self._bind_usage(self._sessions[0])
        self._init_workbench()
        # 定时任务调度器（App 打开即补发错过的任务，每 30s 检查）
        try:
            from ..core.app_tools import schedule_tools as _sched
            _sched.start(self)
        except Exception as e:
            print("[controller] scheduler unavailable:", e)

        # streaming UI updates (queued onto main thread)
        self._sigThink.connect(self._ui_think)
        self._sigContent.connect(self._ui_content)
        self._sigSteered.connect(self._ui_steered)
        self._sigToolCall.connect(self._ui_tool_call)
        self._sigToolResult.connect(self._ui_tool_result)
        self._sigToolProgress.connect(self._ui_tool_progress)
        self._sigDone.connect(self._ui_done)
        self._sigNodeOp.connect(self._ui_node_op)
        self._sigPlan.connect(self._ui_plan)
        self._sigPlanStep.connect(self._ui_plan_step)
        self._sigConfirm.connect(self._ui_confirm)
        self._sigAskQ.connect(self._ui_askq)
        self._sigResolveCard.connect(self._ui_resolve_card)
        self._sigImage.connect(self._ui_image)
        self._sigTodo.connect(self._ui_todo)
        self._sigMeshyProgress.connect(self._ui_meshy_progress)
        self._sigMeshyAccount.connect(self._ui_meshy_account)
        self._sigDeliverBg.connect(self._flush_bg_feedback)
        self._sigShell.connect(self._ui_shell)
        self._sigStatus.connect(self._ui_status)
        self._sigPreview.connect(self._ui_preview)
        self._sigPlanStream.connect(self._ui_plan_stream)
        self._sigInfo.connect(self._info)
        self._sigSub.connect(self._on_sub_event)
        self._sigModels.connect(self._on_models_refreshed)
        self._sigOptimizeDone.connect(self._on_optimize_done)
        self._sigCompaction.connect(self._ui_compaction)
        self._optimizing = False
        self._sigCodexImageRefresh.connect(self._on_codex_image_refreshed)
        self._sigInstances.connect(self._on_instances_scanned)
        self.subscriptionChanged.connect(self.imageModelChanged)
        self.langChanged.connect(self.imageModelChanged)
        self.langChanged.connect(self.houdiniInstancesChanged)
        self.meshyAccountChanged.connect(self.imageModelChanged)
        self.providerChanged.connect(self.effortChanged)
        self.modelChanged.connect(self.effortChanged)
        self.langChanged.connect(self.effortChanged)
        # 换供应商 / 模型后立刻刷新底部上下文上限（以前要等一轮结束才更新，会显示旧模型的上限）
        self.providerChanged.connect(self._schedule_ctx_refresh)
        self.modelChanged.connect(self._schedule_ctx_refresh)
        self._effort_by_model = {}      # model -> 用户选的推理强度（QSettings 持久化）
        try:
            _raw = QSettings("HoudiniAI", "Assistant").value("reasoning_effort", "")
            _d = json.loads(_raw) if _raw else {}
            if isinstance(_d, dict):
                self._effort_by_model = {str(k): str(v) for k, v in _d.items()}
        except Exception:
            pass
        self._sub = {"busy": False, "phase": "", "message": "", "progress": 0,
                     "loginUrl": "", "deviceUrl": "", "deviceCode": ""}
        self._sigCtxRefresh.connect(self.refreshContext)
        self._sigUpdateState.connect(self._on_update_state)

        # coalesce UI flushes to ~25fps (avoids O(N^2) re-render on long runs)
        self._library_init()
        self._suggest_init()
        self._answer_dirty = False

        # per-run state
        self._ai_row = None
        self._compaction_block = None   # 进行中的自动压缩状态行（_ui_compaction）
        self._opt_block = None          # 手动压缩的状态行与它所在行的 BlockModel
        self._opt_bm = None
        self._bm = None
        self._reset_run_state()

        # 启动后若模型目录缓存过期（>6h 或无缓存），在事件循环里静默后台刷新一次；
        # 不在构造函数里做网络请求，避免阻塞启动
        QTimer.singleShot(4000, self._auto_refresh_models_if_stale)

    @staticmethod
    def _session_cache_dir():
        try:
            here = Path(__file__).resolve()
            if getattr(sys, "frozen", False) or "_internal" in here.parts:
                base = data_root()
                return base / "qml_sessions"
            from shared.common_utils import get_cache_dir   # 测试的 conftest 把它重定向到临时目录
            return Path(get_cache_dir()) / "qml_sessions"
        except Exception:
            return None

    def attach_backend_session(self, session, announce=True):
        """Attach a late-created backend session, used by the external launcher.
        announce=False：启动时静默挂载（此时 Bridge 未必已连上，不该提示"已连接"）。
        它挂给前台会话；之后其它会话的运行时按它的类型另建后端（_acquire_backend）。"""
        self._primary_backend = session
        self._session = session
        try:
            self._session.set_tool_executor(self._tool_executor)
        except Exception:
            pass
        try:
            self._load_custom()
        except Exception:
            pass
        try:
            if self._sessions:
                cur = self._sessions[self._active]
                self._session.load_conversation(copy.deepcopy(cur.get("history", [])), cur.get("ctx_state"))
        except Exception:
            pass
        self.houdiniInstancesChanged.emit()
        self.scanHoudiniInstances()
        self.refreshContext()
        self._refresh_tokens()      # 后端是异步挂上的：之前算出的上下文是 0，这里补算
        if announce:
            self.toast.emit("已连接 Houdini Bridge")

    # ---- 会话运行时（多个会话同时运行，见 session_runtime） ----
    def _cur_rt(self):
        rt = _srt.current()
        if rt is not None and rt.owner is self:
            return rt
        fg = self.__dict__.get("_fg_rt")
        if fg is None:
            fg = self.__dict__["_fg_rt"] = _srt.SessionRuntime(self)
        return fg

    def foreground_scope(self):
        """在这段代码里，代理字段读写前台会话（界面读属性时用，见 web_bridge）。"""
        return _srt.use(None)

    def _new_rt(self, sid, inherit=None):
        rt = _srt.SessionRuntime(self, sid)
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(40)          # 合并刷新 ~25fps（长回复不做 O(N^2) 重绘）
        timer.timeout.connect(lambda rt=rt: self._run_in(rt, self._do_flush))
        rt.vals.update({
            "_session": None, "_model": self._view_model, "_flush_timer": timer,
            "_running": False, "_stopping": False, "_status_phase": "",
            "_bm": None, "_ai_row": None, "_steer_queue": [], "_queued_prompts": [],
            "_session_allowed_tools": set(), "_plan_phase": "idle", "_plan_row": None,
            "_plan_payload": None, "_plan_idmap": {}, "_pending_plan_confirm": False,
            "_plan_revision_mode": False, "_token_stats": self._new_token_stats(),
            "_ctx_anchor": None, "_ctx_ratio": 1.0, "_last_attached_images": [],
            "_panels_turn": {"touched": set(), "updated": set(), "created": [], "nudged": False},
        })
        if inherit is not None:
            for n in _srt.INHERITED_ATTRS:
                if n in inherit.vals:
                    rt.vals[n] = inherit.vals[n]
        with _srt.use(rt):
            self._reset_run_state()
        return rt

    def _run_in(self, rt, fn, *args):
        if not rt.alive:
            return None
        with _srt.use(rt):
            return fn(*args)

    def _later(self, ms, fn):
        """QTimer.singleShot，但回调在排定它的会话运行时里执行；期间该运行时不会被回收或改作他用。"""
        rt = self._cur_rt()
        sid = rt.sid
        rt.pending += 1

        def fire():
            rt.pending -= 1
            if rt.alive and rt.sid == sid:
                self._run_in(rt, fn)
            self._maybe_retire(rt)
        QTimer.singleShot(ms, fire)

    def _post_routed(self, slots, args):
        rt = self._cur_rt()
        if threading.current_thread() is threading.main_thread():
            with _srt.use(rt):
                _srt.run_slots(slots, args)
            return
        with self._routed_lock:
            self._routed.append((rt, slots, args))
        self._sigRouted.emit()

    @Slot()
    def _drain_routed(self):
        while True:
            with self._routed_lock:
                if not self._routed:
                    return
                rt, slots, args = self._routed.popleft()
            if rt.alive:
                with _srt.use(rt):
                    _srt.run_slots(slots, args)

    def _acquire_backend(self):
        """新运行时的后端会话：优先复用空闲的，否则按已挂载后端的类型新建（共享同一个 Bridge 客户端）。"""
        if self._backend_pool:
            return self._backend_pool.pop()
        prim = self._primary_backend
        if prim is None:
            return None
        try:
            bridge = getattr(prim, "bridge", None)
            b = type(prim)(bridge=bridge) if bridge is not None else type(prim)()
            b.set_tool_executor(self._tool_executor)
            return b
        except Exception as e:
            print("[controller] backend for new session failed:", e)
            return None

    def _drop_rt(self, rt):
        rt.alive = False
        t = rt.vals.get("_flush_timer")
        if t is not None:
            t.stop()
            t.deleteLater()
        b = rt.vals.get("_session")
        if b is not None and len(self._backend_pool) < 2:
            self._backend_pool.append(b)
        rt.vals.clear()

    def _maybe_retire(self, rt):
        """后台会话跑完、没有待发消息：存盘后回收它的运行时（再切回来时从会话记录加载）。"""
        if rt is self._fg_rt or self._bg_rts.get(rt.sid) is not rt or rt.busy():
            return
        self._run_in(rt, self._snapshot_active)
        del self._bg_rts[rt.sid]
        self._drop_rt(rt)
        self._save_all()
        self.sessionsChanged.emit()

    def _stop_all_sessions(self):
        for rt in [self._fg_rt] + list(self._bg_rts.values()):
            b = rt.vals.get("_session")
            if rt.running and b is not None:
                b.stop()

    def _notify_background_wait(self):
        """后台会话停在确认卡 / 提问卡上：提示用户切过去处理。"""
        rt = self._cur_rt()
        if rt is self._fg_rt:
            return
        title = (self._rt_session(rt) or {}).get("title") or ""
        msg = self.tr("「%s」在等你确认，切到该会话处理") % title
        self.toast.emit(msg)
        self.desktopNotify.emit(title or "Houdini Agent", msg)

    def _running_sids(self):
        out = {rt.sid for rt in self._bg_rts.values() if rt.running}
        if self._fg_rt.running:
            out.add(self._fg_rt.sid)
        return out

    def _any_running(self):
        return bool(self._running_sids())

    def _rt_session(self, rt=None):
        """运行时所属会话的记录（没有绑定会话的裸控制器退回当前会话）。"""
        sid = (rt or self._cur_rt()).sid
        if sid is None:
            return self._sessions[self._active] if self._sessions else None
        for s in self._sessions:
            if s["id"] == sid:
                return s
        return None

    def _snapshot_all(self):
        self._snapshot_active()
        for rt in list(self._bg_rts.values()):
            self._run_in(rt, self._snapshot_active)

    def _other_runs_on_hip(self, hip):
        """除当前会话外，正在跑、且目标是同一个 .hip 的会话标题。"""
        if not hip:
            return []
        me = self._cur_rt()
        out = []
        for rt in [self._fg_rt] + list(self._bg_rts.values()):
            if rt is me or not rt.running:
                continue
            b = rt.vals.get("_session")
            if b is not None and os.path.normcase(str(getattr(b, "active_hip", "") or "")) == os.path.normcase(hip):
                s = self._rt_session(rt)
                out.append((s or {}).get("title") or rt.sid)
        return out

    @staticmethod
    def _log_external(msg):
        try:
            p = data_root() / "launcher.log"
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8") as f:
                f.write(str(msg).rstrip() + "\n")
        except Exception:
            pass

    @staticmethod
    def _log_chat(role, text):
        try:
            p = data_root() / "chat.log"
            p.parent.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            body = str(text or "").strip()
            if not body:
                return
            with p.open("a", encoding="utf-8") as f:
                f.write("\n[%s] %s\n%s\n" % (stamp, role, body))
        except Exception:
            pass

    # ---- prefs ----
    @staticmethod
    def _qbool(v, default):
        if isinstance(v, bool):
            return v
        if v is None:
            return default
        return str(v).lower() in ("true", "1", "yes")

    def _set_pref(self, key, val):
        try:
            QSettings("HoudiniAI", "Assistant").setValue(key, val)
        except Exception:
            pass

    def _load_prefs(self):
        try:
            s = QSettings("HoudiniAI", "Assistant")
            p = str(s.value("last_provider", "") or "")
            m = s.value("last_model", "")
            # 自定义供应商（custom:<id>）或内置 provider 都允许作为上次选择
            if (self._is_custom_key(p) and self._custom_provider(p)) or p in MODEL_MAP:
                self._provider = p
            names = self._provider_model_names(self._provider)
            if m and m in names:
                self._model_name = m
            elif names:
                self._model_name = names[0]
            # persisted toggles / settings (same class of bug as custom)
            self._confirm_mode = self._qbool(s.value("confirm_mode", False), False)
            self._memory_enabled = self._qbool(s.value("memory_enabled", True), True)
            self._ask_delete_session = self._qbool(s.value("ask_delete_session", True), True)
            self._auto_silent_update = self._qbool(s.value("auto_silent_update", True), True)
            try:
                self._font_scale = float(s.value("font_scale", 1.0))
            except Exception:
                pass
            # 外观（带白名单校验，挡掉脏值）
            t = str(s.value("app_theme", "noir") or "noir")
            if t in ("noir", "graphite", "midnight", "day"):
                self._app_theme = t
            a = str(s.value("accent_key", "warm") or "warm")
            if a in ("warm", "steel", "celadon", "clay", "neutral"):
                self._accent_key = a
            f = str(s.value("font_family_key", "editorial") or "editorial")
            if f in ("editorial", "modern", "mono"):
                self._font_family_key = f
            d = str(s.value("density_key", "normal") or "normal")
            if d in ("compact", "normal", "roomy"):
                self._density_key = d
            img_m = str(s.value("default_image_model", "") or "").strip()
            if img_m and (img_m in self._MESHY_IMAGE_MODELS
                          or (img_m.startswith("codex:") and len(img_m) > 6)):
                self._default_image_model = img_m
        except Exception:
            pass

    def _save_prefs(self):
        try:
            s = QSettings("HoudiniAI", "Assistant")
            s.setValue("last_provider", self._provider)
            s.setValue("last_model", self._model_name)
        except Exception:
            pass

    def _current_model_supports_vision(self):
        return self._active_model_vision()

    # ---- properties ----
    def _get_provider(self): return self._provider
    provider = Property(str, _get_provider, notify=providerChanged)

    def _get_provider_label(self):
        p = self._custom_provider(self._provider)
        if p is not None:
            return p.get("name", "Custom")
        return self.tr(PROVIDER_LABELS.get(self._provider, self._provider))
    providerLabel = Property(str, _get_provider_label, notify=providerChanged)

    def _get_model(self): return self._model_name
    model = Property(str, _get_model, notify=modelChanged)

    # ---- 推理强度（目前只有订阅渠道 ChatGPT / Claude 支持选择） ----
    _EFFORT_LABELS = {"low": "低", "medium": "中", "high": "高", "xhigh": "超高", "max": "最高", "ultra": "极限"}

    def _sub_kind(self, provider=None):
        """供应商是否是订阅渠道；是则返回 CPA 凭据类型（codex / claude）。"""
        from houdini_agent.subscription import kind_of
        return kind_of(self._provider if provider is None else provider)

    def _claude_api(self):
        """当前是经 Anthropic 协议直连的 Claude 模型（推理强度走 output_config.effort）。"""
        client = getattr(self._session, "client", None) if self._session else None
        if client is None or not str(self._model_name or "").lower().startswith("claude-"):
            return False
        prov = "custom" if self._is_custom_key(self._provider) else self._provider
        try:
            return bool(client._is_anthropic_protocol(prov, self._model_name))
        except Exception:
            return False

    def _effort_levels(self):
        """推理强度可选级别（对齐 Claude：模型选择旁的强度选择）；不支持调整的模型为空。"""
        kind = self._sub_kind()
        if kind:
            from houdini_agent.subscription import effort_levels
            return effort_levels(kind, self._model_name)
        if self._claude_api():
            from houdini_agent.utils.ai_client import AIClient
            return AIClient.claude_effort_levels(self._model_name)
        return []

    def _default_effort(self):
        kind = self._sub_kind()
        if kind:
            from houdini_agent.subscription import default_effort
            return default_effort(kind, self._model_name)
        from houdini_agent.utils.ai_client import AIClient
        return AIClient.claude_default_effort(self._model_name)

    def _current_effort(self):
        levels = self._effort_levels()
        if not levels:
            return ""
        v = self._effort_by_model.get(self._model_name) or self._default_effort()
        return v if v in levels else (levels[1] if len(levels) > 1 else levels[0])

    def _get_reasoning_effort(self):
        return self._current_effort()

    def _get_reasoning_effort_label(self):
        v = self._current_effort()
        return ("%s · %s" % (self.tr("思考强度"), self.tr(self._EFFORT_LABELS.get(v, v)))) if v else ""

    reasoningEffort = Property(str, _get_reasoning_effort, notify=effortChanged)
    reasoningEffortLabel = Property(str, _get_reasoning_effort_label, notify=effortChanged)

    @Slot(result="QVariantList")
    def effortItems(self):
        cur = self._current_effort()
        dflt = self._default_effort()
        en = self._lang == "en"
        out = []
        for v in self._effort_levels():
            label = self.tr(self._EFFORT_LABELS.get(v, v))   # 只显示当前界面语言
            if v == dflt:
                label += (" (%s)" if en else "（%s）") % self.tr("默认")
            out.append({"label": label, "val": v, "checked": v == cur})
        return out

    def _schedule_ctx_refresh(self):
        if not self._session:
            return
        t = getattr(self, "_ctx_refresh_timer", None)
        if t is None:
            t = self._ctx_refresh_timer = QTimer(self)
            t.setSingleShot(True)
            t.setInterval(0)
            t.timeout.connect(self._refresh_tokens)
        t.start()

    @Slot(str)
    def setReasoningEffort(self, v):
        if v not in self._effort_levels():
            return
        self._effort_by_model[self._model_name] = v
        try:
            QSettings("HoudiniAI", "Assistant").setValue("reasoning_effort",
                                                         json.dumps(self._effort_by_model))
        except Exception:
            pass
        self.effortChanged.emit()

    def _get_running(self): return self._running
    running = Property(bool, _get_running, notify=runningChanged)

    def _get_suggestion(self): return self._suggest_text
    promptSuggestion = Property(str, _get_suggestion, notify=promptSuggestionChanged)

    def _get_suggest_enabled(self): return self._suggest_enabled
    promptSuggestionEnabled = Property(bool, _get_suggest_enabled, notify=promptSuggestionEnabledChanged)

    def _get_confirm(self): return self._confirm_mode
    confirmMode = Property(bool, _get_confirm, notify=confirmModeChanged)

    @Slot(bool)
    def setConfirmMode(self, on):
        on = bool(on)
        if on != self._confirm_mode:
            self._confirm_mode = on
            self._set_pref("confirm_mode", on)
            self.confirmModeChanged.emit()
            self.toast.emit(self.tr("执行前确认") if on else self.tr("已切换为跳过权限确认"))

    def _get_ask_delete(self): return self._ask_delete_session
    askDeleteSession = Property(bool, _get_ask_delete, notify=askDeleteSessionChanged)

    def _get_can_go_back(self): return self._nav_pos > 0
    canGoBack = Property(bool, _get_can_go_back, notify=navHistoryChanged)

    def _get_can_go_forward(self): return 0 <= self._nav_pos < len(self._nav_history) - 1
    canGoForward = Property(bool, _get_can_go_forward, notify=navHistoryChanged)

    def _get_auto_silent_update(self): return self._auto_silent_update
    autoSilentUpdate = Property(bool, _get_auto_silent_update, notify=autoSilentUpdateChanged)

    @Slot(bool)
    def setAutoSilentUpdate(self, on):
        on = bool(on)
        if on != self._auto_silent_update:
            self._auto_silent_update = on
            self._set_pref("auto_silent_update", on)
            self.autoSilentUpdateChanged.emit()
            if on:
                self.silentUpdateCheck()

    def _get_app_version(self):
        try:
            from houdini_agent.utils.updater import get_local_version
            return get_local_version()
        except Exception:
            return ""
    appVersion = Property(str, _get_app_version, constant=True)

    def _get_memory(self): return self._memory_enabled
    memoryEnabled = Property(bool, _get_memory, notify=memoryChanged)

    @Slot(bool)
    def setMemoryEnabled(self, on):
        on = bool(on)
        if on != self._memory_enabled:
            self._memory_enabled = on
            self._set_pref("memory_enabled", on)
            self.memoryChanged.emit()
            self.toast.emit(self.tr("长期记忆") + (" ON" if on else " OFF"))

    def _get_image_count(self): return len(self._pending_images)
    imageCount = Property(int, _get_image_count, notify=imagesChanged)

    def _get_font_scale(self): return self._font_scale
    fontScale = Property(float, _get_font_scale, notify=fontScaleChanged)

    # ---- appearance ----
    def _get_app_theme(self): return self._app_theme
    appTheme = Property(str, _get_app_theme, notify=appearanceChanged)

    def _get_accent_key(self): return self._accent_key
    accentKey = Property(str, _get_accent_key, notify=appearanceChanged)

    def _get_font_family_key(self): return self._font_family_key
    fontFamilyKey = Property(str, _get_font_family_key, notify=appearanceChanged)

    def _get_density_key(self): return self._density_key
    densityKey = Property(str, _get_density_key, notify=appearanceChanged)

    # ---- 生图默认模型（Meshy / ChatGPT Codex 订阅） ----
    from houdini_agent.meshy.network_ops import MESHY_IMAGE_CHOICES as _MESHY_IMAGE_CHOICES, \
        MESHY_IMAGE_MODELS as _MESHY_IMAGE_MODELS

    def _codex_logged_in(self):
        return self._sub_logged_in("codex")

    def _codex_image_models(self):
        try:
            from houdini_agent.subscription import manager
            return list(manager.cached_image_models("codex"))
        except Exception:
            return []

    def _effective_default_image_model(self):
        """当前生效的默认生图模型。
        - 用户显式选过则严格沿用；
        - 未显式选择时：若未配置 Meshy Key 且已登录 Codex，自动默认走 Codex 首选生图模型；
          否则用 Meshy 的默认模型（GPT Image 2.6 Flare）。Codex 同样优先最新的 Flare（快速档）。"""
        if self._default_image_model:
            return self._default_image_model
        if self._codex_logged_in():
            has_meshy = False
            try:
                has_meshy = bool(_meshy and _meshy.has_api_key())
            except Exception:
                pass
            if not has_meshy:
                cmodels = self._codex_image_models()
                if cmodels:
                    return "codex:" + next((m for m in cmodels if m.endswith("-flare")), cmodels[0])
        from houdini_agent.meshy.network_ops import DEFAULT_IMAGE_MODEL
        return DEFAULT_IMAGE_MODEL

    def _get_default_image_model(self):
        return self._effective_default_image_model()
    defaultImageModel = Property(str, _get_default_image_model, notify=imageModelChanged)

    def _get_codex_logged_in(self):
        return self._codex_logged_in()
    codexLoggedIn = Property(bool, _get_codex_logged_in, notify=imageModelChanged)

    def _get_codex_image_refreshing(self):
        return self._codex_image_refreshing
    codexImageRefreshing = Property(bool, _get_codex_image_refreshing, notify=codexImageRefreshingChanged)

    def _get_lang(self): return self._lang
    lang = Property(str, _get_lang, notify=langChanged)

    def _get_ctx_text(self): return self._ctx_text
    ctxText = Property(str, _get_ctx_text, notify=tokensChanged)

    def _get_token_text(self): return self._token_text
    tokenText = Property(str, _get_token_text, notify=tokensChanged)

    def _get_status(self): return self._status_phase
    statusPhase = Property(str, _get_status, notify=statusChanged)

    def _get_pending(self): return self._pending_ops
    pendingOps = Property(int, _get_pending, notify=pendingOpsChanged)

    def _get_update_version(self): return self._update_version
    updateVersion = Property(str, _get_update_version, notify=updateAvailableChanged)
    def _get_update_detail(self): return self._update_detail
    updateDetail = Property(str, _get_update_detail, notify=updateAvailableChanged)
    def _get_update_state(self): return self._update_state
    updateState = Property(str, _get_update_state, notify=updateAvailableChanged)
    def _get_update_progress(self): return self._update_progress
    updateProgress = Property(int, _get_update_progress, notify=updateAvailableChanged)

    def _get_library_open(self): return self._library_open
    libraryOpen = Property(bool, _get_library_open, notify=libraryOpenChanged)

    def _get_library_loading(self): return self._library_loading
    libraryLoading = Property(bool, _get_library_loading, notify=libraryLoadingChanged)

    @Slot(str, result=str)
    def tr(self, zh):
        """Translate a Chinese UI string to English when lang == 'en'."""
        if self._lang == "en":
            return UI_EN.get(zh, zh)
        return zh

    @Slot(str)
    def showToast(self, msg):
        self.toast.emit(str(msg or ""))

    # ---- 模型目录动态刷新（后台线程 + _sigModels 回主线程） ----
    def _get_models_refreshing(self): return self._models_refreshing
    modelsRefreshing = Property(bool, _get_models_refreshing, notify=modelsRefreshingChanged)

    def _get_models_updated_at(self): return self._models_updated_at
    modelsUpdatedAt = Property(str, _get_models_updated_at, notify=modelsChanged)

    def _get_scene_path(self): return self._scene_path
    scenePath = Property(str, _get_scene_path, notify=sceneChanged)

    def _get_scene_sel(self): return self.tr(self._scene_sel)
    sceneSelection = Property(str, _get_scene_sel, notify=sceneChanged)

    # ---- 多 Houdini 实例管理（仅独立 Bridge 模式启用） ----

    def _get_active_instance_label(self):
        if not self._is_bridge_mode():
            return ""
        inst = self._active_houdini_instance()
        if inst:
            return str(inst.get("label") or ("Houdini :%s" % inst.get("port", "")))
        return self.tr("未连接 Houdini")
    activeInstanceLabel = Property(str, _get_active_instance_label, notify=houdiniInstancesChanged)

    def _get_houdini_instance_count(self):
        return len(self._houdini_instances)
    houdiniInstanceCount = Property(int, _get_houdini_instance_count, notify=houdiniInstancesChanged)

    def _get_houdini_connected_prop(self):
        return bool(self._houdini_instances)
    houdiniConnected = Property(bool, _get_houdini_connected_prop, notify=houdiniInstancesChanged)

    # ---- menu data for the UI ----
    @Slot(result="QVariantList")
    def providerItems(self):
        # 内置 provider（不含已废弃的单一 "custom"）+ 自定义供应商
        items = []
        for k in MODEL_MAP.keys():
            if k == "custom":
                continue
            label = self.tr(PROVIDER_LABELS.get(k, k))
            if self._sub_kind(k) and not self._sub_logged_in(k):
                label += " · " + self.tr("未登录")
            items.append({"label": label, "val": k, "checked": k == self._provider})
        if self._custom_providers:
            items.append({"sep": True})
            for p in self._custom_providers:
                key = "custom:" + p.get("id", "")
                items.append({"label": p.get("name", "Custom"), "val": key,
                              "checked": key == self._provider})
        return items

    @Slot(result="QVariantList")
    def modelItems(self):
        models = self._provider_model_names(self._provider)
        items = [{"label": m, "val": m, "checked": m == self._model_name} for m in models]
        kind = self._sub_kind()
        if kind:
            accs = []
            try:
                from houdini_agent.subscription import manager
                accs = manager.accounts(kind)
            except Exception:
                pass
            brand = {"claude": "Claude", "antigravity": "Google 反重力"}.get(kind, "ChatGPT")
            login_lbl = (self.tr("登录 Google 反重力…") if kind == "antigravity"
                         else self.tr("登录 %s 订阅…" % brand))
            label = ((self.tr("账号：") + (accs[0].get("email") or self.tr(brand))) if accs
                     else login_lbl)
            items += [{"sep": True}, {"label": label, "val": "__sub_account__", "checked": False}]
            if accs:
                items.append({"label": self.tr("退出登录"), "val": "__sub_logout__", "checked": False})
        return items

    # ---- slots called by the UI ----
    @Slot(str, result=bool)
    def setProvider(self, v):
        if self._running:
            self.toast.emit("当前正在运行，模型切换将在本轮结束后再操作")
            return False
        is_custom = self._is_custom_key(v)
        if v == self._provider:
            return False
        if not is_custom and v not in MODEL_MAP:
            return False
        if is_custom and self._custom_provider(v) is None:
            return False
        self._provider = v
        models = self._provider_model_names(v)
        if self._model_name not in models and models:
            self._model_name = models[0]
            self.modelChanged.emit()
        if is_custom:
            self._apply_custom_provider(self._custom_provider(v))
        self.providerChanged.emit()
        self.tokensChanged.emit()
        self._save_prefs()
        if self._sub_kind(v) and not self._sub_logged_in(v):
            self._sub_dialog_provider = v
            self.openSubscriptionDialog.emit()
        return True

    @Slot(str, result=bool)
    def setModel(self, v):
        if v == "__sub_account__":
            self._sub_dialog_provider = self._provider
            self.openSubscriptionDialog.emit()
            return False
        if v == "__sub_logout__":
            self._confirm_sub_logout()
            return False
        if self._running:
            self.toast.emit("当前正在运行，模型切换将在本轮结束后再操作")
            return False
        if v and v != self._model_name:
            self._model_name = v
            self.modelChanged.emit()
            self._save_prefs()
            return True
        return False

    # ---- 自定义供应商管理（设置页「模型与 Provider」用） ----
    @Slot(result="QVariantList")
    def customProviderItems(self):
        out = []
        for p in self._custom_providers:
            pid = p.get("id", "")
            out.append({
                "id": pid, "name": p.get("name", ""),
                "base_url": p.get("base_url", ""), "api_key": p.get("api_key", ""),
                "anthropic": bool(p.get("anthropic")),
                "models": [{"name": m.get("name", ""),
                            "context": self._to_int(m.get("context"), 128000) or 128000,
                            "vision": bool(m.get("vision"))} for m in (p.get("models") or [])],
                "active": self._provider == ("custom:" + pid),
                "configured": bool(p.get("base_url")) and bool(p.get("models")),
            })
        return out

    @Slot(result="QVariantList")
    def builtinProviderItems(self):
        out = []
        for k in MODEL_MAP.keys():
            if k == "custom":
                continue
            out.append({"key": k, "name": self.tr(PROVIDER_LABELS.get(k, k)),
                        "active": self._provider == k, "models": list(MODEL_MAP.get(k, []))})
        return out

    @Slot(str, result="QVariantMap")
    def saveCustomProvider(self, payload_json):
        try:
            d = json.loads(payload_json) if payload_json else {}
        except Exception:
            return {"ok": False, "error": self.tr("无效数据")}
        name = (d.get("name") or "").strip()
        url = (d.get("base_url") or "").strip()
        if not name:
            return {"ok": False, "error": self.tr("请填写名称")}
        if not url or self._is_placeholder_custom_url(url):
            return {"ok": False, "error": self.tr("请填写有效的 Base URL")}
        models = []
        for m in (d.get("models") or []):
            nm = (m.get("name") or "").strip()
            if not nm:
                continue
            models.append({"name": nm,
                           "context": self._to_int(m.get("context"), 128000) or 128000,
                           "vision": bool(m.get("vision"))})
        if not models:
            return {"ok": False, "error": self.tr("请至少添加一个模型")}
        pid = (d.get("id") or "").strip() or uuid.uuid4().hex[:8]
        entry = {"id": pid, "name": name, "base_url": url,
                 "api_key": (d.get("api_key") or "").strip(),
                 "anthropic": bool(d.get("anthropic")), "models": models}
        found = False
        for i, p in enumerate(self._custom_providers):
            if p.get("id") == pid:
                self._custom_providers[i] = entry
                found = True
                break
        if not found:
            self._custom_providers.append(entry)
        self._save_custom_providers()
        if self._provider == ("custom:" + pid):
            self._apply_custom_provider(entry)
            names = [m["name"] for m in models]
            if self._model_name not in names:
                self._model_name = names[0]
                self.modelChanged.emit()
            self.providerChanged.emit()
            self.tokensChanged.emit()
        self.customProvidersChanged.emit()
        return {"ok": True, "id": pid}

    @Slot(str)
    def deleteCustomProvider(self, pid):
        pid = (pid or "").strip()
        self._custom_providers = [p for p in self._custom_providers if p.get("id") != pid]
        self._save_custom_providers()
        if self._provider == ("custom:" + pid):
            self._revert_provider_from_custom()
        self.customProvidersChanged.emit()

    @Slot(str, str)
    def selectProviderModel(self, provider_key, model_name):
        if provider_key and provider_key != self._provider:
            self.setProvider(provider_key)
        if model_name and model_name != self._model_name:
            self.setModel(model_name)

    @Slot(str)
    def openProviderApiKey(self, provider):
        if self._sub_kind(provider or self._provider):
            self._sub_dialog_provider = provider or self._provider
            self.openSubscriptionDialog.emit()
            return
        try:
            self.openApiKeyDialog.emit(provider or self._provider)
        except Exception as e:
            print("[controller] open provider api key failed:", e)

    @Slot(str, result=bool)
    def setMode(self, m):
        if self._running:
            self.toast.emit("当前正在运行，模式切换将在本轮结束后再操作")
            return False
        self._mode = m
        return True

    @Slot(float)
    def setFontScale(self, v):
        try:
            v = round(max(0.7, min(1.6, float(v))), 2)
        except Exception:
            return
        if v != self._font_scale:
            self._font_scale = v
            self._set_pref("font_scale", v)
            self.fontScaleChanged.emit()

    @Slot(str)
    def setAppTheme(self, v):
        v = str(v or "")
        if v in ("noir", "graphite", "midnight", "day") and v != self._app_theme:
            self._app_theme = v
            self._set_pref("app_theme", v)
            self.appearanceChanged.emit()

    @Slot(str)
    def setAccentKey(self, v):
        v = str(v or "")
        if v in ("warm", "steel", "celadon", "clay", "neutral") and v != self._accent_key:
            self._accent_key = v
            self._set_pref("accent_key", v)
            self.appearanceChanged.emit()

    @Slot(str)
    def setFontFamilyKey(self, v):
        v = str(v or "")
        if v in ("editorial", "modern", "mono") and v != self._font_family_key:
            self._font_family_key = v
            self._set_pref("font_family_key", v)
            self.appearanceChanged.emit()

    @Slot(str)
    def setDensityKey(self, v):
        v = str(v or "")
        if v in ("compact", "normal", "roomy") and v != self._density_key:
            self._density_key = v
            self._set_pref("density_key", v)
            self.appearanceChanged.emit()

    # ---- 起手式 / 模板库 ----

    # ---- multi-session ----
    def _add_session(self, title=None, parent_id=""):
        sid = uuid.uuid4().hex[:8]
        try:
            from ..core import config_hooks as _ch
            _ch.fire_async("SessionStart", {"session_id": sid})
        except Exception:
            pass
        self._sessions.append({"id": sid, "title": title or "新对话",
                               "rows": [], "history": [], "updated": time.time(),
                               "pinned": False, "parent_id": parent_id or "",
                               "provider": self._provider, "model": self._model_name})

    def _push_nav(self, sid):
        if not sid:
            return
        if 0 <= self._nav_pos < len(self._nav_history) and self._nav_history[self._nav_pos] == sid:
            return
        del self._nav_history[self._nav_pos + 1:]
        self._nav_history.append(sid)
        if len(self._nav_history) > 40:
            self._nav_history = self._nav_history[-40:]
        self._nav_pos = len(self._nav_history) - 1
        self.navHistoryChanged.emit()

    def _prune_nav(self):
        live = {s["id"] for s in self._sessions}
        new_hist = []
        new_pos = -1
        for i, sid in enumerate(self._nav_history):
            if sid in live and (not new_hist or new_hist[-1] != sid):
                new_hist.append(sid)
            if i == self._nav_pos:
                new_pos = len(new_hist) - 1
        self._nav_history = new_hist
        if self._sessions:
            cur_id = self._sessions[self._active]["id"]
            if new_pos < 0 or (new_pos < len(new_hist) and new_hist[new_pos] != cur_id):
                if cur_id in new_hist:
                    new_pos = len(new_hist) - 1 - new_hist[::-1].index(cur_id)
                else:
                    new_hist.append(cur_id)
                    new_pos = len(new_hist) - 1
        self._nav_pos = new_pos
        self.navHistoryChanged.emit()

    def _serialize_rows(self):
        """Plain (JSON-safe) rows: AI block models -> block lists."""
        out = []
        for it in self._model._items:
            pay = it.get("payload", {})
            if it.get("type") == "ai" and isinstance(pay, dict) and "bm" in pay:
                # 时间、耗时、工具数、评价等随消息一起存；只把块模型换成纯列表
                bm = pay.get("bm")
                plain = {k: copy.deepcopy(v) for k, v in pay.items() if k != "bm"}
                plain["blocks"] = bm.to_list() if bm else []
                out.append({"type": "ai", "payload": plain})
            else:
                out.append(copy.deepcopy(it))
        return out

    def _snapshot_active(self):
        """把当前运行时（默认前台）的聊天行与历史写回它所属会话的记录。"""
        s = self._rt_session()
        if s is None:
            return
        old_rows, old_hist = s.get("rows") or [], s.get("history") or []
        s["rows"] = self._serialize_rows()
        s["history"] = copy.deepcopy(self._session.history) if self._session else []
        if self._session:
            s["ctx_state"] = self._session.context_state()
        s["provider"] = self._provider
        s["model"] = self._model_name
        # 只有对话内容变了才算"最后聊天"（切换 / 打开会话也会走这里，不能把它顶到最前）
        if len(s["history"]) != len(old_hist) or len(s["rows"]) != len(old_rows) \
                or (s["rows"] and old_rows and s["rows"][-1] != old_rows[-1]):
            s["updated"] = time.time()

    @staticmethod
    def _sanitize_rows(rows):
        # resolve any interactive cards left "pending" in a restored session
        last_user_ts = 0
        for it in rows:
            pay = it.get("payload") if isinstance(it.get("payload"), dict) else None
            if it.get("type") == "user" and pay and pay.get("ts"):
                last_user_ts = pay["ts"]
            if it.get("type") != "ai":
                continue
            # 以前保存的会话没存回复时间：用它所回答的那条用户消息的时间
            if pay is not None and not pay.get("ts") and last_user_ts:
                pay["ts"] = last_user_ts
            for b in (it.get("payload", {}) or {}).get("blocks", []):
                k, st = b.get("kind"), b.get("state")
                if k == "confirm" and st == "pending":
                    b["state"] = "cancelled"
                elif k == "askq" and st == "pending":
                    b["state"] = "answered"

    # ---- 图片外置 ----
    # 截图 / 附图以前以完整 base64 data URI 存在消息行里：单张数百 KB，每次刷新都整串
    # 转给界面，每轮结束整体写盘（实测长会话的会话文件达数十 MB）。现在写到缓存目录
    # 的 images/ 下，消息行只存 file:/// 地址；data URI 无法落盘时原样保留（兼容）。
    _IMG_EXT = {"image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png",
                "image/webp": ".webp", "image/gif": ".gif", "image/bmp": ".bmp"}

    def _image_dir(self):
        return (self._cache_dir / "images") if self._cache_dir else None

    def _externalize_image(self, src):
        """data:image/...;base64,... → 缓存文件的 file:/// URL；其它输入原样返回（同一对象）。"""
        if not isinstance(src, str) or not src.startswith("data:image/"):
            return src
        d = self._image_dir()
        if d is None:
            return src
        try:
            head, b64 = src.split(",", 1)
            mt = head[5:].split(";", 1)[0].lower()
            raw = base64.b64decode(b64)
            p = d / (hashlib.sha1(raw).hexdigest()[:24] + self._IMG_EXT.get(mt, ".img"))
            if not p.exists():
                d.mkdir(parents=True, exist_ok=True)
                tmp = p.with_name(p.name + ".tmp")
                tmp.write_bytes(raw)
                os.replace(str(tmp), str(p))
            return p.resolve().as_uri()
        except Exception as e:
            print("[controller] externalize image failed:", e)
            return src

    def _externalize_rows(self, rows):
        """把行里的 data URI 图片外置（就地修改）。返回是否有改动。"""
        changed = False
        for it in rows or []:
            pay = it.get("payload") if isinstance(it, dict) else None
            if not isinstance(pay, dict):
                continue
            if it.get("type") == "ai":
                for b in pay.get("blocks", []) or []:
                    if isinstance(b, dict) and b.get("kind") == "image":
                        src = b.get("src")
                        new = self._externalize_image(src)
                        if new is not src:
                            b["src"] = new
                            changed = True
            elif it.get("type") == "user":
                imgs = pay.get("images")
                if imgs:
                    new = [self._externalize_image(x) for x in imgs]
                    if any(a is not b for a, b in zip(new, imgs)):
                        pay["images"] = new
                        changed = True
        return changed

    def _gc_images(self, grace_days=3):
        """删掉没有任何会话引用、且超过宽限期的外置图片（删会话后残留的）。"""
        d = self._image_dir()
        if d is None or not d.is_dir():
            return
        used = set()
        for sess in self._sessions:
            for it in sess.get("rows", []) or []:
                pay = it.get("payload") if isinstance(it, dict) else None
                if not isinstance(pay, dict):
                    continue
                srcs = [b.get("src") for b in (pay.get("blocks", []) or [])
                        if isinstance(b, dict) and b.get("kind") == "image"]
                srcs += list(pay.get("images") or [])
                for u in srcs:
                    if isinstance(u, str) and u.startswith("file:"):
                        used.add(u.rsplit("/", 1)[-1])
        cutoff = time.time() - grace_days * 86400
        try:
            for f in d.iterdir():
                try:
                    if f.name not in used and f.stat().st_mtime < cutoff:
                        f.unlink()
                except Exception:
                    pass
        except Exception:
            pass

    def _upgrade_stored_blocks(self, blocks):
        """加载历史消息时补齐旧格式（就地修改）：
        - 思考块补首行预览
        - 被裸 ``` 围栏误存成 code 的叙述，改回 prose
        - 连续的 nodeop 块合并为 nodeop_group"""
        if not isinstance(blocks, list):
            return
        for b in blocks:
            if not isinstance(b, dict):
                continue
            kind = b.get("kind")
            if kind == "thinking":
                if b.get("text") and b.get("preview") is None:
                    b["preview"] = self._think_preview(b["text"])
            elif kind == "code" and (b.get("lang") or "") in ("", "code"):
                b["kind"] = "prose"
                b["md"] = b.get("code") or ""
                b.pop("lang", None)
                b.pop("code", None)
        # Absorb stored thinking blocks into ONE exec block as tool rows
        # (Claude style): no standalone thinking cards. Adjacent non-tool
        # blocks between thinking steps stay in place; the exec block is
        # inserted at the FIRST thinking position.
        has_thinking = any(isinstance(b, dict) and b.get("kind") == "thinking"
                           for b in blocks)
        if has_thinking:
            exec_block = None
            out = []
            for b in blocks:
                if isinstance(b, dict) and b.get("kind") == "thinking":
                    preview = self._think_preview(b.get("text") or "")
                    row = {"state": "think", "name": "思考",
                           "arg": preview, "time": str(b.get("dur") or ""),
                           "detail": b.get("text") or ""}
                    if exec_block is None:
                        exec_block = {"kind": "exec", "label": "", "tools": [row], "shells": []}
                        out.append(exec_block)
                    else:
                        exec_block["tools"].append(row)
                else:
                    out.append(b)
            if exec_block is not None:
                n_tools = sum(1 for r in exec_block["tools"] if r.get("state") != "think")
                exec_block["label"] = "已运行 %d 个工具" % n_tools if n_tools else "思考过程"
            blocks[:] = out

        # Merge runs of 2+ consecutive legacy nodeop blocks into a single collapsible nodeop_group
        merged = []
        run = []

        def flush_run():
            if len(run) >= 2:
                merged.append({"kind": "nodeop_group", "ops": list(run)})
            elif len(run) == 1:
                merged.append(run[0])
            run.clear()

        for b in blocks:
            if isinstance(b, dict) and b.get("kind") == "nodeop":
                run.append(b)
            elif isinstance(b, dict) and b.get("kind") == "nodeop_group":
                run.extend(b.get("ops") or [])
            else:
                flush_run()
                merged.append(b)
        flush_run()
        if len(merged) != len(blocks):
            blocks[:] = merged

    def _switch_fg_rt(self, sid):
        """前台换成会话 sid 的运行时。返回 True = 该会话正在后台跑，已把它的实时状态放回界面
        （不再从会话记录加载）；False = 前台运行时已就位，调用方从记录加载。"""
        old = self._fg_rt
        if old.sid == sid:
            return False
        if old.busy():
            # 还在跑：带着自己的聊天行（同一批 BlockModel）转入不连界面的模型继续写
            priv = ChatModel()
            priv._items = self._view_model._items
            old.vals["_model"] = priv
            self._bg_rts[old.sid] = old
        bg = self._bg_rts.pop(sid, None)
        if bg is not None:
            if not old.busy():
                self._drop_rt(old)
            self._view_model.load(bg.vals["_model"]._items)
            bg.vals["_model"] = self._view_model
            self._fg_rt = bg
            return True
        if old.busy():
            rt = self._new_rt(sid, inherit=old)
            rt.vals["_session"] = self._acquire_backend()
            self._fg_rt = rt
        else:
            old.sid = sid
        return False

    def _after_fg_change(self, prev_provider, prev_model):
        """前台会话换了：按新会话刷新界面上的运行状态 / 队列 / 供应商与模型 / 用量。"""
        if self._provider != prev_provider:
            self.providerChanged.emit()
        if self._model_name != prev_model:
            self.modelChanged.emit()
        self.runningChanged.emit()
        self.stoppingChanged.emit()
        self.statusChanged.emit()
        self.queueChanged.emit()
        self._refresh_tokens()

    def _load_active(self):
        s = self._sessions[self._active]
        s.pop("unread", None)
        prev_provider, prev_model = self._provider, self._model_name
        if self._switch_fg_rt(s["id"]):
            self._after_fg_change(prev_provider, prev_model)
            return
        # 切换/新建会话时清掉上一会话残留的附带图片，避免它泄漏到新会话的图生图里。
        self._last_attached_images = []
        rows = copy.deepcopy(s.get("rows", []))
        self._sanitize_rows(rows)
        for it in rows:
            if it.get("type") == "ai":
                pay = dict(it.get("payload", {}) or {})
                blocks = pay.pop("blocks", [])
                self._upgrade_stored_blocks(blocks)
                pay["bm"] = BlockModel(blocks)      # 时间、统计、评价等其余字段原样保留
                it["payload"] = pay
        self._model.load(rows)
        p, m = s.get("provider"), s.get("model")
        p_ok = (self._is_custom_key(p) and self._custom_provider(p) is not None) or (p in MODEL_MAP)
        names = self._provider_model_names(p) if p_ok else []
        if p_ok and (not m or m in names):
            changed_p = p != self._provider
            changed_m = bool(m and m != self._model_name)
            self._provider = p
            if m:
                self._model_name = m
            if self._is_custom_key(p):
                self._apply_custom_provider(self._custom_provider(p))
            if changed_p:
                self.providerChanged.emit()
            if changed_m:
                self.modelChanged.emit()
        if self._session:
            self._session.load_conversation(copy.deepcopy(s.get("history", [])), s.get("ctx_state"))
        self._bind_usage(s)
        self._reset_run_state()
        self._plan_row = None
        self._plan_payload = None
        self._plan_idmap = {}
        if hasattr(self, "_session_allowed_tools"):
            self._session_allowed_tools.clear()
        self._after_fg_change(self._provider, self._model_name)

    @staticmethod
    def _new_token_stats():
        return {"input": 0, "output": 0, "reasoning": 0,
                "cache_read": 0, "cache_write": 0, "cache_miss": 0,
                "total": 0, "requests": 0}

    def _bind_usage(self, s, reset=False):
        """让 _token_stats / _ctx_anchor 指向会话 s 自己的用量记录（原地累加，随会话保存）。"""
        u = s.get("usage")
        if reset or not isinstance(u, dict):
            u = s["usage"] = {}
        stats = u.get("stats")
        if not isinstance(stats, dict):
            stats = u["stats"] = {}
        for k, v in self._new_token_stats().items():
            if not isinstance(stats.get(k), (int, float)):
                stats[k] = v
        self._token_stats = stats
        a = u.get("ctx")
        self._ctx_anchor = a if isinstance(a, dict) and a.get("tokens") else None
        if self._ctx_anchor and self._ctx_anchor.get("ratio"):
            self._ctx_ratio = float(self._ctx_anchor["ratio"])

    @Slot(result="QVariantList")
    def sessionItems(self):
        # 组装成支持置顶 + 父子分叉缩进（Claude Desktop 风格）的平坦展示列表，
        # 每项仍携带原始 idx 供 switchSession / forkSession / deleteSession 使用。
        id_to_idx = {s["id"]: i for i, s in enumerate(self._sessions)}
        children_by_parent = {}
        roots = []
        for i, s in enumerate(self._sessions):
            pid = s.get("parent_id") or ""
            if pid and pid in id_to_idx and pid != s["id"]:
                children_by_parent.setdefault(pid, []).append(i)
            else:
                roots.append(i)

        # 置顶优先，其余保持原序（新会话在后则按最近更新倒序或保持；这里保持置顶在前、非置顶逆序最近优先）
        pinned_roots = [i for i in roots if self._sessions[i].get("pinned")]
        normal_roots = [i for i in roots if not self._sessions[i].get("pinned")]
        normal_roots.sort(key=lambda i: self._sessions[i].get("updated") or 0, reverse=True)   # 最后聊天的在前
        ordered_roots = pinned_roots + normal_roots

        out = []
        visited = set()
        running = self._running_sids()

        def emit_item(i, depth):
            if i in visited:
                return
            visited.add(i)
            s = self._sessions[i]
            out.append({
                "idx": i,
                "id": s["id"],
                "title": (self.tr(s["title"]) if s["title"] == "新对话" else s["title"]),
                "active": (i == self._active),
                "time": self._rel_time(s.get("updated")),
                "updated": s.get("updated") or 0,
                "pinned": bool(s.get("pinned", False)),
                "parent_id": s.get("parent_id") or "",
                "depth": depth,
                "has_children": bool(children_by_parent.get(s["id"])),
                "running": s["id"] in running,
                "unread": bool(s.get("unread")),
            })
            for ci in children_by_parent.get(s["id"], []):
                emit_item(ci, min(depth + 1, 2))

        for ri in ordered_roots:
            emit_item(ri, 0)
        for i in range(len(self._sessions)):
            if i not in visited:
                emit_item(i, 0)
        return out

    @Slot(int)
    def switchSession(self, idx):
        """运行中也可以切换：当前会话转入后台继续跑（session_runtime）。"""
        if idx < 0 or idx >= len(self._sessions) or idx == self._active:
            return
        self._snapshot_active()
        self._active = idx
        self._load_active()
        self._push_nav(self._sessions[self._active]["id"])
        self.sessionsChanged.emit()
        self._save_all()

    @Slot()
    def navSessionBack(self):
        if self._nav_pos <= 0:
            return
        target_id = self._nav_history[self._nav_pos - 1]
        for i, s in enumerate(self._sessions):
            if s["id"] == target_id:
                self._snapshot_active()
                self._active = i
                self._nav_pos -= 1
                self._load_active()
                self.sessionsChanged.emit()
                self.navHistoryChanged.emit()
                self._save_all()
                return
        self._prune_nav()

    @Slot()
    def navSessionForward(self):
        if self._nav_pos >= len(self._nav_history) - 1:
            return
        target_id = self._nav_history[self._nav_pos + 1]
        for i, s in enumerate(self._sessions):
            if s["id"] == target_id:
                self._snapshot_active()
                self._active = i
                self._nav_pos += 1
                self._load_active()
                self.sessionsChanged.emit()
                self.navHistoryChanged.emit()
                self._save_all()
                return
        self._prune_nav()

    @Slot()
    def newSession(self):
        self._snapshot_active()
        self._add_session()
        self._active = len(self._sessions) - 1
        self._load_active()
        self._push_nav(self._sessions[self._active]["id"])
        self.sessionsChanged.emit()
        self._save_all()

    @Slot(int)
    def forkSession(self, idx):
        """分叉会话（Claude Desktop Fork）：复制全部历史与上下文，并挂在原会话下形成父子关系。"""
        if idx < 0 or idx >= len(self._sessions):
            idx = self._active
        if self._sessions[idx]["id"] in self._running_sids():
            self.toast.emit(self.tr("该会话正在运行，不能分叉会话"))
            return
        self._snapshot_active()
        src = self._sessions[idx]
        base_title = src.get("title") or "新对话"
        fork_title = base_title if base_title.endswith("(fork)") else (base_title + " (fork)")
        fork_sess = {
            "id": uuid.uuid4().hex[:8],
            "title": fork_title,
            "rows": copy.deepcopy(src.get("rows", [])),
            "history": copy.deepcopy(src.get("history", [])),
            "usage": copy.deepcopy(src.get("usage") or {}),
            "updated": time.time(),
            "pinned": False,
            "parent_id": src.get("id") or "",
            "provider": src.get("provider", self._provider),
            "model": src.get("model", self._model_name),
        }
        self._sessions.append(fork_sess)
        self._active = len(self._sessions) - 1
        self._load_active()
        self._push_nav(fork_sess["id"])
        self.sessionsChanged.emit()
        self._save_all()
        self.toast.emit(self.tr("已分叉会话"))

    @Slot(int, str)
    def renameSession(self, idx, title):
        if idx < 0 or idx >= len(self._sessions):
            return
        t = (title or "").strip()
        if not t:
            return
        self._sessions[idx]["title"] = t
        self.sessionsChanged.emit()
        self._save_all()

    @Slot(int)
    def togglePinSession(self, idx):
        if idx < 0 or idx >= len(self._sessions):
            return
        cur = bool(self._sessions[idx].get("pinned", False))
        self._sessions[idx]["pinned"] = not cur
        self.sessionsChanged.emit()
        self._save_all()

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
            from ..core.app_tools import mcp_external as _mcp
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
            from ..core.app_tools import bg_jobs as _bg_jobs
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
            "pendingOps": self._pending_ops,
            "bgRunning": bg_running,
            "shellRunning": shell_running,
            "bgDone": bg_done,
            "bgFail": bg_fail,
            "bgHistory": sorted(bg_history, key=lambda x: -(x["ended"] or x["started"])),
        }

    @Slot(str, result=bool)
    def stopBgJob(self, job_id):
        """任务页「停止」：终止一个后台命令（连同子进程树）。"""
        from ..core.app_tools import bg_jobs as _bg_jobs
        ok = _bg_jobs.manager().stop(job_id)
        self.bgTasksChanged.emit()
        return ok

    @Slot(str, result=str)
    def bgJobOutput(self, job_id):
        """任务页展开一条后台命令：输出尾部。"""
        from ..core.app_tools import bg_jobs as _bg_jobs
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

    @Slot(bool)
    def setAskDeleteSession(self, on):
        on = bool(on)
        if on != self._ask_delete_session:
            self._ask_delete_session = on
            self._set_pref("ask_delete_session", on)
            self.askDeleteSessionChanged.emit()

    @Slot(int)
    def deleteSession(self, idx):
        """删除一个会话（不再弹内置确认——确认由前端删除弹窗负责）。正在跑的会话要先停止。"""
        if idx < 0 or idx >= len(self._sessions) or len(self._sessions) <= 1:
            return
        sid = self._sessions[idx]["id"]
        if sid in self._running_sids() or sid in self._bg_rts:
            self.toast.emit(self.tr("该会话正在运行，请先停止再删除"))
            return
        self._close_session_now(idx)

    def _rel_time(self, ts):
        """把 epoch 秒转成简短的相对时间标签（随语言切换中/英）。"""
        try:
            d = time.time() - float(ts)
        except (TypeError, ValueError):
            return ""
        if d < 0:
            d = 0
        zh = self._lang != "en"
        if d < 60:
            return "刚刚" if zh else "just now"
        if d < 3600:
            n = int(d // 60)
            return ("%d 分钟前" % n) if zh else ("%dm ago" % n)
        if d < 86400:
            n = int(d // 3600)
            return ("%d 小时前" % n) if zh else ("%dh ago" % n)
        days = int(d // 86400)
        if days < 7:
            return ("%d 天前" % days) if zh else ("%dd ago" % days)
        return ("%d 周前" % (days // 7)) if zh else ("%dw ago" % (days // 7))

    @Slot()
    def clearChat(self):
        if self._running:
            self.toast.emit("当前正在运行，不能清空对话")
            return
        self._request_confirm("清空对话", "确定要清空当前会话吗？此操作会删除当前会话的消息历史。", self._clear_chat_now)

    def _clear_chat_now(self):
        self._model.clear()
        if self._session:
            self._session.reset()
        self._sessions[self._active]["rows"] = []
        self._sessions[self._active]["history"] = []
        self._bind_usage(self._sessions[self._active], reset=True)
        self._reset_run_state()
        self._plan_row = None
        self._refresh_tokens()
        self._save_all()
        self.toast.emit(self.tr("清空对话"))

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

    def _start_optimize_context(self):
        if self._running:
            self.toast.emit("正在生成回复，请稍后再压缩上下文")
            return
        if self._optimizing:
            self.toast.emit("正在压缩上下文，请稍候...")
            return
        if not self._session or not self._session.history:
            self.toast.emit("上下文无需压缩")
            return

        sess_id = self._sessions[self._active]["id"] if self._sessions else ""
        hist_snapshot = copy.deepcopy(self._session.history)
        model = self._model_name
        prov_arg = self._provider
        if self._is_custom_key(self._provider):
            self._apply_custom_provider(self._custom_provider(self._provider))
            prov_arg = "custom"
        supports_vision = self._current_model_supports_vision()
        ctx_limit = self._active_model_context()
        state_ctx = self._active_task_state_summary()

        # 摘要请求用这段对话正在用的系统提示与工具：前缀一致，命中提示缓存
        sess = self._session
        sys_ctx = getattr(sess, "_sys_ctx", None)
        sys_prompt = sess.build_messages(sys_ctx if sys_ctx is not None
                                         else sess.context_block(self._memory_enabled))[0]["content"]
        tools = list(getattr(sess, "tools", None) or []) or None

        self._optimizing = True
        # 手动压缩与自动压缩一样落在对话里：一行状态（压缩中 → 已压缩 / 压缩失败）
        self._opt_bm = BlockModel()
        self._opt_block = {"kind": "compaction"}
        self._set_compaction_block(self._opt_block, "running", {})
        self._model.append({"type": "ai", "payload": {"bm": self._opt_bm, "ts": time.time()}})
        self._opt_bm.sync([self._opt_block])
        self._ui_status("compacting")

        def work():
            try:
                new_hist, stats = sess.client.compress_history(
                    hist_snapshot,
                    context_limit=ctx_limit,
                    model=model,
                    provider=prov_arg,
                    supports_vision=supports_vision,
                    tools=tools,
                    use_llm=True,
                    state_context=state_ctx,
                    system_prompt=sys_prompt,
                )
                payload = {"ok": True, "session_id": sess_id, "history": new_hist, "stats": stats}
            except Exception as e:
                payload = {"ok": False, "session_id": sess_id, "error": str(e)}
            self._sigOptimizeDone.emit(json.dumps(payload, ensure_ascii=False, default=str))

        threading.Thread(target=work, daemon=True).start()

    def _active_task_state_summary(self):
        """提取当前活跃的 Plan / Todo 进度摘要，供压缩检查点保活。
        尾部追加场景台账（本 hip 此前创建、当前仍在的节点清单）——压缩后
        Agent 不对"已建了什么"失忆，避免重复创建/重新探测整个网络。"""
        lines = []
        plan = getattr(self, "_plan_payload", None)
        if isinstance(plan, dict) and plan.get("steps"):
            title = str(plan.get("title") or "Current Plan").strip()
            phase = str(getattr(self, "_plan_phase", "") or "")
            lines.append(f"Plan: {title}" + (f" (phase: {phase})" if phase else ""))
            for idx, st in enumerate(plan.get("steps") or [], 1):
                if not isinstance(st, dict):
                    continue
                status = st.get("status") or st.get("state") or "pending"
                step_title = str(st.get("title") or st.get("text") or st.get("description") or "").strip()
                if step_title:
                    lines.append(f"  {idx}. [{status}] {step_title}")
        todo_blk = getattr(self, "_todo_block", None)
        if isinstance(todo_blk, dict) and todo_blk.get("items"):
            lines.append("Todos:")
            for it in todo_blk.get("items") or []:
                if not isinstance(it, dict):
                    continue
                status = it.get("status") or "pending"
                text = str(it.get("text") or "").strip()
                if text:
                    lines.append(f"  - [{status}] {text}")
        try:
            from ..core import task_ledger
            hip = ""
            for inst in (self._houdini_instances or []):
                if inst.get("active") and inst.get("hip_path"):
                    hip = inst["hip_path"]
                    break
            if hip:
                led = task_ledger.summary(hip)
                if led:
                    lines.append("")
                    lines.append(led)
        except Exception:
            pass
        return "\n".join(lines)

    @Slot(str)
    def _ui_compaction(self, raw):
        """自动压缩（回复进行中）：对话里一行状态，压缩中 → 已压缩 / 压缩失败（同 Claude，不弹 toast）。"""
        try:
            d = json.loads(raw)
        except Exception:
            return
        state = d.get("state") or "done"
        blk = self._compaction_block
        if state == "running" or blk is None:
            blk = {"kind": "compaction"}
            self._blocks.append(blk)
            self._compaction_block = blk
        self._set_compaction_block(blk, state, d)
        if state == "running":
            self._ui_status("compacting")
        else:
            self._compaction_block = None
            if self._status_phase == "compacting":
                self._ui_status("thinking")
        self._flush()

    @staticmethod
    def _set_compaction_block(blk, state, d):
        blk["state"] = state
        blk["before_tokens"] = int(d.get("before_tokens") or blk.get("before_tokens") or 0)
        blk["after_tokens"] = int(d.get("after_tokens") or 0) if state == "done" else 0
        blk["ineffective"] = bool(d.get("ineffective", False))
        blk["reason"] = str(d.get("reason") or "")

    def _finish_opt_block(self, state, d):
        blk, bm = self._opt_block, self._opt_bm
        if blk is not None and bm is not None:
            self._set_compaction_block(blk, state, d)
            bm.sync([blk])
        self._opt_block = self._opt_bm = None
        if self._status_phase == "compacting" and not self._running:
            self._ui_status("")

    def _on_optimize_done(self, raw):
        self._optimizing = False
        try:
            data = json.loads(raw)
        except Exception:
            data = {"ok": False, "error": "结果无法解析"}
        if not data.get("ok"):
            self._finish_opt_block("failed", {"reason": str(data.get("error") or "")})
            return
        # 若压缩期间用户切走了会话或发起了新请求，则丢弃过时结果
        cur_id = self._sessions[self._active]["id"] if self._sessions else ""
        if self._running or not self._session or data.get("session_id") != cur_id:
            self._finish_opt_block("failed", {"reason": "会话已切换或已有新请求，结果已丢弃"})
            return
        stats = data.get("stats") or {}
        # 将手动压缩的 LLM 摘要 token 计入会话统计
        u = stats.get("usage")
        if isinstance(u, dict) and u:
            self._accumulate_usage({"usage": u, "call_records": []})
        if not stats.get("compressed"):
            self._finish_opt_block("failed", {"reason": str(stats.get("reason") or "没有可压缩的内容")})
            return
        self._session.history = data.get("history") or []
        self._ctx_anchor = None     # 真实用量对应的是压缩前的 history
        self._sessions[self._active].setdefault("usage", {}).pop("ctx", None)
        self._finish_opt_block("done", {"before_tokens": stats.get("before_tokens", 0),
                                        "after_tokens": stats.get("after_tokens", 0)})
        self._refresh_tokens()
        self._save_all()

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

    def _set_language(self, lang):
        self._lang = lang
        from houdini_agent.utils.lang import set_language
        set_language(lang)
        self.langChanged.emit()
        self.providerChanged.emit()   # providerLabel / 思考强度标签
        self.sceneChanged.emit()      # 场景状态行

    def _open_api_key(self):
        if not self._session:
            self.toast.emit("AI 后端尚未就绪，请稍候几秒再试")
            return
        if self._sub_kind():
            self._sub_dialog_provider = self._provider
            self.openSubscriptionDialog.emit()
            return
        try:
            self.openApiKeyDialog.emit(self._provider)
        except Exception as e:
            print("[controller] set api key failed:", e)

    @Slot(str, str, result=bool)
    def submitApiKey(self, provider, key):
        key = (key or "").strip()
        provider = provider or self._provider
        if not key:
            self.toast.emit("API Key 不能为空")
            return False
        # Meshy 不是聊天 provider，单独路由到自包含的 meshy 模块（不依赖聊天后端）
        if provider == "meshy":
            if _meshy is None:
                self.toast.emit(self.tr("Meshy 集成不可用"))
                return False
            ok = _meshy.set_api_key(key, persist=True)
            self.toast.emit(self.tr("已连接 Meshy 账号。") if ok else self.tr("保存 Meshy Key 失败"))
            if ok:
                # 校验并同步账号信息（余额 + 资产）
                self.syncMeshyAccount()
                self.refreshLibrary()
            return bool(ok)
        if not self._session:
            self.toast.emit("AI 后端尚未就绪，请稍候几秒再试")
            return False
        try:
            self._session.client.set_api_key(key, persist=True, provider=provider)
            self.toast.emit("已保存 %s 的 API Key。" % provider)
            return True
        except Exception as e:
            self._info("API Key", "保存失败：%s" % e)
            return False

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

    # ---- 安装阶段（主线程） ----
    # 1) Agent 正在回答或还有后台 Meshy 任务时不安装（安装要退出应用，会打断它们），
    #    进入 waiting，空闲后自动继续；
    # 2) 免安装器原子替换（mode='swap'）或用户目录静默安装直接保存退出，1 秒内无窗口换新重启；
    # 3) 若装在 Program Files 需要 UAC，等授权通过再退出，拒绝授权时保持运行并可重试。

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

    # ---- 订阅登录（本机 CPA：ChatGPT 走 Codex OAuth，Claude 走 Claude Code OAuth） ----
    # 后台线程只发 (str, str) 信号回主线程（PySide6 跨线程 Signal(dict) 会崩，见 memory）。

    @Slot(str)
    def openExternalUrl(self, url):
        try:
            import webbrowser
            if url:
                webbrowser.open(url)
        except Exception:
            pass

    def _open_token_panel(self):
        self.openTokenDialog.emit()

    @Slot(result="QVariantMap")
    def tokenStats(self):
        s = self._token_stats
        ctx_limit = self._context_limit()
        # breakdown 是"分项自洽"口径（纯估算，分项加总=used）；ctx 锚点是
        # "上一轮 API 真实计量 + 增量"口径。以前头部用锚点、分项用估算，
        # 两套数字同屏（705.3k vs 分项和 389k）让用户没法对账。
        # 现在：头部 = 分项和（与色条/图例/可用空间严丝合缝）；
        # 锚点真值降级为副行"最近请求实际"，两个口径各自成立。
        bd = self._estimate_breakdown() or {}
        ctx_used = (int(bd.get("messages", 0)) + int(bd.get("system_prompt", 0))
                    + int(bd.get("system_tools", 0)) + int(bd.get("mcp_tools", 0)) + int(bd.get("plugin_tools", 0))
                    + int(bd.get("skills", 0)) + int(bd.get("memory_files", 0)))
        anchored = self._estimate_ctx()
        self._ctx_text = "%s / %s" % (self._fmt_k(ctx_used), self._fmt_k(ctx_limit))
        # reasoning 是 output 的子集，回退计算 total 时绝不能重复累加 reasoning
        total = s["total"] or (s["input"] + s["output"])
        requests = max(0, s["requests"])
        cache_read = int(s.get("cache_read", 0) or 0)
        cache_write = int(s.get("cache_write", 0) or 0)
        cache_miss = int(s.get("cache_miss", 0) or 0)
        cache_denom = int(s.get("input", 0) or 0) or (cache_read + cache_write + cache_miss)
        hit_rate = (min(float(cache_read), float(cache_denom)) / float(cache_denom)) if cache_denom > 0 else 0.0
        return {
            "requests": s["requests"], "input": s["input"], "output": s["output"],
            "reasoning": s["reasoning"], "cache_read": cache_read,
            "cache_write": cache_write, "cache_miss": cache_miss, "total": total,
            "avg_per_request": int(total / requests) if requests else 0,
            "ctx_used": ctx_used, "ctx_limit": ctx_limit, "ctx_text": self._ctx_text,
            "ctx_pct": float(ctx_used) / float(ctx_limit or 1),
            "ctx_actual": max(0, int(anchored)) if anchored else 0,
            "cache_total": cache_denom,
            "cache_hit_rate": hit_rate,
            "model": self._model_name,
            # 上下文构成（Claude Desktop context breakdown）；无会话时为空 → UI 隐藏
            "has_breakdown": bool(bd),
            "bd_messages": bd.get("messages", 0),
            "bd_system": bd.get("system_prompt", 0),
            "bd_systools": bd.get("system_tools", 0),
            "bd_mcp": bd.get("mcp_tools", 0),
            "bd_plugin": bd.get("plugin_tools", 0),
            "bd_skills": bd.get("skills", 0),
            "bd_memory": bd.get("memory_files", 0),
            "bd_buffer": bd.get("autocompact_buffer", 0),
            "bd_free": bd.get("free", 0),
            "bd_systools_n": bd.get("n_system_tools", 0),
            "bd_mcp_n": bd.get("n_mcp_tools", 0),
            "bd_plugin_n": bd.get("n_plugin_tools", 0),
            "bd_plugin_avail": bd.get("n_plugin_available", 0),
            "bd_skills_n": bd.get("n_skills", 0),
            "bd_memory_n": bd.get("n_memory", 0),
            # 距自动压缩：真实触发点(85% 上限) - 分项和（与头部同口径）。
            # 传原始数字，格式化由前端负责。
            "until_compact": max(0, int(bd.get("compaction_at", int(ctx_limit * 0.85)) - ctx_used)),
        }

    def _close_session_now(self, idx):
        if idx < 0 or idx >= len(self._sessions) or len(self._sessions) <= 1:
            return
        try:
            if self._cache_dir:
                p = self._cache_dir / ("session_%s.json" % self._sessions[idx]["id"])
                if p.exists():
                    p.unlink()
        except Exception:
            pass
        if idx == self._active:
            del self._sessions[idx]
            self._active = max(0, idx - 1)
            self._load_active()
        else:
            self._snapshot_active()
            del self._sessions[idx]
            if self._active > idx:
                self._active -= 1
        self._prune_nav()
        self.sessionsChanged.emit()
        self._save_all()

    # ---- images (multimodal) ----
    # 附图在进入输入框时就缩到长边 1568（Claude 也会把更大的图缩到这个尺寸，模型看到的没有区别），
    # 编码与传输量都小得多；输入框只拿 ~160px 的缩略图，不再把整张图在页面和 Python 之间来回传。
    IMAGE_MAX_EDGE = 1568
    THUMB_EDGE = 160

    def _add_image(self, data: bytes, media_type: str = ""):
        """解码 → 必要时缩小 → 重新编码，加入待发图片并生成缩略图。返回错误文本或空串。"""
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
        from PySide6.QtGui import QImage
        img = QImage.fromData(data)
        if img.isNull():
            return "无法识别的图片"
        if max(img.width(), img.height()) > self.IMAGE_MAX_EDGE:
            img = img.scaled(self.IMAGE_MAX_EDGE, self.IMAGE_MAX_EDGE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            data = b""

        def enc(im, fmt, q=-1):
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.WriteOnly)
            im.save(buf, fmt, q)
            return bytes(ba)

        if data and media_type in ("image/png", "image/jpeg", "image/gif", "image/webp"):
            mt = media_type            # 原图够小且是模型支持的格式：原样保留，不重新编码
        elif media_type == "image/jpeg" or not img.hasAlphaChannel() and media_type not in ("image/png", ""):
            data, mt = enc(img, "JPG", 90), "image/jpeg"
        else:
            data, mt = enc(img, "PNG"), "image/png"
        thumb = img.scaled(self.THUMB_EDGE, self.THUMB_EDGE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        tfmt, tmt = ("PNG", "image/png") if thumb.hasAlphaChannel() else ("JPG", "image/jpeg")
        self._pending_images.append((base64.b64encode(data).decode("ascii"), mt))
        self._pending_thumbs.append("data:%s;base64,%s" % (tmt, base64.b64encode(enc(thumb, tfmt, 85)).decode("ascii")))
        self.imagesChanged.emit()
        return ""

    def _clear_pending_images(self):
        self._pending_images = []
        self._pending_thumbs = []

    def _take_attachments(self):
        """取走输入框里的图片（发送时）：((b64, mt) 列表, 缩略图列表)。"""
        att = (list(self._pending_images), list(self._pending_thumbs))
        if att[0]:
            self._clear_pending_images()
            self.imagesChanged.emit()
        return att

    def _restore_attachments(self, msg):
        """收回一条消息时，把它带的图片放回输入框。"""
        imgs = msg.get("images") or []
        if imgs:
            self._pending_images += list(imgs)
            self._pending_thumbs += list(msg.get("thumbs") or [])
            self.imagesChanged.emit()

    @Slot(str)
    def attachImage(self, url):
        """附加一张图片：data:image/...;base64,...（页面读出的文件）或 file:// / 本地路径。"""
        if not self._current_model_supports_vision():
            self.toast.emit("当前模型不支持图片输入，已忽略图片")
            return
        try:
            m = re.match(r"data:(image/[\w.+-]+);base64,(.+)", url or "", re.S)
            if m:
                err = self._add_image(base64.b64decode(m.group(2)), m.group(1))
            else:
                path = url
                if path.startswith("file:///"):
                    path = path[8:] if os.name == "nt" else path[7:]
                elif path.startswith("file://"):
                    path = path[7:]
                ext = os.path.splitext(path)[1].lower().lstrip(".")
                mt = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                      "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp"}.get(ext)
                if mt is None:
                    self.toast.emit("不支持的图片格式：.%s" % ext)
                    return
                with open(path, "rb") as f:
                    err = self._add_image(f.read(), mt)
            if err:
                self.toast.emit("添加图片失败：%s" % err)
        except Exception as e:
            print("[controller] attachImage failed:", e)
            self.toast.emit("添加图片失败：%s" % e)

    @Slot()
    def clearImages(self):
        self._clear_pending_images()
        self.imagesChanged.emit()

    @Slot(result="QVariantList")
    def pendingImageUris(self):
        """输入框里显示的缩略图（不是原图）。"""
        return list(self._pending_thumbs)

    @Slot(int)
    def removeImage(self, idx):
        if 0 <= idx < len(self._pending_images):
            del self._pending_images[idx]
            del self._pending_thumbs[idx]
            self.imagesChanged.emit()

    @Slot()
    def pasteImage(self):
        if not self._current_model_supports_vision():
            self.toast.emit("当前模型不支持图片输入，已忽略图片")
            return
        try:
            from PySide6.QtCore import QBuffer, QByteArray, QIODevice
            from PySide6.QtGui import QGuiApplication
            img = QGuiApplication.clipboard().image()
            if img.isNull():
                self.toast.emit("剪贴板中没有图片")
                return
            if max(img.width(), img.height()) > self.IMAGE_MAX_EDGE:
                from PySide6.QtCore import Qt
                img = img.scaled(self.IMAGE_MAX_EDGE, self.IMAGE_MAX_EDGE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.WriteOnly)
            img.save(buf, "PNG")
            err = self._add_image(bytes(ba), "image/png")
            if err:
                self.toast.emit("粘贴图片失败：%s" % err)
        except Exception as e:
            print("[controller] pasteImage failed:", e)
            self.toast.emit("粘贴图片失败：%s" % e)

    # ---- input completers ----
    # 场景节点路径：按层级逐层取，最多 2000 个（allSubChildren 在大场景里要先建完整列表）
    _NODE_PATHS_CODE = """
_result = []
_todo = [hou.node(_r) for _r in ('/obj', '/out', '/mat', '/stage', '/ch')]
_todo = [_n for _n in _todo if _n is not None]
while _todo and len(_result) < 2000:
    _n = _todo.pop(0)
    for _c in _n.children():
        _result.append(_c.path())
        _todo.append(_c)
"""

    @Slot(result="QVariantList")
    def nodePaths(self):
        """@ 补全数据源：对话里出现过的节点在前，再是场景里的节点。立即返回缓存，不在界面线程上等 Houdini；
        缓存超过 5 秒且 Houdini 在线时后台刷新，刷新完发 nodePathsChanged。"""
        seen = list(dict.fromkeys(self._node_name_map.values()))
        known = set(seen)
        scene = [p for p in getattr(self, "_nodepaths_cache", []) if p not in known]
        stale = time.monotonic() - getattr(self, "_nodepaths_t", 0) >= 5.0
        if self._houdini_instances and stale and not getattr(self, "_nodepaths_busy", False):
            self._nodepaths_busy = True
            threading.Thread(target=self._refresh_node_paths, daemon=True).start()
        return seen + scene

    def _refresh_node_paths(self):
        try:
            res = self.app_houdini_python(
                self._NODE_PATHS_CODE,
                timeout=5)
            out = res.get("value") if isinstance(res, dict) and res.get("success") else None
            if isinstance(out, list):
                self._nodepaths_cache = [str(p) for p in out]
                self.nodePathsChanged.emit()
        except Exception as e:
            print("[controller] node paths failed:", e)
        finally:
            self._nodepaths_t = time.monotonic()
            self._nodepaths_busy = False

    # ---- 多自定义供应商：数据模型 / 持久化 / 运行时应用 ----
    @staticmethod
    def _is_custom_key(key):
        return bool(key) and isinstance(key, str) and key.startswith("custom:")

    def _custom_provider(self, key):
        """按激活键 'custom:<id>' 取得供应商 dict；非自定义或未找到返回 None。"""
        if not self._is_custom_key(key):
            return None
        pid = key[len("custom:"):]
        for p in self._custom_providers:
            if p.get("id") == pid:
                return p
        return None

    def _provider_model_names(self, key):
        p = self._custom_provider(key)
        if p is not None:
            return [m.get("name") for m in (p.get("models") or []) if m.get("name")]
        kind = self._sub_kind(key)
        if kind:
            try:
                from houdini_agent.subscription import manager
                return manager.cached_models(kind)
            except Exception:
                pass
        return MODEL_MAP.get(key, [])

    def _model_meta(self, key, model):
        p = self._custom_provider(key)
        if p is not None:
            for m in (p.get("models") or []):
                if m.get("name") == model:
                    return m
        return None

    def _active_model_context(self):
        meta = self._model_meta(self._provider, self._model_name)
        if meta is not None:
            return self._to_int(meta.get("context"), 128000) or 128000
        kind = self._sub_kind()
        if kind:
            # 订阅渠道的窗口与同名模型的 API 直连不同（Codex 多为 272K），按订阅目录取
            from houdini_agent.subscription import model_context
            return model_context(kind, self._model_name)
        # 静态表未命中时回落到 catalog 的推断（缓存 meta → 静态表 → 家族推断）
        return CONTEXT_LIMITS.get(self._model_name) or catalog.context_limit(self._model_name, self._provider)

    def _active_model_vision(self):
        meta = self._model_meta(self._provider, self._model_name)
        if meta is not None:
            return bool(meta.get("vision"))
        if self._sub_kind():
            return True     # Codex / Claude 订阅目录里的模型都支持图片输入
        if self._model_name in VISION_MODELS:
            return True
        return catalog.supports_vision(self._model_name, self._provider)

    def _apply_custom_provider(self, p):
        """把某自定义供应商的 url/key/协议应用到 client（被选中或运行前调用）。"""
        if not (self._session and p):
            return
        try:
            self._session.client.set_custom_provider(
                str(p.get("base_url", "")), str(p.get("api_key", "")),
                True, bool(p.get("anthropic")))
        except Exception as e:
            print("[controller] apply custom provider failed:", e)

    def _save_custom_providers(self):
        try:
            QSettings("HoudiniAI", "Assistant").setValue(
                "custom_providers", json.dumps(self._custom_providers, ensure_ascii=False))
        except Exception as e:
            print("[controller] save custom providers failed:", e)

    def _load_custom_providers(self):
        """从 QSettings 读取自定义供应商列表。"""
        s = QSettings("HoudiniAI", "Assistant")
        out = []
        try:
            raw = s.value("custom_providers", "")
            if raw:
                data = json.loads(raw) if isinstance(raw, str) else raw
                if isinstance(data, list):
                    for p in data:
                        if isinstance(p, dict) and p.get("id") and p.get("base_url"):
                            p.setdefault("name", p.get("id"))
                            p.setdefault("api_key", "")
                            p.setdefault("anthropic", False)
                            p.setdefault("models", [])
                            out.append(p)
        except Exception as e:
            print("[controller] load custom providers failed:", e)
        self._custom_providers = out

    def _load_custom(self):
        """会话建立/切换后，如果当前激活的是某自定义供应商，把它的配置应用到 client。"""
        p = self._custom_provider(self._provider)
        if p is not None:
            self._apply_custom_provider(p)

    @staticmethod
    def _is_placeholder_custom_url(url):
        try:
            from urllib.parse import urlparse
            p = urlparse((url or "").strip())
            host = (p.hostname or "").lower()
            if p.scheme not in ("http", "https") or not host:
                return True
            return host in ("example.com", "example.org", "example.net")
        except Exception:
            return True

    def _revert_provider_from_custom(self):
        # custom not configured -> fall back to a real provider
        self._provider = "duojie"
        self._model_name = MODEL_MAP["duojie"][0]
        self.providerChanged.emit()
        self.modelChanged.emit()
        self._save_prefs()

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

    # ---- node focus ----

    # ---- persistence ----
    def _save_all(self, flush=False):
        if not self._cache_dir:
            return
        _save_lock = getattr(type(self), "_save_lock", None)
        if _save_lock is None:
            _save_lock = type(self)._save_lock = threading.Lock()
        try:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            manifest = {"active": self._active,
                        "sessions": [{"id": s["id"], "title": s["title"],
                                      "pinned": bool(s.get("pinned", False)),
                                      "parent_id": s.get("parent_id") or "",
                                      "updated": s.get("updated") or 0,
                                      "provider": s.get("provider", self._provider),
                                      "model": s.get("model", self._model_name)}
                                     for s in self._sessions]}
            # 桌面版和命令行版可以同时开着，共用这份清单：另一个进程新建、本进程不知道的会话
            # （会话文件还在 = 没被删）保留在清单末尾，不被这次写盘抹掉。
            mine = {s["id"] for s in self._sessions}
            try:
                disk = json.loads((self._cache_dir / "manifest.json").read_text(encoding="utf-8"))
                manifest["sessions"] += [e for e in disk.get("sessions", [])
                                         if e.get("id") and e["id"] not in mine
                                         and (self._cache_dir / ("session_%s.json" % e["id"])).exists()]
            except (OSError, ValueError, AttributeError):
                pass
            (self._cache_dir / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            # 只重写有变化的会话：rows / history 每次快照都是新对象，比较身份即可。
            # 以前每轮结束把所有会话整体重新序列化写盘，长会话下这一步就要几百毫秒。
            saved = self._saved_refs
            dirty = []
            for s in self._sessions:
                sig = self._session_sig(s)
                old = saved.get(s["id"])
                if old is not None and old[0] is sig[0] and old[1] is sig[1] and old[2:] == sig[2:]:
                    continue
                data = {"id": s["id"], "title": s["title"], "rows": s["rows"], "history": s["history"],
                        "ctx_state": s.get("ctx_state") or {},
                        "pinned": bool(s.get("pinned", False)),
                        "parent_id": s.get("parent_id") or "",
                        "updated": s.get("updated") or 0,
                        "provider": s.get("provider", self._provider),
                        "model": s.get("model", self._model_name),
                        "usage": s.get("usage") or {}}
                dirty.append((s["id"], data, sig))
            # 已删除的会话从签名表清理（即使本轮没有 dirty 也要做）
            live = {s["id"] for s in self._sessions}
            for k in [k for k in saved if k not in live]:
                del saved[k]
            if not dirty:
                return
            # json.dumps + 写盘挪到后台线程：活跃会话几十 MB 时主线程同步序列化
            # 会卡 UI 一拍（每轮结束都能感到的顿挫）。深拷贝快照后立即返回，后台
            # 线程只碰自己的拷贝，不与 UI 并发修改；tmp+os.replace 原子落盘，
            # 写一半崩溃不会损坏会话文件。flush=True（关闭窗口时）同步执行，
            # 确保进程退出前最后一轮一定落盘。
            import threading as _th
            dirty_copy = [(sid, copy.deepcopy(data), sig) for sid, data, sig in dirty]
            cache_dir = str(self._cache_dir)

            def _write_all():
                with _save_lock:
                    try:
                        for sid, data, sig in dirty_copy:
                            p = os.path.join(cache_dir, "session_%s.json" % sid)
                            tmp = "%s.%d.tmp" % (p, _th.get_ident())
                            with open(tmp, "w", encoding="utf-8") as f:
                                json.dump(data, f, ensure_ascii=False, default=str)
                            os.replace(tmp, p)
                            saved[sid] = sig   # 写完成才记账（防后续 flush 误判"无变化"而跳过）
                    except Exception as e:
                        print("[controller] bg session save failed:", e)

            if flush:
                _write_all()
            else:
                threading.Thread(target=_write_all, daemon=True).start()
            # saved_refs 记账在 _write_all 锁内完成（写完成才记账）
        except Exception as e:
            print("[controller] save sessions failed:", e)

    def _session_sig(self, s):
        return (s.get("rows"), s.get("history"), s.get("title"),
                bool(s.get("pinned", False)), s.get("parent_id") or "",
                s.get("provider", self._provider), s.get("model", self._model_name))

    @Slot()
    def restore(self):
        if not self._cache_dir:
            return
        try:
            mpath = self._cache_dir / "manifest.json"
            if not mpath.exists():
                return
            manifest = json.loads(mpath.read_text(encoding="utf-8"))
            loaded = []
            for entry in manifest.get("sessions", []):
                sid = entry.get("id")
                p = self._cache_dir / ("session_%s.json" % sid)
                if p.exists():
                    d = json.loads(p.read_text(encoding="utf-8"))
                    loaded.append({"id": d.get("id", sid), "title": d.get("title", "新对话"),
                                   "rows": d.get("rows", []), "history": d.get("history", []),
                                   "ctx_state": d.get("ctx_state") or {},
                                   "pinned": bool(d.get("pinned", entry.get("pinned", False))),
                                   "parent_id": d.get("parent_id", entry.get("parent_id", "")) or "",
                                   "updated": d.get("updated", entry.get("updated", 0)),
                                   "provider": d.get("provider", entry.get("provider", self._provider)),
                                   "model": d.get("model", entry.get("model", self._model_name)),
                                   "usage": d.get("usage") if isinstance(d.get("usage"), dict) else {}})
            if loaded:
                self._sessions = loaded
                self._active = min(int(manifest.get("active", 0)), len(loaded) - 1)
                self._nav_history = [self._sessions[self._active]["id"]]
                self._nav_pos = 0
                self.navHistoryChanged.emit()
                # 磁盘内容即已保存状态；旧会话里内联的 base64 图片顺手外置，
                # 被迁移的会话不记签名，下面立即重写一次把文件瘦下来。
                migrated = False
                for sess in loaded:
                    if self._externalize_rows(sess["rows"]):
                        sess["rows"] = list(sess["rows"])
                        migrated = True
                    else:
                        self._saved_refs[sess["id"]] = self._session_sig(sess)
                self._load_active()
                self.sessionsChanged.emit()
                if migrated:
                    self._save_all()
                self._gc_images()
        except Exception as e:
            print("[controller] restore failed:", e)

    @Slot()
    def stop(self):
        """Claude 桌面端语义：有模型还没读到的消息时，第一次 Stop 先把它们收回输入框，
        不停止；再按一次才停止。排队消息留在队列里，停止后不自动发送。"""
        if self._running and self._recall_all_steers():
            self.toast.emit(self.tr("未读消息已收回输入框；再按一次停止"))
            return
        if self._session:
            self._session.stop()
        self._stopping = True
        self.stoppingChanged.emit()

    @Slot(str, result=bool)
    def send(self, text):
        return self._send(text)

    def _send(self, text, attachments=None):
        """attachments=None：用输入框里的图片；否则用给定的 (图片, 缩略图)（排队消息自带的）。"""
        text = (text or "").strip()
        if not text:
            return False
        self._suggest_on_send(text)
        if self._running:
            # 运行中 Enter：模型在下一步读到（不打断当前工具）；显示在对话末尾直到被读取。
            # Ctrl+Enter 排到之后走 enqueuePrompt。图片随消息一起取走。
            self._steer_queue.append(self._new_msg(text, attachments or self._take_attachments()))
            self.queueChanged.emit()
            return True
        if self._sub_kind() and self._session and not self._sub_logged_in():
            self.toast.emit(self.tr("请先登录 %s" % PROVIDER_LABELS.get(self._provider, "")))
            self._sub_dialog_provider = self._provider
            self.openSubscriptionDialog.emit()
            return False
        # name the session from its first user message
        sess = self._rt_session()
        if sess is not None and sess["title"] == "新对话":
            sess["title"] = text[:14]
            self.sessionsChanged.emit()
        supports_vision = self._current_model_supports_vision()
        attached = (attachments or self._take_attachments())[0]
        # 记下最近一次附带的图片(data URI)，供 meshy_image_to_image 做图生图时引用。
        # 只在【本轮确实有附图】时更新——这样"先传图、下一轮再说改图"也能拿到图。
        if attached:
            self._last_attached_images = ["data:%s;base64,%s" % (mt, b64) for (b64, mt) in attached]
        images = attached if supports_vision else []
        if attached and not supports_vision:
            self.toast.emit("当前模型不支持图片输入，本次只发送文本（但图片仍可用于 Meshy 图生图）")
        payload = {"text": text, "ts": time.time()}
        # 在用户气泡里显示附带的缩略图（无论模型是否支持视觉，用户都该看到自己上传了什么）
        if attached:
            payload["images"] = [self._externalize_image("data:%s;base64,%s" % (mt, b64))
                                 for (b64, mt) in attached]
        self._model.append({"type": "user", "payload": payload})
        self._log_chat("USER", text)
        run_prompt = text
        prj_ins = self._active_project_instructions() if hasattr(self, "_active_project_instructions") else ""
        if prj_ins:
            run_prompt = prj_ins + "\n\n" + text
        if self._session and self._mode == "Plan":
            self._plan_phase = "planning"
            self._start_run(run_prompt, tools=self._planning_tools(), max_iter=20, images=images)
        elif self._session and self._mode == "Ask":
            # Ask = read-only: restrict to non-mutating tools
            self._plan_phase = "idle"
            self._start_run(run_prompt, tools=self._ask_tools(), max_iter=15, images=images)
        else:
            self._plan_phase = "idle"
            self._start_run(run_prompt, tools=None, max_iter=None, images=images)
        return True

    def _start_run(self, user_text, tools, max_iter, images=None):
        self._bm = BlockModel()
        # hip：这条回复操作的场景；里面的节点路径点击时按它定位（换了场景会先问要不要打开它）
        self._ai_row = self._model.append({"type": "ai", "payload": {"bm": self._bm, "ts": time.time(),
                                                                     "hip": self.app_active_hip()}})
        self._reset_run_state()
        self._turn_id = uuid.uuid4().hex[:10]   # 检查点按轮次去重
        self._turn_guard = {"nudges": 0, "stop_blocks": 0}
        self._t0 = time.monotonic()
        s = self._token_stats
        self._tokens_at_turn_start = s.get("input", 0) + s.get("output", 0)
        self._set_running(True)
        if not self._session:
            self._simulate(user_text)
            return
        supports_vision = self._current_model_supports_vision()
        # 自定义供应商：跑之前把它的 url/key/协议应用到 client，并以 "custom" 走运行路由
        prov_arg = self._provider
        if self._is_custom_key(self._provider):
            self._apply_custom_provider(self._custom_provider(self._provider))
            prov_arg = "custom"
        try:
            self._session.client.set_reasoning(self._current_effort())
        except Exception as e:
            print("[controller] set reasoning failed:", e)
        ctx_limit = self._active_model_context()
        initial_ctx = int(self._anchored_ctx() or 0)
        state_ctx = self._active_task_state_summary()
        self._session.active_hip = self.app_active_hip()
        others = self._other_runs_on_hip(self._session.active_hip)
        if others:
            note = self._hip_conflict_note(self._session.active_hip, others)
            state_ctx = (state_ctx + "\n\n" + note) if state_ctx else note
        # 供 app_tools（子代理等）复用本轮的模型路由
        self._run_model_info = {
            "model": self._model_name, "provider": prov_arg, "context_limit": ctx_limit,
            "supports_vision": supports_vision, "mode": self._mode,
        }
        rt = self._cur_rt()
        threading.Thread(
            target=self._run_in,
            args=(rt, self._worker, user_text, self._model_name, prov_arg, self._mode, tools, max_iter,
                  images, supports_vision, ctx_limit, initial_ctx, state_ctx),
            daemon=True, name="hagent-run-%s" % (rt.sid or ""),
        ).start()

    def _planning_tools(self):
        base = [t for t in self._session.tools
                if _is_readonly_tool(t.get("function", {}).get("name", ""))]
        if PLAN_TOOL_ASK_QUESTION:
            base.append(PLAN_TOOL_ASK_QUESTION)
        if PLAN_TOOL_CREATE:
            base.append(PLAN_TOOL_CREATE)
        return base

    def _execution_tools(self):
        base = list(self._session.tools)
        if PLAN_TOOL_UPDATE_STEP:
            base.append(PLAN_TOOL_UPDATE_STEP)
        return base

    def _ask_tools(self):
        # read-only tools only (no create/delete/set/execute)
        return [t for t in self._session.tools
                if _is_readonly_tool(t.get("function", {}).get("name", ""))]

    # ---- run state ----
    def _reset_run_state(self):
        self._blocks = []
        self._compaction_block = None
        self._think_block = None   # exec 块内的当前思考行（state:"think"）
        self._think_t0 = None
        self._answer_blocks = []   # 当前正文段解析出的 prose/code 块（流式中原位更新）
        self._seg_anchor = None    # 当前正文段紧跟在哪个块后面（None = 本轮开头）
        self._answer_parse_cache = None
        self._exec_block = None
        self._nodeop_group = None
        self._todo_block = None
        self._meshy_ops = {}            # op id -> Meshy progress block dict
        self._meshy_turn_cache = {}     # tool+args signature -> result (per-run dedup)
        self._streaming = None          # 正在写参数的工具行 {"row", "len"}
        self._streamed_rows = []        # 参数已写完、等执行认领的工具行（按顺序）
        self._planstream_block = None   # streaming plan preview
        self._think_text = ""
        self._prose_text = ""
        self._answer_dirty = False
        self._in_think = False
        self._cbuf = ""
        self._turn_bridge_target = None

    def _set_running(self, on):
        if on != self._running:
            self._running = on
            self.runningChanged.emit()
            self.sessionsChanged.emit()     # 侧栏的运行中标记

    def _get_stopping(self):
        return bool(getattr(self, "_stopping", False))
    stopping = Property(bool, _get_stopping, notify=stoppingChanged)

    # ---- worker thread ----
    def _worker(self, text, model, provider, mode, tools, max_iter, images=None,
                supports_vision=False, context_limit=None,
                initial_actual_tokens=0, state_context=""):
        def cb_content(t):
            vis, thk = self._split(t)
            if thk:
                self._sigThink.emit(thk)
            if vis:
                self._sigStatus.emit("generating")
                self._sigContent.emit(vis)

        def cb_think(t):
            if t:
                self._sigStatus.emit("thinking")
                self._sigThink.emit(t)

        def cb_tool_call(n, a):
            self._sigStatus.emit("tool:" + n)
            self._sigToolCall.emit(n, self._arg_preview(a))

        def cb_args_delta(name, delta, acc):
            if name == "create_plan":
                self._sigStatus.emit("planning")
                self._sigPlanStream.emit(acc)
            else:
                self._sigPreview.emit(name, acc)

        def cb_tool_result(n, a, r):
            ok = bool(r.get("success")) if isinstance(r, dict) else False
            detail = ""
            if isinstance(r, dict):
                detail = str(r.get("result") or r.get("error") or "")
            diff = r.get("_diff") if ok and isinstance(r, dict) else None
            self._sigToolResult.emit(n, ok, detail[:400], diff if isinstance(diff, dict) else None)
            self._collect_node_names(a, r)
            if n in ("execute_python", "execute_shell") and isinstance(r, dict):
                self._sigShell.emit(json.dumps({
                    "kind": n, "code": (a.get("code") or a.get("command") or ""),
                    "output": str(r.get("result", "")), "error": str(r.get("error", "")),
                    "success": ok,
                }, default=str))
            if ok and isinstance(r, dict):
                self._emit_node_ops(n, r)
                img = r.get("_viewport_image")
                if img:
                    mt = r.get("_image_media_type", "image/jpeg")
                    self._sigImage.emit("data:%s;base64,%s" % (mt, img))

        def cb_compaction(meta):
            m = meta or {}
            try:
                self._sigCompaction.emit(json.dumps({
                    "state": str(m.get("state") or "done"),
                    "before_tokens": int(m.get("before_tokens") or 0),
                    "after_tokens": int(m.get("after_tokens") or 0),
                    "ineffective": bool(m.get("ineffective", False)),
                }, ensure_ascii=False))
            except Exception:
                pass

        # 配置式 hooks：UserPromptSubmit 可阻断或追加上下文（在 worker 线程跑，不卡 UI）
        try:
            from ..core import config_hooks as _ch
            if _ch.has_hooks("UserPromptSubmit"):
                reason, extra = _ch.user_prompt_submit(text, self.app_active_hip())
                if reason:
                    self._sigDone.emit("[UserPromptSubmit hook 阻止] " + reason, False)
                    return
                if extra:
                    text = "%s\n\n[hook 附加上下文]\n%s" % (text, extra)
        except Exception as e:
            print("[hooks] UserPromptSubmit 失败:", e)
        try:
            self._log_external("Worker start provider=%s model=%s mode=%s" % (provider, model, mode))
            # 本轮开始时在后台线程锁定当前 Houdini 实例/场景指纹，防止中途关窗重连误写到另一份 .hip
            if getattr(self._session, "bridge", None) is not None:
                self._turn_bridge_target = self._probe_current_bridge_target()
            # 场景面板：读当前 .hip 的面板，概况附在本轮用户消息后；重置本轮的同步记录
            self._panels_turn_start()
            self._session.last_recalled = 0
            result = self._session.run(
                text, model, provider, mode,
                {"on_content": cb_content, "on_thinking": cb_think,
                 "on_tool_call": cb_tool_call, "on_tool_result": cb_tool_result,
                 "on_tool_args_delta": cb_args_delta,
                 "on_iteration_start": lambda i: self._sigStatus.emit("generating"),
                 "on_compaction": cb_compaction,
                 # 重试等过程提示只进状态栏，不进回复正文
                 "on_notice": lambda text: self._sigStatus.emit(str(text)),
                 # 真 steer：迭代边界被 agent loop 调用，原子取出待注入消息（注入后清空）
                 "on_steer": self._take_steer_inject,
                 # 回合结束检查：Stop hook / 计划或 Todo 未完成 / 只宣布不执行 → 注入提醒继续
                 "on_turn_end": self._on_turn_end},
                context_limit=(context_limit if context_limit else CONTEXT_LIMITS.get(model, 128000)),
                enable_thinking=True,
                supports_vision=supports_vision,
                tools=tools, max_iter=max_iter,
                images=images, memory=self._memory_enabled,
                initial_actual_tokens=initial_actual_tokens,
                state_context=state_context,
            )
            _n_rec = int(getattr(self._session, "last_recalled", 0) or 0)
            if _n_rec:
                self.toast.emit(self.tr("本轮调取了 %d 条相关记忆") % _n_rec)
            if isinstance(result, dict) and not result.get("ok", True):
                err = str(result.get("error") or result.get("final_content") or "AI request failed")
                self._log_external("Worker result error: " + err[:1000])
                self._accumulate_usage(result)      # 出错前已完成的请求也照实计入
                # 停止不是错误：单独传递，UI 走中性提示而非红色错误块
                self._sigDone.emit("" if result.get("stopped") else err,
                                   bool(result.get("stopped")))
                return
            self._accumulate_usage(result)
            self._sigDone.emit("", False)
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            print(tb)
            self._log_external("Worker exception: %s\n%s" % (e, tb))
            self._sigDone.emit(str(e), False)
        finally:
            self._finish_turn_checkpoint()

    def _finish_turn_checkpoint(self):
        """本轮有未快照的场景改动时，后台存最终进度快照（不覆盖用户 .hip）。"""
        turn_id = getattr(self, "_turn_id", "") or "na"

        def run():
            try:
                from ..core.app_tools import checkpoints as _cp
                _cp.finish_turn(self, turn_id)
            except Exception as e:
                print("[checkpoints] finish_turn:", e)
        threading.Thread(target=run, daemon=True, name="hagent-turn-checkpoint").start()

    def _accumulate_usage(self, result):
        if not isinstance(result, dict):
            return
        u = result.get("usage") or {}
        s = self._token_stats
        s["input"] += u.get("prompt_tokens", 0)
        s["output"] += u.get("completion_tokens", 0)
        s["reasoning"] += u.get("reasoning_tokens", 0)
        s["cache_read"] += u.get("cache_hit_tokens", 0)
        s["cache_write"] += u.get("cache_write_tokens", 0)
        s["cache_miss"] = s.get("cache_miss", 0) + u.get("cache_miss_tokens", 0)
        s["total"] += u.get("total_tokens", 0)
        recs = result.get("call_records")
        if isinstance(recs, list):
            self._call_records.extend(recs)
            s["requests"] += len(recs) if recs else (1 if u else 0)
        elif u:
            s["requests"] += 1
        self._update_ctx_anchor(recs)
        # note: _refresh_tokens() is invoked on the main thread in _ui_done

    def _update_ctx_anchor(self, recs):
        """用本轮最后一次 API 调用的真实用量锚定上下文占用：
        prompt_tokens 是模型实际看到的全部输入（系统提示/工具定义/历史/本轮工具结果），
        再加上它的回复（推理 token 不回传，扣掉），就是此刻 history 的真实 token 数。"""
        last = None
        for r in reversed(recs or []):
            if isinstance(r, dict) and r.get("input_tokens"):
                last = r
                break
        if not last or not self._session or not self._sessions:
            return
        out = int(last.get("output_tokens") or 0)
        reason = int(last.get("reasoning_tokens") or 0)
        if 0 < reason <= out:
            out -= reason
        anchor = {"tokens": int(last["input_tokens"]) + out,
                  "hist_len": len(getattr(self._session, "history", []) or [])}
        self._ctx_anchor = anchor
        sess = self._rt_session()
        if sess is not None:
            sess.setdefault("usage", {})["ctx"] = anchor

    # ---- tool executor (called by AIClient on the worker thread) ----
    _CONNECTION_TOOLS = frozenset({
        "check_houdini_connection", "repair_houdini_connection",
        "list_houdini_instances", "switch_houdini_instance",
        "run_in_houdini_instance", "transfer_nodes_between_instances",
    })

    def _dispatch_ui_local_tool(self, tool_name, kwargs):
        """统一分派 UI 本地工具（不经过 Houdini/Bridge/网络）。未命中返回 None。"""
        # SKILL.md（Agent Skills 开放标准）skill 的执行：读 Markdown 文件，
        # 不需要 Houdini——app 侧直接处理（Houdini 侧 skills 包可能是旧打包，
        # 没有这些 skill；run_skill 走 bridge 会报"不存在"）。
        if tool_name == "run_skill":
            res = self._dispatch_skill_tool(tool_name, kwargs)
            if res is not None:
                return res
        # 模型偶尔把 skill 当成工具直接调（skill_kinefx / kinefx）：按 run_skill 处理，而不是报"工具不存在"
        alias = tool_name[6:] if tool_name.startswith("skill_") else tool_name
        if tool_name.startswith("skill_") or "-" in tool_name:
            try:
                from houdini_agent.skills import _load_all, _registry
                _load_all()
                if alias in _registry:
                    res = self._dispatch_skill_tool("run_skill", {"skill_name": alias})
                    if res is not None:
                        return res
            except Exception:
                pass
        # 读图/读文件/列目录（app 侧本地执行）
        file_res = self._dispatch_file_tool(tool_name, kwargs)
        if file_res is not None:
            return file_res
        handlers = {
            "create_plan": lambda kw: self._handle_create_plan(kw),
            "update_plan_step": lambda kw: self._handle_update_plan_step(kw),
            "ask_question": lambda kw: self._handle_ask_question(kw),
            "add_todo": lambda kw: self._handle_todo("add_todo", kw),
            "update_todo": lambda kw: self._handle_todo("update_todo", kw),
            "meshy_task_status": lambda kw: self._meshy_task_status(kw),
        }
        fn = handlers.get(tool_name)
        if fn is not None:
            return fn(kwargs)
        if tool_name in MESHY_LOCAL_TOOLS and _meshy is not None:
            try:
                return _meshy.search_animations(kwargs)
            except Exception as e:
                return {"success": False, "error": "动作库检索失败: %s" % e}
        return None

    def _tool_executor(self, tool_name, **kwargs):
        # 工具调用观测：整体计时（覆盖 ui-local/meshy/bridge/主线程全部分支）
        _t0 = time.monotonic()
        internal = str(tool_name).startswith("__")
        # 配置式 hooks（hooks.json）：PreToolUse 可阻断或改写参数
        if not internal:
            try:
                from ..core import config_hooks as _ch
                if _ch.has_hooks("PreToolUse"):
                    reason, updated = _ch.pre_tool_use(tool_name, kwargs, self.app_active_hip())
                    if reason:
                        return {"success": False, "error": "[PreToolUse hook 阻止] " + reason}
                    if isinstance(updated, dict):
                        kwargs = updated
            except Exception as e:
                print("[hooks] PreToolUse 失败:", e)
        try:
            res = self._tool_executor_inner(tool_name, **kwargs)
        except Exception as e:
            try:
                from ..core import tool_observability as _obs
                _obs.record(tool_name, False, (time.monotonic() - _t0) * 1000.0, str(e))
            except Exception:
                pass
            raise
        try:
            from ..core import tool_observability as _obs
            _hip = ""
            for inst in (self._houdini_instances or []):
                if inst.get("active") and inst.get("hip_path"):
                    _hip = inst["hip_path"]
                    break
            _obs.record(tool_name,
                        bool(isinstance(res, dict) and res.get("success")),
                        (time.monotonic() - _t0) * 1000.0,
                        str(res.get("error") or "") if isinstance(res, dict) else "non-dict result",
                        _hip if isinstance(res, dict) and not res.get("success") else _hip)
        except Exception:
            pass
        try:
            self._panels_after_tool(tool_name, kwargs, res)     # 场景面板：记下改到的范围 / 改名时改写绑定
        except Exception as e:
            print("[scene_panels] after tool failed:", e)
        if not internal and isinstance(res, dict):
            try:
                from ..core import config_hooks as _ch
                if _ch.has_hooks("PostToolUse"):
                    note = _ch.post_tool_use(tool_name, kwargs, res, self.app_active_hip())
                    if note:
                        key = "result" if res.get("success") else "error"
                        res[key] = (str(res.get(key) or "") + "\n[PostToolUse hook] " + note).strip()
            except Exception as e:
                print("[hooks] PostToolUse 失败:", e)
        return res

    def _tool_executor_inner(self, tool_name, **kwargs):
        if self._session and self._session.client.is_stop_requested():
            return {"success": False, "error": "stopped"}

        local_res = self._dispatch_ui_local_tool(tool_name, kwargs)
        if local_res is not None:
            return local_res

        # Meshy 网络工具：同轮用完全相同的参数重复调用时直接返回旧结果，避免重复扣费。
        # 生图（MESHY_VISION_TOOLS）除外：生成是随机的，同一提示词再调一次就是要新的一批图。
        is_meshy_net = tool_name in MESHY_NETWORK_TOOLS and _meshy is not None
        meshy_sig = None
        if is_meshy_net and tool_name not in MESHY_VISION_TOOLS:
            try:
                meshy_sig = tool_name + "|" + json.dumps(kwargs, sort_keys=True, default=str)
            except Exception:
                meshy_sig = tool_name
            _cache = getattr(self, "_meshy_turn_cache", None)
            if _cache is not None and meshy_sig in _cache:
                print("[meshy] 同轮去重（确认前）：跳过重复调用 %s" % tool_name)
                return _cache[meshy_sig]

        # per-tool approval (confirm mode; respects session-level allowlist)
        if (self._confirm_mode
                and (tool_name in CONFIRM_TOOLS or tool_name in _app_tools.confirm_names())
                and tool_name not in getattr(self, "_session_allowed_tools", ())
                and not self._is_memory_write(tool_name, kwargs)):
            if not self._await_confirm(tool_name, kwargs):
                return {"success": False, "error": "用户取消了该操作"}

        # 场景检查点：本轮第一个改场景的工具执行前自动存档（确认门之后——被取消的不存）
        try:
            from ..core.app_tools import checkpoints as _cp
            if tool_name in _cp.MUTATING_TOOLS:
                _cp.maybe_auto_checkpoint(self, tool_name, getattr(self, "_turn_id", "") or "na")
        except Exception:
            pass

        # App 侧扩展工具（core/app_tools：文件写改/后台任务/子代理/外部 MCP/检查点…）
        app_res = _app_tools.dispatch(self, tool_name, kwargs)
        if app_res is not None:
            # 打开 / 回滚场景会换掉当前 .hip：按新场景重设本轮写目标锁，后续改动才不会被当成“场景被换了”拦下
            if tool_name in ("open_hip", "restore_checkpoint") and isinstance(app_res, dict) and app_res.get("success"):
                updated = self._probe_current_bridge_target()
                if updated:
                    self._turn_bridge_target = updated
                    self._retarget_turn_hip(updated)
            return app_res

        # 连接诊断/修复与多 Houdini 实例协作：必须在 app 侧执行，绝不走单一默认 bridge
        if tool_name in self._CONNECTION_TOOLS:
            return self._run_connection_tool(tool_name, kwargs)

        # Meshy 网络工具：app 侧后台线程执行，绝不进 Houdini/bridge
        if is_meshy_net:
            cache = getattr(self, "_meshy_turn_cache", None)
            if tool_name in MESHY_VISION_TOOLS:
                # 生图工具（画廊已移除）：并行生成后结果图回传给 agent，由 agent 自看自选
                res = self._run_meshy_image_gen(kwargs, tool_name=tool_name)
            else:
                cnt = int(kwargs.get("count", 1) or 1)
                if cnt > 1 and tool_name in MESHY_BATCH_TOOLS:
                    res = self._run_meshy_batch(tool_name, kwargs, cnt)
                else:
                    res = self._run_meshy_network(tool_name, kwargs)
            # 只缓存成功结果：取消/失败不缓存，便于用户重试；交互工具不缓存。
            if cache is not None and meshy_sig and isinstance(res, dict) and res.get("success"):
                cache[meshy_sig] = res
            # 生成成功后增量同步资产库（新结果已在 Meshy 云端）
            if isinstance(res, dict) and res.get("success") and tool_name != "meshy_balance":
                try:
                    self._library_auto_sync()
                except Exception:
                    pass
            return res
        bridge = getattr(self._session, "bridge", None)
        if bridge is not None:
            # 多个会话同时运行：同一个 Houdini 的请求在 App 侧排队（检查 + 执行整体拿住通道），
            # 另一个会话的请求做完再发，不会撞出 busy。
            try:
                with _lanes.hold(bridge.host, bridge.port, should_stop=self.app_stop_requested):
                    res = self._bridge_dispatch(tool_name, kwargs)
            except _lanes.LaneStopped:
                return {"success": False, "error": "stopped"}
            except _lanes.LaneWaitTimeout as e:
                return {"success": False, "busy": True, "error": str(e)}
            return self._note_hip_conflict(tool_name, res)
        return {"success": False, "error": _BRIDGE_LOST_MSG}

    def _bridge_dispatch(self, tool_name, kwargs):
        # 断连自愈 + 多实例/场景写锁：自动重连保留，但如果目标 PID 或 .hip 文件已变，
        # 拦截写操作以防把 A.hip 的修改误发到 B.hip。
        ok, guard_err = self._check_bridge_write_target(tool_name)
        if not ok:
            return guard_err
        try:
            res = self._session.mcp.execute_tool(tool_name, kwargs)
            # 场景台账：成功的写操作记入本 hip 的账本（压缩/重启后的状态锚点）
            if isinstance(res, dict) and res.get("success"):
                try:
                    from ..core import task_ledger
                    hip = ""
                    for inst in (self._houdini_instances or []):
                        if inst.get("active") and inst.get("hip_path"):
                            hip = inst["hip_path"]
                            break
                    if hip:
                        task_ledger.record_from_result(hip, tool_name, res)
                except Exception:
                    pass
            # save_hip 会在同一 Houdini 进程内改变 .hip 路径，成功后刷新目标锁
            if tool_name == "save_hip" and isinstance(res, dict) and res.get("success"):
                updated = self._probe_current_bridge_target()
                if updated:
                    self._turn_bridge_target = updated
                    self._retarget_turn_hip(updated)
            return res
        except BridgeBusyError as e:
            # 主线程忙（模态框/长 cook）被 server 互斥拒绝：连接是好的，
            # 不能按断连处理（ping/自愈都是浪费且误导模型）。
            return {"success": False, "error": str(e), "busy": True}
        except Exception as e:
            return self._after_bridge_error(e)

    def _retarget_turn_hip(self, target):
        """本轮中途打开 / 另存了场景：这条回复之后提到的节点属于新的 .hip。"""
        hip = str((target or {}).get("hip_path") or "").strip()
        if not hip:
            return
        if self._session is not None:
            self._session.active_hip = hip
        try:
            if self._ai_row is not None and self._ai_row < len(self._model._items):
                self._model._items[self._ai_row].setdefault("payload", {})["hip"] = hip
        except Exception:
            pass

    @staticmethod
    def _hip_conflict_note(hip, titles):
        return ("[多会话提醒] 另有会话（%s）正在同时修改同一个 Houdini 场景 %s。动手前先重新读取要改的节点，"
                "不要假设场景还是你上次看到的样子；避免与对方改同一批节点，必要时先问用户怎么分工。"
                % ("、".join("「%s」" % t for t in titles), hip))

    def _note_hip_conflict(self, tool_name, res):
        """改场景的工具成功后，若别的会话也正在改同一个 .hip，在结果里提醒模型（每轮每个对方提醒一次）。"""
        if not (isinstance(res, dict) and res.get("success")):
            return res
        try:
            from ..core.app_tools import checkpoints as _cp
            if tool_name not in _cp.MUTATING_TOOLS:
                return res
        except Exception:
            return res
        hip = str(getattr(self._session, "active_hip", "") or "")
        others = self._other_runs_on_hip(hip)
        guard = self._turn_guard if isinstance(getattr(self, "_turn_guard", None), dict) else {}
        seen = guard.setdefault("hip_conflict_seen", set())
        fresh = [t for t in others if t not in seen]
        if not fresh:
            return res
        seen.update(fresh)
        res = dict(res)
        res["result"] = (str(res.get("result") or "") + "\n\n" + self._hip_conflict_note(hip, others)).strip()
        return res

    # ---- node-operation rows + Keep/Undo ----

    @Slot(str)
    def _ui_image(self, data_uri):
        self._blocks.append({"kind": "image", "src": self._externalize_image(data_uri)})
        self._flush()

    @Slot(str)
    def _ui_status(self, phase):
        if phase != self._status_phase:
            self._status_phase = phase
            self.statusChanged.emit()

    # ---- todo card ----

    # ---- Meshy generation card ----

    # ---- Meshy concept-gallery card ----

    # ---- Meshy 云资产库（侧滑抽屉） ----

    # ---- Meshy 账号（API Key 即登录凭证；公开 API 无 OAuth 登录） ----

    # ---- python / system shell block ----
    @Slot(str)
    def _ui_shell(self, js):
        try:
            d = json.loads(js)
        except Exception:
            return
        self._ensure_exec()
        self._exec_block.setdefault("shells", []).append({
            "shellKind": d.get("kind"),
            "code": d.get("code", ""),
            "output": d.get("output", ""),
            "error": d.get("error", ""),
            "success": d.get("success", True),
        })
        self._exec_block["label"] = "Completed · %d tools" % len(self._exec_block.get("tools", []))
        self._flush()

    # ---- 模型正在写工具调用（on_tool_args_delta） ----
    _PARTIAL_STR = re.compile(r'"(\w+)"\s*:\s*"((?:[^"\\]|\\.)*)')

    @classmethod
    def _partial_args(cls, acc):
        """流式中的参数 JSON（多半不完整）→ 尽量取出已写出的字符串字段。"""
        try:
            d = json.loads(acc)
            return d if isinstance(d, dict) else {}
        except ValueError:
            pass
        out = {}
        for k, v in cls._PARTIAL_STR.findall(acc or ""):
            try:
                out[k] = json.loads('"%s"' % v)
            except ValueError:
                out[k] = v
        return out

    @Slot(str, str)
    def _ui_preview(self, name, acc):
        """对齐 Claude：模型一开始写某个工具调用，过程组里就出现这个工具的运行行（名字 + 参数摘要），
        之后执行沿用同一行。不再把参数 JSON 当代码块实时铺在正文里。"""
        st = self._streaming
        if st is None or st["row"]["name"] != name or len(acc) < st["len"]:
            self._close_think()
            self._ensure_exec()
            row = {"state": "run", "name": name, "arg": "", "time": "", "detail": ""}
            self._exec_block["tools"].append(row)
            self._streamed_rows.append(row)
            st = self._streaming = {"row": row, "len": 0}
            n_tools = sum(1 for r in self._exec_block["tools"] if r.get("state") != "think")
            self._exec_block["label"] = "正在运行 %d 个工具…" % n_tools
        st["len"] = len(acc)
        st["row"]["arg"] = self._arg_preview(self._partial_args(acc))
        self._sigStatus.emit("tool:" + name)
        self._flush()

    def _drop_unclaimed_rows(self):
        """写了参数却没有执行的调用（被截断丢弃 / 停在参数里）：从过程组里拿掉。"""
        for row in self._streamed_rows:
            for b in self._blocks:
                if b.get("kind") == "exec" and row in (b.get("tools") or []):
                    b["tools"].remove(row)
        self._streamed_rows = []
        self._streaming = None

    @staticmethod
    def _json_string(s):
        try:
            return json.loads('"%s"' % s)
        except Exception:
            return s.replace('\\"', '"').replace("\\n", "\n")

    # ---- batch undo / keep ----

    # ---- bare node-name resolution ----
    def _collect_node_names(self, a, r):
        import re as _re
        try:
            text = json.dumps([a, r], default=str)
        except Exception:
            text = str(a) + str(r)
        for p in _re.findall(r"/(?:obj|out|mat|stage|ch|shop|tasks)/[\w/]+", text):
            nm = p.rsplit("/", 1)[-1]
            if nm and nm not in self._node_name_map:
                self._node_name_map[nm] = p
                self._node_names_dirty = True   # 合成正则需重建

    # ---- token display ----
    def _context_limit(self):
        return self._active_model_context()

    def _active_tools_for_context(self):
        if not self._session:
            return []
        try:
            if self._mode == "Ask":
                return self._ask_tools()
            if self._mode == "Plan":
                return self._execution_tools() if self._plan_phase == "executing" else self._planning_tools()
            return list(getattr(self._session, "tools", []) or [])
        except Exception:
            return list(getattr(self._session, "tools", []) or [])

    def _estimate_ctx(self):
        if not self._session:
            return 0
        actual = self._anchored_ctx()
        if actual is not None:
            return actual
        return int(self._heuristic_ctx() * self._ctx_ratio)

    def _calibrate_ctx(self):
        """刚拿到真实用量时，用"真实/估算"比例校准估算（没有锚点的新会话、压缩后都靠它）。"""
        a = self._ctx_anchor
        if not a or a.get("calibrated") or not self._session:
            return
        a["calibrated"] = True
        if len(getattr(self._session, "history", []) or []) != a.get("hist_len"):
            return
        h = self._heuristic_ctx()
        if h > 0:
            self._ctx_ratio = a["ratio"] = round(min(2.0, max(0.2, float(a["tokens"]) / h)), 3)

    def _heuristic_ctx(self):
        """按字符估算整份请求（系统提示 + 工具 + 历史 + 检索上下文 + 待发图片）的 token 数。"""
        try:
            sess = self._session
            ctx = getattr(sess, "_sys_ctx", None)
            msgs = sess.build_messages(ctx if ctx is not None else sess.context_block(self._memory_enabled))
        except Exception:
            msgs = copy.deepcopy(getattr(self._session, "history", []) or [])
        if self._pending_images:
            msgs.append({"role": "user", "content": [
                {"type": "text", "text": ""},
                *({"type": "image_url", "image_url": {"url": "data:%s;base64,<pending>" % mt}}
                  for _b64, mt in self._pending_images),
            ]})
        tools = self._active_tools_for_context()
        try:
            est = self._session.client._estimate_messages_tokens(msgs, tools)
        except Exception:
            est = 0
            for m in msgs:
                est += len(json.dumps(m, ensure_ascii=False, default=str)) // 3 + 4
            for t in tools:
                est += len(json.dumps(t, ensure_ascii=False, default=str)) // 4 + 30
        return max(0, int(est))

    def _estimate_breakdown(self):
        """上下文构成估算（对齐 Claude Code 的 /context）：
        消息 / 系统提示词 / 系统工具 / MCP 工具 / Skills / 记忆文件 / 自动压缩缓冲 / 可用空间。
        无后端会话时返回 None（UI 侧隐藏分区条）。"""
        sess = self._session
        if not sess:
            return None
        limit = self._context_limit()
        sys_prompt = str(getattr(sess, "system_prompt", "") or "")

        def est_chars(t):
            return len(json.dumps(t, ensure_ascii=False, default=str)) if t else 0

        def chars_to_tok(c):
            return int(c // 3) + 4

        # 消息走 _estimate_messages_tokens（与头部锚点同一口径）：
        # 图片按固定额度计（765/张），文本按 tokenizer 启发式——不能用
        # len(json.dumps)/3 暴算，附图的 base64 data URI 会以千倍权重炸掉
        # 整个 breakdown（"消息 1154.9k / 100%"、"可用空间 0" 就是这么来的）。
        try:
            est_fn = getattr(sess.client, "_estimate_messages_tokens", None)
        except Exception:
            est_fn = None
        msgs_tok = 0
        try:
            msgs = sess.build_messages(False) or []
        except Exception:
            msgs = []
        # build_messages 含系统提示时剔除，避免与 system_prompt 双计
        if msgs and msgs[0].get("role") == "system":
            msgs = msgs[1:]
        if est_fn:
            msgs_tok = int(est_fn(msgs, None))
        else:
            for m in msgs:
                msgs_tok += chars_to_tok(est_chars(m))

        # 记忆文件（Claude Code /context 的 "Memory files"）：系统提示里固定的说明文件 + 记忆索引。
        # 召回的记忆正文随用户消息存在历史里，计入「消息」。
        mem_chars = 0
        n_mem = 0
        try:
            ctx = getattr(sess, "_sys_ctx", None)
            mem_chars += len((ctx if ctx is not None else sess.context_block(self._memory_enabled)) or "")
            hip = getattr(sess, "active_hip", "")
            from houdini_agent.core import instructions as _ins
            n_mem += len(_ins.loaded_files(hip))
            if self._memory_enabled:
                from houdini_agent.core import memory_files as _mf
                n_mem += sum(1 for _scope, d in _mf.scopes(hip) if (d / _mf.INDEX_NAME).is_file())
        except Exception:
            pass

        # 工具：本次请求实际发送的定义，按 tool_bucket 分成 系统 / MCP / 插件 三类。
        # 延迟工具（插件、外部 MCP、Meshy…）未经 tool_search 加载前不在列表里，只占 tool_search 索引的一行。
        tools = self._active_tools_for_context()
        buckets = {"system": [], "mcp": [], "plugin": []}
        for t in tools:
            buckets[tool_bucket(str((t.get("function") or t).get("name", "")))].append(t)
        sys_tools, mcp_tools, plugin_tools = buckets["system"], buckets["mcp"], buckets["plugin"]
        systools_tok = chars_to_tok(sum(est_chars(t) for t in sys_tools)) if sys_tools else 0
        mcp_tok = chars_to_tok(sum(est_chars(t) for t in mcp_tools)) if mcp_tools else 0
        plugin_tok = chars_to_tok(sum(est_chars(t) for t in plugin_tools)) if plugin_tools else 0

        # Skills：系统提示词里的 Skill 路由与清单（Claude Code /context 的 "Skills"），从系统提示词里扣出来单列
        skills_chars, n_skills = 0, 0
        try:
            from houdini_agent.core import system_prompt as _sp
            for part in (_sp._routes_text(), _sp._other_skills_text()):
                if part and part in sys_prompt:
                    skills_chars += len(part)
            from houdini_agent.skills import _load_all, _registry
            _load_all()
            n_skills = len(_registry)
        except Exception:
            pass
        skills_tok = skills_chars // 3
        sys_tok = max(0, len(sys_prompt) - skills_chars) // 3

        mem_tok = chars_to_tok(mem_chars)
        raw_used = msgs_tok + sys_tok + systools_tok + mcp_tok + plugin_tok + skills_tok + mem_tok

        # ★ 锚点校准：本地启发式（chars/3.8）对中文/JSON 密集内容系统性低估
        # （实测差 ~2 倍）。有上一轮 API 真实计量时，按比例缩放分项——比例从
        # 分项来（保持构成形状），总量贴近真实计量。分项和=used 的恒等式仍成立。
        anchored = self._estimate_ctx()
        if anchored and anchored > 0 and raw_used > 0:
            ratio = float(anchored) / float(raw_used)
            if 0.5 <= ratio <= 4.0:   # 异常比率（压缩刚发生/换模型）不缩放，保守显示估算
                scale = int(round(ratio * 1000)) / 1000.0
                msgs_tok = int(msgs_tok * scale)
                sys_tok = int(sys_tok * scale)
                systools_tok = int(systools_tok * scale)
                mcp_tok = int(mcp_tok * scale)
                plugin_tok = int(plugin_tok * scale)
                skills_tok = int(skills_tok * scale)
                mem_tok = int(mem_tok * scale)

        used = msgs_tok + sys_tok + systools_tok + mcp_tok + plugin_tok + skills_tok + mem_tok
        # 自动压缩缓冲：Claude 保留约 3% 窗口；剩余全部记为可用空间
        buffer_tok = int(limit * 0.03)
        free = max(0, limit - used - buffer_tok)
        return {
            "messages": msgs_tok,
            "system_prompt": sys_tok,
            "system_tools": systools_tok,
            "mcp_tools": mcp_tok,
            "plugin_tools": plugin_tok,
            "skills": skills_tok,
            "memory_files": mem_tok,
            "autocompact_buffer": buffer_tok,
            "free": free,
            "limit": limit,
            # 自动压缩真实触发点（后端 _compaction_threshold，85% 上限）——
            # UI footer 用它算"还剩多少触发压缩"，而不是 limit-buffer（那会
            # 把 850k 的阈值误显示成 902.5k）。
            "compaction_at": self._compaction_threshold_for(limit),
            "n_system_tools": len(sys_tools),
            "n_mcp_tools": len(mcp_tools),
            "n_plugin_tools": len(plugin_tools),
            "n_plugin_available": sum(1 for n in (getattr(self._session, "deferred_tools", None) or {})
                                      if tool_bucket(n) == "plugin"),
            "n_skills": n_skills,
            "n_memory": n_mem,
        }

    def _compaction_threshold_for(self, limit):
        """与后端 ai_client_context._compaction_threshold 同一公式（避免 UI/后端两个数）。"""
        limit = max(1, int(limit or 128000))
        ratio_cap = int(limit * 0.85)
        if limit >= 32000:
            return min(ratio_cap, max(int(limit * 0.5), limit - 16000))
        return ratio_cap

    def _anchored_ctx(self):
        """有真实用量锚点时：锚点 + 之后新增消息/待发图片的估算；history 被裁剪或清空则返回 None。"""
        a = self._ctx_anchor
        if not a:
            return None
        hist = getattr(self._session, "history", None) or []
        n = int(a.get("hist_len") or 0)
        if n <= 0 or len(hist) < n:
            return None
        extra = list(hist[n:])
        if self._pending_images:
            extra.append({"role": "user", "content": [
                {"type": "text", "text": ""},
                *({"type": "image_url", "image_url": {"url": "data:%s;base64,<pending>" % mt}}
                  for _b64, mt in self._pending_images),
            ]})
        add = 0
        if extra:
            try:
                add = self._session.client._estimate_messages_tokens(extra, None)
            except Exception:
                add = sum(len(json.dumps(m, ensure_ascii=False, default=str)) // 3 + 4 for m in extra)
        return max(0, int(a["tokens"]) + int(add))

    @staticmethod
    def _fmt_k(n):
        """1234 → 1.2k，1000000 → 1M，785207800 → 785.2M（与页面 ContextUsage.fmtK 一致）。"""
        if n >= 1e6:
            return ("%.2f" % (n / 1e6) if n < 1e7 else "%.1f" % (n / 1e6)).rstrip("0").rstrip(".") + "M"
        if n >= 1000:
            return ("%.1f" % (n / 1000.0)).rstrip("0").rstrip(".") + "k"
        return str(int(n))

    def _refresh_tokens(self):
        if self._cur_rt() is not self._fg_rt:
            return          # 底部用量条只显示前台会话；后台会话切回来时再算
        limit = self._context_limit()
        s = self._token_stats
        self._ctx_text = "%s / %s" % (self._fmt_k(self._estimate_ctx()), self._fmt_k(limit))
        self._token_text = "%s tokens" % self._fmt_k(s["total"] or (s["input"] + s["output"]))
        self.tokensChanged.emit()

    @staticmethod
    def _short_val(v, n=28):
        s = str(v)
        return s if len(s) <= n else s[:n - 1] + "…"

    def _dec_pending(self):
        if self._pending_ops > 0:
            self._pending_ops -= 1
            self.pendingOpsChanged.emit()

    # ---- Plan mode ----

    # ---- confirm mode + ask_question (blocking UI cards) ----

    # ---- <think> splitter ----

    def _confirm_preview(self, tool_name, kwargs):
        """确认卡片的副标题：尽量给出"生成数量 + 预计 credits 花费"，
        让用户在点同意前清楚知道这次会生成几个、烧多少（尤其 count>1 的批量）。"""
        base = self._arg_preview(kwargs)
        a = kwargs if isinstance(kwargs, dict) else {}
        extra = ""
        if tool_name == "meshy_rig":
            extra = "约 5 credits"
        elif tool_name == "meshy_animate":
            acts = a.get("actions") or []
            n = len(acts) if isinstance(acts, (list, tuple)) else 1
            n = max(1, min(n, 10))
            extra = "%d 个动作 · 约 %d credits" % (n, n * 3)
        elif tool_name in ("meshy_image_to_3d",
                           "meshy_retexture", "meshy_remesh"):
            # 这些是可 count>1 批量的计费工具：把数量显式标出来，避免用户以为只生成 1 个。
            try:
                cnt = max(1, min(int(a.get("count", 1) or 1), 4))
            except (TypeError, ValueError):
                cnt = 1
            extra = ("将生成 %d 个，均消耗 credits" % cnt) if cnt > 1 else "将消耗 credits"
        if extra:
            return (base + " · " + extra) if base else extra
        return base

    @staticmethod
    def _arg_preview(a):
        if not isinstance(a, dict) or not a:
            return ""
        keys = ("node_type", "node_name", "name", "param_name", "value", "path", "file_path", "pattern",
                "parent_path", "node_path", "code", "command", "keyword", "description", "query", "prompt", "url")
        parts = []
        for k in keys:
            if k in a and a[k] not in (None, ""):
                parts.append(str(a[k]).replace("\n", " ")[:42])
            if len(parts) >= 2:
                break
        if not parts:
            for v in a.values():
                parts.append(str(v).replace("\n", " ")[:42]); break
        return " · ".join(parts)

    # ---- main-thread UI mutations ----
    def _flush(self):
        # coalesced: schedule a single render at ~25fps instead of per-callback
        if self._ai_row is None:
            return
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def _do_flush(self):
        if self._bm is None:
            return
        if self._answer_dirty:
            self._recompute_answer()
            self._answer_dirty = False
        self._bm.sync(self._blocks)

    @staticmethod
    def _think_preview(text):
        """Extract a clean single-line preview of a thinking block (Claude Code style)."""
        if not text:
            return ""
        for ln in str(text).splitlines():
            s = ln.strip().lstrip("#*-•> ").replace("**", "").replace("`", "").strip()
            if s:
                return s[:120]
        return ""

    def _close_think(self):
        """Finalize the current ReAct thinking step: settle its duration row
        inside the exec block (thinking renders as a tool row, not a card)."""
        if self._think_block is not None:
            try:
                t0 = self._think_t0 if self._think_t0 is not None else self._t0
                dur = max(0.1, time.monotonic() - t0)
            except Exception:
                dur = 0.0
            self._think_block["time"] = "%.1fs" % dur
            if self._think_text and not self._think_block.get("arg"):
                self._think_block["arg"] = self._think_preview(self._think_text)
            # 展开行时能看到思考全文
            if self._think_text:
                self._think_block["detail"] = self._think_text
            self._think_block = None
            self._think_t0 = None
            self._think_text = ""
            self._flush()

    def _ensure_think(self):
        if self._think_block is None:
            # 思考是 exec 块内的一行（Claude 语义：整轮 think+tools 一个折叠组）。
            # 上一轮的 exec 若已无运行中工具则先闭合——下一轮思考/工具开新块，
            # 保持时间线顺序。
            self._nodeop_group = None
            self._ensure_exec()
            self._think_t0 = time.monotonic()
            self._think_text = ""
            self._think_block = {"state": "think", "name": "思考", "arg": "",
                                 "time": "…", "detail": ""}
            self._exec_block.setdefault("tools", []).append(self._think_block)
            self._flush()

    def _ensure_exec(self):
        """思考 / 工具进当前过程组；它之后若已有正文或卡片，就在下面另起一个过程组（时间顺序）。"""
        if self._prose_text:
            self._seal_answer()
        if self._exec_block is None or not self._blocks or self._blocks[-1] is not self._exec_block:
            self._exec_block = {"kind": "exec", "label": "执行中…", "tools": [], "shells": []}
            self._blocks.append(self._exec_block)

    def _recompute_answer(self):
        """Re-parse the accumulated answer into prose/code segments (no flush).

        Incremental: markdown segments split on ``` fences. Appending text can
        only ever change the LAST 1-2 parts of that split (the tail part being
        appended to, plus the code part if the last fence just closed) — all
        earlier parts are byte-identical to the previous tick. So we split
        (cheap), reuse the cached parsed segments for every unchanged part,
        and only rebuild the tail.
        """
        text = self._prose_text
        if not text.strip():
            return
        parts = text.split("```")
        # parts[0] = leading prose, then alternating (code-with-lang-tag / prose).
        # 除最后 2 个 part 外全部稳定：最后一个 part 是正在追加的尾巴；倒数第二个
        # 是"可能刚闭合的 code 段"（其语言标签行只在下一个 fence 到来后才确定）。
        stable_n = max(0, len(parts) - 2)
        cache = getattr(self, "_answer_parse_cache", None)
        if cache is None:
            cache = self._answer_parse_cache = {"parts": [], "segs": []}
        segs = []
        reuse_n = min(stable_n, len(cache["parts"]))
        # 前缀必须与缓存逐字节一致才复用（fence 数可能回退？不会——追加-only）。
        for i in range(reuse_n):
            if cache["parts"][i] != parts[i]:
                reuse_n = i
                break
        segs.extend(cache["segs"][:reuse_n])
        cls = type(self)
        for i in range(reuse_n, len(parts)):
            part = parts[i]
            if i % 2 == 0:
                if part.strip():
                    segs.append({"kind": "prose", "md": part.strip("\n")})
            else:
                lines = part.split("\n")
                first = lines[0].strip()
                if cls._is_lang_tag(first):
                    code = "\n".join(lines[1:]).strip("\n")
                    segs.append({"kind": "code", "lang": first, "code": code})
                else:
                    segs.append({"kind": "prose", "md": part.strip("\n")})
        cache["parts"] = parts
        cache["segs"] = list(segs)

        old = self._answer_blocks
        merged = []
        for i, seg in enumerate(segs):
            if i < len(old) and old[i].get("kind") == seg.get("kind"):
                cur = old[i]
                if cur != seg:
                    cur.clear()
                    cur.update(seg)
                merged.append(cur)
            else:
                merged.append(seg)
        # 原位更新：这段正文始终紧跟在它的锚点块之后，不再挪到最后
        prev = set(id(b) for b in old)
        self._blocks = [b for b in self._blocks if id(b) not in prev]
        at = 0
        if self._seg_anchor is not None:
            at = next((i + 1 for i, b in enumerate(self._blocks) if b is self._seg_anchor), len(self._blocks))
        self._blocks[at:at] = merged
        self._answer_blocks = merged

    @Slot(str)
    def _ui_think(self, t):
        self._ensure_think()
        self._think_text += t
        # 流式期间摘要（标题行）和全文都跟着更新，界面逐字显示思考；_flush 已合并到 ~25fps。
        self._think_block["arg"] = self._think_preview(self._think_text)
        self._think_block["detail"] = self._think_text
        self._flush()

    @Slot(str)
    def _ui_content(self, t):
        self._close_think()
        self._nodeop_group = None
        if not self._prose_text:
            # 新的一段正文：钉在此刻最后一个块之后，之后加进来的工具 / 卡片都排在它下面
            self._seg_anchor = self._blocks[-1] if self._blocks else None
        else:
            tail = self._answer_blocks[-1] if self._answer_blocks else self._seg_anchor
            if self._blocks and self._blocks[-1] is not tail:
                # 这段正文之后已经出现了工具 / 卡片：这段定稿，接下来的文字另起一段（时间顺序，不跳变）
                self._seal_answer()
                self._seg_anchor = self._blocks[-1]
        self._prose_text += t
        self._answer_dirty = True
        self._flush()

    def _seal_answer(self):
        """把当前正文段在原位定稿，之后的文字从新的一段开始。"""
        if self._answer_dirty:
            self._recompute_answer()
            self._answer_dirty = False
        if self._prose_text.strip():
            self._log_chat("ASSISTANT", self._prose_text)
        self._prose_text = ""
        self._answer_blocks = []
        self._answer_parse_cache = None

    @Slot(str, str)
    def _ui_tool_call(self, name, arg):
        self._streaming = None
        # 参数流式阶段已经建好的行：认领它（同名、按顺序），不重复加行
        row = next((r for r in self._streamed_rows if r["name"] == name), None)
        if row is not None:
            self._streamed_rows.remove(row)
            row["arg"] = arg
            row["t0"] = time.time()         # 开始执行的时刻：前端按它算已运行时长，收起再展开也不会从零算
            self._flush()
            return
        self._close_think()
        self._ensure_exec()
        self._exec_block["tools"].append({"state": "run", "name": name, "arg": arg, "time": "", "detail": "",
                                          "t0": time.time()})
        # label 只统计真实工具行（state=="think" 的是思考行，不算工具）
        n_tools = sum(1 for r in self._exec_block["tools"] if r.get("state") != "think")
        self._exec_block["label"] = "正在运行 %d 个工具…" % n_tools
        self._flush()

    @Slot(str, str)
    def _ui_tool_progress(self, name, text):
        """运行中的工具报一句进度（如 UE 启动到哪一步了），显示在它那一行上。"""
        for b in self._blocks:
            if b.get("kind") != "exec":
                continue
            row = next((r for r in b.get("tools") or [] if r.get("name") == name and r.get("state") == "run"), None)
            if row is not None:
                row["progress"] = text
                self._flush()
                return

    def _ui_tool_result(self, name, ok, detail, diff=None):
        # 本轮各个过程组里找最早一个同名、还在运行的行（工具按调用顺序回结果）
        for b in self._blocks:
            if b.get("kind") != "exec":
                continue
            row = next((r for r in b.get("tools") or [] if r.get("name") == name and r.get("state") == "run"), None)
            if row is not None:
                row["state"] = "ok" if ok else "warn"
                row["detail"] = detail
                if diff and diff.get("text"):
                    row["diff"] = {"path": str(diff.get("path") or ""), "text": str(diff["text"])}
                row.pop("progress", None)
                if not any(r.get("state") == "run" for r in b["tools"]):
                    n = sum(1 for r in b["tools"] if r.get("state") != "think")
                    b["label"] = "已运行 %d 个工具" % n
                break
        self._flush()

    def _mark_stopped(self):
        """停止后收尾：本轮还在"运行中"的东西一律标成已停止。"""
        for b in self._blocks:
            kind = b.get("kind")
            if kind == "exec":
                for row in b.get("tools") or []:
                    if row.get("state") == "run":
                        row["state"] = "stopped"
                        row["detail"] = row.get("detail") or "已停止（执行中被中断，可能已部分生效）"
                if any(r.get("state") == "stopped" for r in b.get("tools") or []):
                    n = sum(1 for r in b["tools"] if r.get("state") != "think")
                    b["label"] = "已运行 %d 个工具" % n
            elif kind in ("confirm", "askq") and b.get("state", "pending") == "pending":
                b["state"] = "stopped"
            elif kind == "meshy" and not b.get("done"):
                b.update(done=True, ok=False, stopped=True, summary="已停止")
        self._exec_block = None

    @Slot(str)
    def _ui_done(self, err, stopped=False):
        self._set_running(False)
        self._stopping = False
        self.stoppingChanged.emit()
        # 回写本轮统计到 AI 消息行（hover 信息条显示：耗时/工具数/token）
        try:
            if self._ai_row is not None and self._ai_row < len(self._model._items):
                pay = self._model._items[self._ai_row].setdefault("payload", {})
                pay["done_ts"] = time.time()
                pay["duration_s"] = round(max(0.0, time.monotonic() - getattr(self, "_t0", 0.0)), 1)
                pay["tool_calls"] = sum(len(b.get("tools") or []) for b in self._blocks
                                        if b.get("kind") == "exec")
                s = self._token_stats
                pay["turn_tokens"] = (s.get("input", 0) + s.get("output", 0)
                                      - int(getattr(self, "_tokens_at_turn_start",
                                                    s.get("input", 0) + s.get("output", 0))))
        except Exception:
            pass
        self._status_phase = ""
        self.statusChanged.emit()
        self._drop_unclaimed_rows()
        self._close_think()
        # re-render the final answer as markdown + highlighted code blocks
        # 正文最终解析（节点链接以最新场景为准），在原位定稿；停止 / 出错提示条再接在它后面
        self._recompute_answer()
        self._answer_dirty = False
        self._calibrate_ctx()
        self._refresh_tokens()
        if stopped:
            # 停止不是错误：回复末尾一条淡色标记（Claude："You stopped Claude's response"）；
            # 运行中的工具行 / 待确认卡 / 进行中的 Meshy 卡都标成"已停止"。排队消息留在队列里，不自动发送
            self._mark_stopped()
            self._blocks.append({"kind": "prose", "notice": "stopped", "md": "你停止了回复"})
        elif err:
            self._log_chat("ERROR", err)
            self._plan_revision_mode = False
            if self._pending_plan_confirm:
                self._pending_plan_confirm = False
                self.planConfirmFailed.emit(str(err))
            hint = self._sub_error_hint(err)
            self._blocks.append({"kind": "prose", "notice": "error", "md": str(err), "hint": hint or ""})
        elif self._plan_revision_mode:
            self._plan_revision_mode = False
            self.toast.emit("未收到修订后的计划，请换一种修改要求再试")
        self._do_flush()   # immediate final render
        if self._prose_text.strip():
            self._log_chat("ASSISTANT", self._prose_text)
        # persist the finished turn
        self._snapshot_active()
        self._save_all()
        if self._pending_plan_confirm:
            self._pending_plan_confirm = False
            if not err and self._plan_phase == "awaiting":
                self._later(0, self._begin_plan_execution)
        rt = self._cur_rt()
        foreground = rt is self._fg_rt
        # 本轮结束后，若有已完成的后台 Meshy 任务结果在排队，投递给 agent 继续（投给前台会话）
        if foreground and self._meshy_bg_feedback:
            QTimer.singleShot(0, self._flush_bg_feedback)
        # 长任务 / 后台会话完成：桌面托盘通知 + 侧栏标记
        sess = self._rt_session()
        title = (sess or {}).get("title") or "Houdini Agent"
        try:
            elapsed = time.monotonic() - getattr(self, "_t0", time.monotonic())
            if (elapsed >= 8.0 or not foreground) and not err and not stopped:
                self.desktopNotify.emit(title, self.tr("任务已完成（用时 %.1f 秒）") % elapsed)
        except Exception:
            pass
        if not foreground and sess is not None:
            sess["unread"] = True
            self.toast.emit(self.tr("「%s」已完成") % title if not err and not stopped
                            else self.tr("「%s」已结束") % title)
            self.sessionsChanged.emit()
        if not stopped and hasattr(self, "_drain_next_queued"):
            self._drain_next_queued()
        # 正常结束、没有接着要发的消息：后台预测用户下一句
        if foreground and not stopped and not err and not self._running:
            self._suggest_after_turn()
        if not foreground:
            QTimer.singleShot(0, lambda rt=rt: self._maybe_retire(rt))

    # ---- markdown + code rendering of the final answer ----

    # ---- fallback reply (backend not ready) ----
    def _simulate(self, text):
        """无后端时的兜底回复。正常运行不该走到这里——外部 exe 启动即异步构建聊天后端
        （不依赖 Houdini/Bridge），仅在后端仍在初始化/初始化失败或 UI 预览时出现。"""
        def step_done():
            self._blocks.append({"kind": "prose",
                                 "md": "AI 后端尚未就绪，本条消息未处理。请稍等几秒后重试；"
                                         "若重启应用后仍然如此，请反馈日志文件："
                                         + display("launcher.log")})
            self._do_flush(); self._set_running(False)

        QTimer.singleShot(200, step_done)

_srt.bind_attrs(Controller)
