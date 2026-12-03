# -*- coding: utf-8 -*-
"""面板直达链接：回复里点一下打开对应面板。"""
from houdini_agent.core import scene_panels as sp


def test_panel_link_markdown_and_in_summary():
    p = {"id": "forest fx", "title": "森林", "scope": ["/obj/forest"], "groups": []}
    assert sp.panel_link(p) == "[打开《森林》面板](hagent://panel/forest%20fx)"
    text = sp.summary_text({"panels": [p]}, {})
    assert "hagent://panel/forest%20fx" in text and "链接" in text
