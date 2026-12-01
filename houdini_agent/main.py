# -*- coding: utf-8 -*-
"""Houdini 内入口：打开 QML 界面。

保留 `main.show_tool()` 这个入口名，是因为 1.5.x 的就地更新器重启时会调用它。
"""


def show_tool():
    import importlib
    from houdini_agent.ui_qml import app as _qml_app
    importlib.reload(_qml_app)
    return _qml_app.show_tool()


if __name__ == "__main__":
    show_tool()
