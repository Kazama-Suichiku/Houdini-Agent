# -*- coding: utf-8 -*-
"""界面状态按会话归属、不丢消息：场景改动的登记与撤销、对话行与历史的对应、停止、模式、手动压缩、
排队消息、失效的确认卡、计划批准、Meshy 转后台、清单恢复。

Controller + ChatModel 直接驱动，后端用假的（不联网、不连 Houdini）。"""

import copy
import json
import queue
import threading
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication

from test_multi_session import FakeBackend, _item, _pump, _texts, ctl, qapp  # noqa: F401  （夹具）
from houdini_agent.ui.agent_session import MSG_ID, BaseAgentSession, carry_msg_ids
from houdini_agent.ui.controller_shared import BlockModel
from houdini_agent.utils.ai_client_context import AIClientContextMixin as Ctx


def _sid(c):
    return c._sessions[c._active]["id"]


def _switch(c, sid):
    c.switchSession(next(i for i, s in enumerate(c._sessions) if s["id"] == sid))


def _turn(c, text):
    """发一条消息并让它跑完。"""
    b = c._session
    b.gate.clear()
    b.progress.clear()
    assert c.send(text)
    assert b.progress.wait(5)
    b.gate.set()
    assert _pump(lambda: not c._running and c._cur_rt().pending == 0)


def _hist(c):
    return [m["content"] for m in c._session.history]


# ---------------------------------------------------------------- 场景改动
class _UndoBridge:
    def __init__(self):
        self.undone = []

    def undo_node_op(self, ctx):
        self.undone.append(ctx["paths"][0])
        return {"success": True}


def _change(c, path):
    """当前会话的一轮里建了一个节点。"""
    from houdini_agent.ui import session_runtime as srt
    with srt.use(c._cur_rt()):
        c._emit_node_ops("create_node", {"success": True, "_node_changes": {"created": [{"path": path}]}})


def _with_card(c):
    c._bm = BlockModel()
    c._ai_row = c._model.append({"type": "ai", "payload": {"bm": c._bm}})
    c._reset_run_state()


def test_pending_changes_belong_to_their_session(ctl):
    c = ctl
    c._session.bridge = bridge = _UndoBridge()
    c.refreshContext = lambda: None
    a = _sid(c)
    _with_card(c)
    _change(c, "/obj/A")
    assert c.pendingOps == 1 and c.inspectorState()["pendingOps"] == 1

    changed = []
    c.pendingOpsChanged.connect(lambda: changed.append(c.pendingOps))
    asks = []
    c.openConfirmDialog.connect(lambda title, body, token: asks.append(token))
    c.newSession()
    assert c.pendingOps == 0 and changed[-1] == 0
    c.undoAll()
    assert asks == []                       # 这个会话没有改动可撤销
    _with_card(c)
    _change(c, "/obj/B")
    assert c.pendingOps == 1
    c.keepAll()                             # 只保留 B 的
    assert c.pendingOps == 0

    _switch(c, a)
    assert c.pendingOps == 1 and bridge.undone == []
    c.undoAll()
    c.acceptDialogConfirm(asks[-1])
    assert bridge.undone == ["/obj/A"] and c.pendingOps == 0


def test_resolved_change_is_remembered_by_its_card(ctl):
    c = ctl
    a = _sid(c)
    _with_card(c)
    _change(c, "/obj/A")
    _change(c, "/obj/B")
    c._do_flush()
    first, second = list(c._op_ctx)
    assert c.keepNodeOp(first) and not c.keepNodeOp(first)
    c.newSession()
    _switch(c, a)
    ops = c._model._items[0]["payload"]["bm"].to_list()[0]["ops"]
    assert [(o["opId"], o.get("resolved")) for o in ops] == [(first, "kept"), (second, None)]


def test_op_ids_do_not_repeat_across_restarts(ctl, qapp):
    """上次运行留下的卡片不会指到这次运行里别的改动。"""
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    c2 = Controller(ChatModel())
    for x in (ctl, c2):
        _with_card(x)
        _change(x, "/obj/x")
    assert not set(ctl._op_ctx) & set(c2._op_ctx)


def test_deleting_a_session_drops_its_changes(ctl):
    c = ctl
    _with_card(c)
    _change(c, "/obj/A")
    c.newSession()
    c.deleteSession(0)
    assert c._op_ctx == {}


# ---------------------------------------------------------------- 界面上的行
def test_rows_get_a_new_identity_after_switch_and_rewind(ctl):
    from houdini_agent.ui.web_bridge import WebBridge
    c = ctl
    br = WebBridge(c, c._view_model)
    a = _sid(c)
    _turn(c, "问 A")
    rids_a = [r["rid"] for r in br._all_rows()]
    c._model.update_payload(0, dict(c._model._items[0]["payload"]))
    assert [r["rid"] for r in br._all_rows()] == rids_a       # 同一条消息更新：不变
    c.newSession()
    _turn(c, "问 B")
    rids_b = [r["rid"] for r in br._all_rows()]
    c.regenerateFromRow(1)
    assert c._session.progress.wait(5)
    c._session.gate.set()
    assert _pump(lambda: not c._running)
    rids_b2 = [r["rid"] for r in br._all_rows()]
    _switch(c, a)
    rids_a2 = [r["rid"] for r in br._all_rows()]
    every = rids_a + rids_b + rids_b2 + rids_a2
    assert len(every) == 8 and len(set(every)) == 8
    assert all("rid" not in r for s in c._sessions for r in s["rows"])     # 不存盘


# ---------------------------------------------------------------- 停止
def test_stop_before_the_request_goes_out(ctl, monkeypatch):
    c = ctl
    gate, entered = threading.Event(), threading.Event()

    def slow_start():
        entered.set()
        gate.wait(5)
    monkeypatch.setattr(c, "_apps_turn_start", slow_start)
    c.send("删掉全部")
    assert entered.wait(5)
    c.stop()
    gate.set()
    assert _pump(lambda: not c._running)
    b = c._session
    assert b.ran == []                                              # 没有向模型发请求
    blocks = c._model._items[-1]["payload"]["bm"].to_list()
    assert blocks[-1]["notice"] == "stopped"
    assert b.history[-1]["content"].startswith("删掉全部") and "停止" in b.history[-1]["content"]
    # 下一条从干净的停止标记开始
    _turn(c, "只删一个")
    assert b.ran == ["只删一个"] and b.history[-1]["content"] == "完成：只删一个"


def test_run_does_not_clear_a_stop():
    """reset_stop 归 controller._start_run；run() 自己再清会把起跑前按的停止抹掉。"""
    import inspect
    assert "reset_stop" not in inspect.getsource(BaseAgentSession.run)


# ---------------------------------------------------------------- 对话行 ↔ 历史
def test_rewind_with_injected_user_messages(ctl):
    """截图 / 运行中补充在历史里也是 user 消息，不能算进界面上的用户消息条数。"""
    c = ctl
    _turn(c, "U1")
    c._session.history[1:1] = [{"role": "user", "content": "[视口截图]"}, {"role": "user", "content": "补充一句"}]
    _turn(c, "U2")
    c.rewindToRow(2, False)
    assert _hist(c) == ["U1", "[视口截图]", "补充一句", "完成：U1"]
    _turn(c, "U2b")
    c.forkFromRow(1)
    assert _texts(c._model._items) == ["U:U1", "A:开始：U1。完成：U1"]
    assert _hist(c) == ["U1", "[视口截图]", "补充一句", "完成：U1"]


def _summary():
    return Ctx._make_summary_messages(Ctx._SUMMARY_HEADER + "U1、U2 的摘要", "user")


def _user(text, uid=None):
    return {"role": "user", "content": text, **({MSG_ID: uid} if uid else {})}


def _bot(text):
    return {"role": "assistant", "content": text}


def _rows(*users):
    out = []
    for u in users:
        text, uid = u if isinstance(u, tuple) else (u, None)
        out += [{"type": "user", "payload": {"text": text, **({"uid": uid} if uid else {})}},
                {"type": "ai", "payload": {"blocks": []}}]
    return out


def _cut(hist, rows, start):
    from houdini_agent.ui.controller import Controller
    return [m["content"] for m in hist[:Controller._history_cut(hist, rows, start)]]


def test_cut_after_compaction():
    s = _summary()
    heads = [m["content"] for m in s]
    rows = _rows(("U1", "a"), ("U2", "b"), ("U3", "c"), ("U4", "d"))
    hist = s + [_user("U3", "c"), _bot("A3"), _user("U4", "d"), _bot("A4")]
    assert _cut(hist, rows, 6) == heads + ["U3", "A3"]
    assert _cut(hist, rows, 4) == heads
    assert _cut(hist, rows, 2) == heads                 # U2 已并进摘要：它后面的全部丢掉
    assert _cut(hist, rows, 0) == []                    # 第一条之前什么都没有，摘要也不留
    # 一轮中途压缩：提问已并进摘要，剩下的是它的回复
    tail = s[:1] + [_bot("A2 的后半段")]
    assert _cut(tail, _rows(("U1", "a"), ("U2", "b")), 3) == heads[:1]


def test_cut_without_ids_matches_text():
    """较早保存的会话：消息没有编号。"""
    rows = _rows("做个地形", "加棵树", "渲染")
    hist = [_user("项目说明\n\n做个地形\n\n<system-reminder>x</system-reminder>"), _user("[视口截图]"), _bot("A1"),
            _user([{"type": "text", "text": "加棵树"}, {"type": "image_url", "image_url": {"url": "data:,"}}]), _bot("A2"),
            _user("渲染"), _bot("A3")]
    assert len(_cut(hist, rows, 2)) == 3 and len(_cut(hist, rows, 4)) == 5 and _cut(hist, rows, 0) == []
    assert len(_cut(hist, rows, 3)) == 4                # 从回复处回退：提问留下，回复丢掉
    # 文字对不上（计划执行这类行）：往后数，跳过程序插进去的消息
    rows[2]["payload"]["text"] = "▶ 执行计划"
    assert len(_cut(hist, rows, 2)) == 3


def test_row_that_never_reached_history():
    rows = _rows(("U1", "a"), ("被 hook 拦下", "b"), ("U3", "c"))
    hist = [_user("U1", "a"), _bot("A1"), _user("U3", "c"), _bot("A3")]
    assert _cut(hist, rows, 2) == ["U1", "A1"]
    assert _cut(hist[:2], rows[:4], 2) == ["U1", "A1"]


def test_message_ids_stay_local_and_survive_compaction():
    s = BaseAgentSession.__new__(BaseAgentSession)
    s.system_prompt = "sys"
    s._hosts_sent, s._sys_ctx, s._sys_ctx_sent, s._surfaced = None, None, None, set()
    s.history = [_user("继续", "a"), _bot("A1"), _user("继续", "b"), _bot("A2"),
                 _user([{"type": "text", "text": "看图"}, {"type": "image_url", "image_url": {"url": "data:,"}}], "c")]
    assert all(MSG_ID not in m for m in s.build_messages())         # 不发给模型
    assert s.history[0][MSG_ID] == "a"
    s._absorb({"final_content": "好了", "compressed_history": _summary() + [
        _user("继续"), _bot("A2"), _user("看图\n[图片已移除以节省上下文空间]"), _bot("好了")]})
    assert [m.get(MSG_ID) for m in s.history] == [None, None, "b", None, "c", None]
    assert carry_msg_ids([_user("做", "x")], [_user("做一个")]) == [_user("做一个")]


def test_rewind_after_compaction_drops_the_discarded_answer(ctl):
    c = ctl
    for t in ("U1", "U2", "U3"):
        _turn(c, t)
    c._session.history = carry_msg_ids(c._session.history, _summary() + [_user("U3"), _bot("A3")])
    c.rewindToRow(4, False)
    assert _hist(c) == [m["content"] for m in _summary()]


def test_resend_keeps_attached_images(ctl, monkeypatch):
    c = ctl
    monkeypatch.setattr(c, "_current_model_supports_vision", lambda: True)
    sent = []
    start = c._start_run
    monkeypatch.setattr(c, "_start_run", lambda *a, **k: (sent.append(k.get("images")), start(*a, **k)))

    def finish():
        assert c._session.progress.wait(5)
        c._session.gate.set()
        assert _pump(lambda: not c._running and c._cur_rt().pending == 0)
        c._session.gate.clear()
        c._session.progress.clear()
    c._pending_images, c._pending_thumbs = [("QUJD", "image/png")], ["t"]
    c.send("照着做")
    finish()
    assert c._model._items[0]["payload"]["images"][0].startswith("file:")
    c._pending_images, c._pending_thumbs = [("REVG", "image/png")], ["t2"]      # 输入框里正准备发的另一张
    c.regenerateFromRow(1)
    finish()
    c.editAndResend(0, "改成红色")
    finish()
    assert sent == [[("QUJD", "image/png")]] * 3
    assert c._pending_images == [("REVG", "image/png")]
    assert len(c._model._items[0]["payload"]["images"]) == 1

    # 发不出去：文字和图片回到输入框
    prefilled = []
    c.prefillComposer.connect(prefilled.append)
    c._provider = ""
    c.editAndResend(0, "再改")
    assert prefilled == ["再改"] and ("QUJD", "image/png") in c._pending_images


# ---------------------------------------------------------------- 模式
def test_mode_is_a_property_of_the_shown_session(ctl):
    from houdini_agent.ui.web_bridge import WebBridge
    c = ctl
    br = WebBridge(c, c._view_model)
    seen = []
    br.event.connect(lambda kind, js: seen.append(json.loads(js)["values"]["mode"])
                     if kind == "state" and "mode" in json.loads(js)["values"] else None)
    a = _sid(c)
    c.send("跑着")
    assert c._session.progress.wait(5)
    run = c._session
    assert c.setMode("Ask") is False and c.mode == "Agent"
    c.newSession()
    assert c.setMode("Ask") and seen[-1] == "Ask"
    _switch(c, a)
    assert c.mode == "Agent" and seen[-1] == "Agent"
    run.gate.set()
    assert _pump(lambda: not c._any_running())


# ---------------------------------------------------------------- 手动压缩
@pytest.fixture
def compacting(ctl, monkeypatch):
    """开始一次手动压缩并停在等摘要的地方；release() 放行。"""
    c = ctl
    _turn(c, "U1")
    gate = threading.Event()

    def compress(history, **kw):
        assert all(MSG_ID not in m for m in history)
        gate.wait(5)
        return _summary(), {"compressed": True, "before_tokens": 900, "after_tokens": 10}
    c._session.client.compress_history = compress
    monkeypatch.setattr(c, "_active_model_context", lambda: 128000)
    c._start_optimize_context()

    def release():
        gate.set()
        assert _pump(lambda: not c._optimizing)
    yield SimpleNamespace(c=c, release=release, row=len(c._model._items) - 1)
    gate.set()


def _compaction(rows, i):
    pay = rows[i]["payload"]
    return (pay["bm"].to_list() if "bm" in pay else pay["blocks"])[0]["state"]


def test_compaction_result_is_applied_and_saved(compacting):
    c = compacting.c
    compacting.release()
    want = [m["content"] for m in _summary()]
    assert _hist(c) == want and _compaction(c._model._items, compacting.row) == "done"
    assert [m["content"] for m in c._sessions[c._active]["history"]] == want


def test_compaction_result_dropped_when_a_turn_ran_meanwhile(compacting):
    c = compacting.c
    _turn(c, "U2")
    compacting.release()
    assert _hist(c) == ["U1", "完成：U1", "U2", "完成：U2"]
    assert _compaction(c._model._items, compacting.row) == "failed"


def test_switching_away_during_compaction(compacting):
    c = compacting.c
    a = _sid(c)
    assert c.statusPhase == "compacting"
    c.newSession()
    assert c.statusPhase == ""
    _switch(c, a)
    assert _compaction(c._model._items, compacting.row) == "failed"     # 不会一直转
    compacting.release()
    assert _hist(c) == ["U1", "完成：U1"]


# ---------------------------------------------------------------- 排队消息
def test_queued_message_is_kept_when_it_cannot_be_sent(ctl):
    c = ctl
    c.send("1")
    assert c._session.progress.wait(5)
    c.enqueuePrompt("2")
    c.enqueuePrompt("3")
    c._provider = ""                                    # 期间供应商被删掉
    c._session.gate.set()
    assert _pump(lambda: not c._running)
    assert not _pump(lambda: False, timeout=0.3)        # 等 _later 触发
    assert [m["text"] for m in c.queuedPrompts()] == ["2", "3"]
    c.sendQueuedNow(c.queuedPrompts()[1]["id"])
    assert [m["text"] for m in c.queuedPrompts()] == ["2", "3"]
    c._provider = "openai"
    c.sendQueuedNow(c.queuedPrompts()[0]["id"])
    assert [m["text"] for m in c.queuedPrompts()] == ["3"]


# ---------------------------------------------------------------- 卡片超时
def _in_worker(c, fn):
    out = []
    th = threading.Thread(target=lambda: out.append(c._run_in(c._cur_rt(), fn)))
    th.start()
    assert _pump(lambda: not th.is_alive())
    QCoreApplication.processEvents()        # 线程退出前最后发的信号可能还在队列里
    return out[0]


def test_cards_expire(ctl, monkeypatch):
    c = ctl
    monkeypatch.setattr(type(c), "CARD_WAIT_S", 0.1)
    _with_card(c)
    c._confirm_mode = True
    res = _in_worker(c, lambda: c._tool_executor_inner("delete_node", node_path="/obj/a"))
    assert not res["success"] and "失效" in res["error"] and "取消" not in res["error"]
    ans = _in_worker(c, lambda: c._handle_ask_question({"questions": [{"id": "q", "prompt": "?"}]}))
    assert not ans["success"] and "没有回答" in ans["error"]
    card, ask = c._blocks
    assert (card["state"], ask["state"]) == ("expired", "expired")
    # 失效后再点：不变成「已允许 / 已回答」，也不授权
    c.resolveConfirm(card["cid"], True)
    c.resolveConfirmSession(card["cid"], "delete_node")
    c.resolveQuestion(ask["qid"], "{}")
    assert (card["state"], ask["state"]) == ("expired", "expired") and c.sessionAllowedTools() == []


def test_answered_card_stays_answered(ctl):
    c = ctl
    _with_card(c)
    c._sigConfirm.connect(lambda cid, *_: c.resolveConfirm(cid, True))
    assert _in_worker(c, lambda: c._await_confirm("delete_node", {})) is True
    c.resolveConfirm(c._blocks[0]["cid"], True)         # 重复点击
    assert c._blocks[0]["state"] == "confirmed"


def test_restored_pending_cards_are_expired(ctl):
    rows = [{"type": "ai", "payload": {"blocks": [{"kind": "confirm", "state": "pending"}, {"kind": "askq", "state": "pending"}]}}]
    ctl._sanitize_rows(rows)
    assert [b["state"] for b in rows[0]["payload"]["blocks"]] == ["expired", "expired"]


# ---------------------------------------------------------------- 计划
def test_approving_a_restored_plan_sends_its_steps(ctl):
    c = ctl
    plan = c._build_plan_payload({"title": "搭地形", "steps": [{"id": "s1", "title": "建 heightfield"}]})
    c._ui_plan(json.dumps(plan))
    c._plan_phase, c._plan_revision_mode = "awaiting", True
    a = _sid(c)
    c.newSession()
    assert c._plan_phase == "idle" and not c._plan_revision_mode
    toasts = []
    c.toast.connect(toasts.append)
    assert c.confirmPlan("") == "" and c._session.ran == [] and toasts      # 这里没有计划
    _switch(c, a)
    assert c.confirmPlan("") == "confirmed"
    b = c._session
    assert b.progress.wait(5) and "建 heightfield" in b.ran[-1]
    c._ui_plan_step(json.dumps({"step_id": "s1", "status": "done"}))
    assert c._model._items[0]["payload"]["steps"][0]["status"] == "done"
    b.gate.set()
    assert _pump(lambda: not c._running)


# ---------------------------------------------------------------- Meshy 转后台
@pytest.mark.parametrize("kind", ["image", "batch", "single"])
def test_meshy_run_in_background(ctl, monkeypatch, kind):
    from houdini_agent.ui.mixins import meshy_mixin as mm
    c = ctl
    fed = []
    monkeypatch.setattr(c, "_flush_bg_feedback", lambda: None)
    monkeypatch.setattr(c, "_enqueue_bg_feedback", lambda text, label="", sid=None: fed.append(text))
    step, finish = threading.Event(), threading.Event()

    def images(prompts, on_image=None, **kw):
        step.wait(5)
        on_image({"index": 0, "image": "a.png"})
        finish.wait(5)
        return [{"index": 0, "image": "a.png"}, {"index": 1, "image": "b.png"}]

    def batch(name, args, n, on_item=None, **kw):
        step.wait(5)
        on_item(0, {"thumbnail": "t.png"})
        finish.wait(5)
        return [{"glb": "a.glb"}, {"glb": "b.glb"}]

    def single(name, args, on_progress=None, **kw):
        step.wait(5)
        on_progress("纹理", 50, "IN_PROGRESS")
        finish.wait(5)
        return {"success": True, "result": "a.glb"}
    monkeypatch.setattr(mm._meshy, "generate_concepts", images)
    monkeypatch.setattr(mm._meshy, "run_network_parallel", batch)
    monkeypatch.setattr(mm._meshy, "run_network", single)
    call = {"image": lambda: c._run_meshy_image_gen({"prompt": "箱子", "count": 2}),
            "batch": lambda: c._run_meshy_batch("meshy_image_to_3d", {}, 2),
            "single": lambda: c._run_meshy_network("meshy_image_to_3d", {})}[kind]

    _with_card(c)
    out = []
    threading.Thread(target=lambda: out.append(c._run_in(c._cur_rt(), call)), daemon=True).start()
    assert _pump(lambda: len(c._blocks) == 1)
    card = c._blocks[0]
    assert card["backgroundable"] and not card["done"]
    c.backgroundMeshyTask(card["op"])
    assert _pump(lambda: bool(out)) and out[0]["data"]["background"]
    assert _pump(lambda: card["done"])
    assert card["background"] and not card["backgroundable"]
    task = c._meshy_bg[card["op"]]
    assert not task["done"]                                         # 卡片冻结，任务还在跑

    # 新一轮里：后续进度只更新任务表，不再冒出卡片
    frozen = copy.deepcopy(card)
    _with_card(c)
    step.set()
    assert _pump(lambda: task["progress"] == 50)
    finish.set()
    assert _pump(lambda: bool(fed))
    assert task["done"] and task["ok"] and c._blocks == [] and card == frozen


def test_meshy_tasks_of_a_previous_run_are_not_running(ctl, monkeypatch):
    from houdini_agent.core.app_tools import bg_jobs
    monkeypatch.setattr(bg_jobs, "_MANAGER", bg_jobs.JobManager())   # 别的测试留下的后台命令不算
    c = ctl
    with open(c._meshy_ledger_path(), "w", encoding="utf-8") as f:
        json.dump({"old": {"op": "old", "label": "图生3D", "done": False, "progress": 40}}, f)
    c._meshy_ledger_loaded = False
    st = c.inspectorState()
    assert st["bgRunning"] == [] and st["bgFail"] == 1


# ---------------------------------------------------------------- 预测的下一句
def test_prediction_does_not_follow_to_another_session(ctl):
    c = ctl
    c.newSession()
    for go in (c.navSessionBack, c.newSession, lambda: c.switchSession(0), c._clear_chat_now):
        c._ui_suggest("截图看看", c._suggest_gen)
        assert c.promptSuggestion == "截图看看"
        gen = c._suggest_gen
        go()
        assert c.promptSuggestion == ""
        c._ui_suggest("迟到的", gen)                    # 切走前发起的生成
        assert c.promptSuggestion == ""


# ---------------------------------------------------------------- 会话清单
def _fresh(qapp_, cache_dir):
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    c = Controller(ChatModel())
    assert c._cache_dir == cache_dir
    return c


@pytest.fixture
def saved(ctl):
    c = ctl
    for i, t in enumerate(("甲", "乙", "丙")):
        if i:
            c.newSession()
        c._model.append({"type": "user", "payload": {"text": t}})
        c._sessions[c._active]["title"] = t
        c._snapshot_active()
        c._sessions[c._active]["updated"] = 1000 + i
    c._save_all(flush=True)
    return c


@pytest.mark.parametrize("bad", ["", '{"active": 1, "sess', "[]", None])
def test_unreadable_manifest_is_rebuilt_from_session_files(saved, qapp, bad):  # noqa: F811
    d = saved._cache_dir
    if bad is None:
        (d / "manifest.json").unlink()
    else:
        (d / "manifest.json").write_text(bad, encoding="utf-8")
    c = _fresh(qapp, d)
    c.restore()
    assert [s["title"] for s in c._sessions] == ["甲", "乙", "丙"] and c._active == 2
    assert _texts(c._model._items) == ["U:丙"]


def test_saving_over_a_broken_manifest_keeps_other_sessions(saved, qapp):  # noqa: F811
    """另一个进程（命令行版）存盘时碰上坏清单，不能把别的会话从清单里抹掉。"""
    d = saved._cache_dir
    (d / "manifest.json").write_text("{", encoding="utf-8")
    c = _fresh(qapp, d)
    c._save_all(flush=True)
    titles = {e["title"] for e in json.loads((d / "manifest.json").read_text(encoding="utf-8"))["sessions"]}
    assert {"甲", "乙", "丙"} <= titles
    assert list(d.glob("*.tmp")) == []


def test_one_damaged_session_does_not_hide_the_rest(saved, qapp):  # noqa: F811
    d = saved._cache_dir
    saved.switchSession(1)
    saved._save_all(flush=True)
    (d / ("session_%s.json" % saved._sessions[0]["id"])).write_text("{broken", encoding="utf-8")
    c = _fresh(qapp, d)
    c.restore()
    assert [s["title"] for s in c._sessions] == ["乙", "丙"] and c._sessions[c._active]["title"] == "乙"


def test_interrupted_manifest_write_keeps_the_old_one(saved, monkeypatch):
    from pathlib import Path
    d = saved._cache_dir
    before = (d / "manifest.json").read_bytes()
    real = Path.write_text

    def half(self, text, *a, **k):
        real(self, text[:20], *a, **k)
        raise OSError("disk full")
    monkeypatch.setattr(Path, "write_text", half)
    saved._save_all(flush=True)
    assert (d / "manifest.json").read_bytes() == before


# ---------------------------------------------------------------- 结束快照
def test_final_checkpoint_of_a_background_session(ctl, monkeypatch):
    """后台会话跑完：结束快照做完之前，它的运行时（含后端会话）不回收。"""
    from houdini_agent.core.app_tools import checkpoints
    c = ctl
    monkeypatch.setattr(c, "_finish_turn_checkpoint", type(c)._finish_turn_checkpoint.__get__(c))
    go, seen = threading.Event(), []

    def finish_turn(ctx, turn_id):
        go.wait(60)      # 主线程放行才结束；CI 机器卡顿时不能自己先超时
        seen.append((ctx.app_session, turn_id))
    monkeypatch.setattr(checkpoints, "finish_turn", finish_turn)
    a_sid = _sid(c)
    c.send("甲")
    a, turn = c._session, c._turn_id
    assert a.progress.wait(5)
    c.newSession()
    a.gate.set()
    assert _pump(lambda: a_sid not in c._running_sids())
    assert not _pump(lambda: a_sid not in c._bg_rts, timeout=0.3)       # 界面已显示结束，运行时还留着
    assert not _item(c, a_sid)["running"]
    go.set()
    assert _pump(lambda: a_sid not in c._bg_rts)
    assert seen == [(a, turn)]
