# -*- coding: utf-8 -*-
"""图片查看器的后端动作：解析 src、图片信息、复制图片到剪贴板、另存为（含格式转换）、附件写临时文件。"""
import base64
import types

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QColor, QGuiApplication, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from houdini_agent.ui.mixins import image_mixin as im  # noqa: E402


@pytest.fixture(scope="module")
def app():
    from PySide6.QtCore import QCoreApplication
    inst = QCoreApplication.instance()
    if inst is not None and not isinstance(inst, QGuiApplication):
        pytest.skip("同一进程里别的测试先建了无界面的 QCoreApplication，剪贴板 / QImage 不可用")
    return inst or QApplication([])


def _png_bytes(tmp_path, w=6, h=4):
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(QColor(200, 40, 10))
    p = tmp_path / "src.png"
    assert img.save(str(p))
    return p


class _C(im.ControllerImageMixin):
    def __init__(self):
        self.toasts = []
        self.toast = types.SimpleNamespace(emit=self.toasts.append)
        self.prefs = {}
        self.opened = []

    def tr(self, s):
        return s

    def _set_pref(self, k, v):
        self.prefs[k] = v

    def _open_path(self, p):
        self.opened.append(p)


def test_image_source_parses_file_urls_and_data_urls(tmp_path):
    p, data, _ = im.image_source("file:///C:/My%20Pics/a.png")
    assert data is None and str(p).replace("\\", "/").endswith("My Pics/a.png")
    p, data, mime = im.image_source("data:image/png;base64," + base64.b64encode(b"\x89PNGxx").decode())
    assert p is None and data == b"\x89PNGxx" and mime == "image/png"
    p, data, mime = im.image_source("data:image/svg+xml;utf8,%3Csvg%3E")
    assert data == b"<svg>" and mime == "image/svg+xml"


def test_image_info(tmp_path, app):
    png = _png_bytes(tmp_path)
    c = _C()
    info = c.imageInfo(png.as_uri())
    assert info["name"] == "src.png" and info["exists"] and info["bytes"] == png.stat().st_size and info["path"]
    att = c.imageInfo("data:image/png;base64," + base64.b64encode(png.read_bytes()).decode())
    assert att["path"] == "" and att["bytes"] == png.stat().st_size
    assert not c.imageInfo((tmp_path / "gone.png").as_uri())["exists"]


def test_copy_image_puts_pixels_on_clipboard(tmp_path, app):
    png = _png_bytes(tmp_path, 7, 3)
    c = _C()
    assert c.copyImage(png.as_uri())
    got = QGuiApplication.clipboard().image()
    assert (got.width(), got.height()) == (7, 3)
    assert not c.copyImage((tmp_path / "missing.png").as_uri()) and "不存在" in c.toasts[-1]


def test_save_as_copies_and_converts(tmp_path, app, monkeypatch):
    png = _png_bytes(tmp_path)
    c = _C()
    from PySide6.QtWidgets import QFileDialog
    target = {"p": str(tmp_path / "out" / "copy.png")}
    (tmp_path / "out").mkdir()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (target["p"], "")))

    assert c.saveImageAs(png.as_uri()) == target["p"]
    assert (tmp_path / "out" / "copy.png").read_bytes() == png.read_bytes()      # 同格式：原样复制
    assert c.prefs["image_save_dir"] == str(tmp_path / "out")

    target["p"] = str(tmp_path / "out" / "conv.jpg")
    assert c.saveImageAs(png.as_uri())
    assert (tmp_path / "out" / "conv.jpg").read_bytes()[:2] == b"\xff\xd8"       # 换扩展名：转成 JPEG

    target["p"] = str(tmp_path / "out" / "att")                                 # 没写扩展名：沿用原格式
    data_url = "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode()
    assert c.saveImageAs(data_url).endswith("att.png")

    target["p"] = ""                                                            # 取消
    assert c.saveImageAs(png.as_uri()) == ""


def test_open_external_writes_attachment_to_temp_file(tmp_path, app):
    png = _png_bytes(tmp_path)
    c = _C()
    c.openImageExternal(png.as_uri())
    assert c.opened[-1] == str(png)
    c.openImageExternal("data:image/png;base64," + base64.b64encode(png.read_bytes()).decode())
    from pathlib import Path
    tmp = Path(c.opened[-1])
    assert tmp.suffix == ".png" and tmp.read_bytes() == png.read_bytes()
    tmp.unlink()


def test_viewer_esc_is_isolated_from_stop_shortcut():
    """查看器在捕获阶段独占按键并截断传播，Esc 不会落到输入框的「停止任务」上。"""
    from pathlib import Path
    src = (Path(im.__file__).resolve().parents[2] / "ui_web" / "src" / "components" / "transcript" / "Lightbox.tsx").read_text(encoding="utf-8")
    assert 'addEventListener("keydown", onKey, true)' in src
    assert "e.stopPropagation()" in src and 'role="dialog"' in src


def test_gui_actions_run_in_a_fresh_process_when_needed(tmp_path):
    """全量跑时前面的测试可能已建了无界面的 QCoreApplication，上面几个用例会跳过：这时在新进程里单独再跑一遍。"""
    from PySide6.QtCore import QCoreApplication
    inst = QCoreApplication.instance()
    if inst is None or isinstance(inst, QGuiApplication):
        pytest.skip("本进程里已经直接跑过")
    import os
    import subprocess
    import sys
    env = dict(os.environ, QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"),
               PYTHONPATH=os.pathsep.join(p for p in sys.path if p))   # 子进程找得到本进程用的 pytest / 包
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--basetemp", str(tmp_path / "t"),
                        __file__, "-k", "not fresh_process"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=300)
    assert r.returncode == 0 and "skipped" not in r.stdout, r.stdout[-3000:] + r.stderr[-2000:]
