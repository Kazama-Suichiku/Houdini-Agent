# -*- coding: utf-8 -*-
"""Houdini 内入口：打开 Agent 界面。

保留 `main.show_tool()` 这个入口名，是因为 1.5.x 的就地更新器重启时会调用它。
"""


def show_tool():
    import importlib
    from houdini_agent.ui import app as _app
    importlib.reload(_app)
    return _app.show_tool()


if __name__ == "__main__":
    show_tool()
