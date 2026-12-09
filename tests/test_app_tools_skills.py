# -*- coding: utf-8 -*-
"""skill_tools + 用户 skill 根目录：校验错误、创建后可加载、内置同名优先、update 仅限用户 skill。
用户根目录经 HOUDINI_AGENT_USER_SKILLS 重定向到 tmp，不碰真实 LOCALAPPDATA。"""
import pytest

import houdini_agent.skills as sk
from houdini_agent.core.app_tools import skill_tools as st


class Ctx:
    def __init__(self):
        self.toasts = []

    def app_toast(self, t):
        self.toasts.append(t)


@pytest.fixture
def user_root(tmp_path, monkeypatch):
    root = tmp_path / "user_skills"
    monkeypatch.setenv("HOUDINI_AGENT_USER_SKILLS", str(root))
    monkeypatch.setattr(sk, "_get_user_skill_dir", lambda: None)
    sk.reload_skills()
    yield root
    monkeypatch.delenv("HOUDINI_AGENT_USER_SKILLS")
    sk.reload_skills()


def test_user_root_default_uses_localappdata(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUDINI_AGENT_USER_SKILLS", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert sk.get_user_skill_root() == tmp_path / "HoudiniAgent" / "skills"


@pytest.mark.parametrize("kw,needle", [
    ({"name": "Bad_Name", "description": "d", "body": "b"}, "name"),
    ({"name": "-x", "description": "d", "body": "b"}, "name"),
    ({"name": "ok-name", "description": "", "body": "b"}, "description"),
    ({"name": "ok-name", "description": "d" * 1025, "body": "b"}, "1024"),
    ({"name": "ok-name", "description": "d", "body": "  "}, "body"),
    ({"name": "ok-name", "description": "d", "body": "b", "references": {"../x.md": "y"}}, "文件名"),
    ({"name": "ok-name", "description": "d", "body": "b", "references": {"a.exe": "y"}}, "扩展名"),
])
def test_create_validation_errors(user_root, kw, needle):
    r = st.handle(Ctx(), "create_skill", kw)
    assert not r["success"] and needle in r["error"], r
    assert not (user_root / "ok-name").exists()


def test_create_skill_loads_and_runs(user_root):
    ctx = Ctx()
    desc = 'RBD 破碎快速搭建: "Voronoi" + 约束。Use when the user wants a fracture setup.'
    r = st.handle(ctx, "create_skill", {
        "name": "rbd-fracture-quick", "description": desc,
        "body": "# 步骤\n1. voronoifracture\n2. rbdconstraintproperties",
        "references": {"PARMS.md": "glue strength = 500"}})
    assert r["success"], r
    assert "run_skill" in r["result"] and "下一个会话" in r["result"]
    assert (user_root / "rbd-fracture-quick" / "SKILL.md").is_file()
    rec = sk._registry["rbd-fracture-quick"]
    assert rec["source"] == "user" and rec["frontmatter"]["description"] == desc
    out = sk.run_skill("rbd-fracture-quick", {})
    assert out["success"] and "voronoifracture" in out["result"]
    assert "references/PARMS.md" in out["result"]
    assert "glue" in sk.run_skill("rbd-fracture-quick", {"resource": "references/PARMS.md"})["result"]
    # 再次创建同名 → 拒绝
    r2 = st.handle(ctx, "create_skill", {"name": "rbd-fracture-quick", "description": "d", "body": "b"})
    assert not r2["success"] and "update_skill" in r2["error"]
    # 新 skill 被标准测试的解析/校验器接受
    parsed, err = sk._parse_skill_md(user_root / "rbd-fracture-quick" / "SKILL.md")
    assert parsed and not sk._validate_skill_md("rbd-fracture-quick", parsed["frontmatter"])


def test_builtin_wins_over_user_same_name(user_root):
    d = user_root / "hda-authoring"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\nname: hda-authoring\ndescription: fake user copy\n---\nUSER BODY\n",
                                encoding="utf-8")
    sk.reload_skills()
    rec = sk._registry["hda-authoring"]
    assert rec["source"] == "plugin:houdini"
    assert "USER BODY" not in rec["body"]
    r = st.handle(Ctx(), "create_skill", {"name": "hda-authoring", "description": "d", "body": "b"})
    assert not r["success"] and "插件 houdini" in r["error"]


def test_update_only_user_skills(user_root):
    st.handle(Ctx(), "create_skill", {"name": "my-flow", "description": "first", "body": "old body"})
    r = st.handle(Ctx(), "update_skill", {"name": "my-flow", "body": "new body"})
    assert r["success"], r
    rec = sk._registry["my-flow"]
    assert rec["body"] == "new body" and rec["frontmatter"]["description"] == "first"
    r = st.handle(Ctx(), "update_skill", {"name": "my-flow", "description": "second",
                                          "references": {"NOTE.md": "n"}})
    assert r["success"]
    assert sk._registry["my-flow"]["frontmatter"]["description"] == "second"
    assert (user_root / "my-flow" / "references" / "NOTE.md").is_file()
    bad = st.handle(Ctx(), "update_skill", {"name": "hda-authoring", "body": "x"})
    assert not bad["success"]
    missing = st.handle(Ctx(), "update_skill", {"name": "no-such", "body": "x"})
    assert not missing["success"]


def test_flags():
    assert st.CONFIRM == {"create_skill", "update_skill"}
    assert st.handle(Ctx(), "run_skill", {}) is None
