# -*- coding: utf-8 -*-
"""unity_* 工具 schema 的公共片段（agent_tools 和 areas/* 共用）。"""


def _fn(name, desc, props=None, required=()):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props or {}, "required": list(required)}}}


_OBJS = {"type": "array", "items": {"type": "string"},
         "description": "GameObject：层级路径（Parent/Child）、名字，或 #实例ID"}
_VEC = {"type": "array", "items": {"type": "number"}, "description": "[x, y, z]，单位米（Unity 左手系，Y 朝上）"}
_ROT = {"type": "array", "items": {"type": "number"}, "description": "欧拉角 [x, y, z]，单位度"}
_PROPS = {"type": "object", "description": "{组件: {属性: 值}}。组件写类型名（Light、MeshRenderer，同类第二个写 Light#1；"
                                           "GameObject 本身写 GameObject）。属性写序列化路径（m_Intensity、m_Materials.Array.data[0]）"
                                           "或 C# 属性名（intensity 会自动找 m_Intensity）；对象引用写资产路径（Assets/M/Rock.mat）"
                                           "或层级路径；颜色 [r,g,b,a] 或 #RRGGBB；枚举写名字。"}
