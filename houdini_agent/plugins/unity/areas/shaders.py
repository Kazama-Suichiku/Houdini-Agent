# -*- coding: utf-8 -*-
"""着色器功能区：unity_shader_info（只读）。"""

from houdini_agent.plugins.unity.schema import _fn

TOOLS = [
    _fn("unity_shader_info", "只读查着色器。action=list：列着色器（scope=project 默认只看 Assets 下的、packages、project+packages、"
        "all 含内置；filter 按名字 / 路径过滤；include_hidden 含 Hidden/），每个给路径、是否 Shader Graph、错误 / 警告数，"
        "pipeline=ok 或在当前渲染管线下为什么画不出来 / 显示粉色（编译错误、SubShader 的 RenderPipeline 标签不匹配、只有内置管线的 "
        "ForwardBase 光照 Pass 等）。action=describe（给 shader 时默认）：shader 写着色器名（Universal Render Pipeline/Lit）或 .shader / "
        ".shadergraph / .mat 路径，返回属性（类型、默认值、Range 范围、flags、[MainTexture] / [HDR] / [Toggle] 等 attributes）、关键字"
        "（local / global，类型）、SubShader 与 Pass（RenderPipeline / RenderType / Queue 标签、Pass 名、LightMode）、渲染队列。"
        "action=errors：编译错误和警告（文件、行号、平台合并），给 shader 只看它（reimport=true 先强制重新导入，改完 .shader / .hlsl 后用），"
        "不给就扫 Assets 下全部着色器。写着色器前先 run_skill('unity-shaders')。",
        {"action": {"type": "string", "enum": ["list", "describe", "errors"]}, "shader": {"type": "string"},
         "filter": {"type": "string"}, "scope": {"type": "string", "enum": ["project", "packages", "project+packages", "all"]},
         "include_hidden": {"type": "boolean"}, "limit": {"type": "integer", "description": "list 默认 200"},
         "reimport": {"type": "boolean"}, "warnings": {"type": "boolean", "description": "errors 时也列警告，默认 true"}}),
]

READONLY = {"unity_shader_info"}
PARALLEL = {"unity_shader_info"}

