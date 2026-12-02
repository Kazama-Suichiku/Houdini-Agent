# -*- coding: utf-8 -*-
"""Unreal Engine 插件（plugin.json；插件框架见 houdini_agent/plugins/__init__.py）。

UE 侧（在编辑器的 Python 里运行，只依赖标准库 + unreal）：
    ue_boot/init_unreal.py  UE 启动时经 UE_PYTHONPATH 自动执行，启动 server
    server.py               本机 JSON-lines 服务：ping / stop 在 socket 线程回答，工具在游戏线程执行
    ue_tools.py             工具实现（actor / 资产 / 关卡 / 截图 / Python）

App 侧：
    client.py               发现 UE 实例、发请求
    setup.py                找引擎安装、启动 UE、写 UE_PYTHONPATH
    agent_tools.py          给模型的 ue_* 工具（插件的 tools 模块）
    ue_plugins.py           读写 .uplugin / .uproject（UE 自己的插件）

skills/ue-*                UE 编辑器 Python 的 skill（插件的 skills 目录）
"""
