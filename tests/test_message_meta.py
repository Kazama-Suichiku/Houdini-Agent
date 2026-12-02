# -*- coding: utf-8 -*-
"""回复的时间 / 本轮统计随会话保存和恢复；旧会话没存时间的回复，退回到它所回答的用户消息时间。"""

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def ctl():
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    return Controller(ChatModel())


def test_ai_row_meta_survives_save_and_restore(ctl):
    from houdini_agent.ui.controller_shared import BlockModel
    ctl._model.load([
        {"type": "user", "payload": {"text": "hi", "ts": 1000.0}},
        {"type": "ai", "payload": {"bm": BlockModel([{"kind": "text", "text": "ok"}]),
                                   "ts": 1001.0, "done_ts": 1042.5, "duration_s": 41.5, "tool_calls": 6}},
    ])
    rows = ctl._serialize_rows()
    assert rows[1]["payload"]["done_ts"] == 1042.5 and rows[1]["payload"]["tool_calls"] == 6
    assert rows[1]["payload"]["blocks"][0]["text"] == "ok"

    ctl._sessions[ctl._active]["rows"] = rows
    ctl._load_active()
    pay = ctl._model._items[1]["payload"]
    assert pay["done_ts"] == 1042.5 and pay["duration_s"] == 41.5
    assert pay["bm"]._b[0]["text"] == "ok"


def test_old_rows_without_time_fall_back_to_user_message(ctl):
    rows = [
        {"type": "user", "payload": {"text": "a", "ts": 500.0}},
        {"type": "ai", "payload": {"blocks": []}},
        {"type": "user", "payload": {"text": "b", "ts": 900.0}},
        {"type": "ai", "payload": {"blocks": [], "ts": 901.0}},
    ]
    ctl._sanitize_rows(rows)
    assert rows[1]["payload"]["ts"] == 500.0
    assert rows[3]["payload"]["ts"] == 901.0
