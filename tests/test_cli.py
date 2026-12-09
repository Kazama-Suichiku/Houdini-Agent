# -*- coding: utf-8 -*-
"""命令行版：命令识别、渲染、参数、流式开头孤立字符过滤。"""

from types import SimpleNamespace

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
