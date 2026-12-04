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
    assert "list_children(/obj)" in text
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
