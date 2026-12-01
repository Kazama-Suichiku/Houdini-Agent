# -*- coding: utf-8 -*-
"""QML 离屏渲染 worker（独立进程）：渲染一个组件文件并保存 PNG。

用法： python qml_render_worker.py <Component.qml> <out.png> <qml_import_root>
退出码 0=成功。QML 加载失败/抓图为空 → 非零退出 + stderr 说明。
"""

import os
import sys


def main():
    if len(sys.argv) < 4:
        print("usage: qml_render_worker.py <Component.qml> <out.png> <qml_root>",
              file=sys.stderr)
        return 2
    qml_file, out_png, qml_root = sys.argv[1], sys.argv[2], sys.argv[3]

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_QUICK_BACKEND", "software")

    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication, QImage
    from PySide6.QtQml import QQmlEngine, QQmlComponent
    from PySide6.QtQuick import QQuickWindow, QQuickRenderControl

    app = QGuiApplication(sys.argv)
    engine = QQmlEngine()
    engine.addImportPath(os.path.abspath(qml_root))

    control = QQuickRenderControl()
    window = QQuickWindow(control)

    comp = QQmlComponent(engine, QUrl.fromLocalFile(os.path.abspath(qml_file)))
    if comp.isError():
        print("QML load error: " + "\n".join(e.toString() for e in comp.errors()),
              file=sys.stderr)
        return 3
    item = comp.create()
    if item is None:
        print("QML create failed", file=sys.stderr)
        return 3
    item.setParentItem(window.contentItem())
    width = max(int(item.implicitWidth() or 0), 520)
    height = max(int(item.implicitHeight() or 0), 200)
    item.setWidth(width)
    item.setHeight(height)
    window.setMinimumWidth(width)
    window.setMinimumHeight(height)

    control.render()
    app.processEvents()
    img = window.grabWindow()
    if img.isNull() or img.width() < 2:
        print("grabWindow returned empty image", file=sys.stderr)
        return 4
    if not img.save(out_png):
        print("failed to save %s" % out_png, file=sys.stderr)
        return 5
    print("rendered %dx%d -> %s" % (img.width(), img.height(), out_png))
    return 0


if __name__ == "__main__":
    sys.exit(main())
