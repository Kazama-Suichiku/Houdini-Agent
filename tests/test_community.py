# -*- coding: utf-8 -*-
"""社区发布（houdini_agent/community + community_tools + community_mixin）：全部离线，HTTP 打桩。"""
import io
import json
import re
import threading
import time
import zipfile
from pathlib import Path

import pytest

from houdini_agent.community import bundle, client, publish
from houdini_agent.core.app_tools import community_tools as ct

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "houdini_agent" / "plugins" / "core" / "skills" / "community-publish"

PNG = bytes.fromhex("89504e470d0a1a0a") + b"\0" * 64

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Stone wall</title>
<link rel="stylesheet" href="style.css"></head><body>
<h1>Stone wall</h1><img src="media/hero.png" alt=""><a href="https://www.sidefx.com/">SideFX</a>
<a href="#usage">usage</a></body></html>"""


# ---------------- helpers ----------------

class Resp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.content = json.dumps(self._body).encode()

    def json(self):
        return self._body


class FakeHTTP:
    """requests.request 替身：按 (method, path) 回应，记录每次请求（读完流式请求体）。"""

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
        self.calls.append({"method": method, "url": url, "path": path, "json": json, "params": params,
                           "headers": dict(headers or {}), "body": body,
                           "length": len(data) if data is not None and hasattr(data, "__len__") else None})
        r = self.routes.get((method, path))
        if r is None:
            return Resp(404, {"error": "not_found", "message": "没有这个接口"})
        return r(self.calls[-1]) if callable(r) else r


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


def make_draft(slug="stone-wall", page=PAGE, files=("stone_wall.hda",)):
    d = bundle.drafts_root() / slug
    (d / "site" / "media").mkdir(parents=True, exist_ok=True)
    (d / "files").mkdir(parents=True, exist_ok=True)
    (d / "site" / "index.html").write_text(page, encoding="utf-8")
    (d / "site" / "style.css").write_text("body{color:#222}", encoding="utf-8")
    (d / "site" / "media" / "hero.png").write_bytes(PNG)
    (d / "site" / "cover.png").write_bytes(PNG)
    for f in files:
        (d / "files" / f).write_bytes(b"HDA" * 100)
    return d


class Session:
    def __init__(self):
        self.history = [
            {"role": "user", "content": "做个石墙 HDA"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "1", "function": {"name": "run_skill", "arguments": "{}"}},
                {"id": "2", "function": {"name": "create_nodes_batch", "arguments": "{}"}}]},
            {"role": "assistant", "content": [{"type": "tool_use", "name": "save_as_hda", "input": {}}]},
            {"role": "assistant", "tool_calls": [{"function": {"name": "create_nodes_batch"}},
                                                 {"function": {"name": "community_create_draft"}}]},
        ]


class Ctx:
    """app_tools 的 ctx 替身：一个 Houdini 实例 + 会话历史；发布卡由 card 回调决定结果。"""

    def __init__(self, card=None):
        self._houdini_instances = [{"houdini": "21.0.440", "hip_path": "D:/proj/stone_wall.hip", "active": True}]
        self.app_session = Session()
        self.cards = []
        self._card = card

    def app_active_instance(self):
        return dict(self._houdini_instances[0])

    def app_community_card(self, prep):
        self.cards.append(prep)
        return self._card(prep) if self._card else {"state": "waiting", "text": ""}


# ---------------- bundle: 校验 + 打包 ----------------

def test_scan_and_build_bundle(tmp_path):
    d = make_draft()
    scan = bundle.scan_draft(d)
    assert scan["site_files"] == 4 and scan["cover"].endswith("cover.png")
    assert [f["name"] for f in scan["files"]] == ["stone_wall.hda"]
    extra = tmp_path / "demo.hiplc"
    extra.write_bytes(b"hip")
    scan = bundle.scan_draft(d, [str(extra)])
    out = bundle.build_bundle(scan, tmp_path / "b.zip")
    with zipfile.ZipFile(out) as z:
        names = sorted(z.namelist())
    assert names == ["files/demo.hiplc", "files/stone_wall.hda", "site/cover.png", "site/index.html",
                     "site/media/hero.png", "site/style.css"]


@pytest.mark.parametrize("page,needle", [
    (PAGE.replace("media/hero.png", "C:/Users/me/hero.png"), "本机文件路径"),
    (PAGE.replace("media/hero.png", "file:///D:/x.png"), "本机文件路径"),
    (PAGE.replace("media/hero.png", "media/missing.png"), "引用的文件不存在"),
    (PAGE.replace("media/hero.png", "../secret.png"), "site/ 以外"),
    (PAGE.replace("<h1>", "<h1>{{Tool name}}"), "占位符"),
    (PAGE + "<script>var k='sk-abcdefghijklmnopqrstuvwxyz123456';</script>", "API Key"),
])
def test_scan_rejects_bad_pages(page, needle):
    d = make_draft(page=page)
    with pytest.raises(bundle.BundleError) as e:
        bundle.scan_draft(d)
    assert needle in str(e.value)


def test_scan_limits(monkeypatch):
    d = make_draft()
    with pytest.raises(bundle.BundleError, match="index.html"):
        bundle.scan_draft(d.parent / "nope")
    monkeypatch.setattr(bundle, "MAX_SITE_FILES", 3)
    with pytest.raises(bundle.BundleError, match="最多 3 个文件"):
        bundle.scan_draft(d)
    monkeypatch.setattr(bundle, "MAX_SITE_FILES", 500)
    monkeypatch.setattr(bundle, "MAX_FILE_BYTES", 100)
    with pytest.raises(bundle.BundleError, match="单个不能超过 200 MB"):
        bundle.scan_draft(d)
    monkeypatch.setattr(bundle, "MAX_FILE_BYTES", 200 * bundle.MB)
    for i in range(10):
        (d / "files" / ("f%d.zip" % i)).write_bytes(b"z")
    with pytest.raises(bundle.BundleError, match="最多 10 个"):
        bundle.scan_draft(d)


def test_scan_rejects_executables_and_duplicates(tmp_path):
    d = make_draft()
    exe = tmp_path / "setup.exe"
    exe.write_bytes(b"MZ")
    with pytest.raises(bundle.BundleError, match="可执行文件"):
        bundle.scan_draft(d, [str(exe)])
    dup = tmp_path / "stone_wall.hda"
    dup.write_bytes(b"x")
    with pytest.raises(bundle.BundleError, match="重名"):
        bundle.scan_draft(d, [str(dup)])


def test_meta_validation():
    m = bundle.check_meta("  石墙  生成器 ", "一句话", "Terrain, HDA procedural", "")
    assert m == {"title": "石墙 生成器", "summary": "一句话", "tags": ["terrain", "hda", "procedural"], "app": "houdini"}
    for kw, msg in (({"title": ""}, "缺少标题"), ({"title": "x" * 81}, "最多 80"),
                    ({"title": "a", "summary": "y" * 141}, "最多 140"),
                    ({"title": "a", "tags": ["地形"]}, "不合规"),
                    ({"title": "a", "tags": list("abcdefg")}, "最多 6"),
                    ({"title": "a", "app": "maya"}, "houdini / unreal / other")):
        with pytest.raises(bundle.BundleError, match=msg):
            bundle.check_meta(**kw)


def test_draft_dir_guards():
    assert bundle.draft_dir("stone-wall") == bundle.drafts_root().resolve() / "stone-wall"
    with pytest.raises(bundle.BundleError):
        bundle.draft_dir("../evil")
    with pytest.raises(bundle.BundleError, match="必须放在"):
        bundle.draft_dir("C:/Windows")


# ---------------- provenance ----------------

def test_provenance_filled_from_host_and_history(monkeypatch):
    monkeypatch.setattr(publish, "agent_version", lambda: "3.0.4")
    p = publish.build_provenance(Ctx(), "houdini")
    assert p["app_version"] == "21.0.440" and p["agent_version"] == "3.0.4"
    assert p["provenance"] == {"generated_by_agent": True, "host": "Houdini 21.0.440", "scene": "stone_wall.hip",
                               "tools_used": ["create_nodes_batch", "save_as_hda"], "published_from": "app"}


def test_provenance_unreal_line(monkeypatch):
    from houdini_agent.core import hosts
    monkeypatch.setattr(hosts, "connected_apps", lambda ctl: [
        {"id": "unreal", "name": "Unreal Engine",
         "lines": ["Unreal Editor 5.7.1 — project D:/UE/Forest/Forest.uproject (level /Game/Maps/Main)"]}])
    h = publish.host_info(object(), "unreal")
    assert h == {"host": "Unreal Editor 5.7.1", "app_version": "5.7.1", "scene": "Forest.uproject"}
    assert publish.host_info(object(), "houdini") == {"host": "", "app_version": "", "scene": ""}


# ---------------- tools: 到卡片为止不联网 ----------------

def test_tools_registered_and_deferred():
    from houdini_agent.core import app_tools
    from houdini_agent.core.app_tools import tool_search
    names = set(app_tools.names(app_tools.all_schemas(include_deferred=True)))
    assert ct.DEFERRED <= names
    assert not (ct.DEFERRED & set(app_tools.names(app_tools.all_schemas())))
    assert ct.DEFERRED <= tool_search.deferred_name_set()
    assert "community_my_posts" in app_tools.readonly_names()
    assert "community_prepare_publish" not in app_tools.readonly_names()


def test_create_draft_from_template():
    r = ct.handle(None, "community_create_draft", {"slug": "stone-wall"})
    assert r["success"], r
    idx = Path(r["data"]["index"])
    assert idx.read_text(encoding="utf-8") == (SKILL / "template.html").read_text(encoding="utf-8")
    idx.write_text("mine", encoding="utf-8")
    r = ct.handle(None, "community_create_draft", {"slug": "stone-wall"})
    assert r["success"] and idx.read_text(encoding="utf-8") == "mine"
    assert not ct.handle(None, "community_create_draft", {"slug": "Bad Slug!"})["success"]


def test_prepare_shows_card_without_upload(no_network, monkeypatch):
    monkeypatch.setattr(publish, "agent_version", lambda: "3.0.4")
    make_draft()
    ctx = Ctx()
    r = ct.handle(ctx, "community_prepare_publish", {
        "draft": "stone-wall", "title": "石墙生成器", "summary": "沿曲线生成石墙", "tags": ["hda", "Terrain"]})
    assert r["success"] and "不要重复调用" in r["result"]
    assert len(ctx.cards) == 1
    prep = ctx.cards[0]
    assert prep["meta"]["tags"] == ["hda", "terrain"]
    assert prep["meta"]["provenance"]["scene"] == "stone_wall.hip"
    block = publish.card_block("cp1", prep)
    assert block["kind"] == "community_publish" and block["state"] == "pending"
    assert block["preview"].startswith("file:///") and block["preview"].endswith("/site/index.html")
    assert block["files"] == [{"name": "stone_wall.hda", "size": 300}]
    assert "path" not in json.dumps(block["files"])


def test_prepare_validation_error_no_card(no_network):
    make_draft(page=PAGE.replace("media/hero.png", "media/gone.png"))
    ctx = Ctx()
    r = ct.handle(ctx, "community_prepare_publish", {"draft": "stone-wall", "title": "t", "summary": "s"})
    assert not r["success"] and "引用的文件不存在" in r["error"] and not ctx.cards
    r = ct.handle(object(), "community_prepare_publish", {"draft": "stone-wall", "title": "t", "summary": "s"})
    assert not r["success"]


def test_prepare_card_outcomes_map_to_tool_result(no_network):
    make_draft()
    done = Ctx(card=lambda p: {"state": "done", "text": "已发布", "data": {"id": "k3x9a2b1"}})
    assert ct.handle(done, "community_prepare_publish", {"draft": "stone-wall", "title": "t", "summary": "s"}) \
        == {"success": True, "result": "已发布", "error": "", "data": {"id": "k3x9a2b1"}}
    failed = Ctx(card=lambda p: {"state": "failed", "text": "坏了"})
    assert not ct.handle(failed, "community_prepare_publish", {"draft": "stone-wall", "title": "t", "summary": "s"})["success"]
    r = ct.handle(Ctx(), "community_prepare_update", {"title": "t", "summary": "s", "draft": "stone-wall"})
    assert not r["success"] and "post_id" in r["error"]
    meta = Ctx()
    r = ct.handle(meta, "community_prepare_update", {"post_id": "k3x9a2b1", "title": "t", "summary": "s", "meta_only": True})
    assert r["success"] and meta.cards[0]["meta_only"] and not meta.cards[0]["draft"]


# ---------------- 确认后的上传 ----------------

def _parse_multipart(call):
    ctype = call["headers"]["Content-Type"]
    boundary = ctype.split("boundary=", 1)[1].encode()
    parts = {}
    for chunk in call["body"].split(b"--" + boundary):
        if b"Content-Disposition" not in chunk:
            continue
        head, _, data = chunk.partition(b"\r\n\r\n")
        name = re.search(rb'name="([^"]+)"', head).group(1).decode()
        parts[name] = (head, data[:-2] if data.endswith(b"\r\n") else data)
    return parts


def test_confirm_uploads_multipart(http, monkeypatch):
    monkeypatch.setattr(publish, "agent_version", lambda: "3.0.4")
    make_draft()
    client.store_login("tok123", {"id": 3, "name": "kazama"})
    post = {"id": "k3x9a2b1", "status": "published", "title": "石墙生成器"}
    fake = http({("POST", "/posts"): Resp(200, {"post": post})})
    prep = publish.prepare(Ctx(), {"draft": "stone-wall", "title": "石墙生成器", "summary": "沿曲线生成石墙",
                                   "tags": ["hda"]})
    assert fake.calls == []                     # prepare 不联网
    seen = []
    res = publish.run_upload(prep, on_progress=lambda s, p: seen.append((s, p)))
    assert res["url"] == "http://127.0.0.1:8001/community/post.html?id=k3x9a2b1"
    (call,) = fake.calls
    assert call["method"] == "POST" and call["url"] == "http://127.0.0.1:8001/api/community/posts"
    assert call["headers"]["Authorization"] == "Bearer tok123"
    assert call["length"] == len(call["body"])
    parts = _parse_multipart(call)
    assert set(parts) == {"meta", "bundle"}
    meta = json.loads(parts["meta"][1].decode("utf-8"))
    assert meta["title"] == "石墙生成器" and meta["tags"] == ["hda"] and meta["app"] == "houdini"
    assert meta["agent_version"] == "3.0.4" and meta["app_version"] == "21.0.440"
    assert meta["provenance"]["published_from"] == "app" and meta["provenance"]["generated_by_agent"] is True
    assert b'filename="bundle.zip"' in parts["bundle"][0]
    with zipfile.ZipFile(io.BytesIO(parts["bundle"][1])) as z:
        assert "site/index.html" in z.namelist() and "files/stone_wall.hda" in z.namelist()
    assert seen[-1] == ("上传", 100)
    assert not list(bundle.work_dir().glob("*.zip"))       # 临时包已删除
    text = publish.outcome_text(prep, res)
    assert "k3x9a2b1" in text and "已公开" in text


def test_update_meta_only_has_no_bundle(http):
    client.store_login("tok", {})
    fake = http({("PUT", "/posts/k3x9a2b1"): Resp(200, {"post": {"id": "k3x9a2b1", "status": "published"}})})
    prep = publish.prepare(Ctx(), {"post_id": "k3x9a2b1", "title": "新标题", "summary": "s", "meta_only": True},
                           mode="update")
    publish.run_upload(prep)
    parts = _parse_multipart(fake.calls[0])
    assert set(parts) == {"meta"}


def test_upload_requires_login_and_reports_server_errors(http):
    make_draft()
    prep = publish.prepare(Ctx(), {"draft": "stone-wall", "title": "t", "summary": "s"})
    with pytest.raises(client.CommunityError, match="登录"):
        publish.run_upload(prep)
    client.store_login("tok", {})
    http({("POST", "/posts"): Resp(403, {"error": "banned", "message": "账号已被封禁"})})
    with pytest.raises(client.CommunityError, match="封禁"):
        publish.run_upload(prep)
    http({("POST", "/posts"): Resp(401, {"error": "unauthorized", "message": "请先登录"})})
    with pytest.raises(client.CommunityError):
        publish.run_upload(prep)
    assert not client.is_logged_in()             # 401 清掉失效 token


# ---------------- 登录与 token 持久化 ----------------

def test_email_login_persists_token(http, isolated_paths):
    fake = http({("POST", "/auth/email/start"): Resp(200, {"ok": True, "dev": True}),
                 ("POST", "/auth/email/verify"): Resp(200, {"token": "T0K", "user": {"id": 7, "name": "ann"}, "created": True}),
                 ("GET", "/me"): Resp(200, {"id": 7, "name": "ann", "approved_posts": 1,
                                            "avatar": "/api/community/avatars/7?v=ab"}),
                 ("POST", "/me"): Resp(200, {"id": 7, "name": "Annie"}),
                 ("POST", "/auth/logout"): Resp(200, {"ok": True})})
    client.email_start("ann@example.com")
    assert fake.calls[0]["json"] == {"email": "ann@example.com"} and "Authorization" not in fake.calls[0]["headers"]
    res = client.email_verify("ann@example.com", "123456")
    assert res["user"]["name"] == "ann" and res["created"] is True and client.saved_token() == "T0K"
    ini = isolated_paths / "config" / "community.ini"
    assert ini.is_file() and "token:T0K" in ini.read_text(encoding="utf-8")
    u = client.me()
    assert u["approved_posts"] == 1
    assert u["avatar"] == "http://127.0.0.1:8001/api/community/avatars/7?v=ab"      # 本站相对地址补全
    assert client.saved_user()["avatar"] == u["avatar"]
    assert fake.calls[-1]["headers"]["Authorization"] == "Bearer T0K"
    assert client.rename("Annie")["name"] == "Annie" and client.saved_user()["name"] == "Annie"
    with pytest.raises(client.CommunityError, match="2–32"):
        client.rename("a")
    client.logout()
    assert not client.is_logged_in() and client.saved_user() == {}
    with pytest.raises(client.CommunityError, match="有效的邮箱"):
        client.email_start("nope")


def test_github_poll_flow(http):
    n = {"i": 0}

    def poll(call):
        n["i"] += 1
        return Resp(200, {"pending": True}) if n["i"] < 3 else Resp(200, {"token": "GH", "user": {"name": "octo"}})
    fake = http({("GET", "/auth/poll"): poll})
    state = client.new_github_state()
    assert client.github_start_url(state) == "http://127.0.0.1:8001/api/community/auth/github/start?state=" + state
    res = client.github_wait(state, sleep=lambda s: None)
    assert res == {"user": {"name": "octo"}, "created": False} and client.saved_token() == "GH"
    assert fake.calls[0]["params"] == {"state": state}
    assert client.github_wait("x", should_stop=lambda: True) is None


def test_my_posts_tool(http):
    assert not ct.handle(None, "community_my_posts", {})["success"]
    client.store_login("tok", {})
    fake = http({("GET", "/posts"): Resp(200, {"items": [
        {"id": "k3x9a2b1", "title": "石墙", "status": "published", "likes": 2, "downloads": 5, "works": 1, "not_works": 0,
         "updated_at": 1765000000}], "total": 1})})
    r = ct.handle(None, "community_my_posts", {})
    assert r["success"] and "k3x9a2b1" in r["result"] and "已公开" in r["result"]
    assert fake.calls[0]["params"]["author"] == "me"


# ---------------- 发布卡（mixin）：确认前不上传，结果作为工具结果返回 ----------------

class _Sig:
    def __init__(self):
        self.args = []

    def emit(self, *a):
        self.args.append(a)


def _fake_controller():
    from houdini_agent.ui.mixins.community_mixin import ControllerCommunityMixin

    class C(ControllerCommunityMixin):
        def __init__(self):
            self._sigCommunityCard = _Sig()
            self._sigCommunityUpdate = _Sig()
            self._sigCommunity = _Sig()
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


def _run_tool_in_thread(ctl, kw):
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("r", ct.handle(ctl, "community_prepare_publish", kw)))
    th.start()
    for _ in range(100):
        if ctl._sigCommunityCard.args:
            break
        time.sleep(0.02)
    return th, out


def test_card_confirm_uploads_and_returns_result(http):
    pytest.importorskip("PySide6")
    make_draft()
    client.store_login("tok", {"name": "kazama"})
    fake = http({("POST", "/posts"): Resp(200, {"post": {"id": "k3x9a2b1", "status": "published"}})})
    ctl = _fake_controller()
    th, out = _run_tool_in_thread(ctl, {"draft": "stone-wall", "title": "石墙", "summary": "s"})
    (cid, js), = ctl._sigCommunityCard.args
    block = json.loads(js)
    assert block["kind"] == "community_publish" and block["logged_in"] is True
    time.sleep(0.4)
    assert fake.calls == [] and th.is_alive()        # 用户没点之前：不上传，工具在等
    ctl.communityPublish(cid)
    th.join(10)
    assert not th.is_alive()
    r = out["r"]
    assert r["success"] and "k3x9a2b1" in r["result"] and "已公开" in r["result"]
    assert len(fake.calls) == 1 and ctl.feedback == []
    patches = [json.loads(a[1]) for a in ctl._sigCommunityUpdate.args]
    assert patches[-1]["state"] == "done" and patches[-1]["post_url"].endswith("id=k3x9a2b1")


def test_card_cancel_and_late_result_goes_to_feedback(http, monkeypatch):
    pytest.importorskip("PySide6")
    from houdini_agent.ui.mixins import community_mixin as cm
    make_draft()
    ctl = _fake_controller()
    th, out = _run_tool_in_thread(ctl, {"draft": "stone-wall", "title": "石墙", "summary": "s"})
    cid = ctl._sigCommunityCard.args[0][0]
    ctl.communityCancel(cid)
    th.join(5)
    assert out["r"]["success"] and "取消" in out["r"]["result"] and not cm.card_alive(cid)

    # Agent 被停止：工具先返回，用户之后点发布 → 结果作为新消息
    client.store_login("tok", {})
    http({("POST", "/posts"): Resp(200, {"post": {"id": "zz", "status": "published"}})})
    ctl2 = _fake_controller()
    ctl2.stop = True
    r = ct.handle(ctl2, "community_prepare_publish", {"draft": "stone-wall", "title": "石墙", "summary": "s"})
    assert r["success"] and "新消息" in r["result"]
    cid2 = ctl2._sigCommunityCard.args[0][0]
    assert cm.card_alive(cid2)
    ctl2.communityPublish(cid2)
    for _ in range(200):
        if ctl2.feedback:
            break
        time.sleep(0.02)
    assert ctl2.feedback and "zz" in ctl2.feedback[0] and "已公开" in ctl2.feedback[0]


def test_card_publish_needs_login(no_network):
    pytest.importorskip("PySide6")
    make_draft()
    ctl = _fake_controller()
    ctl.stop = True
    ct.handle(ctl, "community_prepare_publish", {"draft": "stone-wall", "title": "石墙", "summary": "s"})
    cid = ctl._sigCommunityCard.args[0][0]
    ctl.communityPublish(cid)
    assert ctl.toast.args and json.loads(ctl._sigCommunityUpdate.args[-1][1]) == {"logged_in": False}
    ctl.communityCancel(cid)


# ---------------- skill ----------------

def test_skill_and_template_files():
    from houdini_agent.skills import _load_all, _registry, run_skill
    _load_all()
    assert "community-publish" in _registry
    md = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    refs = set(re.findall(r"'resource': '([^']+)'", md)) | {"template.html"}
    assert "template.html" in md
    for ref in refs:
        assert (SKILL / ref).is_file(), ref
    assert ct.TEMPLATE == SKILL / "template.html" and ct.TEMPLATE.is_file()
    for name in ("community_create_draft", "community_prepare_publish", "community_prepare_update", "community_my_posts"):
        assert name in md
    r = run_skill("community-publish", {"resource": "template.html"})
    assert r["success"] and "#E85D3A" in r["result"] and "prefers-color-scheme:dark" in r["result"]
    assert len((SKILL / "template.html").read_text(encoding="utf-8")) < 20000     # run_skill 读资源上限


def test_template_validates_once_placeholders_are_filled():
    tpl = (SKILL / "template.html").read_text(encoding="utf-8")
    assert "localStorage" not in tpl.split("<script>", 1)[1] and "fetch(" not in tpl
    d = make_draft(page=tpl, files=())
    with pytest.raises(bundle.BundleError, match="占位符"):
        bundle.scan_draft(d)
    filled = re.sub(r"\{\{[^{}\n]{1,80}\}\}", "x", tpl)
    (d / "site" / "index.html").write_text(filled, encoding="utf-8")
    scan = bundle.scan_draft(d)
    assert scan["files"] == [] and any("工程文件" in w for w in scan["warnings"])


def test_route_in_system_prompt():
    from houdini_agent.core.system_prompt import ROUTES, build_system_prompt
    assert any("community-publish" in names for _, names in ROUTES)
    assert "`community-publish`" in build_system_prompt(language="en")
