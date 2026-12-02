# -*- coding: utf-8 -*-
"""工具门控与引用的一致性（README 核对时发现的问题）。"""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_confirm_and_readonly_sets():
    from houdini_agent.ui.controller_shared import CONFIRM_TOOLS, _is_readonly_tool
    assert "run_skill" not in CONFIRM_TOOLS          # 只读 Markdown
    assert "close_houdini_instance" in CONFIRM_TOOLS  # 会关掉用户的 Houdini
    assert _is_readonly_tool("list_houdini_instances")
    assert _is_readonly_tool("run_skill")


def test_run_skill_is_not_scene_mutating():
    from houdini_agent.core.app_tools.checkpoints import MUTATING_TOOLS
    assert "run_skill" not in MUTATING_TOOLS
    src = (ROOT / "houdini_agent" / "bridge" / "server.py").read_text(encoding="utf-8")
    assert '"execute_python", "run_skill"' not in src


def test_no_references_to_missing_skills():
    from houdini_agent.skills import _load_all, _registry
    _load_all()
    import re
    from houdini_agent.core.system_prompt import ROUTES
    refs = {n for _, names in ROUTES for n in names}
    texts = [p.read_text(encoding="utf-8") for p in (ROOT / "houdini_agent").rglob("*")
             if p.suffix in (".md", ".py") and p.is_file() and "node_modules" not in p.parts]
    for t in texts:
        refs |= set(re.findall(r"run_skill\([\"']([a-z0-9][a-z0-9_-]*[a-z0-9])[\"']\)", t))
    missing = sorted(r for r in refs if r not in _registry)
    assert not missing, missing


def test_standalone_is_the_only_entry():
    """独立程序是唯一入口：Houdini 内嵌入口已删除，launcher 只启动独立程序。"""
    for gone in ("shelf_tool.py", "main.py", "ui/app.py", "QUICK_SHELF_CODE.py"):
        assert not (ROOT / "houdini_agent" / gone).exists(), gone
    src = (ROOT / "launcher.py").read_text(encoding="utf-8")
    assert "external_app" in src and "show_tool" not in src
