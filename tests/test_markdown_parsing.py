# -*- coding: utf-8 -*-
"""Tests for markdown answer parsing (ControllerMarkdownMixin._parse_answer).

Deterministic contract (mirrored in the system prompt): a fenced block is a
CODE CARD only when its first line is a language tag (```vex / ```python ...).
Bare ``` fences are narration and render as prose — no content sniffing.
"""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

NARR = "Grid 已建（200x200）。接下来用一个 Points wrangle 写 FBM 噪波 + 河道凹陷，并输出遮罩属性。"
CODE = "float meander = 25 * sin(@P.z * 0.025);\n@height -= fit(abs(@P.x - meander), 0, 12, 6, 0);"
CJK_CODE = "# 河道深度从 6 渐变到 0\nfloat w = fit(abs(@P.x - meander), 0, 12, 6, 0);\n@height -= w;"


@pytest.fixture(scope="module")
def mm():
    from houdini_agent.ui.mixins.markdown_mixin import ControllerMarkdownMixin
    return ControllerMarkdownMixin


def test_bare_fenced_narration_is_prose(mm):
    segs = mm._parse_answer("```" + NARR + "```")
    assert segs[0]["kind"] == "prose"
    assert "Grid" in segs[0]["md"] and "html" not in segs[0]


def test_bare_fenced_code_is_prose_too(mm):
    # Contract: without a language tag, even real code renders as prose.
    # Models must tag runnable code (```vex / ```python); the system prompt
    # enforces this, so bare fences are narration by definition.
    segs = mm._parse_answer("```" + CODE + "```")
    assert segs[0]["kind"] == "prose"


def test_tagged_code_is_code(mm):
    segs = mm._parse_answer("```vex\n" + CJK_CODE + "```")
    assert segs[0]["kind"] == "code"
    assert segs[0]["lang"] == "vex"
    assert "meander" in segs[0]["code"]


def test_tagged_narration_is_code_contractually(mm):
    # A bogus tag on narration still yields a code card: the tag is the
    # contract. (System prompt forbids tagging narration.)
    segs = mm._parse_answer("```vex\n" + NARR + "```")
    assert segs[0]["kind"] == "code"


def test_language_tag_token_rules(mm):
    segs = mm._parse_answer("```python\nx = 1\n```")
    assert segs[0]["lang"] == "python"
    # CJK first line is narration, not a lang tag -> whole fence is prose.
    segs = mm._parse_answer("```网格设置\nint a = 1;\n```")
    assert segs[0]["kind"] == "prose"
    # Weird pseudo-tag tokens still count as a tag.
    for tag in ("py3", "c++", "text", "json5"):
        segs = mm._parse_answer("```%s\nx\n```" % tag)
        assert segs[0]["kind"] == "code", tag


def test_mixed_stream_segmentation(mm):
    text = "开始搭建。\n```python\nprint(1)\n```\n地形完成。\n```\nfloat a = 1.0;\n```"
    kinds = [s["kind"] for s in mm._parse_answer(text)]
    assert kinds == ["prose", "code", "prose", "prose"]  # last fence is bare -> prose


def test_ascii_dense_narration_is_prose(mm):
    # Real-world ReAct narration: half-width punctuation + dense pseudo-code
    # tokens (merge_all[0]=hf_masks) — no tag, so prose.
    text = (
        "问题! merge_all 现在只有 5 个输入, water_trim 不见了! 重连 merge_all[0]=hf_masks 时, 之前 w\n\n"
        "原来 merge_all: [0]terrain_masks(删了->空), [1]water_trim, [2]cp_trees, [3]cp_bushes,\n\n"
        "可能删除 terrain_masks 时 merge 的输入发生了压缩 (inputs 重排), water_trim 移到了 [0], 然后\n\n"
        "修复: 把 water_trim 重新连到 merge_all 一个空输入 (input 5 或 6)。"
    )
    segs = mm._parse_answer("```" + text + "```")
    assert segs[0]["kind"] == "prose"


def test_stored_misclassified_blocks_upgraded(tmp_path):
    from houdini_agent.ui.controller import Controller

    # Skip Qt-heavy init: the upgrade path only needs the mixin methods.
    obj = Controller.__new__(Controller)
    blocks = [{"kind": "code", "lang": "", "code": NARR},
              {"kind": "code", "lang": "vex", "code": CJK_CODE}]
    Controller._upgrade_stored_blocks(obj, blocks)
    assert blocks[0]["kind"] == "prose"          # bare fence repaired to prose
    assert "Grid" in blocks[0]["md"] and "html" not in blocks[0]
    assert blocks[1]["kind"] == "code"           # tagged code untouched
