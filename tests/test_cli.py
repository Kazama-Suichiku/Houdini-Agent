# -*- coding: utf-8 -*-
"""命令行版：命令识别、渲染、参数、流式开头孤立字符过滤。"""

from types import SimpleNamespace

import pytest

from houdini_agent.cli import app as cli_app
from houdini_agent.cli import term
from houdini_agent.cli.render import Renderer


def _app():
    a = cli_app.build_parser().parse_args([])
    app = cli_app.App(a)
    app.ctl = SimpleNamespace(isSlashCommand=lambda t: t.startswith("/my-skill"))
    return app


def test_is_command_known_names_and_aliases():
    app = _app()
    assert app.is_command("/help")
    assert app.is_command("/q")
    assert app.is_command("/model claude-opus-5-5")
    assert app.is_command("/my-skill 做一棵树")


def test_houdini_paths_are_messages():
    app = _app()
    assert not app.is_command("/obj 下面有哪些节点")
    assert not app.is_command("/obj/geo1/box1 是什么")
    assert not app.is_command("/")


def test_parser_flags():
    a = cli_app.build_parser().parse_args(["-p", "hi", "--mode", "Ask", "--output", "json", "-y"])
    assert a.prompt == "hi" and a.mode == "Ask" and a.output == "json" and a.yes
    a = cli_app.build_parser().parse_args(["tool", "list_children", '{"path": "/obj"}'])
    assert a.cmd == "tool"


def test_help_text_uses_requested_language():
    english = cli_app.build_parser(language="en").format_help()
    chinese = cli_app.build_parser(language="zh").format_help()

    assert "Houdini Agent CLI" in english
    assert "Send one message" in english
    assert "List online Houdini instances" in english
    assert "Houdini Agent 命令行版" not in english
    assert "非交互" not in english
    assert "Houdini Agent 命令行版" in chinese
    assert "非交互" in chinese


def test_interactive_help_rows_use_requested_language():
    english = cli_app.help_rows("en")
    chinese = cli_app.help_rows("zh")

    def command_names(rows):
        return {token for heading, description in rows for token in heading.split() if token.startswith("/") and description}

    assert ("Tools and resources", "") in english
    assert ("/status", "Version, model, connection, and settings") in english
    assert ("工具与资料", "") in chinese
    assert ("/status", "版本、模型、连接、设置") in chinese
    assert command_names(english) == command_names(chinese)


def test_cli_help_uses_the_saved_language_and_chinese_default(monkeypatch):
    from houdini_agent.utils import lang

    settings = {}

    class FakeSettings:
        def value(self, key, default=None):
            return settings.get(key, default)

    monkeypatch.setattr(lang, "_settings", lambda: FakeSettings())
    monkeypatch.setattr(lang, "_current", None)
    assert "Houdini Agent 命令行版" in cli_app.build_parser().format_help()
    assert ("对话", "") in cli_app.help_rows()

    settings["language"] = "en"
    monkeypatch.setattr(lang, "_current", None)
    assert "Houdini Agent CLI" in cli_app.build_parser().format_help()
    assert ("Conversation", "") in cli_app.help_rows()


def _render(rows):
    term._COLOR = False
    lines = []
    r = Renderer(lambda t="", end="\n": lines.append(t), lambda k, d: lines.append("ASK:" + k))
    for row in rows:
        r.row(row)
    return "\n".join(lines)


def test_renderer_prose_tools_and_confirm():
    row = {"index": 1, "type": "ai", "payload": {}, "blocks": [
        {"kind": "exec", "tools": [{"state": "ok", "name": "list_children", "arg": "/obj",
                                    "detail": "## /obj\n- geo1", "t0": 1.0}], "shells": []},
        {"kind": "prose", "md": "共 1 个节点"},
        {"kind": "confirm", "cid": "c1", "name": "run_python", "arg": "print(1)", "state": "pending"},
    ]}
    text = _render([row])
    assert "◇ list_children  /obj" in text and "╰ ✓ /obj" in text
    assert "共 1 个节点" in text
    assert "ASK:confirm" in text
    # 同一个确认只问一次
    assert _render([row, row]).count("ASK:confirm") == 1


def test_stream_drops_stray_lead_before_tool_call():
    from houdini_agent.utils.ai_client import AIClient
    c = AIClient.__new__(AIClient)

    def run(seq):
        c._chat_stream_impl = lambda *a, **k: iter(seq)
        return [x.get("content") or x["type"] for x in c.chat_stream()]

    assert run([{"type": "content", "content": "ф"}, {"type": "tool_call", "tool_call": {}},
                {"type": "done"}]) == ["tool_call", "done"]
    assert run([{"type": "content", "content": "26"}, {"type": "done"}]) == ["26", "done"]
    assert run([{"type": "content", "content": "<br>"}, {"type": "tool_call", "tool_call": {}}]) == ["tool_call"]
    long_lead = "先看一下 /obj 下面有哪些节点，再决定怎么改"
    assert run([{"type": "content", "content": long_lead}, {"type": "tool_call", "tool_call": {}}]) \
        == [long_lead, "tool_call"]


def test_release_channel_manifests_match_version():
    """npm / Scoop / AUR / winget 清单的版本号必须等于 VERSION（release.ps1 会用 tools/update_channels.py 重写）。"""
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("update_channels", root / "tools" / "update_channels.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.check(mod.version()) == []
    launcher = (root / "packaging" / "npm" / "bin" / "hagent.js").read_text(encoding="utf-8")
    assert "HoudiniAgent-CLI-${VERSION}-win64.zip" in launcher and ".sha256" in launcher


def test_renderer_markdown_lines_and_tables():
    md = "## 结果\n- 第一项 `box1`\n\n| 节点 | 状态 |\n|---|---|\n| /obj/geo1 | 正常 |\n| `/obj` | 空 |\n结束"
    text = _render([{"index": 2, "type": "ai", "payload": {}, "blocks": [{"kind": "prose", "md": md}]}])
    assert "结果" in text and "## " not in text
    assert "• 第一项 box1" in text
    assert "┌" in text and "│ /obj/geo1 │ 正常 │" in text and "│ /obj      │ 空   │" in text
    assert text.rstrip().endswith("结束")


def test_renderer_streams_prose_by_whole_lines():
    term._COLOR = False
    lines = []
    r = Renderer(lambda t="", end="\n": lines.append(t), lambda k, d: None)
    r.running = True
    row = {"index": 5, "type": "ai", "payload": {}, "blocks": [{"kind": "prose", "md": "第一行\n第二"}]}
    r.row(row)
    assert lines[-1] == "第一行"                       # 没写完的半行先不输出
    row["blocks"][0]["md"] = "第一行\n第二行写完了"
    row["payload"]["done_ts"] = 1
    r.running = False
    r.row(row)
    assert lines[-1] == "第二行写完了"


def test_renderer_shows_diff_and_denials():
    from houdini_agent.utils import textdiff
    d = textdiff.unified("a\nb\nc\n", "a\nB\nc\n")
    row = {"index": 3, "type": "ai", "payload": {}, "blocks": [
        {"kind": "exec", "shells": [], "tools": [
            {"state": "ok", "name": "edit_file", "arg": "x.py", "detail": "已修改 x.py",
             "diff": {"path": "x.py", "text": d}},
            {"state": "warn", "name": "execute_python", "arg": "hou.hipFile.load",
             "detail": "⛔ 安全拦截: 禁止用 hou.hipFile 加载"},
        ]}]}
    text = _render([row])
    assert "╭ x.py  +1 −1" in text
    assert "   2 − b" in text and "   2 + B" in text
    assert "⛔" not in text and "⊘ 已拦截 · 禁止用 hou.hipFile 加载" in text


# ---------------- shell completion ----------------

def _subcommands(parser):
    import argparse
    return [n for a in parser._actions if isinstance(a, argparse._SubParsersAction) for n in a.choices]


def test_completion_scripts_cover_every_subcommand_and_mode():
    from houdini_agent.cli import completion

    parser = cli_app.build_parser(language="en")
    subs = _subcommands(parser)
    assert "completion" in subs and "tool" in subs
    for shell in completion.SHELLS:
        script = completion.script(shell, parser)
        for name in subs:
            assert name in script, (shell, name)
        for mode in ("Agent", "Ask", "Plan"):
            assert mode in script
        assert "--port" in script and "--self-test" not in script
        script.encode("ascii")    # a saved copy loads whatever encoding the shell assumes


def test_completion_subcommand_prints_script(capsys):
    assert cli_app.main(["completion", "bash"]) == 0
    assert "complete -o default -F _hagent hagent" in capsys.readouterr().out


def _shell_ok(exe, probe, expect):
    import shutil
    import subprocess

    path = shutil.which(exe)
    if not path:
        return None
    try:
        r = subprocess.run([path] + probe, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return path if r.returncode == 0 and expect in r.stdout else None


def test_powershell_completion_loads_and_completes(tmp_path):
    import subprocess

    import pytest
    from houdini_agent.cli import completion

    exe = _shell_ok("powershell", ["-NoProfile", "-Command", "'ps-ok'"], "ps-ok") or \
        _shell_ok("pwsh", ["-NoProfile", "-Command", "'ps-ok'"], "ps-ok")
    if not exe:
        pytest.skip("PowerShell not available")
    (tmp_path / "hagent.ps1").write_text(completion.script("powershell", cli_app.build_parser()), encoding="ascii")
    (tmp_path / "check.ps1").write_text(
        '. "$PSScriptRoot/hagent.ps1"\n'
        "foreach ($line in @('hagent --mode ', 'hagent --model tools co', 'hagent tool --p')) {\n"
        "  $r = TabExpansion2 -inputScript $line -cursorColumn $line.Length\n"
        "  ($r.CompletionMatches | ForEach-Object { $_.CompletionText }) -join ' '\n"
        "}\n", encoding="ascii")
    r = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(tmp_path / "check.ps1")],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["Agent Ask Plan", "context completion", "--port"]


def test_bash_completion_completes():
    import subprocess

    import pytest
    from houdini_agent.cli import completion

    exe = _shell_ok("bash", ["--version"], "GNU bash")
    if not exe:
        pytest.skip("bash not available")
    check = (
        't(){ COMP_WORDS=("$@"); COMP_CWORD=$((${#COMP_WORDS[@]}-1)); COMPREPLY=(); _hagent; echo "${COMPREPLY[*]}"; }\n'
        't hagent --mode ""\nt hagent --model tools co\nt hagent tool --p\n')
    r = subprocess.run([exe, "-s"], input=completion.script("bash", cli_app.build_parser()) + check,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["Agent Ask Plan", "context completion", "--port"]


def _cli_env(**extra):
    import os
    env = dict(os.environ, PYTHONUTF8="0", **extra)
    return env


def test_help_prints_on_a_western_code_page():
    """输出重定向时 Python 用系统代码页；cp1252 装不下中文帮助。"""
    import subprocess
    import sys
    from pathlib import Path
    r = subprocess.run([sys.executable, "-m", "houdini_agent.cli", "--help"], capture_output=True,
                       cwd=Path(__file__).resolve().parents[1], env=_cli_env(PYTHONIOENCODING="cp1252"), timeout=120)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert "Houdini Agent" in r.stdout.decode("utf-8")


def test_decode_input_accepts_utf8_bom_utf16_and_the_system_code_page(monkeypatch):
    text = "做一棵树"
    monkeypatch.setattr(term.locale, "getencoding", lambda: "cp936")
    for enc in ("utf-8", "utf-8-sig", "utf-16", "cp936"):
        assert term.decode_input(text.encode(enc)) == text, enc


class _Pipe:
    """像管道那样的 stdin：文本层是系统代码页、遇到非法字节就报错。"""
    def __init__(self, data):
        import io
        self._t = io.TextIOWrapper(io.BytesIO(data), encoding="cp1252", errors="strict")

    def __getattr__(self, name):
        return getattr(self._t, name)


def test_piped_stdin_is_read_whatever_the_code_page(monkeypatch):
    import sys
    data = "检查 ”报错” 的节点\n第二行\n".encode("utf-8")           # ” 的 UTF-8 里有 cp1252 没定义的 0x9D
    lines, eof = [], []
    monkeypatch.setattr(sys, "stdin", _Pipe(data))
    term.LineReader(lines.append, lambda: eof.append(1), merge_paste=False)._loop()
    assert lines == ["检查 ”报错” 的节点", "第二行"] and eof == [1]

    sent = []
    monkeypatch.setattr(sys, "stdin", _Pipe(data))
    monkeypatch.setattr(cli_app, "App", lambda a: SimpleNamespace(run=lambda: sent.append(a.prompt) or 0))
    assert cli_app.main(["-p", "-"]) == 0
    assert sent == [data.decode("utf-8")]


def test_stdin_read_error_is_reported(monkeypatch, capsys):
    def broken():
        raise OSError("设备断开")
    monkeypatch.setattr(term, "_read_line", broken)
    eof = []
    term.LineReader(lambda t: None, lambda: eof.append(1))._loop()
    assert eof == [1] and "设备断开" in capsys.readouterr().err


def test_tool_args_json_errors_and_bom_files(tmp_path):
    import pytest
    from houdini_agent.cli import direct
    with pytest.raises(SystemExit, match="不是合法的 JSON(.|\n)*@文件"):
        direct._args_json("{network_path: /obj}")               # PowerShell 5.1 把双引号吃掉后的样子
    f = tmp_path / "args.json"
    f.write_text('{"path": "/obj/树"}', encoding="utf-8-sig")    # PowerShell 5.1 的 Set-Content -Encoding UTF8
    assert direct._args_json("@%s" % f) == {"path": "/obj/树"}


def test_py_file_with_bom(tmp_path, monkeypatch):
    from houdini_agent.cli import direct
    f = tmp_path / "a.py"
    f.write_text("print('树')", encoding="utf-8-sig")
    got = []
    monkeypatch.setattr(direct, "_client", lambda port, timeout: SimpleNamespace(
        execute_tool=lambda name, args: got.append(args["code"]) or {"success": True}))
    assert direct.run(SimpleNamespace(cmd="py", port=None, timeout=5, code="@%s" % f)) == 0
    assert got == ["print('树')"]


def test_direct_commands_pick_a_live_instance(monkeypatch):
    """异常退出的 Houdini 留下的登记比在线的还新：跳过它。"""
    from houdini_agent.cli import direct

    class FakeClient:
        def __init__(self, port=None, request_timeout=0):
            self.port = port

        def ping(self, timeout=None):
            return {"status": "ok"} if self.port == 5002 else None

    monkeypatch.setattr(direct, "BridgeClient", FakeClient)
    monkeypatch.setattr(direct, "registered_ports", lambda: [5001, 5002, 5003])
    assert direct._client(None, 5).port == 5002
    assert direct._client(5001, 5).port == 5001                  # 明确指定的端口不改
    monkeypatch.setattr(direct, "registered_ports", lambda: [5001])
    assert direct._client(None, 5).port is None                  # 都不在线：交给默认解析


def test_update_command_runs_hagent_update_without_swapping_code(monkeypatch):
    """/update 和 hagent update 走同一套逻辑，但补丁只暂存、下次启动再换（apply_now=False）；出错只提示。"""
    from houdini_agent.cli import update
    app = _app()
    notes = []
    app.note = lambda text, style="gray": notes.append((text, style))
    seen = []
    monkeypatch.setattr(update, "run", lambda out=print, apply_now=True: seen.append((out, apply_now)) or 0)
    app.cmd_update("")
    assert seen == [(app.note, False)]

    def boom(out=print, apply_now=True):
        raise OSError("磁盘满了")
    monkeypatch.setattr(update, "run", boom)
    app.cmd_update("")
    assert notes[-1] == ("更新失败：磁盘满了", "red")


def _run_app(monkeypatch, argv):
    """真的 Controller 跑一遍启动，到进入事件循环为止；返回 (退出码, 发出的消息, 是否进了事件循环)。"""
    import os
    import pytest
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.houdini_coordinator import HoudiniCoordinator
    sent, looped = [], []
    monkeypatch.setattr(Controller, "send", lambda self, text: sent.append(text) or True)
    monkeypatch.setattr(HoudiniCoordinator, "start", lambda self: None)
    for cls in (QCoreApplication, QApplication):               # 同一进程里别的测试可能先建了无界面的 QCoreApplication
        monkeypatch.setattr(cls, "exec", lambda *a: looped.append(1) or 0)
    monkeypatch.setattr(QCoreApplication, "setQuitOnLastWindowClosed", lambda *a: None, raising=False)
    monkeypatch.setattr(cli_app.signal, "signal", lambda *a: None)
    monkeypatch.setattr(cli_app.App, "_quiet_internal_prints", lambda self: None)
    return cli_app.App(cli_app.build_parser().parse_args(argv)).run(), sent, bool(looped)


def test_print_mode_refuses_bad_overrides_before_sending(monkeypatch, capsys, tmp_path):
    for argv, msg in ((["--model", "no-such-model-xyz"], "没有这个模型：no-such-model-xyz"),
                      (["--provider", "nope"], "没有这个供应商：nope"),
                      (["--effort", "warp9"], "warp9"),
                      (["--image", str(tmp_path / "none.png")], "图片没有附上")):
        code, sent, looped = _run_app(monkeypatch, ["-p", "hi"] + argv)
        assert (code, sent, looped) == (2, [], False), argv
        assert msg in capsys.readouterr().err


def test_print_mode_accepts_the_current_provider(monkeypatch, capsys):
    """setProvider 对「已经是它」也返回 False，不能当成供应商不存在。"""
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    _keep = QApplication.instance() or QApplication([])  # noqa: F841
    code, _, looped = _run_app(monkeypatch, ["-p", "hi", "--provider", Controller(ChatModel())._provider])
    assert (code, looped) == (0, True), capsys.readouterr().err


def test_interactive_mode_warns_but_starts(monkeypatch, capsys):
    import sys
    monkeypatch.setattr(sys, "stdin", _Pipe(b""))
    monkeypatch.setattr(cli_app.App, "_start_line_reader", lambda self: None)
    code, _, looped = _run_app(monkeypatch, ["--provider", "nope"])
    assert looped and code == 2
    assert "没有这个供应商：nope" in capsys.readouterr().out


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class _FakeHost:
    """headless.Host 的调用逻辑 + 假的执行链：不碰真实的 Houdini / 编辑器。"""

    @staticmethod
    def make(monkeypatch, results, persistent=False):
        from houdini_agent.cli import headless
        calls = []
        host = headless.Host(persistent=persistent)
        monkeypatch.setattr(host, "refresh_instances", lambda: None)
        monkeypatch.setattr(host.ctl, "_tool_executor", lambda name, **kw: calls.append((name, kw)) or results(name, kw))
        return host, calls


def test_direct_tool_command(monkeypatch, tmp_path, capsys, qapp):
    """hagent tool：每个软件和通用工具都能调；界面专用的、后台的、停用插件的说清楚为什么不行；截图存成文件。"""
    import base64
    import json
    from houdini_agent import plugins
    from houdini_agent.cli import direct
    from houdini_agent.utils import app_dirs
    monkeypatch.setattr(plugins, "is_enabled", lambda pid: pid != "unity")
    monkeypatch.setattr(app_dirs, "data_root", lambda: tmp_path)
    jpg = b"\xff\xd8\xff-jpeg"
    host, calls = _FakeHost.make(monkeypatch, lambda name, kw: {
        "success": name != "ue_status", "_viewport_images": [base64.b64encode(jpg).decode()] if "capture" in name else None})
    monkeypatch.setattr(direct, "_host", lambda a: host)

    def tool(name, args="{}"):
        code = direct.run(SimpleNamespace(cmd="tool", name=name, args=args, port=None, timeout=5))
        return code, json.loads(capsys.readouterr().out)

    code, res = tool("capture_viewport", '{"width": 64}')
    assert code == 0 and not [k for k in res if k.startswith("_")]
    assert res["images"][0].endswith(".jpg") and open(res["images"][0], "rb").read() == jpg
    assert tool("ue_status")[0] == 2 and tool("meshy_balance")[0] == 0 and tool("save_memory")[0] == 0
    assert [c[0] for c in calls] == ["capture_viewport", "ue_status", "meshy_balance", "save_memory"]
    assert calls[0][1] == {"width": 64}
    for name, args in (("unity_status", "{}"), ("nope", "{}"), ("ask_question", "{}"),
                       ("run_rop", '{"background": true}'), ("execute_shell", '{"run_in_background": true}')):
        code, res = tool(name, args)
        assert code == 2 and res["error"], name
    assert len(calls) == 4


def test_headless_catalog_covers_every_tool(monkeypatch):
    """除了只对自己的对话界面有意义的，Houdini Agent 的工具全部列出，并归到对的软件。"""
    from houdini_agent import plugins
    from houdini_agent.bridge.doctor import CONNECTION_TOOLS
    from houdini_agent.cli import headless
    from houdini_agent.core import app_tools
    from houdini_agent.ui.agent_session import _base_tools
    monkeypatch.setattr(plugins, "is_enabled", lambda pid: True)
    owner = {fn["name"]: app for app, fn in headless.catalog()}
    every = {t["function"]["name"] for t in _base_tools() + app_tools.all_schemas(include_deferred=True) + list(CONNECTION_TOOLS)}
    assert set(owner) == every - headless.UI_ONLY
    assert set(owner.values()) == set(headless.APPS)
    for name, app in owner.items():
        prefix = {"ue": "unreal", "unity": "unity", "blender": "blender"}.get(name.split("_")[0])
        assert (prefix or app) == app, name
    assert owner["import_3d_asset"] == owner["restore_checkpoint"] == "houdini"
    assert owner["meshy_text_to_image"] == owner["run_subagent"] == "general"
    assert {f["name"] for _a, f in headless.catalog("unity")} == {n for n, a in owner.items() if a == "unity"}


def test_headless_host_leaves_app_state_alone(monkeypatch, qapp):
    """无界面环境不取走定时任务、不写会话、不会自己让模型接着干活；常驻时才自动存检查点。"""
    from houdini_agent.cli import headless
    from houdini_agent.core.app_tools import checkpoints, schedule_tools
    schedule_tools.stop()
    host = headless.Host(persistent=True)
    schedule_tools.handle(host.ctl, "list_scheduled_tasks", {})
    assert schedule_tools._state.get("thread") is None and not host.ctl._watch_timer.isActive()
    host.ctl._save_all(flush=True)
    assert not list(host.ctl._cache_dir.glob("**/*.json"))
    host.ctl.app_enqueue_feedback("做完了", "x")
    assert not host.ctl._running and host.ctl.take_notes() == ["做完了"] and host.ctl.take_notes() == []
    assert host.ctl._await_confirm("ue_launch_editor", {}) is True
    saved = []
    monkeypatch.setattr(checkpoints, "_connected", lambda ctx: True)
    monkeypatch.setattr(checkpoints, "save_checkpoint", lambda ctx, **kw: saved.append(kw) or {"success": True, "entry": {}})
    checkpoints.maybe_auto_checkpoint(host.ctl, "create_node", "t-mcp")
    checkpoints.maybe_auto_checkpoint(headless.Host().ctl, "create_node", "t-once")
    assert len(saved) == 1


def test_mcp_server_protocol(monkeypatch, qapp):
    import base64
    import json
    import time as _t
    from houdini_agent.cli import mcp_server
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()
    host, calls = _FakeHost.make(monkeypatch, lambda name, kw: (
        {"success": True, "result": "好", "_viewport_image": png} if name == "capture_viewport"
        else {"success": False, "error": "没连上"}), persistent=True)
    sent = []
    srv = mcp_server.Server(host, lambda line: sent.append(json.loads(line)), apps=["blender"])

    def ask(method, params=None, rid=1):
        sent.clear()
        srv.handle({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        end = _t.time() + 20
        while not sent and _t.time() < end:
            _t.sleep(0.01)
        return sent[0]

    init = ask("initialize", {"protocolVersion": "2025-06-18"})["result"]
    assert init["protocolVersion"] == "2025-06-18" and init["capabilities"]["tools"] and "run_skill" in init["instructions"]
    assert ask("initialize", {"protocolVersion": "1999"})["result"]["protocolVersion"] == mcp_server.VERSIONS[0]
    tools = {t["name"]: t for t in ask("tools/list")["result"]["tools"]}
    assert {"blender_status", "meshy_balance", "run_skill"} <= set(tools)
    assert not {"create_node", "ue_status", "read_file", "ask_question"} & set(tools)      # --app blender；外部 Agent 自带的不列
    assert all(t["inputSchema"]["type"] == "object" for t in tools.values())
    assert tools["run_skill"]["annotations"]["readOnlyHint"] and not tools["execute_shell"]["annotations"]["readOnlyHint"]
    host.ctl.app_enqueue_feedback("后台渲染完成", "")
    res = ask("tools/call", {"name": "capture_viewport", "arguments": {}}, rid="a")
    assert res["id"] == "a" and not res["result"]["isError"]
    assert res["result"]["content"] == [{"type": "text", "text": "好"},
                                        {"type": "image", "data": png, "mimeType": "image/png"},
                                        {"type": "text", "text": "后台渲染完成"}]
    res = ask("tools/call", {"name": "ue_status"})["result"]
    assert res == {"content": [{"type": "text", "text": "没连上"}], "isError": True}
    assert ask("nope")["error"]["code"] == -32601
    sent.clear()
    srv.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert not sent and not srv._running
    host.session.deferred_tools = {"mcp__x__y": {"type": "function", "function": {"name": "mcp__x__y"}}}
    srv.check_changed()
    assert sent == [{"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}]


def test_direct_skills(capsys):
    from houdini_agent.cli import direct

    def skill(name, resource=""):
        code = direct.run(SimpleNamespace(cmd="skill", name=name, resource=resource))
        return code, capsys.readouterr()

    from houdini_agent import skills
    skills._registry.clear()                                    # 冷启动：加载日志不能混进标准输出
    skills._loaded = False
    assert direct.run(SimpleNamespace(cmd="skills")) == 0
    listed = capsys.readouterr().out
    assert listed.startswith(tuple("abcdefghijklmnopqrstuvwxyz")) and "\nvellum\n" in listed and "\nue-pcg\n" in listed
    code, out = skill("vellum")
    assert code == 0 and out.out.startswith("# Vellum")
    name, res = next((n, r[0]) for n, rec in sorted(skills._registry.items()) for r in [skills._skillmd_resources(rec)] if r)
    assert "hagent skill %s" % name in skill(name)[1].out
    assert skill(name, res)[0] == 0 and skill("vellum", "@%s/%s" % (name, res))[0] == 0
    for bad in (("nope", ""), ("vellum", "../../plugin.json"), ("vellum", "@nope/x.md")):
        code, out = skill(*bad)
        assert code == 1 and not out.out and out.err
