# -*- coding: utf-8 -*-
"""上下文用量：token 统计与锚点、上下文估算 / 分解、上下文条文本、手动 / 自动压缩。"""

import copy
import json
import threading
import time
from PySide6.QtCore import Slot
from ..agent_session import carry_msg_ids, without_msg_ids
from ..controller_shared import BlockModel, tool_bucket
from houdini_agent.utils.ai_client_context import AIClientContextMixin as _Ctx

_threshold = _Ctx._compaction_threshold      # 和后端同一个函数（含用户设定的压缩时机），界面上的数和实际触发点一致


class ControllerContextMixin:
    # 信号与属性声明在 Controller 上（Qt 要求在 QObject 类里）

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

        hist = copy.deepcopy(self._session.history)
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
        self._opt_rt, self._opt_hist = self._cur_rt(), hist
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
                    without_msg_ids(hist),
                    context_limit=ctx_limit,
                    model=model,
                    provider=prov_arg,
                    supports_vision=supports_vision,
                    tools=tools,
                    use_llm=True,
                    state_context=state_ctx,
                    system_prompt=sys_prompt,
                )
                payload = {"ok": True, "history": new_hist, "stats": stats}
            except Exception as e:
                payload = {"ok": False, "error": str(e)}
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
            from ...core import task_ledger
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
            if state == "done" and blk["after_tokens"]:
                self._ctx_live = blk["after_tokens"]
                self._refresh_tokens()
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
        self._opt_block = self._opt_bm = self._opt_rt = self._opt_hist = None
        if self._status_phase == "compacting" and not self._running:
            self._ui_status("")

    def _on_optimize_done(self, raw):
        self._optimizing = False
        try:
            data = json.loads(raw)
        except Exception:
            data = {"ok": False, "error": "结果无法解析"}
        rt = self._opt_rt
        if rt is not None and rt.alive:
            self._run_in(rt, self._apply_optimized, data)
        else:
            self._opt_block = self._opt_bm = self._opt_rt = self._opt_hist = None

    def _apply_optimized(self, data):
        """在发起压缩的会话运行时里收尾：历史还是压缩时的那份才换上结果。"""
        if not data.get("ok"):
            self._finish_opt_block("failed", {"reason": str(data.get("error") or "")})
            return
        # 压缩期间对话有了新消息 / 回退过 / 换成了别的会话：结果对不上现在的历史，丢弃
        shown = any((it.get("payload") or {}).get("bm") is self._opt_bm for it in self._model._items)
        if self._running or not self._session or not shown or self._session.history != self._opt_hist:
            self._finish_opt_block("failed", {"reason": "会话已切换或已有新请求，结果已丢弃"})
            return
        stats = data.get("stats") or {}
        # 将手动压缩的 LLM 摘要 token 计入会话统计
        u = stats.get("usage")
        if isinstance(u, dict) and u:
            self._add_usage(u)
        if not stats.get("compressed"):
            self._finish_opt_block("failed", {"reason": str(stats.get("reason") or "没有可压缩的内容")})
            return
        self._session.history = carry_msg_ids(self._opt_hist, data.get("history") or [])
        self._ctx_anchor = None     # 真实用量对应的是压缩前的 history
        (self._rt_session() or {}).setdefault("usage", {}).pop("ctx", None)
        self._finish_opt_block("done", {"before_tokens": stats.get("before_tokens", 0),
                                        "after_tokens": stats.get("after_tokens", 0)})
        self._refresh_tokens()
        self._snapshot_active()
        self._save_all()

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
            "until_compact": max(0, int(bd.get("compaction_at", _threshold(ctx_limit))) - ctx_used),
        }

    def _add_usage(self, u):
        """把一次模型调用的用量累加进会话统计。"""
        s = self._token_stats
        s["input"] += u.get("prompt_tokens", 0)
        s["output"] += u.get("completion_tokens", 0)
        s["reasoning"] += u.get("reasoning_tokens", 0)
        s["cache_read"] += u.get("cache_hit_tokens", 0)
        s["cache_write"] += u.get("cache_write_tokens", 0)
        s["cache_miss"] += u.get("cache_miss_tokens", 0)
        s["total"] += u.get("total_tokens", 0)
        s["requests"] += 1

    def _add_call_usage(self, rec):
        """回合中每次模型调用一返回就入账（worker 线程）：长回合里用量跟着走，不等整轮结束。"""
        self._call_records.append(rec)
        self._add_usage({
            "prompt_tokens": rec["input_tokens"], "completion_tokens": rec["output_tokens"],
            "reasoning_tokens": rec["reasoning_tokens"], "cache_hit_tokens": rec["cache_hit"],
            "cache_write_tokens": rec["cache_write"], "cache_miss_tokens": rec["cache_miss"],
            "total_tokens": rec["total_tokens"]})
        if rec["input_tokens"] and not rec.get("is_compaction"):
            self._ctx_live = self._record_ctx_tokens(rec)

    @staticmethod
    def _record_ctx_tokens(rec):
        """一次请求之后的上下文大小：全部输入 + 回复（推理 token 不回传，扣掉）。"""
        out = int(rec.get("output_tokens") or 0)
        reason = int(rec.get("reasoning_tokens") or 0)
        if 0 < reason <= out:
            out -= reason
        return int(rec["input_tokens"]) + out

    def _update_ctx_anchor(self, recs):
        """用本轮最后一次 API 调用的真实用量锚定上下文占用：
        模型实际看到的全部输入（系统提示/工具定义/历史/本轮工具结果）加上它的回复，
        就是此刻 history 的真实 token 数。"""
        last = None
        for r in reversed(recs or []):
            if isinstance(r, dict) and r.get("input_tokens") and not r.get("is_compaction"):
                last = r
                break
        if not last or not self._session or not self._sessions:
            return
        anchor = {"tokens": self._record_ctx_tokens(last),
                  "hist_len": len(getattr(self._session, "history", []) or [])}
        self._ctx_anchor = anchor
        sess = self._rt_session()
        if sess is not None:
            sess.setdefault("usage", {})["ctx"] = anchor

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
        return self._ctx_live or self._history_ctx()

    def _history_ctx(self):
        """已写回历史的部分有多大（回合进行中 = 本轮开始时的上下文）。"""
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
        anchored = self._history_ctx()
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

        # 回合进行中：本轮新增的工具调用 / 结果还没写回历史，真实计量多出来的都是消息
        if self._ctx_live:
            fixed = sys_tok + systools_tok + mcp_tok + plugin_tok + skills_tok + mem_tok
            msgs_tok = max(0, int(self._ctx_live) - fixed)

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
            # 自动压缩真实触发点（后端 _compaction_threshold，含用户设定的时机）——
            # UI footer 用它算"还剩多少触发压缩"，而不是 limit-buffer（那会
            # 把 850k 的阈值误显示成 902.5k）。
            "compaction_at": _threshold(limit),
            "n_system_tools": len(sys_tools),
            "n_mcp_tools": len(mcp_tools),
            "n_plugin_tools": len(plugin_tools),
            "n_plugin_available": sum(1 for n in (getattr(self._session, "deferred_tools", None) or {})
                                      if tool_bucket(n) == "plugin"),
            "n_skills": n_skills,
            "n_memory": n_mem,
        }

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
