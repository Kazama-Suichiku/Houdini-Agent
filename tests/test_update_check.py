# -*- coding: utf-8 -*-
"""更新检查与下载：官网清单优先、GitHub 备用、失败时不再谎称"已是最新"，
下载按来源依次尝试并校验大小 / sha256。全部离线（requests 用假对象）。"""
import ast
import glob
import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from houdini_agent.utils import updater

MANIFEST_URL = updater._MANIFEST_URL
GITHUB_URL = updater._API_LATEST_RELEASE


class Resp:
    def __init__(self, status=200, data=None, headers=None, content=b""):
        self.status_code = status
        self._data = data
        self.headers = headers or {}
        self._content = content

    def json(self):
        if isinstance(self._data, Exception):
            raise self._data
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("HTTP %d" % self.status_code)

    def iter_content(self, chunk_size=65536):
        for i in range(0, len(self._content), chunk_size):
            yield self._content[i:i + chunk_size]


class ReadTimeout(Exception):
    pass


class FakeRequests:
    """按 URL 路由的假 requests：值可以是 Resp 或要抛出的异常。"""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(url)
        r = self.routes.get(url)
        if r is None:
            raise ConnectionError("no route " + url)
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "_ETAG_CACHE_FILE", tmp_path / "update_cache.json")
    monkeypatch.setattr(updater, "get_local_version", lambda: "2.0.16")
    monkeypatch.delenv("HA_UPDATE_MANIFEST_URL", raising=False)

    def use(routes):
        fake = FakeRequests(routes)
        monkeypatch.setattr(updater, "_requests", lambda: fake)
        return fake
    return use


def manifest(ver="2.0.17", sha="ab" * 32, size=5 * 1024 * 1024, notes="## 修复更新按钮\n更多"):
    return {"version": ver, "name": "v" + ver, "notes": notes,
            "installer": {"url": "https://houdini-agent.com/download/HoudiniAgent-Setup-%s.exe" % ver,
                          "size": size, "sha256": sha},
            "source_zip": "https://github.com/x/archive/refs/tags/v%s.zip" % ver}


def release(ver="2.0.17", asset_size=5 * 1024 * 1024):
    return {"tag_name": "v" + ver, "name": "v" + ver, "body": "## 标题\n正文",
            "zipball_url": "https://api.github.com/zip",
            "assets": [{"name": "HoudiniAgent-Setup-%s.exe" % ver, "size": asset_size,
                        "browser_download_url": "https://github.com/dl/HoudiniAgent-Setup-%s.exe" % ver}]}


# ---------------------------------------------------------------- check_update
class TestCheckUpdate:
    def test_manifest_is_primary_and_github_not_called(self, env):
        fake = env({MANIFEST_URL: Resp(200, manifest())})
        r = updater.check_update()
        assert r["has_update"] and r["remote_version"] == "2.0.17"
        assert r["source"] == "manifest" and not r["stale"] and not r["error"]
        assert r["release_notes"] == "修复更新按钮"        # Markdown 标题符号被去掉
        assert GITHUB_URL not in fake.calls
        cached = json.loads(updater._ETAG_CACHE_FILE.read_text(encoding="utf-8"))
        assert cached["manifest"]["version"] == "2.0.17"

    def test_github_fallback_when_manifest_unreachable(self, env):
        env({MANIFEST_URL: ReadTimeout("t"), GITHUB_URL: Resp(200, release(), {"ETag": 'W/"1"'})})
        r = updater.check_update()
        assert r["has_update"] and r["source"] == "github" and r["release_notes"] == "标题"

    def test_both_down_no_cache_reports_error_not_latest(self, env):
        env({MANIFEST_URL: Resp(404), GITHUB_URL: Resp(403)})
        r = updater.check_update()
        assert not r["has_update"]
        assert "无法连接更新服务器" in r["error"] and "403" in r["error"]

    def test_both_down_with_newer_cache_still_offers_update(self, env):
        updater._save_etag_cache({"manifest": manifest("2.0.99")})
        env({MANIFEST_URL: ReadTimeout("t"), GITHUB_URL: ReadTimeout("t")})
        r = updater.check_update()
        assert r["has_update"] and r["remote_version"] == "2.0.99"
        assert r["stale"] and r["source"] == "cache" and not r["error"]

    def test_both_down_with_old_cache_does_not_claim_latest(self, env):
        updater._save_etag_cache({"etag": 'W/"x"', "release_data": release("2.0.15")})
        env({MANIFEST_URL: ReadTimeout("t"), GITHUB_URL: Resp(403)})
        r = updater.check_update()
        assert not r["has_update"] and r["error"]          # 以前这里会静默显示"已是最新版本"

    def test_github_304_uses_cache_as_fresh(self, env):
        updater._save_etag_cache({"etag": 'W/"x"', "release_data": release("2.0.17")})
        env({MANIFEST_URL: Resp(500), GITHUB_URL: Resp(304)})
        r = updater.check_update()
        assert r["has_update"] and r["source"] == "github" and not r["stale"]

    def test_up_to_date(self, env):
        env({MANIFEST_URL: Resp(200, manifest("2.0.16"))})
        r = updater.check_update()
        assert not r["has_update"] and not r["error"]

    def test_bad_manifest_falls_back(self, env):
        env({MANIFEST_URL: Resp(200, {"version": ""}), GITHUB_URL: Resp(200, release())})
        assert updater.check_update()["source"] == "github"

    def test_manifest_url_override_is_the_only_source(self, env, monkeypatch):
        local = "http://127.0.0.1:8765/latest.json"
        monkeypatch.setenv("HA_UPDATE_MANIFEST_URL", local)
        fake = env({local: Resp(200, manifest("2.0.17"))})
        r = updater.check_update()
        assert r["has_update"] and r["source"] == "manifest"
        assert fake.calls == [local]
        fake = env({local: Resp(404), GITHUB_URL: Resp(200, release("2.0.18"))})
        r = updater.check_update()
        assert fake.calls == [local]                       # 不回退 GitHub
        assert r["remote_version"] == "2.0.17" and r["stale"]   # 只剩这份清单的缓存


# ---------------------------------------------------------------- download sources + verification
class TestInstallerSources:
    def test_order_and_checksums_when_both_agree(self):
        srcs = updater.installer_sources({"manifest": manifest(), "release_data": release()})
        assert [s["label"] for s in srcs] == ["官网", "GitHub", "官网稳定链接"]
        assert all(s["sha256"] == "ab" * 32 for s in srcs)

    def test_github_newer_than_manifest(self):
        srcs = updater.installer_sources({"manifest": manifest("2.0.16"), "release_data": release("2.0.17")})
        assert srcs[0]["label"] == "GitHub"
        assert srcs[-1]["url"] == updater._STABLE_INSTALLER_URL and srcs[-1]["sha256"] == ""

    def test_no_cache_falls_back_to_stable(self):
        srcs = updater.installer_sources({})
        assert [s["url"] for s in srcs] == [updater._STABLE_INSTALLER_URL]

    def test_manifest_url_override_drops_stable_link(self, monkeypatch):
        monkeypatch.setenv("HA_UPDATE_MANIFEST_URL", "http://127.0.0.1:8765/latest.json")
        srcs = updater.installer_sources({"manifest": manifest()})
        assert [s["label"] for s in srcs] == ["官网"]


# ---------------------------------------------------------------- bug-class guard
def test_no_qtimer_singleshot_inside_thread_targets():
    """在 Python 后台线程里调 QTimer.singleShot，回调永远不会执行（线程没有事件循环）。
    更新横幅就是因此从未出现。回主线程一律用 Signal。"""
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "houdini_agent")
    hits = []
    for path in glob.glob(os.path.join(root, "**", "*.py"), recursive=True):
        try:
            tree = ast.parse(open(path, encoding="utf-8").read())
        except Exception:
            continue
        targets = {kw.value.id for node in ast.walk(tree)
                   if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "Thread"
                   for kw in node.keywords if kw.arg == "target" and isinstance(kw.value, ast.Name)}
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in targets:
                for sub in ast.walk(node):
                    if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                            and sub.func.attr == "singleShot"):
                        hits.append("%s:%d" % (os.path.relpath(path, root), sub.lineno))
    assert hits == []


# ---------------------------------------------------------------- telemetry shared id
def test_shared_leaked_install_id_is_regenerated(tmp_path, monkeypatch):
    from houdini_agent.meshy import telemetry
    leaked = next(iter(telemetry._SHARED_LEAKED_IDS))
    (tmp_path / "install_id").write_text(leaked, encoding="utf-8")
    monkeypatch.setattr(telemetry, "_user_state_dir", lambda: str(tmp_path))
    monkeypatch.setattr(telemetry, "load_config", lambda *a, **k: ({"telemetry_install_id": leaked}, ""))
    monkeypatch.setattr(telemetry, "_install_id_cache", [""])
    iid = telemetry.install_id()
    assert iid and iid != leaked
    assert (tmp_path / "install_id").read_text(encoding="utf-8") == iid


# ---------------------------------------------------------------- 安装程序路径（安装目录不可写 / 更新包都用不上）
def _installer_setup(tmp_path, monkeypatch, writable):
    import subprocess
    app = tmp_path / "app"
    app.mkdir()
    exe = tmp_path / "HoudiniAgent-Setup-9.9.9.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(updater, "_user_state_dir", lambda: tmp_path / "state")
    monkeypatch.setattr(updater, "app_install_dir", lambda: app)
    monkeypatch.setattr(updater, "is_dir_writable", lambda p: writable)
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(pid=77))
    return {"version": "9.9.9", "mode": "installer", "path": str(exe)}, calls


def test_readonly_install_dir_asks_for_elevation_then_hands_over(tmp_path, monkeypatch):
    st, calls = _installer_setup(tmp_path, monkeypatch, writable=False)
    asked = []
    monkeypatch.setattr(updater, "_run_elevated", lambda exe, params: asked.append((exe, params)) or 4242)
    assert updater.apply_staged_update(st)["started"] is True
    exe, params = asked[0]
    assert exe == st["path"] and "/WAITPID=" in params and "/NORELAUNCH=1" in params and "/DIR=" in params
    helper = calls[0]                       # 后台脚本等这个安装程序结束，再核对结果、重开应用
    assert helper[helper.index("-Mode") + 1] == "installer" and helper[helper.index("-SetupPid") + 1] == "4242"
    assert helper[helper.index("-Relaunch") + 1] == "1"


def test_declined_elevation_keeps_app_running_and_says_so(tmp_path, monkeypatch):
    st, calls = _installer_setup(tmp_path, monkeypatch, writable=False)

    def declined(exe, params):
        e = OSError("cancelled")
        e.winerror = 1223
        raise e
    monkeypatch.setattr(updater, "_run_elevated", declined)
    res = updater.apply_staged_update(st)
    assert res["started"] is False and "选了「否」" in res["error"] and str(tmp_path / "app") in res["error"]
    assert not calls                        # 没有留下后台脚本


def test_writable_install_dir_runs_installer_without_elevation(tmp_path, monkeypatch):
    st, calls = _installer_setup(tmp_path, monkeypatch, writable=True)
    monkeypatch.setattr(updater, "_run_elevated", lambda *a: pytest.fail("不该要授权"))
    assert updater.apply_staged_update(st)["started"] is True
    assert calls[0][0] == st["path"] and calls[1][calls[1].index("-SetupPid") + 1] == "77"


@pytest.mark.skipif(os.name != "nt", reason="更新脚本只在 Windows 上跑")
@pytest.mark.parametrize("log,expect", [
    ("2026-12-17 11:38:35.922   HA_BLOCKED 5: D:\\app\\a.dll", ["没有权限写入 D:\\app\\a.dll"]),
    ("2026-12-17 11:38:35.922   HA_BLOCKED 32: D:\\app\\a.dll", ["文件被占用：D:\\app\\a.dll"]),
    ("2026-12-17 11:38:35.922   Defaulting to Abort for suppressed message box (Abort/Retry/Ignore):\n"
     "                          D:\\app\\unins000.exe\n                          \n"
     "                          拒绝访问。.\n2026-12-17 11:38:35.923   User canceled the installation process.",
     ["没有权限写入 D:\\app\\unins000.exe", "拒绝访问"]),
    ("2026-12-17 11:38:35.922   Something odd happened\n2026-12-17 11:38:35.923   Log closed.", ["Something odd happened"]),
    (None, ["没有留下日志"]),
])
def test_setup_failure_reason_names_file_and_cause(tmp_path, log, expect):
    """安装程序没装上：从它的日志里说清是哪个文件、为什么，而不是笼统地说"可能拒绝了管理员授权"。"""
    import subprocess
    app = tmp_path / "app"
    (app / "_internal").mkdir(parents=True)
    (app / "_internal" / "VERSION").write_text("1.0.0", encoding="utf-8")
    setup_log, failed = tmp_path / "setup.log", tmp_path / "failed.json"
    if log is not None:
        setup_log.write_text(log, encoding="utf-8-sig")
    script = tmp_path / "apply.ps1"
    script.write_text(updater._SWAP_SCRIPT_TEMPLATE, encoding="utf-8-sig")
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                    "-WaitPid", "0", "-AppDir", str(app), "-StagedDir", "", "-MetaFile", "", "-Relaunch", "0",
                    "-LogFile", str(tmp_path / "apply.log"), "-Mode", "installer", "-FromVer", "1.0.0", "-ToVer", "9.9.9",
                    "-FailedFile", str(failed), "-SetupPid", "0", "-SetupLog", str(setup_log)],
                   check=True, capture_output=True, timeout=120)
    reason = json.loads(failed.read_text(encoding="utf-8"))["reason"]
    assert all(e in reason for e in expect), reason


# ---------------------------------------------------------------- silent background staging & swap
def _make_full_zip(ver="2.1.5", payload_pad=1100 * 1024):
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        zf.writestr("Houdini Agent.exe", b"MZ" + b"\x00" * payload_pad)
        zf.writestr("_internal/VERSION", ver + "\n")
        zf.writestr("_internal/app.py", "VERSION = %r\n" % ver)
    return buf.getvalue()


class TestSilentBackgroundUpdate:
    def test_stage_swap_fast_path_and_cache_and_cleanup(self, env, tmp_path, monkeypatch):
        app_dir = tmp_path / "app"
        app_dir.mkdir()
        state_dir = tmp_path / "state"
        monkeypatch.setattr(updater, "_user_state_dir", lambda: state_dir)
        monkeypatch.setattr(updater, "app_install_dir", lambda: app_dir)
        monkeypatch.setattr(updater.sys, "frozen", True, raising=False)

        zbytes = _make_full_zip("2.1.5")
        zsha = hashlib.sha256(zbytes).hexdigest()
        zurl = "https://houdini-agent.com/download/HoudiniAgent-Full-2.1.5.zip"
        m = manifest("2.1.5")
        m["full_zip"] = {"url": zurl, "size": len(zbytes), "sha256": zsha}
        updater._save_etag_cache({"manifest": m})
        fake = env({zurl: Resp(200, content=zbytes)})

        r1 = updater.stage_update()
        assert r1["success"] and not r1["cached"]
        st = r1["staged"]
        assert st["mode"] == "swap" and st["version"] == "2.1.5"
        # 解压到安装目录里（同一个盘）：重启换入只是改名，不用跨盘拷贝
        assert (app_dir / "_update_staged" / "2.1.5" / "Houdini Agent.exe").is_file()
        assert st["staged_dir"] == str(app_dir / "_update_staged" / "2.1.5")
        assert not (tmp_path / "state" / "updates" / "tmp" / "HoudiniAgent-Full-2.1.5.zip").exists()
        assert updater.can_apply_silently_on_exit(st) is True

        # 二次调用命中本地暂存，不再发网络请求
        r2 = updater.stage_update()
        assert r2["success"] and r2["cached"] is True
        assert len(fake.calls) == 1

        # 升级完成后本机版本追平 → get_staged_update 自动清理暂存并返回 None
        monkeypatch.setattr(updater, "get_local_version", lambda: "2.1.5")
        assert updater.get_staged_update() is None
        assert not (state_dir / "updates" / "staged.json").exists()
        assert not (app_dir / "_update_staged").exists()

    def test_stage_falls_back_to_installer_when_app_dir_readonly(self, env, tmp_path, monkeypatch):
        app_dir = tmp_path / "progfiles"
        app_dir.mkdir()
        state_dir = tmp_path / "state"
        monkeypatch.setattr(updater, "_user_state_dir", lambda: state_dir)
        monkeypatch.setattr(updater, "app_install_dir", lambda: app_dir)
        monkeypatch.setattr(updater, "is_dir_writable", lambda p: False)
        monkeypatch.setattr(updater.sys, "frozen", True, raising=False)

        inst_bytes = b"MZ" + b"x" * (1200 * 1024)
        isha = hashlib.sha256(inst_bytes).hexdigest()
        m = manifest("2.1.5", sha=isha, size=len(inst_bytes))
        m["full_zip"] = {"url": "https://houdini-agent.com/download/HoudiniAgent-Full-2.1.5.zip",
                        "size": 123, "sha256": "00" * 32}
        updater._save_etag_cache({"manifest": m})
        env({m["installer"]["url"]: Resp(200, content=inst_bytes)})

        r = updater.stage_update()
        assert r["success"] and r["staged"]["mode"] == "installer"
        assert os.path.isfile(r["staged"]["path"])
        # Program Files 只读目录需要 UAC，退出时不应静默弹 UAC
        assert updater.can_apply_silently_on_exit(r["staged"]) is False

    def test_stage_fallback_to_installer_records_why_full_zip_failed(self, env, tmp_path, monkeypatch):
        """全量包没用上而退回安装包时，原因要留下来（以前被 except: pass 吞掉，只看得到"变成了安装包模式"）。"""
        app_dir = tmp_path / "app"
        app_dir.mkdir()
        monkeypatch.setattr(updater, "_user_state_dir", lambda: tmp_path / "state")
        monkeypatch.setattr(updater, "app_install_dir", lambda: app_dir)
        bad_zip = b"not a zip" * (200 * 1024)
        inst_bytes = b"MZ" + b"x" * (1200 * 1024)
        m = manifest("2.1.5", sha=hashlib.sha256(inst_bytes).hexdigest(), size=len(inst_bytes))
        m["full_zip"] = {"url": "https://houdini-agent.com/download/HoudiniAgent-Full-2.1.5.zip",
                         "size": len(bad_zip), "sha256": hashlib.sha256(bad_zip).hexdigest()}
        updater._save_etag_cache({"manifest": m})
        env({m["full_zip"]["url"]: Resp(200, content=bad_zip), m["installer"]["url"]: Resp(200, content=inst_bytes)})
        r = updater.stage_update()
        assert r["success"] and r["staged"]["mode"] == "installer"
        assert len(r["staged"]["skipped"]) == 1 and r["staged"]["skipped"][0].startswith("官网更新包：")

    def test_replace_dir_retries_while_files_are_briefly_held(self, tmp_path, monkeypatch):
        calls = []
        real = os.replace

        def flaky(src, dst):
            calls.append(src)
            if len(calls) < 3:
                raise PermissionError(5, "Access is denied")
            real(src, dst)
        monkeypatch.setattr(updater.os, "replace", flaky)
        (tmp_path / "a").mkdir()
        updater._replace_dir(tmp_path / "a", tmp_path / "b", delay=0)
        assert len(calls) == 3 and (tmp_path / "b").is_dir()
        calls.clear()
        (tmp_path / "c").mkdir()
        with pytest.raises(PermissionError):
            updater._replace_dir(tmp_path / "c", tmp_path / "d", tries=2, delay=0)

    def test_apply_staged_swap_spawns_hidden_helper(self, tmp_path, monkeypatch):
        state_dir = tmp_path / "state"
        app_dir = tmp_path / "app"
        staged_dir = state_dir / "updates" / "staged" / "2.1.5"
        app_dir.mkdir()
        staged_dir.mkdir(parents=True)
        (staged_dir / "Houdini Agent.exe").write_bytes(b"MZ")
        monkeypatch.setattr(updater, "_user_state_dir", lambda: state_dir)
        monkeypatch.setattr(updater, "app_install_dir", lambda: app_dir)

        calls = []
        import subprocess

        def fake_popen(cmd, **kw):
            calls.append((cmd, kw))
            return SimpleNamespace(pid=4321)

        monkeypatch.setattr(subprocess, "Popen", fake_popen)
        res = updater.apply_staged_update(
            {"version": "2.1.5", "mode": "swap", "staged_dir": str(staged_dir)},
            relaunch=False,
        )
        assert res["started"] is True and res["mode"] == "swap"
        assert calls and "apply_update.ps1" in " ".join(calls[0][0])
        assert "-Relaunch" in calls[0][0] and calls[0][0][calls[0][0].index("-Relaunch") + 1] == "0"
        # Windows 上绝不能把 DETACHED_PROCESS 与 CREATE_NO_WINDOW 同时传给 powershell.exe
        flags = calls[0][1].get("creationflags", 0)
        assert not (flags & getattr(subprocess, "DETACHED_PROCESS", 0))
        assert (state_dir / "updates" / "apply_update.ps1").is_file()
        # 脚本自己写锁之前，锁已经指明脚本进程和安装目录
        assert (state_dir / "updates" / "applying.lock").read_text(encoding="utf-8").split("\n")[:2] == ["4321", str(app_dir)]

    @pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell swap test")
    @pytest.mark.parametrize("in_app_dir", [False, True])
    def test_swap_helper_actually_executes_and_swaps_on_windows(self, tmp_path, monkeypatch, in_app_dir):
        """真机端到端验证：隐藏拉起 powershell.exe 能真正执行替换、保留 unins000/config 并写日志。
        暂存在安装目录里（_update_staged）时它自己不被当成旧版本挪走。"""
        state_dir = tmp_path / "state"
        app_dir = tmp_path / "app"
        staged_dir = (app_dir / "_update_staged" if in_app_dir else state_dir / "updates" / "staged") / "2.1.7"
        meta = state_dir / "updates" / "staged.json"
        (app_dir / "_internal").mkdir(parents=True)
        (app_dir / "config").mkdir()
        (app_dir / "Houdini Agent.exe").write_bytes(b"OLD_EXE")
        (app_dir / "_internal" / "VERSION").write_text("2.1.6\n", encoding="utf-8")
        (app_dir / "config" / "user.ini").write_text("k=v\n", encoding="utf-8")
        (app_dir / "unins000.exe").write_bytes(b"UNINS")
        (app_dir / "unins000.dat").write_bytes(b"DAT")

        (staged_dir / "_internal").mkdir(parents=True)
        (staged_dir / "Houdini Agent.exe").write_bytes(b"NEW_EXE")
        (staged_dir / "_internal" / "VERSION").write_text("2.1.7\n", encoding="utf-8")
        meta.parent.mkdir(parents=True, exist_ok=True)
        meta.write_text('{"version":"2.1.7"}', encoding="utf-8")

        monkeypatch.setattr(updater, "_user_state_dir", lambda: state_dir)
        monkeypatch.setattr(updater, "app_install_dir", lambda: app_dir)
        monkeypatch.setattr(updater.os, "getpid", lambda: 0)

        proc = updater._launch_swap_helper(str(staged_dir), relaunch=False)
        rc = proc.wait(timeout=20)
        assert rc == 0
        log_file = state_dir / "update_apply.log"
        assert log_file.is_file(), "apply_update.ps1 did not execute!"
        log_text = log_file.read_text(encoding="utf-8")
        assert "swap succeeded" in log_text, log_text
        assert (app_dir / "Houdini Agent.exe").read_bytes() == b"NEW_EXE"
        assert (app_dir / "_internal" / "VERSION").read_text(encoding="utf-8").strip() == "2.1.7"
        assert (app_dir / "config" / "user.ini").read_text(encoding="utf-8").strip() == "k=v"
        assert (app_dir / "unins000.exe").read_bytes() == b"UNINS"
        assert (app_dir / "unins000.dat").read_bytes() == b"DAT"
        assert not meta.exists()
        assert not staged_dir.exists()
        assert not (app_dir / "_update_bak" / "_update_staged").exists()

    def test_single_flight_stage_update_deduplicates_concurrent_downloads(self, env, tmp_path, monkeypatch):
        """后台静默下载进行中时，手动点击立即更新应挂载到同一任务，只发一次 HTTP 请求。"""
        import threading
        app_dir = tmp_path / "app"
        app_dir.mkdir()
        state_dir = tmp_path / "state"
        monkeypatch.setattr(updater, "_user_state_dir", lambda: state_dir)
        monkeypatch.setattr(updater, "app_install_dir", lambda: app_dir)
        monkeypatch.setattr(updater.sys, "frozen", True, raising=False)

        zbytes = _make_full_zip("2.1.8")
        zsha = hashlib.sha256(zbytes).hexdigest()
        zurl = "https://houdini-agent.com/download/HoudiniAgent-Full-2.1.8.zip"
        m = manifest("2.1.8")
        m["full_zip"] = {"url": zurl, "size": len(zbytes), "sha256": zsha}
        updater._save_etag_cache({"manifest": m})

        started = threading.Event()
        release = threading.Event()

        class _SlowResp(Resp):
            def iter_content(self, chunk_size=65536):
                started.set()
                release.wait(timeout=5)
                yield self._content

        fake = env({zurl: _SlowResp(200, content=zbytes)})
        results = [None, None]
        pcts = [[], []]

        def t1():
            results[0] = updater.stage_update(progress_callback=pcts[0].append)

        def t2():
            started.wait(timeout=5)
            results[1] = updater.stage_update(progress_callback=pcts[1].append)

        th1 = threading.Thread(target=t1)
        th2 = threading.Thread(target=t2)
        th1.start()
        th2.start()
        started.wait(timeout=5)
        import time as _t
        _t.sleep(0.1)
        release.set()
        th1.join(timeout=10)
        th2.join(timeout=10)

        assert len(fake.calls) == 1
        assert results[0]["success"] and results[1]["success"]
        assert results[0]["staged"]["version"] == "2.1.8"
        assert results[1]["staged"]["version"] == "2.1.8"
        assert 100 in pcts[0] and 100 in pcts[1]

    def test_download_one_resumes_via_http_range(self, tmp_path):
        """大文件下载中途截断时，重试应携带 Range 头续传并最终通过 SHA-256 校验。"""
        payload = b"ABCD" * (300 * 1024)  # 1.2 MB
        split = 500 * 1024
        sha = hashlib.sha256(payload).hexdigest()
        seen_headers = []

        class _FakeReq:
            def get(self, url, stream=True, timeout=60, headers=None):
                seen_headers.append(dict(headers or {}))
                rng = (headers or {}).get("Range", "")
                if rng.startswith("bytes="):
                    offset = int(rng.split("=")[1].split("-")[0])
                    part = payload[offset:]
                    return Resp(206, content=part, headers={"content-length": str(len(part))})
                # 首次模拟中途断流，只返回前半段
                return Resp(200, content=payload[:split], headers={"content-length": str(len(payload))})

        target = tmp_path / "pkg.zip.part"
        err = updater._download_one(
            _FakeReq(),
            {"url": "https://example.com/pkg.zip", "size": len(payload), "sha256": sha},
            str(target),
            lambda pct: None,
        )
        assert err == ""
        assert len(seen_headers) == 2
        assert seen_headers[1].get("Range") == f"bytes={split}-"
        assert target.read_bytes() == payload

    def test_delta_patch_selected_when_runtime_hash_matches_and_falls_back_when_mismatch(self, env, tmp_path, monkeypatch):
        """RUNTIME_HASH 一致时走 ~1.5 MB 增量补丁 mode='patch'；不一致时自动回退全量 mode='swap'。"""
        app_dir = tmp_path / "app"
        (app_dir / "_internal" / "houdini_agent").mkdir(parents=True)
        (app_dir / "Houdini Agent.exe").write_bytes(b"FROZEN_EXE_BIN")
        (app_dir / "_internal" / "Qt6Core.dll").write_bytes(b"QT_RUNTIME_DLL")
        (app_dir / "_internal" / "VERSION").write_text("2.1.7\n", encoding="utf-8")
        (app_dir / "_internal" / "houdini_agent" / "a.py").write_text("V=1\n", encoding="utf-8")
        rt_hash = updater.compute_runtime_hash(app_dir)
        (app_dir / "_internal" / "RUNTIME_HASH").write_text(rt_hash + "\n", encoding="utf-8")

        state_dir = tmp_path / "state"
        monkeypatch.setattr(updater, "_user_state_dir", lambda: state_dir)
        monkeypatch.setattr(updater, "app_install_dir", lambda: app_dir)
        monkeypatch.setattr(updater.sys, "frozen", True, raising=False)

        # 构造极小增量补丁包（仅业务文件，不含 exe/dll）
        import io, zipfile
        pbuf = io.BytesIO()
        with zipfile.ZipFile(pbuf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("_internal/VERSION", "2.1.8\n")
            zf.writestr("_internal/RUNTIME_HASH", rt_hash + "\n")
            zf.writestr("_internal/houdini_agent/a.py", "V=2\n" + ("# pad\n" * 400))
        pbytes = pbuf.getvalue()
        psha = hashlib.sha256(pbytes).hexdigest()
        purl = "https://houdini-agent.com/download/HoudiniAgent-Patch-2.1.8.zip"

        zbytes = _make_full_zip("2.1.8")
        zsha = hashlib.sha256(zbytes).hexdigest()
        zurl = "https://houdini-agent.com/download/HoudiniAgent-Full-2.1.8.zip"

        m = manifest("2.1.8")
        m["patch_zip"] = {"url": purl, "size": len(pbytes), "sha256": psha, "runtime_hash": rt_hash}
        m["full_zip"] = {"url": zurl, "size": len(zbytes), "sha256": zsha}
        updater._save_etag_cache({"manifest": m})
        fake = env({purl: Resp(200, content=pbytes), zurl: Resp(200, content=zbytes)})

        r = updater.stage_update()
        assert r["success"] and r["staged"]["mode"] == "patch"
        assert fake.calls == [purl]  # 只下了增量补丁，没下全量包！

        # 若远端 runtime_hash 变化（例如升级了 PySide6），应自动回退全量 full_zip
        updater.clear_staged_update()
        m["patch_zip"]["runtime_hash"] = "0" * 64
        updater._save_etag_cache({"manifest": m})
        r2 = updater.stage_update()
        assert r2["success"] and r2["staged"]["mode"] == "swap"

    @pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell patch test")
    def test_patch_mode_executes_and_health_check_rolls_back_on_crash_loop(self, tmp_path, monkeypatch):
        """真机验证 mode='patch' 逐文件覆盖 + 写 pending_verify.json + 连续闪退自动回滚 + 健康确认清理。"""
        state_dir = tmp_path / "state"
        app_dir = tmp_path / "app"
        staged_dir = state_dir / "updates" / "staged" / "2.1.9-patch"
        meta = state_dir / "updates" / "staged.json"
        (app_dir / "_internal" / "houdini_agent").mkdir(parents=True)
        (app_dir / "Houdini Agent.exe").write_bytes(b"UNCHANGED_EXE")
        (app_dir / "_internal" / "VERSION").write_text("2.1.8\n", encoding="utf-8")
        (app_dir / "_internal" / "houdini_agent" / "mod.py").write_text("OLD_CODE\n", encoding="utf-8")

        (staged_dir / "_internal" / "houdini_agent").mkdir(parents=True)
        (staged_dir / "_internal" / "VERSION").write_text("2.1.9\n", encoding="utf-8")
        (staged_dir / "_internal" / "houdini_agent" / "mod.py").write_text("NEW_CODE\n", encoding="utf-8")
        meta.write_text('{"version":"2.1.9"}', encoding="utf-8")

        monkeypatch.setattr(updater, "_user_state_dir", lambda: state_dir)
        monkeypatch.setattr(updater, "app_install_dir", lambda: app_dir)
        monkeypatch.setattr(updater, "get_local_version", lambda: "2.1.8")
        monkeypatch.setattr(updater.os, "getpid", lambda: 0)

        proc = updater._launch_swap_helper(str(staged_dir), relaunch=False, mode="patch", to_version="2.1.9")
        assert proc.wait(timeout=20) == 0
        assert (app_dir / "_internal" / "VERSION").read_text(encoding="utf-8").strip() == "2.1.9"
        assert (app_dir / "_internal" / "houdini_agent" / "mod.py").read_text(encoding="utf-8").strip() == "NEW_CODE"
        assert (app_dir / "Houdini Agent.exe").read_bytes() == b"UNCHANGED_EXE"
        assert not (state_dir / "updates" / "applying.lock").exists()
        assert (state_dir / "updates" / "pending_verify.json").is_file()

        # 模拟新版连续 2 次闪退 → 第 3 次启动 check_startup_health 自动回滚回 2.1.8！
        h1 = updater.check_startup_health(max_failures=2)
        assert h1["pending"] is True and h1["rolled_back"] is False and h1["attempts"] == 1
        h2 = updater.check_startup_health(max_failures=2)
        assert h2["pending"] is True and h2["rolled_back"] is False and h2["attempts"] == 2
        h3 = updater.check_startup_health(max_failures=2)
        assert h3["rolled_back"] is True and h3["from_version"] == "2.1.8"
        assert (app_dir / "_internal" / "VERSION").read_text(encoding="utf-8").strip() == "2.1.8"
        assert (app_dir / "_internal" / "houdini_agent" / "mod.py").read_text(encoding="utf-8").strip() == "OLD_CODE"
        assert not (state_dir / "updates" / "pending_verify.json").exists()

    def test_mark_update_healthy_cleans_verify_and_rollback(self, tmp_path, monkeypatch):
        state_dir = tmp_path / "state"
        app_dir = tmp_path / "app"
        rb = state_dir / "updates" / "rollback"
        rb.mkdir(parents=True)
        (rb / "old.txt").write_text("old", encoding="utf-8")
        vf = state_dir / "updates" / "pending_verify.json"
        vf.write_text(json.dumps({"rollback_dir": str(rb), "attempts": 1}), encoding="utf-8")
        monkeypatch.setattr(updater, "_user_state_dir", lambda: state_dir)
        monkeypatch.setattr(updater, "app_install_dir", lambda: app_dir)

        assert updater.mark_update_healthy() is True
        assert not vf.exists()
        assert not rb.exists()

    def test_mark_update_healthy_merges_old_meshy_cache_before_cleanup(self, tmp_path, monkeypatch):
        import houdini_agent.utils.app_dirs as app_dirs
        state_dir, app_dir, data = tmp_path / "state", tmp_path / "app", tmp_path / "data"
        old_meshy = app_dir / "_update_bak" / "_internal" / "cache" / "meshy"
        (old_meshy / "task_old").mkdir(parents=True)
        (old_meshy / "task_old" / "model.glb").write_text("old", encoding="utf-8")
        (old_meshy / "task_both").mkdir()
        (old_meshy / "task_both" / "model.glb").write_text("stale", encoding="utf-8")
        (app_dir / "_update_bak" / "_internal" / "houdini_agent").mkdir(parents=True)
        new_meshy = data / "cache" / "meshy"
        (new_meshy / "task_new").mkdir(parents=True)
        (new_meshy / "task_both").mkdir()
        (new_meshy / "task_both" / "model.glb").write_text("fresh", encoding="utf-8")
        state_dir.mkdir()
        (state_dir / "updates").mkdir()
        (state_dir / "updates" / "pending_verify.json").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(updater, "_user_state_dir", lambda: state_dir)
        monkeypatch.setattr(updater, "app_install_dir", lambda: app_dir)
        monkeypatch.setattr(app_dirs, "data_root", lambda: data)

        assert updater.mark_update_healthy() is True
        assert (new_meshy / "task_old" / "model.glb").read_text(encoding="utf-8") == "old"
        assert (new_meshy / "task_new").is_dir()
        assert (new_meshy / "task_both" / "model.glb").read_text(encoding="utf-8") == "fresh"
        assert not (app_dir / "_update_bak").exists()

    def test_mark_update_healthy_keeps_unmigrated_data(self, tmp_path, monkeypatch):
        import shared.common_utils as cu
        state_dir, app_dir = tmp_path / "state", tmp_path / "app"
        old_cache = app_dir / "_update_bak" / "_internal" / "cache" / "meshy" / "task_old"
        old_cache.mkdir(parents=True)
        (app_dir / "_update_bak" / "_internal" / "houdini_agent").mkdir()
        (state_dir / "updates").mkdir(parents=True)
        (state_dir / "updates" / "pending_verify.json").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(updater, "_user_state_dir", lambda: state_dir)
        monkeypatch.setattr(updater, "app_install_dir", lambda: app_dir)
        monkeypatch.setattr(cu, "migrate_install_dir_data", lambda root, exe_dir: False)

        assert updater.mark_update_healthy() is True
        assert old_cache.is_dir()
        assert not (app_dir / "_update_bak" / "_internal" / "houdini_agent").exists()

    def test_ed25519_manifest_signature_verification(self):
        pytest.importorskip("cryptography")
        import base64
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, PrivateFormat, NoEncryption

        priv = Ed25519PrivateKey.generate()
        priv_b64 = base64.b64encode(priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())).decode("ascii")
        pub_b64 = base64.b64encode(priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode("ascii")

        m = manifest("2.1.9")
        m["signature"] = updater.sign_manifest(m, priv_b64)
        assert updater.verify_manifest_signature(m, pubkey_b64=pub_b64) is True

        # 篡改任意字段后验签必须失败
        tampered = dict(m, version="9.9.9")
        assert updater.verify_manifest_signature(tampered, pubkey_b64=pub_b64) is False
        # 缺少 signature 时在配置了公钥下必须失败
        unsigned = {k: v for k, v in m.items() if k != "signature"}
        assert updater.verify_manifest_signature(unsigned, pubkey_b64=pub_b64) is False

    def test_full_zip_sources_includes_github_release_mirror(self):
        m = manifest("2.1.9")
        m["full_zip"] = {"url": "https://houdini-agent.com/download/HoudiniAgent-Full-2.1.9.zip",
                        "size": 100, "sha256": "ab" * 32}
        cache = {
            "manifest": m,
            "release_data": {
                "tag_name": "v2.1.9",
                "assets": [{
                    "name": "HoudiniAgent-Full-2.1.9.zip",
                    "browser_download_url": "https://github.com/x/y/releases/download/v2.1.9/HoudiniAgent-Full-2.1.9.zip",
                    "size": 100,
                }],
            },
        }
        srcs = updater.full_zip_sources(cache)
        assert len(srcs) == 2
        assert srcs[0]["label"] == "官网更新包"
        assert srcs[1]["label"] == "GitHub 更新包"
        assert srcs[1]["sha256"] == "ab" * 32


def _fake_app(d, ver):
    (d / "_internal" / "PySide6" / "plugins" / "platforms").mkdir(parents=True)
    (d / "Houdini Agent.exe").write_text(ver)
    (d / "_internal" / "VERSION").write_text(ver)
    (d / "_internal" / "PySide6" / "plugins" / "platforms" / "qwindows.dll").write_text(ver)
    for i in range(20):
        (d / "_internal" / ("m%d.pyd" % i)).write_text(ver)


def _run_swap_script(tmp_path, app, staged, mode="swap", extra=()):
    import subprocess
    script = tmp_path / "apply_update.ps1"
    script.write_text(updater._SWAP_SCRIPT_TEMPLATE, encoding="utf-8-sig")
    log = tmp_path / "apply.log"
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-File", str(script), "-WaitPid", "0", "-AppDir", str(app), "-StagedDir", str(staged),
                    "-MetaFile", str(tmp_path / "staged.json"), "-Relaunch", "0", "-LogFile", str(log),
                    "-Mode", mode, "-ToVer", "9.9.9",
                    "-VerifyFile", str(tmp_path / "pending_verify.json"), *extra], check=True, timeout=300)
    return log.read_text(encoding="utf-8-sig")


@pytest.mark.skipif(os.name != "nt", reason="PowerShell swap script is Windows-only")
def test_swap_failure_leaves_installed_version_intact(tmp_path):
    """有程序占着 _internal 里的文件时替换会失败；失败后已安装的版本必须原封不动（2.1.8 会把它删掉）。"""
    app, staged = tmp_path / "app", tmp_path / "staged"
    _fake_app(app, "old")
    _fake_app(staged, "new")
    (app / "config").mkdir()
    (app / "config" / "settings.json").write_text("user")
    before = sorted(p.relative_to(app).as_posix() for p in app.rglob("*"))
    with open(app / "_internal" / "m3.pyd", "rb"):        # 像 Houdini 那样打开着一个文件
        log = _run_swap_script(tmp_path, app, staged)
    assert "update failed" in log
    assert sorted(p.relative_to(app).as_posix() for p in app.rglob("*")) == before
    assert (app / "_internal" / "VERSION").read_text() == "old"
    assert (staged / "_internal" / "VERSION").read_text() == "new"   # 下次退出再试


@pytest.mark.skipif(os.name != "nt", reason="PowerShell swap script is Windows-only")
def test_swap_waits_out_a_briefly_held_staged_file(tmp_path):
    """刚解压的暂存文件被索引 / 杀毒短暂打开时，把新版本搬进安装目录要重试，而不是整次更新失败。"""
    import threading
    app, staged = tmp_path / "app", tmp_path / "staged"
    _fake_app(app, "old")
    _fake_app(staged, "new")
    f = open(staged / "_internal" / "m3.pyd", "rb")
    threading.Timer(3.0, f.close).start()
    log = _run_swap_script(tmp_path, app, staged)
    assert "swap succeeded" in log and "update failed" not in log
    assert (app / "_internal" / "VERSION").read_text() == "new"


@pytest.mark.skipif(os.name != "nt", reason="PowerShell swap script is Windows-only")
def test_swap_and_restore_round_trip(tmp_path):
    app, staged = tmp_path / "app", tmp_path / "staged"
    _fake_app(app, "old")
    _fake_app(staged, "new")
    (app / "config").mkdir()
    (app / "config" / "settings.json").write_text("user")
    log = _run_swap_script(tmp_path, app, staged)
    assert "swap succeeded" in log and "icon cache refreshed" in log and "icon refresh error" not in log
    assert (app / "_internal" / "VERSION").read_text() == "new"
    assert (app / "_update_bak" / "_internal" / "VERSION").read_text() == "old"
    assert "restored" in _run_swap_script(tmp_path, app, app / "_update_bak", mode="restore")
    assert (app / "_internal" / "VERSION").read_text() == "old"
    assert not (app / "_update_bak").exists() and not (app / "_update_failed").exists()
    assert (app / "config" / "settings.json").read_text() == "user"


@pytest.mark.skipif(os.name != "nt", reason="PowerShell swap script is Windows-only")
def test_swap_updates_only_the_uninstall_entry_of_this_folder(tmp_path):
    """替换的是另一份安装（便携目录 / 第二个安装）时，不能改掉注册安装的卸载项版本号。"""
    import winreg
    sub = r"Software\HoudiniAgentUpdaterTest_%d" % os.getpid()
    key = "HKCU:\\" + sub
    other = tmp_path / "other"
    try:
        for target, expect in ((other, "1.0.0"), (tmp_path / "app", "9.9.9")):
            app, staged = tmp_path / "app", tmp_path / ("staged_" + target.name)
            if not app.exists():
                _fake_app(app, "old")
            _fake_app(staged, "new")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sub) as k:
                winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(target) + "\\")
                winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, "1.0.0")
            log = _run_swap_script(tmp_path, app, staged, extra=("-UninstallKey", key))
            assert "swap succeeded" in log
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub) as k:
                assert winreg.QueryValueEx(k, "DisplayVersion")[0] == expect
            shutil.rmtree(app / "_update_bak")
            (tmp_path / "apply.log").unlink()
        assert "not updated" not in log and "updated HKCU DisplayVersion=9.9.9" in log
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)


def _hold_without_write_share(path):
    """像 UE 加载插件 DLL 那样占着文件：别的程序只能读、不能写。返回句柄（用 CloseHandle 关）。"""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    h = k32.CreateFileW(str(path), 0x80000000, 0x1, None, 3, 0x80, None)   # GENERIC_READ, FILE_SHARE_READ
    assert h and h != wintypes.HANDLE(-1).value
    return k32, h


@pytest.mark.skipif(os.name != "nt", reason="PowerShell swap script is Windows-only")
def test_patch_with_file_in_use_changes_nothing_and_records_reason(tmp_path):
    """补丁里有文件被别的程序占着（UE 锁着插件 DLL）：一个文件都不改，留下失败原因给界面显示，
    而不是改到一半再回滚失败（3.0.10 之前会让安装目录新旧混杂，并且每次重启都再试一遍）。"""
    app, staged = tmp_path / "app", tmp_path / "patch"
    _fake_app(app, "old")
    (staged / "_internal").mkdir(parents=True)
    for name in ("VERSION", "m1.pyd", "m3.pyd", "new_only.py"):
        (staged / "_internal" / name).write_text("new")
    failed = tmp_path / "update_failed.json"
    k32, h = _hold_without_write_share(app / "_internal" / "m3.pyd")
    try:
        log = _run_swap_script(tmp_path, app, staged, mode="patch",
                               extra=("-FailedFile", str(failed), "-RollbackDir", str(tmp_path / "rb")))
    finally:
        k32.CloseHandle(h)
    assert "in use, nothing changed" in log and "patch succeeded" not in log
    assert (app / "_internal" / "VERSION").read_text() == "old"
    assert (app / "_internal" / "m1.pyd").read_text() == "old"
    assert not (app / "_internal" / "new_only.py").exists()
    assert (staged / "_internal" / "VERSION").read_text() == "new"          # 暂存保留，关掉占用的程序后重试
    rec = json.loads(failed.read_text(encoding="utf-8"))
    assert rec["version"] == "9.9.9" and "m3.pyd" in rec["reason"] and "没有改动" in rec["reason"]


@pytest.mark.skipif(os.name != "nt", reason="PowerShell swap script is Windows-only")
def test_patch_succeeds_and_writes_no_failure_record(tmp_path):
    app, staged = tmp_path / "app", tmp_path / "patch"
    _fake_app(app, "old")
    (staged / "_internal").mkdir(parents=True)
    for name in ("VERSION", "m3.pyd", "new_only.py"):
        (staged / "_internal" / name).write_text("new")
    failed = tmp_path / "update_failed.json"
    log = _run_swap_script(tmp_path, app, staged, mode="patch",
                           extra=("-FailedFile", str(failed), "-RollbackDir", str(tmp_path / "rb")))
    assert "patch succeeded (3 files)" in log
    assert (app / "_internal" / "m3.pyd").read_text() == "new" and (app / "_internal" / "new_only.py").is_file()
    assert (tmp_path / "rb" / "_internal" / "m3.pyd").read_text() == "old"
    assert not failed.exists()


# ---------------- 替换期间又打开应用 / 启动失败计数 ----------------

@pytest.fixture
def swap_env(tmp_path, monkeypatch):
    """临时状态目录 + 假进程表：procs = {进程号: 启动时刻}。"""
    state, app = tmp_path / "state", tmp_path / "app"
    (state / "updates").mkdir(parents=True)
    app.mkdir()
    procs = {}
    monkeypatch.setattr(updater, "_user_state_dir", lambda: state)
    monkeypatch.setattr(updater, "app_install_dir", lambda: app)
    monkeypatch.setattr(updater, "_process_started", lambda pid: procs.get(pid, 0.0))
    return SimpleNamespace(updates=state / "updates", app=app, procs=procs, lock=state / "updates" / "applying.lock",
                           request=state / "updates" / "relaunch.request")


def _lock(env, pid=700, folder=None, age=0):
    # 与 PowerShell 5.1 的 Set-Content -Encoding UTF8 一致：带 BOM、CRLF
    env.lock.write_bytes(("﻿%d\r\n%s\r\n" % (pid, env.app if folder is None else folder)).encode("utf-8"))
    t = time.time() - age
    os.utime(env.lock, (t, t))


def test_app_opened_during_swap_hands_over_to_script(swap_env):
    _lock(swap_env)
    swap_env.procs[700] = time.time() - 5
    assert updater.hand_over_to_updater() is True
    assert swap_env.request.is_file() and swap_env.lock.is_file()


@pytest.mark.parametrize("case", ["no_lock", "dead_script", "pid_reused", "hung_script", "other_install", "garbage"])
def test_app_starts_normally_when_no_script_will_open_it(swap_env, case):
    if case != "no_lock":
        _lock(swap_env, age={"pid_reused": 60, "hung_script": 3600, "garbage": 60}.get(case, 0),
              folder=swap_env.app.parent / "other" if case == "other_install" else None)
    if case in ("hung_script", "other_install"):
        swap_env.procs[700] = swap_env.lock.stat().st_mtime - 5
    if case == "pid_reused":
        swap_env.procs[700] = time.time() - 10               # 锁写完之后才启动的，不是脚本
    if case == "garbage":
        swap_env.lock.write_bytes(b"")
        os.utime(swap_env.lock, (1, 1))
    assert updater.hand_over_to_updater() is False
    assert updater.wait_for_pending_update(timeout=0.5) is False
    assert not swap_env.request.exists()
    if case in ("dead_script", "pid_reused", "hung_script"):
        assert not swap_env.lock.exists()
    if case == "other_install":
        assert swap_env.lock.exists()                         # 别的安装正在更新，锁不能删


@pytest.mark.parametrize("script_took_it", [True, False])
def test_script_ending_while_app_hands_over_leaves_exactly_one_starter(swap_env, monkeypatch, script_took_it):
    """登记和脚本收尾撞在一起：脚本拿走登记就由脚本打开，没拿走就自己启动，并收回登记。"""
    states = iter(["ours", ""])

    def state():
        s = next(states)
        if s == "" and script_took_it:
            swap_env.request.unlink()
        return s

    monkeypatch.setattr(updater, "_swap_state", state)
    assert updater.hand_over_to_updater() is script_took_it
    assert not swap_env.request.exists() and not list(swap_env.updates.glob("relaunch.request*"))


def test_lock_without_folder_is_waited_for(swap_env):
    """看不出替换的是哪个目录：不能指望脚本来打开，等它结束再启动。"""
    swap_env.lock.write_text("700", encoding="utf-8")
    swap_env.procs[700] = time.time() - 5
    assert updater.hand_over_to_updater() is False
    assert updater.wait_for_pending_update(timeout=0.3) is True


def _pending(env):
    rb = env.updates / "rollback"
    (rb / "_internal").mkdir(parents=True)
    (rb / "_internal" / "VERSION").write_text("1.0.0")
    (env.app / "_internal").mkdir()
    (env.app / "_internal" / "VERSION").write_text("2.0.0")
    (env.updates / "pending_verify.json").write_text(json.dumps({
        "from_version": "1.0.0", "to_version": "2.0.0", "mode": "patch", "attempts": 0,
        "app_dir": str(env.app), "rollback_dir": str(rb)}), encoding="utf-8-sig")


def _launch(env, monkeypatch, pid, started):
    env.procs[pid] = started
    monkeypatch.setattr(updater.os, "getpid", lambda: pid)
    return updater.check_startup_health(max_failures=2)


def test_repeated_opens_while_first_is_alive_do_not_roll_back(swap_env, monkeypatch):
    _pending(swap_env)
    assert _launch(swap_env, monkeypatch, 101, 1000.0)["attempts"] == 1
    for pid in (102, 103, 104):
        r = _launch(swap_env, monkeypatch, pid, 1000.0 + pid)
        assert r["attempts"] == 1 and not r["rolled_back"]
    assert (swap_env.app / "_internal" / "VERSION").read_text() == "2.0.0"


@pytest.mark.parametrize("reuse_pid", [False, True])
def test_crash_loop_rolls_back_on_third_launch(swap_env, monkeypatch, reuse_pid):
    _pending(swap_env)
    for n in (1, 2):
        r = _launch(swap_env, monkeypatch, 101 if reuse_pid else 100 + n, 1000.0 * n)
        assert r["attempts"] == n and not r["rolled_back"]
        if not reuse_pid:
            swap_env.procs.clear()                            # 闪退
    assert _launch(swap_env, monkeypatch, 101 if reuse_pid else 103, 3000.0)["rolled_back"] is True
    assert (swap_env.app / "_internal" / "VERSION").read_text() == "1.0.0"


def test_quick_normal_close_is_not_a_failure(swap_env, monkeypatch):
    """更新后 5 秒内就正常关掉应用，重复多次也不回滚；另一个进程的计数不受影响。"""
    _pending(swap_env)
    for n in range(1, 5):
        assert _launch(swap_env, monkeypatch, 100 + n, 1000.0 * n)["attempts"] == 1
        updater.clear_startup_attempts()
        swap_env.procs.clear()
    _launch(swap_env, monkeypatch, 201, 9000.0)
    monkeypatch.setattr(updater.os, "getpid", lambda: 202)
    updater.clear_startup_attempts()
    assert json.loads((swap_env.updates / "pending_verify.json").read_text(encoding="utf-8"))["attempts"] == 1


@pytest.mark.parametrize("code,hand_over,ran,cleared", [(0, False, 1, 1), (1, False, 1, 0), (0, True, 0, 0)])
def test_launcher_hands_over_or_clears_after_normal_exit(monkeypatch, code, hand_over, ran, cleared):
    import importlib.util
    pytest.importorskip("PySide6")
    from houdini_agent.ui import external_app
    spec = importlib.util.spec_from_file_location("ha_launcher_t", Path(__file__).resolve().parents[1] / "launcher.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    runs, clears = [], []
    monkeypatch.setattr(updater.sys, "frozen", True, raising=False)
    monkeypatch.setattr(updater, "hand_over_to_updater", lambda: hand_over)
    monkeypatch.setattr(updater, "clear_startup_attempts", lambda: clears.append(1))
    monkeypatch.setattr(external_app, "main", lambda: runs.append(1) or code)
    assert mod.launch_external_agent() == code
    assert (len(runs), len(clears)) == (ran, cleared)


@pytest.mark.skipif(os.name != "nt", reason="Windows process times")
def test_process_started_tells_live_from_exited():
    import subprocess
    p = subprocess.Popen([updater.sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    try:
        assert abs(updater._process_started(p.pid) - time.time()) < 30
    finally:
        p.communicate(b"\n", timeout=30)
    assert updater._process_started(p.pid) == 0.0             # 句柄还开着，但已经退出
    assert updater._process_started(0) == 0.0


@pytest.mark.skipif(os.name != "nt", reason="PowerShell swap script is Windows-only")
@pytest.mark.parametrize("busy", [True, False])
def test_patch_refuses_while_app_runs_and_opens_it_when_asked(tmp_path, busy):
    """安装目录里还有程序在运行：补丁一个文件都不改。期间用户打开过应用：不论成败，脚本结束时打开它。"""
    import subprocess
    app, staged = tmp_path / "app", tmp_path / "patch"
    _fake_app(app, "old")
    exe = app / "Houdini Agent.exe"                           # 用 ping.exe 当替身：不带参数启动会立刻退出
    shutil.copyfile(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), exe)
    (staged / "_internal").mkdir(parents=True)
    (staged / "_internal" / "VERSION").write_text("new")
    failed, lock, request = tmp_path / "failed.json", tmp_path / "applying.lock", tmp_path / "relaunch.request"
    request.write_text("")
    os.utime(request, (time.time() - 60,) * 2)                # 已经等了一分钟，不再等满两分钟
    running = subprocess.Popen([str(exe), "-n", "120", "127.0.0.1"], stdout=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW) if busy else None
    try:
        log = _run_swap_script(tmp_path, app, staged, mode="patch", extra=(
            "-FailedFile", str(failed), "-RollbackDir", str(tmp_path / "rb"),
            "-LockFile", str(lock), "-RelaunchFile", str(request)))
    finally:
        if running:
            running.kill()
            running.wait()
    assert (app / "_internal" / "VERSION").read_text() == ("old" if busy else "new")
    assert ("patch succeeded" in log) is not busy
    assert failed.exists() is busy
    if busy:
        assert "Houdini Agent.exe" in json.loads(failed.read_text(encoding="utf-8"))["reason"]
        assert (staged / "_internal" / "VERSION").is_file()
    assert "relaunching" in log and "relaunch error" not in log
    assert not lock.exists() and not list(tmp_path.glob("relaunch.request*"))
