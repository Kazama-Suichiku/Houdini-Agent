# -*- coding: utf-8 -*-
"""
Meshy 工具的 function-calling schema + 工具名集合。

工具分两类：
  - 网络工具（NETWORK_TOOLS）：在 app 侧后台线程执行，调用 Meshy API，烧 credits
    → 需要确认门（CONFIRM_TOOLS，balance 除外）
  - Houdini 工具（HOUDINI_TOOLS）：在 Houdini 主线程执行，纯本地、免费
"""

# ---- 网络工具（生成类） ----

_IMAGE_TO_3D = {
    "type": "function",
    "function": {
        "name": "meshy_image_to_3d",
        "description": (
            "用 Meshy 由一张图片生成带 PBR 贴图的 3D 模型（消耗 credits）。"
            "image 接受公网 URL、base64 data URI 或本地路径。返回本地 glb、贴图目录与 task_id。"
            "工作流与质量参数（Ultra/Smart Topology/A-pose 等）见 run_skill('meshy-3d-workflow')。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "image": {"type": "string",
                          "description": "图片 URL / base64 data URI / 本地路径（推荐：text_to_image 产出的本地图）"},
                "count": {"type": "integer",
                          "description": "并行生成的模型变体数量，默认 1，最多 4"},
                "ai_model": {"type": "string",
                             "description": "几何模型，默认 meshy-t3-preview（Meshy T3，干净的四边面网格）。"
                                            "除非用户明确指定模型，或要高模 / 影视级细节，否则省略。"
                                            "高模用 latest（Meshy 7.5，可配 geometry_resolution）；"
                                            "其它：meshy-7.1 / meshy-6 / meshy-6-lite / meshy-t2.5（三角面低模）/ meshy-t2"},
                "topology": {"type": "string", "enum": ["quad", "triangle"],
                             "description": "Meshy T3 默认 quad（四边面，结果另附保留四边面的 fbx），要三角面传 triangle；"
                                            "meshy-t2/t2.5 只出三角面；标准模型 remesh 后的拓扑，默认 triangle"},
                "target_polycount": {"type": "integer",
                                     "description": "目标面数，不传用模型默认。Meshy T3 四边面 100–15000（默认 7500 个四边面），"
                                                    "三角面 100–30000；meshy-t2.5 100–30000；meshy-t2 100–15000；标准模型 100–300000（默认 30000）"},
                "enable_pbr": {"type": "boolean", "description": "是否生成 PBR 贴图，默认 true"},
                "geometry_resolution": {"type": "string", "enum": ["standard", "2k", "4k"],
                                        "description": "Ultra 细节档（只有 latest / meshy-7.1 支持，多耗 credits；不传 ai_model 时自动用 latest）"},
                "texture_model": {"type": "string",
                                  "description": "贴图模型：meshy-7(PBR 8K)/meshy-n1(参考图 2K，不能贴四边面)/meshy-6-lite(低耗)"},
                "texture_prompt": {"type": "string", "description": "贴图风格指导文本"},
                "texture_resolution": {"type": "string", "enum": ["2k", "4k", "8k"],
                                       "description": "贴图分辨率（4k/8k 需 Meshy7/6 贴图模型）"},
                "pose_mode": {"type": "string", "enum": ["a-pose", "t-pose"],
                              "description": "角色 A/T-pose（后续要 rig 时选 a-pose）"},
            },
            "required": ["image"],
        },
    },
}

_MULTI_IMAGE_TO_3D = {
    "type": "function",
    "function": {
        "name": "meshy_multi_image_to_3d",
        "description": (
            "用 Meshy 由同一物体的 1–4 张不同视角照片生成 3D 模型（消耗 credits）。"
            "几何比单图更准。返回本地 glb 与 task_id。详见 run_skill('meshy-3d-workflow')。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "image_urls": {"type": "array", "items": {"type": "string"},
                               "description": "1–4 张不同视角图片（URL/data URI/本地路径）"},
                "topology": {"type": "string", "enum": ["quad", "triangle"],
                             "description": "默认 triangle"},
                "target_polycount": {"type": "integer",
                                     "description": "目标面数，100–300000，默认 30000"},
                "should_texture": {"type": "boolean", "description": "是否生成贴图，默认 true"},
                "enable_pbr": {"type": "boolean", "description": "是否生成 PBR，默认 true"},
            },
            "required": ["image_urls"],
        },
    },
}

_RETEXTURE = {
    "type": "function",
    "function": {
        "name": "meshy_retexture",
        "description": (
            "用 Meshy 给已有模型重打 PBR 材质/贴图（消耗 credits）。"
            "model_path 接本地模型文件(.glb/.gltf/.obj/.fbx/.stl)或公网 URL；"
            "风格用 text_prompt 或 image（参考图优先）。返回带新贴图的 glb 与贴图目录。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "model_path": {"type": "string",
                               "description": "本地模型文件路径(.glb/.gltf/.obj/.fbx/.stl)或公网 URL"},
                "text_prompt": {"type": "string", "description": "目标材质风格描述，最多 600 字符"},
                "image": {"type": "string",
                          "description": "可选：风格参考图(URL/data URI/本地路径)，优先级高于 text_prompt"},
                "enable_pbr": {"type": "boolean", "description": "是否生成 PBR 贴图，默认 true"},
                "enable_original_uv": {"type": "boolean",
                                       "description": "是否沿用原模型 UV，默认 false"},
                "count": {"type": "integer",
                          "description": "并行生成的材质变体数量，默认 1，最多 4"},
            },
            "required": ["model_path"],
        },
    },
}

_REMESH = {
    "type": "function",
    "function": {
        "name": "meshy_remesh",
        "description": (
            "用 Meshy 对模型做重拓扑/改面数（消耗 credits）。"
            "把高面三角网格转成干净四边面或指定面数。model_path 接本地路径或公网 URL，返回 glb。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "model_path": {"type": "string", "description": "本地模型文件路径或公网 URL"},
                "topology": {"type": "string", "enum": ["quad", "triangle"],
                             "description": "目标拓扑，默认 quad"},
                "target_polycount": {"type": "integer",
                                     "description": "目标面数，100–300000，默认 30000"},
                "count": {"type": "integer",
                          "description": "并行生成的变体数量，默认 1，最多 4"},
            },
            "required": ["model_path"],
        },
    },
}

_TEXT_TO_IMAGE = {
    "type": "function",
    "function": {
        "name": "meshy_text_to_image",
        "description": (
            "由文字并行生成概念图/参考图——产出图片，不是 3D 模型。"
            "自动使用用户设置的默认生图模型。结果图回传给你自行评估挑选。"
            "多方向用 prompts 数组（每个一张）；同描述多变体用 prompt+count。"
            "全流程见 run_skill('meshy-3d-workflow')。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "单一描述（配合 count 出同词变体），最多 600 字符"},
                "prompts": {"type": "array", "items": {"type": "string"},
                            "description": "多个不同描述，每个并行出一张（最多 4 个）。要不同方向时优先用它"},
                "count": {"type": "integer", "description": "用 prompt 时并行生成几张变体，默认 2，最多 4"},
                "ai_model": {"type": "string",
                             "description": "可选。不传则自动使用用户在设置中配置的默认生图模型（如 Meshy 或 Codex gpt-image-*）。除非用户明确指定模型，否则请省略此参数"},
                "aspect_ratio": {"type": "string", "enum": ["1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3"],
                                 "description": "画幅比例，默认 1:1。3:2 / 2:3 只有 GPT Image 系列模型支持"},
            },
            "required": [],
        },
    },
}

_IMAGE_TO_IMAGE = {
    "type": "function",
    "function": {
        "name": "meshy_image_to_image",
        "description": (
            "基于参考图 + 文字提示生成新图片（图生图/图片编辑）——产出图片，不是 3D 模型。"
            "自动使用用户设置的默认生图模型。结果图回传给你自行判断是否重试。"
            "image/images 接受 URL、data URI 或本地路径。"
            "【防幻觉】用户在对话里附带图片时，不要编造 image 路径——只传 prompt，"
            "系统会自动用用户最近附带的图作参考。全流程见 run_skill('meshy-3d-workflow')。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "想要的改动/目标描述，最多 600 字符"},
                "image": {"type": "string",
                          "description": "单张参考图：URL / base64 data URI / 本地路径"},
                "images": {"type": "array", "items": {"type": "string"},
                           "description": "多张参考图(1–5)，与 image 二选一"},
                "count": {"type": "integer", "description": "并行生成几张变体，默认 2，最多 4"},
                "ai_model": {"type": "string",
                             "description": "可选。不传则自动使用用户在设置中配置的默认生图模型（如 Meshy 或 Codex gpt-image-*）。除非用户明确指定模型，否则请省略此参数"},
            },
            "required": ["prompt"],
        },
    },
}

_RIG = {
    "type": "function",
    "function": {
        "name": "meshy_rig",
        "description": (
            "用 Meshy 给一个【人形角色】自动绑定骨骼/蒙皮（会消耗约 5 credits）。"
            "硬性约束（不满足极可能失败、白烧 credits，调用前务必先跟用户确认角色满足）："
            "①必须是双足人形且四肢/身体结构清晰；②必须带贴图（无贴图模型不支持）；"
            "③朝向必须脸朝 +Z（glTF 正向）；④面数 ≤300000（超了先用 meshy_remesh 降面）。"
            "来源二选一：source_task_id=之前某个 Meshy 生成任务的 task_id（最稳，免重传）；"
            "或 model_path=本地 glb 路径/公网 URL。"
            "若要绑定 Houdini 场景里已有的几何，请先调用 export_node_to_glb 导出再把路径传给 model_path"
            "（但仍需自检是否人形/带贴图/朝向）。"
            "成功返回 rig_task_id（用于后续 meshy_animate 套动作）和绑定好的 FBX 本地路径"
            "（自带 walk/run 基础动画）——成功后应调用 import_rigged_character 导入 Houdini。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "source_task_id": {"type": "string",
                                   "description": "Meshy 已生成模型的 task_id（与 model_path 二选一，优先用它）"},
                "model_path": {"type": "string",
                               "description": "本地模型 glb 路径或公网 URL（与 source_task_id 二选一）"},
                "height_meters": {"type": "number",
                                  "description": "角色身高（米），用于缩放估计，默认 1.7"},
            },
            "required": [],
        },
    },
}

_SEARCH_ANIM = {
    "type": "function",
    "function": {
        "name": "meshy_search_animations",
        "description": (
            "【免费、不消耗 credits、不联网】在 Meshy 预设动作库（约 600 个动作，分 5 类："
            "DailyActions/WalkAndRun/Fighting/Dancing/BodyMovements）里按自然语言检索动作（中英文均可）。"
            "这是套动画的第一步。用法：用本工具检索后，【你自己】从结果里挑出 3–5 个最贴合当前任务/"
            "用户意图的动作作为候选——不要把一长串动作原样甩给用户去翻。挑好这 3–5 个后，你来判断："
            "①若意图明确，直接替用户决定用哪个/哪几个，进入 meshy_animate；"
            "②若有多种合理选择或用户偏好不明，把这 3–5 个（名称+编号，最好附一句简短说明）列给用户做最终选择。"
            "返回 [{id, name, category}]——id 就是 meshy_animate 要用的 action_id。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string",
                          "description": "动作意图，中英文均可（如'跳舞''attack''坐下'）；留空则返回一组常用基础动作"},
                "limit": {"type": "integer",
                          "description": "返回候选数量，默认 5（够你从中挑 3–5 个即可）；最多 40，一般无需调大"},
            },
            "required": [],
        },
    },
}

_ANIMATE = {
    "type": "function",
    "function": {
        "name": "meshy_animate",
        "description": (
            "用 Meshy 给一个【已绑定的角色】套上一个或多个预设动作（每个动作约消耗 3 credits）。"
            "前置：必须先有 meshy_rig 返回的 rig_task_id；动作编号建议先用 meshy_search_animations "
            "检索并经用户确认后再传入。"
            "actions 传 action_id 整数数组（也接受动作名字符串）；会逐个并行生成，每个动作产出一个带动画的 FBX。"
            "返回每个动作对应的本地 FBX 路径——成功后应对每个结果调用 import_rigged_character 导入 Houdini。"
            "注意：动作数量直接决定花费（N 个动作≈3N credits），生成前请把动作清单和预计花费告诉用户。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "rig_task_id": {"type": "string",
                                "description": "绑定任务返回的 rig_task_id（必填）"},
                "actions": {"type": "array",
                            "items": {"type": ["integer", "string"]},
                            "description": "要生成的动作列表：action_id 整数（0–696）或动作名；一次最多 10 个"},
            },
            "required": ["rig_task_id", "actions"],
        },
    },
}

_BALANCE = {
    "type": "function",
    "function": {
        "name": "meshy_balance",
        "description": "查询当前 Meshy 账户剩余 credits（免费、不消耗）。在生成前想确认额度时调用。",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}

_TASK_STATUS = {
    "type": "function",
    "function": {
        "name": "meshy_task_status",
        "description": (
            "查询【转入后台】运行中的 Meshy 生成任务的进度（免费、不消耗 credits）。"
            "当你之前发起的某个生成任务被用户转入后台、你想确认它好了没有时调用。"
            "不带参数=列出全部后台任务；用 op 指定某个任务号。"
            "注意：后台任务完成后，其结果会【自动作为一条新消息发给你】，通常无需主动轮询——"
            "除非用户追问进度，否则不必反复调用本工具。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "op": {"type": "string", "description": "可选：任务号（发起时返回的 op）"},
            },
            "required": [],
        },
    },
}

# ---- Houdini 工具（本地、免费、主线程） ----

_IMPORT_ASSET = {
    "type": "function",
    "function": {
        "name": "import_3d_asset",
        "description": (
            "把本地 3D 资产文件(.glb/.gltf/.fbx/.obj)导入 Houdini：在 /obj 下新建一个 geo，"
            "用 File SOP 读入几何；若提供了贴图目录，则自动搭建 Principled Shader "
            "(basecolor/normal/roughness/metallic)并指派到几何。"
            "通常紧跟在某个 Meshy 生成工具之后调用，用其返回的模型路径与 texture_dir；"
            "结果里有 fbx（Meshy T3 四边面）时导入 fbx，glb 是三角化的。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "model_path": {"type": "string",
                               "description": "本地模型文件路径（.glb/.gltf/.fbx/.obj）；有四边面 fbx 时用 fbx"},
                "texture_dir": {"type": "string",
                                "description": "可选：贴图目录(含 basecolor/normal/roughness/metallic)；提供则建材质"},
                "name": {"type": "string", "description": "可选：新建 geo 节点名"},
                "build_material": {"type": "boolean",
                                   "description": "是否搭建 Principled Shader，默认 true"},
            },
            "required": ["model_path"],
        },
    },
}

_IMPORT_RIGGED = {
    "type": "function",
    "function": {
        "name": "import_rigged_character",
        "description": (
            "把 Meshy 绑定/动画产出的【带骨架+蒙皮(+动画)的 FBX】导入 Houdini："
            "在 /obj 下用 FBX 导入建出一个 subnet，含骨骼(bone 层级)、蒙皮几何(Capture/Deform)"
            "与关键帧动画——可直接在视口播放。通常紧跟 meshy_rig / meshy_animate 之后调用，"
            "用其返回的 fbx_path。每个动作 clip 各调用一次（会各建一个独立 subnet）。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "fbx_path": {"type": "string", "description": "本地 FBX 文件路径（绑定或动画产出）"},
                "name": {"type": "string", "description": "可选：新建 subnet 的名字（如动作名）"},
            },
            "required": ["fbx_path"],
        },
    },
}

_EXPORT_GLB = {
    "type": "function",
    "function": {
        "name": "export_node_to_glb",
        "description": (
            "把 Houdini 里某个 SOP/OBJ 节点的几何导出成 glb 到本地缓存(免费、本地)。"
            "主要用于把场景里已有的几何喂给 meshy_retexture 重打材质。返回导出的 glb 本地路径。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "node_path": {"type": "string",
                              "description": "要导出的节点绝对路径(如 /obj/geo1/OUT 或 /obj/geo1)"},
            },
            "required": ["node_path"],
        },
    },
}

# ---- 汇总 ----

# 【已移除 meshy_text_to_3d / meshy_concept_to_3d（画廊）】
# 文字→3D 统一走：meshy_text_to_image → agent 自看自选 → meshy_image_to_3d。
MESHY_TOOLS = [_IMAGE_TO_3D, _MULTI_IMAGE_TO_3D, _TEXT_TO_IMAGE, _IMAGE_TO_IMAGE,
               _RETEXTURE, _REMESH, _RIG, _SEARCH_ANIM, _ANIMATE,
               _BALANCE, _TASK_STATUS, _IMPORT_ASSET, _IMPORT_RIGGED, _EXPORT_GLB]

# 在 app 侧后台线程执行（调用 Meshy API，绝不进 Houdini/bridge）
NETWORK_TOOLS = frozenset({
    "meshy_image_to_3d", "meshy_multi_image_to_3d", "meshy_text_to_image",
    "meshy_image_to_image", "meshy_retexture",
    "meshy_remesh", "meshy_rig", "meshy_animate", "meshy_balance",
})

# 纯本地、免费、瞬时返回（不联网、不烧 credits、不弹进度卡）。controller 直接内联处理。
LOCAL_TOOLS = frozenset({"meshy_search_animations"})

# 生成图结果会作为视觉输入回传给 agent（agent 自己看图、自己决策）。
# 不再是人在环画廊工具——画廊已移除，全链路 agent 自主。
VISION_RETURN_TOOLS = frozenset({"meshy_text_to_image", "meshy_image_to_image"})

# 在 Houdini 主线程执行（hou.*）
HOUDINI_TOOLS = frozenset({"import_3d_asset", "import_rigged_character", "export_node_to_glb"})

# 【确认门已移除】用户拍板：Meshy 全链路不弹确认卡，agent 自主执行。
# credits 预估改由工具结果文本自带（"消耗 credits: N"）。
CONFIRM_TOOLS = frozenset()

# 会修改场景（导入会建节点）→ 需 undo 分组 + 节点变更快照
MUTATING_TOOLS = frozenset({"import_3d_asset", "import_rigged_character"})

ALL_TOOL_NAMES = frozenset(
    t["function"]["name"] for t in MESHY_TOOLS)
