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
        "约束、材质槽、自定义属性、动画（action、帧范围）。",
        {"object": {"type": "string"}}, ["object"]),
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
    _fn("blender_get_data", "数据块详情：属性值；材质 / 世界 / 节点组给出整张节点图（节点名、类型、未连接输入的值、关键设置、连线），"
        "节点组还给接口（输入输出）。改节点前先用它看清现状。",
        {"kind": {"type": "string", "enum": _KINDS}, "name": {"type": "string"}}, ["kind", "name"]),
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
    _fn("blender_render", "用场景设置渲染一帧（Cycles / EEVEE / Workbench），返回图片和输出路径。渲染期间 Blender 不响应，"
        "停止按钮也要等这一帧渲完：预览时把 samples 设低（Cycles 32～128）、resolution_percentage 设 50。",
        {"engine": {"type": "string", "enum": ["CYCLES", "EEVEE", "WORKBENCH"], "description": "省略用场景当前的"},
         "samples": {"type": "integer"}, "resolution": {"type": "array", "items": {"type": "integer"}, "description": "[宽, 高]"},
         "resolution_percentage": {"type": "integer"}, "camera": {"type": "string"}, "frame": {"type": "integer"},
         "output": {"type": "string", "description": "输出图片路径（.png / .exr / .jpg），默认临时目录"}}),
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
            "blender_api_describe"}
# 能和同轮其它只读调用一起执行的（纯读取）；同一个 Blender 内仍按通道排队
PARALLEL = {"blender_status", "blender_get_state", "blender_list_objects", "blender_get_object", "blender_list_data",
            "blender_get_data", "blender_capture_view", "blender_api_search", "blender_api_describe"}
CONFIRM = _NAMES - READONLY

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
    from houdini_agent.plugins.blender import client
    if name == "blender_import_files":
        missing = [f for f in kw.get("files") or [] if not Path(str(f)).is_file()]
        if missing:
            return {"success": False, "error": "文件不存在：%s" % ", ".join(missing)}
    if name == "blender_export" and kw.get("path"):
        kw = dict(kw, path=os.path.abspath(str(kw["path"])))
    try:
        return client.call(name[len("blender_"):], kw)
    except LookupError:
        return {"success": False, "error": _NOT_CONNECTED}
    except client.BridgeBusyError as e:
        return {"success": False, "busy": True, "error": str(e)}
    except client.BridgeNoReplyError as e:
        return {"success": False, "busy": True,
                "error": "Blender 暂时没有回应（%s）。调用可能仍在执行，稍后先用只读工具确认，不要重复发起。" % e}
    except Exception as e:
        return {"success": False, "error": "Blender 连接出错：%s" % e}
