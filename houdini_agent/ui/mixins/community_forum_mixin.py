# -*- coding: utf-8 -*-
"""ControllerCommunityForumMixin — 「社区」面板（帖子 / 回复 / 通知 / 个人主页）的后台调用。

界面调 communityForum(rid, op, args_json)：在子线程里调 community.client，结果（带 rid）经 _sigForum 回到主线程，
再由 communityForumResult 信号发给界面：{rid, op, ok, data} 或 {rid, op, ok: false, error, code}。
网络请求都不在主线程上做。登录失效（401）时 client 已清掉本地 token，这里再通知账号状态变化。
"""

import json
import os
import threading
import time

from PySide6.QtCore import Slot

from houdini_agent.community import client as _client


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _bool_or_none(v):
    return None if v is None else bool(v)


# op -> fn(args)；args 是界面传来的 dict
_OPS = {
    "categories": lambda a: _client.thread_categories(),
    "list": lambda a: _client.list_threads(category=str(a.get("category") or ""), sort=str(a.get("sort") or "active"),
                                           q=str(a.get("q") or ""), page=_int(a.get("page"), 1),
                                           per=_int(a.get("per"), 20), tag=str(a.get("tag") or ""),
                                           author=a.get("author") or "", following=bool(a.get("following"))),
    "thread": lambda a: {"thread": _client.get_thread(a.get("id"))},
    "replies": lambda a: _client.list_replies(a.get("id"), page=_int(a.get("page"), 1), per=_int(a.get("per"), 50)),
    "create": lambda a: {"thread": _client.create_thread(a)},
    "update": lambda a: {"thread": _client.update_thread(a.get("id"), {k: v for k, v in a.items() if k != "id"})},
    "delete": lambda a: _client.delete_thread(a.get("id")),
    "like": lambda a: _client.like_thread(a.get("id"), _bool_or_none(a.get("on"))),
    "follow": lambda a: _client.follow_thread(a.get("id"), _bool_or_none(a.get("on"))),
    "report": lambda a: _client.report_thread(a.get("id"), str(a.get("reason") or "")),
    "solve": lambda a: {"thread": _client.solve_thread(a.get("id"), a.get("reply_id"))},
    "reply": lambda a: {"reply": _client.add_reply(a.get("id"), str(a.get("body") or ""), a.get("quote_id"))},
    "reply_edit": lambda a: {"reply": _client.update_reply(a.get("id"), str(a.get("body") or ""))},
    "reply_delete": lambda a: _client.delete_reply(a.get("id")),
    "reply_like": lambda a: _client.like_reply(a.get("id"), _bool_or_none(a.get("on"))),
    "reply_report": lambda a: _client.report_reply(a.get("id"), str(a.get("reason") or "")),
    "upload": lambda a: _client.upload_media(str(a.get("path") or ""), str(a.get("kind") or "image")),
    "download": lambda a: _client.media_download(a.get("id")),
    "notifications": lambda a: _client.notifications(before=_int(a.get("before")), per=_int(a.get("per"), 30),
                                                     unread_only=bool(a.get("unread"))),
    "unread": lambda a: {"unread": _client.notifications_unread()},
    "read": lambda a: {"unread": _client.notifications_read(a.get("ids") or [], all_=bool(a.get("all")))},
    "profile": lambda a: _client.user_profile(a.get("id")),
    "user_replies": lambda a: _client.user_replies(a.get("id"), page=_int(a.get("page"), 1)),
    "users": lambda a: {"items": _client.search_users(str(a.get("q") or ""), a.get("thread") or 0)},
    "bio": lambda a: {"user": _client.set_bio(str(a.get("bio") or ""))},
}


class ControllerCommunityForumMixin:
    @Slot(str, str, str)
    def communityForum(self, rid, op, args_json):
        rid, op = str(rid), str(op)
        try:
            args = json.loads(args_json or "{}")
            if not isinstance(args, dict):
                args = {}
        except ValueError:
            args = {}
        fn = _OPS.get(op)
        if fn is None:
            self._forum_emit({"rid": rid, "op": op, "ok": False, "error": "未知操作：%s" % op, "code": "invalid"})
            return
        self._forum_bg(rid, op, lambda: fn(args))

    def _forum_bg(self, rid, op, fn):
        def work():
            try:
                out = {"rid": rid, "op": op, "ok": True, "data": fn()}
            except _client.CommunityError as e:
                out = {"rid": rid, "op": op, "ok": False, "error": str(e), "code": e.code}
            except Exception as e:
                out = {"rid": rid, "op": op, "ok": False, "error": "%s：%s" % (type(e).__name__, e), "code": ""}
            self._forum_emit(out)
        threading.Thread(target=work, daemon=True, name="community-forum-" + op).start()

    def _forum_emit(self, payload):
        try:
            self._sigForum.emit(json.dumps(payload, ensure_ascii=False, default=str))
        except Exception:
            pass

    @Slot(str)
    def _ui_forum_result(self, js):
        try:
            d = json.loads(js)
        except ValueError:
            return
        if d.get("code") == "unauthorized" and not _client.is_logged_in():
            self.communityAccountChanged.emit()
        self.communityForumResult.emit(js)

    @Slot(str)
    def communityForumPasteImage(self, rid):
        """把剪贴板里的图片存成 PNG 再上传（结果同 communityForum 的 upload）。读剪贴板必须在主线程。"""
        rid = str(rid)
        try:
            from PySide6.QtGui import QGuiApplication
            img = QGuiApplication.clipboard().image()
        except Exception as e:
            self._forum_emit({"rid": rid, "op": "upload", "ok": False, "error": "读取剪贴板失败：%s" % e, "code": ""})
            return
        if img.isNull():
            self._forum_emit({"rid": rid, "op": "upload", "ok": False, "error": "剪贴板里没有图片", "code": "invalid"})
            return
        from houdini_agent.community import bundle as _bundle
        stem = str(_bundle.work_dir() / ("paste_%d" % int(time.time() * 1000)))
        path = stem + ".png"
        ok = img.save(path, "PNG")
        if ok and os.path.getsize(path) > _client.IMAGE_MAX:     # 大截图存 PNG 超过 5 MB：改存 JPG
            os.remove(path)
            path = stem + ".jpg"
            ok = img.save(path, "JPG", 90)
        if not ok:
            self._forum_emit({"rid": rid, "op": "upload", "ok": False, "error": "保存剪贴板图片失败", "code": ""})
            return

        def fn():
            try:
                return _client.upload_media(path, "image")
            finally:
                try:
                    os.remove(path)
                except OSError:
                    pass
        self._forum_bg(rid, "upload", fn)
