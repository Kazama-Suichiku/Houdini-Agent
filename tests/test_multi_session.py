# -*- coding: utf-8 -*-
"""多会话同时运行：会话 A 在跑时切到 B 发消息，两边各自跑完、记录完整、互不串话；
Bridge 请求按 Houdini 实例排队；同一个 .hip 被两个会话同时改时提醒模型。

不起界面：Controller + ChatModel 直接驱动，后端用假的 AgentSession（不联网、不连 Houdini）。"""

import json
import queue
import socket
import socketserver
import threading
import time

import pytest


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtCore import QCoreApplication
    return QCoreApplication.instance() or QCoreApplication([])


class _Client:
    def __init__(self):
        self.stop_requested = False

    def set_reasoning(self, *_a):
        pass

    def request_stop(self):
        self.stop_requested = True

    def reset_stop(self):
        self.stop_requested = False

    def is_stop_requested(self):
        return self.stop_requested

    @staticmethod
    def _estimate_messages_tokens(msgs, tools):
        return 10 * len(msgs)


class FakeBackend:
    """可控的后端会话：run() 先吐一段文字，等测试放行后再吐结尾并写历史。"""
    created = []

    def __init__(self, bridge=None):
        self.client = _Client()
        self.tools = []
        self.history = []
        self.system_prompt = "sys"
        self.active_hip = ""
        self.gate = threading.Event()
        self.progress = threading.Event()
        self.say = queue.Queue()        # 测试塞进来的文字：由 worker 线程在运行中吐出
        self.cb = None
        self.ran = []
        FakeBackend.created.append(self)

    def set_tool_executor(self, fn):
        self.executor = fn

    def load_conversation(self, history, state=None):
        self.history = history

    def context_state(self):
        return {}

    def context_block(self, memory):
        return ""

    def build_messages(self, extra=""):
        return [{"role": "system", "content": "sys"}] + list(self.history)

    def reset(self):
        self.history = []

    def stop(self):
        self.client.request_stop()
        self.gate.set()

    def run(self, text, model, provider, mode, callbacks, **kw):
        self.ran.append(text)
        self.cb = callbacks
        self.history.append({"role": "user", "content": text, **({"_uid": kw["msg_id"]} if kw.get("msg_id") else {})})
        callbacks["on_content"]("开始：%s。" % text)
        self.progress.set()
        t0 = time.monotonic()
        while not self.gate.is_set() and time.monotonic() - t0 < 10:
            try:
                callbacks["on_content"](self.say.get(timeout=0.02))
            except queue.Empty:
                pass
        if self.client.stop_requested:
            return {"ok": False, "stopped": True, "usage": {}}
        callbacks["on_content"]("完成：%s" % text)
        self.history.append({"role": "assistant", "content": "完成：%s" % text})
        return {"ok": True, "usage": {"prompt_tokens": 1, "completion_tokens": 1}, "call_records": []}


def _pump(cond, timeout=5.0):
    from PySide6.QtCore import QCoreApplication
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        QCoreApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return cond()


@pytest.fixture
def ctl(qapp, monkeypatch):
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    FakeBackend.created = []
    c = Controller(ChatModel())
    for name in ("_suggest_on_send", "_suggest_after_turn", "_panels_turn_start", "_finish_turn_checkpoint"):
        monkeypatch.setattr(c, name, lambda *a, **k: None)
    monkeypatch.setattr(c, "_active_task_state_summary", lambda: "")
    c._provider, c._model_name, c._mode = "openai", "test-model", "Agent"   # 不受本机 QSettings 里存的订阅供应商影响
    prim = FakeBackend()
    prim.set_tool_executor(c._tool_executor)
    c._primary_backend = prim
    c._session = prim
    yield c
    for b in FakeBackend.created:
        b.gate.set()


def _texts(items):
    """聊天行 → 纯文本（用户消息 + AI 正文块）。"""
    out = []
    for it in items:
        pay = it.get("payload") or {}
        if it.get("type") == "user":
            out.append("U:" + pay.get("text", ""))
        elif it.get("type") == "ai":
            bm = pay.get("bm")
            blocks = bm.to_list() if bm is not None else (pay.get("blocks") or [])
            out.append("A:" + "".join(b.get("md", "") for b in blocks if b.get("kind") == "prose"))
    return out


def _item(c, sid):
    return next(x for x in c.sessionItems() if x["id"] == sid)


def test_switch_while_running_and_both_finish(ctl):
    c = ctl
    a_sid = c._sessions[c._active]["id"]
    assert c.send("任务甲")
    a = c._session
    assert a.progress.wait(5) and _pump(lambda: "开始" in "".join(_texts(c._model._items)))
    assert c._running and _item(c, a_sid)["running"]

    # A 还在跑：新建会话 B 并发消息
    c.newSession()
    b_sid = c._sessions[c._active]["id"]
    assert b_sid != a_sid and not c._running
    assert c._model._items == []                    # 界面换成 B 的（空）记录
    assert c.send("任务乙")
    b = c._session
    assert b is not a and b.progress.wait(5)
    assert _item(c, a_sid)["running"] and _item(c, b_sid)["running"]

    # A 在后台跑完：写进 A 自己的记录，不进界面
    a.gate.set()
    assert _pump(lambda: a_sid not in c._running_sids())
    assert _pump(lambda: a_sid not in c._bg_rts)              # 跑完即回收运行时
    a_rows = next(s for s in c._sessions if s["id"] == a_sid)["rows"]
    assert _texts(a_rows) == ["U:任务甲", "A:开始：任务甲。完成：任务甲"]
    assert all("任务甲" not in t for t in _texts(c._model._items))
    assert _item(c, a_sid)["unread"] and c._running          # B 仍在跑

    b.gate.set()
    assert _pump(lambda: not c._running)
    assert _texts(c._model._items) == ["U:任务乙", "A:开始：任务乙。完成：任务乙"]

    # 切回 A：记录完整、未读标记清掉；两个后端的历史各是各的
    c.switchSession(next(i for i, s in enumerate(c._sessions) if s["id"] == a_sid))
    assert _texts(c._model._items) == ["U:任务甲", "A:开始：任务甲。完成：任务甲"]
    assert not _item(c, a_sid)["unread"]
    assert [m["content"] for m in c._session.history] == ["任务甲", "完成：任务甲"]
    b_hist = next(s for s in c._sessions if s["id"] == b_sid)["history"]
    assert [m["content"] for m in b_hist] == ["任务乙", "完成：任务乙"]
    assert a.ran == ["任务甲"] and b.ran == ["任务乙"]


def test_background_progress_visible_when_switching_back(ctl):
    c = ctl
    a_sid = c._sessions[c._active]["id"]
    c.send("长任务")
    a = c._session
    assert a.progress.wait(5)
    c.newSession()
    # A 在后台继续输出，写进它自己的行（此时界面是 B）
    a.say.put("后台进度。")
    assert _pump(lambda: "后台进度" in c._bg_rts[a_sid].vals["_prose_text"])
    assert c._model._items == []
    # 切回 A：看到最新进度，并且仍在运行；之后在前台跑完
    c.switchSession(next(i for i, s in enumerate(c._sessions) if s["id"] == a_sid))
    assert c._running and c._session is a
    assert _pump(lambda: "后台进度" in "".join(_texts(c._model._items)))
    a.gate.set()
    assert _pump(lambda: not c._running)
    assert _texts(c._model._items) == ["U:长任务", "A:开始：长任务。后台进度。完成：长任务"]


def test_stop_only_stops_current_session(ctl):
    c = ctl
    c.send("甲")
    a = c._session
    assert a.progress.wait(5)
    c.newSession()
    c.send("乙")
    b = c._session
    assert b.progress.wait(5)
    c.stop()
    assert b.client.stop_requested and not a.client.stop_requested
    assert _pump(lambda: not c._running)
    assert a_running(c, a)
    a.gate.set()
    assert _pump(lambda: not c._any_running())


def a_running(c, backend):
    return any(rt.running and rt.vals.get("_session") is backend for rt in c._bg_rts.values())


def test_queued_message_stays_with_its_session(ctl):
    c = ctl
    a_sid = c._sessions[c._active]["id"]
    c.send("第一条")
    a = c._session
    assert a.progress.wait(5)
    c.enqueuePrompt("第二条")
    c.newSession()
    assert c.queuedPrompts() == []                  # 队列属于 A，不跟到 B
    a.progress.clear()
    a.gate.set()
    # A 跑完后在后台接着发它自己的排队消息
    assert _pump(lambda: a.ran == ["第一条", "第二条"])
    a.gate.set()
    assert _pump(lambda: a_sid not in c._bg_rts)
    rows = next(s for s in c._sessions if s["id"] == a_sid)["rows"]
    assert [t for t in _texts(rows) if t.startswith("U:")] == ["U:第一条", "U:第二条"]
    assert c._model._items == []


def test_delete_and_fork_refused_while_running(ctl):
    c = ctl
    toasts = []
    c.toast.connect(toasts.append)
    c.send("甲")
    a = c._session
    assert a.progress.wait(5)
    a_idx = c._active
    c.newSession()
    n = len(c._sessions)
    c.deleteSession(a_idx)
    c.forkSession(a_idx)
    assert len(c._sessions) == n and len(toasts) >= 2
    a.gate.set()
    assert _pump(lambda: not c._any_running())


# ---------------------------------------------------------------- 线程上下文
def test_threads_inherit_session_runtime(qapp):
    import concurrent.futures
    from houdini_agent.ui import session_runtime as srt
    srt.install_thread_context()
    rt = srt.SessionRuntime(owner=None, sid="x")
    seen = []
    with srt.use(rt):
        th = threading.Thread(target=lambda: seen.append(srt.current()))
        th.start()
        th.join()
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            seen += list(pool.map(lambda _: srt.current(), range(3)))
    th = threading.Thread(target=lambda: seen.append(srt.current()))
    th.start()
    th.join()
    assert seen == [rt, rt, rt, rt, None]


# ---------------------------------------------------------------- Bridge 排队
class _BusyIfConcurrent(socketserver.ThreadingTCPServer):
    """一次只处理一个请求的假 Bridge：并发进来的回 busy（与真 Bridge 相同）。"""
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        self.lock = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.busy_replies = 0

        srv = self

        class H(socketserver.StreamRequestHandler):
            def handle(self):
                req = json.loads(self.rfile.readline())
                with srv.lock:
                    srv.active += 1
                    srv.max_active = max(srv.max_active, srv.active)
                    busy = srv.active > 1
                try:
                    if busy:
                        srv.busy_replies += 1
                        res = {"success": False, "busy": True, "error": "busy"}
                    else:
                        time.sleep(0.15)
                        res = {"success": True, "result": {"success": True, "result": req["payload"]["name"]}}
                    self.wfile.write((json.dumps(res) + "\n").encode())
                finally:
                    with srv.lock:
                        srv.active -= 1
        super().__init__(("127.0.0.1", 0), H)


def test_bridge_requests_from_two_sessions_queue_instead_of_busy():
    from houdini_agent.bridge.client import BridgeClient
    srv = _BusyIfConcurrent()
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        out = []

        def call(name):
            out.append(BridgeClient(port=port).execute_tool(name, {}))
        ths = [threading.Thread(target=call, args=("t%d" % i,)) for i in range(3)]
        for t in ths:
            t.start()
        for t in ths:
            t.join(10)
        assert sorted(r["result"] for r in out) == ["t0", "t1", "t2"]
        assert srv.busy_replies == 0 and srv.max_active == 1
    finally:
        srv.shutdown()
        srv.server_close()


def test_lane_is_per_instance_and_main_thread_never_waits(qapp):
    from houdini_agent.bridge import lanes
    held, release = threading.Event(), threading.Event()

    def holder():
        with lanes.hold("h", 1):
            held.set()
            release.wait(5)
    th = threading.Thread(target=holder)
    th.start()
    assert held.wait(5)
    try:
        with lanes.hold("h", 2, timeout=0.5):          # 另一个实例：不受影响
            pass
        with pytest.raises(lanes.LaneWaitTimeout):     # 主线程：拿不到立即报忙
            with lanes.hold("h", 1):
                pass
        stop = threading.Event()
        err = []

        def waiter():
            try:
                with lanes.hold("h", 1, should_stop=stop.is_set):
                    pass
            except lanes.LaneStopped:
                err.append("stopped")
        w = threading.Thread(target=waiter)
        w.start()
        stop.set()
        w.join(5)
        assert err == ["stopped"]
    finally:
        release.set()
        th.join(5)


# ---------------------------------------------------------------- 同一 .hip
def test_hip_conflict_note_once_per_turn(ctl, monkeypatch):
    c = ctl
    c.send("甲")
    a = c._session
    assert a.progress.wait(5)
    a.active_hip = "D:/proj/scene.hip"
    c.newSession()
    b = c._session
    b.active_hip = "D:/proj/scene.hip"
    a_title = next(s["title"] for s in c._sessions if s["id"] != c._sessions[c._active]["id"])
    c._turn_guard = {}
    r1 = c._note_hip_conflict("create_node", {"success": True, "result": "ok"})
    r2 = c._note_hip_conflict("create_node", {"success": True, "result": "ok"})
    r3 = c._note_hip_conflict("get_node_parameters", {"success": True, "result": "ok"})
    assert "多会话提醒" in r1["result"] and a_title in r1["result"]
    assert r2["result"] == "ok" and r3["result"] == "ok"
    b.active_hip = "D:/proj/other.hip"
    c._turn_guard = {}
    assert c._note_hip_conflict("create_node", {"success": True, "result": "ok"})["result"] == "ok"
    a.gate.set()
    assert _pump(lambda: not c._any_running())


def test_switching_does_not_reorder_and_list_is_by_last_chat(ctl):
    """打开 / 切换会话不改"最后聊天时间"；侧栏按最后聊天时间倒序（不是创建 / 打开顺序）。"""
    c = ctl
    c._add_session()
    c._add_session()
    a, b, n = c._sessions[0], c._sessions[1], c._sessions[2]
    a["updated"], b["updated"], n["updated"] = 300.0, 100.0, 200.0
    order = [x["id"] for x in c.sessionItems()]
    assert order == [a["id"], n["id"], b["id"]]
    c.switchSession(1)
    c.switchSession(0)
    assert b["updated"] == 100.0 and n["updated"] == 200.0
    assert [x["id"] for x in c.sessionItems()] == order


def test_background_feedback_goes_back_to_its_session(ctl):
    """会话 A 里开的后台任务在用户切到 B 之后才完成：结果投回 A（在后台接着跑），不串到 B。"""
    c = ctl
    a_sid = c._sessions[c._active]["id"]
    c.send("开渲染")
    a = c._session
    assert a.progress.wait(5)
    done = threading.Event()

    def job():   # 本轮里开出的后台线程（同 bg_jobs 的输出泵线程）
        done.wait(10)
        c.app_enqueue_feedback("【后台任务完成】渲染", "渲染")
    c._run_in(c._fg_rt, lambda: threading.Thread(target=job, daemon=True).start())
    a.gate.set()
    assert _pump(lambda: not c._running)

    c.newSession()                 # A 已空闲：前台运行时被改派给 B（rt.sid 变了）
    b_sid = c._sessions[c._active]["id"]
    done.set()
    assert _pump(lambda: a_sid in c._running_sids())
    rt = c._bg_rts[a_sid]
    assert rt.vals["_session"].progress.wait(5)
    assert rt.vals["_session"].ran == ["【后台任务完成】渲染"]
    rt.vals["_session"].gate.set()
    assert _pump(lambda: not c._any_running() and a_sid not in c._bg_rts)
    a_rows = next(s for s in c._sessions if s["id"] == a_sid)["rows"]
    assert _texts(a_rows)[-1] == "A:开始：【后台任务完成】渲染。完成：【后台任务完成】渲染"
    assert c._model._items == [] and c._sessions[c._active]["id"] == b_sid
    assert _item(c, a_sid)["unread"]
