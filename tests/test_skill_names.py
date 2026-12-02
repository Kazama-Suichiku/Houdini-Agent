# -*- coding: utf-8 -*-
"""Skill 里写到的节点类型、参数名、HOM API、VEX 函数必须在 Houdini 21 里真实存在。

名字清单来自 tools/houdini_names.json（hython 导出，含 Labs），VEX / HOM 来自 Doc/*.zip。
新增合法的非节点词（属性名、图层名等）请加到 tools/check_skill_names.py 的 ALLOW，并注明类别。
"""

import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))


@pytest.fixture(scope="module")
def report():
    if not (TOOLS / "houdini_names.json").exists():
        pytest.skip("缺少 tools/houdini_names.json（用 hython tools/dump_houdini_names.py 生成）")
    import check_skill_names
    return check_skill_names.scan()


def test_no_invented_names(report):
    errors = {k: v[0] for k, v in report.items() if v[0]}
    assert not errors, "Skill 里写了不存在的名字：%s" % errors


def test_no_unknown_identifiers(report):
    suspects = {k: v[1] for k, v in report.items() if v[1]}
    assert not suspects, ("Skill 里有查不到的标识符（写错的节点 / 参数名？合法的话加进 ALLOW）：%s" % suspects)
