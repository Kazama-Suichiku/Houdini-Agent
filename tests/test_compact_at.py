# -*- coding: utf-8 -*-
"""自动压缩时机（设置 → 常规 → 自动压缩上下文）：自动 = 快满时；自定义 = 上下文用到这个百分比就压缩。"""

import pytest

from houdini_agent.utils import ai_client_context as ctx
from houdini_agent.utils.ai_client_context import AIClientContextMixin as C


@pytest.fixture(autouse=True)
def _reset():
    yield
    ctx.set_compact_at(0)


def test_auto_is_near_full():
    assert ctx.compact_at() == 0
    assert C._compaction_threshold(200000) == 170000          # 85% 上限
    assert C._compaction_threshold(64000) == 48000            # 留 16k 给输出
    assert C._compaction_threshold(16000) == 13600


def test_custom_percent_compacts_earlier():
    assert ctx.set_compact_at(40) == 40
    assert C._compaction_threshold(200000) == 80000
    assert C._compaction_threshold(1000000) == 400000


def test_custom_never_later_than_auto_and_clamped():
    assert ctx.set_compact_at(85) == 85
    assert C._compaction_threshold(64000) == 48000            # 85% 会挤掉输出预留：按自动的点
    assert ctx.set_compact_at(5) == 20 and ctx.set_compact_at(99) == 85
    assert ctx.set_compact_at("abc") == 0 and ctx.set_compact_at(None) == 0


def test_ui_reports_same_point():
    from houdini_agent.ui.mixins import context_mixin
    ctx.set_compact_at(50)
    assert context_mixin._threshold(200000) == 100000
