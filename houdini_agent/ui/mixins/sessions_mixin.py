# -*- coding: utf-8 -*-
"""会话列表与持久化：新建 / 切换 / 前后导航 / 分叉 / 重命名 / 删除、消息行序列化与图片外置、落盘与恢复。"""

import base64
import copy
import hashlib
import json
import os
import threading
import time
import uuid
from PySide6.QtCore import Slot
from ..controller_shared import BlockModel, ChatModel, MODEL_MAP


class ControllerSessionsMixin:
    # 信号与属性声明在 Controller 上（Qt 要求在 QObject 类里）

    def _snapshot_all(self):
        self._snapshot_active()
        for rt in list(self._bg_rts.values()):
            self._run_in(rt, self._snapshot_active)

    # ---- multi-session ----
    def _add_session(self, title=None, parent_id=""):
        sid = uuid.uuid4().hex[:8]
        try:
            from ...core import config_hooks as _ch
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
                out.append({"type": it.get("type"), "payload": copy.deepcopy(pay)})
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
                if k in ("confirm", "askq") and st == "pending":
                    b["state"] = "expired"
                elif k == "compaction" and st == "running":     # 压缩途中切走 / 退出：结果没有用上
                    b["state"] = "failed"
                elif k in ("community_publish", "community_thread") and st in ("pending", "uploading"):
                    from .community_mixin import card_alive
                    if not card_alive(b.get("cid")):
                        b["state"] = "expired"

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
        self.modeChanged.emit()
        self.runningChanged.emit()
        self.stoppingChanged.emit()
        self.statusChanged.emit()
        self.queueChanged.emit()
        self.pendingOpsChanged.emit()
        self._refresh_tokens()

    def _load_record(self, s, emit=True):
        """把会话记录 s 的聊天行、历史、供应商与模型载入当前运行时。emit=False：后台运行时，不通知界面。"""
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
            if changed_p and emit:
                self.providerChanged.emit()
            if changed_m and emit:
                self.modelChanged.emit()
        if self._session:
            self._session.load_conversation(copy.deepcopy(s.get("history", [])), s.get("ctx_state"))
        self._bind_usage(s)
        self._reset_run_state()
        self._status_phase = ""
        self._plan_row = None
        self._plan_payload = None
        self._plan_idmap = {}
        self._plan_phase = "idle"
        self._pending_plan_confirm = False
        self._plan_revision_mode = False
        if hasattr(self, "_session_allowed_tools"):
            self._session_allowed_tools.clear()

    def _wake_session(self, sid):
        """让不在前台的会话 sid 有一个后台运行时（已有就直接用）：从会话记录加载，
        之后可在里面起一轮；跑完由 _ui_done 回收。会话不存在返回 None。"""
        rt = self._bg_rts.get(sid)
        if rt is not None:
            return rt
        s = next((x for x in self._sessions if x["id"] == sid), None)
        if s is None:
            return None
        rt = self._new_rt(sid, inherit=self._fg_rt)
        rt.vals["_session"] = self._acquire_backend()
        rt.vals["_model"] = ChatModel()
        self._bg_rts[sid] = rt
        self._run_in(rt, self._load_record, s, False)
        return rt

    def _load_active(self):
        s = self._sessions[self._active]
        s.pop("unread", None)
        self._suggest_clear()       # 预测的下一句属于原来那段对话
        prev_provider, prev_model = self._provider, self._model_name
        if self._switch_fg_rt(s["id"]):
            self._after_fg_change(prev_provider, prev_model)
            return
        self._load_record(s)
        self._after_fg_change(self._provider, self._model_name)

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
        self._suggest_clear()
        self._plan_row = None
        self._refresh_tokens()
        self._save_all()
        self.toast.emit(self.tr("清空对话"))

    def _close_session_now(self, idx):
        if idx < 0 or idx >= len(self._sessions) or len(self._sessions) <= 1:
            return
        for oid in self._session_ops(self._sessions[idx]["id"]):
            self._op_ctx.pop(oid, None)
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

    # ---- persistence ----
    def _read_manifest(self):
        """会话清单。读不出来（没有 / 写坏了）时按磁盘上的会话文件重建，最近聊过的排在最后并设为当前。"""
        try:
            m = json.loads((self._cache_dir / "manifest.json").read_text(encoding="utf-8"))
            if isinstance(m, dict) and isinstance(m.get("sessions"), list):
                m["sessions"] = [e for e in m["sessions"] if isinstance(e, dict) and e.get("id")]
                return m
        except (OSError, ValueError):
            pass
        entries = []
        for p in self._cache_dir.glob("session_*.json"):
            d = self._read_session_file(p.stem[len("session_"):])
            if d is not None:
                entries.append({k: d.get(k) for k in ("id", "title", "pinned", "parent_id", "updated", "provider", "model")})
        entries.sort(key=lambda e: e.get("updated") or 0)
        return {"active": len(entries) - 1, "sessions": entries}

    def _read_session_file(self, sid):
        """一个会话文件的内容；不存在或已损坏返回 None（不连累其它会话）。"""
        p = self._cache_dir / ("session_%s.json" % sid)
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return {**d, "id": sid} if isinstance(d, dict) else None
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            print("[controller] 会话文件读不出来 %s: %s" % (p.name, e))
            return None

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
            manifest["sessions"] += [e for e in self._read_manifest()["sessions"]
                                     if e["id"] not in mine
                                     and (self._cache_dir / ("session_%s.json" % e["id"])).exists()]
            # 先写临时文件再整体替换：写到一半退出 / 断电不会留下半截清单
            tmp = self._cache_dir / ("manifest.json.%d.tmp" % os.getpid())
            tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self._cache_dir / "manifest.json")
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
            manifest = self._read_manifest()
            loaded = []
            entries = manifest["sessions"]
            cur = int(manifest.get("active") or 0)
            cur_id = entries[cur]["id"] if 0 <= cur < len(entries) else ""
            for entry in entries:
                d = self._read_session_file(entry["id"])
                if d is not None:
                    loaded.append({"id": d["id"], "title": d.get("title", "新对话"),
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
                self._active = next((i for i, s in enumerate(loaded) if s["id"] == cur_id), len(loaded) - 1)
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
