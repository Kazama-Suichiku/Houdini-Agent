# -*- coding: utf-8 -*-
"""Unity 工具（unity_*）：经本机 Unity Bridge 操作 Unity 编辑器。

插件工具一律延迟加载（tool_search 里只露名字），不用 Unity 的会话不占提示词。
Unity 是左手坐标系、Y 轴朝上，单位米；rotation 为欧拉角 [x, y, z]（度）。
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Dict


from houdini_agent.plugins.unity.schema import _OBJS, _PROPS, _ROT, _VEC, _fn


TOOLS = [
    _fn("unity_status", "Unity 接入状态：装了哪些 Unity、哪些编辑器在运行、哪些已连上 Houdini Agent Bridge、Unity Hub 里最近的工程"
        "（各自是否已装 Bridge 包）。连不上 Unity 时先调它，按 advice 用 unity_setup。"
        "做 Unity 里的任务前先 run_skill('unity-editor-core')。"),
    _fn("unity_setup", "让 Unity 接入 Houdini Agent。action=launch：打开工程（project 为工程目录），工程里没装 Bridge 包会先装上，"
        "然后等编辑器连上；工程路径不知道时看 unity_status 的 recent_projects，不要在磁盘上搜。"
        "action=install：只把 Bridge 包装进工程的 Packages/com.houdiniagent.unity（会改用户工程，先征得同意；"
        "已经开着的 Unity 切回窗口后会自动编译加载）。action=create_project：新建工程（path、template=3d / urp / hdrp…、"
        "version 默认最新）并打开。action=select：多个 Unity 时指定操作哪一个（port 见 unity_status）。",
        {"action": {"type": "string", "enum": ["launch", "install", "create_project", "select"]},
         "project": {"type": "string", "description": "工程目录（含 Assets、ProjectSettings 的那个目录）"},
         "path": {"type": "string", "description": "create_project：新工程目录（不存在或为空）"},
         "template": {"type": "string", "description": "create_project：模板，默认 3d（内置渲染管线）；urp、hdrp 等见返回的可选列表"},
         "version": {"type": "string", "description": "Unity 版本（如 2022.3.62f2c1）。launch 默认按工程的 ProjectVersion.txt"},
         "port": {"type": "integer", "description": "select 时的实例端口"},
         "wait": {"type": "boolean", "description": "打开后等编辑器连上再返回（默认 true，最多 15 分钟）"}}, ["action"]),
    _fn("unity_get_editor_state", "Unity 编辑器当前状态：版本、工程、渲染管线（Built-in / URP / HDRP）、色彩空间、打开的场景（是否未保存）、"
        "选中的对象和资产、是否在 Play / 编译、场景视图相机、正在编辑的预制体。"),
    _fn("unity_list_objects", "列出已打开场景里的 GameObject（层级路径、激活、组件、子物体数、预制体来源），可按名字 / 组件 / 标签 / 子树过滤。"
        "正在编辑预制体时列的是预制体内容。",
        {"name_filter": {"type": "string"}, "component": {"type": "string", "description": "组件类型名包含此文本，如 Light、Collider"},
         "tag": {"type": "string"}, "root": {"type": "string", "description": "只列这个路径下的子树"},
         "include_inactive": {"type": "boolean", "description": "默认 true"}, "selected_only": {"type": "boolean"},
         "limit": {"type": "integer", "description": "默认 200，最多 1000"}}),
    _fn("unity_get_object", "一个 GameObject 的详情：世界 / 本地变换、包围盒、标签、层、组件列表；components 里点名的组件给出全部序列化属性"
        "（属性路径就是 unity_modify_objects 里 properties 的写法）。",
        {"object": {"type": "string"},
         "components": {"type": "array", "items": {"type": "string"}, "description": "要读属性的组件（类型名，* 为全部）"},
         "depth": {"type": "integer", "description": "嵌套属性展开层数，默认 2"}}, ["object"]),
    _fn("unity_create_object", "在当前场景创建 GameObject：空物体、基本体（primitive）或预制体 / 模型实例（asset）。"
        "可设父级、变换、标签、层、静态，加组件并设属性。走 Unity 撤销，用户能 Ctrl+Z。",
        {"name": {"type": "string"},
         "primitive": {"type": "string", "enum": ["cube", "sphere", "capsule", "cylinder", "plane", "quad"]},
         "asset": {"type": "string", "description": "预制体或模型的资产路径，如 Assets/Prefabs/Tree.prefab"},
         "parent": {"type": "string"}, "position": _VEC, "local_position": _VEC, "rotation": _ROT, "scale": {"description": "统一缩放或 [x,y,z]"},
         "tag": {"type": "string"}, "layer": {"type": "string"}, "static": {"type": "boolean"},
         "components": {"type": "array", "items": {"type": "string"}, "description": "要加的组件类型名，如 Rigidbody、BoxCollider、自己写的脚本类名"},
         "properties": _PROPS}),
    _fn("unity_modify_objects", "修改一个或多个 GameObject：position / local_position / offset / rotation / local_rotation / scale、"
        "name、parent（空串移到场景根）、active、tag、layer、static，add_components / remove_components，properties 设组件属性。"
        "单个属性失败不影响其它，失败的在 property_errors 里。走 Unity 撤销。",
        {"objects": _OBJS, "position": _VEC, "local_position": _VEC, "offset": _VEC, "rotation": _ROT, "local_rotation": _ROT,
         "scale": {"description": "统一缩放或 [x,y,z]（本地缩放）"}, "name": {"type": "string"}, "parent": {"type": "string"},
         "active": {"type": "boolean"}, "tag": {"type": "string"}, "layer": {"type": "string"}, "static": {"type": "boolean"},
         "add_components": {"type": "array", "items": {"type": "string"}},
         "remove_components": {"type": "array", "items": {"type": "string"}}, "properties": _PROPS}, ["objects"]),
    _fn("unity_delete_objects", "删除 GameObject（连同子物体）。走 Unity 撤销，用户能 Ctrl+Z。", {"objects": _OBJS}, ["objects"]),
    _fn("unity_select_objects", "在编辑器里选中 GameObject，focus=true（默认）时场景视图框住它们。",
        {"objects": _OBJS, "focus": {"type": "boolean"}}, ["objects"]),
    _fn("unity_list_assets", "列出工程资产（路径与类型），可按类型（Material、Texture2D、Prefab、Scene、Model、Script、Shader…）和名字过滤。",
        {"folder": {"type": "string", "description": "默认 Assets"}, "type": {"type": "string"},
         "name_filter": {"type": "string"}, "recursive": {"type": "boolean", "description": "默认 true"},
         "limit": {"type": "integer", "description": "默认 200"}}),
    _fn("unity_get_asset", "资产详情：模型（导入设置、网格面数、材质、动画片段）、贴图（尺寸、类型、sRGB、压缩）、"
        "材质（着色器和全部属性值）、预制体（根组件、子物体数）、其它资产的序列化属性。",
        {"path": {"type": "string"}, "dependencies": {"type": "boolean", "description": "同时列出直接依赖的资产"},
         "depth": {"type": "integer"}}, ["path"]),
    _fn("unity_import_files", "把外部文件或文件夹（FBX、OBJ、glTF、USD、贴图、音频…）复制进工程并导入。model_settings 设模型导入参数："
        "global_scale、use_file_scale、bake_axis_conversion、import_materials、extract_materials_to（把内嵌材质提取成可编辑的 .mat 到该文件夹）、"
        "generate_colliders、read_write、import_animation、animation_type（None / Legacy / Generic / Human）。"
        "从 Houdini 导出的模型先 run_skill('unity-import')。",
        {"files": {"type": "array", "items": {"type": "string"}, "description": "本机绝对路径"},
         "destination": {"type": "string", "description": "工程里的目标文件夹，默认 Assets/Imported"},
         "overwrite": {"type": "boolean"}, "model_settings": {"type": "object"}}, ["files"]),
    _fn("unity_open_scene", "打开场景（path=Assets/…/X.unity），或 new=true 新建场景（empty=true 不带相机和灯光；给 path 就同时保存到这里）。"
        "mode=additive 叠加打开。当前场景有未保存改动时会拒绝，先 unity_save 或传 discard_changes=true。",
        {"path": {"type": "string"}, "new": {"type": "boolean"}, "empty": {"type": "boolean"},
         "mode": {"type": "string", "enum": ["single", "additive"]}, "discard_changes": {"type": "boolean"}}),
    _fn("unity_save", "保存所有改过的场景（正在编辑的预制体也保存）和资产。未命名的新场景要给 path。",
        {"path": {"type": "string", "description": "未命名场景的保存路径，如 Assets/Scenes/Main.unity"}}),
    _fn("unity_capture_view", "截图看结果：source=scene（默认，场景视图的视角；给 frame 时改为框住这些对象，可调 pitch / yaw / margin），"
        "source=camera（场景里的相机，camera 给名字，省略用 Main Camera，就是游戏画面）。返回图片。"
        "ui=true（source=camera 且不 annotate 时默认开）把 Screen Space Overlay 的 Canvas 和 UI Toolkit 面板也画进截图（平时相机拍不到它们）。"
        "annotate=true 在图上画世界网格（视线中心下方的地面高度，坐标单位米，红线 X 轴、蓝线 Z 轴）并给看得见的物体标黄色编号，"
        "编号对应返回的 annotations（n、层级路径、图片像素坐标 screen、世界坐标 position）：讨论摆放、指认物体时用。",
        {"source": {"type": "string", "enum": ["scene", "camera"]}, "camera": {"type": "string"},
         "ui": {"type": "boolean", "description": "把 Overlay Canvas 和 UI Toolkit 面板画进截图（source=camera 默认 true；scene 或 annotate 时默认 false）"},
         "annotate": {"type": "boolean", "description": "画网格和物体编号"},
         "max_labels": {"type": "integer", "description": "annotate 时最多标几个物体，默认 40"},
         "frame": {"type": "array", "items": {"type": "string"}, "description": "要框住的对象"},
         "pitch": {"type": "number", "description": "frame 时的俯角（度，默认 25）"}, "yaw": {"type": "number", "description": "frame 时的朝向（度，默认 45）"},
         "margin": {"type": "number", "description": "frame 时的留边倍数，默认 1.2"},
         "width": {"type": "integer", "description": "默认 1280"}, "height": {"type": "integer", "description": "默认 720"}}),
    _fn("unity_read_console", "读 Unity 控制台消息（Bridge 加载后的，脚本重载后也保留）。after_seq 传上次返回的 last_seq 只看新的；"
        "level=error / warning / all。改完东西、进 Play 后用它看有没有报错。",
        {"after_seq": {"type": "integer"}, "level": {"type": "string", "enum": ["all", "warning", "error"]},
         "filter": {"type": "string"}, "limit": {"type": "integer", "description": "默认 100"}}),
    _fn("unity_play", "Play 模式：enter / exit / pause / resume / step。进入和退出会等状态切换完成（含脚本域重载）再返回。"
        "进入后用 unity_read_console 看运行日志、unity_capture_view(source='camera') 看游戏画面。",
        {"action": {"type": "string", "enum": ["enter", "exit", "pause", "resume", "step"]}}, ["action"]),
    _fn("unity_compile", "改了 C# 脚本后：刷新资产、等 Unity 编译完和脚本域重载完，返回编译错误 / 警告（文件、行号、信息）。"
        "有错误时 Unity 不会加载新脚本，修好再调一次。force=true 强制重新编译。",
        {"force": {"type": "boolean"}}),
    _fn("unity_api_search", "在这个 Unity 编辑器已加载的程序集里查类型和成员（UnityEngine / UnityEditor / 已装的包 / 工程脚本），"
        "带过时标记。不确定一个类或方法在这个版本里有没有、是不是已经过时时用。",
        {"query": {"type": "string"}, "members": {"type": "boolean", "description": "也搜成员名，默认 true"},
         "limit": {"type": "integer", "description": "默认 40"}}, ["query"]),
    _fn("unity_api_describe", "一个类型的全部公开属性、字段、方法签名（含过时说明），枚举给出全部值。",
        {"type": {"type": "string", "description": "完整类型名或类型名，如 UnityEngine.Light、PrefabUtility"},
         "member_filter": {"type": "string"}}, ["type"]),
    _fn("unity_execute_csharp", "在 Unity 编辑器里执行一段 C#（用编辑器自带的 Roslyn 编译，可用工程里的全部类型），专用工具做不到时用。"
        "默认 code 是方法体：已 using System / Linq / Collections.Generic / IO / UnityEngine / UnityEditor / SceneManagement，"
        "开头可以写额外的 using 行；最后 return 一个值会作为结果返回（Unity 对象返回名字和路径）。"
        "full_file=true 时 code 是完整源文件，要有一个 public static Run() 方法。Debug.Log 的输出一并返回。"
        "改场景时用 Undo.RecordObject / Undo.RegisterCreatedObjectUndo 让用户能撤销。不要写会弹模态对话框或死循环的代码。",
        {"code": {"type": "string"}, "full_file": {"type": "boolean"},
         "timeout": {"type": "integer", "description": "秒，默认 60"}}, ["code"]),
]

READONLY = {"unity_status", "unity_get_editor_state", "unity_list_objects", "unity_get_object", "unity_select_objects",
            "unity_list_assets", "unity_get_asset", "unity_capture_view", "unity_read_console", "unity_api_search",
            "unity_api_describe", "unity_compile", "unity_play"}
# 能和同轮其它只读调用一起执行的（纯读取；选择、编译、Play、姿势 / 时间线预览这类会改编辑器状态的不算）。
# 同一个 Unity 内仍按通道排队。功能区模块可各自声明 PARALLEL。
PARALLEL = {"unity_status", "unity_get_editor_state", "unity_list_objects", "unity_get_object", "unity_list_assets",
            "unity_get_asset", "unity_capture_view", "unity_read_console", "unity_api_search", "unity_api_describe"}


def _load_areas():
    """功能区（animation、terrain、ui…）各自一个 areas/<name>.py：TOOLS、READONLY，可选 handle(ctx, name, kw, client, stop)
    ——返回 None 时按通用方式转发给 Unity（工具名去掉 unity_ 前缀）。"""
    import importlib
    import pkgutil
    from houdini_agent.plugins.unity import areas
    mods = []
    for info in sorted(pkgutil.iter_modules(areas.__path__), key=lambda m: m.name):
        mods.append(importlib.import_module("houdini_agent.plugins.unity.areas." + info.name))
    return mods


_AREAS = _load_areas()
_AREA_OF = {}
for _m in _AREAS:
    TOOLS += _m.TOOLS
    READONLY |= set(getattr(_m, "READONLY", ()))
    PARALLEL |= set(getattr(_m, "PARALLEL", ()))
    for _t in _m.TOOLS:
        _AREA_OF[_t["function"]["name"]] = _m
_NAMES = {t["function"]["name"] for t in TOOLS}
CONFIRM = _NAMES - READONLY


_NOT_CONNECTED = ("没有连上 Unity 编辑器（没有带 Houdini Agent Bridge 的 Unity 在运行）。先调用 unity_status 看情况，"
                  "再用 unity_setup(action='launch', project=…) 打开工程。")


def _status() -> Dict[str, Any]:
    from houdini_agent.plugins.unity import client, setup
    editors = setup.find_editors()
    bridges = client.discover()
    running = setup.running_editors()
    recent = setup.recent_projects()
    advice = []
    if bridges:
        act = next((b for b in bridges if b.get("active")), bridges[0])
        if act.get("reloading"):
            advice.append("Unity（%s）正在编译脚本 / 重载，完成后自动可用；unity_* 工具会等它。" % (act.get("project_name") or ""))
        else:
            advice.append("已连接：%s（Unity %s，端口 %s）。" % (act.get("project_name") or act.get("project"), act.get("unity", ""), act["port"]))
        rev = int(act.get("bridge_rev") or 0)
        if rev and rev != setup.BRIDGE_REV and act.get("project"):
            advice.append("这个工程里的 Bridge 包是旧版（%d，当前 %d）：征得同意后 unity_setup(action='install', project=…) 更新，"
                          "Unity 会自动重编译。" % (rev, setup.BRIDGE_REV))
        if len(bridges) > 1:
            advice.append("有 %d 个 Unity 编辑器在线，换目标用 unity_setup(action='select', port=…)。" % len(bridges))
    elif running:
        projs = [r["project"] for r in running if r.get("project")]
        advice.append("有 Unity 编辑器在运行（%s），但没有连上：工程里还没装 Bridge 包，或脚本有编译错误。"
                      "征得同意后 unity_setup(action='install', project=…) 装包，然后请用户切回 Unity 窗口让它编译加载；"
                      "装过还连不上就让用户看 Unity 控制台有没有编译错误。" % (", ".join(projs) or "工程未知"))
    elif editors:
        advice.append("Unity 没在运行。用 unity_setup(action='launch', project=…) 打开工程（recent_projects 里有最近的工程），"
                      "或 action='create_project' 新建。")
    else:
        advice.append("没找到 Unity 编辑器。请用户用 Unity Hub 安装 Unity 2022.3 LTS 或更新版本。")
    old = [e["version"] for e in editors if not setup.supported(e["version"])]
    if old:
        advice.append("这些 Unity 版本太旧，不支持（需要 2022.3 及以上）：%s。" % ", ".join(old))
    return {"success": True, "result": {
        "editors": [{"version": e["version"], "editor": e["editor"]} for e in editors],
        "running": running,
        "connected": [{k: b.get(k) for k in ("port", "pid", "unity", "project", "project_name", "scene", "compiling", "playing",
                                             "reloading", "active", "bridge_rev")} for b in bridges],
        "recent_projects": recent,
        "editor_log": str(setup.editor_log()),
        "advice": " ".join(advice)}}


def _wait_kwargs(ctx, tool):
    prog = getattr(ctx, "app_tool_progress", None)
    return {"progress": (lambda text: prog(tool, text)) if prog else None,
            "should_stop": getattr(ctx, "app_stop_requested", None)}


def _launch(ctx, project: str, version: str, wait: bool) -> Dict[str, Any]:
    from houdini_agent.plugins.unity import client, setup
    if not project:
        return {"success": False, "error": "缺少 project（工程目录）。看 unity_status 的 recent_projects。"}
    if not setup.is_project(project):
        return {"success": False, "error": "不是 Unity 工程（没有 Assets / ProjectSettings）：%s" % project}
    norm = lambda x: os.path.normcase(os.path.abspath(str(x or "")))
    found = client.discover()
    same = next((b for b in found if norm(b.get("project")) == norm(project)), None)
    if same is not None:
        client.select(same["port"])
        return {"success": True, "result": "%s 已经在 Unity（pid %s，端口 %s）里开着并已连接，已切到它。" % (project, same.get("pid"), same["port"])}
    if any(norm(r.get("project")) == norm(project) for r in setup.running_editors()):
        return {"success": False, "error": "这个工程已经在一个没连上的 Unity 里开着（同一工程不能开两份）。"
                                           "征得同意后 unity_setup(action='install', project=…) 装 Bridge 包，再请用户切回 Unity 窗口。"}
    version = version or setup.project_version(project)
    editors = setup.find_editors()
    editor = setup.editor_for_version(version, editors)
    if editor is None:
        return {"success": False, "error": "没有安装工程用的 Unity %s（已安装：%s）。请用户在 Unity Hub 里安装这个版本；"
                                           "换别的版本打开会触发工程升级，要用户自己决定。"
                                           % (version or "?", ", ".join(e["version"] for e in editors) or "无")}
    if not setup.supported(version):
        return {"success": False, "error": "Unity %s 太旧，Houdini Agent 需要 2022.3 及以上" % version}
    installed = ""
    if setup.installed_rev(project) != setup.BRIDGE_REV:
        setup.install_package(project)
        installed = "已在工程里装好 Houdini Agent Bridge 包（Packages/%s），" % setup.PACKAGE
    before = {b.get("pid") for b in found}
    proc = setup.launch(project, editor)
    what = "%s已用 Unity %s 打开 %s" % (installed, editor["version"], project)
    if not wait:
        return {"success": True, "result": what + "。编辑器在加载，完成后用 unity_status 确认。"}
    state, info = setup.wait_for_bridge(project, exclude_pids=before, proc=proc, **_wait_kwargs(ctx, "unity_setup"))
    if state == "connected":
        return {"success": True, "result": "%s，并已连接（端口 %s）。" % (what, info["port"])}
    if state == "failed":
        return {"success": False, "error": "%s，但没能连上：%s" % (what, info)}
    if state == "stopped":
        return {"success": False, "error": "用户已停止等待。%s，编辑器可能还在加载，稍后用 unity_status 查看。" % what}
    return {"success": True, "result": "%s。等了 15 分钟还没连上，最后的阶段：%s。完成后会自动可用，稍后用 unity_status 确认。" % (what, info)}


def _setup(kw, ctx=None) -> Dict[str, Any]:
    from houdini_agent.plugins.unity import client, setup
    action = str(kw.get("action") or "")
    project = str(kw.get("project") or "").strip()
    if action == "launch":
        return _launch(ctx, project, str(kw.get("version") or "").strip(), kw.get("wait", True))
    if action == "install":
        if not project:
            act = client.active()
            project = str((act or {}).get("project") or "")
        if not project:
            return {"success": False, "error": "缺少 project（工程目录）"}
        try:
            dest = setup.install_package(project)
        except Exception as e:
            return {"success": False, "error": "安装失败：%s" % e}
        running = any(os.path.normcase(os.path.abspath(r.get("project") or "")) == os.path.normcase(os.path.abspath(project))
                      for r in setup.running_editors())
        tail = ("这个工程正开着：请用户切回 Unity 窗口，它会自动编译并加载，之后 unity_status 确认已连接。" if running
                else "之后用 unity_setup(action='launch', project=…) 打开即可连上。")
        return {"success": True, "result": "已把 Bridge 包装到 %s。%s" % (dest, tail)}
    if action == "select":
        port = int(kw.get("port") or 0)
        if not any(b["port"] == port for b in client.discover()):
            return {"success": False, "error": "端口 %s 上没有 Unity（用 unity_status 查看）" % port}
        client.select(port)
        return {"success": True, "result": "之后的 unity_* 工具操作端口 %d 上的 Unity。" % port}
    if action == "create_project":
        path = str(kw.get("path") or "").strip()
        if not path:
            return {"success": False, "error": "缺少 path（新工程目录）"}
        editors = [e for e in setup.find_editors() if setup.supported(e["version"])]
        ver = str(kw.get("version") or "").strip()
        editor = setup.editor_for_version(ver, editors) if ver else (editors[0] if editors else None)
        if editor is None:
            return {"success": False, "error": "没有可用的 Unity 2022.3+（%s）" % (ver or "请用户在 Unity Hub 安装")}
        prog = getattr(ctx, "app_tool_progress", None)
        if prog:
            prog("unity_setup", "正在用 Unity %s 新建工程（批处理模式，几分钟）" % editor["version"])
        try:
            proj = setup.create_project(path, editor, str(kw.get("template") or "3d"))
        except Exception as e:
            return {"success": False, "error": "新建工程失败：%s" % e,
                    "templates": [t["id"] for t in setup.templates(editor)]}
        res = _launch(ctx, proj, editor["version"], kw.get("wait", True))
        if res.get("success"):
            res["result"] = "已新建工程 %s。%s" % (proj, res["result"])
        return res
    return {"success": False, "error": "未知 action：%s（launch / install / create_project / select）" % action}


def _await_play(client, res, want_playing: bool, should_stop=None) -> Dict[str, Any]:
    """Play 的进出在下一帧生效，且通常伴随脚本域重载：等状态真正切换再返回（最多 120 秒）。"""
    if not (isinstance(res, dict) and res.get("success")):
        return res
    deadline = time.time() + 120
    while time.time() < deadline:
        time.sleep(1.0)
        act = client.active()
        if act and not act.get("reloading") and bool(act.get("playing")) == want_playing and not act.get("compiling"):
            return {"success": True, "playing": want_playing,
                    "note": ("已进入 Play：unity_read_console 看日志，unity_capture_view(source='camera') 看画面，结束用 unity_play(action='exit')"
                             if want_playing else "已退出 Play（Play 里对场景的改动 Unity 会丢弃）")}
        if should_stop is not None and should_stop():
            break
    return {"success": False, "error": "请求了%s Play，但 120 秒内状态没有变化；unity_read_console(level='error') 看原因"
                                       % ("进入" if want_playing else "退出")}


def _compile(client, kw, should_stop=None) -> Dict[str, Any]:
    before = client.call("compile_messages", {})
    res = client.call("compile", {"force": bool(kw.get("force"))})
    if not res.get("success"):
        return res
    act = client.active()
    pid = int((act or {}).get("pid") or 0)
    deadline = time.time() + 10         # 编译可能下一帧才开始：看到开始（或确认没有要编译的）再等结束
    while time.time() < deadline:
        act = next((x for x in client.discover() if int(x.get("pid") or 0) == pid), None)
        if act is None:
            break
        if act.get("reloading") or act.get("compiling"):
            client.wait_ready(pid, should_stop=should_stop)
            break
        now = client.call("compile_messages", {})
        if now.get("started") != before.get("started") and now.get("finished"):
            break
        if not res.get("compiling") and time.time() > deadline - 7:
            break                       # 3 秒内没开始编译：没有脚本改动
        time.sleep(0.5)
    last = client.call("compile_messages", {})
    msgs = last.get("messages") or []
    errors = [m for m in msgs if m.get("type") == "error"]
    return {"success": True, "status": "有编译错误，Unity 没有加载新脚本" if errors else "编译通过",
            "errors": errors, "warnings": [m for m in msgs if m.get("type") == "warning"][:30],
            "last_compile": {"started": last.get("started") or "", "finished": last.get("finished") or ""}}


def on_stop() -> None:
    from houdini_agent.plugins.unity import client
    for reg in client.registrations():
        try:
            client.BridgeClient(port=int(reg.get("port") or 0)).request("stop", timeout=2.0)
        except Exception:
            pass


def handle(ctx, name: str, kw: dict):
    if name not in _NAMES:
        return None
    kw = kw or {}
    if name == "unity_status":
        return _status()
    if name == "unity_setup":
        return _setup(kw, ctx)
    from houdini_agent.plugins.unity import client
    stop = getattr(ctx, "app_stop_requested", None)
    try:
        if name == "unity_compile":
            return _compile(client, kw, stop)
        area = _AREA_OF.get(name)
        if area is not None and hasattr(area, "handle"):
            res = area.handle(ctx, name, kw, client, stop)
            if res is not None:
                return res
        if name == "unity_import_files":
            missing = [f for f in kw.get("files") or [] if not Path(str(f)).exists()]
            if missing:
                return {"success": False, "error": "文件不存在：%s" % ", ".join(missing)}
        res = client.call(name[len("unity_"):], kw, should_stop=stop)
        if name == "unity_play" and kw.get("action") in ("enter", "exit"):
            return _await_play(client, res, kw.get("action") == "enter", stop)
        return res
    except LookupError:
        return {"success": False, "error": _NOT_CONNECTED}
    except client.BridgeBusyError as e:
        return {"success": False, "busy": True, "error": str(e)}
    except client.BridgeNoReplyError as e:
        return {"success": False, "busy": True,
                "error": "Unity 暂时没有回应（%s）。调用可能仍在执行，稍后先用只读工具确认，不要重复发起。" % e}
    except Exception as e:
        return {"success": False, "error": "Unity 连接出错：%s" % e}
