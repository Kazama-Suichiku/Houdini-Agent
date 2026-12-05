# -*- coding: utf-8 -*-
"""UE 插件的 skill（plugins/unreal/skills/ue-*）里用到的 unreal.X / unreal.X.member 必须在 UE 5.7 名称表里存在且未弃用；
UE skill 不进系统提示，由 ue_* 工具与 API 分类指过去。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_ue_skills as cu  # noqa: E402


def test_ue_skill_api_names_exist_and_not_deprecated():
    res = cu.check_static()
    assert res == {}, "\n".join("%s: %s" % (k, "; ".join(v)) for k, v in res.items())


def test_checker_catches_wrong_and_deprecated_names(tmp_path, monkeypatch):
    d = tmp_path / "ue-fake"
    d.mkdir()
    (d / "SKILL.md").write_text("```python\nunreal.EditorStaticMeshLibrary.set_lods(m, o)\n"
                                "unreal.EditorActorSubsystem.spawn_actor_from_klass\nunreal.NoSuchClass\n"
                                "unreal.StaticMeshEditorSubsystem.set_lods\nunreal.EditorActorSubsystem.get_editor_property\n```\n",
                                encoding="utf-8")
    monkeypatch.setattr(cu, "SKILLS", tmp_path)
    errs = cu.check_static()["ue-fake/SKILL.md"]
    assert errs == sorted(["unreal.EditorStaticMeshLibrary.set_lods 已弃用",
                           "unreal.EditorActorSubsystem.spawn_actor_from_klass 不存在", "unreal.NoSuchClass 不存在"])


def test_ue_skills_routed_by_plugin_section_and_mapped():
    from houdini_agent.core.system_prompt import _other_skills_text
    from houdini_agent.plugins.unreal import api_index
    assert "`ue-" not in _other_skills_text()                   # 只由插件的 prompt.md 路由，不进通用索引
    skills = {p.name for p in (ROOT / "houdini_agent" / "plugins" / "unreal" / "skills").glob("ue-*")}
    assert set(api_index.SKILLS.values()) <= skills


def test_ue_wait_directive_parsed(tmp_path):
    md = tmp_path / "SKILL.md"
    md.write_text("```python\nx = 1\n```\n<!-- ue-check:\nprint(x)\n-->\n<!-- ue-wait: 2.5 -->\n\n```python\ny = 2\n```\n", encoding="utf-8")
    assert [w for *_, w in cu.blocks_with_wait(md)] == [2.5, 0.0]
    assert cu.blocks(md)[0] == ("x = 1\n", "print(x)")
