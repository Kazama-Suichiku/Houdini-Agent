# -*- coding: utf-8 -*-
"""UI Controller: state + slots + signals exposed to the web front end through
web_bridge.WebBridge (mixins under houdini_agent/ui/mixins/)."""

import collections
import copy
import json
import sys
import threading
import time
from pathlib import Path
from houdini_agent.utils.app_dirs import data_root

from PySide6.QtCore import Property, QObject, QSettings, QTimer, Signal, Slot

from houdini_agent.utils import model_catalog as catalog
from .controller_shared import MODEL_MAP, PROVIDER_LABELS, UI_EN
from . import session_runtime as _srt
from .mixins import (
    ControllerAppToolsMixin,
    ControllerAttachmentsMixin,
    ControllerBridgeMixin,
    ControllerCommunityForumMixin,
    ControllerCommunityMixin,
    ControllerContextMixin,
    ControllerDevMixin,
    ControllerFileToolsMixin,
    ControllerImageMixin,
    ControllerManagementMixin,
    ControllerMarkdownMixin,
    ControllerMeshyMixin,
    ControllerPlanMixin,
    ControllerRunMixin,
    ControllerScenePanelMixin,
    ControllerSessionsMixin,
    ControllerSettingsMixin,
    ControllerSlashMixin,
    ControllerSubscriptionMixin,
    ControllerSuggestMixin,
    ControllerTranscriptMixin,
    ControllerUiActionsMixin,
    ControllerUpdaterMixin,
    ControllerVideoMixin,
    ControllerWorkbenchMixin,
)


class Controller(
    ControllerAppToolsMixin,
    ControllerAttachmentsMixin,
    ControllerBridgeMixin,
    ControllerCommunityForumMixin,
    ControllerCommunityMixin,
    ControllerContextMixin,
    ControllerDevMixin,
    ControllerFileToolsMixin,
    ControllerImageMixin,
    ControllerManagementMixin,
    ControllerMarkdownMixin,
    ControllerMeshyMixin,
    ControllerPlanMixin,
    ControllerRunMixin,
    ControllerScenePanelMixin,
    ControllerSessionsMixin,
    ControllerSettingsMixin,
    ControllerSlashMixin,
    ControllerSubscriptionMixin,
    ControllerSuggestMixin,
    ControllerTranscriptMixin,
    ControllerUiActionsMixin,
    ControllerUpdaterMixin,
    ControllerVideoMixin,
    ControllerWorkbenchMixin,
    QObject,
):
    providerChanged = Signal()
    modelChanged = Signal()
    modeChanged = Signal()         # Agent / Ask / Plan（每个会话自己的）
    effortChanged = Signal()       # 推理强度可选项 / 当前值变化（换供应商、换模型、手动选择）
    promptSuggestionChanged = Signal()          # 输入框占位符里的"预测下一句"
    promptSuggestionEnabledChanged = Signal()
    _sigSuggest = Signal(str, int)              # (预测文本, 生成代号) → 主线程
    _sigTitle = Signal(str, str, str)           # (会话 id, 占位标题, 生成的标题) → 主线程
    sceneChanged = Signal()
    runningChanged = Signal()
    stoppingChanged = Signal()   # 已请求停止、等待生效的过渡态
    sessionsChanged = Signal()
    confirmModeChanged = Signal()
    memoryChanged = Signal()
    compactAtChanged = Signal()           # 自动压缩时机（百分比，0 = 自动）
    imagesChanged = Signal()
    fontScaleChanged = Signal()
    langChanged = Signal()
    askDeleteSessionChanged = Signal()
    customProvidersChanged = Signal()
    customProviderProbed = Signal(str)   # 自定义供应商「测试连接」结果 json {token, ok, models, error}
    appearanceChanged = Signal()
    _sigInfo = Signal(str, str)           # title, body -> info dialog
    _sigSub = Signal(str, str)            # worker -> main: ChatGPT 订阅状态事件 (kind, json)
    _sigModels = Signal(str)              # worker -> main: 模型目录刷新结果 (json -> _on_models_refreshed)
    _sigProbe = Signal(str)               # worker -> main: 测试连接结果，转发成 customProviderProbed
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
    requestOpenHoudini = Signal()         # 请求外部协调器弹 Houdini 版本选择并启动（或重连）
    requestLaunchAnotherHoudini = Signal()  # 多开：请求外部协调器再启动另一个 Houdini
    houdiniEnabledChanged = Signal(bool)  # 「插件」页开关 Houdini：协调器开始 / 停止探测 Houdini
    houdiniInstancesChanged = Signal()    # 在线 Houdini 实例列表或当前活跃实例变化
    appsChanged = Signal()                # 已连接的软件（Houdini + 插件的 UE…）变化
    appStatusChanged = Signal()           # 「插件」页 / 首页：后台查到的软件运行状态变了
    _sigAppRunning = Signal(str)          # worker -> main: 各软件是否在运行 (json)
    pluginsChanged = Signal()             # 「插件」页：安装 / 卸载 / 启停 / 目录刷新后重新读取
    pluginStaged = Signal(str)            # 插件下载到暂存区，等用户审核 (json: PluginStage)
    connectorsChanged = Signal()          # 会话里的连接器开关 / 连接状态变了（输入框 + 菜单）
    pluginServers = Signal(str)           # 插件 MCP 服务器测试连接 / 登录的结果 (json: {rid, pid, servers, error})
    _sigPluginJob = Signal(str, str)      # worker -> main: (kind, json)，见 management_mixin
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
    openModelsSettings = Signal()         # 设置窗口直接打开「模型与供应商」页（还没选供应商时发送）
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
        "_sigStatus", "_sigPreview", "_sigPlanStream", "_sigCompaction", "_sigUsage", "_sigMeshyProgress",
        "_sigCommunityCard", "_sigVideo", "_sigAddBlock", "_sigWorkerExit",
    )
    _sigRouted = Signal()
    _sigMeshyAccount = Signal(str)   # json {connected, balance, error} -> main thread
    _sigDeliverBg = Signal()         # a backgrounded Meshy task finished -> feed agent
    # 画廊已移除：无 _sigShowBgGallery（后台生图完成走 _enqueue_bg_feedback → MeshyCard）
    _sigCommunityUpdate = Signal(str, str)   # (卡片 id, 字段 JSON) -> 主线程更新社区发布卡
    _sigCommunity = Signal(str)       # worker -> main: 社区账号操作结果 JSON
    communityEvent = Signal(str)      # 社区账号操作结果（邮件已发 / 登录 / 改名 / 退出 / 出错）
    communityAccountChanged = Signal()  # 社区登录状态变化
    _sigForum = Signal(str)           # worker -> main: 「社区」面板调用结果 JSON
    communityForumResult = Signal(str)  # 「社区」面板调用结果 {rid, op, ok, data | error, code}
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
        # 默认不选任何供应商：用户在模型菜单 / 设置里选定后才有（见 _load_prefs）
        self._provider = ""
        self._model_name = ""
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
        self._connected_apps = []         # 界面用：[{id, name, label}]，core/hosts.connected_apps 的结果
        self._apps_polling = False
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
        self._launch_cards = {}     # cid -> 启动软件卡片的标题/说明（工作线程写，主线程建卡片时取走）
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
                # 该自定义供应商已被删除/无模型：回到未选择
                self._provider = ""
                self._model_name = ""
            elif self._model_name not in names:
                self._model_name = names[0]

        # tool-exec marshalling

        # 待确认的场景改动：opId -> {sid（做出改动的会话）, op, paths, snapshot}
        self._op_ctx = {}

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
        self._sigWorkerExit.connect(self._on_worker_exit)
        self._sigNodeOp.connect(self._ui_node_op)
        self._sigPlan.connect(self._ui_plan)
        self._sigPlanStep.connect(self._ui_plan_step)
        self._sigConfirm.connect(self._ui_confirm)
        self._sigAskQ.connect(self._ui_askq)
        self._sigResolveCard.connect(self._ui_resolve_card)
        self._sigImage.connect(self._ui_image)
        self._sigVideo.connect(self._ui_video)
        self._sigAddBlock.connect(self._ui_add_block)
        self._sigTodo.connect(self._ui_todo)
        self._sigMeshyProgress.connect(self._ui_meshy_progress)
        self._sigMeshyAccount.connect(self._ui_meshy_account)
        self._sigCommunityCard.connect(self._ui_community_card)
        self._sigCommunityUpdate.connect(self._ui_community_update)
        self._sigCommunity.connect(self._ui_community_event)
        self._sigForum.connect(self._ui_forum_result)
        # 连接器凭据跟着社区账号走：启动时已登录就同步一次，同步完刷新连接器和插件页
        from houdini_agent.community import vault_sync
        vault_sync.on_change(self._vault_changed)
        # Registry 长尾的图标在后台取，进了缓存就让插件页重读
        from houdini_agent.plugins import icon_cache
        icon_cache.on_change(self.pluginsChanged.emit)
        if vault_sync.active():
            vault_sync.run_bg(vault_sync.sync_all, "vault-sync")
        self._sigDeliverBg.connect(self._flush_bg_feedback)
        self._sigShell.connect(self._ui_shell)
        self._sigStatus.connect(self._ui_status)
        self._sigPreview.connect(self._ui_preview)
        self._sigPlanStream.connect(self._ui_plan_stream)
        self._sigInfo.connect(self._info)
        self._sigSub.connect(self._on_sub_event)
        self._sigModels.connect(self._on_models_refreshed)
        self._sigProbe.connect(self._on_provider_probed)
        self._sigAppRunning.connect(self._on_app_running)
        self._sigPluginJob.connect(self._on_plugin_job)
        self._sigOptimizeDone.connect(self._on_optimize_done)
        self._sigCompaction.connect(self._ui_compaction)
        self._sigUsage.connect(self._refresh_tokens)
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
        self._effort_by_model = self._load_effort_prefs()     # "供应商|模型" -> 用户选的推理强度
        self.modelsChanged.connect(self.effortChanged)         # 目录同步后可选强度和上下文可能变了
        self.modelsChanged.connect(self._schedule_ctx_refresh)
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
        self._opt_rt = None             # 发起手动压缩的会话运行时与当时的历史
        self._opt_hist = None
        self._bm = None
        self._reset_run_state()

        # 模型目录在后台自动刷新，新模型不用手动点刷新；不在构造函数里做网络请求，避免阻塞启动
        QTimer.singleShot(4000, self._auto_refresh_models)
        self._models_timer = QTimer(self)
        self._models_timer.setInterval(30 * 60 * 1000)
        self._models_timer.timeout.connect(self._auto_refresh_models)
        self._models_timer.start()
        # 插件软件（UE…）的连接状态：后台定时探测，界面显示连上了哪些软件
        self._apps_timer = QTimer(self)
        self._apps_timer.setInterval(8000)
        self._apps_timer.timeout.connect(self._poll_apps)
        self._apps_timer.start()
        QTimer.singleShot(1500, self._poll_apps)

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

    def _get_mode(self): return self._mode
    mode = Property(str, _get_mode, notify=modeChanged)

    def _get_reasoning_effort(self):
        return self._current_effort()

    def _get_reasoning_effort_label(self):
        v = self._current_effort()
        return ("%s · %s" % (self.tr("思考强度"), self.tr(self._EFFORT_LABELS.get(v, v)))) if v else ""

    reasoningEffort = Property(str, _get_reasoning_effort, notify=effortChanged)
    reasoningEffortLabel = Property(str, _get_reasoning_effort_label, notify=effortChanged)

    def _get_running(self): return self._running
    running = Property(bool, _get_running, notify=runningChanged)

    def _get_suggestion(self): return self._suggest_text
    promptSuggestion = Property(str, _get_suggestion, notify=promptSuggestionChanged)

    def _get_suggest_enabled(self): return self._suggest_enabled
    promptSuggestionEnabled = Property(bool, _get_suggest_enabled, notify=promptSuggestionEnabledChanged)

    def _get_confirm(self): return self._confirm_mode
    confirmMode = Property(bool, _get_confirm, notify=confirmModeChanged)

    def _get_ask_delete(self): return self._ask_delete_session
    askDeleteSession = Property(bool, _get_ask_delete, notify=askDeleteSessionChanged)

    def _get_can_go_back(self): return self._nav_pos > 0
    canGoBack = Property(bool, _get_can_go_back, notify=navHistoryChanged)

    def _get_can_go_forward(self): return 0 <= self._nav_pos < len(self._nav_history) - 1
    canGoForward = Property(bool, _get_can_go_forward, notify=navHistoryChanged)

    def _get_auto_silent_update(self): return self._auto_silent_update
    autoSilentUpdate = Property(bool, _get_auto_silent_update, notify=autoSilentUpdateChanged)

    def _get_app_version(self):
        try:
            from houdini_agent.utils.updater import get_local_version
            return get_local_version()
        except Exception:
            return ""
    appVersion = Property(str, _get_app_version, constant=True)

    def _get_compact_at(self):
        from houdini_agent.utils.ai_client_context import compact_at
        return compact_at()
    compactAt = Property(int, _get_compact_at, notify=compactAtChanged)

    def _get_memory(self): return self._memory_enabled
    memoryEnabled = Property(bool, _get_memory, notify=memoryChanged)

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

    def _get_pending(self): return len(self._session_ops())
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

    def _get_connected_apps(self):
        return list(self._connected_apps)
    connectedApps = Property("QVariantList", _get_connected_apps, notify=appsChanged)

    def _get_houdini_connected_prop(self):
        return bool(self._houdini_instances)
    houdiniConnected = Property(bool, _get_houdini_connected_prop, notify=houdiniInstancesChanged)

    def _get_stopping(self):
        return bool(getattr(self, "_stopping", False))
    stopping = Property(bool, _get_stopping, notify=stoppingChanged)

_srt.bind_attrs(Controller)
