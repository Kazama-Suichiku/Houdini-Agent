# -*- coding: utf-8 -*-
"""
社区后端接口测试（FastAPI TestClient）。不放进主 tests/：主 CI 不装 FastAPI。

运行：python -m pytest deploy/community_server/tests -q
临时数据目录：环境变量 HA_COMMUNITY_TEST_TMP；Windows 上有 D: 盘时默认 D:/ha_community_pytest，否则用 pytest 的 tmp_path。
"""
import io
import json
import logging
import os
import re
import shutil
import stat
import sys
import uuid
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as community  # noqa: E402

ADMIN = "admin@example.com"
CSP = ("sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox allow-forms allow-modals; "
       "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob: https:;")
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x9a\xa0\xa0\x00\x00\x00\x00IEND\xaeB`\x82")


# ---------- 夹具 ----------

def _tmp_base(tmp_path):
    env = os.environ.get("HA_COMMUNITY_TEST_TMP")
    if env:
        return Path(env)
    if os.name == "nt" and os.path.isdir("D:/"):
        return Path("D:/ha_community_pytest")
    return tmp_path


@pytest.fixture
def data_dir(tmp_path):
    d = _tmp_base(tmp_path) / uuid.uuid4().hex[:10]
    d.mkdir(parents=True)
    yield d
    shutil.rmtree(d, ignore_errors=True)
    try:
        d.parent.rmdir()          # 基目录空了就删掉
    except OSError:
        pass


@pytest.fixture
def client(data_dir, monkeypatch, caplog):
    monkeypatch.setenv("HA_COMMUNITY_DATA", str(data_dir))
    monkeypatch.setenv("HA_COMMUNITY_ADMINS", ADMIN)
    for k in ("HA_COMMUNITY_DB", "HA_SMTP_HOST", "HA_GITHUB_CLIENT_ID", "HA_GITHUB_CLIENT_SECRET",
              "HA_COMMUNITY_SECRET", "HA_COMMUNITY_MAX_BUNDLE_MB", "HA_COMMUNITY_MAX_SITE_MB",
              "HA_COMMUNITY_MAX_SITE_FILES", "HA_COMMUNITY_MAX_FILE_MB", "HA_COMMUNITY_MAX_FILES"):
        monkeypatch.delenv(k, raising=False)
    community.RATE.clear()
    caplog.set_level(logging.INFO, logger="ha-community")
    with TestClient(community.app, follow_redirects=False) as c:
        c.caplog = caplog
        yield c
    community.RATE.clear()


def login(c, email):
    r = c.post("/api/community/auth/email/start", json={"email": email})
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "dev": True}
    codes = [m.group(1) for rec in c.caplog.records
             for m in [re.search(r"\[dev\] 验证码 %s: (\d{6})" % re.escape(email), rec.getMessage())] if m]
    assert codes, "dev code not logged"
    r = c.post("/api/community/auth/email/verify", json={"email": email, "code": codes[-1]})
    assert r.status_code == 200, r.text
    return r.json()


def H(token):
    return {"Authorization": "Bearer " + token}


def make_zip(entries, symlinks=()):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(zipfile.ZipInfo(name), data)
        for name, target in symlinks:
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, target)
    return buf.getvalue()


def bundle(title="x", extra=None):
    e = {"site/index.html": "<html><body><h1>%s</h1><img src='img/a.png'></body></html>" % title,
         "site/img/a.png": PNG, "site/cover.png": PNG, "files/tool.hda": b"HDA" * 100}
    e.update(extra or {})
    return make_zip(e)


def publish(c, token, meta=None, data=None, method="post", post_id=None):
    meta = meta if meta is not None else {"title": "石墙", "summary": "s", "tags": ["terrain"], "app": "houdini"}
    files = {"meta": (None, json.dumps(meta))}
    if data is not False:
        files["bundle"] = ("b.zip", data if data is not None else bundle(), "application/zip")
    url = "/api/community/posts" + ("/" + post_id if post_id else "")
    return getattr(c, method)(url, files=files, headers=H(token))


MB = 1024 * 1024


def dl(c, token, pid, name="tool.hda"):
    """登录用户下载：先拿取件链接，再 GET。返回 (ticket 响应, 下载响应或 None)。"""
    r = c.post("/api/community/posts/%s/files/%s/download" % (pid, name), headers=H(token) if token else {})
    if r.status_code != 200:
        return r, None
    return r, c.get(r.json()["url"])


def published_user(c, email="alice@example.com"):
    """登录并发布一篇作品；返回 (token, user, post_id, admin_token)。"""
    admin = login(c, ADMIN)["token"]
    u = login(c, email)
    pid = publish(c, u["token"]).json()["post"]["id"]
    return u["token"], u["user"], pid, admin


# ---------- 基础 / 账号 ----------

def test_config_health_errors(client):
    assert client.get("/api/community/health").json()["ok"] is True
    cfg = client.get("/api/community/config").json()
    assert cfg["github"] is False and cfg["max_bundle_mb"] == 300 and cfg["max_file_mb"] == 200
    assert cfg["quota"]["free_storage"] == 2048 * MB and cfg["quota"]["free_download"] == 2048 * MB
    r = client.get("/api/community/nope")
    assert r.status_code == 404 and r.json()["error"] == "not_found"
    r = client.get("/api/community/me")
    assert r.status_code == 401 and r.json()["error"] == "unauthorized" and r.json()["message"]


def test_email_login(client):
    r = client.post("/api/community/auth/email/start", json={"email": "bad"})
    assert r.status_code == 400 and r.json()["error"] == "invalid"
    d = login(client, "Bob@Example.com".lower())
    assert d["user"]["name"] == "bob" and d["user"]["is_admin"] is False
    tok = d["token"]
    assert client.get("/api/community/me", headers=H(tok)).json()["id"] == d["user"]["id"]
    # 60 秒内重发被拒
    r = client.post("/api/community/auth/email/start", json={"email": "bob@example.com"})
    assert r.status_code == 429 and r.json()["error"] == "rate_limited"
    # 改昵称
    assert client.post("/api/community/me", json={"name": "a"}, headers=H(tok)).status_code == 400
    assert client.post("/api/community/me", json={"name": "Bobby"}, headers=H(tok)).json()["name"] == "Bobby"
    # 管理员
    assert login(client, ADMIN)["user"]["is_admin"] is True
    # token 只存 sha256
    with community.db() as conn:
        hashes = [r[0] for r in conn.execute("SELECT hash FROM tokens")]
    assert community.sha256(tok) in hashes and tok not in hashes
    # 退出
    assert client.post("/api/community/auth/logout", headers=H(tok)).json() == {"ok": True}
    assert client.get("/api/community/me", headers=H(tok)).status_code == 401


def test_email_code_wrong_five_times(client):
    client.post("/api/community/auth/email/start", json={"email": "c@example.com"})
    for _ in range(5):
        r = client.post("/api/community/auth/email/verify", json={"email": "c@example.com", "code": "000000x"})
        assert r.status_code == 400
    code = re.search(r"(\d{6})$", [r for r in client.caplog.records if "c@example.com" in r.getMessage()][-1]
                     .getMessage()).group(1)
    r = client.post("/api/community/auth/email/verify", json={"email": "c@example.com", "code": code})
    assert r.status_code == 400   # 已作废


# ---------- 发布 / 可见性 ----------

def test_publish_is_public_immediately(client):
    admin = login(client, ADMIN)["token"]
    alice = login(client, "alice@example.com")
    r = publish(client, alice["token"])
    assert r.status_code == 200, r.text
    post = r.json()["post"]
    pid = post["id"]
    assert re.match(r"^[a-z0-9]{8}$", pid)
    assert post["status"] == "published" and post["files"] == [{"name": "tool.hda", "size": 300, "downloads": 0}]
    assert "preview_url" not in post and "approved_posts" not in alice["user"]
    assert post["author"]["name"] == "alice"
    # 第一篇就对所有人公开
    assert client.get("/api/community/posts/" + pid).json()["status"] == "published"
    mine = client.get("/api/community/posts?author=me", headers=H(alice["token"])).json()
    assert [p["id"] for p in mine["items"]] == [pid]
    assert client.get("/api/community/posts?author=me").status_code == 401
    # 管理队列只有举报；审核接口已不存在
    q = client.get("/api/community/admin/queue", headers=H(admin)).json()
    assert q == {"reports": []}
    assert client.get("/api/community/admin/queue", headers=H(alice["token"])).status_code == 403
    assert client.post("/api/community/admin/posts/%s/approve" % pid, headers=H(admin)).status_code in (404, 405)
    p2 = publish(client, alice["token"], meta={"title": "第二个"}).json()["post"]
    assert p2["status"] == "published"
    lst = client.get("/api/community/posts").json()
    assert lst["total"] == 2 and lst["page"] == 1 and lst["per"] == 24


def test_legacy_pending_posts_published_on_start(client):
    alice = login(client, "alice@example.com")["token"]
    pid = publish(client, alice).json()["post"]["id"]
    pid2 = publish(client, alice, meta={"title": "旧驳回"}).json()["post"]["id"]
    with community.db() as conn:
        conn.execute("UPDATE posts SET status='pending' WHERE id=?", (pid,))
        conn.execute("UPDATE posts SET status='rejected' WHERE id=?", (pid2,))
    community._initialized.clear()
    community.init_storage()
    assert client.get("/api/community/posts/" + pid).json()["status"] == "published"
    assert client.get("/api/community/posts/" + pid2).status_code == 404


def test_publish_validation(client):
    tok = login(client, "a@example.com")["token"]
    assert publish(client, tok, meta={"summary": "no title"}).json()["error"] == "invalid"
    assert publish(client, tok, meta={"title": "x" * 81}).status_code == 400
    assert publish(client, tok, meta={"title": "t", "tags": ["Bad Tag"]}).status_code == 400
    assert publish(client, tok, meta={"title": "t", "tags": list("abcdefg")}).status_code == 400
    assert publish(client, tok, meta={"title": "t", "app": "maya"}).status_code == 400
    assert publish(client, tok, data=False).status_code == 400
    r = client.post("/api/community/posts", files={"meta": (None, "{}")})
    assert r.status_code == 401


def test_list_filter_search_sort(client):
    tok, user, p1, admin = published_user(client)
    p2 = publish(client, tok, meta={"title": "Unreal 灯光", "summary": "lighting", "tags": ["light"],
                                    "app": "unreal"}).json()["post"]["id"]
    p3 = publish(client, tok, meta={"title": "Other 工具", "tags": ["misc", "light"]}).json()["post"]["id"]
    client.post("/api/community/posts/%s/like" % p3, headers=H(tok))
    client.post("/api/community/posts/%s/feedback" % p2, json={"works": True}, headers=H(tok))
    ids = lambda q: [p["id"] for p in client.get("/api/community/posts" + q).json()["items"]]  # noqa: E731
    assert ids("?app=unreal") == [p2]
    assert set(ids("?tag=light")) == {p2, p3}
    assert ids("?q=LIGHTING") == [p2]
    assert ids("?q=石墙") == [p1]
    assert ids("?sort=top")[0] == p3
    assert ids("?sort=works")[0] == p2
    assert ids("?sort=new")[0] == p3 or len(ids("?sort=new")) == 3
    assert ids("?author=%d" % user["id"]) and len(ids("?per=2&page=2")) == 1
    assert ids("?q=%25") == []
    # liked 字段
    items = client.get("/api/community/posts?sort=top", headers=H(tok)).json()["items"]
    assert items[0]["liked"] is True and items[1]["liked"] is False


def test_update_keeps_download_counts(client):
    tok, _, pid, _ = published_user(client)
    bob = login(client, "bob@example.com")["token"]
    assert dl(client, bob, pid)[1].status_code == 200
    assert client.get("/api/community/posts/" + pid).json()["downloads"] == 1
    data = bundle("v2", {"files/extra.hip": b"HIP", "site/index.html": "<h1>v2</h1>"})
    r = publish(client, tok, meta={"title": "v2"}, data=data, method="put", post_id=pid)
    assert r.status_code == 200, r.text
    post = r.json()["post"]
    assert post["status"] == "published" and post["title"] == "v2"
    assert {f["name"]: f["downloads"] for f in post["files"]} == {"tool.hda": 1, "extra.hip": 0}
    assert post["downloads"] == 1
    assert b"v2" in client.get("/c/%s/index.html" % pid).content
    # 只改 meta
    r = publish(client, tok, meta={"summary": "新简介"}, data=False, method="put", post_id=pid)
    assert r.json()["post"]["summary"] == "新简介" and r.json()["post"]["title"] == "v2"
    # 别人不能改
    other = login(client, "eve@example.com")["token"]
    assert publish(client, other, meta={"title": "x"}, data=False, method="put", post_id=pid).status_code == 403


def test_like_and_feedback(client):
    tok, _, pid, admin = published_user(client)
    assert client.post("/api/community/posts/%s/like" % pid).status_code == 401
    assert client.post("/api/community/posts/%s/like" % pid, headers=H(tok)).json() == {"liked": True, "likes": 1}
    assert client.post("/api/community/posts/%s/like" % pid, headers=H(admin)).json() == {"liked": True, "likes": 2}
    assert client.post("/api/community/posts/%s/like" % pid, headers=H(tok)).json() == {"liked": False, "likes": 1}
    fb = lambda t, v: client.post("/api/community/posts/%s/feedback" % pid, json={"works": v}, headers=H(t))  # noqa
    assert fb(tok, True).json() == {"works": 1, "not_works": 0, "my_feedback": True}
    assert fb(admin, False).json() == {"works": 1, "not_works": 1, "my_feedback": False}
    assert fb(tok, None).json() == {"works": 0, "not_works": 1, "my_feedback": None}
    assert fb(tok, "yes").status_code == 400
    d = client.get("/api/community/posts/" + pid, headers=H(admin)).json()
    assert d["my_feedback"] is False and d["liked"] is True and d["not_works"] == 1


def test_comments(client):
    tok, _, pid, admin = published_user(client)
    bob = login(client, "bob@example.com")["token"]
    url = "/api/community/posts/%s/comments" % pid
    assert client.post(url, json={"body": "hi"}).status_code == 401
    c1 = client.post(url, json={"body": "好用"}, headers=H(bob)).json()["comment"]
    assert c1["parent_id"] is None and c1["author"]["name"] == "bob"
    c2 = client.post(url, json={"body": "谢谢", "parent_id": c1["id"]}, headers=H(tok)).json()["comment"]
    c3 = client.post(url, json={"body": "回复的回复", "parent_id": c2["id"]}, headers=H(bob)).json()["comment"]
    assert c2["parent_id"] == c1["id"] and c3["parent_id"] == c1["id"]
    assert client.post(url, json={"body": " "}, headers=H(bob)).status_code == 400
    assert client.post(url, json={"body": "x" * 2001}, headers=H(bob)).status_code == 400
    items = client.get(url).json()["items"]
    assert [c["id"] for c in items] == [c1["id"], c2["id"], c3["id"]]
    assert client.get("/api/community/posts/" + pid).json()["comments"] == 3
    # 删除：作品作者可以删别人的评论；别人不能删
    eve = login(client, "eve@example.com")["token"]
    assert client.delete("/api/community/comments/%d" % c1["id"], headers=H(eve)).status_code == 403
    assert client.delete("/api/community/comments/%d" % c1["id"], headers=H(tok)).json() == {"ok": True}
    items = client.get(url).json()["items"]
    assert items[0]["deleted"] is True and items[0]["body"] == "" and items[0]["author"] is None
    assert client.get("/api/community/posts/" + pid).json()["comments"] == 2
    # 每分钟 5 条
    for i in range(3):
        assert client.post(url, json={"body": "n%d" % i}, headers=H(bob)).status_code == 200
    r = client.post(url, json={"body": "too many"}, headers=H(bob))
    assert r.status_code == 429 and r.json()["error"] == "rate_limited"


def test_download_requires_login_and_counts(client):
    tok, _, pid, _ = published_user(client)
    # 匿名不能下载；旧的直链也没有了
    r, _ = dl(client, None, pid)
    assert r.status_code == 401
    assert client.get("/api/community/posts/%s/files/tool.hda" % pid).status_code in (404, 405)
    bob = login(client, "bob@example.com")["token"]
    r, f = dl(client, bob, pid)
    assert f.status_code == 200 and f.content == b"HDA" * 100
    assert f.headers["content-disposition"].startswith("attachment")
    assert r.json()["quota"]["download"]["used"] == 300
    # 同一小时内重复下载只计一次下载数，同月不重复扣额度
    r, _ = dl(client, bob, pid)
    assert r.json()["quota"]["download"]["used"] == 300
    assert client.get("/api/community/posts/" + pid).json()["files"][0]["downloads"] == 1
    eve = login(client, "eve@example.com")["token"]
    dl(client, eve, pid)
    assert client.get("/api/community/posts/" + pid).json()["downloads"] == 2
    with community.db() as conn:
        conn.execute("UPDATE dl_hits SET ts=ts-3601")
    dl(client, bob, pid)
    assert client.get("/api/community/posts/" + pid).json()["downloads"] == 3
    # 作者下载自己的作品不计额度
    r, _ = dl(client, tok, pid)
    assert r.json()["quota"]["download"]["used"] == 0
    # 取件链接过期 / 乱写
    with community.db() as conn:
        conn.execute("UPDATE dl_tickets SET expires_at=0")
    url = r.json()["url"]
    assert client.get(url).status_code == 410
    assert client.get("/api/community/dl/garbage").status_code == 410
    assert dl(client, bob, pid, "nope.hda")[0].status_code == 404
    assert dl(client, bob, pid, "..%2Fsite")[0].status_code == 404


def test_download_quota_and_credit(client, monkeypatch):
    monkeypatch.setenv("HA_COMMUNITY_FREE_DOWNLOAD_MB", str(500 / MB))      # 500 字节
    tok, _, p1, admin = published_user(client)
    p2 = publish(client, tok, meta={"title": "二"}).json()["post"]["id"]
    bob = login(client, "bob@example.com")
    assert dl(client, bob["token"], p1)[1].status_code == 200            # 300
    r, _ = dl(client, bob["token"], p2)                                   # 再 300 > 剩 200
    assert r.status_code == 402 and r.json()["error"] == "quota_download" and "重置" in r.json()["message"]
    # 管理员给 1 KB 流量包：超出部分从流量包扣
    uid = bob["user"]["id"]
    r = client.post("/api/community/admin/users/%d/plan" % uid, json={"add_credit_mb": 1024 / MB}, headers=H(admin))
    assert r.status_code == 200 and r.json()["quota"]["download"]["credit"] == 1024
    r, f = dl(client, bob["token"], p2)
    assert f.status_code == 200
    q = r.json()["quota"]["download"]
    assert q["used"] == 500 and q["credit"] == 1024 - 100
    # 下个月重新计（模拟：把记录挪到上个月）
    with community.db() as conn:
        conn.execute("UPDATE dl_usage SET month='2000-01'")
    me = client.get("/api/community/me", headers=H(bob["token"])).json()
    assert me["quota"]["download"]["used"] == 0 and me["quota"]["download"]["resets_at"] > community.now()
    # 会员额度更大
    monkeypatch.setenv("HA_COMMUNITY_MEMBER_DOWNLOAD_MB", "1")
    r = client.post("/api/community/admin/users/%d/plan" % uid, json={"plan": "member", "days": 30}, headers=H(admin))
    q = r.json()["quota"]
    assert q["plan"] == "member" and q["plan_until"] > community.now() and q["download"]["limit"] == MB
    # 会员过期自动回到免费
    with community.db() as conn:
        conn.execute("UPDATE users SET plan_until=1 WHERE id=?", (uid,))
    assert client.get("/api/community/me", headers=H(bob["token"])).json()["quota"]["plan"] == "free"
    # 只有管理员能改
    assert client.post("/api/community/admin/users/%d/plan" % uid, json={"plan": "member"},
                       headers=H(bob["token"])).status_code == 403
    assert client.post("/api/community/admin/users/%d/plan" % uid, json={"plan": "vip"},
                       headers=H(admin)).status_code == 400
    info = client.get("/api/community/admin/users/%d" % uid, headers=H(admin)).json()
    assert info["user"]["email"] == "bob@example.com" and "quota" in info


def test_storage_quota(client, monkeypatch):
    monkeypatch.setenv("HA_COMMUNITY_FREE_STORAGE_MB", str(5000 / MB))      # 5000 字节
    alice = login(client, "alice@example.com")
    tok = alice["token"]
    big = bundle("大", {"files/big.bin": b"x" * 3000})
    r = publish(client, tok, data=big)
    assert r.status_code == 200, r.text
    pid = r.json()["post"]["id"]
    me = client.get("/api/community/me", headers=H(tok)).json()
    used = me["quota"]["storage"]["used"]
    assert 3000 < used < 5000 and me["quota"]["storage"]["limit"] == 5000
    # 第二个放不下
    r = publish(client, tok, data=bundle("大2", {"files/big.bin": b"y" * 3000}))
    assert r.status_code == 402 and r.json()["error"] == "quota_storage"
    assert client.get("/api/community/posts?author=me", headers=H(tok)).json()["total"] == 1
    # 更新同一个作品时旧版本不计
    r = publish(client, tok, meta={"title": "v2"}, data=bundle("v2", {"files/big.bin": b"z" * 3500}),
                method="put", post_id=pid)
    assert r.status_code == 200, r.text
    # 管理员加购空间后能发
    admin = login(client, ADMIN)["token"]
    client.post("/api/community/admin/users/%d/plan" % alice["user"]["id"], json={"extra_storage_mb": 10000 / MB},
                headers=H(admin))
    assert publish(client, tok, data=bundle("大2", {"files/big.bin": b"y" * 3000})).status_code == 200
    # 删除作品释放空间
    assert client.delete("/api/community/posts/" + pid, headers=H(tok)).status_code == 200
    me2 = client.get("/api/community/me", headers=H(tok)).json()
    assert me2["quota"]["storage"]["used"] < used + 4000
    # 管理员不受限
    monkeypatch.setenv("HA_COMMUNITY_FREE_STORAGE_MB", "0")
    assert publish(client, admin, data=big).status_code == 200


def test_legacy_post_bytes_backfilled(client):
    tok = login(client, "alice@example.com")["token"]
    pid = publish(client, tok).json()["post"]["id"]
    with community.db() as conn:
        conn.execute("UPDATE posts SET bytes=0 WHERE id=?", (pid,))
    community._initialized.clear()
    community.init_storage()
    with community.db() as conn:
        assert conn.execute("SELECT bytes FROM posts WHERE id=?", (pid,)).fetchone()[0] > 300


def test_content_serving(client):
    alice = login(client, "alice@example.com")["token"]
    data = bundle("内容", {"site/v.mp4": bytes(range(256)) * 40, "site/app.js": "console.log(1)"})
    pid = publish(client, alice, data=data).json()["post"]["id"]
    assert client.get("/c/nope0000/index.html").status_code == 404
    # 发布即公开，相对资源可加载
    assert client.get("/c/%s/img/a.png" % pid).status_code == 200
    r = client.get("/c/%s/index.html" % pid)
    assert r.status_code == 200 and "内容" in r.text
    assert r.headers["content-security-policy"] == CSP
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-type"].startswith("text/html")
    assert client.get("/c/%s/" % pid).text == r.text
    assert client.get("/c/%s/img/a.png" % pid).headers["content-type"] == "image/png"
    assert client.get("/c/%s/app.js" % pid).headers["content-type"].startswith("text/javascript")
    assert client.get("/api/community/posts/" + pid).json()["cover"] == "/c/%s/cover.png" % pid
    # 视频 Range
    r = client.get("/c/%s/v.mp4" % pid, headers={"Range": "bytes=100-199"})
    assert r.status_code == 206 and len(r.content) == 100 and r.headers["content-type"] == "video/mp4"
    assert r.headers["content-range"].startswith("bytes 100-199/")
    # 越界
    assert client.get("/c/%s/..%%2F..%%2Fcommunity.db" % pid).status_code == 404
    assert client.get("/c/%s/nope.html" % pid).status_code == 404
    assert client.get("/c/zzzzzzzz/index.html").status_code == 404


def test_zip_validation_and_limits(client, monkeypatch):
    tok = login(client, "a@example.com")["token"]

    def err(data):
        r = publish(client, tok, data=data)
        return r.status_code, r.json().get("error")

    base = {"site/index.html": "<h1>x</h1>"}
    assert err(make_zip(dict(base, **{"site/../../evil.txt": "x"}))) == (400, "invalid")
    assert err(make_zip(dict(base, **{"/etc/evil": "x"}))) == (400, "invalid")
    assert err(make_zip(dict(base, **{"C:/evil": "x"}))) == (400, "invalid")
    assert err(make_zip(base, symlinks=[("site/link", "/etc/passwd")])) == (400, "invalid")
    assert err(make_zip({"site/other.html": "x"})) == (400, "invalid")
    assert err(b"not a zip") == (400, "invalid")
    assert err(make_zip(dict(base, **{"files/a.hda": "1", "files/sub/a.hda": "2"}))) == (400, "invalid")
    # 包一层目录可以
    r = publish(client, tok, data=make_zip({"wrap/site/index.html": "<h1>w</h1>", "wrap/files/x/t.hda": "t"}))
    assert r.status_code == 200 and r.json()["post"]["files"][0]["name"] == "t.hda"
    # 限制
    monkeypatch.setenv("HA_COMMUNITY_MAX_FILE_MB", "0.001")
    assert err(make_zip(dict(base, **{"files/big.hda": b"x" * 2000}))) == (413, "too_large")
    monkeypatch.setenv("HA_COMMUNITY_MAX_FILES", "1")
    assert err(make_zip(dict(base, **{"files/a.hda": "1", "files/b.hda": "2"}))) == (413, "too_large")
    monkeypatch.setenv("HA_COMMUNITY_MAX_SITE_FILES", "2")
    assert err(make_zip(dict(base, **{"site/1.js": "1", "site/2.js": "2"}))) == (413, "too_large")
    monkeypatch.setenv("HA_COMMUNITY_MAX_SITE_MB", "0.001")
    assert err(make_zip({"site/index.html": "x" * 2000})) == (413, "too_large")
    monkeypatch.setenv("HA_COMMUNITY_MAX_BUNDLE_MB", "0.001")
    assert err(make_zip({"site/index.html": os.urandom(3000)})) == (413, "too_large")
    # 临时文件都清理了，失败的作品没留目录
    data_dir = Path(os.environ["HA_COMMUNITY_DATA"])
    assert list((data_dir / "tmp").iterdir()) == []
    assert len(list((data_dir / "posts").iterdir())) == 1


def test_delete_post(client):
    tok, _, pid, admin = published_user(client)
    other = login(client, "eve@example.com")["token"]
    assert client.delete("/api/community/posts/" + pid, headers=H(other)).status_code == 403
    assert client.delete("/api/community/posts/" + pid, headers=H(tok)).json() == {"ok": True}
    assert client.get("/api/community/posts/" + pid).status_code == 404
    assert client.get("/c/%s/index.html" % pid).status_code == 404
    assert not community.post_dir(pid).exists()


def test_reports_queue_ban(client):
    tok, alice, pid, admin = published_user(client)
    bob = login(client, "bob@example.com")["token"]
    assert client.post("/api/community/posts/%s/report" % pid, json={"reason": "spam"}).status_code == 401
    assert client.post("/api/community/posts/%s/report" % pid, json={"reason": "spam"}, headers=H(bob)).json() \
        == {"ok": True}
    client.post("/api/community/posts/%s/report" % pid, json={"reason": "again"}, headers=H(bob))
    cid = client.post("/api/community/posts/%s/comments" % pid, json={"body": "垃圾"},
                      headers=H(tok)).json()["comment"]["id"]
    client.post("/api/community/comments/%d/report" % cid, json={"reason": "辱骂"}, headers=H(bob))
    q = client.get("/api/community/admin/queue", headers=H(admin)).json()
    kinds = sorted((r["kind"], r["reason"]) for r in q["reports"])
    assert kinds == [("comment", "辱骂"), ("post", "spam")]
    rp = next(r for r in q["reports"] if r["kind"] == "post")
    assert rp["target"]["id"] == pid and rp["reporter"]["name"] == "bob"
    rc = next(r for r in q["reports"] if r["kind"] == "comment")
    assert rc["target"]["body"] == "垃圾"
    assert client.post("/api/community/admin/reports/%d/dismiss" % rp["id"], headers=H(admin)).json() == {"ok": True}
    assert client.post("/api/community/admin/comments/%d/remove" % cid, headers=H(admin)).json() == {"ok": True}
    assert client.get("/api/community/admin/queue", headers=H(admin)).json()["reports"] == []
    assert client.post("/api/community/admin/reports/%d/dismiss" % rp["id"], headers=H(bob)).status_code == 403
    # 管理员下架
    p2 = publish(client, tok, meta={"title": "p2"}).json()["post"]["id"]
    assert client.post("/api/community/admin/posts/%s/remove" % p2, headers=H(admin)).json()["post"]["status"] \
        == "removed"
    assert client.get("/api/community/posts/" + p2).status_code == 404
    # 封禁：已有作品下架，不能发布 / 评论 / 点赞
    r = client.post("/api/community/admin/users/%d/ban" % alice["id"], json={"banned": True}, headers=H(admin))
    assert r.json()["user"]["banned"] is True
    assert client.get("/api/community/posts").json()["total"] == 0
    r = publish(client, tok)
    assert r.status_code == 403 and r.json()["error"] == "banned"
    assert client.post("/api/community/posts/%s/like" % pid, headers=H(tok)).status_code in (403, 404)
    assert client.get("/api/community/me", headers=H(tok)).json()["banned"] is True
    client.post("/api/community/admin/users/%d/ban" % alice["id"], json={"banned": False}, headers=H(admin))
    assert publish(client, tok).json()["post"]["status"] == "published"


# ---------- GitHub ----------

def test_github_not_configured(client):
    r = client.get("/api/community/auth/github/start?state=abcdefgh12")
    assert r.status_code == 503 and r.json()["error"] == "github_not_configured"


def _mock_github(monkeypatch, gid=42, login_="octo", email="octo@example.com"):
    class Calls(list):
        pass

    calls = Calls()
    calls.redirects = []

    def fake(url, data=None, headers=None):
        calls.append(url)
        if "access_token" in url:
            assert data["code"] == "good"
            calls.redirects.append(data["redirect_uri"])
            return {"access_token": "gho_x"}
        if url.endswith("/user"):
            return {"id": gid, "login": login_, "avatar_url": "https://avatars.example/o.png"}
        if url.endswith("/user/emails"):
            return [{"email": "other@example.com", "primary": False, "verified": True},
                    {"email": email, "primary": True, "verified": True}]
        raise AssertionError(url)

    monkeypatch.setattr(community, "_http_json", fake)
    monkeypatch.setattr(community, "_http_bytes", lambda url: PNG)     # GitHub 头像
    monkeypatch.setenv("HA_GITHUB_CLIENT_ID", "cid")
    monkeypatch.setenv("HA_GITHUB_CLIENT_SECRET", "secret")
    return calls


def test_github_app_poll_flow(client, monkeypatch):
    calls = _mock_github(monkeypatch)
    redirect_seen = calls.redirects
    existing = login(client, "octo@example.com")["user"]
    assert client.get("/api/community/config").json()["github"] is True
    state = "appstate_123456"
    assert client.get("/api/community/auth/poll?state=" + state).json() == {"pending": True}
    r = client.get("/api/community/auth/github/start?state=" + state,
                   headers={"Host": "houdini-agent.com", "X-Forwarded-Proto": "https"})   # 模拟 Nginx 反代
    assert r.status_code == 302
    q = parse_qs(urlsplit(r.headers["location"]).query)
    assert q["state"] == [state] and q["client_id"] == ["cid"]
    assert q["redirect_uri"] == ["https://houdini-agent.com/api/community/auth/github/callback"]
    assert "scope" not in q
    r = client.get("/api/community/auth/github/callback?code=good&state=" + state)
    assert r.status_code == 200
    assert redirect_seen == ["http://testserver/api/community/auth/github/callback"] and "可以回到 Houdini Agent" in r.text
    assert len(calls) == 3
    d = client.get("/api/community/auth/poll?state=" + state).json()
    assert d["user"]["id"] == existing["id"] and d["user"]["github"] == "octo"   # 同邮箱合并
    assert d["created"] is False
    av = client.get("/api/community/me", headers=H(d["token"])).json()["avatar"]
    assert av.startswith("/api/community/avatars/%d?v=" % existing["id"])         # 头像存在本站
    r = client.get(av)
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
    assert client.get("/api/community/auth/poll?state=" + state).json() == {"pending": True}  # 只能取一次
    # 过期 / 未知 state 的回调
    r = client.get("/api/community/auth/github/callback?code=good&state=unknownstate")
    assert r.status_code == 400


def test_github_web_return_flow(client, monkeypatch):
    _mock_github(monkeypatch, gid=7, login_="newbie", email="newbie@example.com")
    bad = ["https://evil.com/community/", "https://houdini-agent.com/other/", "javascript:alert(1)",
           "//evil.com/community/", "https://houdini-agent.com.evil.com/community/"]
    for u in bad:
        r = client.get("/api/community/auth/github/start", params={"state": "webstate_1234", "return": u})
        assert r.status_code == 400, u
    ret = "https://houdini-agent.com/community/post.html?id=abc"
    r = client.get("/api/community/auth/github/start", params={"state": "webstate_1234", "return": ret})
    assert r.status_code == 302
    r = client.get("/api/community/auth/github/callback?code=good&state=webstate_1234")
    assert r.status_code == 302
    loc = r.headers["location"]
    assert loc.startswith(ret + "#token=") and loc.endswith("&created=1")     # 第一次登录即注册
    tok = loc.split("#token=", 1)[1].split("&")[0]
    me = client.get("/api/community/me", headers=H(tok)).json()
    assert me["name"] == "newbie" and me["github"] == "newbie"
    # 本地开发地址允许
    r = client.get("/api/community/auth/github/start",
                   params={"state": "webstate_5678", "return": "http://localhost:5500/community/login.html"})
    assert r.status_code == 302
    # 拒绝授权
    r = client.get("/api/community/auth/github/callback?state=webstate_5678&error=access_denied")
    assert r.status_code == 302 and r.headers["location"].endswith("#error=denied")



def relogin(c, email):
    """同一邮箱再登录一次（跳过 60 秒重发限制）。"""
    with community.db() as conn:
        conn.execute("DELETE FROM email_codes WHERE email=?", (email,))
    c.caplog.clear()
    return login(c, email)


def test_account_register_avatar_link_delete(client, monkeypatch):
    first = login(client, "eve@example.com")
    assert first["created"] is True and relogin(client, "eve@example.com")["created"] is False
    tok = first["token"]
    uid = first["user"]["id"]
    # 头像：上传 / 拒绝非图片 / 取用 / 去掉
    r = client.post("/api/community/me/avatar", headers=H(tok), files={"file": ("a.png", PNG, "image/png")})
    assert r.status_code == 200 and r.json()["avatar_custom"] is True
    av = r.json()["avatar"]
    assert client.get(av).content == PNG
    r = client.post("/api/community/me/avatar", headers=H(tok), files={"file": ("a.txt", b"hello", "text/plain")})
    assert r.status_code == 400
    r = client.post("/api/community/me/avatar", headers=H(tok),
                    files={"file": ("big.png", PNG + bytes(community.AVATAR_MAX), "image/png")})
    assert r.status_code == 413
    r = client.delete("/api/community/me/avatar", headers=H(tok))
    assert r.json()["avatar"] == "" and client.get(av).status_code == 404
    # 绑定 GitHub（已登录用户拿一次性地址，回调绑到当前账号，头像换成 GitHub 的）
    _mock_github(monkeypatch, gid=99, login_="eve-gh", email="eve-gh@example.com")
    ret = "https://houdini-agent.com/community/login.html"
    r = client.post("/api/community/auth/github/link", headers=H(tok), json={"return": ret})
    url = r.json()["url"]
    state = parse_qs(urlsplit(url).query)["state"][0]
    assert client.get(url).status_code == 302
    r = client.get("/api/community/auth/github/callback?code=good&state=" + state)
    assert r.headers["location"] == ret + "#linked=github"
    me = client.get("/api/community/me", headers=H(tok)).json()
    assert me["github"] == "eve-gh" and me["email"] == "eve@example.com" and me["avatar"].startswith("/api/")
    # 同一个 GitHub 不能再绑到别的账号
    other = login(client, "zed@example.com")["token"]
    r = client.post("/api/community/auth/github/link", headers=H(other), json={"return": ret})
    st2 = parse_qs(urlsplit(r.json()["url"]).query)["state"][0]
    r = client.get("/api/community/auth/github/callback?code=good&state=" + st2)
    assert r.headers["location"].endswith("#error=github_taken")
    # 解绑
    me = client.post("/api/community/me/unlink_github", headers=H(tok)).json()
    assert me["github"] is None and me["avatar"] == ""
    # 退出所有设备
    tok2 = relogin(client, "eve@example.com")["token"]
    assert client.post("/api/community/auth/logout_all", headers=H(tok)).json() == {"ok": True}
    assert client.get("/api/community/me", headers=H(tok2)).status_code == 401
    # 注销：需要输入昵称；作品下架、评论隐藏、同邮箱再登录是新账号
    tok = relogin(client, "eve@example.com")["token"]
    admin = login(client, ADMIN)["token"]
    pid = publish(client, tok).json()["post"]["id"]
    cid = client.post("/api/community/posts/%s/comments" % pid, headers=H(tok), json={"body": "hi"}).json()["comment"]["id"]
    assert client.post("/api/community/me/delete", headers=H(tok), json={"confirm": "nope"}).status_code == 400
    assert client.post("/api/community/me/delete", headers=H(tok), json={"confirm": "eve"}).json() == {"ok": True}
    assert client.get("/api/community/me", headers=H(tok)).status_code == 401
    assert client.get("/api/community/posts/" + pid).status_code == 404
    items = client.get("/api/community/posts/%s/comments" % pid, headers=H(admin)).json()["items"]
    assert [c for c in items if c["id"] == cid][0]["author"] is None
    again = relogin(client, "eve@example.com")
    assert again["created"] is True and again["user"]["id"] != uid


def test_legacy_github_avatar_mirrored(client, monkeypatch):
    uid = login(client, "old@example.com")["user"]["id"]
    with community.db() as conn:
        conn.execute("UPDATE users SET avatar='https://avatars.githubusercontent.com/u/5?v=4', github_id=5 WHERE id=?", (uid,))
    monkeypatch.setattr(community, "_http_bytes", lambda url: PNG)
    community.mirror_legacy_avatars()
    tok = relogin(client, "old@example.com")["token"]
    assert client.get("/api/community/me", headers=H(tok)).json()["avatar"].startswith("/api/community/avatars/")
