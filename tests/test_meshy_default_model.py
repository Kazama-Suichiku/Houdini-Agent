# -*- coding: utf-8 -*-
"""图生 3D 默认用 Meshy T3：请求体、面数钳制、高模切换、四边面附带 fbx。"""
from houdini_agent.meshy import client as mclient, network_ops


class _Client(mclient.MeshyClient):
    def __init__(self):
        self.api_key = "k"
        self.timeout = 1
        self.posts = []

    def _post(self, kind, body):
        self.posts.append((kind, body))
        return "tid"


def test_default_body_is_t3_smart_topology():
    c = _Client()
    c.create_image_to_3d("data:image/png;base64,AA")
    kind, body = c.posts[0]
    assert kind == "image-to-3d"
    assert body["ai_model"] == "meshy-t3-preview"
    assert body["model_type"] == "smart-topology"      # v1 要求
    assert "should_remesh" not in body
    assert "topology" not in body and "target_polycount" not in body   # 用 Meshy 默认（四边面 7500）


def test_standard_model_body_keeps_remesh_defaults():
    c = _Client()
    c.create_image_to_3d("x", ai_model="latest")
    body = c.posts[0][1]
    assert "model_type" not in body
    assert body["should_remesh"] is True
    assert body["topology"] == "triangle" and body["target_polycount"] == 30000


def test_model_poly_ranges():
    mp = network_ops._model_poly
    assert mp("meshy-t3-preview", None, 30000) == 15000          # 四边面上限
    assert mp("meshy-t3-preview", "triangle", 30000) == 30000
    assert mp("meshy-t2", None, 20000) == 15000
    assert mp("latest", None, 500000) == 300000
    assert mp("meshy-t3-preview", None, None) is None


def _produce(monkeypatch, **kw):
    c = _Client()
    seen = {}

    def fake_create(image, **k):
        seen.update(k)
        return "tid"
    monkeypatch.setattr(c, "create_image_to_3d", fake_create)
    monkeypatch.setattr(c, "wait", lambda *a, **k: {"model_urls": {}}, raising=False)
    monkeypatch.setattr(network_ops, "_image_to_arg", lambda x: x)
    monkeypatch.setattr(network_ops, "_download_assets", lambda cl, t, tid: {"task_id": tid})
    network_ops._produce_image_to_3d(c, dict(image="a.png", **kw), lambda: False)
    return seen


def test_produce_defaults_to_t3_quad_with_fbx(monkeypatch):
    seen = _produce(monkeypatch)
    assert seen["ai_model"] == "meshy-t3-preview"
    assert seen["target_formats"] == ["glb", "fbx"]
    assert seen["target_polycount"] is None


def test_produce_triangle_t3_has_no_fbx(monkeypatch):
    seen = _produce(monkeypatch, topology="triangle", target_polycount=40000)
    assert seen["target_formats"] is None and seen["target_polycount"] == 30000


def test_produce_ultra_detail_switches_to_high_model(monkeypatch):
    seen = _produce(monkeypatch, geometry_resolution="4k")
    assert seen["ai_model"] == "latest" and seen["target_formats"] is None


def test_produce_explicit_model_wins(monkeypatch):
    seen = _produce(monkeypatch, ai_model="meshy-t2.5", target_polycount=8000)
    assert seen["ai_model"] == "meshy-t2.5" and seen["target_polycount"] == 8000


def test_summary_mentions_fbx():
    s = network_ops._summary("图生3D", {"glb": "m.glb", "fbx": "m.fbx", "task_id": "t"})
    assert "m.fbx" in s
