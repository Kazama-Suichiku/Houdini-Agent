# -*- coding: utf-8 -*-
"""Unity 插件（plugin.json；插件框架见 houdini_agent/plugins/__init__.py）。

Unity 侧（C# 编辑器包，复制进工程的 Packages/com.houdiniagent.unity）：
    unity_package/com.houdiniagent.unity/Editor/Bridge.cs    本机 JSON-lines 服务：ping / stop 在 socket 线程回答，
                                                             工具在主线程（EditorApplication.update）执行
    Tools*.cs / CSharpRunner.cs / ConsoleLog.cs             工具实现

App 侧：
    client.py        发现 Unity 实例（含脚本重载中的）、发请求
    setup.py         找编辑器和工程、装 Bridge 包、启动 Unity、新建工程
    agent_tools.py   给模型的 unity_* 工具（插件的 tools 模块）
    host.py          连接状态、「打开」菜单

skills/unity-*       Unity 的 skill（插件的 skills 目录）
"""
