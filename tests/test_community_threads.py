# -*- coding: utf-8 -*-
"""社区帖子（client 的帖子接口、forum 起草、community_draft_thread 确认卡、「社区」面板的后台调用）：全部离线，HTTP 打桩。"""
import json
import threading
import time
from pathlib import Path

import pytest

from houdini_agent.community import client, forum
from houdini_agent.core.app_tools import community_tools as ct

PNG = bytes.fromhex("89504e470d0a1a0a") + b"\0" * 64


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.content = json.dumps(self._body).encode()

    def json(self):
        return self._body


class FakeHTTP:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, method, url, json=None, params=None, data=None, headers=None, timeout=None):
        body = b""
        if data is not None and hasattr(data, "read"):
            while True:
                chunk = data.read(65536)
                if not chunk:
                    break
                body += chunk
        path = url.split("/api/community", 1)[-1]
        call = {"method": method, "path": path, "json": json, "params": params, "headers": dict(headers or {}), "body": body}
        self.calls.append(call)
        r = self.routes.get((method, path))
        if r is None:
            return Resp(404, {"error": "not_found", "message": "没有这个接口"})
        return r(call) if callable(r) else r


@pytest.fixture
def http(monkeypatch):
    def install(routes):
        fake = FakeHTTP(routes)
        monkeypatch.setattr(client.requests, "request", fake)
        return fake
    monkeypatch.setenv("HA_COMMUNITY_URL", "http://127.0.0.1:8001/api/community")
    return install


@pytest.fixture
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("unexpected network call: %r %r" % (a, k))
    monkeypatch.setattr(client.requests, "request", boom)


def _img(tmp_path, name="shot.png", size=None):
    p = tmp_path / name
    p.write_bytes(PNG if size is None else b"\x89PNG" + b"\0" * size)
    return p


# ---------------- client：帖子接口 ----------------

def test_list_threads_params_and_auth(http):
    fake = http({("GET", "/threads"): Resp(200, {"items": [], "total": 0, "page": 2, "per": 20})})
    client.list_threads(category="question", sort="bogus", q="  vellum ", page=2, per=999)
    c = fake.calls[-1]
    assert c["params"] == {"sort": "active", "page": 2, "per": 50, "category": "question", "q": "vellum"}
    assert "Authorization" not in c["headers"]                 # 没登录：匿名浏览
    client.store_login("tok", {"id": 3, "name": "kazama"})
    client.list_threads(author="me", following=True)
    c = fake.calls[-1]
    assert c["headers"]["Authorization"] == "Bearer tok" and c["params"]["author"] == "me" and c["params"]["following"] == 1


def test_create_update_thread_validation(http, no_network):
    client.store_login("tok", {})
    with pytest.raises(client.CommunityError, match="标题"):
        client.create_thread({"category": "question", "title": "短", "body": "x"})
    with pytest.raises(client.CommunityError, match="分区"):
        client.create_thread({"category": "nope", "title": "一个够长的标题", "body": "x"})
    with pytest.raises(client.CommunityError, match="正文不能超过"):
        client.create_thread({"category": "share", "title": "一个够长的标题", "body": "x" * 20001})
    with pytest.raises(client.CommunityError, match="回复内容不能为空"):
        client.add_reply(1, "   ")


def test_thread_crud_payloads(http):
    client.store_login("tok", {})
    th = {"id": 7, "title": "一个够长的标题", "category": "question"}
    fake = http({
        ("POST", "/threads"): Resp(200, {"thread": th}),
        ("PUT", "/threads/7"): Resp(200, {"thread": dict(th, title="改过的标题啊")}),
        ("POST", "/threads/7/like"): Resp(200, {"liked": True, "like_count": 3}),
        ("POST", "/threads/7/solve"): Resp(200, {"thread": dict(th, solved=True)}),
        ("POST", "/threads/7/replies"): Resp(200, {"reply": {"id": 90, "floor": 1}}),
        ("DELETE", "/replies/90"): Resp(200, {"ok": True}),
    })
    assert client.create_thread({"category": "question", "title": " 一个够长的标题 ", "body": "正文",
                                 "tags": ["Vellum"], "attachments": ["m1"]})["id"] == 7
    assert fake.calls[0]["json"] == {"category": "question", "title": "一个够长的标题", "body": "正文",
                                     "tags": ["vellum"], "attachments": ["m1"]}
    client.update_thread(7, {"title": "改过的标题啊"})
    assert fake.calls[1]["json"] == {"title": "改过的标题啊"}         # 部分更新只发改了的字段
    assert client.like_thread(7, True) == {"liked": True, "like_count": 3}
    assert fake.calls[2]["json"] == {"on": True}
    client.solve_thread(7, None)
    assert fake.calls[3]["json"] == {"reply_id": None}
    client.add_reply(7, "谢谢", quote_id="12")
    assert fake.calls[4]["json"] == {"body": "谢谢", "quote_id": 12}
    client.delete_reply(90)
    assert fake.calls[5]["method"] == "DELETE"
    with pytest.raises(client.CommunityError):
        client.get_thread("../me")


def test_upload_media_multipart(http, tmp_path):
    client.store_login("tok", {})
    fake = http({("POST", "/media"): Resp(200, {"media": {"id": "A" * 16, "kind": "image", "name": "shot.png", "size": 72,
                                                          "url": "/api/community/media/" + "A" * 16}, "quota": {}})})
    d = client.upload_media(str(_img(tmp_path)), "image")
    assert d["media"]["id"] == "A" * 16
    c = fake.calls[0]
    assert c["headers"]["Content-Type"].startswith("multipart/form-data; boundary=")
    assert b'name="kind"\r\n\r\nimage\r\n' in c["body"]
    assert b'name="file"; filename="shot.png"\r\nContent-Type: image/png' in c["body"] and PNG in c["body"]
    assert client.media_markdown(d["media"]) == "![shot](/api/community/media/%s)" % ("A" * 16)


def test_upload_media_local_checks(no_network, tmp_path):
    client.store_login("tok", {})
    with pytest.raises(client.CommunityError, match="找不到文件"):
        client.upload_media(str(tmp_path / "nope.png"), "image")
    bad = tmp_path / "x.bmp"
    bad.write_bytes(b"BM" * 10)
    with pytest.raises(client.CommunityError, match="PNG"):
        client.upload_media(str(bad), "image")
    with pytest.raises(client.CommunityError, match="5 MB") as e:
        client.upload_media(str(_img(tmp_path, "big.png", 5 * 1024 * 1024 + 1)), "image")
    assert e.value.code == "too_large"


def test_media_download_and_quota_error(http):
    client.store_login("tok", {})
    http({("POST", "/media/m1/download"): Resp(200, {"url": "/api/community/dl/abc", "quota": {}}),
          ("POST", "/media/m2/download"): Resp(403, {"error": "quota_download", "message": "本月下载额度不够"})})
    assert client.media_download("m1")["url"] == "http://127.0.0.1:8001/api/community/dl/abc"
    with pytest.raises(client.CommunityError) as e:
        client.media_download("m2")
    assert e.value.code == "quota_download" and "额度" in str(e.value)
    assert client.is_logged_in()                     # 额度错误不会清掉登录


def test_notifications_profile_users_bio(http):
    client.store_login("tok", {"id": 3, "name": "kazama", "quota": {"plan": "free"}})
    fake = http({
        ("GET", "/notifications"): Resp(200, {"items": [], "unread": 2, "more": False}),
        ("GET", "/notifications/unread"): Resp(200, {"unread": 2}),
        ("POST", "/notifications/read"): Resp(200, {"unread": 0}),
        ("GET", "/users/9"): Resp(200, {"user": {"id": 9}, "stats": {}}),
        ("GET", "/users"): Resp(200, {"items": [{"id": 9, "name": "Mira", "avatar": ""}]}),
        ("POST", "/me"): Resp(200, {"id": 3, "name": "kazama", "bio": "做特效的"}),
    })
    client.notifications(before=51, unread_only=True)
    assert fake.calls[0]["params"] == {"per": 30, "before": 51, "unread": 1}
    assert client.notifications_unread() == 2
    assert client.notifications_read(all_=True) == 0 and fake.calls[2]["json"] == {"all": True}
    assert client.user_profile(9)["user"]["id"] == 9 and "Authorization" not in fake.calls[3]["headers"]
    assert client.search_users("") == [] and len(fake.calls) == 4      # 空查询不联网
    assert client.search_users("Mi", 101)[0]["name"] == "Mira"
    assert fake.calls[4]["params"] == {"q": "Mi", "thread": 101}
    u = client.set_bio(" 做特效的 ")
    assert fake.calls[5]["json"] == {"bio": "做特效的"} and u["bio"] == "做特效的" and u["quota"] == {"plan": "free"}


def test_unauthorized_clears_login(http):
    client.store_login("tok", {})
    http({("GET", "/notifications/unread"): Resp(401, {"error": "unauthorized"})})
    with pytest.raises(client.CommunityError) as e:
        client.notifications_unread()
    assert e.value.code == "unauthorized" and not client.is_logged_in()


# ---------------- forum：起草与正文里的图片 ----------------

def test_prepare_validates(tmp_path):
    img = _img(tmp_path)
    with pytest.raises(forum.DraftError, match="分区"):
        forum.prepare({"category": "announce", "title": "一个够长的标题", "body": "x"})
    with pytest.raises(forum.DraftError, match="标签"):
        forum.prepare({"category": "question", "title": "一个够长的标题", "body": "x", "tags": ["中文"]})
    bad = tmp_path / "virus.exe"
    bad.write_bytes(b"MZ")
    with pytest.raises(forum.DraftError, match="附件"):
        forum.prepare({"category": "question", "title": "一个够长的标题", "body": "x", "attachments": [str(bad)]})
    d = forum.prepare({"category": "question", "title": "一个够长的标题", "body": "x", "tags": ["Vellum", "vellum"],
                       "images": [str(img), img.as_uri()]})
    assert d["tags"] == ["vellum"] and len(d["images"]) == 1          # 同一张图（路径 / file:// 写法）只算一次


def test_link_images_rewrites_paths(tmp_path):
    a, b = _img(tmp_path, "a.png"), _img(tmp_path, "b.png")
    body = "看图：\n![视口](%s)\n![另一种写法](%s)\n![去掉的](C:/x/removed.png)\n结尾" % (a, str(a).replace("\\", "/"))
    up = [{"path": str(a), "media": {"id": "A" * 16, "name": "a.png"}},
          {"path": str(b), "media": {"id": "B" * 16, "name": "b.png"}}]
    out = forum.link_images(body, up)
    assert out.count("/api/community/media/" + "A" * 16) == 2
    assert "removed.png" not in out and str(a) not in out
    assert out.endswith("![b](/api/community/media/%s)" % ("B" * 16))      # 没引用的图接在末尾


# ---------------- community_draft_thread：确认前不上传 ----------------

class _Sig:
    def __init__(self):
        self.args = []

    def emit(self, *a):
        self.args.append(a)


def _fake_controller():
    from houdini_agent.ui.mixins.community_forum_mixin import ControllerCommunityForumMixin
    from houdini_agent.ui.mixins.community_mixin import ControllerCommunityMixin

    class C(ControllerCommunityMixin, ControllerCommunityForumMixin):
        def __init__(self):
            self._sigCommunityCard = _Sig()
            self._sigCommunityUpdate = _Sig()
            self._sigCommunity = _Sig()
            self._sigForum = _Sig()
            self.toast = _Sig()
            self.feedback = []
            self.stop = False

        def tr(self, s):
            return s

        def app_stop_requested(self):
            return self.stop

        def app_enqueue_feedback(self, text, label="", sid=None):
            self.feedback.append(text)
    return C()


def _draft_kw(tmp_path):
    hip = tmp_path / "scene.hiplc"
    hip.write_bytes(b"HIP" * 50)
    img1, img2 = _img(tmp_path, "viewport.png"), _img(tmp_path, "extra.png")
    return {"category": "question", "title": "Vellum 布料边缘抖动", "tags": ["vellum"],
            "body": "布料一直抖。\n![视口](%s)\n![多余](%s)" % (img1, img2),
            "images": [str(img1), str(img2)], "attachments": [str(hip)]}


def test_draft_thread_cli_and_validation(no_network, tmp_path):
    r = ct.handle(None, "community_draft_thread", {"category": "question", "title": "短", "body": "x"})
    assert not r["success"] and "标题" in r["error"]
    r = ct.handle(object(), "community_draft_thread", _draft_kw(tmp_path))
    assert not r["success"] and "桌面 App" in r["error"]
    names = [t["function"]["name"] for t in ct.TOOLS]
    assert "community_draft_thread" in names and "community_draft_thread" in ct.DEFERRED


def test_draft_thread_card_confirm_posts(http, tmp_path):
    pytest.importorskip("PySide6")
    client.store_login("tok", {"name": "kazama"})
    ids = iter(["I" * 16, "F" * 16])
    fake = http({
        ("POST", "/media"): lambda c: Resp(200, {"media": {"id": next(ids), "name": "x"}, "quota": {}}),
        ("POST", "/threads"): lambda c: Resp(200, {"thread": {"id": 42, "title": c["json"]["title"], "category": "question"}}),
    })
    ctl = _fake_controller()
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("r", ct.handle(ctl, "community_draft_thread", _draft_kw(tmp_path))))
    th.start()
    for _ in range(100):
        if ctl._sigCommunityCard.args:
            break
        time.sleep(0.02)
    (cid, js), = ctl._sigCommunityCard.args
    block = json.loads(js)
    assert block["kind"] == "community_thread" and len(block["images"]) == 2 and block["logged_in"] is True
    time.sleep(0.4)
    assert fake.calls == [] and th.is_alive()           # 用户没点之前：不上传，工具在等
    # 用户在卡片上改了标题、去掉第二张图
    ctl.communityThreadPost(cid, json.dumps({"category": "question", "title": "Vellum 布料在碰撞体边缘抖动",
                                             "body": block["body"], "tags": ["vellum"], "images": [0], "attachments": [0]}))
    th.join(10)
    assert not th.is_alive()
    r = out["r"]
    assert r["success"] and "thread.html?id=42" in r["result"] and r["data"]["id"] == 42
    kinds = [c["body"].split(b'name="kind"\r\n\r\n', 1)[1][:5] for c in fake.calls if c["path"] == "/media"]
    assert kinds == [b"image", b"file\r"]
    post = fake.calls[-1]["json"]
    assert post["title"] == "Vellum 布料在碰撞体边缘抖动" and post["attachments"] == ["F" * 16]
    assert "/api/community/media/" + "I" * 16 in post["body"] and "extra.png" not in post["body"]
    assert ":\\" not in post["body"] and ":/" not in post["body"].replace("/api/", "")   # 本机路径不会发出去
    patches = [json.loads(a[1]) for a in ctl._sigCommunityUpdate.args]
    assert patches[-1]["state"] == "done" and patches[-1]["thread_url"].endswith("id=42")


def test_draft_thread_cancel_and_bad_edit(no_network, tmp_path):
    pytest.importorskip("PySide6")
    from houdini_agent.ui.mixins import community_mixin as cm
    client.store_login("tok", {})
    ctl = _fake_controller()
    ctl.stop = True                                     # Agent 已停止：工具先返回，卡片留着
    r = ct.handle(ctl, "community_draft_thread", _draft_kw(tmp_path))
    assert r["success"] and "新消息" in r["result"]
    cid = ctl._sigCommunityCard.args[0][0]
    ctl.communityThreadPost(cid, json.dumps({"title": "短"}))          # 卡片上改坏了：只提示，不联网
    assert "标题" in json.loads(ctl._sigCommunityUpdate.args[-1][1])["error"] and cm.card_alive(cid)
    ctl.communityCancel(cid)
    assert not cm.card_alive(cid) and ctl.feedback and "取消了发帖" in ctl.feedback[0]


# ---------------- 「社区」面板：后台调用 ----------------

def _wait_forum(ctl, n=1):
    for _ in range(200):
        if len(ctl._sigForum.args) >= n:
            break
        time.sleep(0.02)
    return [json.loads(a[0]) for a in ctl._sigForum.args]


def test_forum_slot_dispatch(http):
    pytest.importorskip("PySide6")
    http({("GET", "/threads/5"): Resp(200, {"thread": {"id": 5, "title": "t"}}),
          ("POST", "/threads/5/like"): Resp(401, {"error": "unauthorized"})})
    client.store_login("tok", {})
    ctl = _fake_controller()
    ctl.communityForum("r1", "thread", json.dumps({"id": 5}))
    ctl.communityForum("r2", "nope", "{}")
    res = {d["rid"]: d for d in _wait_forum(ctl, 2)}
    assert res["r1"]["ok"] and res["r1"]["data"]["thread"]["id"] == 5
    assert not res["r2"]["ok"] and res["r2"]["code"] == "invalid"
    ctl.communityForum("r3", "like", json.dumps({"id": 5, "on": True}))
    res = {d["rid"]: d for d in _wait_forum(ctl, 3)}
    assert res["r3"]["code"] == "unauthorized" and not client.is_logged_in()
