# -*- coding: utf-8 -*-
"""Meshy 资产库本地索引：增量同步、只下图片、快过期预下载、过期处理、唯一前缀、导出。网络用假客户端。"""

import os
import time

import pytest

from houdini_agent.meshy import config, library as lib
from houdini_agent.core.app_tools import meshy_library_tools as tools

NOW = time.time()


def _task(tid, kind_prefix, age_days, model=True, images=None):
    t = {"id": tid, "status": "SUCCEEDED", "prompt": "rock " + tid, "created_at": (NOW - age_days * 86400) * 1000,
         "expires_at": (NOW - age_days * 86400 + 3 * 86400) * 1000, "consumed_credits": 10}
    if model:
        t["model_urls"] = {"glb": "https://x/%s.glb" % tid, "fbx": "https://x/%s.fbx" % tid}
        t["texture_urls"] = [{"base_color": "https://x/%s_bc.png" % tid}]
        t["thumbnail_url"] = "https://x/%s_thumb.png" % tid
    if images:
        t["image_urls"] = images
    return t


class FakeClient:
    data = {}
    lists = 0
    downloads = []

    def __init__(self, *a, **k):
        pass

    def list_tasks(self, kind, page_num=1, page_size=50, sort_by="-created_at"):
        FakeClient.lists += 1
        return FakeClient.data.get(kind, [])[(page_num - 1) * page_size: page_num * page_size]

    def get_task(self, kind, tid):
        return next(t for t in FakeClient.data[kind] if t["id"] == tid)

    def download(self, url, dest):
        FakeClient.downloads.append(url)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(bytes.fromhex("89504e470d0a1a0a") + url.encode())
        return dest


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "get_cache_dir", lambda: str(tmp_path))
    monkeypatch.setattr(lib, "MeshyClient", FakeClient)
    monkeypatch.setattr(lib, "_index", None)
    monkeypatch.setattr(lib, "_meta", {"synced_at": 0.0, "last_error": "", "schema": 0})
    monkeypatch.setattr(config, "has_api_key", lambda: True)
    FakeClient.data = {
        "image-to-3d": [_task("01a2-new", "i", 0.2), _task("01a2-soon", "i", 2.5), _task("old-1", "i", 10)],
        "image-to-image": [_task("img-1", "m", 0.1, model=False, images=["https://x/img1_0.png", "https://x/img1_1.png"])],
    }
    FakeClient.lists = 0
    FakeClient.downloads = []
    return tmp_path


def test_sync_downloads_images_not_models_and_prefetches_expiring(env):
    r = lib.sync()
    assert r["added"] == 4 and r["prefetched"] == 1
    dl = FakeClient.downloads
    assert "https://x/01a2-new_thumb.png" in dl and "https://x/img1_1.png" in dl
    assert "https://x/01a2-new.glb" not in dl              # 模型按需
    assert "https://x/01a2-soon.glb" in dl                 # 快过期的先下载
    assert not any("old-1" in u for u in dl)               # 已过期的不再尝试
    old = lib.get("old-1")
    assert old["expired"] and not old["local"]
    assert lib.get("01a2-soon")["local"]


def test_incremental_sync_stops_on_known_page(env):
    lib.sync()
    n = len(FakeClient.downloads)
    lib.sync()
    assert len(FakeClient.downloads) == n                  # 没有新任务就不再下载


def test_prefix_must_be_unique(env):
    lib.sync()
    assert lib.get("01a2") is None                         # 两个 id 共享这个前缀
    assert lib.get("01a2-ne")["id"] == "01a2-new"


def test_fetch_and_export(env, tmp_path):
    lib.sync()
    got = lib.ensure_model("01a2-new", "glb")
    assert os.path.isfile(got["model"]) and "base_color" in got["textures"]
    out = lib.export("01a2-new", tmp_path / "out", formats=["glb", "fbx"])
    assert os.path.isfile(out["files"]["fbx"]) and out["files"]["textures"]
    with pytest.raises(lib.MeshyError, match="过期"):
        lib.ensure_model("old-1")
    with pytest.raises(lib.MeshyError, match="图片资产"):
        lib.ensure_model("img-1")


def test_tools(env):
    class Ctx:
        pass
    res = tools.handle(Ctx(), "meshy_library_search", {"kind": "3d"})
    assert res["success"] and "01a2-new" in res["result"] and "云端已过期" in res["result"]
    res = tools.handle(Ctx(), "meshy_library_view", {"ids": ["01a2-new", "img-1"]})
    assert res["success"] and len(res["_viewport_images"]) == 3 and res["_image_media_type"] == "image/png"
    res = tools.handle(Ctx(), "meshy_library_fetch", {"id": "01a2-new", "formats": ["fbx"]})
    assert res["success"] and "ue_import_files" in res["result"]


def test_deleted_images_are_not_retried(env, monkeypatch):
    real = FakeClient.download

    def dl(self, url, dest):
        if "img1_1" in url:
            raise lib.MeshyError("Meshy API 403: AccessDenied")
        return real(self, url, dest)
    monkeypatch.setattr(FakeClient, "download", dl)
    lib.sync()
    assert lib.get("img-1")["gone"] and lib.get("img-1")["expired"] is False   # 有图在本地，仍可用
    FakeClient.downloads = []
    lib.sync(full=True)
    assert not any("img1" in u for u in FakeClient.downloads)


def test_old_schema_forces_full_resync(env):
    lib.sync()
    lib._meta["schema"] = 1
    pages = FakeClient.lists
    lib.sync()
    assert lib._meta["schema"] == lib.SCHEMA and FakeClient.lists > pages
