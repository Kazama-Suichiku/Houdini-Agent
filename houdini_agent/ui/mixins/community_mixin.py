# -*- coding: utf-8 -*-
"""ControllerCommunityMixin — Houdini Agent 社区：账号（设置页 / 发布卡里登录）与聊天里的发布确认卡。

发布卡（block kind = community_publish）由 community_prepare_publish / _update 工具在 agent 线程上
通过 app_community_card() 创建，然后像 ask_question 一样等用户操作：
- 用户点「发布」→ 子线程打包上传，卡片显示进度；完成后结果作为工具结果返回给 Agent。
- 用户点「取消」→ 工具返回"已取消"。
- 等太久或 Agent 被停止 → 工具先返回"卡片在等用户"，卡片继续可用；之后的结果走
  app_enqueue_feedback 作为新消息发给 Agent（与 Meshy 转入后台的流程一致）。
上传只在用户点击后发生；工具本身从不联网上传。

发帖卡（block kind = community_thread，community_draft_thread 工具）走同一套等待流程：用户可以在卡片上改
分区 / 标题 / 正文 / 标签、去掉图片或附件，点「发帖」（communityThreadPost）后才上传并发出。
"""

import json
import threading
import uuid

from PySide6.QtCore import Slot

from houdini_agent.community import bundle as _bundle
from houdini_agent.community import client as _client
from houdini_agent.community import forum as _forum
from houdini_agent.community import publish as _publish
from houdini_agent.community import preview_server as _preview_server

# cid -> 卡片登记（模块级：会话恢复时 sessions_mixin._sanitize_rows 据此判断卡片是否还活着）
CARDS = {}
WAIT_SECONDS = 900          # 工具最多等用户 15 分钟，之后转为"结果稍后发来"


def card_alive(cid):
    return cid in CARDS


class ControllerCommunityMixin:
    # ================= 发布卡（agent 线程调用） =================

    def app_community_card(self, prep):
        cid = "cp" + uuid.uuid4().hex[:10]
        return self._community_show(cid, {"type": "publish", "prep": prep}, _publish.card_block(cid, prep))

    def app_community_thread_card(self, draft):
        """发帖确认卡：community_draft_thread 工具在 agent 线程上调用，等用户确认 / 取消。"""
        cid = "ct" + uuid.uuid4().hex[:10]
        return self._community_show(cid, {"type": "thread", "draft": draft}, _forum.card_block(cid, draft))

    def _community_cancel_text(self, entry):
        if entry.get("type") == "thread":
            return _forum.outcome_text(entry["draft"], cancelled=True)
        return _publish.outcome_text(entry["prep"], cancelled=True)

    def _community_show(self, cid, extra, block):
        entry = {"cid": cid, "block": None, "bm": None, "evt": threading.Event(),
                 "result": None, "waiting": True, "busy": False, "lock": threading.Lock(),
                 "stop": threading.Event()}
        entry.update(extra)
        CARDS[cid] = entry
        block["logged_in"] = _client.is_logged_in()
        self._sigCommunityCard.emit(cid, json.dumps(block, ensure_ascii=False, default=str))
        waited = 0.0
        while True:
            if entry["evt"].wait(timeout=0.3):
                return entry["result"]
            waited += 0.3
            stop = self.app_stop_requested()
            if waited >= WAIT_SECONDS or stop:
                with entry["lock"]:
                    if entry["result"] is not None:
                        return entry["result"]
                    entry["waiting"] = False
                return {"state": "waiting",
                        "text": "（Agent 已停止，卡片仍可用。）" if stop else ""}

    # ---- 主线程：把卡片放进当前回复（routed：落在发起工具的那个会话里） ----
    @Slot(str, str)
    def _ui_community_card(self, cid, js):
        entry = CARDS.get(cid)
        if entry is None:
            return
        try:
            block = json.loads(js)
        except Exception:
            return
        entry["block"] = block
        entry["bm"] = getattr(self, "_bm", None)
        self._blocks.append(block)
        self._flush()
        try:
            self._notify_background_wait()
        except Exception:
            pass

    def _community_patch(self, cid, **fields):
        """（任意线程）更新卡片字段 → 主线程刷新。"""
        try:
            self._sigCommunityUpdate.emit(cid, json.dumps(fields, ensure_ascii=False, default=str))
        except Exception:
            pass

    @Slot(str, str)
    def _ui_community_update(self, cid, js):
        try:
            fields = json.loads(js)
        except Exception:
            return
        entry = CARDS.get(cid)
        touched = []
        if entry is not None and entry.get("block") is not None:
            entry["block"].update(fields)
            if entry.get("bm") is not None:
                touched.append(entry["bm"])
        # 会话切走再切回时行会重建：在当前显示的行里按 cid 找到同一张卡一并更新
        try:
            for it in self._view_model._items:
                bm = (it.get("payload") or {}).get("bm")
                for b in (getattr(bm, "_b", None) or []):
                    if b.get("kind") in ("community_publish", "community_thread") and b.get("cid") == cid:
                        if b is not (entry or {}).get("block"):
                            b.update(fields)
                        if bm not in touched:
                            touched.append(bm)
        except Exception:
            pass
        for bm in touched:
            try:
                bm.sync(list(bm._b))
            except Exception:
                pass

    def _community_finish(self, entry, result):
        """记录结果：工具还在等就直接返回给它，否则作为新消息发给 Agent。"""
        with entry["lock"]:
            entry["result"] = result
            waiting = entry["waiting"]
        entry["evt"].set()
        if not waiting:
            label = "社区发帖" if entry.get("type") == "thread" else "社区发布"
            self.app_enqueue_feedback("【%s】" % label + result["text"], label)
        CARDS.pop(entry["cid"], None)

    # ================= 发布卡按钮（界面调用） =================

    @Slot(str)
    def communityPublish(self, cid):
        entry = CARDS.get(str(cid))
        if entry is None:
            self.toast.emit(self.tr("这张发布卡已失效，请让 Agent 重新准备发布"))
            self._community_patch(str(cid), state="expired")
            return
        if entry["busy"] or entry.get("type") != "publish":
            return
        if not _client.is_logged_in():
            self.toast.emit(self.tr("请先登录社区账号"))
            self._community_patch(cid, logged_in=False)
            return
        entry["busy"] = True
        prep = entry["prep"]
        self._community_patch(cid, state="uploading", progress=0, stage="检查草稿", error="", logged_in=True)

        def prog(stage, pct):
            self._community_patch(cid, stage=stage, progress=int(pct))

        def work():
            try:
                res = _publish.run_upload(prep, on_progress=prog, should_stop=entry["stop"].is_set)
            except (_bundle.BundleError, _client.CommunityError) as e:
                code = getattr(e, "code", "")
                entry["busy"] = False
                if code == "cancelled":
                    self._community_patch(cid, state="cancelled", stage="", progress=0)
                    self._community_finish(entry, {"state": "cancelled",
                                                   "text": _publish.outcome_text(prep, cancelled=True)})
                    return
                # 可重试：卡片回到待发布并显示原因（登录失效时显示登录框）
                self._community_patch(cid, state="pending", stage="", progress=0, error=str(e),
                                      logged_in=_client.is_logged_in())
                if code == "unauthorized":
                    self._sigCommunity.emit(json.dumps({"kind": "logout"}))
                return
            except Exception as e:
                entry["busy"] = False
                self._community_patch(cid, state="pending", stage="", progress=0, error="发布失败：%s" % e)
                return
            post = res["post"]
            self._community_patch(cid, state="done", stage="", progress=100, post_url=res["url"],
                                  post_id=post.get("id", ""), post_status=post.get("status", ""))
            self._community_finish(entry, {"state": "done", "text": _publish.outcome_text(prep, res),
                                           "data": {"id": post.get("id"), "url": res["url"],
                                                    "status": post.get("status")}})

        threading.Thread(target=work, daemon=True, name="community-upload").start()

    @Slot(str)
    def communityCancel(self, cid):
        entry = CARDS.get(str(cid))
        if entry is None:
            self._community_patch(str(cid), state="expired")
            return
        if entry["busy"]:
            entry["stop"].set()             # 上传线程在下一块数据时中断，并自己收尾
            return
        self._community_patch(cid, state="cancelled")
        self._community_finish(entry, {"state": "cancelled", "text": self._community_cancel_text(entry)})

    @Slot(str, str)
    def communityThreadPost(self, cid, edits_json):
        """发帖卡上的「发帖」：edits_json 是用户在卡片上改过的 {category, title, body, tags, images, attachments}。"""
        cid = str(cid)
        entry = CARDS.get(cid)
        if entry is None:
            self.toast.emit(self.tr("这张发帖卡已失效，请让 Agent 重新起草"))
            self._community_patch(cid, state="expired")
            return
        if entry["busy"] or entry.get("type") != "thread":
            return
        if not _client.is_logged_in():
            self.toast.emit(self.tr("请先登录社区账号"))
            self._community_patch(cid, logged_in=False)
            return
        try:
            edits = json.loads(edits_json or "{}")
            if not isinstance(edits, dict):
                edits = {}
        except ValueError:
            edits = {}
        try:
            _forum.apply_edits(entry["draft"], edits)
        except _forum.DraftError as e:
            self._community_patch(cid, error=str(e))
            return
        entry["busy"] = True
        draft = entry["draft"]
        self._community_patch(cid, state="uploading", progress=0, stage="准备", error="", logged_in=True)

        def prog(stage, pct):
            self._community_patch(cid, stage=stage, progress=int(pct))

        def work():
            try:
                res = _forum.run_post(draft, edits, on_progress=prog, should_stop=entry["stop"].is_set)
            except (_forum.DraftError, _client.CommunityError) as e:
                code = getattr(e, "code", "")
                entry["busy"] = False
                if code == "cancelled":
                    self._community_patch(cid, state="cancelled", stage="", progress=0)
                    self._community_finish(entry, {"state": "cancelled", "text": self._community_cancel_text(entry)})
                    return
                self._community_patch(cid, state="pending", stage="", progress=0, error=str(e),
                                      logged_in=_client.is_logged_in())
                if code == "unauthorized":
                    self._sigCommunity.emit(json.dumps({"kind": "logout"}))
                return
            except Exception as e:
                entry["busy"] = False
                self._community_patch(cid, state="pending", stage="", progress=0, error="发帖失败：%s" % e)
                return
            t = res["thread"]
            self._community_patch(cid, state="done", stage="", progress=100, thread_url=res["url"],
                                  thread_id=t.get("id", 0), title=t.get("title", draft["title"]))
            self._community_finish(entry, {"state": "done", "text": _forum.outcome_text(draft, res),
                                           "data": {"id": t.get("id"), "url": res["url"]}})

        threading.Thread(target=work, daemon=True, name="community-thread").start()

    @Slot(str, result=str)
    def communityPreviewUrl(self, url):
        """发布卡 iframe 用的预览地址：草稿 file:// 地址换成本机预览服务器的 http 地址
        （sandbox iframe 里 file:// 页面引用的本地图片会被拦掉）。"""
        try:
            return _preview_server.http_url(url)
        except Exception as e:
            print("[community] preview server failed:", e)
            return str(url or "")

    @Slot(str)
    def communityPreview(self, url):
        """在系统浏览器打开草稿介绍页（file:///…/index.html）或作品页。"""
        u = str(url or "")
        if u.startswith(("file:", "http://", "https://")):
            self._open_browser(u)

    # ================= 账号 =================

    @Slot(result="QVariantMap")
    def communityAccount(self):
        u = _client.saved_user()
        return {"loggedIn": _client.is_logged_in(), "user": u, "site": _client.site_base(),
                "myPostsUrl": _client.my_posts_url(),
                "github": bool(getattr(self, "_community_github", True)),
                "githubWaiting": bool(getattr(self, "_community_gh_state", ""))}

    def _community_bg(self, fn, kind):
        def work():
            try:
                payload = fn() or {}
                payload.setdefault("kind", kind)
                payload["ok"] = True
            except _client.CommunityError as e:
                payload = {"kind": kind, "ok": False, "error": str(e), "code": e.code}
            except Exception as e:
                payload = {"kind": kind, "ok": False, "error": str(e)}
            try:
                self._sigCommunity.emit(json.dumps(payload, ensure_ascii=False, default=str))
            except Exception:
                pass
        threading.Thread(target=work, daemon=True, name="community-" + kind).start()

    @Slot()
    def communityRefresh(self):
        """后台：读服务端配置（是否开放 GitHub 登录）并校验 token。"""
        def fn():
            out = {}
            try:
                out["github"] = bool(_client.server_config().get("github", True))
            except _client.CommunityError:
                pass
            if _client.is_logged_in():
                try:
                    out["user"] = _client.me()
                except _client.CommunityError as e:
                    if e.code != "unauthorized":
                        raise
            return out
        self._community_bg(fn, "refresh")

    @Slot(str)
    def communityEmailStart(self, email):
        self._community_bg(lambda: (_client.email_start(email), {"email": email})[1], "email_sent")

    @Slot(str, str)
    def communityEmailVerify(self, email, code):
        self._community_bg(lambda: _client.email_verify(email, code), "login")

    @Slot()
    def communityGithubLogin(self):
        state = _client.new_github_state()
        self._community_gh_state = state
        self._open_browser(_client.github_start_url(state))
        self.communityAccountChanged.emit()

        def fn():
            res = _client.github_wait(state, should_stop=lambda: getattr(self, "_community_gh_state", "") != state)
            if res is None:
                if getattr(self, "_community_gh_state", "") != state:
                    return {"kind": "github_cancelled"}
                raise _client.CommunityError("GitHub 登录超时，请重试", "timeout")
            return res
        self._community_bg(fn, "login")

    @Slot()
    def communityGithubCancel(self):
        self._community_gh_state = ""
        self.communityAccountChanged.emit()

    @Slot(str)
    def communityRename(self, name):
        self._community_bg(lambda: {"user": _client.rename(name)}, "renamed")

    @Slot()
    def communityLogout(self):
        self._community_gh_state = ""
        self._community_bg(lambda: (_client.logout(), {})[1], "logout")

    @Slot()
    def communityOpenMyPosts(self):
        self._open_browser(_client.my_posts_url(with_login=True))

    @Slot()
    def communityOpenBuy(self):
        """额度不够时去官网购买页（会员 / 加购空间 / 下载流量包）。"""
        self._open_browser(_client.buy_url(with_login=True))

    @Slot(str)
    def _ui_community_event(self, js):
        try:
            d = json.loads(js)
        except Exception:
            return
        kind = d.get("kind")
        if "github" in d:
            self._community_github = bool(d["github"])
        if kind == "login" or (kind == "logout"):
            self._community_gh_state = ""
        if kind == "login" and d.get("ok"):
            who = str((d.get("user") or {}).get("name") or "")
            self.toast.emit((self.tr("社区账号已创建") if d.get("created") else self.tr("已登录社区账号")) + "：" + who)
        elif kind == "login" and d.get("error"):
            self._community_gh_state = ""
        logged = _client.is_logged_in()
        # 打开着的发布卡同步登录状态
        for cid, entry in list(CARDS.items()):
            b = entry.get("block")
            if b is not None and b.get("logged_in") != logged:
                self._ui_community_update(cid, json.dumps({"logged_in": logged}))
        self.communityEvent.emit(json.dumps(d, ensure_ascii=False, default=str))
        self.communityAccountChanged.emit()
