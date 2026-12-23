# -*- coding: utf-8 -*-
"""每个会话自己的运行时：多个会话可以同时跑。

Controller 的「这一轮」状态（AI 客户端 / 历史所在的后端会话、聊天行、流式中的块、
停止标记、排队消息、计划状态、用量记录……）不再是 Controller 上的单份字段，而是挂在
SessionRuntime 上。Controller 上同名的属性（RUN_ATTRS）都是代理：读写「当前运行时」。

当前运行时怎么定：
- worker 线程开跑时把自己的运行时设进 ContextVar；这一轮里新开的线程（并行工具、
  流式读取、子代理、检查点…）都继承创建者的上下文（install_thread_context）。
- worker 发回主线程的信号（RoutedSignal）在 emit 时记下运行时，主线程处理时切回它。
- 其余主线程代码（界面调用、定时器）没有设置时 = 前台运行时（当前显示的会话）。

前台会话的聊天行就是界面绑定的 ChatModel；切到别的会话时，还在跑的运行时带着
自己的行（同一批 BlockModel）转入一个不连界面的 ChatModel 继续写，切回来时整体放回。
"""

import contextvars
import threading
import traceback
from contextlib import contextmanager

_RT = contextvars.ContextVar("hagent_session_runtime", default=None)
# 进入运行时那一刻它所属的会话 id。运行时空闲后可能被改派给别的会话（rt.sid 会变），
# 而这一轮里开出的线程（后台任务、子代理…）要记住的是当时的会话。
_SID = contextvars.ContextVar("hagent_session_id", default=None)

# 按会话独立的 Controller 字段
RUN_ATTRS = (
    # 后端会话（AIClient + 历史）与它的聊天行
    "_session", "_model",
    # 运行状态
    "_running", "_stopping", "_status_phase", "_flush_timer",
    "_bm", "_ai_row", "_blocks", "_compaction_block", "_think_block", "_think_t0",
    "_answer_blocks", "_seg_anchor", "_answer_parse_cache", "_exec_block", "_nodeop_group",
    "_todo_block", "_meshy_ops", "_meshy_turn_cache", "_streaming", "_streamed_rows",
    "_planstream_block", "_think_text", "_prose_text", "_answer_dirty", "_in_think", "_cbuf",
    "_turn_bridge_target", "_turn_id", "_turn_guard", "_t0", "_tokens_at_turn_start",
    "_run_model_info", "_panels_turn", "_video_turn", "_last_attached_images",
    # 运行中的消息
    "_steer_queue", "_queued_prompts",
    # 计划模式
    "_plan_phase", "_plan_row", "_plan_payload", "_plan_idmap", "_pending_plan_confirm",
    "_plan_revision_mode",
    # 用量 / 上下文锚点（指向会话自己的 usage 记录）
    "_token_stats", "_ctx_anchor", "_ctx_ratio", "_ctx_live",
    # 会话级设置
    "_provider", "_model_name", "_mode", "_session_allowed_tools",
)

# 新会话从上一个前台运行时继承的设置
INHERITED_ATTRS = ("_provider", "_model_name", "_mode")


class SessionRuntime:
    """一个会话的运行时。vals 存 RUN_ATTRS 的值。"""

    def __init__(self, owner, sid=None):
        self.owner = owner
        self.sid = sid
        self.vals = {}
        self.pending = 0        # 已排定、尚未触发的延迟回调（_later）+ 还没退出的 worker 线程（_start_run）；只在主线程改
        self.alive = True

    @property
    def running(self):
        return bool(self.vals.get("_running"))

    def busy(self):
        """还有东西挂在这个运行时上（在跑 / 收尾中 / 有延迟回调 / 有排队消息）：不能改作他用或回收。"""
        v = self.vals
        return (self.running or self.pending > 0
                or bool(v.get("_queued_prompts")) or bool(v.get("_steer_queue")))


def current():
    return _RT.get()


def current_sid():
    """当前线程发起时所属的会话 id；None = 前台 / 不属于任何会话。"""
    return _SID.get()


@contextmanager
def use(rt):
    tok = _RT.set(rt)
    stok = _SID.set(rt.sid if rt is not None else None)
    try:
        yield rt
    finally:
        _SID.reset(stok)
        _RT.reset(tok)


def bind_attrs(cls, names=RUN_ATTRS):
    """把 names 变成 cls 上的代理属性：读写 owner._cur_rt().vals。"""
    for n in names:
        def g(self, _n=n):
            try:
                return self._cur_rt().vals[_n]
            except KeyError:
                raise AttributeError(_n) from None

        def s(self, v, _n=n):
            self._cur_rt().vals[_n] = v

        def d(self, _n=n):
            self._cur_rt().vals.pop(_n, None)
        setattr(cls, n, property(g, s, d))


class RoutedSignal:
    """worker → 主线程的信号，替代 Qt Signal：emit 时记下发出它的运行时，
    主线程在同一个运行时里调用处理函数。主线程上 emit 直接同步调用（同 AutoConnection）。"""

    def __init__(self, owner):
        self._owner = owner
        self._slots = []

    def connect(self, fn):
        self._slots.append(fn)

    def emit(self, *args):
        self._owner._post_routed(self._slots, args)


_installed = False


def install_thread_context():
    """新线程继承创建它的线程的 ContextVar（只在创建者处于某个会话运行时里时才带上）。
    Python 3.14 以前的普通构建里线程总是从空上下文开始，会话运行时会在并行工具 /
    流式读取线程里丢失，回到前台会话——这里统一补上。"""
    global _installed
    if _installed:
        return
    _installed = True
    orig_init = threading.Thread.__init__

    def __init__(self, *a, **kw):
        orig_init(self, *a, **kw)
        if _RT.get() is None:
            return
        ctx = contextvars.copy_context()
        run = self.run

        def _run_in_ctx():
            return ctx.run(run)
        self.run = _run_in_ctx

    threading.Thread.__init__ = __init__


def run_slots(slots, args):
    for fn in slots:
        try:
            fn(*args)
        except Exception:
            traceback.print_exc()
