# -*- coding: utf-8 -*-
"""blender_transfer：Blender 和 Houdini / UE / Unity / Meshy 资产库之间直接搬资产。

Houdini 一侧的代码由这里生成，经 ctx.app_houdini_python 在 Houdini 主线程里执行（App 受信代码，不过模型代码的检查）；
UE / Unity 一侧调它们自己的 ue_import_files / unity_import_files（经 ctx.app_run_tool，走完整的确认和执行链）；
Blender 一侧走 Bridge 的 import_files / export。中间文件放在 App 缓存（或 keep_dir）里。

引擎用的 FBX 设置是实测过的（Blender 4.5 → UE 5.7 / Unity 2022.3，Blender (5,7,0) 处 2×1×3 m 的盒子）：
- UE：Blender 默认 FBX 设置即可 → UE 里 x 500..700、y -800..-700、z 0..300 cm（UE 导入时把物体位置烘进网格）。
- Unity：默认设置会多出 X -90° 旋转和 100 倍缩放；FBX_SCALE_ALL + bake_space_transform → 位置 (-5,0,-7)、无旋转、缩放 1。
  带骨架时 bake_space_transform 不可靠，只用 FBX_SCALE_ALL：缩放 1、位置和尺寸一致，骨架根节点带 X -90°（Unity 里常见、
  不影响显示和动画）；Unity 的 Bake Axis Conversion 会让位置转 180°，不要开。
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

from houdini_agent.utils.mcp.naming import asset_name, node_name

H2B_FORMATS = ("glb", "fbx", "abc", "usd")
B2H_FORMATS = ("glb", "abc", "usd")

# Blender 导出选项：给 Houdini 用的文件统一 Y 朝上
_BLENDER_EXPORT_OPTIONS = {
    "glb": {"export_yup": True, "export_apply": True},
    "abc": {},
    "usd": {"convert_orientation": True, "export_global_forward_selection": "NEGATIVE_Z",
            "export_global_up_selection": "Y"},
}


_FBX_COMMON = {"mesh_smooth_type": "FACE", "add_leaf_bones": False, "use_tspace": True}
ENGINE_FBX = {
    "ue": dict(_FBX_COMMON),
    "unity": dict(_FBX_COMMON, apply_scale_options="FBX_SCALE_ALL", bake_space_transform=True,
                  axis_forward="-Z", axis_up="Y"),
}
_UNITY_RIG = dict(_FBX_COMMON, apply_scale_options="FBX_SCALE_ALL", axis_forward="-Z", axis_up="Y")
_ENGINE_TOOL = {"ue": "ue_import_files", "unity": "unity_import_files"}
_HAS_RIG = """
import json
names = json.loads(%r) or [o.name for o in C.scene.objects]
objs = [D.objects[n] for n in names if n in D.objects]
_result = any(o.type == 'ARMATURE' or (o.type == 'MESH' and o.find_armature() is not None) for o in objs)
"""
_ENGINE_NAME = {"ue": "UE", "unity": "Unity"}


# 引擎里资产名还能用的符号：UE 会把点换成下划线（Cube.001 和 Cube_001 变成同一个资产），所以不留点
_ENGINE_KEEP = {"ue": "-", "unity": "-."}


def _export_name(kw: Dict[str, Any], objs: List[str]) -> str:
    """这次传输的名字：给了 name 用 name；单个物体用物体名；多个物体按物体组合区分，免得两批不同的东西互相覆盖。"""
    if kw.get("name"):
        return str(kw["name"])
    if len(objs) > 1:
        return "from_blender_%s" % hashlib.sha1("\n".join(sorted(objs)).encode("utf-8")).hexdigest()[:6]
    return objs[0] if objs else "from_blender"


def _spec(spec: dict) -> str:
    return "import json\nSPEC = json.loads(%r)\n" % json.dumps(spec)


def houdini_export_code(nodes: List[str], folder: str, fmt: str, frame_range=None) -> str:
    """在 Houdini 里把每个节点导出成一个文件；_result = {"files": [...], "errors": [...]}。"""
    spec = {"nodes": nodes, "folder": folder, "fmt": fmt, "range": list(frame_range) if frame_range else None}
    return _spec(spec) + r'''
import os
import re
os.makedirs(SPEC["folder"], exist_ok=True)
files, errors = [], []
out_net = hou.node("/out")
for path in SPEC["nodes"]:
    node = hou.node(path)
    if node is None:
        errors.append("找不到节点 %s" % path)
        continue
    cat = node.type().category().name()
    base = re.sub(r"[^A-Za-z0-9_.-]+", "_", path.strip("/").replace("/", "_")) or "asset"
    fmt = SPEC["fmt"]
    target = os.path.join(SPEC["folder"], base + "." + fmt).replace("\\", "/")
    if target in files:                         # /obj/a/b 和 /obj/a_b
        target = "%s_%d.%s" % (target[:-len(fmt) - 1], len(files), fmt)
    rop = None
    try:
        if fmt == "usd":
            if cat != "Lop":
                errors.append("%s 是 %s 节点；usd 要给 LOP 节点（SOP / OBJ 用 glb、fbx 或 abc）" % (path, cat))
                continue
            rop = out_net.createNode("usd", "__houdini_agent_transfer")
            rop.parm("loppath").set(path)
            rop.parm("lopoutput").set(target)
        elif cat not in ("Sop", "Object"):
            errors.append("%s 是 %s 节点；要 SOP 或 OBJ 节点" % (path, cat))
            continue
        elif fmt == "glb":
            rop = out_net.createNode("gltf", "__houdini_agent_transfer")
            rop.parm("file").set(target)
            if cat == "Sop":
                rop.parm("usesoppath").set(1)
                rop.parm("soppath").set(path)
            else:
                rop.parm("objpath").set(node.parent().path())
                rop.parm("objects").set(node.path())
        elif fmt == "fbx":
            rop = out_net.createNode("filmboxfbx", "__houdini_agent_transfer")
            rop.parm("sopoutput").set(target)
            rop.parm("startnode").set(path)
            rop.parm("exportkind").set(0)           # 二进制：Blender 不读 ASCII FBX
            rop.parm("convertunits").set(1)         # 写进 FBX 的单位与场景一致（米），否则 Blender 按厘米缩小 100 倍
        elif fmt == "abc":
            rop = out_net.createNode("alembic", "__houdini_agent_transfer")
            rop.parm("filename").set(target)
            if cat == "Sop":
                rop.parm("use_sop_path").set(1)
                rop.parm("sop_path").set(path)
            else:
                rop.parm("root").set(node.parent().path())
                rop.parm("objects").set(node.path())
        if SPEC["range"] and rop.parm("trange") is not None:
            rop.parm("trange").set(1)
            rop.parmTuple("f").set((SPEC["range"][0], SPEC["range"][1], 1))
        rop.render()
        errs = rop.errors()
        if errs:
            errors.append("%s：%s" % (path, "; ".join(errs)))
        elif not os.path.exists(target):
            errors.append("%s：导出后没有生成文件" % path)
        else:
            files.append(target)
    except hou.Error as e:
        errors.append("%s：%s" % (path, e.instanceMessage()))
    finally:
        if rop is not None:
            rop.destroy()
_result = {"files": files, "errors": errors}
'''


def houdini_import_code(files: List[str], fmt: str, parent: str, name: str) -> str:
    spec = {"files": files, "fmt": fmt, "parent": parent, "name": name}
    return _spec(spec) + r'''
net = hou.node(SPEC["parent"])
if net is None:
    raise hou.OperationFailed("找不到网络 %s" % SPEC["parent"])
geo = net.createNode("geo", SPEC["name"])
loaders = []
for f in SPEC["files"]:
    fmt = SPEC["fmt"]
    if fmt == "glb":
        n = geo.createNode("gltf")
        n.parm("filename").set(f)
    elif fmt == "abc":
        n = geo.createNode("alembic")
        n.parm("fileName").set(f)
        n.parm("loadmode").set("houdini")       # 解包成可编辑的多边形
        n.parm("polysoup").set("none")
    else:
        n = geo.createNode("usdimport")
        n.parm("filepath1").set(f)
        n.parm("input_unpack").set(1)
        n.parm("unpack_geomtype").set("polygons")
    loaders.append(n)
last = loaders[0]
if len(loaders) > 1:
    last = geo.createNode("merge")
    for i, n in enumerate(loaders):
        last.setInput(i, n)
out = geo.createNode("null", "OUT")
out.setInput(0, last)
out.setDisplayFlag(True)
out.setRenderFlag(True)
geo.layoutChildren()
g = out.geometry()
bb = g.boundingBox()
_result = {"node": geo.path(), "output": out.path(), "points": len(g.points()), "prims": len(g.prims()),
           "size": [round(v, 4) for v in bb.sizevec()], "center": [round(v, 4) for v in bb.center()], "errors": [e for n in loaders for e in n.errors()]}
'''


def _meshy_to_blender(kw: Dict[str, Any], blender_call) -> Dict[str, Any]:
    aid = str(kw.get("meshy_id") or "").strip()
    if not aid:
        return {"success": False, "error": "meshy_to_blender 需要 meshy_id（资产库里的 id，用 meshy_library_search 找）"}
    try:
        from houdini_agent.meshy import library as lib
    except Exception as e:
        return {"success": False, "error": "Meshy 资产库不可用：%s" % e}
    try:
        got = lib.ensure_model(aid, "glb", textures=False)
    except Exception as e:
        return {"success": False, "error": "下载 Meshy 模型失败：%s" % e}
    res = blender_call("import_files", {"files": [got["model"]], "collection": kw.get("collection") or "From_Meshy"})
    if not res.get("success"):
        return {"success": False, "error": "已下载 %s，但 Blender 导入失败：%s" % (got["model"], res.get("error"))}
    out = dict(res.get("result") or {})
    out["file"] = got["model"]
    out["note"] = "GLB 自带 PBR 贴图；Meshy 模型按真实尺寸生成时单位是米。"
    return {"success": True, "result": out}


def _blender_to_engine(ctx: Any, engine: str, kw: Dict[str, Any], folder: Path, blender_call) -> Dict[str, Any]:
    run_tool = getattr(ctx, "app_run_tool", None)
    if run_tool is None:
        return {"success": False, "error": "这里调不了 %s 的工具（要在 Houdini Agent 主程序里用）" % _ENGINE_NAME[engine]}
    objs = [str(o) for o in kw.get("objects") or []]
    path = folder / (asset_name(_export_name(kw, objs), _ENGINE_KEEP[engine]) + ".fbx")
    opts, rig = dict(ENGINE_FBX[engine]), False
    if engine == "unity":
        chk = blender_call("execute_python", {"code": _HAS_RIG % json.dumps(objs)})
        rig = bool(((chk.get("result") or {}).get("result")) if chk.get("success") else False)
        if rig:
            opts = dict(_UNITY_RIG)
    args = {"path": str(path), "options": opts}
    if objs:
        args["objects"] = objs
    res = blender_call("export", args)
    if not res.get("success"):
        return {"success": False, "error": "Blender 导出失败：%s" % res.get("error")}
    imp = {"files": [str(path)], "replace" if engine == "ue" else "overwrite": True}      # 再传一次就更新同一个资产
    if kw.get("destination"):
        imp["destination"] = str(kw["destination"])
    r = run_tool(_ENGINE_TOOL[engine], **imp)
    if not isinstance(r, dict) or not r.get("success"):
        err = r.get("error") if isinstance(r, dict) else r
        return {"success": False, "error": "已从 Blender 导出 %s，但 %s 导入失败：%s" % (path, _ENGINE_NAME[engine], err)}
    # UE 的结果在 result 里，Unity 的平铺在最外层
    got = r["result"] if isinstance(r.get("result"), dict) else {
        k: v for k, v in r.items() if k not in ("success", "result", "error") and not k.startswith("_")}
    missed = got.get("skipped") or got.get("failed")
    if missed:
        return {"success": False, "error": "已从 Blender 导出 %s，但 %s 没有导入它：%s" % (
            path, _ENGINE_NAME[engine], json.dumps(missed, ensure_ascii=False))}
    axes = ("Z 朝上、厘米；物体位置会烘进网格" if engine == "ue"
            else "Y 朝上、米、缩放 1；带骨架，骨架根节点在 Unity 里有 X -90° 旋转，属正常" if rig
            else "Y 朝上、米，无多余旋转，缩放 1")
    return {"success": True, "result": {"file": str(path), "exported": res.get("result") or {},
                                        "imported": got or r.get("result"),
                                        "axes": "已按 %s 换算坐标和单位（%s）" % (_ENGINE_NAME[engine], axes)}}


def run(ctx: Any, kw: Dict[str, Any], blender_call: Callable[[str, dict], dict]) -> Dict[str, Any]:
    direction = str(kw.get("direction") or "")
    if direction == "meshy_to_blender":
        return _meshy_to_blender(kw, blender_call)
    keep = kw.get("keep_dir")
    if keep:
        folder = Path(str(keep)).expanduser().resolve()
    else:
        base = Path(ctx.app_cache_dir()) if hasattr(ctx, "app_cache_dir") else Path.home()
        folder = base / "transfer" / time.strftime("%Y%m%d_%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)
    if direction in ("blender_to_ue", "blender_to_unity"):
        return _blender_to_engine(ctx, direction[len("blender_to_"):], kw, folder, blender_call)
    houdini = getattr(ctx, "app_houdini_python", None)
    if houdini is None:
        return {"success": False, "error": "这里没有连着 Houdini（Houdini 互传要在 Houdini Agent 主程序里、Houdini 已连接时用）"}

    if direction == "houdini_to_blender":
        fmt = str(kw.get("format") or "glb").lower()
        if fmt not in H2B_FORMATS:
            return {"success": False, "error": "format 只能是 %s" % " / ".join(H2B_FORMATS)}
        nodes = [str(n) for n in kw.get("houdini_nodes") or [] if str(n).strip()]
        if not nodes:
            return {"success": False, "error": "houdini_to_blender 需要 houdini_nodes（SOP / OBJ / LOP 节点路径）"}
        r = houdini(houdini_export_code(nodes, folder.as_posix(), fmt, kw.get("frame_range")), timeout=900)
        if not r.get("success"):
            return {"success": False, "error": "Houdini 导出失败：%s" % (r.get("error") or r.get("stdout") or "未知原因")}
        val = r.get("value") or {}
        files, errors = val.get("files") or [], val.get("errors") or []
        if not files:
            return {"success": False, "error": "Houdini 没有导出任何文件：%s" % "; ".join(errors)}
        res = blender_call("import_files", {"files": files, "collection": kw.get("collection") or "From_Houdini"})
        if not res.get("success"):
            return {"success": False, "error": "已导出 %s，但 Blender 导入失败：%s" % (", ".join(files), res.get("error"))}
        out = dict(res.get("result") or {})
        out["files"] = files
        if errors:
            out["houdini_errors"] = errors
        return {"success": True, "result": out}

    if direction == "blender_to_houdini":
        fmt = str(kw.get("format") or "glb").lower()
        if fmt not in B2H_FORMATS:
            return {"success": False, "error": "blender_to_houdini 的 format 只能是 %s（fbx 用 blender_export 导出后在 Houdini 里用 "
                                               "FBX 导入）" % " / ".join(B2H_FORMATS)}
        objs = [str(o) for o in kw.get("objects") or []]
        ext = {"glb": "glb", "abc": "abc", "usd": "usdc"}[fmt]
        path = folder / ("%s.%s" % (node_name(_export_name(kw, objs)), ext))
        args = {"path": str(path), "options": dict(_BLENDER_EXPORT_OPTIONS[fmt])}
        if objs:
            args["objects"] = objs
        res = blender_call("export", args)
        if not res.get("success"):
            return {"success": False, "error": "Blender 导出失败：%s" % res.get("error")}
        name = node_name(kw.get("name") or "from_blender")
        r = houdini(houdini_import_code([path.as_posix()], fmt, str(kw.get("houdini_parent") or "/obj"), name), timeout=600,
                    undo_label="Houdini Agent: 从 Blender 导入")
        if not r.get("success"):
            return {"success": False, "error": "已从 Blender 导出 %s，但 Houdini 导入失败：%s" % (path, r.get("error") or r.get("stdout"))}
        out = dict(r.get("value") or {})
        out["file"] = str(path)
        out["exported"] = (res.get("result") or {})
        return {"success": True, "result": out}

    return {"success": False, "error": "direction 只能是 houdini_to_blender / blender_to_houdini / blender_to_ue / "
                                       "blender_to_unity / meshy_to_blender"}
