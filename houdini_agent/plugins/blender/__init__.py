# -*- coding: utf-8 -*-
"""Blender 插件（plugin.json；插件框架见 houdini_agent/plugins/__init__.py）。

Blender 侧：
    blender_addon/houdini_agent_bridge.py   放进每个 Blender 版本 scripts/startup 的 Bridge（GPL-3.0-or-later）：
                                            本机 JSON-lines 服务，ping / stop 在 socket 线程回答，工具在主线程执行

App 侧：
    client.py        发现 Blender 实例、发请求
    setup.py         找 Blender、部署 / 清理 Bridge、启动 Blender
    agent_tools.py   给模型的 blender_* 工具（插件的 tools 模块）
    host.py          连接状态、「打开」菜单、随启停部署

skills/blender-*     Blender 的 skill（插件的 skills 目录）
"""
