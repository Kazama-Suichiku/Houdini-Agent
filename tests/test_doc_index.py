# -*- coding: utf-8 -*-
"""本地文档索引：HOM 函数 / 带返回类型的方法都收录、描述不带 #cppname、标题在元数据之后也能解析、
按相关度排序、默认不出 APEX、同一节点多版本不重复。用程序自带的 Doc/ 构建（与 Houdini 无关）。"""

from pathlib import Path

import pytest

from houdini_agent.utils.doc_rag import HoudiniDocIndex

DOC = Path(__file__).resolve().parents[1] / "Doc"


@pytest.fixture(scope="module")
def idx():
    if not (DOC / "hom.zip").exists():
        pytest.skip("缺少 Doc/*.zip")
    return HoudiniDocIndex(str(DOC))


def test_parse_metadata_before_title():
    d = HoudiniDocIndex._parse_wiki('#type: node\n#context: sop\n#internal: x\n#tags: a, b\n\n= Nice Title =\n\n"""Desc."""\n')
    assert d["title"] == "Nice Title" and d["internal"] == "x" and d["tags"] == "a, b" and d["description"] == "Desc."


def test_hom_functions_and_return_types_are_indexed(idx):
    g = idx.lookup_hom("hou.undos.group")
    assert g is not None and "UndosGroup" in g.signature and not g.description.startswith("#")
    assert idx.lookup_hom("hou.GeometryViewport.useDefaultCamera") is not None
    methods = [v for v in idx.hom_index.values() if v.doc_type == "method"]
    assert len(methods) > 5000
    assert not any(v.description.startswith("#cppname") for v in idx.hom_index.values())


def test_natural_language_ranking(idx):
    names = [r["name"] for r in idx.search("scatter points on surface", 3)]
    assert "scatter" in names
    names = [r["name"] for r in idx.search("copy to points instance", 3)]
    assert "copytopoints" in names
    names = [r["name"] for r in idx.search("viewport use default camera", 5)]
    assert "hou.GeometryViewport.useDefaultCamera" in names


def test_apex_hidden_unless_asked(idx):
    assert not any("apex/" in r["snippet"] for r in idx.search("hou.Node", 5))
    assert not any("apex/" in r["snippet"] for r in idx.search("setpointattrib", 5))
    assert any("apex/" in r["snippet"] for r in idx.search("apex Abs", 5))


def test_no_duplicate_versions(idx):
    rs = idx.search("copy to points", 5)
    keys = [(r["type"], r["name"], r["snippet"].split("(")[1].split(")")[0] if "(" in r["snippet"] else "") for r in rs]
    assert len(keys) == len(set(keys))


def test_exact_names(idx):
    assert idx.search("attribwrangle", 1)[0]["name"] == "attribwrangle"
    assert idx.search("setpointattrib", 1)[0]["name"] == "setpointattrib"
    assert idx.search("hou.undos.group", 1)[0]["name"] == "hou.undos.group"
