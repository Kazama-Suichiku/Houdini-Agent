# -*- coding: utf-8 -*-
"""一轮对话的生命周期：发送 / 停止、起跑与状态重置、工作线程、工具执行分发（含 Bridge 写入目标与 .hip 守卫）。"""

import json
import os
import threading
import time
import uuid
from PySide6.QtCore import Slot
from houdini_agent.utils import model_catalog as catalog
from ...bridge import lanes as _lanes
from ...bridge.client import BridgeBusyError
from ..agent_session import MSG_ID, BaseAgentSession
from ..controller_shared import (
    _app_tools, _BRIDGE_LOST_MSG, _is_readonly_tool, _meshy, BlockModel, CONFIRM_TOOLS,
    CONTEXT_LIMITS, MESHY_BATCH_TOOLS, MESHY_LOCAL_TOOLS, MESHY_NETWORK_TOOLS, MESHY_VISION_TOOLS,
    PLAN_TOOL_ASK_QUESTION, PLAN_TOOL_CREATE, PLAN_TOOL_UPDATE_STEP, PROVIDER_LABELS,
)


class ControllerRunMixin:
    # 信号与属性声明在 Controller 上（Qt 要求在 QObject 类里）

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
        if not self._provider and self._session:
            self.toast.emit(self.tr("请先选择模型供应商"))
            self.openModelsSettings.emit()
            return False
        if self._sub_kind() and self._session and not self._sub_logged_in():
            self.toast.emit(self.tr("请先登录 %s" % PROVIDER_LABELS.get(self._provider, "")))
            self._sub_dialog_provider = self._provider
            self.openSubscriptionDialog.emit()
            return False
        # name the session from its first user message
        sess = self._rt_session()
        if sess is not None and sess["title"] == "新对话":
            self._title_start(sess, text)
        supports_vision = self._current_model_supports_vision()
        attached = (attachments or self._take_attachments())[0]
        # 记下最近一次附带的图片(data URI)，供 meshy_image_to_image 做图生图时引用。
        # 只在【本轮确实有附图】时更新——这样"先传图、下一轮再说改图"也能拿到图。
        if attached:
            self._last_attached_images = ["data:%s;base64,%s" % (mt, b64) for (b64, mt) in attached]
        images = attached if supports_vision else []
        if attached and not supports_vision:
            self.toast.emit("当前模型不支持图片输入，本次只发送文本（但图片仍可用于 Meshy 图生图）")
        msg_id = uuid.uuid4().hex[:12]      # 历史里对应的那条消息带同一个编号（agent_session.MSG_ID）
        payload = {"text": text, "ts": time.time(), "uid": msg_id}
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
            self._start_run(run_prompt, tools=self._planning_tools(), max_iter=20, images=images, msg_id=msg_id)
        elif self._session and self._mode == "Ask":
            # Ask = read-only: restrict to non-mutating tools
            self._plan_phase = "idle"
            self._start_run(run_prompt, tools=self._ask_tools(), max_iter=15, images=images, msg_id=msg_id)
        else:
            self._plan_phase = "idle"
            self._start_run(run_prompt, tools=None, max_iter=None, images=images, msg_id=msg_id)
        return True

    def _start_run(self, user_text, tools, max_iter, images=None, msg_id=""):
        self._bm = BlockModel()
        # hip：这条回复操作的场景；里面的节点路径点击时按它定位（换了场景会先问要不要打开它）
        self._ai_row = self._model.append({"type": "ai", "payload": {"bm": self._bm, "ts": time.time(),
                                                                     "hip": self.app_active_hip()}})
        self._reset_run_state()
        self._turn_id = uuid.uuid4().hex[:10]   # 检查点按轮次去重
        self._turn_guard = {"nudges": 0, "stop_blocks": 0}
        self._t0 = time.monotonic()
        self._video_turn_start()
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
            effort = self._current_effort()
            self._session.client.set_reasoning("" if effort == catalog.EFFORT_AUTO else effort)
        except Exception as e:
            print("[controller] set reasoning failed:", e)
        self._check_context_limits()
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
        # 停止标记在起跑前清掉：线程起来之后按的停止，不管进行到哪一步都算数
        self._session.client.reset_stop()
        rt = self._cur_rt()
        rt.pending += 1         # 线程退出（含结束快照）前，运行时不回收、不改作他用；_on_worker_exit 放开
        threading.Thread(
            target=self._run_in,
            args=(rt, self._worker_thread, user_text, self._model_name, prov_arg, self._mode, tools, max_iter,
                  images, supports_vision, ctx_limit, initial_ctx, state_ctx, msg_id),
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
        self._ctx_live = 0         # 本轮最近一次请求后的真实上下文 token 数（回合中历史还没写回）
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

    # ---- worker thread ----
    def _worker_thread(self, *args):
        try:
            self._worker(*args)
        finally:
            self._sigWorkerExit.emit()

    def _on_worker_exit(self):
        rt = self._cur_rt()
        rt.pending -= 1
        self._maybe_retire(rt)

    def _worker(self, text, model, provider, mode, tools, max_iter, images=None,
                supports_vision=False, context_limit=None,
                initial_actual_tokens=0, state_context="", msg_id=""):
        turn_id = getattr(self, "_turn_id", "") or "na"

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
            if isinstance(r, dict) and (ok or r.get("_ue_changes")):    # 出错的 ue_execute_python 也可能已经建了 actor
                self._emit_node_ops(n, r, a)
            if ok and isinstance(r, dict):
                img = r.get("_viewport_image")
                if img:
                    mt = r.get("_image_media_type", "image/jpeg")
                    self._sigImage.emit("data:%s;base64,%s" % (mt, img))
                # 导出 / 渲染出的视频、帧序列：对话里直接显示预览
                self._video_scan(n, a, r)

        def cb_usage(rec):
            self._add_call_usage(rec)
            self._sigUsage.emit()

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
            from ...core import config_hooks as _ch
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
            # 已连接的软件（Houdini / UE…）：告诉模型，并把连上的插件软件的常用工具直接放进工具列表
            self._apps_turn_start()
            # 场景面板：读当前 .hip 的面板，概况附在本轮用户消息后；重置本轮的同步记录
            self._panels_turn_start()
            if self._stop_requested():
                # 还没向模型发请求就按了停止：不发；消息照样记进历史，下一轮模型知道有过这条
                self._session.history.append({
                    "role": "user", **({MSG_ID: msg_id} if msg_id else {}),
                    "content": BaseAgentSession._build_content(text + "\n\n[用户在开始处理之前停止了这条请求]", images)})
                self._sigDone.emit("", True)
                return
            self._session.last_recalled = 0
            result = self._session.run(
                text, model, provider, mode,
                {"on_content": cb_content, "on_thinking": cb_think,
                 "on_tool_call": cb_tool_call, "on_tool_result": cb_tool_result,
                 "on_tool_args_delta": cb_args_delta,
                 "on_iteration_start": lambda i: self._sigStatus.emit("generating"),
                 "on_compaction": cb_compaction,
                 "on_usage": cb_usage,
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
                state_context=state_context, msg_id=msg_id,
            )
            _n_rec = int(getattr(self._session, "last_recalled", 0) or 0)
            if _n_rec:
                self.toast.emit(self.tr("本轮调取了 %d 条相关记忆") % _n_rec)
            if isinstance(result, dict) and not result.get("ok", True):
                err = str(result.get("error") or result.get("final_content") or "AI request failed")
                self._log_external("Worker result error: " + err[:1000])
                self._update_ctx_anchor(result.get("call_records"))
                # 停止不是错误：单独传递，UI 走中性提示而非红色错误块
                self._sigDone.emit("" if result.get("stopped") else err,
                                   bool(result.get("stopped")))
                return
            if isinstance(result, dict):
                self._update_ctx_anchor(result.get("call_records"))
            self._sigDone.emit("", False)
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            print(tb)
            self._log_external("Worker exception: %s\n%s" % (e, tb))
            self._sigDone.emit(str(e), False)
        finally:
            self._finish_turn_checkpoint(turn_id)

    def _finish_turn_checkpoint(self, turn_id):
        """本轮有未快照的场景改动时，存最终进度快照（不覆盖用户 .hip）。在 worker 线程里、
        _sigDone 之后做：界面已经显示结束，存多久都不卡；轮次号在结束前取（新一轮可能已经开始）。"""
        try:
            from ...core.app_tools import checkpoints as _cp
            _cp.finish_turn(self, turn_id)
        except Exception as e:
            print("[checkpoints] finish_turn:", e)

    # ---- tool executor (called by AIClient on the worker thread) ----
    _CONNECTION_TOOLS = frozenset({
        "check_houdini_connection", "repair_houdini_connection",
        "list_houdini_instances", "switch_houdini_instance",
        "run_in_houdini_instance", "transfer_nodes_between_instances",
    })

    def _dispatch_ui_local_tool(self, tool_name, kwargs):
        """统一分派 UI 本地工具（不经过 Houdini/Bridge/网络）。未命中返回 None。"""
        # skill 是 Markdown 文件，app 侧直接读——只开 UE、没连 Houdini 时也能用
        if tool_name in ("list_skills", "run_skill"):
            return self._dispatch_skill_tool(tool_name, kwargs)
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
                from ...core import config_hooks as _ch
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
                from ...core import tool_observability as _obs
                _obs.record(tool_name, False, (time.monotonic() - _t0) * 1000.0, str(e))
            except Exception:
                pass
            raise
        try:
            from ...core import tool_observability as _obs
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
                from ...core import config_hooks as _ch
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

        # 启动软件（打开 Houdini / UE、新建并打开 UE 工程）：不管是否开着「每步确认」，都先出卡片让用户点
        from ...core import apps as _apps
        launch = _apps.launch_card(tool_name, kwargs, getattr(self, "_lang", "zh"))
        if launch is not None:
            ok = self._await_confirm(tool_name, kwargs, launch=launch)
            if ok is None:
                return {"success": False, "error": self._card_timeout_text("没有打开软件")}
            if not ok:
                return {"success": False, "error": "用户没有同意打开软件。不要再次尝试启动；告诉用户可以自己打开后再继续。"}
        # per-tool approval (confirm mode; respects session-level allowlist)
        elif (self._confirm_mode
                and (tool_name in CONFIRM_TOOLS or tool_name in _app_tools.confirm_names())
                and tool_name not in getattr(self, "_session_allowed_tools", ())
                and not self._is_memory_write(tool_name, kwargs)):
            ok = self._await_confirm(tool_name, kwargs)
            if ok is None:
                return {"success": False, "error": self._card_timeout_text("操作没有执行")}
            if not ok:
                return {"success": False, "error": "用户取消了该操作"}

        # 场景检查点：本轮第一个改场景的工具执行前自动存档（确认门之后——被取消的不存）
        try:
            from ...core.app_tools import checkpoints as _cp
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
                    from ...core import task_ledger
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
            from ...core.app_tools import checkpoints as _cp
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
