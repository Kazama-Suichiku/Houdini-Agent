# -*- coding: utf-8 -*-
"""附图进入输入框：大图缩到长边 1568、小图原样保留，输入框只拿缩略图，增删清空时两份列表同步。"""

import base64

import pytest

pytest.importorskip("PySide6")


@pytest.fixture
def ctl(monkeypatch):
    from houdini_agent.ui.controller import Controller
    from houdini_agent.ui.controller_shared import ChatModel
    c = Controller(ChatModel())
    monkeypatch.setattr(c, "_current_model_supports_vision", lambda: True)
    return c


def _png(w, h, alpha=False):
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QColor, QImage
    img = QImage(w, h, QImage.Format_ARGB32 if alpha else QImage.Format_RGB32)
    img.fill(QColor(30, 120, 200, 128 if alpha else 255))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def _size(b64):
    from PySide6.QtGui import QImage
    im = QImage.fromData(base64.b64decode(b64))
    return im.width(), im.height()


def test_large_image_is_downscaled_and_thumbnail_is_small(ctl):
    raw = _png(3840, 2160)
    ctl.attachImage("data:image/png;base64," + base64.b64encode(raw).decode())
    (b64, mt), = ctl._pending_images
    assert mt == "image/png" and _size(b64) == (1568, 882)
    thumb, = ctl.pendingImageUris()
    assert thumb.startswith("data:image/") and len(thumb) < 20000


def test_small_image_is_kept_verbatim(ctl, tmp_path):
    raw = _png(800, 600)
    p = tmp_path / "ref.png"
    p.write_bytes(raw)
    ctl.attachImage(p.as_uri())
    (b64, mt), = ctl._pending_images
    assert mt == "image/png" and base64.b64decode(b64) == raw


def test_transparent_image_stays_png(ctl):
    raw = _png(2400, 2400, alpha=True)
    ctl.attachImage("data:image/png;base64," + base64.b64encode(raw).decode())
    (b64, mt), = ctl._pending_images
    assert mt == "image/png" and _size(b64) == (1568, 1568)
    assert ctl.pendingImageUris()[0].startswith("data:image/png")


def test_remove_and_clear_keep_lists_in_sync(ctl):
    for w in (100, 200, 300):
        ctl.attachImage("data:image/png;base64," + base64.b64encode(_png(w, 50)).decode())
    ctl.removeImage(1)
    assert [_size(b)[0] for b, _ in ctl._pending_images] == [100, 300]
    assert len(ctl.pendingImageUris()) == 2
    ctl.clearImages()
    assert ctl._pending_images == [] and ctl.pendingImageUris() == []


def test_paste_from_clipboard(ctl):
    from PySide6.QtGui import QColor, QGuiApplication, QImage
    img = QImage(3000, 1000, QImage.Format_RGB32)
    img.fill(QColor(10, 10, 10))
    cb = QGuiApplication.clipboard()
    if cb is None:
        pytest.skip("没有 GUI 应用实例，剪贴板不可用")
    cb.setImage(img)
    if cb.image().isNull():
        pytest.skip("此平台的剪贴板不可用")
    ctl.pasteImage()
    (b64, mt), = ctl._pending_images
    assert mt == "image/png" and _size(b64) == (1568, 523)
