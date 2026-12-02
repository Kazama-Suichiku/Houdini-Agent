# -*- coding: utf-8 -*-
"""Unreal Engine 接入（对齐 Houdini Bridge 的做法）。

UE 侧（在编辑器的 Python 里运行，只依赖标准库 + unreal）：
    ue_boot/init_unreal.py  UE 启动时经 UE_PYTHONPATH 自动执行，启动 server
    server.py               本机 JSON-lines 服务：ping / stop 在 socket 线程回答，工具在游戏线程执行
    ue_tools.py             工具实现（actor / 资产 / 关卡 / 截图 / Python）

App 侧：
    client.py               发现 UE 实例、发请求
    setup.py                找引擎安装、启动 UE、写 UE_PYTHONPATH
    core/app_tools/unreal_tools.py  给模型的 ue_* 工具
"""
