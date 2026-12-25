# -*- coding: utf-8 -*-
"""聊天流渲染（主线程）：思考 / 正文 / 工具调用与结果 / 执行块、流式预览、回合结束收尾。"""

import json
import re
import time
from PySide6.QtCore import QTimer, Slot
from houdini_agent.utils.app_dirs import display
from ..controller_shared import fmt_duration


class ControllerTranscriptMixin:
    # 信号与属性声明在 Controller 上（Qt 要求在 QObject 类里）

    @Slot(str)
    def _ui_image(self, data_uri):
        self._blocks.append({"kind": "image", "src": self._externalize_image(data_uri)})
        self._flush()

    @Slot(str)
    def _ui_status(self, phase):
        if phase != self._status_phase:
            self._status_phase = phase
            self.statusChanged.emit()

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

    @staticmethod
    def _short_val(v, n=28):
        s = str(v)
        return s if len(s) <= n else s[:n - 1] + "…"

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
        self._ctx_live = 0         # 历史已写回，改由锚点计算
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
            self._sub_note_result(err)
        elif self._plan_revision_mode:
            self._plan_revision_mode = False
            self.toast.emit("未收到修订后的计划，请换一种修改要求再试")
        if not err and not stopped:
            self._sub_note_result("")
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
        # 本轮结束后，若有已完成的后台任务结果在排队（可能等的正是这个会话），再投递一次
        if self._meshy_bg_feedback:
            QTimer.singleShot(0, self._flush_bg_feedback)
        # 长任务 / 后台会话完成：桌面托盘通知 + 侧栏标记
        sess = self._rt_session()
        title = (sess or {}).get("title") or "Houdini Agent"
        try:
            elapsed = time.monotonic() - getattr(self, "_t0", time.monotonic())
            if (elapsed >= 8.0 or not foreground) and not err and not stopped:
                self.desktopNotify.emit(title, self.tr("任务已完成（用时 %s）") % fmt_duration(elapsed, self._lang))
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
