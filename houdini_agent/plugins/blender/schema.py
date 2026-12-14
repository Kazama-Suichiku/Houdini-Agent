# -*- coding: utf-8 -*-
"""blender_* 工具 schema 的公共片段。"""


def _fn(name, desc, props=None, required=()):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props or {}, "required": list(required)}}}


_OBJS = {"type": "array", "items": {"type": "string"}, "description": "物体名（Blender 里物体名唯一）"}
_VEC = {"type": "array", "items": {"type": "number"}, "description": "[x, y, z]，单位米（Blender 右手系，Z 朝上）"}
_ROT = {"type": "array", "items": {"type": "number"}, "description": "欧拉角 [x, y, z]，单位度（按物体的 rotation_mode，默认 XYZ）"}
_PROPS = {"type": "object", "description": "{RNA 路径: 值}，路径相对物体，如 \"data.energy\": 800、\"data.lens\": 35、"
                                           "\"modifiers['Bevel'].width\": 0.02、\"display_type\": \"WIRE\"。颜色 [r,g,b] 或 [r,g,b,a]（线性）；"
                                           "枚举写标识符；指向数据块的属性写数据块名（\"data.materials[0]\": \"Rock\"）。"}
_MODS = {"type": "array", "items": {"type": "object"},
         "description": "[{type: 'BEVEL' | 'SUBSURF' | 'ARRAY' | 'NODES' …, name?, props?: {属性: 值}, node_group?: 几何节点组名（type=NODES 时）, "
                        "inputs?: {几何节点输入名: 值}}]，按顺序加到修改器栈末尾"}
