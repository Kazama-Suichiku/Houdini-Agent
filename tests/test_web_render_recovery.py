# -*- coding: utf-8 -*-
"""界面的渲染进程没了（内存耗尽等）：窗口不能一直白屏，要自动重新加载。"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# WebEngine 要在 QApplication 之前设置属性，单独一个进程跑
SCRIPT = r'''
import os, signal, sys, time
from PySide6.QtCore import QCoreApplication, QObject, Qt, Signal
QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
from PySide6.QtWidgets import QApplication
app = QApplication([])
from pathlib import Path
from houdini_agent.ui import web_host

web_host.DIST_INDEX = Path(sys.argv[1])
web_host.WebBridge = lambda *a, **k: QObject()
web_host._RenderRecovery.DELAYS_MS = (100, 200)
view = web_host.create_view(controller=QObject(), model=QObject())
page = view.page()
view.show()

def pump(cond, timeout=40):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False

def text():
    got = []
    page.runJavaScript("document.body.innerText + typeof QWebChannel", got.append)
    pump(lambda: got, 1)
    return got[0] if got else None

assert pump(lambda: text() == "hello" + "function"), "first load"
for _ in range(2):
    pid = page.renderProcessPid()
    assert pid > 0
    os.kill(pid, signal.SIGTERM)
    assert pump(lambda: page.renderProcessPid() not in (0, pid) and text() == "hello" + "function"), "not recovered"
print("RECOVERED")
sys.stdout.flush()
os._exit(0)
'''


def test_page_reloads_after_the_render_process_dies(tmp_path):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    page = tmp_path / "index.html"
    page.write_text("<body>hello</body>", encoding="utf-8")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", LOCALAPPDATA=str(tmp_path), PYTHONIOENCODING="utf-8",
               PYTHONPATH=os.pathsep.join([str(ROOT)] + [p for p in sys.path if p]),
               QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --no-sandbox")
    r = subprocess.run([sys.executable, "-c", SCRIPT, str(page)], env=env, cwd=str(ROOT), capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=150)
    assert "RECOVERED" in r.stdout, r.stdout[-1500:] + r.stderr[-1500:]
