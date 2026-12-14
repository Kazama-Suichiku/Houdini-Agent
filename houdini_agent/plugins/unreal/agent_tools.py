# -*- coding: utf-8 -*-
"""Unreal Engine 工具（ue_*）：经本机 UE Bridge 像操作 Houdini 一样操作 UE 编辑器。

插件工具一律延迟加载（tool_search 里只露名字），不用 UE 的会话不占提示词。
坐标单位是 UE 的厘米，Z 轴朝上；rotation 为 [pitch, yaw, roll]（度）。
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Dict, Optional


def _fn(name, desc, props=None, required=()):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props or {}, "required": list(required)}}}


_ACTORS = {"type": "array", "items": {"type": "string"},
           "description": "actor 的 label（大纲里显示的名字）、内部名或完整路径"}
_VEC = {"type": "array", "items": {"type": "number"}, "description": "[x, y, z]，单位厘米（UE 是 Z 轴朝上）"}
_ROT = {"type": "array", "items": {"type": "number"}, "description": "[pitch, yaw, roll]，单位度"}
# Houdini Agent 辅助插件（C++，launch 时自动带上）补的、UE Python 做不到的操作，及各自的 skill
_HELPER_FEATURES = ("unreal.HoudiniAgentLandscapeLibrary 新建地形、绘制层、导入高度 / 权重文件、地形样条（道路、小径）"
                    "（ue-landscape）；unreal.HoudiniAgentEditorLibrary 把 actor 做成 Level Instance / Packed Level Actor"
                    "（ue-world）、读帧时间 / GPU / draw call 统计并关掉后台降频（ue-lighting-render）、给 PCG 图加用户参数（ue-pcg）、"
                    "删除 actor 前存档（改动列表里的删除才能撤销）；"
                    "unreal.HoudiniAgentBlueprintLibrary 往蓝图图表里加事件 / 函数调用 / 变量节点、连线、设引脚默认值、"
                    "改节点属性、编译并拿到错误信息（ue-blueprint）；"
                    "unreal.HoudiniAgentWidgetLibrary 改 UMG 控件蓝图的控件树（增删移改名、属性和槽位、绑事件）并渲染截图"
                    "（ue_widget_* 工具用的就是它，ue-umg）；"
                    "unreal.HoudiniAgentAnimGraphLibrary 在动画蓝图里建状态机、状态、带条件的转换和动画节点（ue-animation）；"
                    "unreal.HoudiniAgentNiagaraLibrary 列出 / 增删 / 改 Niagara 系统的用户参数，给组件设枚举 / 对象类型的覆盖值，"
                    "增删发射器和模块、设模块输入、改渲染器、编译，读出 Niagara 编辑器栈里的问题（错误 / 警告）并应用它给的修复（ue-niagara）；"
                    "unreal.HoudiniAgentMaterialLibrary 读出材质 / 材质函数的完整节点图（全部节点、连线、属性）、"
                    "改任意节点属性、把一组节点收成材质函数、整图快照与回滚、拿着色器编译错误（ue_material_* 工具用的就是它，ue-materials）；"
                    "unreal.HoudiniAgentCodeLibrary 查原生类所在模块与 include 路径、Live Coding（ue_cpp_* 工具用的就是它，ue-cpp）。")

_MAT_ASSET = {"type": "string", "description": "材质或材质函数的资产路径，如 /Game/M/M_Rock"}
_MAT_PATH = {"type": "string", "description": "进入材质函数：函数调用节点名，多层用 / 分隔（相当于进入 subnet）"}
_BP_ASSET = {"type": "string", "description": "蓝图资产路径，如 /Game/BP/BP_Door（动画蓝图、控件蓝图也行）"}
_WBP_ASSET = {"type": "string", "description": "控件蓝图（Widget Blueprint）资产路径，如 /Game/UI/WBP_MainMenu"}
_BP_GRAPH = {"type": "string", "description": "图路径：EventGraph（默认）、函数名、宏名，折叠图用 / 接在所在图后面"}

_VIEWS = ("lit", "unlit", "basecolor", "normal", "roughness", "metallic", "specular", "ao", "depth", "shadingmodel")
_CAM_PROPS = {
    "width": {"type": "integer"}, "height": {"type": "integer"},
    "pie": {"type": "boolean", "description": "截 PIE 里玩家相机看到的游戏画面（PIE 运行时；ue_play 开始）"},
    "camera": {"type": "string", "description": "相机 actor 的 label / 名字"},
    "frame": {"type": "array", "items": {"type": "string"}, "description": "要框住的 actor（label / 名字 / 路径）"},
    "pitch": {"type": "number", "description": "frame 时的俯仰角（度，负数为俯视）"},
    "yaw": {"type": "number", "description": "frame 时的朝向（度）"},
    "margin": {"type": "number", "description": "frame 时的留边倍数"}}
_RENDER_PROPS = {
    "hide": {"type": "array", "items": {"type": "string"},
             "description": "这次捕获里关掉的渲染功能：fog、atmosphere、clouds、sky、post、bloom、exposure、tonemap、translucency、"
                            "foliage、landscape、shadows、particles、decals、skylight、gi、reflections、ao、lights、directional、"
                            "nanite、skeletal、staticmesh，或引擎显示标志名（如 Bloom、VolumetricFog）"},
    "only": {"type": "array", "items": {"type": "string"}, "description": "只渲染这些 actor"},
    "hidden_actors": {"type": "array", "items": {"type": "string"}, "description": "不渲染这些 actor"}}
_VIEW_PROP = {"type": "string", "enum": list(_VIEWS),
              "description": "lit 正常画面（默认）；unlit 去掉光照只看材质颜色；其余是 GBuffer 图层原值："
                             "normal 按 n*0.5+0.5 显示，depth 按 log2(厘米)/20 显示，roughness / metallic / specular / ao 为灰度"}

TOOLS = [
    _fn("ue_status", "UE 接入状态：本机装了哪些 UE、哪些编辑器正在运行、哪些已连上 Houdini Agent Bridge、"
        "UE_PYTHONPATH 是否已配置。连不上 UE 时先调它，按 advice 用 ue_setup。"
        "做 UE 里的任务前先 run_skill('ue-editor-core')（UE Python 的基础约定与已弃用接口）。"
        "result.debug 给出工程日志、崩溃报告、本机引擎源码目录：UE 出错、崩溃、行为异常时 run_skill('ue-debug')，"
        "从源码层面找原因。"),
    _fn("ue_setup", "让 UE 接入 Houdini Agent。action=launch：用合适的引擎打开工程（只给这个进程加载 Bridge）；"
        "工程路径不知道时先看 ue_status 的 recent_projects（最近打开过的工程），不要在磁盘上搜。"
        "action=list_templates：列出引擎自带的纯蓝图工程模板；action=create_project：从模板新建工程"
        "（name、location，默认 template=TP_BlankBP 空白，launch=true 时建好直接打开）；"
        "action=install_helper：把 Houdini Agent 辅助插件（新建地形、绘制层、导入高度 / 权重）复制到当前工程的 Plugins 目录，"
        "UE 重启后生效——会改用户工程，先征得同意；由 Agent 打开的 UE 会自动带上，不需要装。"
        "action=install_env：把 Bridge 写进当前用户的 UE_PYTHONPATH，之后从 Epic 启动器或双击工程打开的 UE 都会自动加载"
        "（已开的启动器要重开一次）；action=select：多个 UE 编辑器时指定要操作哪一个（port 见 ue_status）。",
        {"action": {"type": "string", "enum": ["launch", "list_templates", "create_project", "install_helper", "install_env", "select"]},
         "project": {"type": "string", "description": "launch 时的 .uproject 完整路径；省略则只打开引擎"},
         "engine_version": {"type": "string", "description": "引擎版本（如 5.7）。launch 默认按工程的 EngineAssociation；"
                                                             "list_templates / create_project 默认最新版"},
         "name": {"type": "string", "description": "create_project：工程名（字母开头，字母数字下划线，最多 20 个字符）"},
         "location": {"type": "string", "description": "create_project：放工程的目录（工程建在 location/name 下），"
                                                       "默认 文档/Unreal Projects"},
         "template": {"type": "string", "description": "create_project：模板名（list_templates 里的 template，如 TP_ThirdPersonBP）"},
         "variant": {"type": "string", "description": "create_project：模板变体（如第三人称的 Combat），可省略"},
         "launch": {"type": "boolean", "description": "create_project 后直接打开（默认 true）"},
         "port": {"type": "integer", "description": "select 时的实例端口"},
         "wait": {"type": "boolean", "description": "打开后等编辑器连上再返回（默认 true，最多约 4 分钟）"}}, ["action"]),
    _fn("ue_list_plugins", "列出 UE 插件（引擎自带与工程里的）：名字、显示名、类别、说明、当前工程是否启用、是否实验性。"
        "按关键词过滤；用 ue_api_search 找不到某个功能的类时，先看是不是对应插件没开（如 PCG、GeometryScripting、Water）。",
        {"query": {"type": "string", "description": "关键词，匹配名字 / 显示名 / 类别 / 说明"},
         "enabled_only": {"type": "boolean"}, "limit": {"type": "integer", "description": "默认 40"}}),
    _fn("ue_set_plugins", "启用 / 禁用当前 UE 工程的插件：改工程 .uproject 的 Plugins 列表（和编辑器「插件」窗口勾选一样），"
        "插件要重启编辑器才生效。restart=true（默认）时先保存、关闭编辑器、用同一工程重新打开并等它连回来；"
        "有未保存的未命名关卡时不会自动重启。工程自带且带 C++ 代码、还没编译的插件需要先编译工程。",
        {"enable": {"type": "array", "items": {"type": "string"}, "description": "要启用的插件名（ue_list_plugins 里的 name）"},
         "disable": {"type": "array", "items": {"type": "string"}},
         "restart": {"type": "boolean", "description": "改完后重启编辑器使其生效，默认 true"},
         "project": {"type": "string", "description": "没有连着的 UE 时，直接给 .uproject 路径（只改文件，不重启）"}}),
    _fn("ue_get_editor_state", "UE 编辑器当前状态：引擎版本、工程、当前关卡、actor 数、选中的 actor、是否在 PIE、视口相机、未保存的包；"
        "World Partition 关卡另给全部 / 未加载的 actor 数。"),
    _fn("ue_list_actors", "列出当前关卡的 actor（label、类、位置、大纲文件夹），可按类名 / 名字 / 文件夹过滤。"
        "World Partition 关卡里编辑器只加载视口附近的 actor：结果另报 unloaded_count，include_unloaded=true 时列出它们"
        "（loaded=false）；按名字查看 / 修改 / 删除未加载的 actor 时会自动加载它。",
        {"class_filter": {"type": "string", "description": "类名包含此文本，如 StaticMeshActor、Light"},
         "name_filter": {"type": "string"}, "folder": {"type": "string", "description": "大纲文件夹前缀"},
         "selected_only": {"type": "boolean"}, "include_unloaded": {"type": "boolean", "description": "World Partition：也列出未加载的 actor"},
         "limit": {"type": "integer", "description": "默认 200，最多 500"}}),
    _fn("ue_get_actor", "一个 actor 的详情：变换、包围盒、组件（静态网格与材质），以及 properties 里点名的属性值。",
        {"actor": {"type": "string"}, "properties": {"type": "array", "items": {"type": "string"},
                                                      "description": "要读的属性名（snake_case，如 mobility、intensity）"}},
        ["actor"]),
    _fn("ue_spawn_actor", "在当前关卡生成 actor：给 asset_path（静态网格 / 蓝图等资产）或 class_name（如 PointLight、"
        "DirectionalLight、CameraActor、/Game/BP/BP_X.BP_X_C）。可设位置、旋转、缩放、label、大纲文件夹和属性。",
        {"asset_path": {"type": "string", "description": "如 /Game/Props/SM_Rock.SM_Rock"},
         "class_name": {"type": "string"}, "location": _VEC, "rotation": _ROT,
         "scale": {"description": "统一缩放（数字）或 [x, y, z]"}, "label": {"type": "string"},
         "folder": {"type": "string"}, "properties": {"type": "object", "description": "属性名 → 值；actor 上没有的会设到根组件"}}),
    _fn("ue_modify_actors", "修改一个或多个 actor：location / offset（相对移动）/ rotation / scale / label / folder / hidden，"
        "properties 设 actor（或根组件）属性，component_properties 按组件名设组件属性（组件名见 ue_get_actor）。"
        "单个属性失败不影响其它，失败的在 property_errors 里。",
        {"actors": _ACTORS, "location": _VEC, "offset": _VEC, "rotation": _ROT,
         "scale": {"description": "统一缩放（数字）或 [x, y, z]"}, "label": {"type": "string"},
         "folder": {"type": "string"}, "hidden": {"type": "boolean"},
         "properties": {"type": "object"}, "component_properties": {"type": "object",
                                                                       "description": "{组件名: {属性: 值}}"}},
        ["actors"]),
    _fn("ue_delete_actors", "删除 actor。删除前把 actor 存了一份，用户可以在改动列表里撤销（需要辅助插件；不进 UE 自己的撤销栈）。",
        {"actors": _ACTORS}, ["actors"]),
    _fn("ue_select_actors", "在编辑器里选中 actor，focus=true（默认）时视口对准它们。",
        {"actors": _ACTORS, "focus": {"type": "boolean"}}, ["actors"]),
    _fn("ue_list_assets", "列出内容浏览器里的资产（路径与类），可按类名 / 名字过滤。",
        {"path": {"type": "string", "description": "默认 /Game"}, "class_filter": {"type": "string"},
         "name_filter": {"type": "string"}, "recursive": {"type": "boolean"}, "limit": {"type": "integer"}}),
    _fn("ue_get_asset", "资产详情：静态网格（LOD、三角形数、包围盒、材质槽、Nanite）、贴图（尺寸、sRGB、压缩）、"
        "材质实例（父材质与参数），以及 properties 点名的属性。",
        {"asset_path": {"type": "string"}, "properties": {"type": "array", "items": {"type": "string"}}},
        ["asset_path"]),
    _fn("ue_import_files", "把本机文件导入 UE（FBX / OBJ / glTF / 贴图等），自动导入不弹对话框。"
        "Houdini 导出的文件直接给完整路径。",
        {"files": {"type": "array", "items": {"type": "string"}},
         "destination": {"type": "string", "description": "内容浏览器路径，默认 /Game/Imported"},
         "replace": {"type": "boolean", "description": "覆盖同名资产，默认 true"},
         "save": {"type": "boolean", "description": "导入后保存资产，默认 true"}}, ["files"]),
    _fn("ue_open_level", "打开关卡（如 /Game/Maps/Forest）。", {"level_path": {"type": "string"}}, ["level_path"]),
    _fn("ue_save", "保存：默认保存全部未保存的关卡与资产；current_level_only=true 只存当前关卡。"
        "当前是未命名关卡（/Temp/Untitled_*）时给 level_path=/Game/Maps/名字 把它存成关卡（不给的话保存会弹另存为对话框，所以会被拒绝）。"
        "World Partition 关卡里地形有改动时，先用辅助插件加载地形全部分块、合并后一起保存（只存加载着的分块会让下次打开关卡时 UE 修补分块而崩溃）。",
        {"current_level_only": {"type": "boolean"}, "level_path": {"type": "string"}}),
    _fn("ue_run_console_command", "执行 UE 控制台命令（如 stat fps、r.ScreenPercentage 50）。会弄崩或卡死编辑器的调试命令"
        "（FreezeRendering、debug crash / assert / hang、gpucrash 等）和退出编辑器的命令会被拒绝。",
        {"command": {"type": "string"}}, ["command"]),
    _fn("ue_read_log", "读 UE 工程的输出日志（和编辑器 Output Log 同一份，Saved/Logs/<工程>.log）。默认 mode=new：只给上次读之后的新内容"
        "（这次会话第一次读给从编辑器启动开始的全部），所以做一步操作后读一次就能看到它打了什么日志。"
        "level=error / warning 只看错误 / 警告及以上；categories 按日志类别过滤（如 LogBlueprint、LogNiagara、LogPython、"
        "LogScript、LogPlayLevel）；pattern / exclude 用正则筛选。结果另给这段时间的错误数、警告数。"
        "直接读文件：UE 卡住、崩溃或已关闭时也能读（给 project 路径）。排查错误、PIE 玩法、编译、导入问题时用。",
        {"mode": {"type": "string", "enum": ["new", "all"]},
         "level": {"type": "string", "enum": ["all", "error", "warning", "display", "log", "verbose"]},
         "categories": {"type": "array", "items": {"type": "string"}},
         "pattern": {"type": "string", "description": "正则，匹配「类别: 内容」"},
         "exclude": {"type": "string", "description": "正则，排除匹配的条目"},
         "limit": {"type": "integer", "description": "最多返回多少条（取最后的），默认 200，最多 1000"},
         "project": {"type": "string", "description": "没有连着的 UE 时给 .uproject 路径"}}),
    _fn("ue_play", "在编辑器里运行游戏（PIE）。action=start 开始（mode=play 以玩家身份玩，默认；simulate 只跑模拟、不附身玩家），"
        "stop 结束，status 看是否在运行、游戏时间、玩家 pawn 的位置 / 朝向 / 速度。"
        "检查玩法（角色、输入、AI、物理、蓝图逻辑）：start → ue_capture_viewport(pie=true) 看画面 → ue_read_log 看日志和报错"
        "（LogBlueprint 运行时错误、LogScript 访问空引用）→ stop。PIE 里的改动结束后都会丢掉；PIE 运行时不要改关卡。",
        {"action": {"type": "string", "enum": ["start", "stop", "status"]},
         "mode": {"type": "string", "enum": ["play", "simulate"]}}, ["action"]),
    _fn("ue_capture_viewport", "截取 UE 画面并作为图片返回，用来检查结果。默认截当前关卡视口；"
        "camera=相机 actor（CameraActor / CineCameraActor 的 label）时截它的视角；"
        "frame=[actor…] 时从能框住这些 actor 的位置拍（pitch / yaw 指定角度，默认沿用当前视口的方向；margin 留边，默认 1.3）。"
        "排查渲染问题（颜色 / 亮度 / 质感不对、黑块、闪烁、看不见）：view 看单个 GBuffer 图层，hide 关掉某类渲染功能做排除，"
        "only / hidden_actors 只渲染或不渲染指定 actor，配合 ue_probe_pixel 读数值、反查材质——先 run_skill('ue-render-debug')。"
        "annotate=true：图上画世界网格（画在画面中心看到的地面高度上，标出坐标，单位米）并给看得见的 actor 标黄色编号，"
        "result.annotations 给出编号 → actor 的 label / 类 / 位置 / 像素位置——要在画面里认出、指认或摆放东西时用。"
        "result.camera 是这张图的相机；某个像素是什么、在世界哪里用 ue_probe_pixel（同样的相机参数）。"
        "pie=true 截 PIE 运行时玩家看到的画面（检查玩法时用）。"
        "都用临时的场景捕获离屏渲染：不改动用户的编辑器视口，UE 窗口在后台也能截。",
        dict(_CAM_PROPS, **_RENDER_PROPS, **{"view": _VIEW_PROP,
                                             "annotate": {"type": "boolean", "description": "画世界网格并给 actor 标编号"}})),
    _fn("ue_probe_pixel", "读画面上一个像素：各 GBuffer 图层的数值（lit 显示色、unlit、basecolor、normal、roughness、metallic、"
        "specular、ao、depth 厘米、shadingmodel），并从相机穿过这个像素打射线，返回命中的 actor、组件、静态网格、材质槽、"
        "材质实例链与各级参数值、基础材质的混合模式 / 着色模型 / 用到的贴图。用来回答“这块为什么是这个颜色 / 这么亮 / 这么糙”。"
        "相机参数与 ue_capture_viewport 相同；x / y 按 width × height（默认 1280×720）的截图像素给，或用 u / v（0~1）。"
        "射线只打得到有碰撞的物体（植被、粒子、半透明常常没有碰撞）。",
        dict(_CAM_PROPS, **_RENDER_PROPS, **{
            "x": {"type": "number"}, "y": {"type": "number"},
            "u": {"type": "number", "description": "0~1，从左到右"}, "v": {"type": "number", "description": "0~1，从上到下"},
            "views": {"type": "array", "items": {"type": "string", "enum": list(_VIEWS)}, "description": "只读这些图层，默认全部"}})),
    _fn("ue_material_graph", "看材质 / 材质函数的节点图（像 Houdini 里看节点网络）。默认概览：材质设置、材质输出接自哪个节点、"
        "用到的材质函数（函数调用节点相当于 subnet）、参数名、注释框、没接到输出的孤立节点，以及节点列表"
        "（类、标题、非默认属性、输入口 ← 来源节点.输出口、没连的输入口；大图分页）。"
        "path='调用节点名/调用节点名' 逐层进入材质函数看里面；node=节点名 看单个节点全部属性（类型、当前值的 UE 文本写法、枚举可选值）；"
        "search=关键词 按名字 / 类 / 标题 / 属性值找节点；selected=true 读用户在材质编辑器里选中的节点。"
        "材质实例没有节点图（看父材质）。改材质前先 run_skill('ue-materials')。需要辅助插件 1.6。",
        {"asset": _MAT_ASSET, "path": _MAT_PATH,
         "node": {"type": "string", "description": "节点名，如 MaterialExpressionMultiply_3"},
         "search": {"type": "string", "description": "空格分隔的关键词，须同时命中"},
         "selected": {"type": "boolean"},
         "offset": {"type": "integer"}, "limit": {"type": "integer", "description": "一页节点数，默认 80，最多 200"}}, ["asset"]),
    _fn("ue_material_edit", "批量改材质 / 材质函数的节点图，一次提交：任何一步失败整体撤回，图不变。"
        "每轮第一次改一个资产前自动留检查点（ue_material_restore 回滚）。改完自动重编，返回编译错误（带出错节点名）、"
        "孤立节点、没用上的参数、指令数；改材质函数时还返回用到它的材质。save=true 且没有编译错误才保存。"
        "层级用材质函数组织（相当于 Houdini 的 subnet）：collapse 把一组节点收成新的材质函数并在原处放调用节点，"
        "call 调用现成的材质函数（先用 ue_material_node_types 找，引擎函数库优先复用）；注释框只做辅助分组。"
        "ops 每项一个操作，节点用节点名或本次新建时给的 id 引用："
        "add {class, id?, x, y, props?}；call {function, id?, x, y}；set {node, props}（值写 UE 文本，同 ue_material_graph node 详情）；"
        "connect {from, from_output?, to, to_input} 或 {from, from_output?, to_property: BaseColor/Normal/Roughness/…}；"
        "disconnect {node, input} 或 {property}；delete {node}；move {node, x, y}；copy {node, id?, x?, y?}；"
        "comment {text, nodes:[…]} 或 {text, x, y, w, h}；edit_code {node, old, new, replace_all?}（改 Custom 节点 HLSL，原文逐字匹配）；"
        "collapse {nodes:[…], function:'/Game/…/MF_X', id?}；layout {}（自动排版整图）。"
        "引擎自带资产（/Engine）不能改。",
        {"asset": _MAT_ASSET, "path": _MAT_PATH,
         "ops": {"type": "array", "items": {"type": "object"}, "description": "操作列表，按顺序执行"},
         "save": {"type": "boolean", "description": "没有编译错误时保存（含 collapse 新建的函数），默认 false"}}, ["asset", "ops"]),
    _fn("ue_material_restore", "材质 / 材质函数的检查点：不给 checkpoint 列出全部（最新在前），给了就回滚到那里"
        "（回滚前会把当前状态再存一个检查点，可以滚回来）。检查点存在 UE 内存里，UE 重启就没了；回滚后没有保存。",
        {"asset": _MAT_ASSET, "checkpoint": {"type": "string"}}, ["asset"]),
    _fn("ue_material_node_types", "按关键词找材质节点类型（类名、输入口、输出口、属性名）和现成的材质函数"
        "（工程里的和引擎函数库 /Engine/Functions，附说明和输入输出）。加节点前用它确认类名和口名；"
        "能用现成材质函数就别自己搭。",
        {"query": {"type": "string", "description": "如 'lerp'、'blend normal'、'world aligned'、'fresnel'"},
         "kind": {"type": "string", "enum": ["all", "node", "function"]}}, ["query"]),
    _fn("ue_blueprint_graph", "看蓝图（像 Houdini 里看节点网络）。不给 graph 是全貌：父类、编译状态、所有图（事件图、函数、宏、"
        "折叠图，按路径寻址）、变量、组件、接口，以及每个事件 / 函数的执行流概要（BeginPlay → Print String → Branch[True: …; False: …]）。"
        "graph=图路径（EventGraph、函数名、EventGraph/折叠图名）看那张图的节点：标题、调用的函数 / 变量 / 宏、执行流出口、"
        "数据输入来源（口←节点.口）、没连的输入的默认值、编译器标记，以及没接上的残留节点（大图分页）。"
        "node=节点名（配 graph）看单个节点全部口（含隐藏 / 高级口和类型）和属性；search=关键词 在所有图里找节点；"
        "selected=true 读用户在蓝图编辑器里选中的节点。改蓝图前先 run_skill('ue-blueprint')。需要辅助插件 1.7。",
        {"asset": _BP_ASSET, "graph": _BP_GRAPH,
         "node": {"type": "string", "description": "节点名，如 K2Node_CallFunction_3"},
         "search": {"type": "string", "description": "空格分隔的关键词，须同时命中"},
         "selected": {"type": "boolean"},
         "offset": {"type": "integer"}, "limit": {"type": "integer", "description": "一页节点数，默认 80，最多 200"}}, ["asset"]),
    _fn("ue_blueprint_edit", "批量改蓝图的图，一次提交：任何一步失败整体撤回（图和变量还原成改之前）。"
        "每轮第一次改一个蓝图前自动留检查点（ue_blueprint_restore 回滚）。改完编译，返回编译错误（定位到图和节点）、"
        "改完后的执行流概要、没接上的残留节点。save=true 且编译通过才保存。"
        "ops 每项一个操作，在 graph（默认 EventGraph；单个 op 可带 graph 换图）里执行；新节点给 id 以便后面引用，"
        "不给 x / y 时排在上一个新节点右边。口写成 节点.口（节点名或 id；口用内部名或显示名，执行口是 execute / then）："
        "add_var {name, type: bool/int/float/string/name/text/vector/rotator/transform/linearcolor/结构体或枚举路径/object:类/class:类，"
        "前缀 array: / set:, default?, instance_editable?, category?}；"
        "event {name: BeginPlay/Tick/EndPlay/ActorBeginOverlap/父类事件 C++ 名，其他名字是自定义事件}；"
        "call {function: 'KismetSystemLibrary.PrintString' / 'Actor.K2_SetActorLocation' / 'self.MyFunction', defaults?: {口: 值}}；"
        "get / set {variable}；branch；sequence；select；switch {on: int/string/name/枚举路径}；delay {seconds}；"
        "macro {name: ForEachLoop/ForLoop/WhileLoop/DoOnce/DoN/FlipFlop/Gate/IsValid…, library?}；cast {to: 类, pure?}；"
        "make_struct / break_struct {struct: Vector/HitResult/路径}；make_array；self；reroute；spawn_actor；"
        "node {class: K2Node 类名, props?}；add_type {type_id}（ue_blueprint_node_types 找到的任意节点）；"
        "connect {from: 'a.then', to: 'b.execute'}；disconnect {from, to} 或 {pin}；default {pin, value}；"
        "set_prop {node, props}；delete {node}；move {node, x, y}；comment {text, nodes:[…]}；"
        "collapse {nodes:[…], name, to: function（默认，收成函数并在原处调用）/ graph（折叠图）}。引擎自带资产不能改。",
        {"asset": _BP_ASSET, "graph": _BP_GRAPH,
         "ops": {"type": "array", "items": {"type": "object"}, "description": "操作列表，按顺序执行"},
         "save": {"type": "boolean", "description": "编译通过时保存，默认 false"}}, ["asset", "ops"]),
    _fn("ue_blueprint_restore", "蓝图的检查点（图和变量；不含组件和类设置）：不给 checkpoint 列出全部（最新在前），给了就回滚到那里"
        "（回滚前把当前状态再存一个检查点，可以滚回来）并重新编译。检查点存在 UE 内存里，UE 重启就没了；回滚后没有保存。",
        {"asset": _BP_ASSET, "checkpoint": {"type": "string"}}, ["asset"]),
    _fn("ue_blueprint_node_types", "按关键词找蓝图节点类型：就是图里右键菜单能放的那些（函数调用、变量、事件、流程控制、数学、"
        "类型转换、各插件的节点），按标题 / 分类 / 关键词匹配，最匹配的在前。每项带 use：可直接放进 ue_blueprint_edit 的操作"
        "（函数给 call，其余给 add_type + type_id）。graph 决定上下文（函数图里不给事件和延迟类节点）。",
        {"asset": _BP_ASSET, "graph": _BP_GRAPH,
         "query": {"type": "string", "description": "如 'print string'、'set timer by event'、'line trace'、'for each'"},
         "limit": {"type": "integer", "description": "最多返回几项，默认 20"}}, ["asset", "query"]),
    _fn("ue_widget_tree", "看 UMG 控件蓝图（Widget Blueprint）的控件树，就是设计器里的层级：每行一个控件（缩进是层级），"
        "带类、是否变量、改过的属性和槽位设置（锚点、偏移、内边距、对齐），以及已绑定的事件节点、动画。"
        "widget=控件名 看它全部可改属性（类型、当前值、是否改过）、槽位属性和可绑定的事件；filter 按属性名 / 分类筛。"
        "capture=true 把编译后的控件按 width×height（默认 1920×1080，像游戏画面）渲染成截图附上，改完界面用它看效果。"
        "做 UI 前先 run_skill('ue-umg')。需要辅助插件 1.9。",
        {"asset": _WBP_ASSET,
         "widget": {"type": "string", "description": "控件名，看单个控件的全部属性"},
         "filter": {"type": "string", "description": "配 widget：只看名字或分类含这个词的属性，如 font、brush、padding"},
         "capture": {"type": "boolean"},
         "width": {"type": "integer"}, "height": {"type": "integer"}}, ["asset"]),
    _fn("ue_widget_edit", "批量改 UMG 控件蓝图的控件树，一次提交：任何一步失败整体撤回（控件树和事件图还原成改之前）。"
        "每轮第一次改一个控件蓝图前自动留检查点（ue_widget_restore 回滚）。改完编译，返回改后的控件树；"
        "capture=true 附渲染截图；save=true 且编译通过才保存。create=true 时 asset 不存在就新建（parent_class 默认 UserWidget）。"
        "控件按名字引用（新控件不给 name 会自动起名，返回里有）。ops 每项一个操作："
        "add {class: TextBlock / Button / Image / CanvasPanel / VerticalBox / HorizontalBox / Overlay / SizeBox / Border / "
        "ProgressBar / Slider / CheckBox / EditableTextBox / ScrollBox / UniformGridPanel / Spacer … 或控件蓝图路径（嵌套用户控件）, "
        "name?, parent?（面板控件名；不给 = 作为根，只在树为空时）, index?, props?, layout?, variable?}；"
        "set {widget, props: {属性路径: 值}}（路径用点进结构体：Text、Font.Size、ColorAndOpacity、Brush.ResourceObject、"
        "Brush.ImageSize、Visibility、RenderOpacity；'Slot.' 开头改槽位）；"
        "layout {widget, 画布里的控件: anchor（top_left / top / top_right / left / center / right / bottom_left / bottom / "
        "bottom_right / top_stretch / bottom_stretch / left_stretch / right_stretch / center_h_stretch / center_v_stretch / fill "
        "或 [minX,minY,maxX,maxY]）、position [x,y]（离锚点的偏移）、size [w,h]、margin（拉伸方向上离边的距离）、"
        "alignment [x,y]（点锚点时默认跟锚点一致）、auto_size、z_order；盒子 / 叠加类面板里的控件: padding、"
        "h_align / v_align（left/center/right/fill）、fill（true / 比例数 = 填充，false = 自动大小）}；"
        "move {widget, parent, index?}；wrap {widget, class, name?}（套一层面板）；rename {widget, to}（同步改图里的引用）；"
        "remove {widget}（连同子控件和绑定的事件节点）；variable {widget, value}；"
        "bind_event {widget, event: OnClicked / OnHovered / OnPressed / OnValueChanged / OnCheckStateChanged / OnTextCommitted …}"
        "（在事件图放出事件节点，返回节点名，逻辑再用 ue_blueprint_edit 从 节点.then 往后接）。"
        "值：文字直接给字符串；颜色给 '#RRGGBB(AA)' 或 [r,g,b,a]（0–1 线性）；Margin 给一个数或 [水平,竖直] 或 [左,上,右,下]；"
        "向量给 [x,y]；枚举给 UE 名（Visible / Collapsed / Hidden / HitTestInvisible）；资产给路径；结构体也可给 UE 文本 '(A=..,B=..)'。"
        "引擎自带资产不能改。",
        {"asset": _WBP_ASSET,
         "ops": {"type": "array", "items": {"type": "object"}, "description": "操作列表，按顺序执行"},
         "create": {"type": "boolean", "description": "asset 不存在时新建控件蓝图"},
         "parent_class": {"type": "string", "description": "新建时的父类，默认 UserWidget（也可以是 C++ 类或别的控件蓝图路径）"},
         "capture": {"type": "boolean", "description": "编译通过后附上渲染截图"},
         "width": {"type": "integer"}, "height": {"type": "integer"},
         "save": {"type": "boolean", "description": "编译通过时保存，默认 false"}}, ["asset"]),
    _fn("ue_widget_restore", "控件蓝图的检查点（控件树 + 图；不含动画）：不给 checkpoint 列出全部（最新在前），给了就回滚到那里"
        "（回滚前把当前状态再存一个检查点，可以滚回来）并重新编译。检查点存在 UE 内存里，UE 重启就没了；回滚后没有保存。",
        {"asset": _WBP_ASSET, "checkpoint": {"type": "string"}}, ["asset"]),
    _fn("ue_api_categories", "当前 UE 编辑器的 Python API 分领域概览：每个领域（PCG、几何建模、地形水体、材质、Sequencer…）"
        "有多少类型、主要入口（子系统 / 函数库）。不知道从哪找时先看它。随工程启用的插件变化。"),
    _fn("ue_api_search", "在当前 UE 编辑器的 unreal Python 模块里搜类、结构体、枚举、函数（按名字、成员名、文档匹配）。"
        "写 ue_execute_python 之前用它确认接口在这个引擎版本里真实存在，不要凭记忆猜名字。",
        {"query": {"type": "string", "description": "关键词，空格分隔多个词须同时命中，如 'heightmap import'、'instanced add'"},
         "category": {"type": "string", "description": "限定领域 key（见 ue_api_categories），如 pcg、geometry、landscape、material、editor"},
         "kind": {"type": "string", "enum": ["class", "struct", "enum", "function"]},
         "limit": {"type": "integer", "description": "默认 25，最多 100"}}, ["query"]),
    _fn("ue_api_describe", "查看一个类型的完整说明：文档、基类、方法签名、属性；或 'Class.method' 看单个成员的完整文档。",
        {"name": {"type": "string", "description": "如 StaticMeshEditorSubsystem 或 LandscapeProxy.landscape_import_heightmap_from_render_target"},
         "member_filter": {"type": "string", "description": "只看名字含此文本的成员（类很大时用）"},
         "limit": {"type": "integer", "description": "方法 / 属性各最多返回多少个，默认 80"}}, ["name"]),
    _fn("ue_execute_python", "在 UE 编辑器里执行 Python（已 import unreal），print 输出与 _result 变量的值会返回。"
        "UE 自带的 Python 只有标准库和 unreal，没有 numpy / PIL 等第三方库：数组、图像处理放到 Houdini 里做"
        "（execute_python，Houdini 有 numpy），写成文件再让 UE 读或导入；UE 里读二进制用 struct / array。"
        "不进 UE 撤销栈。轻量的查询和小改动合在一段脚本里一次做完，只 print 需要核对的内容。到 timeout 或用户按停止时在下一行 Python 处中断。"
        "一次调用里 UE 不回收内存：批量导入、改主材质、重建地形这类重操作要分多次调用、每次少做一些，"
        "否则会把系统内存吃光让 UE 崩溃甚至卡死电脑（系统内存快用光时会拒绝执行或中途中断）。其它 ue_* 工具做不到时再用它；"
        "写之前先 run_skill 对应领域的 UE skill（ue-editor-core 基础与资产 / ue-import 导入 / ue-mesh 网格与实例化 / "
        "ue-materials 材质 / ue-landscape 地形植被水体 / ue-pcg / ue-world 世界分区 / "
        "ue-geometry-script 程序化网格 / ue-lighting-render 灯光相机截图 / ue-sequencer 动画与出片 / "
        "ue-blueprint 蓝图 / ue-umg 游戏界面 UMG / ue-cpp C++（新建类、编译用 ue_cpp_* 工具） / ue-animation 角色与动画、重定向 / ue-niagara 特效与音频 / ue-debug 出错时查日志与引擎源码 / ue-render-debug 画面效果不对时分图层排查），"
        "其余用到的类和方法用 ue_api_search / ue_api_describe 在当前引擎里确认。"
        "UE Python 本身做不到的操作用 Houdini Agent 辅助插件（ue_status 显示它是否已加载）：" + _HELPER_FEATURES,
        {"code": {"type": "string"}, "timeout": {"type": "integer", "description": "秒，默认 60"}}, ["code"]),
]

from houdini_agent.plugins.unreal import cpp_tools as _cpp_tools   # noqa: E402
from houdini_agent.plugins.unreal import panels as _panels   # noqa: E402

TOOLS += _cpp_tools.TOOLS


def _panel_schema():
    """UE 场景面板定义：结构同 Houdini 的 save_scene_panel，node / parm 换成 UE 的含义。"""
    import copy
    from houdini_agent.core.app_tools.scene_panel_tools import _PANEL_SCHEMA
    s = copy.deepcopy(_PANEL_SCHEMA)
    s["properties"].pop("scope", None)
    ctl = s["properties"]["groups"]["items"]["properties"]["controls"]["items"]["properties"]
    ctl["node"]["description"] = ("actor 的 label / 名字 / 完整路径（保存时换成完整路径，之后改 label 不失效），"
                                  "或资产路径（材质实例、材质参数集、Niagara 系统…，如 /Game/FX/MI_Trail）")
    ctl["parm"]["description"] = ("actor：location / rotation / scale；属性名（actor 上没有就找根组件，如 intensity、light_color）；"
                                  "组件名.属性（组件名见 ue_get_actor）；属性.结构体字段（如 settings.bloom_intensity，后处理会自动勾上 override）；"
                                  "user.参数名 / 组件名.user.参数名（Niagara 组件的用户参数）；按钮控件写 CallInEditor 函数名。"
                                  "材质实例 / 材质参数集：参数名；Niagara 系统资产：user.参数名（改默认值）")
    ctl["type"]["description"] = "通常留 auto（按属性自动判断）；button = 调用 actor / 组件上的 CallInEditor 函数"
    return s


TOOLS += [
    _fn("ue_list_panels", "列出这个 UE 工程的场景面板（当前关卡能用的、其它关卡的）及失效控件。场景面板是用户在 Houdini Agent 侧边栏里"
        "调 UE 参数的地方：滑块、开关、颜色、预设，不用在细节面板里翻。"),
    _fn("ue_get_panel", "读取一个 UE 场景面板的完整定义，以及每个控件绑定是否有效、类型和当前值。改面板前先读。",
        {"panel": {"type": "string", "description": "面板 id 或标题"}}, ["panel"]),
    _fn("ue_save_panel", "新建或整体替换一个 UE 场景面板（id 相同 = 替换），存进工程的 Config/HoudiniAgent/ScenePanels.json。"
        "先 run_skill('ue-scene-panel') 看绑定写法和设计规范。每个控件的绑定都必须有效，否则整个保存被拒并列出问题。"
        "绑了 actor 的面板只在当前关卡显示，只绑资产的面板整个工程都显示。",
        {"panel": _panel_schema()}, ["panel"]),
    _fn("ue_delete_panel", "删除一个 UE 场景面板（绑定的参数保持不变）。",
        {"panel": {"type": "string", "description": "面板 id 或标题"}}, ["panel"]),
]
_UE_NAMES = {t["function"]["name"] for t in TOOLS}
READONLY = {"ue_status", "ue_read_log", "ue_play", "ue_list_plugins", "ue_api_categories", "ue_api_search", "ue_api_describe", "ue_get_editor_state", "ue_list_actors", "ue_get_actor", "ue_select_actors",
            "ue_list_assets", "ue_get_asset", "ue_capture_viewport", "ue_probe_pixel",
            "ue_material_graph", "ue_material_node_types", "ue_blueprint_graph", "ue_blueprint_node_types", "ue_widget_tree",
            "ue_list_panels", "ue_get_panel"} | _cpp_tools.READONLY
CONFIRM = _UE_NAMES - READONLY
# 能和同轮其它只读调用一起执行的（只读、不改编辑器状态；选择 / Play 这类会改状态的不算）。同一个 UE 内仍按通道排队。
PARALLEL = {"ue_status", "ue_read_log", "ue_get_editor_state", "ue_list_actors", "ue_get_actor", "ue_list_assets",
            "ue_get_asset", "ue_list_plugins", "ue_capture_viewport", "ue_probe_pixel", "ue_cpp_info",
            "ue_material_graph", "ue_material_node_types", "ue_blueprint_graph", "ue_blueprint_node_types",
            "ue_widget_tree", "ue_list_panels", "ue_get_panel",
            "ue_api_search", "ue_api_describe", "ue_api_categories"} & _UE_NAMES


# 会弄崩、卡死或关掉编辑器的控制台命令（模型调用 ue_run_console_command 时拒绝；Bridge 内部的 QUIT_EDITOR 不经过这里）
_BLOCKED_COMMANDS = {
    "freezerendering": "冻结渲染后编辑器状态异常，之后的调用会让 UE 崩溃（实际发生过）",
    "debug": "debug crash / assert / ensure / hang / gpf 等是故意触发崩溃或卡死的测试命令",
    "gpucrash": "故意让 GPU 崩溃的测试命令",
    "gpudebugcrash": "故意让 GPU 崩溃的测试命令",
    "quit": "会关闭编辑器（未保存的修改会丢失）；要重启请让用户自己操作或用 ue_set_plugins 的重启流程",
    "quit_editor": "会关闭编辑器（未保存的修改会丢失）",
    "exit": "会关闭编辑器（未保存的修改会丢失）",
    "r.rhisetgpucaptureoptions": "GPU 抓帧调试选项，可能让渲染线程卡死",
}


def blocked_console_command(command: str) -> str:
    """命令被拒绝时返回命中的命令名（小写），否则空串。分号分隔的多条命令逐条检查。"""
    for part in command.split(";"):
        word = part.strip().split(" ", 1)[0].lower()
        if word in _BLOCKED_COMMANDS:
            return word
    return ""


def on_stop() -> None:
    """用户按停止：让所有在线 UE 中断正在执行的 Python。"""
    from houdini_agent.plugins.unreal import client
    client.stop_all()

_NOT_CONNECTED = ("没有连上 UE 编辑器（没有带 Houdini Agent Bridge 的 UE 在运行）。先调用 ue_status 看情况，"
                  "再用 ue_setup：action=launch 打开工程，或 action=install_env 后让用户重新打开 UE。")


def _debug_paths(engines, bridges, recent) -> Dict[str, Any]:
    """排查 UE 问题要看的地方（不依赖 UE 在运行，崩溃后也能用）：工程日志、崩溃报告、引擎源码、编辑器调试符号。
    工程取当前连着的 UE，没有就取最近打开的工程。"""
    act = next((b for b in bridges if b.get("active")), bridges[0] if bridges else None)
    project = str((act or {}).get("project") or (recent[0]["path"] if recent else ""))
    ver = str((act or {}).get("engine") or (recent[0].get("engine") if recent else "") or "")
    ver = ".".join(ver.split("-")[0].split(".")[:2])
    if not project:
        return {}
    project = os.path.normpath(project)
    pdir = os.path.dirname(project)
    out: Dict[str, Any] = {"project": project, "logs_dir": os.path.join(pdir, "Saved", "Logs")}
    crash_root = os.path.join(pdir, "Saved", "Crashes")
    try:
        crashes = sorted((e for e in os.scandir(crash_root) if e.is_dir()), key=lambda e: e.stat().st_mtime, reverse=True)
        out["recent_crashes"] = [{"dir": e.path, "time": time.strftime("%Y-%m-%d %H:%M", time.localtime(e.stat().st_mtime))}
                                 for e in crashes[:5]]
    except OSError:
        out["recent_crashes"] = []
    eng = next((e for e in engines if e.get("version") == ver and e.get("source") == "launcher"), None) or \
        next((e for e in engines if e.get("version") == ver), None)
    if eng:
        src = os.path.join(eng["path"], "Engine", "Source")
        out["engine_source"] = src if os.path.isdir(src) else ""
        out["editor_symbols"] = os.path.isfile(os.path.join(eng["path"], "Engine", "Binaries", "Win64",
                                                            "UnrealEditor-UnrealEd.pdb"))
    out["how"] = ("怀疑是引擎 bug 或想知道引擎为什么这样做时：run_skill('ue-debug')，"
                  "按日志里的报错原文在 engine_source 里 grep_files 定位到源码，再读相关函数下结论。")
    return out


def _status() -> Dict[str, Any]:
    from houdini_agent.plugins.unreal import client, setup
    engines = setup.find_engines()
    bridges = client.discover()
    running = setup.running_editors()
    env_ok = setup.env_installed()
    advice = []
    if bridges:
        act = next((b for b in bridges if b.get("active")), bridges[0])
        advice.append("已连接：%s（UE %s，端口 %s）。" % (act.get("project_name") or act.get("project") or "UE",
                                                       act.get("engine", ""), act.get("port")))
        loaded = str(act.get("helper_plugin") or "")
        bundled = setup.bundled_helper_version(str(act.get("engine") or "").split("-")[0])
        if loaded:
            advice.append("Houdini Agent 辅助插件已加载（%s），补上 UE Python 做不到的操作：" % loaded + _HELPER_FEATURES)
            if bundled and loaded != bundled:
                advice.append("但这是旧版辅助插件（Agent 带的是 %s），较新的函数可能没有；需要时先征得用户同意，"
                              "再用 ue_setup(action='install_helper') 覆盖并重启 UE，或用 ue_setup(action='launch') 重新打开工程。" % bundled)
        else:
            advice.append("这个 UE 没有加载 Houdini Agent 辅助插件（不是由 Agent 启动的），这些操作用不了：" + _HELPER_FEATURES +
                          "需要时先征得用户同意，再用 ue_setup(action='install_helper') 装到工程里并重启 UE，"
                          "或者由 Agent 用 ue_setup(action='launch') 重新打开这个工程（会自动带上）。")
        if len(bridges) > 1:
            advice.append("有 %d 个 UE 编辑器在线，要换目标用 ue_setup(action='select', port=…)。" % len(bridges))
    elif running:
        advice.append("有 UE 编辑器在运行，但没有加载 Bridge（它启动时没有 UE_PYTHONPATH）。"
                      "用 ue_setup(action='install_env') 后请用户重开这个编辑器（从启动器打开的话先重开启动器），"
                      "或者用 ue_setup(action='launch', project=…) 另开一个。")
    else:
        advice.append("没有 UE 编辑器在运行。用 ue_setup(action='launch', project='…/X.uproject') 打开工程。")
    if not engines:
        advice.append("没找到 UE 5.x 安装。")
    from houdini_agent.plugins.unreal import projects
    recent = projects.recent_projects(10)
    return {"success": True, "result": {
        "connected": bridges, "running_editor_pids": running,
        "debug": _debug_paths(engines, bridges, recent),
        "recent_projects": recent,
        "engines": [{k: e[k] for k in ("version", "path", "source")} for e in engines],
        "ue_pythonpath_installed": env_ok, "bridge_dir": str(setup.boot_dir()), "advice": " ".join(advice)}}


def _setup(kw, ctx=None) -> Dict[str, Any]:
    from houdini_agent.plugins.unreal import client, setup
    action = str(kw.get("action") or "")
    if action == "install_env":
        value = setup.install_env()
        return {"success": True, "result": "已写入当前用户的 UE_PYTHONPATH：%s。之后新打开的 UE 编辑器会自动加载 Bridge；"
                                           "已经开着的编辑器和 Epic 启动器要重开一次。" % value}
    if action == "install_helper":
        return _install_helper(kw)
    if action == "select":
        port = int(kw.get("port") or 0)
        if not any(b["port"] == port for b in client.discover()):
            return {"success": False, "error": "端口 %s 上没有在线的 UE（用 ue_status 查看）" % port}
        client.select(port)
        return {"success": True, "result": "之后的 ue_* 工具操作端口 %d 上的 UE。" % port}
    if action in ("launch", "list_templates", "create_project"):
        engine = None
        if kw.get("engine_version"):
            engine = next((e for e in setup.find_engines() if e["version"].startswith(str(kw["engine_version"]))), None)
            if engine is None:
                return {"success": False, "error": "没有找到 UE %s" % kw["engine_version"]}
        if action == "launch":
            return _launch(ctx, "ue_setup", str(kw.get("project") or "").strip(), engine, kw.get("wait", True))
        engine = engine or (setup.find_engines() or [None])[0]
        if engine is None:
            return {"success": False, "error": "没有找到 UE 5.x 安装"}
        from houdini_agent.plugins.unreal import projects
        if action == "list_templates":
            return {"success": True, "result": {"engine": engine["version"], "templates": projects.templates(engine["path"])}}
        location = str(kw.get("location") or "").strip() or str(Path.home() / "Documents" / "Unreal Projects")
        try:
            uproject = projects.create_project(str(kw.get("name") or "").strip(), location, engine,
                                               str(kw.get("template") or "TP_BlankBP"), str(kw.get("variant") or ""))
        except Exception as e:
            return {"success": False, "error": "新建工程失败：%s" % e}
        if not kw.get("launch", True):
            return {"success": True, "result": "已用 UE %s 的模板新建工程：%s" % (engine["version"], uproject)}
        res = _launch(ctx, "ue_setup", str(uproject), engine, kw.get("wait", True))
        if res.get("success"):
            res["result"] = "已新建工程 %s。%s" % (uproject, res["result"])
        return res
    return {"success": False, "error": "未知 action：%s（launch / list_templates / create_project / install_env / select）" % action}


def _install_helper(kw) -> Dict[str, Any]:
    """把辅助插件复制到工程的 Plugins/HoudiniAgentUE（用户自己打开的 UE 不能用 -PLUGIN= 带上时用）。"""
    import shutil
    from houdini_agent.plugins.unreal import client, setup
    project = str(kw.get("project") or "").strip()
    engine_ver = ""
    if not project:
        act = next((b for b in client.discover() if b.get("active")), None)
        if act is None:
            return {"success": False, "error": "没有连着的 UE，也没给 project（.uproject 路径）"}
        project, engine_ver = str(act.get("project") or ""), str(act.get("engine") or "")
    if not Path(project).is_file():
        return {"success": False, "error": "工程不存在：%s" % project}
    ver = engine_ver.split("-")[0] if engine_ver else (setup.engine_for_project(project) or {}).get("version", "")
    src = setup.helper_plugin({"version": ver})
    if src is None:
        return {"success": False, "error": "没有 UE %s 的辅助插件（已编译的版本：%s）" % (ver, ", ".join(setup.helper_versions()) or "无")}
    dest = Path(project).parent / "Plugins" / "HoudiniAgentUE"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src.parent, dest)
    return {"success": True, "result": "已把辅助插件装到 %s。重启 UE 后生效（工程插件默认启用）。" % dest}


def _wait_kwargs(ctx, tool):
    """把启动阶段报到界面上那一行工具，并让「停止」能打断等待。"""
    prog = getattr(ctx, "app_tool_progress", None)
    return {"progress": (lambda text: prog(tool, text)) if prog else None,
            "should_stop": getattr(ctx, "app_stop_requested", None)}


def _wait_result(state, info, what):
    """wait_for_bridge 的结果 → 工具结果。"""
    if state == "connected":
        return {"success": True, "result": "%s，并已连接（端口 %s）。" % (what, info["port"])}
    if state == "failed":
        return {"success": False, "error": "%s，但没能连上：%s" % (what, info)}
    if state == "stopped":
        return {"success": False, "error": "用户已停止等待。%s，编辑器可能还在加载，稍后用 ue_status 查看。" % what}
    return {"success": True, "result": "%s。等了 10 分钟还没连上，最后的阶段：%s。还在加载的话完成后会自动可用，"
                                       "稍后用 ue_status 确认；一直连不上就让用户看 UE 的输出日志。" % (what, info)}


def _launch(ctx, tool, project, engine, wait) -> Dict[str, Any]:
    from houdini_agent.plugins.unreal import client, cpp_tools, setup
    found = client.discover()
    before = {b.get("pid") for b in found}
    norm = lambda x: os.path.normcase(os.path.abspath(str(x or "")))
    same = next((b for b in found if project and b.get("project") and norm(b["project"]) == norm(project)), None)
    if same is not None:          # 同一工程开两份会互相锁资产、Live Coding 打架
        client.select(same["port"])
        return {"success": True, "result": "%s 已经在 UE（pid %s，端口 %s）里开着，已切到它，没有再开一份。"
                                           % (project, same.get("pid"), same["port"])}
    pre = ""
    if project and Path(project).is_file():
        eng = engine or setup.engine_for_project(project)
        if eng:
            pre = cpp_tools.build_pending_live(ctx, project, os.path.join(eng["path"], "Engine"))
    try:
        used, proc = setup.launch(project, engine)
    except Exception as e:
        return {"success": False, "error": "启动 UE 失败：%s" % e}
    what = pre + "已用 UE %s 打开%s" % (used["version"], (" " + project) if project else "")
    if not wait:
        return {"success": True, "result": what + "。编辑器在加载，完成后用 ue_status 确认。"}
    state, info = setup.wait_for_bridge(project, exclude_pids=before, proc=proc, **_wait_kwargs(ctx, tool))
    return _wait_result(state, info, what)


def _project_context(kw):
    """(工程路径, 引擎目录, 已加载插件, 未保存的包, 是否连着 UE)。连着 UE 时从编辑器取，否则用 kw['project']。"""
    from houdini_agent.plugins.unreal import client, setup
    try:
        info = client.call("project_info", {})
    except LookupError:
        info = None
    if isinstance(info, dict) and info.get("success"):
        r = info["result"]
        return r["project"], r["engine_dir"], set(r.get("loaded_plugins") or []), list(r.get("unsaved_packages") or []), True
    project = str(kw.get("project") or "").strip()
    if not project:
        raise LookupError
    engine = setup.engine_for_project(project)
    if engine is None:
        raise RuntimeError("找不到能打开 %s 的 UE 引擎" % project)
    return project, os.path.join(engine["path"], "Engine"), set(), [], False


def _list_plugins(kw):
    from houdini_agent.plugins.unreal import ue_plugins as plugins
    project, engine_dir, loaded, _dirty, live = _project_context(kw)
    allp = plugins.available(engine_dir, project)
    state = plugins.enabled_now(project, allp)
    only = {n for n, on in state.items() if on} | loaded if kw.get("enabled_only") else None
    rows = []
    for p in plugins.search(allp, kw.get("query", ""), only, int(kw.get("limit") or 40)):
        row = {k: p[k] for k in ("name", "friendly_name", "category", "description", "source")}
        row["enabled_in_project"] = state.get(p["name"], False)
        if live:
            row["loaded_now"] = p["name"] in loaded
        if p["experimental"] or p["beta"]:
            row["status"] = "experimental" if p["experimental"] else "beta"
        if p["needs_build"]:
            row["needs_build"] = True
        rows.append(row)
    return {"success": True, "result": {"project": project, "total_available": len(allp), "plugins": rows}}


def _set_plugins(kw, ctx=None):
    from houdini_agent.plugins.unreal import ue_plugins as plugins
    enable = [str(x) for x in kw.get("enable") or []]
    disable = [str(x) for x in kw.get("disable") or []]
    if not enable and not disable:
        return {"success": False, "error": "需要 enable 或 disable"}
    project, engine_dir, loaded, dirty, live = _project_context(kw)
    allp = plugins.available(engine_dir, project)
    changes, errors = plugins.set_enabled(project, enable, disable, allp)
    if errors:
        return {"success": False, "error": "；".join(errors)}
    build = [n for n in enable if allp[n]["needs_build"]]
    notes = []
    if build:
        notes.append("这些工程插件带 C++ 代码且还没编译，需要先编译工程才能加载：%s。" % "、".join(build))
    if not changes:
        return {"success": True, "result": "没有需要改的（已经是目标状态）。" + "".join(notes)}
    done = "已修改 %s：%s。" % (os.path.basename(project), "、".join(changes))
    if not live or not kw.get("restart", True):
        return {"success": True, "result": done + "重启 UE 编辑器后生效。" + "".join(notes)}
    ok, msg, old, level = _close_editor(dirty)
    if not ok:
        return {"success": True, "result": done + msg + "，没有重启。请在 UE 里处理后手动重启。"}
    res = _reopen_editor(ctx, "ue_set_plugins", project, engine_dir, old, done + "已保存并重启编辑器", level)
    if res.get("success"):
        res["result"] += "插件已生效。" + "".join(notes)
    return res


def _close_editor(dirty):
    """保存并关掉当前连着的编辑器。返回 (是否已关, 没关时的原因, 关之前在线的编辑器 pid, 开着的关卡)。"""
    import time
    from houdini_agent.plugins.unreal import client, setup
    untitled = [p for p in dirty if p.startswith("/Temp/")]
    if untitled:
        return False, ("当前有未保存的未命名关卡（%s），自动保存会弹出另存为对话框。先 ue_save(level_path='/Game/Maps/名字') "
                       "把它存成关卡（或问用户是否丢弃）" % "、".join(untitled)), set(), ""
    if dirty:
        saved = client.call("save", {})
        if not saved.get("success"):
            return False, "保存未保存的内容失败（%s）" % saved.get("error"), set(), ""
    try:
        level = str((client.call("get_editor_state", {}).get("result") or {}).get("level") or "").split(".")[0]
    except Exception:
        level = ""
    level = "" if level.startswith("/Temp/") else level
    old = {b.get("pid") for b in client.discover()}
    old_pid = next((b.get("pid") for b in client.discover() if b.get("active")), None)
    client.call("run_console_command", {"command": "QUIT_EDITOR"})
    deadline = time.time() + 90
    while time.time() < deadline and old_pid in setup.running_editors():
        time.sleep(1)
    if old_pid in setup.running_editors():
        return False, "编辑器 90 秒内没有退出（可能弹了对话框）", old, level
    time.sleep(2)              # 进程退出后 DLL / 端口释放
    return True, "", old, level


def _reopen_editor(ctx, tool, project, engine_dir, exclude, what, level=""):
    """用同一个引擎重开工程（带辅助插件，打开关之前开着的关卡），等 Bridge 连上。"""
    from houdini_agent.plugins.unreal import setup
    root = os.path.normcase(os.path.dirname(os.path.normpath(engine_dir)))
    engine = next((e for e in setup.find_engines() if os.path.normcase(os.path.normpath(e["path"])) == root), None)
    if engine is None:            # 不在已知引擎里：版本只用于找辅助插件，按工程关联的引擎版本
        engine = {"editor": os.path.join(engine_dir, "Binaries", "Win64", "UnrealEditor.exe"),
                  "version": (setup.engine_for_project(project) or {}).get("version", "")}
    _used, proc = setup.launch(project, engine, level)
    state, info = setup.wait_for_bridge(project, exclude_pids=exclude, proc=proc, **_wait_kwargs(ctx, tool))
    return _wait_result(state, info, what + "，已重开编辑器")


def handle(ctx, name: str, kw: dict):
    if name not in _UE_NAMES:
        return None
    if name == "ue_status":
        return _status()
    if name == "ue_setup":
        return _setup(kw or {}, ctx)
    if name in ("ue_list_plugins", "ue_set_plugins"):
        try:
            return _list_plugins(kw or {}) if name == "ue_list_plugins" else _set_plugins(kw or {}, ctx)
        except LookupError:
            return {"success": False, "error": _NOT_CONNECTED + "（或者给 project=.uproject 路径）"}
        except Exception as e:
            return {"success": False, "error": "处理插件失败：%s" % e}
    if name in _cpp_tools.NAMES:
        return _cpp_tools.handle(ctx, name, kw)
    if name in _panels.NAMES:
        res = _panels.handle(name, kw)
        if isinstance(res, dict) and res.pop("_panels_changed", False):
            fn = getattr(ctx, "app_scene_panels_changed", None)
            if fn:
                fn(None, "", app="unreal")      # 界面重新读面板
        return res
    if name == "ue_read_log":
        return _read_log(kw or {})
    from houdini_agent.plugins.unreal import client
    if name == "ue_run_console_command":
        bad = blocked_console_command(str((kw or {}).get("command") or ""))
        if bad:
            return {"success": False, "error": "已拒绝控制台命令 %s：%s" % (bad, _BLOCKED_COMMANDS[bad])}
    if name == "ue_capture_viewport" and ((kw or {}).get("camera") or (kw or {}).get("frame")):
        port = client.active_port()
        info = client.BridgeClient(port=port).ping(timeout=2.0) if port else None
        if isinstance(info, dict) and int(info.get("bridge_rev") or 1) < 2:
            return {"success": False, "error": "这个 UE 编辑器启动时加载的是旧版 Bridge，不支持 camera / frame 参数，"
                                               "请用户重启 UE 后再用；不带这两个参数的当前视口截图仍可用。"}
    if name in ("ue_material_edit", "ue_blueprint_edit", "ue_widget_edit"):
        kw = dict(kw or {}, _turn=str(getattr(ctx, "_turn_id", "") or ""))   # 每轮第一次改才留检查点
    act = next((b for b in client.discover() if b.get("active")), None)
    if act and act.get("project"):
        _LAST["project"] = str(act["project"])
    t_call = time.time()
    try:
        res = client.call(name[3:], kw or {})
        if name == "ue_play":
            res = _await_play(client, res)
        # 图层视图的后处理材质第一次用要编译着色器：编译在 UE 游戏线程空闲时推进，所以在这边等一下再调
        deadline = time.time() + 60
        while isinstance(res, dict) and res.get("compiling") and time.time() < deadline:
            time.sleep(1.0)
            res = client.call(name[3:], kw or {})
    except LookupError:
        return {"success": False, "error": _NOT_CONNECTED}
    except client.BridgeBusyError as e:
        return {"success": False, "busy": True, "error": str(e)}
    except client.BridgeNoReplyError:
        return {"success": False, "busy": True,
                "error": "UE 编辑器暂时没有回应（游戏线程可能在编译着色器、导入资产或有弹窗）。调用可能仍在执行，"
                         "稍后先用 ue_get_editor_state 等只读工具确认，不要重复发起。"}
    except Exception as e:
        crashed = _editor_crashed(act, t_call)
        return crashed or {"success": False, "error": "UE 连接出错：%s" % e}
    return res


_LAST = {"project": ""}      # 最近连着的 UE 的工程：编辑器崩溃 / 关掉后 ue_read_log 还能读它的日志


def _read_log(kw) -> Dict[str, Any]:
    from houdini_agent.plugins.unreal import client, ue_log
    project = str(kw.get("project") or "").strip()
    if not project:
        act = next((b for b in client.discover() if b.get("active")), None)
        project = str((act or {}).get("project") or _LAST["project"] or "")
    if not project:
        return {"success": False, "error": "不知道读哪个工程的日志：没有连着的 UE，请给 project=.uproject 路径"}
    _LAST["project"] = project
    try:        # UE 写日志有缓冲：连着时先让它写进文件（忙或已关闭就直接读）
        if client.active_port():
            client.call("flush_log", {}, timeout=5)
    except Exception:
        pass
    try:
        return ue_log.read(project, kw.get("mode") or "new", kw.get("level") or "all", kw.get("categories"),
                           str(kw.get("pattern") or ""), str(kw.get("exclude") or ""), kw.get("limit") or 200)
    except OSError as e:
        return {"success": False, "error": "读日志失败：%s" % e}


def _await_play(client, res):
    """PIE 的开始 / 结束在编辑器下一帧才生效：等状态变了再返回（最多 30 秒），返回时带上当前状态。"""
    if not (isinstance(res, dict) and res.get("success")):
        return res
    req = (res.get("result") or {}).get("requested")
    if not req:
        return res
    want = req == "start"
    deadline = time.time() + 30
    st = None
    while time.time() < deadline:
        time.sleep(0.5)
        try:
            st = client.call("play", {"action": "status"})
        except client.BridgeBusyError:
            continue
        if isinstance(st, dict) and st.get("success") and bool((st.get("result") or {}).get("playing")) == want:
            out = dict(st["result"])
            out["note"] = ("PIE 已开始：ue_capture_viewport(pie=true) 看画面，ue_read_log 看日志，结束用 ue_play(action='stop')"
                           if want else "PIE 已结束")
            return {"success": True, "result": out}
    return {"success": False, "error": "请求了%s PIE，但 30 秒内状态没有变化（编辑器可能有弹窗、正在编译，或关卡不能运行）；"
                                       "ue_read_log(level='warning') 看原因" % ("开始" if want else "结束"),
            "last_status": (st or {}).get("result")}


def _editor_crashed(act, since) -> Optional[Dict[str, Any]]:
    """调用中连接断了：编辑器进程没了就是崩溃，带上崩溃报告的错误和调用栈。"""
    from houdini_agent.plugins.unreal import setup
    if not act or not act.get("pid"):
        return None
    for _ in range(10):
        if act["pid"] not in setup.running_editors():
            break
        time.sleep(1)
    else:
        return None
    rep = setup.crash_report(str(act.get("project") or ""), since) if act.get("project") else None
    out = {"success": False, "crashed": True,
           "error": "UE 编辑器崩溃了（pid %s）。看 crash 里的错误和调用栈：调用栈顶上是工程模块（UnrealEditor_<模块>）的帧时是工程 C++ 的问题"
                    "（多半空指针 / 野指针，按文件行号修，run_skill('ue-cpp')）；全是引擎帧时 run_skill('ue-debug')。"
                    "修好后 ue_setup(action='launch') 重开（未保存的改动已丢失）。" % act["pid"]}
    if rep:
        out["crash"] = rep
    return out
