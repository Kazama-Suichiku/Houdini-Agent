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


def test_shelf_snippet_uses_launcher():
    src = (ROOT / "houdini_agent" / "shelf_tool.py").read_text(encoding="utf-8")
    assert "import launcher" in src and "import main" not in src
    assert not (ROOT / "houdini_agent" / "QUICK_SHELF_CODE.py").exists()
    assert (ROOT / "launcher.py").exists()
