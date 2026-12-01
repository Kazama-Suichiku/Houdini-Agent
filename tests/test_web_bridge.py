# -*- coding: utf-8 -*-
"""WebBridge：反射式 QWebChannel 桥的契约（属性 / notify / 信号转发 / slot 白名单 / 行流）。"""
import json
import time

import pytest

QtCore = pytest.importorskip("PySide6.QtCore")
from PySide6.QtCore import QObject, Signal, Slot, Property, QCoreApplication  # noqa: E402

from houdini_agent.ui.controller_shared import ChatModel, BlockModel  # noqa: E402
from houdini_agent.ui.web_bridge import WebBridge  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QCoreApplication.instance() or QCoreApplication([])


class FakeCtl(QObject):
    fooChanged = Signal()
    toast = Signal(str)
    _sigPrivate = Signal(str)

    def __init__(self):
        super().__init__()
        self._foo = 1

    def _get_foo(self):
        return self._foo

    foo = Property(int, _get_foo, notify=fooChanged)

    @Slot(int, result=int)
    def double(self, x):
        return x * 2

    @Slot(str)
    def setFoo(self, v):
        self._foo = int(v)
        self.fooChanged.emit()

    def not_a_slot(self):
        return "nope"


def pump(app, sec=0.15):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()


def test_snapshot_and_calls(app):
    ctl, model = FakeCtl(), ChatModel()
    b = WebBridge(ctl, model)
    snap = json.loads(b.snapshot())
    assert snap["controller"] == {"foo": 1}
    assert "double" in snap["methods"]["controller"] and "not_a_slot" not in snap["methods"]["controller"]
    assert json.loads(b.call("controller", "double", "[21]")) == {"ok": True, "result": 42}
    r = json.loads(b.call("controller", "not_a_slot", "[]"))
    assert not r["ok"] and "not a slot" in r["error"]
    assert not json.loads(b.call("nowhere", "x", "[]"))["ok"]


def test_state_and_signal_events(app):
    ctl, model = FakeCtl(), ChatModel()
    b = WebBridge(ctl, model)
    got = []
    b.event.connect(lambda k, j: got.append((k, json.loads(j))))
    b.call("controller", "setFoo", '["7"]')
    ctl.toast.emit("hi")
    ctl._sigPrivate.emit("x")
    kinds = [k for k, _ in got]
    assert ("state", {"target": "controller", "values": {"foo": 7}}) in got
    assert any(k == "signal" and d["name"] == "toast" and d["args"] == ["hi"] for k, d in got)
    assert not any(k == "signal" and d["name"] == "_sigPrivate" for k, d in got)
    assert "signal" in kinds


def test_rows_stream_and_coalesce(app):
    ctl, model = FakeCtl(), ChatModel()
    b = WebBridge(ctl, model)
    got = []
    b.event.connect(lambda k, j: got.append((k, json.loads(j))))
    model.append({"type": "user", "payload": {"text": "hello"}})
    bm = BlockModel([{"kind": "prose", "md": "a"}])
    model.append({"type": "ai", "payload": {"bm": bm, "ts": 1}})
    pump(app)
    rows = [d["row"] for k, d in got if k == "row"]
    assert [r["type"] for r in rows] == ["user", "ai"]
    assert rows[1]["blocks"] == [{"kind": "prose", "md": "a"}] and "bm" not in rows[1]["payload"]
    got.clear()
    # 流式：BlockModel 连续变化被合并成一次推送
    blocks = list(bm._b)
    for i in range(5):
        blocks = blocks + [{"kind": "prose", "md": str(i)}]
        bm.sync(blocks)
    pump(app)
    row_events = [d for k, d in got if k == "row"]
    assert len(row_events) == 1 and len(row_events[0]["row"]["blocks"]) == 6
    got.clear()
    model.load([])
    pump(app)
    assert ("rows", []) in got
