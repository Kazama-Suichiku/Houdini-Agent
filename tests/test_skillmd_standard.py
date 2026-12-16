# -*- coding: utf-8 -*-
"""Agent Skills 开放标准（SKILL.md 文件夹）支持测试。

规范: https://agentskills.io/specification
- 文件夹 + SKILL.md（YAML frontmatter: name/description 必填）+ scripts/ + references/
- name ≤64 小写字母/数字/连字符，须与目录名一致
- description ≤1024
- 渐进披露: 元数据先行，正文/资源按需
"""
import textwrap

from houdini_agent.skills import (
    _parse_skill_md,
    _validate_skill_md,
    _registry,
    _load_all,
    run_skill,
    list_skills,
    _skillmd_resources,
)


def _write_skill(tmp_path, name, body="Do the thing.\n", fm_extra="", dirname=None):
    d = tmp_path / (dirname or name)
    d.mkdir(parents=True, exist_ok=True)
    fm = textwrap.dedent(f"""\
        ---
        name: {name}
        description: Test skill for {name}. Use when testing.
        """) + fm_extra + textwrap.dedent("""\
        ---
        """)
    (d / "SKILL.md").write_text(fm + "\n" + body, encoding="utf-8")
    return d


def test_builtin_skillmd_loaded():
    _load_all()
    for name in ("hda-authoring", "terrain-heightfield", "vex-language",
                 "shading-materials", "dop-simulation", "game-engine-export",
                 "houdini-python-common", "labs-nodes", "agent-runtime"):
        assert name in _registry, name
        rec = _registry[name]
        assert isinstance(rec, dict) and "frontmatter" in rec
        assert rec["frontmatter"]["name"] == name
        assert rec["frontmatter"].get("description")


def test_builtin_terrain_skillmd_loaded():
    _load_all()
    assert "terrain-heightfield" in _registry
    rec = _registry["terrain-heightfield"]
    assert rec["frontmatter"]["name"] == "terrain-heightfield"
    res = _skillmd_resources(rec)
    assert "references/NODES.md" in res
    r = run_skill("terrain-heightfield", {})
    assert r.get("success")
    assert "convertheightfield" in r["result"]      # 管线终点
    assert "OpenCL" in r["result"]                    # 性能段
    assert "`mask`" in r["result"]                    # 层语义
    r2 = run_skill("terrain-heightfield", {"resource": "references/NODES.md"})
    assert r2.get("success") and "heightfield_erode::3.0" in r2["result"]   # erode 参数组细节（H21 的 3.0 参数名）


def test_builtin_vex_skillmd_loaded():
    _load_all()
    r = run_skill("vex-language", {})
    assert r.get("success")
    # 类型前缀表 + 三份几何副本语义 + 官方错误表，全是事实性参考
    for token in ("f@name", "v@opinput1_P", "@group_", "@elemnum",
                  "setpointattrib", "output geometry"):
        assert token in r["result"], token
    r2 = run_skill("vex-language", {"resource": "references/FUNCTIONS.md"})
    assert r2.get("success") and "xyzdist" in r2["result"]


def test_builtin_shading_skillmd_loaded():
    _load_all()
    r = run_skill("shading-materials", {})
    assert r.get("success")
    # color-space 规则 + principledshader 参数语义 + 赋材质路径
    for token in ("Raw", "roughness", "UV Tangent Space", "shop_materialpath",
                  "Alpha Cutoff", "Displacement Bound"):
        assert token in r["result"], token
    r2 = run_skill("shading-materials", {"resource": "references/PARM_NAMES.md"})
    assert r2.get("success") and "baseBumpAndNormal_enable" in r2["result"]


def test_parse_skill_md_minimal(tmp_path):
    p = tmp_path / "SKILL.md"
    p.write_text("---\nname: x\ndescription: does x\n---\nBody here\n", encoding="utf-8")
    rec, err = _parse_skill_md(p)
    assert rec is not None, err
    assert rec["frontmatter"]["name"] == "x"
    assert rec["body"] == "Body here"


def test_parse_skill_md_no_frontmatter(tmp_path):
    p = tmp_path / "SKILL.md"
    p.write_text("just markdown, no yaml\n", encoding="utf-8")
    rec, err = _parse_skill_md(p)
    assert rec is None
    assert "frontmatter" in err


def test_validate_name_must_match_dir():
    fm = {"name": "other-name", "description": "d"}
    errs = _validate_skill_md("my-skill", fm)
    assert any("目录名" in e or "一致" in e for e in errs)


def test_validate_name_rules():
    base = {"description": "d"}
    for bad in ("PDF-Processing", "-pdf", "pdf--x", "a" * 65, "has_underscore"):
        fm = dict(base, name=bad)
        assert _validate_skill_md(bad, fm), bad
    assert _validate_skill_md("ok-name", dict(base, name="ok-name")) == []


def test_validate_description_limit():
    fm = {"name": "x", "description": "d" * 1025}
    errs = _validate_skill_md("x", fm)
    assert any("1024" in e for e in errs)


def test_validate_nonstandard_field_warns():
    fm = {"name": "x", "description": "d", "version": "9"}
    errs = _validate_skill_md("x", fm)
    assert any("version" in e for e in errs)


def test_run_skill_md_body_and_resource(tmp_path):
    d = _write_skill(tmp_path, "md-skill-rt", body="Step one: do X")
    (d / "references").mkdir()
    (d / "references" / "DETAILS.md").write_text("# details\napi table", encoding="utf-8")
    from houdini_agent.skills import _parse_skill_md
    rec, err = _parse_skill_md(d / "SKILL.md")
    assert rec is not None, err
    rec["dir"] = d

    from houdini_agent.skills import _run_skillmd
    r = _run_skillmd("md-skill-rt", rec, "")
    assert r["success"] and "Step one" in r["result"]
    assert "references/DETAILS.md" in r["result"]   # 资源清单提示

    r2 = _run_skillmd("md-skill-rt", rec, "references/DETAILS.md")
    assert r2["success"] and "api table" in r2["result"]

    r3 = _run_skillmd("md-skill-rt", rec, "../outside.txt")
    assert not r3["success"]   # 路径穿越拦截


def test_run_skill_dispatches_skillmd(tmp_path):
    # 通过统一入口 run_skill 走 SKILL.md 分支（无 run() 的记录）
    from houdini_agent.skills import _registry
    _load_all()
    name = "hda-authoring"
    rec = _registry[name]
    r = run_skill(name, {})
    assert r.get("success") and "createDigitalAsset" in r["result"]
    # resource 参数直达参考文件（ParmTemplate 构造细节）
    r2 = run_skill(name, {"resource": "references/HDA_API.md"})
    assert r2.get("success") and "FloatParmTemplate" in r2["result"]
    assert rec["frontmatter"]["name"] == name


def test_list_skills_has_formats():
    _load_all()
    # 旧 .py skill 体系已剔除——list_skills 只返回 SKILL.md skill
    skills = {x["name"]: x for x in list_skills()}
    assert "hda-authoring" in skills
    assert "resources" in skills["hda-authoring"]
    py_leftovers = [n for n in skills
                    if n in ("analyze_cook_performance", "analyze_normals",
                             "get_bounding_info", "hda_authoring_guide",
                             "analyze_terrain_pipeline")]
    assert not py_leftovers, py_leftovers


def test_skill_tools_run_app_side_without_houdini(monkeypatch):
    """只开 UE、没连 Houdini：list_skills / run_skill 不走 bridge，照常可用。"""
    from houdini_agent.core import apps
    from houdini_agent.ui.mixins.file_tools_mixin import ControllerFileToolsMixin
    ctl = ControllerFileToolsMixin()
    full = ctl._dispatch_skill_tool("list_skills", {})
    assert full["success"] and "labs-nodes" in full["result"] and "agent-runtime" in full["result"]
    from houdini_agent.skills import reload_skills
    apps.set_enabled("houdini", False)            # Houdini 插件停用：它的 skill 不再加载
    try:
        reload_skills()
        lean = ctl._dispatch_skill_tool("list_skills", {})["result"]
    finally:
        apps.set_enabled("houdini", True)
        reload_skills()
    assert "labs-nodes" not in lean and "agent-runtime" in lean
    assert ctl._dispatch_skill_tool("run_skill", {"skill_name": "agent-runtime"})["success"]
    miss = ctl._dispatch_skill_tool("run_skill", {"skill_name": "nope"})
    assert not miss["success"] and "list_skills" in miss["error"]


def _read_all_pages(name, resource=""):
    """照着「继续读」给的 offset 一页页读完，返回拼起来的正文。"""
    import re
    parts, offset = [], 0
    while True:
        r = run_skill(name, {"resource": resource, "offset": offset})
        assert r["success"], r
        text = r["result"]
        assert len(text) < 20000                 # AIClient._compress_tool_result 的上限，超过会被抽掉中段
        m = re.search(r'\n\n\[已显示第 \d+-\d+ 字符.*继续读：run_skill\("%s", .*offset=(\d+)\)\]$' % re.escape(name), text)
        parts.append(text[:m.start()] if m else text)
        if not m:
            return "".join(parts)
        assert int(m.group(1)) > offset
        offset = int(m.group(1))


def test_long_skill_is_paged_and_nothing_is_lost(tmp_path):
    body = "".join("第 %05d 行 说明\n" % i for i in range(5000))
    d = _write_skill(tmp_path, "md-skill-long", body=body)
    (d / "references").mkdir()
    (d / "references" / "BIG.md").write_text("x" * 45000, encoding="utf-8")     # 没有换行也能翻页
    rec, err = _parse_skill_md(d / "SKILL.md")
    assert rec is not None, err
    rec["dir"] = d
    _load_all()
    _registry["md-skill-long"] = rec
    try:
        first = run_skill("md-skill-long", {})["result"]
        assert first.startswith("## 可用资源") and "- references/BIG.md" in first    # 清单在最前，不会被分页截掉
        assert _read_all_pages("md-skill-long").endswith(rec["body"])
        assert _read_all_pages("md-skill-long", "references/BIG.md") == "x" * 45000
        assert "超出范围" in run_skill("md-skill-long", {"offset": 10 ** 7})["error"]
        assert "整数" in run_skill("md-skill-long", {"offset": "abc"})["error"]
    finally:
        _registry.pop("md-skill-long")


def test_every_builtin_skill_can_be_read_to_the_end():
    _load_all()
    for name, rec in list(_registry.items()):
        assert _read_all_pages(name).endswith(rec["body"]), name


def test_run_skill_tool_passes_offset_through():
    from houdini_agent.ui.mixins import file_tools_mixin as ftm
    from houdini_agent.utils.ai_client import HOUDINI_TOOLS
    schema = next(t["function"] for t in HOUDINI_TOOLS if t["function"]["name"] == "run_skill")
    assert schema["parameters"]["properties"]["offset"]["type"] == "integer"
    cls = next(c for c in vars(ftm).values() if isinstance(c, type) and hasattr(c, "_dispatch_skill_tool"))
    page2 = cls._dispatch_skill_tool(None, "run_skill", {"skill_name": "ue-niagara", "offset": 19000})
    assert page2["success"] and page2["result"] == run_skill("ue-niagara", {"offset": 19000})["result"]
    assert page2["result"] != run_skill("ue-niagara", {})["result"]
