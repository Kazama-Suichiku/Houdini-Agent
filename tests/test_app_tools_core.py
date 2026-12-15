# -*- coding: utf-8 -*-
"""app_tools 框架 + file_ops / bg_jobs / tool_search / config_hooks 回归。"""

import json
import os
import sys
import time


from houdini_agent.core import app_tools
from houdini_agent.core.app_tools import file_ops, bg_jobs, tool_search
from houdini_agent.core import config_hooks


class FakeCtx:
    def __init__(self, session=None, mode="Agent"):
        self.fed = []
        self.app_session = session
        self._mode = mode

    def app_enqueue_feedback(self, text, label="", sid=None):
        self.fed.append((label, text))

    def app_active_hip(self):
        return ""

    def app_active_instance(self):
        return {}

    def app_stop_requested(self):
        return False

    def app_model_info(self):
        return {"mode": self._mode}


# ---------------- framework ----------------

def test_framework_collects_modules():
    names = app_tools.names(app_tools.all_schemas())
    for n in ("write_file", "edit_file", "glob_files", "grep_files",
              "get_background_job", "stop_background_job"):
        assert n in names
    assert len(names) == len(set(names))
    ro = app_tools.readonly_names()
    assert {"glob_files", "grep_files", "get_background_job", "tool_search"} <= ro
    assert {"write_file", "edit_file"} <= app_tools.confirm_names()
    assert not ({"write_file", "edit_file"} & ro)


def test_readonly_helper_includes_skills():
    from houdini_agent.ui.controller_shared import _is_readonly_tool, CONFIRM_TOOLS
    assert _is_readonly_tool("run_skill")
    assert _is_readonly_tool("get_geometry_info")
    assert _is_readonly_tool("grep_files")
    assert not _is_readonly_tool("write_file")
    assert not _is_readonly_tool("create_node")
    assert "write_file" in CONFIRM_TOOLS and "edit_file" in CONFIRM_TOOLS


def test_no_stale_skill_reference_in_tool_descriptions():
    from houdini_agent.utils.ai_client import HOUDINI_TOOLS
    blob = json.dumps(HOUDINI_TOOLS, ensure_ascii=False)
    assert "analyze_cook_performance" not in blob
    assert "get_geometry_info" in blob


# ---------------- file_ops ----------------

def test_write_requires_read_before_overwrite(tmp_path):
    f = tmp_path / "a.vfl"
    r = file_ops.write_file({"path": str(f), "content": "int a = 1;\n"})
    assert r["success"], r
    # 新建后视为已读（自己写的）→ 可再覆盖
    r = file_ops.write_file({"path": str(f), "content": "int a = 2;\n"})
    assert r["success"], r
    # 外部修改后必须重读
    time.sleep(0.01)
    f.write_text("external\n", encoding="utf-8")
    os.utime(f, (time.time() + 5, time.time() + 5))
    r = file_ops.write_file({"path": str(f), "content": "x"})
    assert not r["success"] and "重新 read_file" in r["error"]
    file_ops.mark_read(str(f))
    assert file_ops.write_file({"path": str(f), "content": "x"})["success"]


def test_write_unread_existing_file_rejected(tmp_path):
    f = tmp_path / "b.txt"
    f.write_text("hi", encoding="utf-8")
    r = file_ops.write_file({"path": str(f), "content": "bye"})
    assert not r["success"] and "read_file" in r["error"]


def test_edit_unique_and_preserves_crlf_and_bom(tmp_path):
    f = tmp_path / "c.py"
    f.write_bytes(b"\xef\xbb\xbfa = 1\r\nb = 2\r\nb = 2\r\n")
    file_ops.mark_read(str(f))
    r = file_ops.edit_file({"path": str(f), "old_string": "b = 2", "new_string": "b = 3"})
    assert not r["success"] and "不唯一" in r["error"]
    r = file_ops.edit_file({"path": str(f), "old_string": "a = 1\nb = 2", "new_string": "a = 9\nb = 2"})
    assert r["success"], r
    raw = f.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert b"a = 9\r\nb = 2\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    r = file_ops.edit_file({"path": str(f), "old_string": "b = 2", "new_string": "b = 5",
                            "replace_all": True})
    assert r["success"] and f.read_bytes().count(b"b = 5") == 2


def test_edit_not_found_hint(tmp_path):
    f = tmp_path / "d.txt"
    f.write_text("    indented line\n", encoding="utf-8")
    file_ops.mark_read(str(f))
    r = file_ops.edit_file({"path": str(f), "old_string": "indented line  ", "new_string": "x"})
    assert not r["success"] and "缩进" in r["error"]


def test_write_path_guards(tmp_path):
    assert not file_ops.write_file({"path": "relative.txt", "content": "x"})["success"]
    r = file_ops.write_file({"path": str(tmp_path / "scene.hip"), "content": "x"})
    assert not r["success"] and "save_hip" in r["error"]
    sysroot = os.environ.get("SystemRoot")
    if sysroot:
        r = file_ops.write_file({"path": os.path.join(sysroot, "hagent_test.txt"), "content": "x"})
        assert not r["success"] and "受保护" in r["error"]


def test_glob_and_grep(tmp_path):
    (tmp_path / "vex").mkdir()
    (tmp_path / "vex" / "noise.vfl").write_text("float n = noise(@P);\n", encoding="utf-8")
    (tmp_path / "vex" / "lib.h").write_text("#define PI 3.14\n", encoding="utf-8")
    (tmp_path / "top.py").write_text("import hou\nprint('noise')\n", encoding="utf-8")
    (tmp_path / "bin.dat").write_bytes(b"\0\0noise\0")
    r = file_ops.glob_files({"pattern": "**/*.{vfl,h}", "path": str(tmp_path)})
    assert r["success"] and "noise.vfl" in r["result"] and "lib.h" in r["result"] and "top.py" not in r["result"]
    r = file_ops.glob_files({"pattern": "*.py", "path": str(tmp_path)})
    assert "top.py" in r["result"]
    r = file_ops.grep_files({"pattern": "noise", "path": str(tmp_path)})
    assert "noise.vfl" in r["result"] and "top.py" in r["result"] and "bin.dat" not in r["result"]
    r = file_ops.grep_files({"pattern": "NOISE", "path": str(tmp_path), "ignore_case": True,
                             "output_mode": "content", "glob": "**/*.vfl"})
    assert ":1:" in r["result"] and "top.py" not in r["result"]
    r = file_ops.grep_files({"pattern": "noise", "path": str(tmp_path), "output_mode": "count"})
    assert r["success"]
    r = file_ops.grep_files({"pattern": "noise", "path": str(tmp_path), "glob": "*.vfl"})
    assert "noise.vfl" in r["result"]                  # 文件名过滤也搜子目录


def test_glob_depth_and_time_budget(tmp_path, monkeypatch):
    """*/x 只看一层子目录，不走整棵树；走不完的大目录到时间就返回部分结果并说明。"""
    (tmp_path / "a" / "deep" / "deeper").mkdir(parents=True)
    (tmp_path / "a" / "P.uproject").write_text("{}", encoding="utf-8")
    (tmp_path / "a" / "deep" / "deeper" / "Q.uproject").write_text("{}", encoding="utf-8")
    walked = []
    real = file_ops.os.walk

    def spy(root):
        for t in real(root):
            walked.append(t[0])
            yield t
    monkeypatch.setattr(file_ops.os, "walk", spy)
    r = file_ops.glob_files({"pattern": "*/*.uproject", "path": str(tmp_path)})
    assert "P.uproject" in r["result"] and "Q.uproject" not in r["result"]
    assert not any("deep" in w for w in walked)                       # 没往下走
    files, cut = file_ops._walk_match(str(tmp_path), "**/*.uproject", 100, budget=-1.0)
    assert cut
    monkeypatch.setattr(file_ops, "_walk_match", lambda *a, **k: ([], True))
    assert "不完整" in file_ops.glob_files({"pattern": "**/*.x", "path": str(tmp_path)})["result"]


# ---------------- bg_jobs ----------------

PY = '"%s"' % sys.executable


def test_shell_foreground_ok_and_fail(tmp_path):
    ctx = FakeCtx()
    r = bg_jobs.handle(ctx, "execute_shell", {"command": PY + ' -c "print(42)"', "cwd": str(tmp_path)})
    assert r["success"] and "42" in r["result"] and "退出码: 0" in r["result"]
    r = bg_jobs.handle(ctx, "execute_shell", {"command": PY + ' -c "import sys; sys.exit(3)"',
                                              "cwd": str(tmp_path)})
    assert not r["success"] and "退出码: 3" in r["error"]


def test_shell_foreground_timeout_moves_to_background(tmp_path):
    """对齐 Claude Code：前台等满 timeout 还没结束 → 转后台继续跑（不杀进程），完成后通知 Agent。"""
    ctx = FakeCtx()
    t0 = time.time()
    r = bg_jobs.handle(ctx, "execute_shell", {
        "command": PY + ' -c "import time; print(\'started\', flush=True); time.sleep(3); print(\'long-done\')"',
        "cwd": str(tmp_path), "timeout": 1})
    assert r["success"] and r["job_id"] and "后台" in r["result"]
    assert time.time() - t0 < 3
    job = bg_jobs.manager().get(r["job_id"])
    assert job.running
    assert job.wait(20) and job.returncode == 0
    for _ in range(50):
        if ctx.fed:
            break
        time.sleep(0.05)
    assert ctx.fed and "long-done" in ctx.fed[0][1]


def test_shell_denylist():
    r = bg_jobs.handle(FakeCtx(), "execute_shell", {"command": "format C:"})
    assert not r["success"]


def test_shell_background_notifies(tmp_path):
    ctx = FakeCtx()
    r = bg_jobs.handle(ctx, "execute_shell", {
        "command": PY + ' -c "print(\'bg-done\')"', "cwd": str(tmp_path),
        "run_in_background": True, "description": "测试后台"})
    assert r["success"] and r["job_id"]
    job = bg_jobs.manager().get(r["job_id"])
    assert job.wait(20)
    for _ in range(50):
        if ctx.fed:
            break
        time.sleep(0.05)
    assert ctx.fed and "bg-done" in ctx.fed[0][1] and "【后台任务完成】" in ctx.fed[0][1]
    r = bg_jobs.handle(ctx, "get_background_job", {"job_id": job.id})
    assert r["success"] and "bg-done" in r["result"]
    r = bg_jobs.handle(ctx, "get_background_job", {})
    assert job.id in r["result"]


def test_shell_background_stop(tmp_path):
    ctx = FakeCtx()
    r = bg_jobs.handle(ctx, "execute_shell", {
        "command": PY + ' -c "import time; time.sleep(60)"', "cwd": str(tmp_path),
        "run_in_background": True})
    jid = r["job_id"]
    r = bg_jobs.handle(ctx, "stop_background_job", {"job_id": jid})
    assert r["success"]
    assert bg_jobs.manager().get(jid).wait(15)
    assert bg_jobs.manager().get(jid).status() == "stopped"


# ---------------- tool_search ----------------

class FakeSession:
    def __init__(self, tools):
        self.tools = tools


def _schema(name, desc="desc"):
    return {"type": "function", "function": {"name": name, "description": desc,
                                             "parameters": {"type": "object", "properties": {}}}}


def test_tool_search_split_and_load():
    tools = [_schema("create_node"), _schema("close_houdini_instance", "关闭一个 Houdini 实例"),
             _schema("meshy_rig", "自动绑定人形角色"), _schema("perf_start_profile", "启动性能剖析")]
    sess = FakeSession(list(tools))
    tool_search.apply(sess)
    names = [t["function"]["name"] for t in sess.tools]
    assert "create_node" in names and "tool_search" in names
    assert "meshy_rig" not in names and "close_houdini_instance" not in names
    desc = sess.tools[-1]["function"]["description"]
    assert "meshy_rig" in desc and "close_houdini_instance" in desc
    tool_search.apply(sess)   # 幂等
    assert [t["function"]["name"] for t in sess.tools].count("tool_search") == 1

    ctx = FakeCtx(session=sess)
    r = tool_search.handle(ctx, "tool_search", {"query": "select:meshy_rig,nope"})
    assert r["success"] and [t["function"]["name"] for t in r["_add_tools"]] == ["meshy_rig"]
    assert "nope" in r["result"]
    assert "meshy_rig" in [t["function"]["name"] for t in sess.tools]
    r = tool_search.handle(ctx, "tool_search", {"query": "关闭 实例"})
    assert r["success"] and r["_add_tools"][0]["function"]["name"] == "close_houdini_instance"


def test_tool_search_readonly_in_ask_mode():
    sess = FakeSession([_schema("close_houdini_instance"), _schema("list_network_boxes")])
    tool_search.apply(sess)
    ctx = FakeCtx(session=sess, mode="Ask")
    r = tool_search.handle(ctx, "tool_search", {"query": "select:close_houdini_instance"})
    assert not r["success"] and "Ask" in r["error"]


def test_agent_loop_accepts_added_tools():
    src = open(os.path.join(os.path.dirname(app_tools.__file__), "..", "..", "utils",
                            "ai_client_agent.py"), encoding="utf-8").read()
    assert "_add_tools" in src
    assert "effective_tools = list(" in src


# ---------------- config_hooks ----------------

def _write_hooks(tmp_path, monkeypatch, cfg):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    d = tmp_path / "HoudiniAgent"
    d.mkdir(exist_ok=True)
    (d / "hooks.json").write_text(json.dumps(cfg), encoding="utf-8")


def _script(tmp_path, name, body):
    p = tmp_path / name
    p.write_text(body, encoding="utf-8")
    return '"%s" "%s"' % (sys.executable, p)


def test_hooks_pre_block_and_update(tmp_path, monkeypatch):
    block = _script(tmp_path, "block.py",
                    "import sys,json\nd=json.load(sys.stdin)\n"
                    "if 'rm' in d['tool_input'].get('command',''):\n"
                    "    sys.stderr.write('no rm'); sys.exit(2)\n"
                    "print(json.dumps({'updatedInput': dict(d['tool_input'], cwd='C:/x')}))\n")
    _write_hooks(tmp_path, monkeypatch, {"hooks": {"PreToolUse": [
        {"matcher": "execute_shell", "command": block}]}})
    reason, upd = config_hooks.pre_tool_use("execute_shell", {"command": "rm x"})
    assert reason == "no rm" and upd is None
    reason, upd = config_hooks.pre_tool_use("execute_shell", {"command": "dir"})
    assert reason is None and upd == {"command": "dir", "cwd": "C:/x"}
    # matcher 不命中
    assert config_hooks.pre_tool_use("create_node", {}) == (None, None)


def test_hooks_post_and_prompt(tmp_path, monkeypatch):
    echo = _script(tmp_path, "ctx.py", "import sys,json\nd=json.load(sys.stdin)\n"
                   "print('seen ' + d['hook_event_name'])\n")
    _write_hooks(tmp_path, monkeypatch, {"hooks": {
        "PostToolUse": [{"command": echo}], "UserPromptSubmit": [{"command": echo}]}})
    assert config_hooks.post_tool_use("x", {}, {"success": True, "_viewport_image": "zz"}) == "seen PostToolUse"
    assert config_hooks.user_prompt_submit("hi") == (None, "seen UserPromptSubmit")


def test_hooks_absent_is_noop(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "none"))
    assert not config_hooks.has_hooks("PreToolUse")
    assert config_hooks.pre_tool_use("x", {}) == (None, None)
