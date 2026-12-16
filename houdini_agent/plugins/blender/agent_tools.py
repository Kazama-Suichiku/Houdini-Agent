# -*- coding: utf-8 -*-
"""Blender 工具（blender_*）：经本机 Blender Bridge（Blender 启动脚本）操作正在运行的 Blender。

插件工具一律延迟加载（tool_search 里只露名字）。Blender 是右手系、Z 轴朝上，单位米（场景单位比例 1.0 时）；
rotation 为欧拉角 [x, y, z]（度）。修改类工具每次调用结束推一步撤销，用户能 Ctrl+Z。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict

from houdini_agent.plugins.blender.schema import _MODS, _OBJS, _PROPS, _ROT, _VEC, _fn

_ANIM_ON = {"type": "string", "enum": ["object", "data", "shape_keys", "material", "world", "scene"],
            "description": "关键帧挂在哪个数据块上，默认 object"}
_TREE = {"material": {"type": "string"}, "world": {"type": "string"}, "node_group": {"type": "string"},
         "object": {"type": "string", "description": "物体名：看它的几何节点修改器"},
         "modifier": {"type": "string", "description": "object 有多个几何节点修改器时指定"},
         "compositor": {"type": "boolean"},
         "path": {"type": "string", "description": "逐层进入节点组：'组节点名/组节点名'"}}
_KINDS = ["materials", "meshes", "node_groups", "images", "collections", "actions", "cameras", "lights", "worlds",
          "curves", "armatures", "textures", "scenes", "texts", "objects"]

TOOLS = [
    _fn("blender_status", "Blender 接入状态：装了哪些 Blender、哪些在运行、哪些已连上 Houdini Agent Bridge、最近打开的 .blend。"
        "连不上 Blender 时先调它，按 advice 用 blender_setup。做 Blender 里的任务前先 run_skill('blender-editor-core')。"),
    _fn("blender_setup", "让 Blender 接入 Houdini Agent。action=launch：打开 Blender（file 给 .blend 就打开它，省略开新场景），"
        "Bridge 会随 Blender 启动并连上；Blender 已开着但没连上（部署前就开着）时要用户保存后重启一次。"
        "action=deploy：立即把 Bridge 启动脚本重新部署到电脑上每个 Blender 版本（平时自动完成）。"
        "action=select：多个 Blender 在线时指定操作哪一个（port 见 blender_status）。",
        {"action": {"type": "string", "enum": ["launch", "deploy", "select"]},
         "file": {"type": "string", "description": "launch：要打开的 .blend 完整路径"},
         "blender_path": {"type": "string", "description": "blender.exe 的完整路径（自动找不到或要指定版本时）"},
         "port": {"type": "integer", "description": "select 时的实例端口"},
         "wait": {"type": "boolean", "description": "launch 后等 Bridge 连上再返回（默认 true，最多 3 分钟）"}}, ["action"]),
    _fn("blender_get_state", "Blender 当前状态：版本、打开的 .blend（是否未保存）、场景、单位、帧范围和当前帧、渲染引擎与分辨率、"
        "活动相机、当前模式、活动物体和选中的物体、视图层与集合概况、3D 视图的视角。"),
    _fn("blender_list_objects", "列出场景里的物体（名字、类型、父级、集合、位置、是否隐藏、数据块、修改器、材质；网格给点面数），"
        "可按名字 / 类型 / 集合过滤。",
        {"name_filter": {"type": "string"},
         "type": {"type": "string", "description": "MESH / CURVE / LIGHT / CAMERA / EMPTY / ARMATURE / CURVES / VOLUME / GPENCIL …"},
         "collection": {"type": "string", "description": "只列这个集合（含子集合）里的"},
         "selected_only": {"type": "boolean"}, "limit": {"type": "integer", "description": "默认 200，最多 2000"}}),
    _fn("blender_get_object", "一个物体的详情：变换（location、rotation 度、scale、dimensions）、世界包围盒、父子、集合、"
        "数据（网格点 / 边 / 面数、UV、属性、顶点组、形态键；灯光、相机、骨架参数）、修改器全部参数（几何节点修改器给节点组和输入值）、"
        "约束、材质槽、自定义属性、动画（action、帧范围）。有修改器时另给 evaluated：修改器 / 几何节点算完后的几何"
        "（网格点面数和属性、点云、曲线、实例数和实例引用），几何节点修改器带 warnings（节点报的错误和警告）。"
        "attribute 读一个计算后属性的数值（个数、每个分量的 min / max / mean、前 values 个值），用来检查几何节点的输出。",
        {"object": {"type": "string"},
         "attribute": {"type": "string", "description": "计算后的属性名，如 position、mask、instance_transform"},
         "values": {"type": "integer", "description": "attribute 返回前几个值，默认 10，最多 500"}}, ["object"]),
    _fn("blender_create_object", "创建物体：网格基本体（primitive）、空物体、灯光、相机、曲线、文字。可设名字、变换、集合、父级、材质、"
        "修改器和任意属性。不用 bpy.ops，不依赖鼠标所在的视图。",
        {"primitive": {"type": "string", "enum": ["cube", "plane", "grid", "circle", "uv_sphere", "ico_sphere", "cylinder", "cone",
                                                  "torus", "monkey"]},
         "kind": {"type": "string", "enum": ["mesh", "empty", "light", "camera", "curve", "text"],
                  "description": "默认 mesh（配合 primitive）"},
         "light_type": {"type": "string", "enum": ["POINT", "SUN", "SPOT", "AREA"]},
         "size": {"type": "number", "description": "基本体尺寸（米）：立方体 / 平面边长、球 / 圆柱 / 圆环的半径的 2 倍，默认 2"},
         "segments": {"type": "integer", "description": "球、圆柱、圆的分段数；网格平面的细分数"},
         "name": {"type": "string"}, "location": _VEC, "rotation": _ROT, "scale": {"description": "统一缩放或 [x,y,z]"},
         "collection": {"type": "string", "description": "放进的集合（没有就新建在场景集合下），默认活动集合"},
         "parent": {"type": "string"}, "material": {"type": "string", "description": "材质名（不存在就新建一个 Principled 材质）"},
         "text": {"type": "string", "description": "kind=text 时的文字"},
         "add_modifiers": _MODS, "properties": _PROPS}),
    _fn("blender_modify_objects", "修改一个或多个物体：location / offset / rotation / scale、name、parent（空串清除，保持世界变换）、"
        "hide（视图和渲染都隐藏）、collection（移到该集合）、material（所有槽换成这个材质，没有槽就加一个）、"
        "add_modifiers / remove_modifiers、properties 设任意属性。单个属性失败不影响其它，失败的在 property_errors 里。可撤销。",
        {"objects": _OBJS, "location": _VEC, "offset": _VEC, "rotation": _ROT, "scale": {"description": "统一缩放或 [x,y,z]"},
         "name": {"type": "string"}, "parent": {"type": "string"}, "hide": {"type": "boolean"},
         "collection": {"type": "string"}, "material": {"type": "string"},
         "add_modifiers": _MODS, "remove_modifiers": {"type": "array", "items": {"type": "string"}, "description": "修改器名"},
         "properties": _PROPS}, ["objects"]),
    _fn("blender_delete_objects", "删除物体（children=true 连同子物体，否则子物体保留并保持世界变换）。可撤销。",
        {"objects": _OBJS, "children": {"type": "boolean"}}, ["objects"]),
    _fn("blender_select_objects", "选中物体并设活动物体（第一个），focus=true（默认）时 3D 视图框住它们。",
        {"objects": _OBJS, "focus": {"type": "boolean"}}, ["objects"]),
    _fn("blender_list_data", "列出某类数据块（名字、用户数、伪用户，以及图片尺寸和路径、节点组类型、集合物体数等）。",
        {"kind": {"type": "string", "enum": _KINDS}, "name_filter": {"type": "string"},
         "limit": {"type": "integer", "description": "默认 200"}}, ["kind"]),
    _fn("blender_get_data", "数据块详情：属性值、用户数；集合给物体和子集合。材质 / 世界 / 节点组的节点图用 blender_node_graph 看。",
        {"kind": {"type": "string", "enum": _KINDS}, "name": {"type": "string"}}, ["kind", "name"]),
    _fn("blender_get_animation", "读动画：场景帧范围和 fps；给 object 列出它（以及它的数据块、形态键）当前动作的曲线："
        "属性路径、分量、关键帧数、帧范围、插值、曲线修改器（如 CYCLES），前 keys 个关键帧 [帧, 值]（旋转换成度），"
        "还有 NLA 轨道和驱动器。不给 object 列出场景里有动画的物体。骨架的骨骼曲线路径形如 pose.bones[\"手\"].rotation_quaternion，"
        "用 path 只看包含这段文字的曲线。",
        {"object": {"type": "string"}, "on": _ANIM_ON, "material": {"type": "string"},
         "path": {"type": "string", "description": "只看路径里包含它的曲线"},
         "keys": {"type": "integer", "description": "每条曲线返回前几个关键帧，默认 20，0 只给统计"}}),
    _fn("blender_animate", "改动画，一次调用推一步撤销。set：打关键帧 [{path, index?, keys:[[帧, 值], …], interpolation?, easing?}]，"
        "向量属性（location、rotation_euler、scale、颜色…）的值给列表，列表里写 null 的分量不打帧，给 index 只打这一个分量；"
        "旋转角度用度。曲线不存在时自动建动作和曲线（4.4+ 自动建槽位）。delete：[{path, index?, frames?:[起, 止]}]，"
        "不给 frames 删整条曲线。cycle：[{path?, on}] 给曲线加 / 去 CYCLES 循环（不给 path 作用于全部曲线）。"
        "action：给当前动作改名。scene：{frame_start, frame_end, frame_current, fps} 改场景帧范围。"
        "on 指定关键帧挂在哪：object（默认，变换和物体属性）/ data（灯光能量、相机焦距等，路径如 energy、lens）/ "
        "shape_keys（路径 key_blocks[\"Smile\"].value）/ material（material 给材质名，路径 nodes[\"节点\"].inputs[0].default_value）/ "
        "world / scene。复杂的绑定、约束、NLA 用 blender_execute_python。",
        {"object": {"type": "string"}, "on": _ANIM_ON, "material": {"type": "string"},
         "set": {"type": "array", "items": {"type": "object"}},
         "delete": {"type": "array", "items": {"type": "object"}},
         "cycle": {"type": "array", "items": {"type": "object"}},
         "action": {"type": "string", "description": "当前动作的新名字"},
         "scene": {"type": "object", "description": "{frame_start, frame_end, frame_current, fps}"}}),
    _fn("blender_node_graph", "看节点图：材质（material）、世界（world）、节点组（node_group）、物体上的几何节点修改器"
        "（object，可加 modifier）或合成器（compositor=true）。默认概览：节点组接口、节点列表（名字、类型、非默认设置、"
        "没连线的输入值、可用输出口）、连线、节点组节点，以及问题：输出没接、没接到输出的孤立节点、类型不兼容的连线。"
        "path='组节点名/组节点名' 逐层进入节点组；node=节点名 看单个节点的全部设置（类型、当前值、枚举可选值）和全部插口"
        "（含当前不可用的、标识符、连线）；search=关键词 过滤；大图分页（offset / limit）。改图前先看。",
        dict(_TREE, node={"type": "string"}, search={"type": "string"},
             offset={"type": "integer"}, limit={"type": "integer", "description": "一页节点数，默认 80，最多 200"})),
    _fn("blender_node_edit", "批量改节点图，一次提交：先在副本上试跑，任何一步失败原图不动，返回出错的步骤；成功后推一步撤销。"
        "返回新节点的实际名字（ids）和图里的问题（输出没接、孤立节点、不兼容连线）；几何节点改完会求值一次，"
        "用到它的修改器报的错误 / 警告放在 node_errors。目标参数同 blender_node_graph。"
        "ops 按顺序执行，节点用名字或本次新建时给的 id 引用，插口用名字、标识符或序号（同名插口按连线类型自动挑）："
        "add {type, id?, name?, label?, location?:[x,y], parent?, props?, inputs?}（type 写类名，可省前缀，如 SetPosition、"
        "TexNoise；节点组节点 type='group'、props.node_tree=组名）；"
        "set {node, props?, inputs?:{插口: 值}, name?, label?, location?, mute?, parent?}；"
        "connect {from:'节点.输出口', to:'节点.输入口'}（口可省，自动取第一个可用的）；"
        "disconnect {to:'节点.输入口'}（可加 from 只断来自它的；只给节点断开它全部输入）；delete {node} 或 {nodes:[…]}；"
        "frame {nodes:[…], label}；interface {action: add/remove/set, name, in_out: INPUT/OUTPUT, socket_type?: FLOAT/INT/"
        "BOOLEAN/VECTOR/COLOR/GEOMETRY/OBJECT/MATERIAL/…, default?, min?, max?, description?, rename?}（只有节点组有）；"
        "layout {}（按数据流自动排版）。值：颜色 [r,g,b(,a)] 线性，枚举写标识符，数据块写名字。"
        "搭几何节点 / 材质前先 run_skill('blender-geometry-nodes' / 'blender-materials')，类型和插口不确定时 blender_api_describe。",
        dict(_TREE, ops={"type": "array", "items": {"type": "object"}, "description": "操作列表，每项带 op 字段"}), ["ops"]),
    _fn("blender_bake", "用 Cycles 把材质烘焙成贴图（物体要有 UV）。channels：BASE_COLOR / METALLIC / ROUGHNESS / NORMAL / "
        "EMISSION / ALPHA / AO / COMBINED / DIFFUSE（BASE_COLOR、METALLIC、ALPHA 直接读 Principled BSDF 的输入，不受光照影响）。"
        "from_objects 给了就是高模烘低模（selected to active：从这些物体烘到 object 上，配 cage_extrusion）。"
        "贴图存到 output_dir（默认 .blend 旁的 textures/），每通道一张 <物体>_<通道>.png；默认另建一个用这些贴图的材质"
        " <物体>_baked（assign=true 时替换物体的材质）。烘焙期间 Blender 不响应，大分辨率和 AO / COMBINED 较慢："
        "2K 以上或 AO / COMBINED 用 background=true 交给后台 Blender（用当前场景的副本），完成后自动在 Blender 里建好材质并通知。"
        "先 run_skill('blender-uv-bake')。",
        {"object": {"type": "string", "description": "烘到这个物体（低模）"},
         "channels": {"type": "array", "items": {"type": "string"}, "description": "默认 [BASE_COLOR, ROUGHNESS, NORMAL]"},
         "resolution": {"type": "integer", "description": "边长像素，默认 1024"},
         "from_objects": {"type": "array", "items": {"type": "string"}, "description": "高模（可选）"},
         "cage_extrusion": {"type": "number", "description": "高模烘低模时射线起点外扩（米），默认低模包围盒对角线的 3%；有没打到高模的斑块就加大"},
         "max_ray_distance": {"type": "number"},
         "margin": {"type": "integer", "description": "UV 岛外扩像素，默认 16"},
         "samples": {"type": "integer", "description": "默认：颜色类通道 1，AO / DIFFUSE 64，COMBINED 128"},
         "lit": {"type": "boolean", "description": "DIFFUSE 通道：true 连光照一起烘，默认只烘颜色"},
         "uv_map": {"type": "string"}, "normal_space": {"type": "string", "enum": ["TANGENT", "OBJECT"]},
         "format": {"type": "string", "enum": ["png", "exr", "tif", "jpg"]},
         "output_dir": {"type": "string"},
         "make_material": {"type": "boolean", "description": "默认 true"},
         "assign": {"type": "boolean", "description": "把 <物体>_baked 材质换到物体上，默认 false"},
         "background": {"type": "boolean"}}, ["object"]),
    _fn("blender_list_checkpoints", "列出当前 .blend 的检查点：每轮第一次改 Blender 场景前自动存的整场景快照（每个文件保留最近 10 个）。"
        "改坏了要回到之前的状态时用，比一步步撤销可靠（Blender 关掉后撤销历史就没了，检查点还在）。"),
    _fn("blender_restore_checkpoint", "回滚到一个检查点：先把当前状态再存一个检查点，然后在 Blender 里打开那份快照的副本"
        "（当前未保存的改动会被替换，但已存进新检查点）。原 .blend 文件不会被改动，确认后用 blender_save(path=原路径) 存回。",
        {"checkpoint_id": {"type": "string"}}, ["checkpoint_id"]),
    _fn("blender_transfer", "在 Blender 和 Houdini / UE / Unity / Meshy 资产库之间直接搬资产（相关软件要连着）。"
        "direction=houdini_to_blender：把 Houdini 节点（SOP 或 OBJ 节点路径）的几何导出再导入 Blender，放进集合 collection"
        "（默认 From_Houdini）；format=glb（默认，带 UV、法线、Principled 材质和贴图）/ fbx（骨骼和蒙皮）/ abc（动画缓存，"
        "带 frame_range）/ usd（LOP 节点给 USD 舞台）。"
        "direction=blender_to_houdini：把 Blender 物体导出，在 Houdini /obj 下建一个 geo 节点读进来（glb 用 glTF SOP，"
        "abc 用 Alembic SOP，usd 用 USD Import SOP）。两边坐标系由导出导入器换算（Houdini Y 朝上、Blender Z 朝上，单位都是米）。"
        "direction=blender_to_ue / blender_to_unity：用实测过的 FBX 设置导出 objects（省略为整个场景），再调 ue_import_files / "
        "unity_import_files 导入到 destination（引擎里的文件夹，默认各自的 Imported），轴向、单位、缩放都已换算；"
        "改过的物体再传一次会更新同名资产（覆盖）。"
        "direction=meshy_to_blender：把 Meshy 资产库里的模型（meshy_id）下载成 GLB 导入 Blender（集合默认 From_Meshy）。"
        "中间文件留在 keep_dir（默认 App 缓存）。",
        {"direction": {"type": "string", "enum": ["houdini_to_blender", "blender_to_houdini", "blender_to_ue",
                                                  "blender_to_unity", "meshy_to_blender"]},
         "meshy_id": {"type": "string", "description": "meshy_to_blender：资产库 id（meshy_library_search）"},
         "destination": {"type": "string", "description": "blender_to_ue（/Game/…）/ blender_to_unity（Assets/…）的目标文件夹"},
         "houdini_nodes": {"type": "array", "items": {"type": "string"}, "description": "houdini_to_blender：节点路径，如 /obj/rock/OUT"},
         "objects": _OBJS,
         "format": {"type": "string", "enum": ["glb", "fbx", "abc", "usd"]},
         "frame_range": {"type": "array", "items": {"type": "integer"}, "description": "abc 的 [起, 止] 帧，省略只导当前帧"},
         "collection": {"type": "string"},
         "houdini_parent": {"type": "string", "description": "blender_to_houdini：放到哪个网络下，默认 /obj"},
         "name": {"type": "string", "description": "Houdini 里 geo 节点（中文会换成字母加短哈希）/ 导给引擎的文件名；引擎默认用物体名"},
         "keep_dir": {"type": "string"}}, ["direction"]),
    _fn("blender_import_files", "导入文件：.glb / .gltf / .fbx / .obj / .usd / .usda / .usdc / .usdz / .abc / .stl / .ply。"
        "返回新建的物体。options 原样传给 Blender 的导入器（如 FBX 的 global_scale、use_custom_normals）。"
        "从 Houdini / Meshy 来的文件先 run_skill('blender-pipeline')。",
        {"files": {"type": "array", "items": {"type": "string"}, "description": "本机绝对路径"},
         "collection": {"type": "string", "description": "放进这个集合（没有就新建）"},
         "options": {"type": "object"}}, ["files"]),
    _fn("blender_export", "导出到文件，格式按扩展名：.glb / .gltf / .fbx / .obj / .usd / .usdc / .usda / .abc / .stl / .ply。"
        "objects 给了只导出这些（含子物体），否则导出整个场景。options 原样传给导出器（如 FBX 的 apply_scale_options、"
        "glTF 的 export_apply）。给游戏引擎 / Houdini 的导出先 run_skill('blender-pipeline')。",
        {"path": {"type": "string"}, "objects": _OBJS, "options": {"type": "object"}}, ["path"]),
    _fn("blender_open_file", "打开 .blend（path），或 new=true 新建空场景。当前文件有未保存改动时会拒绝，先 blender_save 或传 discard_changes=true。",
        {"path": {"type": "string"}, "new": {"type": "boolean"}, "discard_changes": {"type": "boolean"}}),
    _fn("blender_save", "保存当前 .blend；path 给了就另存为（未保存过的新文件必须给）。",
        {"path": {"type": "string"}}),
    _fn("blender_capture_view", "截图看结果：source=viewport（默认，3D 视图的视角；给 frame 时改为框住这些物体，可调 pitch / yaw / margin），"
        "source=camera（场景相机，camera 给名字，省略用活动相机，就是最终构图）。shading=solid / material / rendered 临时切换着色方式"
        "（默认用视图当前的）。返回图片。annotate=true 在图上画米制地面网格（Z=0，红线 X 轴、绿线 Y 轴）并给看得见的物体标黄色编号，"
        "编号对应返回的 annotations（n、物体名、图片像素坐标 screen、世界坐标 location）：讨论摆放、指认物体时用。",
        {"source": {"type": "string", "enum": ["viewport", "camera"]}, "camera": {"type": "string"},
         "shading": {"type": "string", "enum": ["solid", "material", "rendered", "wireframe"]},
         "annotate": {"type": "boolean"}, "max_labels": {"type": "integer", "description": "annotate 时最多标几个，默认 40"},
         "frame": {"type": "array", "items": {"type": "string"}, "description": "要框住的物体"},
         "pitch": {"type": "number", "description": "frame 时的俯角（度，默认 25）"},
         "yaw": {"type": "number", "description": "frame 时的方位角（度，默认 45，从 -Y 方向看过去为 0）"},
         "margin": {"type": "number", "description": "frame 时的留边倍数，默认 1.2"},
         "width": {"type": "integer", "description": "默认 1280"}, "height": {"type": "integer", "description": "默认 720"}}),
    _fn("blender_render", "用场景设置渲染（Cycles / EEVEE / Workbench）。默认在用户的 Blender 里渲一帧并返回图片：渲染期间 Blender "
        "不响应，停止按钮也要等这一帧渲完，预览时把 samples 设低（Cycles 32～128）、resolution_percentage 设 50。"
        "background=true：把当前场景存一份副本交给后台 Blender 渲染，立即返回 job_id，用户可以继续操作，完成后自动通知；"
        "成品、动画序列（frames）、多机位（cameras）都用后台。",
        {"engine": {"type": "string", "enum": ["CYCLES", "EEVEE", "WORKBENCH"], "description": "省略用场景当前的"},
         "samples": {"type": "integer"}, "resolution": {"type": "array", "items": {"type": "integer"}, "description": "[宽, 高]"},
         "resolution_percentage": {"type": "integer"}, "camera": {"type": "string"}, "frame": {"type": "integer"},
         "output": {"type": "string", "description": "输出图片路径（.png / .exr / .jpg），默认临时目录"},
         "background": {"type": "boolean"},
         "frames": {"type": "array", "items": {"type": "integer"}, "description": "background：[起, 止] 帧，渲成序列"},
         "frame_step": {"type": "integer"},
         "cameras": {"type": "array", "items": {"type": "string"}, "description": "background：每个相机各渲一遍"},
         "output_dir": {"type": "string", "description": "background：输出文件夹（默认 .blend 旁的 renders/），"
                                                         "序列命名 <相机>_<帧>.png"},
         "format": {"type": "string", "enum": ["png", "jpg", "exr", "tif"]}}),
    _fn("blender_execute_python", "在 Blender 里执行 Python（已 import bpy、bmesh、mathutils、numpy as np；C = bpy.context，D = bpy.data），"
        "print 输出和 _result 变量的值会返回。变量在多次调用之间保留。专用工具做不到时用。"
        "相关的查询和修改写在同一段代码里一次做完，只 print 需要核对的内容。优先用数据 API（bpy.data、bmesh）而不是 bpy.ops："
        "ops 依赖界面上下文，必要时用 with C.temp_override(window=…, area=…, region=…)。调用结束自动推一步撤销。"
        "到 timeout 或用户按停止时在下一行 Python 处中断（停不了单个很慢的 ops 调用）。",
        {"code": {"type": "string"}, "timeout": {"type": "integer", "description": "秒，默认 120"}}, ["code"]),
    _fn("blender_api_search", "在这个 Blender 里查 Python API：bpy.types 的类、属性、方法，bpy.ops 的操作符，节点类型。"
        "不确定一个类、属性、操作符或节点在这个版本里叫什么、有没有时用。",
        {"query": {"type": "string"}, "limit": {"type": "integer", "description": "默认 40"}}, ["query"]),
    _fn("blender_api_describe", "一个类型、操作符或节点的完整说明：bpy.types.X 的全部属性（类型、枚举值、默认值、范围）和方法签名；"
        "bpy.ops.mod.op 的参数；节点类型（如 GeometryNodeMeshToPoints、ShaderNodeBsdfPrincipled）的输入输出插口名、类型和默认值。",
        {"name": {"type": "string", "description": "如 Object、bpy.types.Light、bpy.ops.object.modifier_add、GeometryNodeSetPosition"},
         "member_filter": {"type": "string"}}, ["name"]),
]

_NAMES = {t["function"]["name"] for t in TOOLS}
READONLY = {"blender_status", "blender_get_state", "blender_list_objects", "blender_get_object", "blender_select_objects",
            "blender_list_data", "blender_get_data", "blender_capture_view", "blender_render", "blender_api_search",
            "blender_api_describe", "blender_node_graph", "blender_list_checkpoints", "blender_get_animation"}
# 能和同轮其它只读调用一起执行的（纯读取）；同一个 Blender 内仍按通道排队
PARALLEL = {"blender_status", "blender_get_state", "blender_list_objects", "blender_get_object", "blender_list_data",
            "blender_get_data", "blender_capture_view", "blender_api_search", "blender_api_describe", "blender_node_graph",
            "blender_list_checkpoints", "blender_get_animation"}
CONFIRM = _NAMES - READONLY
# 执行前自动存检查点的（会改场景的）
_MUTATING = {"blender_create_object", "blender_modify_objects", "blender_delete_objects", "blender_import_files",
             "blender_node_edit", "blender_bake", "blender_execute_python", "blender_transfer", "blender_animate"}

_NOT_CONNECTED = ("没有连上 Blender（没有带 Houdini Agent Bridge 的 Blender 在运行）。先调用 blender_status 看情况，"
                  "再用 blender_setup(action='launch') 打开 Blender。")


def _status() -> Dict[str, Any]:
    from houdini_agent.plugins.blender import client, setup
    blenders = setup.find_blenders()
    bridges = client.discover()
    deployed = setup.deployed_versions()
    advice = []
    if bridges:
        act = next((b for b in bridges if b.get("active")), bridges[0])
        advice.append("已连接：Blender %s（%s，端口 %s）。" % (act.get("blender", ""), act.get("file") or "未保存的新文件", act["port"]))
        rev = int(act.get("bridge_rev") or 0)
        if rev and rev != setup.BRIDGE_REV:
            advice.append("这个 Blender 里运行的 Bridge 是旧版（%d，当前 %d）：已部署新版，请用户保存后重启 Blender。" % (rev, setup.BRIDGE_REV))
        if len(bridges) > 1:
            advice.append("有 %d 个 Blender 在线，换目标用 blender_setup(action='select', port=…)。" % len(bridges))
    elif any(b["running"] for b in blenders):
        advice.append("有 Blender 在运行但没有连上：它是在部署 Bridge 之前打开的。请用户保存后重启一次 Blender"
                      "（或征得同意后保存再 blender_setup(action='launch', file=…)）。")
    elif blenders:
        advice.append("Blender 没在运行。用 blender_setup(action='launch', file=…) 打开（recent_files 里有最近的文件）。")
    else:
        advice.append("没找到 Blender。请用户安装 Blender 4.2 或更新版本（或给出 blender.exe 路径：blender_setup(action='deploy', blender_path=…)）。")
    old = [b["version"] for b in blenders if b.get("version") and not setup.supported(b["version"])]
    if old:
        advice.append("这些 Blender 版本太旧，不支持（需要 4.2 及以上）：%s。" % ", ".join(sorted(set(old))))
    return {"success": True, "result": {
        "blenders": blenders, "deployed_to": deployed,
        "connected": [{k: b.get(k) for k in ("port", "pid", "blender", "file", "dirty", "active", "bridge_rev", "busy")}
                      for b in bridges],
        "recent_files": setup.recent_files(),
        "advice": " ".join(advice)}}


def _setup(kw, ctx=None) -> Dict[str, Any]:
    from houdini_agent.plugins.blender import client, setup
    action = str(kw.get("action") or "")
    exe = str(kw.get("blender_path") or "").strip()
    if action == "deploy":
        return setup.deploy(exe)
    if action == "select":
        port = int(kw.get("port") or 0)
        if not any(b["port"] == port for b in client.discover()):
            return {"success": False, "error": "端口 %s 上没有 Blender（用 blender_status 查看）" % port}
        client.select(port)
        return {"success": True, "result": "之后的 blender_* 工具操作端口 %d 上的 Blender。" % port}
    if action == "launch":
        f = str(kw.get("file") or "").strip()
        if f and not Path(f).is_file():
            return {"success": False, "error": "文件不存在：%s" % f}
        prog = getattr(ctx, "app_tool_progress", None)
        stop = getattr(ctx, "app_stop_requested", None)
        return setup.launch_and_wait(f, exe, wait=kw.get("wait", True),
                                     progress=(lambda t: prog("blender_setup", t)) if prog else None, should_stop=stop)
    return {"success": False, "error": "未知 action：%s（launch / deploy / select）" % action}


def on_stop() -> None:
    from houdini_agent.plugins.blender import client
    for reg in client.registrations():
        try:
            client.BridgeClient(port=int(reg.get("port") or 0)).request("stop", timeout=2.0)
        except Exception:
            pass


def handle(ctx, name: str, kw: dict):
    if name not in _NAMES:
        return None
    kw = kw or {}
    if name == "blender_status":
        return _status()
    if name == "blender_setup":
        return _setup(kw, ctx)
    from houdini_agent.plugins.blender import checkpoints, client, jobs
    try:
        inst = client.active()
    except Exception:
        inst = None
    if inst is None:
        return {"success": False, "error": _NOT_CONNECTED}
    call = lambda tool, args: _call(client, tool, args)  # noqa: E731
    if name == "blender_list_checkpoints":
        return {"success": True, "result": checkpoints.list_text(inst)}
    if name == "blender_restore_checkpoint":
        return checkpoints.restore(call, inst, kw.get("checkpoint_id"))
    if name in ("blender_render", "blender_bake") and kw.get("background"):
        if name == "blender_bake":
            checkpoints.auto(ctx, call, inst, name)
        return jobs.start(ctx, call, inst, name[len("blender_"):], kw)
    if name in _MUTATING and not (name == "blender_transfer" and str(kw.get("direction") or "").startswith("blender_to_")):
        checkpoints.auto(ctx, call, inst, name)
    if name == "blender_open_file" and kw.get("discard_changes") and inst.get("dirty"):
        pre = checkpoints.save(call, inst, name, "打开别的文件前未保存的改动")
        if not pre.get("success"):
            return {"success": False, "error": "当前文件有未保存的改动，存检查点失败，已中止打开：%s" % pre.get("error")}
    if name == "blender_transfer":
        from houdini_agent.plugins.blender import transfer
        return transfer.run(ctx, kw, call)
    if name == "blender_import_files":
        missing = [f for f in kw.get("files") or [] if not Path(str(f)).is_file()]
        if missing:
            return {"success": False, "error": "文件不存在：%s" % ", ".join(missing)}
    if name == "blender_export" and kw.get("path"):
        kw = dict(kw, path=os.path.abspath(str(kw["path"])))
    return _call(client, name[len("blender_"):], kw)


def _call(client, tool, kw):
    try:
        return client.call(tool, kw)
    except LookupError:
        return {"success": False, "error": _NOT_CONNECTED}
    except client.BridgeBusyError as e:
        return {"success": False, "busy": True, "error": str(e)}
    except client.BridgeNoReplyError as e:
        return {"success": False, "busy": True,
                "error": "Blender 暂时没有回应（%s）。调用可能仍在执行，稍后先用只读工具确认，不要重复发起。" % e}
    except Exception as e:
        return {"success": False, "error": "Blender 连接出错：%s" % e}
