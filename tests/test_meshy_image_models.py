# -*- coding: utf-8 -*-
"""Meshy 生图模型与官方文档一致（docs.meshy.ai Text to Image / Image to Image 的 ai_model），
Meshy 与 Codex 同名系列按写法分流，画幅限制与多视图参数符合 API。"""

import pytest

from houdini_agent.meshy import network_ops as no
from houdini_agent.meshy.client import MeshyClient

OFFICIAL = {"nano-banana", "nano-banana-2", "nano-banana-2-lite", "nano-banana-2-1", "nano-banana-pro",
            "gpt-image-2", "gpt-image-2-5-flare", "gpt-image-2-5-sunburst", "gpt-image-2-6-flare",
            "gpt-image-2-6-sunburst"}


def test_model_list_matches_official_docs():
    assert set(no.MESHY_IMAGE_MODELS) == OFFICIAL
    assert no.DEFAULT_IMAGE_MODEL == "gpt-image-2-6-flare" and no.DEFAULT_IMAGE_MODEL in no.MESHY_IMAGE_MODELS


def test_meshy_and_codex_names_route_apart():
    assert no.parse_image_model("gpt-image-2-6-flare") == ("meshy", "gpt-image-2-6-flare")
    assert no.parse_image_model("gpt-image-2.6-flare") == ("codex", "gpt-image-2.6-flare")
    assert no.parse_image_model("codex:gpt-image-2") == ("codex", "gpt-image-2")
    assert no.parse_image_model("") == ("meshy", "gpt-image-2-6-flare")


def test_gpt_only_aspects():
    assert no.check_aspect("nano-banana-2-1", "2:3")
    assert no.check_aspect("gpt-image-2-5-flare", "3:2") == ""
    assert no.check_aspect("nano-banana", "16:9") == ""
    with pytest.raises(no.MeshyError):
        no.generate_concepts(["a rock"], ai_model="nano-banana-pro", aspect_ratio="3:2")


def test_multi_view_omits_aspect_ratio(monkeypatch):
    sent = []
    monkeypatch.setattr(MeshyClient, "_post", lambda self, ep, body: sent.append(body) or "id")
    c = MeshyClient.__new__(MeshyClient)
    c.create_text_to_image("x", ai_model="nano-banana-2", aspect_ratio="16:9", generate_multi_view=True)
    c.create_text_to_image("x", ai_model="nano-banana-2", aspect_ratio="16:9")
    assert "aspect_ratio" not in sent[0] and sent[1]["aspect_ratio"] == "16:9"
