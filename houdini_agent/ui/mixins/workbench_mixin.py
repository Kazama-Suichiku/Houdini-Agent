# -*- coding: utf-8 -*-
"""
Workbench Mixin — Claude-Desktop / Claude-Code parity capabilities for Controller:
  1. Message actions: Copy Markdown, Edit & Resend, Fork from any message,
     Checkpoint Rewind (with optional Houdini scene Undo), Regenerate, Continue, Rating
  3. Granular 3-way tool permissions: Allow Once / Allow for Session / Deny
  4. Prompt Queue & Steer: queue prompts while Agent is running, or interrupt & steer
  5. Projects / .hip Workspace Binding: per-project custom instructions & directory auto-matching
  6. Config & Template Bundle Export/Import (.json, secret-free team sharing)
  7. Scheduled / Watch Tasks (值班): recurring Houdini/Meshy/Prompt checks with desktop notifications
  8. Command Palette (Ctrl+K): unified fuzzy search over Commands, Sessions, Models, Projects, Nodes
  9. Voice Dictation: triggers native Windows Voice Typing (Win+H) into focused composer
"""

import base64
import copy
import json
import mimetypes
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

from PySide6.QtCore import QTimer, Slot

from houdini_agent.utils.ai_client_context import AIClientContextMixin as _Ctx
from ..agent_session import MSG_ID, content_text


class ControllerWorkbenchMixin:
    """Modular workbench capabilities mixed into Controller."""

    def _init_workbench(self):
        self._session_allowed_tools = set()
        # 运行中的消息（对齐 Claude 桌面端）：
        #   _steer_queue    Enter 发出、等模型下一步读取的消息 [{"id","text"}]，显示在对话末尾
        #   _queued_prompts Ctrl+Enter 排到之后的消息 [{"id","text"}]，显示在输入框上方，本轮结束后逐条发送
        self._queued_prompts = []
        self._steer_queue = []
        self._projects = []               # [{"id", "name", "root_dir", "instructions"}]
        self._active_project_id = ""
        self._watch_tasks = []            # [{"id", "name", "kind", "interval_min", "prompt", "enabled", "last_run", "last_status"}]
        self._load_projects()
        self._load_watch_tasks()
        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(30_000)
        self._watch_timer.timeout.connect(self._watch_tick)
        self._watch_timer.start()

    def _workbench_dir(self):
        if self._cache_dir is not None:
            return self._cache_dir.parent
        return None

    # =========================================================================
    # 1. Message Actions, Checkpoints & Feedback
    # =========================================================================
    def _extract_row_markdown(self, row_idx):
        items = self._model._items
        if row_idx < 0 or row_idx >= len(items):
            return ""
        it = items[row_idx]
        rtype = it.get("type")
        pay = it.get("payload") or {}
        if rtype == "user":
            return str(pay.get("text") or "")
        if rtype == "plan":
            lines = ["# " + str(pay.get("title") or "Plan")]
            for i, st in enumerate(pay.get("steps") or [], 1):
                if isinstance(st, dict):
                    lines.append("%d. %s" % (i, st.get("title") or st.get("description") or ""))
            return "\n".join(lines)
        if rtype == "ai":
            bm = pay.get("bm")
            blocks = bm.to_list() if bm else (pay.get("blocks") or [])
            parts = []
            for b in blocks:
                if not isinstance(b, dict):
                    continue
                k = b.get("kind")
                if k == "prose":
                    # md 为原文；更早保存的会话只有 html，剥标签还原成文本
                    raw = b.get("md") or b.get("text") or ""
                    if "<" in raw and ">" in raw:
                        import re as _re
                        raw = _re.sub(r"<br\s*/?>", "\n", raw)
                        raw = _re.sub(r"</p>\s*<p[^>]*>", "\n\n", raw)
                        raw = _re.sub(r"<[^>]+>", "", raw)
                    parts.append(raw.strip())
                elif k == "code":
                    lang = b.get("lang") or ""
                    parts.append("```%s\n%s\n```" % (lang, b.get("code") or ""))
            return "\n\n".join(p for p in parts if p)
        return ""

    @Slot(int, result=bool)
    def copyMessageMarkdown(self, row_idx):
        md = self._extract_row_markdown(row_idx)
        if not md:
            return False
        ok = self.copyToClipboard(md)
        if ok:
            self.toast.emit(self.tr("已复制消息内容"))
        return ok

    def _collect_op_ids_from_row(self, start_row):
        op_ids = []
        for it in self._model._items[max(0, start_row):]:
            if it.get("type") != "ai":
                continue
            pay = it.get("payload") or {}
            bm = pay.get("bm")
            blocks = bm.to_list() if bm else (pay.get("blocks") or [])
            for b in blocks:
                if not isinstance(b, dict):
                    continue
                if b.get("kind") == "nodeop" and b.get("opId"):
                    op_ids.append(str(b["opId"]))
                elif b.get("kind") == "nodeop_group":
                    for op in (b.get("ops") or []):
                        if isinstance(op, dict) and op.get("opId"):
                            op_ids.append(str(op["opId"]))
        return op_ids

    # ---- 对话行 → 历史位置 ----
    # 历史里的 user 消息不都是用户发的（运行中补充、截图、系统提醒、压缩摘要），条数对不上界面上的用户消息，
    # 所以按编号（agent_session.MSG_ID）定位；没有编号的消息（较早保存的会话）按文字对。
    @staticmethod
    def _match_user_rows(hist, rows):
        """用户消息行号 → 它在历史里的下标；被压缩掉或没进过历史的不在结果里。"""
        by_id = {m[MSG_ID]: i for i, m in enumerate(hist) if m.get(MSG_ID)}
        pos, hi = {}, len(hist)
        for r in range(len(rows) - 1, -1, -1):
            if rows[r].get("type") != "user":
                continue
            pay = rows[r].get("payload") or {}
            at, text = None, str(pay.get("text") or "").strip()
            if pay.get("uid"):
                at = by_id.get(pay["uid"])
            elif text:
                for k in range(hi - 1, -1, -1):
                    if hist[k].get("role") != "user" or hist[k].get(MSG_ID):
                        continue
                    got = content_text(hist[k].get("content"))
                    # 发给模型的内容 = [项目说明] + 原文 + [system-reminder]，以空行隔开
                    if "\n\n%s\n\n" % text in "\n\n%s\n\n" % got or got.startswith(text + "\n["):
                        at = k
                        break
            if at is not None:
                pos[r] = hi = at
        return pos

    @staticmethod
    def _summary_end(hist):
        """压缩摘要（含承接它的那条 assistant）之后的下标；没压缩过为 0。"""
        head = _Ctx._SUMMARY_HEADER.split("\n", 1)[0]
        ack = _Ctx._make_summary_messages("", None)[1]["content"]
        for i in range(len(hist) - 1, -1, -1):
            if hist[i].get("role") == "user" and content_text(hist[i].get("content")).startswith(head):
                return i + 2 if i + 1 < len(hist) and hist[i + 1].get("content") == ack else i + 1
        return 0

    @classmethod
    def _history_cut(cls, hist, rows, start):
        """丢掉 rows[start:] 时历史应保留的长度。宁可多丢，不能把已丢弃的回复留给模型。"""
        if start >= len(rows):
            return len(hist)
        pos = cls._match_user_rows(hist, rows)
        users = [i for i, r in enumerate(rows) if r.get("type") == "user"]
        if rows[start].get("type") != "user" and start - 1 in pos:
            return pos[start - 1] + 1           # 只留提问，丢掉对它的回复
        later = [i for i in users if i >= start]
        earlier = [i for i in users if i < start]
        if not later:
            # 丢掉最后一条提问的回复，而提问本身已并进摘要：摘要之后剩下的就是那条回复
            merged = start - 1 in users and not any(i in pos for i in users)
            return (cls._summary_end(hist) if merged else 0) or len(hist)
        if later[0] in pos:
            return pos[later[0]]
        if not earlier:
            return 0
        known = [i for i in earlier if i in pos]
        if not known and cls._summary_end(hist):
            return cls._summary_end(hist)       # 那条消息已并进摘要：摘要之后剩下的都在它后面
        if known and (rows[later[0]].get("payload") or {}).get("uid"):
            # 前面的消息都在、唯独没有它：它没进过历史（被 hook 拦下）
            return next((pos[i] for i in later if i in pos), len(hist))
        # 没有编号、文字也对不上：从最后一条对得上的消息往后数
        at = pos[known[-1]] + 1 if known else 0
        skip = len([i for i in earlier if not known or i > known[-1]])
        for k in range(at, len(hist)):
            text = content_text(hist[k].get("content")) if hist[k].get("role") == "user" else ""
            if text and not text.startswith("["):       # 方括号开头的是程序插进去的消息
                if not skip:
                    return k
                skip -= 1
        return len(hist)

    @Slot(int, bool)
    def rewindToRow(self, row_idx, revert_scene=True):
        """检查点时光倒流：将对话回退到 row_idx 之前，并可选同步撤销该位置之后的所有 Houdini 节点操作。"""
        if self._running:
            self.toast.emit(self.tr("当前正在运行，请先停止后再回退"))
            return
        items = self._model._items
        if row_idx < 0 or row_idx >= len(items):
            return
        reverted = 0
        if revert_scene:
            op_ids = self._collect_op_ids_from_row(row_idx)
            for oid in reversed(op_ids):
                try:
                    if oid in self._op_ctx and self.undoNodeOp(oid):
                        reverted += 1
                except Exception:
                    pass
        rows = self._serialize_rows()
        keep_rows = rows[:row_idx]
        if self._session:
            hist = self._session.history
            self._session.history = copy.deepcopy(hist[:self._history_cut(hist, rows, row_idx)])
        if self._sessions:
            self._sessions[self._active]["rows"] = keep_rows
            self._sessions[self._active]["history"] = copy.deepcopy(self._session.history) if self._session else []
            self._sessions[self._active]["updated"] = time.time()
        self._load_active()
        self.sessionsChanged.emit()
        self._save_all()
        if reverted > 0:
            self.toast.emit(self.tr("已回退检查点并撤销 %d 项场景变更") % reverted)
        else:
            self.toast.emit(self.tr("已回退到该检查点"))

    @Slot(int, str)
    def editAndResend(self, row_idx, new_text):
        """编辑历史用户消息并重新发送（自动回退到该条之前）。"""
        new_text = (new_text or "").strip()
        if not new_text:
            return
        if self._running:
            self.toast.emit(self.tr("当前正在运行，请先停止后再编辑重发"))
            return
        self._resend_from(row_idx, new_text)

    def _resend_from(self, row_idx, text):
        """回退到这条用户消息之前，把 text 连同它原来附的图片重新发出；发不出去就放回输入框。"""
        items = self._model._items
        if not (0 <= row_idx < len(items)):
            return
        att = self._row_attachments(items[row_idx].get("payload") or {})
        self.rewindToRow(row_idx, False)
        if not self._send(text, att):
            self._restore_attachments({"images": att[0], "thumbs": att[1]})
            self.prefillComposer.emit(text)

    def _row_attachments(self, payload):
        """用户消息行里的图片（缓存目录的 file:/// 地址，或没能落盘的 data URI）→ ((b64, mt) 列表, 缩略图列表)。"""
        imgs = []
        srcs = payload.get("images") or []
        for src in srcs:
            try:
                if src.startswith("data:"):
                    head, b64 = src.split(",", 1)
                    imgs.append((b64, head[5:].split(";", 1)[0]))
                else:
                    p = Path(url2pathname(urlparse(src).path))
                    imgs.append((base64.b64encode(p.read_bytes()).decode("ascii"),
                                 mimetypes.guess_type(p.name)[0] or "image/png"))
            except (OSError, ValueError) as e:
                print("[controller] 读取附图失败:", e)
        if len(imgs) < len(srcs):
            self.toast.emit(self.tr("有附图已不在磁盘上，没有随消息重发"))
        return imgs, ["data:%s;base64,%s" % (mt, b64) for b64, mt in imgs]

    @Slot(int)
    def forkFromRow(self, row_idx):
        """从指定消息行分叉出一条新会话分支（Claude Code 风格）。"""
        if self._running:
            self.toast.emit(self.tr("当前正在运行，不能分叉会话"))
            return
        items = self._model._items
        if row_idx < 0 or row_idx >= len(items):
            self.forkSession(self._active)
            return
        self._snapshot_active()
        src = self._sessions[self._active]
        cut_rows = copy.deepcopy(src.get("rows", [])[:row_idx + 1])
        full_hist = copy.deepcopy(src.get("history", []))
        cut_h = self._history_cut(full_hist, src.get("rows", []), row_idx + 1)
        base_title = src.get("title") or "新对话"
        fork_title = base_title if base_title.endswith("(fork)") else (base_title + " (fork)")
        fork_sess = {
            "id": uuid.uuid4().hex[:8],
            "title": fork_title,
            "rows": cut_rows,
            "history": full_hist[:cut_h],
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
        self.toast.emit(self.tr("已从此处分叉会话"))

    @Slot(int)
    def regenerateFromRow(self, row_idx):
        """重新生成指定 AI 回复（找到它前面最近的用户消息并重发）。"""
        if self._running:
            self.toast.emit(self.tr("当前正在运行，请先停止"))
            return
        items = self._model._items
        user_idx = -1
        for i in range(min(row_idx, len(items) - 1), -1, -1):
            if items[i].get("type") == "user":
                user_idx = i
                break
        if user_idx < 0:
            return
        prompt = str((items[user_idx].get("payload") or {}).get("text") or "").strip()
        if not prompt:
            return
        self._resend_from(user_idx, prompt)

    @Slot()
    def continueResponse(self):
        if self._running:
            return
        self.send(self.tr("请继续刚才未完成的内容"))

    @Slot(int, bool)
    def rateMessage(self, row_idx, positive):
        """点赞/点踩：评分写进该消息行（msg.rated），会话切换/重启后高亮状态不丢。"""
        # persist on the row so the UI shows the remembered state after reload
        try:
            items = self._model._items
            if 0 <= row_idx < len(items):
                items[row_idx].setdefault("payload", {})["rated"] = 1 if positive else -1
        except Exception:
            pass
        self.toast.emit(self.tr("已记录正面反馈，谢谢！") if positive else self.tr("已记录改进反馈"))

    # =========================================================================
    # 3. Granular 3-Way Tool Permissions
    # =========================================================================
    @Slot(str, str)
    def resolveConfirmSession(self, cid, tool_name):
        """本会话始终允许该类工具，不再重复弹窗确认。"""
        live = cid in self._interactive
        self.resolveConfirm(cid, True)
        if live and tool_name:          # 卡片已失效时这次点击不算授权
            self._session_allowed_tools.add(str(tool_name))
            self.confirmModeChanged.emit()
            self.toast.emit(self.tr("本会话已始终允许：") + str(tool_name))

    @Slot(result="QVariantList")
    def sessionAllowedTools(self):
        return sorted(self._session_allowed_tools)

    @Slot()
    def clearSessionAllowedTools(self):
        self._session_allowed_tools.clear()
        self.confirmModeChanged.emit()
        self.toast.emit(self.tr("已重置本会话工具白名单"))

    # =========================================================================
    # 4. Messages sent while the agent is running (Claude desktop semantics)
    # =========================================================================
    def _new_msg(self, text, attachments=None):
        import uuid
        imgs, thumbs = attachments or ([], [])
        return {"id": uuid.uuid4().hex[:10], "text": text, "images": list(imgs), "thumbs": list(thumbs)}

    @staticmethod
    def _msg_view(m):
        """给页面看的部分：不带原图 base64，只带缩略图。"""
        return {"id": m["id"], "text": m["text"], "thumbs": list(m.get("thumbs") or [])}

    def _send_msg(self, m, at=0):
        """把一条排队 / 未读消息作为新一轮发出（用它自己带的图片，不动输入框）。
        发不出去（没选供应商 / 订阅没登录）就放回队列的第 at 位。"""
        if not self._send(m["text"], (m.get("images") or [], m.get("thumbs") or [])):
            self._queued_prompts.insert(at, m)
            self.queueChanged.emit()

    def _queue_index(self, mid):
        for i, m in enumerate(self._queued_prompts):
            if m["id"] == mid:
                return i
        return -1

    @Slot(str)
    def enqueuePrompt(self, text):
        """Ctrl+Enter：排到之后。本轮结束后作为新一轮依次发送。"""
        t = (text or "").strip()
        if t:
            self._queued_prompts.append(self._new_msg(t, self._take_attachments()))
            self.queueChanged.emit()

    @Slot(result="QVariantList")
    def queuedPrompts(self):
        return [self._msg_view(m) for m in self._queued_prompts]

    @Slot(result="QVariantList")
    def pendingSteers(self):
        return [self._msg_view(m) for m in self._steer_queue]

    @Slot(str)
    def removeQueuedPrompt(self, mid):
        i = self._queue_index(mid)
        if i >= 0:
            del self._queued_prompts[i]
            self.queueChanged.emit()

    @Slot()
    def clearQueuedPrompts(self):
        if self._queued_prompts:
            self._queued_prompts = []
            self.queueChanged.emit()

    @Slot(str, int)
    def moveQueuedPrompt(self, mid, to):
        i = self._queue_index(mid)
        if i < 0:
            return
        m = self._queued_prompts.pop(i)
        to = max(0, min(int(to), len(self._queued_prompts)))
        self._queued_prompts.insert(to, m)
        self.queueChanged.emit()

    @Slot(str)
    def editQueuedPrompt(self, mid):
        """在输入框中编辑：移出队列，文字放回输入框。"""
        i = self._queue_index(mid)
        if i < 0:
            return
        m = self._queued_prompts.pop(i)
        self.queueChanged.emit()
        self._restore_attachments(m)
        self.prefillComposer.emit(m["text"])

    @Slot(str)
    def sendQueuedNow(self, mid):
        """立即发送：运行中 → 模型下一步读取；空闲 → 作为新一轮发出。"""
        i = self._queue_index(mid)
        if i < 0:
            return
        m = self._queued_prompts.pop(i)
        self.queueChanged.emit()
        if self._running:
            self._steer_queue.append(m)
            self.queueChanged.emit()
        else:
            self._send_msg(m, i)

    @Slot(str)
    def recallSteer(self, mid):
        """收回一条模型还没读到的消息，文字放回输入框。"""
        for i, m in enumerate(self._steer_queue):
            if m["id"] == mid:
                del self._steer_queue[i]
                self.queueChanged.emit()
                self._restore_attachments(m)
                self.prefillComposer.emit(m["text"])
                return

    def _recall_all_steers(self):
        """Stop / Esc 先收回所有未读消息（放回输入框），返回是否收回了内容。"""
        if not self._steer_queue:
            return False
        msgs, self._steer_queue = self._steer_queue, []
        self.queueChanged.emit()
        for m in msgs:
            self._restore_attachments(m)
        self.prefillComposer.emit("\n".join(m["text"] for m in msgs))
        return True

    def _take_steer_inject(self):
        """agent loop 迭代边界调用（worker 线程）：取走全部未读消息，在对话里此刻的位置
        落成用户消息块，并合并为一条 user 消息交给模型。带图片时返回多模态内容列表。"""
        msgs = list(self._steer_queue)
        self._steer_queue = []
        if not msgs:
            return ""
        # 落块在主线程做；与之后的流式输出同走排队信号，顺序不乱
        self._sigSteered.emit([{"text": m["text"], "images": [
            self._externalize_image("data:%s;base64,%s" % (mt, b64)) for (b64, mt) in m.get("images") or []]}
            for m in msgs])
        text = msgs[0]["text"] if len(msgs) == 1 else "\n".join("- %s" % m["text"] for m in msgs)
        imgs = [im for m in msgs for im in (m.get("images") or [])]
        if not imgs:
            return text
        self._last_attached_images = ["data:%s;base64,%s" % (mt, b64) for (b64, mt) in imgs]
        if not self._current_model_supports_vision():
            return text
        return [{"type": "text", "text": text}] + [
            {"type": "image_url", "image_url": {"url": "data:%s;base64,%s" % (mt, b64)}} for (b64, mt) in imgs]

    def _ui_steered(self, items):
        """模型读到运行中消息（迭代边界，主线程）：此前的思考/工具组与正文固定在原位，
        消息作为用户气泡落在这里，之后的输出接在它下面。"""
        self._close_think()
        self._seal_answer()
        self._exec_block = None
        self._nodeop_group = None
        for it in items:
            blk = {"kind": "steer", "text": it["text"]}
            if it.get("images"):
                blk["images"] = list(it["images"])
            self._blocks.append(blk)
            self._log_chat("USER", it["text"])
        self._flush()
        self.queueChanged.emit()

    def _drain_next_queued(self):
        """一轮正常结束后：模型没来得及读的消息先发，然后是排队消息，一次一条。"""
        if self._running:
            return
        pending = self._steer_queue + self._queued_prompts
        if not pending:
            return
        nxt = pending[0]
        if self._steer_queue:
            self._steer_queue.pop(0)
        else:
            self._queued_prompts.pop(0)
        self.queueChanged.emit()
        self._later(80, lambda m=nxt: self._send_msg(m))   # 在这个会话的运行时里发（它可能已转入后台）

    # =========================================================================
    # 5. Projects / .hip Workspace Binding
    # =========================================================================
    def _projects_path(self):
        d = self._workbench_dir()
        return (d / "projects.json") if d is not None else None

    def _load_projects(self):
        p = self._projects_path()
        if not p or not p.exists():
            return
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                self._projects = [x for x in (d.get("projects") or []) if isinstance(x, dict)]
                self._active_project_id = str(d.get("active") or "")
        except Exception:
            pass

    def _save_projects(self):
        p = self._projects_path()
        if not p:
            return
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({
                "active": self._active_project_id,
                "projects": self._projects,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _matched_project_for_hip(self):
        hip_dir = ""
        for inst in (self._houdini_instances or []):
            if inst.get("active") and inst.get("hip_path"):
                try:
                    hip_dir = str(Path(inst["hip_path"]).parent).lower()
                except Exception:
                    hip_dir = ""
                break
        if not hip_dir:
            return None
        for prj in self._projects:
            rd = (prj.get("root_dir") or "").strip().lower()
            if rd and hip_dir.startswith(rd):
                return prj
        return None

    def _active_project_obj(self):
        if self._active_project_id:
            for prj in self._projects:
                if prj.get("id") == self._active_project_id:
                    return prj
        return self._matched_project_for_hip()

    def _active_project_instructions(self):
        prj = self._active_project_obj()
        if not prj:
            return ""
        ins = (prj.get("instructions") or "").strip()
        if not ins:
            return ""
        return "[Project Workspace: %s]\n%s" % (prj.get("name") or "Project", ins)

    @Slot(result="QVariantList")
    def projectItems(self):
        act = self._active_project_obj()
        act_id = act.get("id") if act else ""
        return [{
            "id": p.get("id") or "",
            "name": p.get("name") or "",
            "root_dir": p.get("root_dir") or "",
            "instructions": p.get("instructions") or "",
            "active": (p.get("id") == act_id),
        } for p in self._projects]

    @Slot(str, str, str, str)
    def saveProject(self, pid, name, root_dir, instructions):
        name = (name or "").strip()
        if not name:
            return
        pid = (pid or "").strip() or uuid.uuid4().hex[:8]
        entry = {
            "id": pid,
            "name": name,
            "root_dir": (root_dir or "").strip(),
            "instructions": (instructions or "").strip(),
        }
        updated = False
        for i, p in enumerate(self._projects):
            if p.get("id") == pid:
                self._projects[i] = entry
                updated = True
                break
        if not updated:
            self._projects.append(entry)
        self._active_project_id = pid
        self._save_projects()
        self.projectsChanged.emit()
        self.toast.emit(self.tr("已保存项目工作区：") + name)

    @Slot(str)
    def selectProject(self, pid):
        self._active_project_id = (pid or "").strip()
        self._save_projects()
        self.projectsChanged.emit()

    @Slot(str)
    def deleteProject(self, pid):
        self._projects = [p for p in self._projects if p.get("id") != pid]
        if self._active_project_id == pid:
            self._active_project_id = ""
        self._save_projects()
        self.projectsChanged.emit()

    # =========================================================================
    # 6. Config & Template Bundle Export / Import (Secret-Free Team Sharing)
    # =========================================================================
    @staticmethod
    def _local_path_from_url(url_or_path):
        s = str(url_or_path or "").strip()
        if s.startswith("file:///"):
            s = s[8:]
        elif s.startswith("file://"):
            s = s[7:]
        return s

    @Slot(str, result=bool)
    def exportConfigBundle(self, file_url):
        path_str = self._local_path_from_url(file_url)
        if not path_str:
            return False
        try:
            bundle = {
                "schema": "houdini-agent-bundle/v1",
                "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "appearance": {
                    "appTheme": self._app_theme,
                    "accentKey": self._accent_key,
                    "fontFamilyKey": self._font_family_key,
                    "densityKey": self._density_key,
                    "fontScale": self._font_scale,
                },
                "projects": list(self._projects or []),
                "watch_tasks": list(self._watch_tasks or []),
            }
            Path(path_str).write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
            self.toast.emit(self.tr("配置包已导出：") + Path(path_str).name)
            return True
        except Exception as e:
            self.toast.emit(self.tr("导出失败：") + str(e))
            return False

    @Slot(str, result=bool)
    def importConfigBundle(self, file_url):
        path_str = self._local_path_from_url(file_url)
        if not path_str or not Path(path_str).exists():
            return False
        try:
            bundle = json.loads(Path(path_str).read_text(encoding="utf-8"))
            if not isinstance(bundle, dict):
                raise ValueError("invalid bundle format")
            added_prj = added_watch = 0
            # Appearance
            app_cfg = bundle.get("appearance")
            if isinstance(app_cfg, dict):
                if app_cfg.get("appTheme"):
                    self.setAppTheme(str(app_cfg["appTheme"]))
                if app_cfg.get("accentKey"):
                    self.setAccentKey(str(app_cfg["accentKey"]))
                if app_cfg.get("fontFamilyKey"):
                    self.setFontFamilyKey(str(app_cfg["fontFamilyKey"]))
                if app_cfg.get("densityKey"):
                    self.setDensityKey(str(app_cfg["densityKey"]))
            # Projects (merge by id)
            existing_pids = {p.get("id") for p in self._projects}
            for prj in (bundle.get("projects") or []):
                if isinstance(prj, dict) and prj.get("name"):
                    pid = prj.get("id") or uuid.uuid4().hex[:8]
                    if pid not in existing_pids:
                        prj["id"] = pid
                        self._projects.append(prj)
                        existing_pids.add(pid)
                        added_prj += 1
            if added_prj > 0:
                self._save_projects()
                self.projectsChanged.emit()
            # Watch tasks (imported disabled by default for safety, matching Claude Desktop!)
            existing_wids = {w.get("id") for w in self._watch_tasks}
            for wt in (bundle.get("watch_tasks") or []):
                if isinstance(wt, dict) and wt.get("name"):
                    wid = wt.get("id") or uuid.uuid4().hex[:8]
                    if wid not in existing_wids:
                        wt = dict(wt)
                        wt["id"] = wid
                        wt["enabled"] = False
                        self._watch_tasks.append(wt)
                        existing_wids.add(wid)
                        added_watch += 1
            if added_watch > 0:
                self._save_watch_tasks()
                self.watchTasksChanged.emit()
            self.toast.emit(self.tr("导入成功：+%d 项目, +%d 值班任务") % (added_prj, added_watch))
            return True
        except Exception as e:
            self.toast.emit(self.tr("导入失败：") + str(e))
            return False

    # =========================================================================
    # 7. Scheduled / Watch Tasks (值班)
    # =========================================================================
    def _watch_path(self):
        d = self._workbench_dir()
        return (d / "watch_tasks.json") if d is not None else None

    def _load_watch_tasks(self):
        p = self._watch_path()
        if not p or not p.exists():
            return
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self._watch_tasks = [x for x in raw if isinstance(x, dict)]
        except Exception:
            pass

    def _save_watch_tasks(self):
        p = self._watch_path()
        if not p:
            return
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(self._watch_tasks, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    @Slot(result="QVariantList")
    def watchItems(self):
        out = []
        for t in self._watch_tasks:
            lr = t.get("last_run") or 0
            out.append({
                "id": t.get("id") or "",
                "name": t.get("name") or "",
                "kind": t.get("kind") or "prompt",
                "interval_min": int(t.get("interval_min") or 15),
                "prompt": t.get("prompt") or "",
                "enabled": bool(t.get("enabled", True)),
                "last_run_text": self._rel_time(lr) if lr else self.tr("尚未执行"),
                "last_status": t.get("last_status") or "",
            })
        return out

    @Slot(str, int, str, str)
    def addWatchTask(self, name, interval_min, kind, prompt):
        name = (name or "").strip()
        if not name:
            return
        entry = {
            "id": uuid.uuid4().hex[:8],
            "name": name,
            "kind": (kind or "prompt").strip(),
            "interval_min": max(1, int(interval_min or 15)),
            "prompt": (prompt or "").strip(),
            "enabled": True,
            "last_run": 0,
            "last_status": self.tr("已启用"),
        }
        self._watch_tasks.append(entry)
        self._save_watch_tasks()
        self.watchTasksChanged.emit()
        self.toast.emit(self.tr("已创建值班任务：") + name)

    @Slot(str, bool)
    def toggleWatchTask(self, tid, enabled):
        for t in self._watch_tasks:
            if t.get("id") == tid:
                t["enabled"] = bool(enabled)
                self._save_watch_tasks()
                self.watchTasksChanged.emit()
                return

    @Slot(str)
    def deleteWatchTask(self, tid):
        self._watch_tasks = [t for t in self._watch_tasks if t.get("id") != tid]
        self._save_watch_tasks()
        self.watchTasksChanged.emit()

    @Slot(str)
    def runWatchTaskNow(self, tid):
        for t in self._watch_tasks:
            if t.get("id") == tid:
                self._execute_watch_task(t)
                return

    def _watch_tick(self):
        now = time.time()
        for t in self._watch_tasks:
            if not t.get("enabled"):
                continue
            interval_sec = max(60, int(t.get("interval_min") or 15) * 60)
            last_run = float(t.get("last_run") or 0)
            if last_run == 0 or (now - last_run) >= interval_sec:
                self._execute_watch_task(t)

    def _execute_watch_task(self, t):
        t["last_run"] = time.time()
        kind = t.get("kind") or "prompt"
        name = t.get("name") or "值班任务"
        if kind == "houdini_health":
            connected = self._get_houdini_connected_prop()
            if connected:
                self.refreshContext()
                t["last_status"] = self.tr("Houdini 在线 · ") + (self._scene_path or "/obj")
            else:
                t["last_status"] = self.tr("Houdini 未连接")
                self.desktopNotify.emit(name, t["last_status"])
        elif kind == "meshy_watch":
            running = sum(1 for x in self._meshy_bg.values() if isinstance(x, dict) and not x.get("done"))
            done = sum(1 for x in self._meshy_bg.values() if isinstance(x, dict) and x.get("done"))
            t["last_status"] = self.tr("进行中 %d · 已完成 %d") % (running, done)
            if done > 0 and running == 0:
                self.desktopNotify.emit(name, self.tr("Meshy 后台任务已全部完成"))
        else:
            prompt = (t.get("prompt") or "").strip()
            if prompt:
                if self._running:
                    self.enqueuePrompt(prompt)
                    t["last_status"] = self.tr("已排队等待执行")
                else:
                    self.send(prompt)
                    t["last_status"] = self.tr("已触发 Agent 执行")
                self.desktopNotify.emit(name, t["last_status"])
            else:
                t["last_status"] = self.tr("提示词为空")
        self._save_watch_tasks()
        self.watchTasksChanged.emit()

    # =========================================================================
    # 8. Command Palette (Ctrl+K)
    # =========================================================================
    @Slot(str, result="QVariantList")
    def commandPaletteItems(self, query):
        q = (query or "").strip().lower()
        t = self.tr
        all_items = [
            {"kind": "action", "val": "new_session",    "title": t("新建会话"),           "sub": t("创建空白对话"),          "tag": "Action"},
            {"kind": "action", "val": "fork_session",   "title": t("分叉当前会话 (Fork)"), "sub": t("复制历史并创建子分支"),    "tag": "Action"},
            {"kind": "action", "val": "toggle_find",    "title": t("会话内查找 (Ctrl+F)"), "sub": t("检索当前对话全部消息"),    "tag": "Action"},
            {"kind": "action", "val": "open_panels",    "title": t("打开场景面板"),        "sub": t("用控件调当前场景"),        "tag": "Panel"},
            {"kind": "action", "val": "open_watch",     "title": t("打开值班 / 定时任务"),   "sub": t("管理定时巡检与提醒"),      "tag": "Panel"},
            {"kind": "action", "val": "open_library",   "title": t("打开 Meshy 3D 资产库"), "sub": t("云端 3D 资产一键导入"),   "tag": "Panel"},
            {"kind": "action", "val": "optimize",       "title": t("智能压缩上下文"),        "sub": t("释放 Token 空间"),        "tag": "Action"},
            {"kind": "action", "val": "tokens",         "title": t("Token 用量分析"),        "sub": t("查看详细缓存与成本统计"),  "tag": "Panel"},
            {"kind": "action", "val": "export",         "title": t("导出当前对话 Markdown"), "sub": t("保存为 .md 文档"),        "tag": "Action"},
            {"kind": "action", "val": "toggle_theme",   "title": t("切换深色 / 浅色主题"),   "sub": t("noir ↔ day 即时切换"),    "tag": "Theme"},
            {"kind": "action", "val": "toggle_pin",     "title": t("切换窗口置顶"),         "sub": t("悬浮在 Houdini 视口上方"), "tag": "Window"},
            {"kind": "action", "val": "toggle_mini",    "title": t("切换迷你侧边停靠模式"),  "sub": t("440px 紧贴视口右侧"),      "tag": "Window"},
            {"kind": "action", "val": "skills",         "title": t("Skills"),               "sub": t("查看内置与自定义 Skill"),  "tag": "Custom"},
            {"kind": "action", "val": "memory_mgr",     "title": t("长期记忆库 (Memory)"),  "sub": t("查看或清理记忆条目"),      "tag": "Custom"},
            {"kind": "action", "val": "settings",       "title": t("打开全局设置…"),        "sub": t("供应商、模型、外观、配置包"), "tag": "Config"},
            {"kind": "action", "val": "open_hip_dir",   "title": t("打开当前 .hip 工程目录"), "sub": t("在资源管理器中定位"),     "tag": "Houdini"},
        ]
        # Sessions
        for it in self.sessionItems():
            all_items.append({
                "kind": "session",
                "val": str(it.get("idx", 0)),
                "title": it.get("title") or t("新对话"),
                "sub": (t("当前会话") if it.get("active") else (it.get("time") or "")),
                "tag": "Session",
            })
        # Models for current provider
        for m in self.modelItems():
            lbl = m.get("label") or m.get("value") or ""
            val = m.get("value") or lbl
            if lbl:
                all_items.append({
                    "kind": "model",
                    "val": val,
                    "title": lbl,
                    "sub": self._get_provider_label(),
                    "tag": "Model",
                })
        # Live Houdini scene nodes (up to 40)
        if q:
            try:
                for p in (self.nodePaths() or [])[:60]:
                    ps = str(p)
                    if q in ps.lower():
                        all_items.append({
                            "kind": "node",
                            "val": ps,
                            "title": ps,
                            "sub": t("在 Houdini 中定位选中节点"),
                            "tag": "Node",
                        })
            except Exception:
                pass
        if not q:
            return all_items[:24]
        scored = []
        for it in all_items:
            hay = (it["title"] + " " + it["sub"] + " " + it["tag"]).lower()
            if q in hay:
                score = 0 if it["title"].lower().startswith(q) else 1
                scored.append((score, it))
        scored.sort(key=lambda x: x[0])
        return [x[1] for x in scored[:24]]

    @Slot(str, str)
    def runPaletteItem(self, kind, val):
        if kind == "session":
            try:
                self.switchSession(int(val))
            except Exception:
                pass
        elif kind == "model":
            self.setModel(val)
        elif kind == "node":
            try:
                self.focusNode(val)
            except Exception:
                pass
        elif kind == "action":
            if val == "new_session":
                self.newSession()
            elif val == "fork_session":
                self.forkSession(-1)
            elif val == "open_library":
                self.setLibraryOpen(True)
            elif val == "open_hip_dir":
                self.openHipFolder()
            elif val == "toggle_theme":
                self.setAppTheme("noir" if self._app_theme == "day" else "day")
            elif val in ("optimize", "tokens", "export", "skills", "memory_mgr", "settings"):
                self.menuAction(val)
            else:
                # UI-handled actions (toggle_find, open_panels, open_watch, toggle_pin, toggle_mini)
                self.paletteUiAction.emit(val)

    # =========================================================================
    # 9. Voice Dictation (Native Windows Win+H into focused Composer)
    # =========================================================================
    @Slot()
    def triggerVoiceDictation(self):
        """在 Windows 上无缝呼出系统原生语音听写（Win+H），直接输入到当前聚焦的输入框。"""
        if sys.platform != "win32":
            self.toast.emit(self.tr("语音听写目前仅支持 Windows (Win+H)"))
            return
        try:
            import ctypes
            user32 = ctypes.windll.user32
            VK_LWIN = 0x5B
            VK_H = 0x48
            KEYEVENTF_KEYUP = 0x0002
            user32.keybd_event(VK_LWIN, 0, 0, 0)
            user32.keybd_event(VK_H, 0, 0, 0)
            user32.keybd_event(VK_H, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(VK_LWIN, 0, KEYEVENTF_KEYUP, 0)
        except Exception as e:
            self.toast.emit(self.tr("无法启动语音听写：") + str(e))
