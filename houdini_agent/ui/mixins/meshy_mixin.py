# -*- coding: utf-8 -*-
"""ControllerMeshyMixin — extracted from controller.py."""

import json
import os
import threading
import uuid
import time
from PySide6.QtCore import QSettings, QTimer, Slot

from ..controller_shared import MESHY_LABELS, _MESHY_URLS, _MESHY_UTM, _meshy


from .. import session_runtime as _srt


class ControllerMeshyMixin:
    @Slot(str)
    def openMeshy(self, kind):
        """在浏览器打开某个 Meshy 公开网页（链接附带 utm 来源标记）。kind ∈ home/workspace/apikey/pricing/docs。"""
        base = _MESHY_URLS.get(str(kind or ""))
        if not base:
            return
        sep = "&" if "?" in base else "?"
        self._open_browser(base + sep + _MESHY_UTM)

    @Slot(result="QVariantList")
    def meshyImageModelOptions(self):
        """设置页：Meshy 生图模型选项。"""
        return [{"key": val, "label": self.tr(lbl)} for val, lbl in self._MESHY_IMAGE_CHOICES]

    @Slot(result="QVariantList")
    def codexImageModelOptions(self):
        """设置页：ChatGPT 订阅（Codex）生图模型选项（自动随 CPA /v1/models 同步）。"""
        models = self._codex_image_models()
        cur = self._effective_default_image_model()
        if cur.startswith("codex:"):
            cm = cur[6:]
            if cm and cm not in models:
                models.append(cm)
        return [{"key": "codex:" + m, "label": m} for m in models]

    @Slot(str)
    def setDefaultImageModel(self, val):
        """设置默认生图模型（持久化到 QSettings）。支持 Meshy 模型及 codex:<model>。"""
        v = str(val or "").strip()
        if v.startswith("meshy:"):
            v = v[6:].strip()
        meshy_keys = {k for k, _ in self._MESHY_IMAGE_CHOICES}
        if v.startswith("codex:"):
            if len(v) <= 6:
                return
            if not self._codex_logged_in():
                self.toast.emit(self.tr("请先登录 ChatGPT 订阅后再选择 Codex 生图模型"))
                return
        elif v not in meshy_keys:
            return
        if v != self._default_image_model:
            self._default_image_model = v
            self._set_pref("default_image_model", v)
            self.imageModelChanged.emit()

    @Slot()
    def refreshCodexImageModels(self):
        """手动同步本机 CPA /v1/models 里的 Codex 生图模型列表（后台线程）。"""
        if self._codex_image_refreshing:
            return
        if not self._codex_logged_in():
            self.toast.emit(self.tr("请先登录 ChatGPT 订阅"))
            return
        self._codex_image_refreshing = True
        self.codexImageRefreshingChanged.emit()

        def work():
            try:
                from houdini_agent.subscription import manager
                manager.ensure_running(timeout=15)
                models = manager.refresh_image_models("codex")
                payload = {"ok": True, "models": models}
            except Exception as e:
                payload = {"ok": False, "error": str(e)}
            try:
                self._sigCodexImageRefresh.emit(json.dumps(payload, ensure_ascii=False))
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    @Slot(str)
    def _on_codex_image_refreshed(self, js):
        try:
            d = json.loads(js) if js else {}
        except Exception:
            d = {}
        self._codex_image_refreshing = False
        self.codexImageRefreshingChanged.emit()
        self.imageModelChanged.emit()
        self.subscriptionChanged.emit()
        self.providerChanged.emit()
        if d.get("ok"):
            models = d.get("models") or []
            suffix = (" (%s)" % ", ".join(models[:4])) if models else ""
            self.toast.emit(self.tr("Codex 生图模型已更新") + suffix)
        else:
            self.toast.emit(self.tr("同步 Codex 生图模型失败：") + str(d.get("error") or ""))

    @Slot(str)
    def composePrefill(self, text):
        """把一段起始提示词塞进输入框并聚焦（资产库"+用 Meshy 生成"快捷用）。"""
        try:
            self.prefillComposer.emit(str(text or ""))
        except Exception:
            pass

    @Slot(result="QVariantList")
    def meshyMenuItems(self):
        """顶栏 Meshy 按钮的下拉项（val 传给 openMeshy）。"""
        t = self.tr
        return [
            {"label": t("打开 Meshy 官网"), "val": "home"},
            {"label": t("我的工作台"), "val": "workspace"},
            {"label": t("充值 / 定价"), "val": "pricing"},
            {"sep": True},
            {"label": t("API Key 设置"), "val": "apikey"},
            {"label": t("API 文档"), "val": "docs"},
        ]

    def _run_meshy_network(self, tool_name, kwargs):
        """Run a Meshy network tool, streaming progress to a MeshyCard. Runs the
        actual polling on a sub-thread so the user can hit 转入后台: the tool then
        returns to the agent immediately and the result is delivered as a new
        message when it finishes. Never touches Houdini / the bridge."""
        op = uuid.uuid4().hex
        label = MESHY_LABELS.get(tool_name, tool_name)
        bg_evt = threading.Event()
        self._meshy_bg_requests[op] = bg_evt
        self._meshy_bg[op] = {"op": op, "tool": tool_name, "label": label,
                              "stage": "提交", "progress": 0, "status": "PENDING",
                              "done": False, "ok": None, "summary": "", "started": time.time()}

        def emit(stage, progress, status, done=False, ok=True, thumb="", summary="",
                 background=False):
            t = self._meshy_bg.get(op)
            if t is not None and not background:     # 转入后台只是卡片到此为止，任务还在跑
                t.update(stage=stage, progress=int(progress), status=status,
                         done=done, ok=ok, summary=summary or t.get("summary", ""))
            try:
                self._sigMeshyProgress.emit(json.dumps(
                    {"op": op, "tool": tool_name, "stage": stage,
                     "progress": int(progress), "status": status, "done": done,
                     "ok": ok, "thumb": thumb, "summary": summary,
                     "background": background, "backgroundable": not done,
                     "detached": bg_evt.is_set() and not done}, default=str))
            except Exception:
                pass

        def on_progress(stage, progress, status):
            emit(stage, progress, status)
            try:
                self._sigStatus.emit("tool:%s · %s %d%%" % (tool_name, stage, progress))
            except Exception:
                pass

        def should_stop():
            if bg_evt.is_set():
                return False   # 已转后台：不随 agent 的停止 / 新一轮而中断
            try:
                return bool(self._session and self._session.client.is_stop_requested())
            except Exception:
                return False

        emit("提交", 0, "PENDING")
        holder = {}
        done_evt = threading.Event()

        def work():
            try:
                res = _meshy.run_network(tool_name, kwargs,
                                         on_progress=on_progress, should_stop=should_stop)
            except Exception as e:
                res = {"success": False, "error": "Meshy 执行异常: %s" % e}
            holder["res"] = res
            if bg_evt.is_set():
                # 已转后台：不再更新卡片（避免与新一轮的 block 错位），结果只发给 agent
                self._deliver_bg_result(op, tool_name, res)
            else:
                ok = bool(res.get("success"))
                data = res.get("data") or {}
                summary = res.get("result") if ok else res.get("error", "")
                emit("完成" if ok else "失败", 100 if ok else 0,
                     "SUCCEEDED" if ok else "FAILED", done=True, ok=ok,
                     thumb=data.get("thumbnail") or "", summary=summary or "")
            done_evt.set()

        threading.Thread(target=work, daemon=True).start()

        # 在 agent 线程上等待：要么任务完成（内联返回），要么用户点了"转入后台"
        while True:
            if done_evt.wait(timeout=0.15):
                self._meshy_bg_requests.pop(op, None)
                if not bg_evt.is_set():
                    self._meshy_bg.pop(op, None)   # 内联完成的不留在后台列表里
                return holder.get("res", {"success": False, "error": "未知错误"})
            if bg_evt.is_set():
                self._meshy_bg_requests.pop(op, None)
                # 卡片立刻冻结为"已转入后台"终态：不再更新、按钮消失、无法重复点击
                prog = int((self._meshy_bg.get(op) or {}).get("progress", 0))
                emit("已转入后台", prog, "后台", done=True, ok=True, background=True,
                     summary="已转入后台运行，完成后结果会自动发给 Agent（此卡片不再更新）。")
                return {"success": True, "error": "",
                        "result": ("已将【%s】转入后台运行（任务号 %s）。你现在可以继续做"
                                   "别的事；该任务完成后，结果会自动作为新消息发给你——"
                                   "无需轮询 meshy_task_status，请直接结束本轮或处理其他事项，"
                                   "只在用户主动追问进度时才查询。"
                                   % (label, op[:8])),
                        "data": {"background": True, "op": op}}

    @Slot(str)
    def backgroundMeshyTask(self, op):
        """把某个正在跑的 Meshy 任务转入后台（不再阻塞 agent）。"""
        evt = self._meshy_bg_requests.get(op)
        if evt is not None:
            evt.set()
            self.toast.emit(self.tr("已转入后台，完成后自动通知"))

    def _enqueue_bg_feedback(self, text, label="", sid=None):
        """把一条后台完成结果排队（记下发起它的会话 sid），并通知主线程投递给 agent。"""
        if sid is None:
            sid = _srt.current_sid()
        with self._meshy_bg_lock:
            self._meshy_bg_feedback.append((sid, text))
        try:
            self.toast.emit(self.tr("后台任务完成") + (("：" + label) if label else ""))
        except Exception:
            pass
        try:
            self._sigDeliverBg.emit()   # 切到主线程投递
        except Exception:
            pass

    def _deliver_bg_result(self, op, tool_name, res):
        """后台单任务完成：组织反馈文本并排队（agent 空闲时作为新一轮投递）。"""
        label = MESHY_LABELS.get(tool_name, tool_name)
        ok = bool(res.get("success"))
        summary = (res.get("result") if ok else res.get("error", "")) or ""
        self._bg_task_ended(op, ok, summary)
        text = ("【后台任务完成】%s（任务号 %s）%s\n%s"
                % (label, op[:8], "成功" if ok else "失败", summary))
        if ok:
            text += "\n请根据上面的结果继续后续步骤（例如调用 import_3d_asset 导入到 Houdini）。"
        self._enqueue_bg_feedback(text, label)

    def _bg_task_ended(self, op, ok, summary):
        """转入后台的任务跑完了：任务页 / meshy_task_status / 更新器不再当它还在跑。"""
        t = self._meshy_bg.get(op)
        if t is not None:
            t.update(done=True, ok=ok, stage="完成" if ok else "失败", status="SUCCEEDED" if ok else "FAILED",
                     summary=summary or t.get("summary", ""), ended=time.time())
            if ok:
                t["progress"] = 100

    def _await_or_background(self, op, runnable, on_bg_complete):
        """在子线程跑 runnable()，在 agent 线程上等待：要么完成（返回
        ('done', result, error)），要么用户点了"转入后台"（立即返回 ('bg', None, None)，
        子线程继续，完成时回调 on_bg_complete(result, error)）。"""
        holder = {}
        done_evt = threading.Event()
        evt = self._meshy_bg_requests.get(op) or threading.Event()

        def work():
            try:
                holder["res"] = runnable()
            except Exception as e:
                holder["err"] = e
            done_evt.set()
            if evt.is_set():
                try:
                    on_bg_complete(holder.get("res"), holder.get("err"))
                except Exception as ex:
                    print("[meshy] gallery bg deliver failed:", ex)

        threading.Thread(target=work, daemon=True).start()
        while True:
            if done_evt.wait(timeout=0.15):
                return ("done", holder.get("res"), holder.get("err"))
            if evt.is_set():
                return ("bg", None, None)

    @Slot()
    def _flush_bg_feedback(self):
        """主线程：把已完成的后台任务结果作为新一轮发给发起它的会话。
        那个会话在前台就在前台跑；不在前台就在后台运行时里跑（完成后侧栏标未读）；
        它正在跑则留在队列里，等这轮结束后由 _ui_done 再调用一次。会话已删除的投前台。"""
        with self._meshy_bg_lock:
            if not self._meshy_bg_feedback:
                return
            items = list(self._meshy_bg_feedback)
            self._meshy_bg_feedback = []
            # 清掉已完成且已投递的后台任务
            for k in [k for k, v in self._meshy_bg.items() if v.get("done")]:
                self._meshy_bg.pop(k, None)
        self._meshy_ledger_save()
        self.bgTasksChanged.emit()
        known = {s["id"] for s in self._sessions}
        fg = self._fg_rt
        groups = {}
        for sid, text in items:
            groups.setdefault(sid if sid in known else fg.sid, []).append(text)
        keep = []
        for sid, texts in groups.items():
            rt = fg if sid == fg.sid else self._wake_session(sid)
            if rt is None or rt.running or not rt.vals.get("_session"):
                if rt is not None and not rt.vals.get("_session"):
                    self.toast.emit(self.tr("后台任务完成"))   # 无后端（预览）时只提示
                    self._maybe_retire(rt)
                    continue
                keep.extend((sid, t) for t in texts)
                continue
            # 静默喂给 agent：不往聊天窗口里塞这条原始后台反馈（避免困扰用户）。
            # agent 收到后据此继续，它后续的动作/回复会正常显示。
            text = "\n\n".join(texts)
            self._run_in(rt, self._log_chat, "BG", text)
            self._run_in(rt, self._start_run, text, None, None, None)
        if keep:
            with self._meshy_bg_lock:
                self._meshy_bg_feedback[:0] = keep

    @Slot(result="QVariantMap")
    def _meshy_task_status(self, kwargs):
        op = (kwargs or {}).get("op") or (kwargs or {}).get("task_id")
        items = list(self._meshy_bg.values())
        if op:
            op = str(op)

            def _match(t_op):
                # 完整 token 精确匹配；只有 hex 任务号（agent 拿 op[:8] 查）才按前缀匹配，
                # 且要求前缀长度>=8，避免短数字 token "batch1" 误命中 "batch10"。
                return t_op == op or (len(op) >= 8 and t_op.startswith(op))

            items = [t for t in items if _match(t.get("op", ""))]
            if not items:
                return {"success": True, "error": "",
                        "result": "没找到任务 %s（可能已完成并已把结果发给你了）。" % op}
        if not items:
            return {"success": True, "error": "",
                    "result": "当前没有正在后台运行的 Meshy 任务。", "data": {"tasks": []}}
        lines = ["当前后台 Meshy 任务："]
        for t in items:
            lines.append("- %s · 任务号 %s · %s · %d%% · %s%s"
                         % (t.get("label"), (t.get("op") or "")[:8], t.get("stage"),
                            int(t.get("progress", 0)), t.get("status"),
                            "（已完成，结果即将发给你）" if t.get("done") else ""))
        return {"success": True, "error": "", "result": "\n".join(lines),
                "data": {"tasks": items}}

    def _run_meshy_image_gen(self, kwargs, tool_name="meshy_text_to_image"):
        """Agent-driven image generation (gallery removed by design): generate
        up to 4 images in parallel, stream progress on a MeshyCard, return every
        surviving local path + inject the images back to the agent as vision
        input so IT picks the best one. No human pick step. 可转入后台."""
        maxp = getattr(_meshy, "MAX_PARALLEL", 4)
        prompt = (kwargs.get("prompt") or "").strip()
        prompts_in = kwargs.get("prompts")
        prompt_drop = 0
        if isinstance(prompts_in, (list, tuple)) and any(str(p).strip() for p in prompts_in):
            clean = [str(p).strip() for p in prompts_in if str(p).strip()]
            if len(clean) > maxp:
                prompt_drop = len(clean) - maxp
            prompt_list = clean[:maxp]
        elif prompt:
            cnt = max(1, min(int(kwargs.get("count", 2) or 2), maxp))
            prompt_list = [prompt] * cnt
        else:
            return {"success": False, "error": "缺少 prompt 或 prompts"}
        raw_model = str(kwargs.get("ai_model") or "").strip()
        ai_model = raw_model if raw_model else self._effective_default_image_model()
        aspect_ratio = kwargs.get("aspect_ratio", "1:1")

        # 参考图规整（image_to_image）：模型给的本地文件 > 会话附图 > 原样(URL/dataURI)
        base_refs = None
        if tool_name == "meshy_image_to_image":
            refs_in = kwargs.get("images")
            if not (isinstance(refs_in, (list, tuple)) and refs_in):
                single = kwargs.get("image")
                refs_in = [single] if single else []
            refs = [r for r in refs_in if r] or None
            model_local = [r for r in (refs or []) if os.path.isfile(str(r))]
            attached = list(getattr(self, "_last_attached_images", []) or [])
            if model_local:
                base_refs = model_local[:5]
            elif attached:
                base_refs = attached[:5]
            else:
                base_refs = refs
            if not base_refs:
                return {"success": False,
                        "error": "meshy_image_to_image 需要参考图：请在对话中附带一张图片，"
                                 "或用 image 参数给出图片的本地路径/URL。"}

        token = "img" + uuid.uuid4().hex[:12]      # 同轮多个生成调用并行跑：不能用共享自增计数
        label = MESHY_LABELS.get(tool_name, "图片生成")
        bg_evt = threading.Event()
        self._meshy_bg_requests[token] = bg_evt
        self._meshy_bg[token] = {"op": token, "tool": tool_name, "label": label,
                                 "stage": "生成图片", "progress": 0,
                                 "status": "IN_PROGRESS", "done": False, "ok": None, "summary": "", "started": time.time()}

        def emit(**fields):
            t = self._meshy_bg.get(token)
            if t is not None:
                if "progress" in fields:
                    x = fields.get("progress")
                    try:
                        t["progress"] = int(x)
                    except (TypeError, ValueError):
                        pass
                ph = fields.get("phase")
                if ph:
                    t["stage"] = {"gen": "生成图片", "done": "完成",
                                  "cancelled": "失败", "background": "生成图片"}.get(ph, ph)
            # MeshyCard 进度卡（kind:"meshy"）：画廊已移除，生成进度一律走这张卡。
            payload = {"op": token, "tool": tool_name, "label": label,
                       "stage": t["stage"] if t else fields.get("phase", ""),
                       "progress": fields.get("progress", 0),
                       "status": fields.get("status", "IN_PROGRESS"),
                       **self._meshy_phase_flags(fields.get("phase"), bg_evt),
                       "thumb": "", "summary": fields.get("note", ""),
                       # 卡片上的缩略图格：生成一张填一格
                       "count": len(prompt_list),
                       "images": [{"index": c["index"], "path": c["image"], "prompt": c.get("prompt", "")}
                                  for c in fields.get("images") or []]}
            try:
                self._sigMeshyProgress.emit(json.dumps(payload, default=str))
            except Exception:
                pass

        def should_stop():
            if bg_evt.is_set():
                return False
            try:
                return bool(self._session and self._session.client.is_stop_requested())
            except Exception:
                return False

        done_imgs = []
        emit(phase="gen", images=list(done_imgs), progress=0,
             note="并行生成 %d 张图片…" % len(prompt_list))

        def on_img(c):
            done_imgs.append({"index": c["index"], "image": c["image"],
                              "prompt": c.get("prompt", "")})
            emit(phase="gen", images=list(done_imgs),
                 progress=len(done_imgs) * 100 // len(prompt_list),
                 note="%d/%d 完成" % (len(done_imgs), len(prompt_list)))

        def deliver_bg(res, err):
            self._bg_task_ended(token, bool(res) and not err, str(err or ""))
            if err or not res:
                self._enqueue_bg_feedback("【后台任务】%s 失败：%s" % (label, err or "未知"), label)
                return
            self._enqueue_bg_feedback("【后台任务完成】" + _img_summary(res, err), label)

        def _img_summary(concepts, err=None):
            lines = ["已生成 %d 张图（已附在消息中）：" % len(concepts)]
            for c in concepts:
                lines.append("- %s" % c["image"])
            if prompt_drop:
                lines.append("注意：你给了 %d 个提示词，单次最多 %d 个，多余的已略去；需要其余方向请再次调用。"
                             % (prompt_drop + len(prompt_list), maxp))
            lines.append("挑最贴合需求的告诉用户；做 3D 用 meshy_image_to_3d，改图用 meshy_image_to_image。")
            return "\n".join(lines)

        try:
            status, concepts, gerr = self._await_or_background(
                token,
                lambda: _meshy.generate_concepts(
                    prompt_list, ai_model=ai_model, aspect_ratio=aspect_ratio,
                    reference_images=base_refs,
                    on_image=on_img,
                    should_stop=should_stop),
                deliver_bg)

            if status == "bg":
                emit(phase="background", images=list(done_imgs), progress=len(done_imgs) * 100 // len(prompt_list),
                     note="已转入后台运行，完成后结果会自动发给 Agent（此卡片不再更新）。")
                return {"success": True, "error": "",
                        "result": ("已将【%s】转入后台运行（任务号 %s）。完成后结果会自动作为"
                                   "新消息发给你——无需轮询。" % (label, token[:8])),
                        "data": {"background": True, "op": token}}
            if gerr:
                emit(phase="cancelled", note="失败: %s" % gerr)
                return {"success": False, "error": "图片生成失败: %s" % gerr}
            if not concepts:
                emit(phase="cancelled", note="未产出图片")
                return {"success": False, "error": "图片生成失败: 未产出任何图片"}

            emit(phase="done", images=list(done_imgs), progress=100,
                 note=("已生成 %d 张" % len(concepts)) if len(concepts) == len(prompt_list)
                 else ("已生成 %d/%d 张，其余失败" % (len(concepts), len(prompt_list))))
            result_text = _img_summary(concepts)
            res = {"success": True, "result": result_text, "error": "",
                   "data": {"images": [{"index": c["index"], "image": c["image"],
                                        "prompt": c.get("prompt", "")} for c in concepts]}}
            # vision 回传：全部生成图注入给 agent —— _viewport_images 多图通道，
            # agent 下一轮直接"看到"所有候选，自己挑、自己决定要不要重做。
            try:
                import base64 as _b64
                imgs_b64 = []
                for c in concepts:
                    try:
                        with open(c["image"], "rb") as f:
                            imgs_b64.append(_b64.b64encode(f.read()).decode("ascii"))
                    except Exception as e:
                        print("[meshy] vision read failed (%s): %s" % (c["image"], e))
                if imgs_b64:
                    res["_viewport_images"] = imgs_b64
                    res["_image_media_type"] = "image/png"
                    res["_image_note"] = (
                        "[生成结果 %d 张已附上] 请逐张查看，挑选最贴合用户需求的一张/几张："
                        "好的直接 meshy_image_to_3d(image=\"<该图路径>\") 转 3D；"
                        "不满意的换提示词重新生成。向用户说明你的选择理由。" % len(imgs_b64))
            except Exception as e:
                print("[meshy] vision inject failed:", e)
            return res
        finally:
            self._interactive.pop(token, None)
            self._meshy_bg_requests.pop(token, None)
            if not bg_evt.is_set():
                self._meshy_bg.pop(token, None)

    @staticmethod
    def _meshy_phase_flags(phase, bg_evt):
        """进度卡的状态位。background：卡片到此冻结；detached：转入后台之后的进度，只更新任务表。"""
        return {"done": phase in ("done", "cancelled", "background"), "ok": phase != "cancelled",
                "background": phase == "background", "backgroundable": phase == "gen",
                "detached": bg_evt.is_set() and phase == "gen"}

    def _run_meshy_batch(self, tool_name, kwargs, count):
        """Parallel multi-generation for a batch-capable Meshy tool (count>1):
        generate N variants concurrently, fill gallery slots as each finishes,
        then show the result thumbnails. Returns all GLBs for the agent to import.
        Non-interactive (no pick step).
        可「转入后台」：长时间的 count>1 批量生成不再独占 agent 线程。"""
        count = max(1, min(int(count or 1), getattr(_meshy, "MAX_PARALLEL", 4)))
        token = "batch" + uuid.uuid4().hex[:12]
        labels = {"meshy_image_to_3d": "图生3D", "meshy_retexture": "重打材质",
                  "meshy_remesh": "重拓扑"}
        label = labels.get(tool_name, tool_name)

        bg_evt = threading.Event()
        self._meshy_bg_requests[token] = bg_evt
        self._meshy_bg[token] = {"op": token, "tool": tool_name, "label": label,
                                 "stage": "生成", "progress": 0, "status": "IN_PROGRESS",
                                 "done": False, "ok": None, "summary": "", "started": time.time()}

        def show(**fields):
            # MeshyCard 进度卡（画廊卡已移除）：按 op 建/更新一张 kind:"meshy" 卡
            t = self._meshy_bg.get(token)
            if t is not None:
                if "progress" in fields:
                    try:
                        t["progress"] = int(fields["progress"])
                    except Exception:
                        pass
                ph = fields.get("phase")
                if ph:
                    t["stage"] = {"gen": "生成", "done": "完成",
                                  "cancelled": "失败", "background": "生成"}.get(ph, ph)
            payload = {"op": token, "tool": tool_name, "label": label,
                       "stage": t["stage"] if t else "生成",
                       "progress": fields.get("progress", 0),
                       "status": fields.get("status", "IN_PROGRESS"),
                       **self._meshy_phase_flags(fields.get("phase"), bg_evt),
                       "thumb": (fields.get("images") or [{}])[-1].get("image", "")
                                if fields.get("images") else "",
                       "summary": fields.get("note", "")}
            try:
                self._sigMeshyProgress.emit(json.dumps(payload, default=str))
            except Exception:
                pass

        def should_stop():
            if bg_evt.is_set():
                return False     # 已转后台：不随 agent 停止/新一轮而中断
            try:
                return bool(self._session and self._session.client.is_stop_requested())
            except Exception:
                return False

        show(phase="gen", count=count, images=[], progress=0,
             note="并行生成 %d 个…（可转入后台）" % count)
        done = []

        def on_item(i, data):
            done.append({"index": i, "image": data.get("thumbnail") or ""})
            show(phase="gen", count=count, images=list(done),
                 progress=len(done) * 100 // count,
                 note="%d/%d 完成" % (len(done), count))

        def _summary(results, errors):
            lines = ["并行生成完成，共 %d 个%s："
                     % (len(results), ("（请求 %d 个）" % count) if len(results) < count else "")]
            quad = False
            for r in results:
                m = _meshy.import_model(r)
                t = r.get("texture_dir")
                quad = quad or bool(r.get("fbx"))
                lines.append("- %s: %s%s" % ("fbx（四边面）" if r.get("fbx") else "glb", m,
                                             (" · texture_dir: %s" % t) if t else ""))
            if errors:
                lines.append("注意：有 %d 个生成失败（可能已消耗 credits）：%s"
                             % (len(errors), "; ".join(str(e)[:80] for e in errors)))
            lines.append("请对每个模型调用 import_3d_asset(model_path=<上面的路径>, texture_dir=<同一行的贴图目录>) 导入 Houdini%s。"
                         % ("；fbx 保留四边面，不要换成三角化的 glb" if quad else ""))
            return "\n".join(lines)

        errs = []

        def deliver_bg(results, err):
            self._bg_task_ended(token, bool(results) and not err, str(err or ""))
            if err or not results:
                self._enqueue_bg_feedback("【后台任务】%s 失败：%s" % (label, err or "未知"), label)
                return
            self._enqueue_bg_feedback("【后台任务完成】" + _summary(results, errs), label)

        try:
            status, results, perr = self._await_or_background(
                token,
                lambda: _meshy.run_network_parallel(
                    tool_name, kwargs, count, on_item=on_item,
                    should_stop=should_stop, errors_out=errs),
                deliver_bg)
            if status == "bg":
                show(phase="background", count=count, images=list(done), progress=len(done) * 100 // count,
                     note="已转入后台运行，完成后结果会自动发给 Agent（此卡片不再更新）。")
                return {"success": True, "error": "",
                        "result": ("已将【%s ×%d】转入后台运行（任务号 %s）。完成后结果会"
                                   "自动作为新消息发给你——无需轮询。" % (label, count, token[:8])),
                        "data": {"background": True, "op": token}}
            if perr:
                show(phase="cancelled", note="失败: %s" % perr)
                return _meshy._err("并行生成失败: %s" % perr) if hasattr(_meshy, "_err") \
                    else {"success": False, "error": "并行生成失败: %s" % perr, "result": "", "data": {}}
            thumbs = [{"index": i, "image": r.get("thumbnail") or ""}
                      for i, r in enumerate(results)]
            show(phase="done", images=thumbs, results=thumbs, progress=100,
                 note="生成结果 · %d" % len(results))
            return {"success": True, "result": _summary(results, errs), "error": "",
                    "data": {"models": results}}
        finally:
            self._meshy_bg_requests.pop(token, None)
            if not bg_evt.is_set():
                self._meshy_bg.pop(token, None)

    @Slot(str)
    def _ui_meshy_progress(self, js):
        try:
            d = json.loads(js)
        except Exception:
            return
        self._meshy_ledger_ensure()
        op = d.get("op")
        if d.get("detached"):
            self._meshy_ledger_save()       # 任务表已由 worker 更新；卡片冻结，新一轮里也不另建一张
            self.bgTasksChanged.emit()
            return
        block = self._meshy_ops.get(op)
        if block is not None and block.get("stopped"):
            return
        if block is None:
            block = {"kind": "meshy", "op": op, "tool": d.get("tool", ""),
                     "stage": "", "progress": 0, "status": "", "done": False,
                     "ok": True, "thumb": "", "summary": ""}
            self._meshy_ops[op] = block
            self._blocks.append(block)
        block["stage"] = d.get("stage", block["stage"])
        block["progress"] = d.get("progress", block["progress"])
        if d.get("count"):
            block["count"] = int(d["count"])
        if d.get("images"):
            block["images"] = sorted(d["images"], key=lambda x: x.get("index", 0))
        block["status"] = d.get("status", block["status"])
        block["backgroundable"] = bool(d.get("backgroundable"))
        block["background"] = bool(d.get("background"))
        if d.get("done"):
            block["done"] = True
            block["ok"] = bool(d.get("ok", True))
            block["thumb"] = d.get("thumb", "")
            block["summary"] = d.get("summary", "")
        # 台账持久化：任务注册表落盘 cache/meshy/index.json，重启后
        # meshy_task_status 仍能报告历史任务（ credits 已花、结果可从资产库拉回）。
        t = self._meshy_bg.get(op)
        if t is not None and not block["background"]:
            t.update(stage=block["stage"], progress=int(block.get("progress", 0) or 0),
                     status=block["status"], done=block["done"], ok=block["ok"],
                     summary=block["summary"])
            if block["done"]:
                t.setdefault("ended", time.time())
        self._meshy_ledger_save()
        self._flush()
        self.bgTasksChanged.emit()

    # ---------------- Meshy 任务台账（cache/meshy/index.json） ----------------

    def _meshy_ledger_ensure(self):
        """首次用到时把上一次运行的台账合并进来（内存里同 op 的活任务优先）。"""
        if self._meshy_ledger_loaded:
            return
        self._meshy_ledger_loaded = True
        try:
            p = self._meshy_ledger_path()
            with open(p, encoding="utf-8") as f:
                old = json.load(f)
            if isinstance(old, dict):
                for k, v in old.items():
                    if k in self._meshy_bg:
                        continue
                    if not v.get("done"):      # 等它的线程随上次运行一起没了
                        v.update(done=True, ok=False, stage="已中断", summary="上次退出时还没完成；已生成的结果在资产库里")
                    self._meshy_bg[k] = v
        except Exception:
            pass

    @Slot()
    def clearBgHistory(self):
        """清掉已结束的后台任务记录（运行中的保留）。"""
        self._meshy_ledger_ensure()
        for k in [k for k, v in self._meshy_bg.items() if isinstance(v, dict) and v.get("done")]:
            self._meshy_bg.pop(k, None)
        self._meshy_ledger_save()
        self._bg_cleared_at = time.time()      # 已结束的后台命令也不再列出（Agent 仍可按 job_id 查）
        self.bgTasksChanged.emit()

    def _meshy_ledger_path(self):
        try:
            from houdini_agent.meshy import config as _mcfg
            d = os.path.dirname(_mcfg.assets_dir("_"))   # cache/meshy/
        except Exception:
            d = os.path.join("cache", "meshy")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, "index.json")

    def _meshy_ledger_save(self):
        try:
            p = self._meshy_ledger_path()
            with open(p, "w", encoding="utf-8") as f:
                json.dump(self._meshy_bg, f, ensure_ascii=False, default=str)
        except Exception:
            pass

    @Slot()
    def toggleLibrary(self):
        self.setLibraryOpen(not self._library_open)

    @Slot(bool)
    def setLibraryOpen(self, on):
        on = bool(on)
        if on == self._library_open:
            return
        self._library_open = on
        self.libraryOpenChanged.emit()
        if on:
            # 列表直接用缓存；账号余额每次打开都拉（很快）；资产元数据只在距上次同步超过 OPEN_SYNC_AGE 时才同步，
            # 平时靠定时同步（SYNC_INTERVAL）
            self.syncMeshyAccount()
            if self._lib_cache is None:
                self._library_rebuild()
            synced = (_meshy.library.status().get("synced_at") or 0) if _meshy is not None else 0
            if time.time() - synced > self.OPEN_SYNC_AGE:
                self._library_auto_sync()

    # ---------------- 资产库（本地索引 meshy/library：定期同步图片，模型按需下载） ----------------

    OPEN_SYNC_AGE = 300     # 打开资产库时，距上次同步超过这么多秒才再同步一次

    def _library_init(self):
        self._lib_jobs = {}             # id -> 正在进行的操作文字（下载中… / 导入中…）
        self._lib_syncing = False
        self._lib_sync_again = False
        # 界面用的资产列表缓存：算一次要查每个资产的本地文件（几百个资产约 1 秒），只在后台线程里算
        self._lib_cache = None
        self._lib_rebuilding = False
        self._lib_rebuild_again = False
        self._lib_timer = QTimer(self)
        self._lib_timer.setInterval(int(_meshy.library.SYNC_INTERVAL * 1000) if _meshy else 1800000)
        self._lib_timer.timeout.connect(self._library_auto_sync)
        self._lib_timer.start()
        QTimer.singleShot(20000, self._library_auto_sync)     # 启动后先同步一次
        QTimer.singleShot(3000, self._library_rebuild)        # 启动后预热列表缓存，第一次打开就不用等

    def app_library_changed(self):
        self._library_rebuild()

    def _library_rebuild(self):
        """后台重算资产列表缓存，完成后发 libraryChanged。正在算时再来的请求合并成算完后再算一次。"""
        if _meshy is None:
            return
        if self._lib_rebuilding:
            self._lib_rebuild_again = True
            return
        self._lib_rebuilding = True

        def work():
            while True:
                self._lib_rebuild_again = False
                try:
                    self._lib_cache = self._library_build()
                except Exception as e:
                    print("[library] rebuild failed:", e)
                if not self._lib_rebuild_again:
                    break
            self._lib_rebuilding = False
            self.libraryChanged.emit()

        threading.Thread(target=work, name="library-rebuild", daemon=True).start()

    @staticmethod
    def _library_build():
        lib = _meshy.library
        out = []
        for r in lib.items():
            out.append({
                "id": r["id"], "kind": r["kind"], "prompt": r.get("prompt") or "",
                "isImage": r["kind"] in lib.KINDS_IMAGE,
                "thumbnail": r.get("thumb") if r.get("thumb") and os.path.isfile(r["thumb"]) else "",
                "images": [x for x in r.get("images") or [] if os.path.isfile(x)],
                "created": r.get("created_at") or 0, "expires": r.get("expires_at") or 0,
                "credits": r.get("credits"), "formats": [f for f in r.get("formats") or [] if f != "mtl"],
                "local": bool(r.get("local")), "expired": bool(r.get("expired")),
            })
        return out

    def _library_auto_sync(self):
        if _meshy is not None and _meshy.has_api_key():
            self._library_sync(full=False, quiet=True)

    def _library_sync(self, full=False, quiet=False):
        if _meshy is None:
            return
        if self._lib_syncing:
            # 并行的生成任务先后完成：正在同步时记一笔，这轮同步完再补一次，后完成的结果不会漏进资产库
            self._lib_sync_again = True
            return
        if not _meshy.has_api_key():
            if not quiet:
                self.toast.emit(self.tr("请先配置 Meshy API Key"))
            return
        self._lib_syncing = True
        self._library_loading = True
        self.libraryLoadingChanged.emit()

        def work():
            err = ""
            try:
                r = _meshy.library.sync(full=full)
                if r["errors"]:
                    err = "; ".join(r["errors"])
            except Exception as e:
                err = str(e)
            self._lib_syncing = False
            self._library_loading = False
            self.libraryLoadingChanged.emit()
            self._library_rebuild()
            if err and not quiet:
                self.toast.emit(self.tr("资产库同步失败") + ": " + err[:120])
            if self._lib_sync_again:
                self._lib_sync_again = False
                self._library_sync(full=False, quiet=True)

        threading.Thread(target=work, daemon=True).start()

    @Slot(result="QVariantList")
    def libraryItems(self):
        """资产列表：直接返回缓存（加上正在进行的操作文字）；还没有缓存时先回空列表，后台算好后发 libraryChanged。"""
        if _meshy is None:
            return []
        cache = self._lib_cache
        if cache is None:
            self._library_rebuild()
            return []
        jobs = self._lib_jobs
        return [dict(a, job=jobs.get(a["id"], "")) for a in cache]

    @Slot(result="QVariantMap")
    def libraryStatus(self):
        st = _meshy.library.status() if _meshy is not None else {"count": 0, "synced_at": 0, "last_error": ""}
        return {**st, "syncing": bool(self._lib_syncing)}

    @Slot()
    def refreshLibrary(self):
        self._library_sync(full=False)

    def _library_job(self, asset_id, label, fn):
        """后台跑 fn()，卡片上显示 label；fn 返回 (ok, 提示)。"""
        if asset_id in self._lib_jobs:
            return
        self._lib_jobs[asset_id] = label
        self.libraryChanged.emit()

        def work():
            try:
                ok, msg = fn()
            except Exception as e:
                ok, msg = False, str(e)
            self._lib_jobs.pop(asset_id, None)
            self._library_rebuild()
            if msg:
                if ok:
                    self.toast.emit(msg)
                else:
                    self._sigInfo.emit(self.tr("资产库"), msg[:800])

        threading.Thread(target=work, daemon=True).start()

    @Slot(str)
    def importLibraryItem(self, asset_id):
        """下载（如需）并导入 Houdini。"""
        def run():
            got = _meshy.library.ensure_model(asset_id, _meshy.library.houdini_format(asset_id))
            self._lib_jobs[asset_id] = self.tr("导入中…")
            self.libraryChanged.emit()
            args = {"model_path": got["model"]}
            if got["texture_dir"]:
                args["texture_dir"] = got["texture_dir"]
            res = self._exec_houdini_tool("import_3d_asset", args)
            if isinstance(res, dict) and res.get("success"):
                return True, self.tr("已导入 Houdini")
            return False, str((res or {}).get("error") or "导入失败")
        self._library_job(asset_id, self.tr("下载中…"), run)

    @Slot(str, str)
    def exportLibraryItem(self, asset_id, fmt):
        """选一个目录，把模型（指定格式）+ 贴图（或图片资产的图片）复制过去。"""
        from PySide6.QtWidgets import QFileDialog
        last = QSettings().value("library/export_dir", "") or os.path.expanduser("~")
        dest = QFileDialog.getExistingDirectory(None, self.tr("导出到…"), str(last))
        if not dest:
            return
        QSettings().setValue("library/export_dir", dest)

        def run():
            out = _meshy.library.export(asset_id, dest, formats=[fmt or "glb"])
            try:
                self._open_path(out["dir"])
            except Exception:
                pass
            return True, self.tr("已导出到") + " " + out["dir"]
        self._library_job(asset_id, self.tr("导出中…"), run)

    @Slot(str)
    def revealLibraryItem(self, asset_id):
        r = _meshy.library.get(asset_id) if _meshy is not None else None
        if r is None:
            return
        d = _meshy.config.asset_path(r["id"])
        if os.path.isdir(d):
            try:
                self._open_path(d)
            except Exception as e:
                self.toast.emit(str(e))

    @Slot(str)
    def useLibraryItemInChat(self, asset_id):
        """把资产引用放进输入框，让 Agent 接着用（导入到别处 / 改材质 / 重拓扑 / 以它为参考重新生成）。"""
        r = _meshy.library.get(asset_id) if _meshy is not None else None
        if r is None:
            return
        label = _meshy.library.KIND_LABELS.get(r["kind"], r["kind"])
        prompt = (r.get("prompt") or "").strip()
        text = self.tr("用资产库里的%s %s%s：") % (label, r["id"], "（%s）" % prompt[:60] if prompt else "")
        self.composePrefill(text)
        self.setLibraryOpen(False)

    @Slot(result="QVariantMap")
    def meshyAccount(self):
        """返回账号连接状态供 UI 展示。balance: -1 表示未校验/未知。"""
        connected = False
        masked = ""
        if _meshy is not None:
            try:
                connected = _meshy.has_api_key()
                masked = _meshy.masked_key() if connected else ""
            except Exception:
                pass
        return {"connected": bool(connected), "key": masked,
                "balance": int(self._meshy_balance)}

    @Slot()
    def syncMeshyAccount(self):
        """后台校验 Key 并拉取账号余额（credits）。完成后发 meshyAccountChanged。"""
        if _meshy is None or self._meshy_account_busy:
            self.meshyAccountChanged.emit()
            return
        if not _meshy.has_api_key():
            self._meshy_balance = -1
            self.meshyAccountChanged.emit()
            return
        self._meshy_account_busy = True

        def work():
            res = {"connected": True, "balance": -1, "error": ""}
            try:
                r = _meshy.run_network("meshy_balance", {})
                if isinstance(r, dict) and r.get("success"):
                    res["balance"] = int((r.get("data") or {}).get("balance", -1))
                else:
                    res["error"] = (r or {}).get("error", "校验失败")
            except Exception as e:
                res["error"] = str(e)
            try:
                self._sigMeshyAccount.emit(json.dumps(res, default=str))
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    @Slot(str)
    def _ui_meshy_account(self, js):
        try:
            d = json.loads(js)
        except Exception:
            d = {}
        self._meshy_account_busy = False
        bal = d.get("balance", -1)
        try:
            self._meshy_balance = int(bal)
        except Exception:
            self._meshy_balance = -1
        err = d.get("error")
        if err:
            self.toast.emit(self.tr("Meshy 账号校验失败") + ": " + str(err)[:120])
        self.meshyAccountChanged.emit()

    @Slot()
    def openMeshyLogin(self):
        """打开 API Key 对话框（登录 = 填入账号的 API Key）。"""
        try:
            self.openApiKeyDialog.emit("meshy")
        except Exception as e:
            print("[controller] open meshy login failed:", e)

    @Slot()
    def meshyLogout(self):
        """退出登录：清除 Key，重置账号与资产库状态。"""
        if _meshy is not None:
            try:
                _meshy.clear_api_key()
            except Exception as e:
                print("[controller] meshy logout failed:", e)
        self._meshy_balance = -1
        if _meshy is not None:
            _meshy.library.reset()
        self._lib_cache = []
        self.meshyAccountChanged.emit()
        self.libraryChanged.emit()
        self.toast.emit(self.tr("已退出 Meshy 账号"))

