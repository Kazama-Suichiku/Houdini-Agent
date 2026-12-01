# -*- coding: utf-8 -*-
"""文件式记忆（memory_files）+ 说明文件（instructions）+ 记忆工具 回归。"""

import json

import pytest

from houdini_agent.core import memory_files as mf
from houdini_agent.core import instructions
from houdini_agent.core.app_tools import memory_tools


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("HAGENT_HOME", str(tmp_path / "home"))
    # 规则编辑器的规则不参与（避免读到真实用户配置）
    import houdini_agent.utils.rules_manager as rm
    monkeypatch.setattr(rm, "get_rules_for_prompt", lambda: "")
    yield


class Ctx:
    def __init__(self, hip="", enabled=True):
        self._hip = hip
        self._memory_enabled = enabled
        self.toasts = []

    def app_active_hip(self):
        return self._hip

    def app_toast(self, t):
        self.toasts.append(t)


def _proj(tmp_path):
    root = tmp_path / "show"
    (root / ".git").mkdir(parents=True)
    (root / "shots" / "sh010").mkdir(parents=True)
    hip = root / "shots" / "sh010" / "sh010_fx.hip"
    hip.write_text("x")
    return root, str(hip)


# ---------------- memory_files ----------------

def test_save_creates_file_and_index_and_updates_in_place():
    r = mf.save("Prefers HF Terrain", "地形用 HeightField 全流程", "feedback",
                "地形一律 HF。\n**Why:** 性能。\n**How to apply:** 不用 mesh 建地形。")
    assert r["success"] and r["name"] == "prefers-hf-terrain" and r["scope"] == "global"
    d = mf.global_dir()
    text = (d / "prefers-hf-terrain.md").read_text(encoding="utf-8")
    meta, body = mf.parse(text)
    assert meta["name"] == "prefers-hf-terrain" and meta["type"] == "feedback" and meta["modified"]
    assert "**Why:**" in body
    idx = (d / "MEMORY.md").read_text(encoding="utf-8")
    assert idx.count("(prefers-hf-terrain.md)") == 1
    r = mf.save("prefers-hf-terrain", "更新后的摘要", "feedback", "新正文")
    assert r["updated"]
    idx = (d / "MEMORY.md").read_text(encoding="utf-8")
    assert idx.count("(prefers-hf-terrain.md)") == 1 and "更新后的摘要" in idx


def test_validation():
    assert not mf.save("", "d", "user", "b")["success"]
    assert not mf.save("x", "d", "nope", "b")["success"]
    assert not mf.save("x", "", "user", "b")["success"]
    assert not mf.save("x", "d", "user", "  ")["success"]


def test_project_scope_from_hip(tmp_path):
    root, hip = _proj(tmp_path)
    assert mf.project_root(hip) == root.resolve()
    r = mf.save("shot-units", "本项目单位为厘米", "project", "单位 cm", hip=hip)
    assert r["success"] and r["scope"] == "project"
    assert mf.Path(r["path"]).parent == mf.project_dir(hip)
    # 没有 hip 时 project 类型无法落盘
    assert not mf.save("x-proj", "d", "project", "b", hip="")["success"]
    names = {(m.scope, m.name) for m in mf.list_memories(hip)}
    assert ("project", "shot-units") in names
    # 另一个项目看不到
    other = tmp_path / "other" / "a.hip"
    other.parent.mkdir(parents=True)
    other.write_text("x")
    assert all(m.name != "shot-units" for m in mf.list_memories(str(other)))


def test_delete_and_index_sync():
    mf.save("a-one", "first", "user", "1")
    mf.save("b-two", "second", "user", "2")
    assert mf.delete("a-one")["success"]
    idx = (mf.global_dir() / "MEMORY.md").read_text(encoding="utf-8")
    assert "a-one.md" not in idx and "b-two.md" in idx
    assert not mf.delete("a-one")["success"]
    assert mf.delete_path(str(mf.global_dir() / "b-two.md"))
    assert not mf.delete_path(str(mf.global_dir() / "MEMORY.md"))


def test_index_limit(monkeypatch):
    monkeypatch.setattr(mf, "INDEX_MAX_LINES", 3)
    for i in range(3):
        assert mf.save("m%d" % i, "d%d" % i, "user", "b")["success"]
    r = mf.save("m9", "d9", "user", "b")
    assert not r["success"] and "上限" in r["error"]
    assert not (mf.global_dir() / "m9.md").exists()


def test_read_index_truncates():
    d = mf.global_dir()
    d.mkdir(parents=True)
    (d / "MEMORY.md").write_text("\n".join("- line %d" % i for i in range(250)), encoding="utf-8")
    text, cut = mf.read_index(d)
    assert cut and len(text.splitlines()) == 200


def test_search_and_recall_chinese_and_english():
    mf.save("vex-style", "VEX 代码风格：中文注释", "feedback", "VEX 里写中文注释，变量蛇形命名")
    mf.save("render-karma", "渲染器用 Karma XPU", "user", "用户默认用 Karma XPU 渲染")
    hits = mf.search("帮我写一段 VEX 噪波")
    assert hits and hits[0][1].name == "vex-style"
    text, n = mf.recall("用 karma 渲染一下")
    assert n >= 1 and "render-karma" in text and "<recalled_memories>" in text and "核实" in text
    assert mf.recall("完全无关的话题 xyz")[1] == 0


def test_system_block_contains_guide_and_indexes(tmp_path):
    root, hip = _proj(tmp_path)
    mf.save("g1", "全局一条", "user", "b")
    mf.save("p1", "项目一条", "project", "b", hip=hip)
    blk = mf.system_block(hip)
    assert "长期记忆" in blk and "(g1.md)" in blk and "(p1.md)" in blk
    assert str(mf.global_dir()) in blk


def test_is_memory_path(tmp_path):
    assert mf.is_memory_path(str(mf.global_dir() / "x.md"))
    assert mf.is_memory_path(str(mf.base_dir() / "projects" / "k" / "memory" / "x.md"))
    assert not mf.is_memory_path(str(tmp_path / "elsewhere.md"))


# ---------------- instructions ----------------

def test_instructions_chain_imports_and_comments(tmp_path):
    root, hip = _proj(tmp_path)
    base = mf.base_dir()
    base.mkdir(parents=True)
    (base / "HOUDINI_AGENT.md").write_text("用户级：回复用中文\n<!-- 隐藏注释 -->", encoding="utf-8")
    (root / "HOUDINI_AGENT.md").write_text("项目级：单位厘米 @docs/naming.md\n```\n@notimport.md\n```", encoding="utf-8")
    (root / "docs").mkdir()
    (root / "docs" / "naming.md").write_text("节点命名用下划线", encoding="utf-8")
    shot = root / "shots" / "sh010"
    (shot / "HOUDINI_AGENT.local.md").write_text("本镜头：帧率 24", encoding="utf-8")
    (root / "AGENTS.md").write_text("不应被读取（有 HOUDINI_AGENT.md）", encoding="utf-8")
    text = instructions.build(hip)
    assert "回复用中文" in text and "隐藏注释" not in text
    assert "单位厘米" in text and "节点命名用下划线" in text and "帧率 24" in text
    assert "不应被读取" not in text
    # 越靠近 .hip 越靠后
    assert text.index("单位厘米") < text.index("帧率 24")
    files = [p.name for _s, p, _n in instructions.loaded_files(hip)]
    assert "naming.md" in files


def test_agents_md_fallback(tmp_path):
    root, hip = _proj(tmp_path)
    (root / "AGENTS.md").write_text("通用 agent 说明", encoding="utf-8")
    assert "通用 agent 说明" in instructions.build(hip)


def test_import_depth_limit():
    base = mf.base_dir()
    base.mkdir(parents=True)
    (base / "HOUDINI_AGENT.md").write_text("L0 @l1.md", encoding="utf-8")
    for i in range(1, 7):
        (base / ("l%d.md" % i)).write_text("L%d @l%d.md" % (i, i + 1), encoding="utf-8")
    text = instructions.build("")
    assert "L4" in text and "L5" not in text


def test_no_instructions_is_empty():
    assert instructions.build("") == ""


def test_ui_rules_are_injected(monkeypatch):
    import houdini_agent.utils.rules_manager as rm
    monkeypatch.setattr(rm, "get_rules_for_prompt", lambda: "<user_rules>节点用下划线命名</user_rules>")
    assert "节点用下划线命名" in instructions.build("")


# ---------------- tools ----------------

def test_tools_save_search_forget():
    ctx = Ctx()
    r = memory_tools.handle(ctx, "save_memory", {"name": "units", "description": "单位用厘米",
                                                 "type": "user", "content": "用户习惯厘米"})
    assert r["success"] and ctx.toasts
    r = memory_tools.handle(ctx, "search_memory", {"query": "厘米"})
    assert r["success"] and "units" in r["result"]
    r = memory_tools.handle(ctx, "forget_memory", {"name": "units"})
    assert r["success"]
    assert memory_tools.handle(ctx, "nope", {}) is None


def test_tools_refuse_secrets_and_respect_toggle():
    r = memory_tools.handle(Ctx(), "save_memory", {"name": "k", "description": "key",
                                                   "type": "reference", "content": "api_key=sk-abcdefghijklmnopqrstu"})
    assert not r["success"] and "密钥" in r["error"]
    r = memory_tools.handle(Ctx(enabled=False), "save_memory", {"name": "k", "description": "d",
                                                                "type": "user", "content": "c"})
    assert not r["success"] and "关闭" in r["error"]


def test_memory_tools_schema_registered():
    from houdini_agent.core import app_tools
    names = app_tools.names(app_tools.all_schemas())
    assert {"save_memory", "forget_memory", "search_memory"} <= set(names)
    assert "search_memory" in app_tools.readonly_names()
    from houdini_agent.utils.ai_client import HOUDINI_TOOLS
    assert "search_memory" not in json.dumps([t["function"]["name"] for t in HOUDINI_TOOLS])


def test_old_memory_stack_removed():
    import importlib
    for m in ("memory_store", "reflection", "growth_tracker", "reward_engine", "embedding"):
        with pytest.raises(ImportError):
            importlib.import_module("houdini_agent.utils." + m)
