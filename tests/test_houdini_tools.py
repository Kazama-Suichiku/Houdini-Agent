# -*- coding: utf-8 -*-
"""HoudiniMCP 工具：参数名提示与真实参数一致、类别过滤、节点名清洗。
真实 Houdini 上的检查在 hython_houdini_tools.py：设 HOUDINI_AGENT_HYTHON=<hython.exe> 才跑（占用一个授权）。"""
import ast
import inspect
import os
import re
import subprocess
from pathlib import Path

import pytest

from houdini_agent.utils.ai_client import HOUDINI_TOOLS
from houdini_agent.utils.mcp.client import HoudiniMCP
from houdini_agent.utils.mcp.naming import asset_name, node_name

ROOT = Path(__file__).resolve().parents[1]


def test_usage_hints_use_real_parameters():
    schemas = {t["function"]["name"]: set(t["function"]["parameters"].get("properties") or {}) for t in HOUDINI_TOOLS}
    for tool, hint in HoudiniMCP._TOOL_USAGE.items():
        read = set(re.findall(r"""args(?:\.get\(|\[)["'](\w+)""",
                              inspect.getsource(getattr(HoudiniMCP, HoudiniMCP._TOOL_DISPATCH[tool]))))
        for call in hint.split(" 或 "):
            used = {k.arg for k in ast.parse(call, mode="eval").body.keywords}
            assert used <= read & (schemas[tool] | read), (tool, used - read)


def test_every_schema_parameter_is_read_by_its_handler():
    handled_by_app = {("execute_shell", "run_in_background"), ("execute_shell", "description")}   # bg_jobs
    for t in HOUDINI_TOOLS:
        name = t["function"]["name"]
        method = HoudiniMCP._TOOL_DISPATCH.get(name)
        if method is None:
            continue
        src = inspect.getsource(getattr(HoudiniMCP, method))
        for p in t["function"]["parameters"].get("properties") or {}:
            assert '"%s"' % p in src or (name, p) in handled_by_app, (name, p)


def test_search_category(monkeypatch):
    from houdini_agent.utils.mcp.tools import network_inspect
    monkeypatch.setattr(network_inspect, "hou", object())
    mcp = HoudiniMCP()
    index = {"sop": [("switch", "Switch", "sop/switch")], "cop2": [("switch", "Switch", "cop2/switch")],
             "object": [("geo", "Geometry", "object/geo")], "dop": []}
    monkeypatch.setattr(mcp, "_get_node_types_index", lambda: index)
    find = lambda **kw: mcp._tool_search_node_types(kw)
    assert find(keyword="switch", category="sop")["result"] == "- `sop/switch` — Switch"
    assert "cop2/switch" in find(keyword="switch", category="cop")["result"]
    assert "object/geo" in find(keyword="geo", category="obj")["result"]
    assert not find(keyword="switch", category="dop")["success"]
    assert len(find(keyword="switch", category="all")["result"].splitlines()) == 2


def test_node_name():
    assert node_name("rock_01") == "rock_01" and node_name("a-b c") == "a_b_c" and node_name("3d_robot") == "3d_robot"
    names = [node_name(x) for x in ("椅子", "桌子", "9", "--", "café")]
    assert len(set(names)) == 5 and names == [node_name(x) for x in ("椅子", "桌子", "9", "--", "café")]
    assert all(re.fullmatch(r"[A-Za-z0-9_]*[A-Za-z_][A-Za-z0-9_]*", n) for n in names)
    assert node_name("", "fb") == "fb"


def test_asset_name():
    assert asset_name("椅子", "-.") == "椅子" and asset_name("Cube.001", "-.") == "Cube.001"
    assert asset_name("Cube.001", "-") != asset_name("Cube_001", "-") == "Cube_001"
    assert asset_name("a/b") != asset_name("a:b") and "/" not in asset_name("a/b")


@pytest.mark.skipif(not os.environ.get("HOUDINI_AGENT_HYTHON"), reason="没设 HOUDINI_AGENT_HYTHON")
def test_in_real_houdini(tmp_path):
    r = subprocess.run([os.environ["HOUDINI_AGENT_HYTHON"], str(ROOT / "tests" / "hython_houdini_tools.py"), str(ROOT), str(tmp_path)],
                       cwd=str(tmp_path), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
                       env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1"))
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-4000:]
