# -*- coding: utf-8 -*-
"""memory_tools：save_memory 去重 / forget_memory 按 id 与按 query / 开关尊重。
全部使用临时 sqlite + 确定性假 embedder，不碰真实记忆库。"""
import hashlib

import numpy as np
import pytest

from houdini_agent.utils.embedding import LocalEmbedder, EMBEDDING_DIM
from houdini_agent.utils.memory_store import MemoryStore
from houdini_agent.core.app_tools import memory_tools as mt


class FakeEmbedder(LocalEmbedder):
    def __init__(self):  # 不加载模型
        pass

    def encode(self, text):
        v = np.zeros(EMBEDDING_DIM, dtype=np.float32)
        t = "".join(str(text).lower().split())
        for i in range(max(1, len(t) - 1)):
            g = t[i:i + 2]
            h = int(hashlib.md5(g.encode("utf-8")).hexdigest(), 16) % EMBEDDING_DIM
            v[h] += 1.0
        n = np.linalg.norm(v)
        return v / n if n else v


class Ctx:
    def __init__(self, enabled=True):
        self._memory_enabled = enabled


@pytest.fixture
def store(tmp_path, monkeypatch):
    s = MemoryStore(db_path=tmp_path / "mem.db", embedder=FakeEmbedder())
    monkeypatch.setattr(mt, "_get_store", lambda: s)
    yield s
    s.close()


def test_save_creates_and_returns_id(store):
    r = mt.handle(Ctx(), "save_memory", {"content": "用户的项目统一使用厘米作为单位", "category": "preference"})
    assert r["success"], r
    assert r["action"] == "created"
    rec = store.get_semantic(r["memory_id"])
    assert rec is not None and rec.category == "preference"
    assert rec.abstraction_level == 1
    assert store.count_semantic() == 1


def test_save_dedupes_by_updating(store):
    a = mt.handle(Ctx(), "save_memory", {"content": "渲染器默认使用 Karma XPU 进行最终渲染"})
    b = mt.handle(Ctx(), "save_memory", {"content": "渲染器默认使用 Karma XPU 进行最终渲染。", "importance": 0.5})
    assert a["success"] and b["success"]
    assert b["action"] == "updated"
    assert b["memory_id"] == a["memory_id"]
    assert store.count_semantic() == 1
    rec = store.get_semantic(a["memory_id"])
    assert rec.rule.endswith("。")             # 新文本胜出
    assert rec.confidence >= 0.9               # 置信度取较高值


def test_save_rejects_secret_and_bad_category(store):
    r = mt.handle(Ctx(), "save_memory", {"content": "我的 api_key=sk-abcdefghijklmnopqrstuvwxyz123456"})
    assert not r["success"] and "机密" in r["error"]
    r = mt.handle(Ctx(), "save_memory", {"content": "x", "category": "nope"})
    assert not r["success"]
    assert store.count_semantic() == 0


def test_save_respects_disabled_switch(store):
    r = mt.handle(Ctx(enabled=False), "save_memory", {"content": "某个偏好"})
    assert not r["success"] and "关闭" in r["error"]
    assert store.count_semantic() == 0


def test_forget_by_id(store):
    a = mt.handle(Ctx(), "save_memory", {"content": "常用 HDA 存放在 $JOB/otls"})
    r = mt.handle(Ctx(), "forget_memory", {"memory_id": a["memory_id"]})
    assert r["success"] and r["deleted"]["id"] == a["memory_id"]
    assert store.count_semantic() == 0
    r2 = mt.handle(Ctx(), "forget_memory", {"memory_id": "nope"})
    assert not r2["success"]


def test_forget_by_query_exact_vs_vague(store):
    mt.handle(Ctx(), "save_memory", {"content": "用户偏好中文注释的 VEX 代码"})
    keep = mt.handle(Ctx(), "save_memory", {"content": "渲染输出目录固定在 D 盘 render 文件夹"})
    vague = mt.handle(Ctx(), "forget_memory", {"query": "注释"})
    assert vague["success"] and vague["deleted"] is None and vague["candidates"]
    assert store.count_semantic() == 2
    exact = mt.handle(Ctx(), "forget_memory", {"query": "用户偏好中文注释的 VEX 代码"})
    assert exact["success"] and exact["deleted"]
    assert store.count_semantic() == 1
    assert store.get_semantic(keep["memory_id"]) is not None


def test_not_mine_returns_none():
    assert mt.handle(Ctx(), "search_memory", {}) is None
    assert "forget_memory" in mt.CONFIRM and not mt.READONLY
