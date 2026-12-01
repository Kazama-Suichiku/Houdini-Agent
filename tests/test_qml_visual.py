# -*- coding: utf-8 -*-
"""QML 视觉回归：独立进程离屏渲染 → golden image 比对。

为什么独立进程：pytest 会话里其它测试已建 QApplication（widgets）；本测试
再建 QGuiApplication/QQuickWindow（Qt 强制一进程一 app 实例）→ access
violation。渲染逻辑全部放进 _render_worker.py 子进程，pytest 只收退出码。

为什么 QQuickRenderControl：offscreen 平台下 QQuickView.grabWindow 抓不到
真实像素（窗口 surface 未绘制）。RenderControl 把场景渲染进图片，纯软件
后端即可工作，实测能检出 80x80 红块注入（diff 3.4% >> 0.5% 容差）。

同机比对有效（字体/抗锯齿/DPI 跨机会有像素差）：
  生成基线： set QML_GOLDEN_UPDATE=1 && pytest tests/test_qml_visual.py
  回归比对： pytest tests/test_qml_visual.py
"""

import os
import subprocess
import sys

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
_WORKER = os.path.join(_HERE, "qml_render_worker.py")
_GOLDEN_DIR = os.path.join(_HERE, "qml_golden")


def _run_worker(qml_file: str, out_png: str) -> None:
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["QT_QUICK_BACKEND"] = "software"
    env["PYTHONPATH"] = os.path.dirname(_HERE)
    qml_path = os.path.join(os.path.dirname(_HERE), "houdini_agent", "ui_qml",
                            "qml", "HAgent", qml_file)
    r = subprocess.run(
        [sys.executable, _WORKER, qml_path, out_png,
         os.path.join("houdini_agent", "ui_qml", "qml")],
        capture_output=True, text=True, timeout=120, env=env,
        cwd=os.path.dirname(_HERE))
    if r.returncode != 0:
        raise RuntimeError("QML render worker failed: %s%s"
                           % (r.stdout[-500:], r.stderr[-500:]))


@pytest.fixture
def golden_update():
    return os.environ.get("QML_GOLDEN_UPDATE", "").strip().lower() in ("1", "true", "yes")


def _compare(qml_file: str, test_id: str, update: bool):
    from PySide6.QtGui import QImage
    golden = os.path.join(_GOLDEN_DIR, test_id + ".png")
    os.makedirs(_GOLDEN_DIR, exist_ok=True)
    rendered = os.path.join(_GOLDEN_DIR, test_id + "_current.png")
    _run_worker(qml_file, rendered)
    img = QImage(rendered)
    assert not img.isNull(), "worker produced unreadable image"
    if update or not os.path.exists(golden):
        assert img.save(golden), "failed to save golden %s" % golden
        if update:
            pytest.skip("golden updated: %s" % test_id)
        pytest.fail("missing golden image %s — run with QML_GOLDEN_UPDATE=1" % golden)
    ref = QImage(golden)
    assert ref.size() == img.size(), (
        "rendered size %s != golden size %s (QML root geometry changed?)"
        % (img.size(), ref.size()))
    ratio = _diff_ratio(img, ref)
    assert ratio <= 0.005, (
        "QML visual regression on %s: %.2f%% pixels differ (tolerance 0.5%%). "
        "If intentional, regenerate with QML_GOLDEN_UPDATE=1" % (test_id, ratio * 100))


def _diff_ratio(img_a, img_b) -> float:
    """同尺寸图片的不同像素占比（逐像素 RGB 容差 ±8/通道；内存序 BGRA 对称不影响）。"""
    if img_a.size() != img_b.size():
        return 1.0
    ba = bytes(img_a.constBits())
    bb = bytes(img_b.constBits())
    n = img_a.width() * img_a.height()
    if len(ba) < n * 4 or len(bb) < n * 4:
        return 1.0
    diff = 0
    for i in range(n):
        o = i * 4
        if (abs(ba[o] - bb[o]) > 8 or abs(ba[o + 1] - bb[o + 1]) > 8
                or abs(ba[o + 2] - bb[o + 2]) > 8):
            diff += 1
    return diff / n


def test_execblock_collapsed(golden_update):
    _compare("ExecBlock.qml", "execblock_collapsed", golden_update)


def test_thinkingblock(golden_update):
    _compare("ThinkingBlock.qml", "thinkingblock", golden_update)
