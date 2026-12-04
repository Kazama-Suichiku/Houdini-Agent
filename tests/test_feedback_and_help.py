# -*- coding: utf-8 -*-
"""发送反馈（客户端打包 + 服务器接收）与应用内帮助中心的数据。"""
import http.client
import importlib.util
import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

_SERVER_PY = Path(__file__).resolve().parents[1] / "deploy" / "telemetry_server" / "server.py"


def _load_server(db_path):
    spec = importlib.util.spec_from_file_location("ha_feedback_server", _SERVER_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.DB_PATH = str(db_path)
    mod._init_db()
    return mod


@pytest.fixture
def fb_srv(tmp_path, monkeypatch):
    mod = _load_server(tmp_path / "telemetry.db")
    monkeypatch.setenv("HA_TELEMETRY_ADMIN_TOKEN", "tok")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), mod.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield mod, "http://%s:%d/api/feedback" % httpd.server_address
    httpd.shutdown()


def test_feedback_round_trip_through_server(fb_srv):
    from houdini_agent.utils import feedback
    mod, url = fb_srv
    hist = [{"role": "user", "content": [{"type": "text", "text": "做个地形"},
                                         {"type": "image", "source": {"data": "A" * 5000}}]},
            {"role": "assistant", "content": "好的"}]
    rep = feedback.build_report("滑杆没生效", "Houdini Agent 2.1.8", {"chat_log": "line"}, hist, "iid", "2.1.8")
    assert rep["transcript"][0]["content"][1] == {"type": "image", "omitted": "image"}
    ok, fid = feedback.send(rep, url)
    assert ok and fid == rep["id"]
    rows = mod._list_feedback()
    assert rows[0]["text"] == "滑杆没生效" and rows[0]["version"] == "2.1.8"
    full = mod._list_feedback(fid=fid)
    assert full["transcript"][1]["content"] == "好的" and full["logs"]["chat_log"] == "line"
    # 列表要管理 token
    host, port = url.split("//")[1].split("/")[0].split(":")
    c = http.client.HTTPConnection(host, int(port), timeout=5)
    c.request("GET", "/api/feedback")
    assert c.getresponse().status == 403
    c = http.client.HTTPConnection(host, int(port), timeout=5)
    c.request("GET", "/api/feedback?id=" + fid, headers={"X-Admin-Token": "tok"})
    assert json.loads(c.getresponse().read())["feedback"]["text"] == "滑杆没生效"


def test_server_rejects_empty_and_rate_limits(fb_srv, monkeypatch):
    from houdini_agent.utils import feedback
    mod, url = fb_srv
    ok, info = feedback.send({"text": "  "}, url)
    assert not ok and info == "HTTP 400"
    monkeypatch.setattr(mod, "FEEDBACK_PER_HOUR", 2)
    mod._fb_hits.clear()
    assert [feedback.send({"text": "x%d" % i}, url)[0] for i in range(3)] == [True, True, False]


def test_failed_send_is_saved_locally(monkeypatch, tmp_path):
    from houdini_agent.utils import diagnostics, feedback
    monkeypatch.setattr(diagnostics, "diag_dir", lambda: tmp_path)
    rep = feedback.build_report("坏了")
    ok, info = feedback.send(rep, "http://127.0.0.1:9/api/feedback")
    assert not ok and info
    p = feedback.save_local(rep)
    assert json.loads(p.read_text(encoding="utf-8"))["text"] == "坏了"


def test_large_transcript_is_trimmed_from_the_oldest(monkeypatch):
    from houdini_agent.utils import feedback
    monkeypatch.setattr(feedback, "MAX_BYTES", 20000)
    hist = [{"role": "user", "content": "m%03d " % i + "x" * 500} for i in range(100)]
    rep = feedback.build_report("太长", transcript=hist)
    assert rep.get("transcript_truncated") and rep["transcript"][-1]["content"].startswith("m099")
    assert len(json.dumps(rep, ensure_ascii=False).encode("utf-8")) <= 20000


def test_feedback_url_follows_telemetry_endpoint(monkeypatch):
    from houdini_agent.utils import feedback
    monkeypatch.delenv("HAGENT_FEEDBACK_URL", raising=False)
    monkeypatch.setenv("HAGENT_TELEMETRY_URL", "https://example.test/api/telemetry")
    assert feedback.feedback_url() == "https://example.test/api/feedback"


# ---------------- 帮助中心（官网 /help/）与更新日志 ----------------

ROOT = Path(__file__).resolve().parents[1]
HELP_DIR = ROOT / "docs" / "help"


def test_help_topics_and_articles_complete():
    """topics.json 里列的每篇文章都必须有中英两份，标题在第一行，站内链接指向存在的文章。"""
    import re
    spec = json.loads((HELP_DIR / "topics.json").read_text(encoding="utf-8"))
    # 主题（collection）下的文章要么直接列在 articles，要么分组列在 sections[].articles
    ids = [a for c in spec["collections"]
           for a in c.get("articles", []) + [x for s in c.get("sections", []) for x in s["articles"]]]
    assert len(ids) > 40
    assert len(ids) == len(set(ids))
    for lang in ("zh", "en"):
        for aid in ids:
            p = HELP_DIR / lang / (aid + ".md")
            assert p.is_file(), "missing %s" % p
            text = p.read_text(encoding="utf-8")
            assert text.startswith("# "), p
            for target in re.findall(r"\]\(help:([^)\s]+)\)", text):
                assert target in ids, "%s links to unknown help:%s" % (p, target)


def test_help_site_builds_pages_the_app_links_to(tmp_path):
    """软件里的帮助入口打开 houdini-agent.com/help/...：这些页面必须由生成器产出，help: 链接已改写成网址。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_help_site", ROOT / "tools" / "build_help_site.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    n = mod.build(tmp_path)
    assert n > 60
    for base in ("", "en/"):
        for path in ("", "trouble/", "privacy/telemetry/", "release-notes/"):
            assert (tmp_path / base / path / "index.html").is_file(), base + path
        assert (tmp_path / ("search-%s.json" % ("en" if base else "zh"))).is_file()
    for f in tmp_path.rglob("*.html"):
        assert 'href="help:' not in f.read_text(encoding="utf-8"), f
    from houdini_agent.utils import release_notes
    ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    rn = (tmp_path / "release-notes" / "index.html").read_text(encoding="utf-8")
    assert 'class="rn-badge">%s<' % ver in rn and "新增" in rn
    assert release_notes.load("en")[0]["version"] in (tmp_path / "en" / "release-notes" / "index.html").read_text(encoding="utf-8")


def test_release_notes_cover_current_version():
    from houdini_agent.utils import release_notes
    ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    for lang in ("zh", "en"):
        rels = release_notes.load(lang)
        assert rels[0]["version"] == ver
        for r in rels:
            assert r["date"] and (r["added"] or r["improved"] or r["fixed"])
            assert all(isinstance(x, str) and x for k in ("added", "improved", "fixed") for x in r[k])


# ---------------- 设置里的两个开关真的生效 ----------------

class _Sig:
    def __init__(self):
        self.calls = []

    def emit(self, *a):
        self.calls.append(a)


def test_user_skill_dir_works_alongside_api_keys(tmp_path):
    """houdini_ai.ini 是 key:value 格式（API Key 等也存这里）；设置 Skill 目录不能把它弄坏，也要真的载入。"""
    from shared.common_utils import load_config, save_config
    from houdini_agent import skills
    save_config("ai", {"openai_api_key": "sk-x"}, dcc_type="houdini")
    d = tmp_path / "team_skills" / "bake-lightmaps"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\nname: bake-lightmaps\ndescription: Bake lightmaps for UE.\n---\n\nbody\n", encoding="utf-8")
    skills.set_user_skill_dir_setting(str(tmp_path / "team_skills"))
    cfg, _ = load_config("ai", dcc_type="houdini")
    assert cfg["openai_api_key"] == "sk-x" and cfg["user_skill_dir"] == str(tmp_path / "team_skills")
    skills.reload_skills()
    try:
        assert any(s["name"] == "user_bake-lightmaps" and s["source"] == "user_config" for s in skills.list_skills())
    finally:
        skills.set_user_skill_dir_setting("")
        skills.reload_skills()
    assert "user_skill_dir" not in load_config("ai", dcc_type="houdini")[0]


def test_telemetry_switch_really_turns_it_off(monkeypatch):
    from houdini_agent.meshy import telemetry
    from houdini_agent.ui.mixins.dev_mixin import ControllerDevMixin as M
    for v in telemetry._ENV_OFF:
        monkeypatch.delenv(v, raising=False)
    o = type("O", (), {})()
    o.toast, o.managementChanged, o.tr = _Sig(), _Sig(), (lambda s: s)
    for n in ("telemetryState", "setTelemetryEnabled"):
        setattr(o, n, getattr(M, n).__get__(o))
    o.setTelemetryEnabled(False)
    assert telemetry.is_enabled() is False and o.telemetryState()["enabled"] is False
    o.setTelemetryEnabled(True)
    assert o.telemetryState()["enabled"] is telemetry.is_enabled()
    monkeypatch.setenv("HAGENT_TELEMETRY_OFF", "1")
    assert o.telemetryState() == {"enabled": False, "env_off": True}
