# -*- coding: utf-8 -*-
"""UE skill（skills/ue-*）里用到的 unreal.X / unreal.X.member 必须在 UE 5.7 名称表里存在且未弃用；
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


def test_ue_skills_hidden_from_system_prompt_but_mapped():
    from houdini_agent.core.system_prompt import build_system_prompt
    from houdini_agent.unreal import api_index
    assert "`ue-" not in build_system_prompt()
    skills = {p.name for p in (ROOT / "houdini_agent" / "skills").glob("ue-*")}
    assert set(api_index.SKILLS.values()) <= skills | {"ue-editor-core", "ue-import", "ue-mesh", "ue-materials",
                                                       "ue-landscape", "ue-pcg", "ue-world"}
