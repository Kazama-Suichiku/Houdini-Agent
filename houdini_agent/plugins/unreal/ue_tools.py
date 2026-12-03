# -*- coding: utf-8 -*-
"""UE 侧工具实现（在游戏线程执行，只依赖标准库 + unreal）。

dispatch(name, args, stop_event) -> {"success": bool, "result" | "error", ...}
会改动场景的工具包在撤销事务里，编辑器里一次 Ctrl+Z 撤销（execute_python 涨内存太多时丢弃这次的撤销记录）。
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import time
import traceback
from contextlib import redirect_stderr, redirect_stdout

import unreal

MAX_LIST = 500


# ─────────────────────────── 工具函数 ───────────────────────────

def _ok(result, **extra):
    out = {"success": True, "result": result}
    out.update(extra)
    return out


def _err(msg):
    return {"success": False, "error": msg}


def _actor_sub():
    return unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def _level_sub():
    return unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)


def _world():
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()


def _js(v, depth=0):
    """unreal 值 → JSON 可序列化。"""
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if depth > 3:
        return str(v)
    if isinstance(v, unreal.Vector):
        return [round(v.x, 4), round(v.y, 4), round(v.z, 4)]
    if isinstance(v, unreal.Rotator):
        return {"pitch": round(v.pitch, 4), "yaw": round(v.yaw, 4), "roll": round(v.roll, 4)}
    if isinstance(v, (unreal.LinearColor,)):
        return [v.r, v.g, v.b, v.a]
    if isinstance(v, unreal.Color):
        return [v.r, v.g, v.b, v.a]
    if isinstance(v, unreal.Name) or isinstance(v, unreal.Text):
        return str(v)
    if isinstance(v, unreal.EnumBase):
        return getattr(v, "name", str(v))
    if isinstance(v, unreal.Object):
        try:
            return v.get_path_name()
        except Exception:
            return str(v)
    if isinstance(v, (list, tuple, unreal.Array)):
        return [_js(x, depth + 1) for x in list(v)[:200]]
    if isinstance(v, (dict, unreal.Map)):
        return {str(_js(k, depth + 1)): _js(x, depth + 1) for k, x in list(dict(v).items())[:200]}
    if isinstance(v, unreal.StructBase):
        out = {}
        for k in dir(v):
            if k.startswith("_"):
                continue
            try:
                x = getattr(v, k)
            except Exception:
                continue
            if callable(x):
                continue
            out[k] = _js(x, depth + 1)
        return out or str(v)
    return str(v)


def _vec(v, default=None):
    if v is None:
        return default
    if isinstance(v, dict):
        return unreal.Vector(float(v.get("x", 0)), float(v.get("y", 0)), float(v.get("z", 0)))
    x, y, z = (list(v) + [0, 0, 0])[:3]
    return unreal.Vector(float(x), float(y), float(z))


def _rot(v, default=None):
    """[pitch, yaw, roll] 或 {"pitch","yaw","roll"}。"""
    if v is None:
        return default
    if isinstance(v, dict):
        return unreal.Rotator(pitch=float(v.get("pitch", 0)), yaw=float(v.get("yaw", 0)), roll=float(v.get("roll", 0)))
    p, y, r = (list(v) + [0, 0, 0])[:3]
    return unreal.Rotator(pitch=float(p), yaw=float(y), roll=float(r))


def _coerce(current, value):
    """按属性当前值的类型转换 JSON 值。"""
    if isinstance(current, unreal.Vector):
        return _vec(value)
    if isinstance(current, unreal.Rotator):
        return _rot(value)
    if isinstance(current, unreal.LinearColor) and isinstance(value, (list, tuple)):
        c = (list(value) + [1, 1, 1, 1])[:4]
        return unreal.LinearColor(*[float(x) for x in c])
    if isinstance(current, unreal.EnumBase) and isinstance(value, str):
        return getattr(type(current), value.upper(), getattr(type(current), value, value))
    if isinstance(value, str) and value.startswith("/") and (current is None or isinstance(current, unreal.Object)):
        obj = unreal.load_asset(value) or unreal.load_object(None, value)
        if obj is None:
            raise ValueError("找不到资产 %s" % value)
        return obj
    return value


def _get_prop(obj, name):
    """读属性；actor 上没有的去根组件上读（intensity、mobility 等在组件上）。"""
    try:
        return _js(obj.get_editor_property(name))
    except Exception as e:
        root = getattr(obj, "root_component", None) if isinstance(obj, unreal.Actor) else None
        if root is not None:
            try:
                return _js(root.get_editor_property(name))
            except Exception:
                pass
        return "<读取失败: %s>" % e


def _set_props(obj, props):
    """逐个设置属性；actor 上没有的属性落到它的根组件（mobility 等在组件上）。
    返回 (设置成功的, {属性: 错误})——一个失败不影响其它。"""
    done, errors = [], {}
    for k, v in (props or {}).items():
        targets = [obj]
        if isinstance(obj, unreal.Actor) and obj.root_component is not None:
            targets.append(obj.root_component)
        last = None
        for tgt in targets:
            try:
                cur = tgt.get_editor_property(k)
            except Exception as e:
                last = e
                continue
            try:
                tgt.set_editor_property(k, _coerce(cur, v))
                done.append(k if tgt is obj else "%s.%s" % (tgt.get_name(), k))
                last = None
            except Exception as e:
                last = e
            break
        if last is not None:
            errors[k] = str(last)
    return done, errors


def _actor_brief(a):
    try:
        loc = a.get_actor_location()
    except Exception:
        loc = None
    folder = str(a.get_folder_path() or "")
    return {"label": a.get_actor_label(), "name": a.get_name(), "class": a.get_class().get_name(),
            "location": _js(loc), "folder": "" if folder == "None" else folder}


def _all_actors():
    return list(_actor_sub().get_all_level_actors() or [])


# ── World Partition：编辑器只加载视口附近的 actor，get_all_level_actors 只返回已加载的 ──

def _wp_descs():
    """World Partition 关卡里全部 actor 的描述（已加载和未加载）；不是 WP 关卡时为空。"""
    try:
        return list(unreal.WorldPartitionBlueprintLibrary.get_actor_descs() or [])
    except Exception:
        return []


def _guid_key(g):
    return g.export_text() if g is not None else ""     # Python 里 Guid 的 == 恒为 False


def _unloaded_descs(descs=None):
    descs = _wp_descs() if descs is None else descs
    if not descs:
        return []
    loaded = set()
    for a in _all_actors():
        try:
            loaded.add(_guid_key(a.get_editor_property("actor_guid")))
        except Exception:
            pass
    return [d for d in descs if _guid_key(d.get_editor_property("guid")) not in loaded]


def _desc_brief(d):
    cls = d.get_editor_property("native_class")
    b = d.get_editor_property("bounds")
    c = (b.min + b.max) * 0.5
    return {"label": str(d.get_editor_property("label")), "name": str(d.get_editor_property("name")),
            "class": cls.get_name() if cls else "", "location": _js(c), "loaded": False}


def _find_actors(ids):
    """按 label / 名字 / 完整路径找 actor；返回 (找到的, 没找到的 id)。
    World Partition 关卡里没加载的 actor 也找：按描述匹配后加载它（和在大纲里双击未加载的 actor 一样）。"""
    ids = [str(x) for x in (ids or []) if str(x).strip()]

    def search(actors, wanted):
        found, missing = [], []
        for i in wanted:
            hit = [a for a in actors if a.get_actor_label() == i or a.get_name() == i or a.get_path_name() == i]
            if hit:
                found.extend(x for x in hit if x not in found)
            else:
                missing.append(i)
        return found, missing

    found, missing = search(_all_actors(), ids)
    if missing:
        unloaded = _unloaded_descs()
        guids = [d.get_editor_property("guid") for d in unloaded
                 if str(d.get_editor_property("label")) in missing or str(d.get_editor_property("name")) in missing]
        if guids:
            unreal.WorldPartitionBlueprintLibrary.load_actors(guids)
            more, missing = search(_all_actors(), missing)
            found.extend(x for x in more if x not in found)
    return found, missing


def _load_class(name):
    name = str(name or "").strip()
    if not name:
        return None
    if name.startswith("/"):
        cls = unreal.load_class(None, name)
        if cls is None:
            bp = unreal.load_asset(name)
            cls = getattr(bp, "generated_class", lambda: None)() if bp else None
        return cls
    cls = getattr(unreal, name, None)
    if cls is not None and hasattr(cls, "static_class"):
        return cls.static_class()
    return unreal.load_class(None, "/Script/Engine.%s" % name)


# ─────────────────────────── 工具 ───────────────────────────

def _wp_state():
    descs = _wp_descs()
    if not descs:
        return {}
    return {"world_partition": {"actors": len(descs), "unloaded": len(_unloaded_descs(descs)),
                                "note": "World Partition 关卡：actor_count 只算已加载的。ue_list_actors(include_unloaded=true) 列出全部；"
                                        "按名字操作未加载的 actor 时会自动加载它"}}


def get_editor_state(args, stop):
    sel = list(_actor_sub().get_selected_level_actors() or [])
    world = _world()
    try:
        pie = bool(_level_sub().is_in_play_in_editor())
    except Exception:
        pie = None
    cam = None
    try:
        loc, rot = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_level_viewport_camera_info()
        cam = {"location": _js(loc), "rotation": _js(rot)}
    except Exception:
        pass
    dirty = []
    try:
        dirty = [p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()][:50] + \
                [p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages()][:20]
    except Exception:
        pass
    return _ok({
        "engine": unreal.SystemLibrary.get_engine_version(),
        "project": unreal.Paths.convert_relative_path_to_full(unreal.Paths.get_project_file_path()),
        "level": world.get_path_name() if world else "",
        "actor_count": len(_all_actors()),
        **_wp_state(),
        "selected": [_actor_brief(a) for a in sel[:50]],
        "play_in_editor": pie,
        "viewport_camera": cam,
        "unsaved_packages": dirty,
    })


def list_actors(args, stop):
    cls = str(args.get("class_filter") or "").lower()
    name = str(args.get("name_filter") or "").lower()
    folder = str(args.get("folder") or "")
    limit = min(int(args.get("limit") or 200), MAX_LIST)
    src = _actor_sub().get_selected_level_actors() if args.get("selected_only") else _all_actors()
    out = []

    def keep(b):
        if cls and cls not in b["class"].lower():
            return False
        if name and name not in b["label"].lower() and name not in b["name"].lower():
            return False
        return not folder or b.get("folder", "").startswith(folder)

    for a in src or []:
        b = _actor_brief(a)
        if keep(b):
            out.append(b)
    res = {"count": len(out), "actors": out[:limit], "truncated": len(out) > limit}
    if not args.get("selected_only"):
        unloaded = [b for b in map(_desc_brief, _unloaded_descs()) if keep(b)]
        if unloaded:
            res["unloaded_count"] = len(unloaded)
            if args.get("include_unloaded"):
                res["unloaded"] = unloaded[:limit]
            else:
                res["note"] = ("World Partition：另有 %d 个符合条件的 actor 在未加载的区域（include_unloaded=true 列出；"
                               "按名字操作时会自动加载）" % len(unloaded))
    return _ok(res)


def get_actor(args, stop):
    found, missing = _find_actors([args.get("actor")])
    if not found:
        return _err("找不到 actor %s（用 ue_list_actors 查 label）" % args.get("actor"))
    a = found[0]
    d = _actor_brief(a)
    d.update({"path": a.get_path_name(), "rotation": _js(a.get_actor_rotation()), "scale": _js(a.get_actor_scale3d()),
              "hidden_in_editor": a.is_temporarily_hidden_in_editor()})
    try:
        origin, extent = a.get_actor_bounds(False)
        d["bounds"] = {"origin": _js(origin), "extent": _js(extent)}
    except Exception:
        pass
    comps = []
    for c in list(a.get_components_by_class(unreal.ActorComponent) or [])[:40]:
        cd = {"name": c.get_name(), "class": c.get_class().get_name()}
        if isinstance(c, unreal.StaticMeshComponent):
            cd["static_mesh"] = _js(c.static_mesh)
            try:
                cd["materials"] = [_js(m) for m in c.get_materials()]
            except Exception:
                pass
        comps.append(cd)
    d["components"] = comps
    props = {p: _get_prop(a, p) for p in args.get("properties") or []}
    if props:
        d["properties"] = props
    return _ok(d)


def spawn_actor(args, stop):
    loc = _vec(args.get("location"), unreal.Vector(0, 0, 0))
    rot = _rot(args.get("rotation"), unreal.Rotator(0, 0, 0))
    sub = _actor_sub()
    with unreal.ScopedEditorTransaction("Houdini Agent: spawn actor"):
        if args.get("asset_path"):
            asset = unreal.load_asset(args["asset_path"])
            if asset is None:
                return _err("找不到资产 %s" % args["asset_path"])
            actor = sub.spawn_actor_from_object(asset, loc, rot)
        else:
            cls = _load_class(args.get("class_name"))
            if cls is None:
                return _err("找不到类 %s（如 PointLight、StaticMeshActor、/Game/BP/BP_X.BP_X_C）" % args.get("class_name"))
            actor = sub.spawn_actor_from_class(cls, loc, rot)
        if actor is None:
            return _err("生成失败")
        if args.get("scale") is not None:
            s = args["scale"]
            actor.set_actor_scale3d(_vec([s, s, s] if isinstance(s, (int, float)) else s))
        if args.get("label"):
            actor.set_actor_label(str(args["label"]))
        if args.get("folder"):
            actor.set_folder_path(str(args["folder"]))
        set_, errs = _set_props(actor, args.get("properties"))
    res = {"spawned": _actor_brief(actor), "properties_set": set_}
    if errs:
        res["property_errors"] = errs
    return _ok(res)


def modify_actors(args, stop):
    found, missing = _find_actors(args.get("actors"))
    if not found:
        return _err("找不到 actor：%s" % ", ".join(missing))
    changed, errors = [], {}
    with unreal.ScopedEditorTransaction("Houdini Agent: modify actors"):
        for a in found:
            # 变换类调用不会自己登记撤销：先 modify()，这次修改才进得了事务
            a.modify()
            if a.root_component is not None:
                a.root_component.modify()
            if args.get("location") is not None:
                a.set_actor_location(_vec(args["location"]), False, True)
            if args.get("offset") is not None:
                a.set_actor_location(a.get_actor_location() + _vec(args["offset"]), False, True)
            if args.get("rotation") is not None:
                a.set_actor_rotation(_rot(args["rotation"]), True)
            if args.get("scale") is not None:
                s = args["scale"]
                a.set_actor_scale3d(_vec([s, s, s] if isinstance(s, (int, float)) else s))
            if args.get("label"):
                a.set_actor_label(str(args["label"]))
            if args.get("folder") is not None:
                a.set_folder_path(str(args["folder"]))
            if args.get("hidden") is not None:
                a.set_is_temporarily_hidden_in_editor(bool(args["hidden"]))
            label = a.get_actor_label()
            if args.get("properties"):
                _, errs = _set_props(a, args["properties"])
                errors.update({"%s.%s" % (label, k): e for k, e in errs.items()})
            for comp_name, props in (args.get("component_properties") or {}).items():
                comps = [c for c in a.get_components_by_class(unreal.ActorComponent) if c.get_name() == comp_name]
                if not comps:
                    errors["%s.%s" % (label, comp_name)] = "没有这个组件（用 ue_get_actor 看组件名）"
                    continue
                _, errs = _set_props(comps[0], props)
                errors.update({"%s.%s.%s" % (label, comp_name, k): e for k, e in errs.items()})
            changed.append(_actor_brief(a))
    res = {"modified": changed, "not_found": missing}
    if errors:
        res["property_errors"] = errors
    return _ok(res)


def delete_actors(args, stop):
    found, missing = _find_actors(args.get("actors"))
    if not found:
        return _err("找不到 actor：%s" % ", ".join(missing))
    labels = [a.get_actor_label() for a in found]
    with unreal.ScopedEditorTransaction("Houdini Agent: delete actors"):
        _actor_sub().destroy_actors(found)
    return _ok({"deleted": labels, "not_found": missing})


def select_actors(args, stop):
    found, missing = _find_actors(args.get("actors"))
    _actor_sub().set_selected_level_actors(found)
    if found and args.get("focus", True):
        try:
            unreal.SystemLibrary.execute_console_command(_world(), "CAMERA ALIGN ACTIVEVIEWPORTONLY")
        except Exception:
            pass
    return _ok({"selected": [a.get_actor_label() for a in found], "not_found": missing})


def list_assets(args, stop):
    path = str(args.get("path") or "/Game")
    cls = str(args.get("class_filter") or "").lower()
    name = str(args.get("name_filter") or "").lower()
    limit = min(int(args.get("limit") or 200), MAX_LIST)
    reg = unreal.AssetRegistryHelpers.get_asset_registry()
    datas = reg.get_assets_by_path(path, recursive=bool(args.get("recursive", True)))
    out = []
    for d in datas or []:
        c = str(d.asset_class_path.asset_name) if hasattr(d, "asset_class_path") else str(d.asset_class)
        n = str(d.asset_name)
        if cls and cls not in c.lower():
            continue
        if name and name not in n.lower():
            continue
        out.append({"path": str(d.package_name) + "." + n, "class": c})
    out.sort(key=lambda x: x["path"])
    return _ok({"count": len(out), "assets": out[:limit], "truncated": len(out) > limit})


def get_asset(args, stop):
    path = str(args.get("asset_path") or "")
    asset = unreal.load_asset(path)
    if asset is None:
        return _err("找不到资产 %s" % path)
    d = {"path": asset.get_path_name(), "class": asset.get_class().get_name()}
    if isinstance(asset, unreal.StaticMesh):
        try:
            d["lods"] = asset.get_num_lods()
            d["triangles_lod0"] = asset.get_num_triangles(0)
        except Exception:
            pass
        try:
            bb = asset.get_bounding_box()
            d["bounds_min"], d["bounds_max"] = _js(bb.min), _js(bb.max)
        except Exception:
            pass
        try:
            d["materials"] = [_js(m.material_interface) for m in asset.static_materials]
        except Exception:
            pass
        try:
            d["nanite"] = bool(asset.get_editor_property("nanite_settings").enabled)
        except Exception:
            pass
    elif isinstance(asset, unreal.Texture2D):
        d["size"] = [asset.blueprint_get_size_x(), asset.blueprint_get_size_y()]
        d["srgb"] = asset.get_editor_property("srgb")
        d["compression"] = _js(asset.get_editor_property("compression_settings"))
    elif isinstance(asset, unreal.MaterialInstance):
        d["parent"] = _js(asset.get_editor_property("parent"))
        try:
            d["scalar_parameters"] = {str(p.parameter_info.name): p.parameter_value for p in asset.scalar_parameter_values}
            d["texture_parameters"] = {str(p.parameter_info.name): _js(p.parameter_value) for p in asset.texture_parameter_values}
            d["vector_parameters"] = {str(p.parameter_info.name): _js(p.parameter_value) for p in asset.vector_parameter_values}
        except Exception:
            pass
    for p in args.get("properties") or []:
        try:
            d.setdefault("properties", {})[p] = _js(asset.get_editor_property(p))
        except Exception as e:
            d.setdefault("properties", {})[p] = "<读取失败: %s>" % e
    return _ok(d)


def import_files(args, stop):
    refusal = _memory_refusal()
    if refusal:
        return _err(refusal)
    files = [str(f) for f in (args.get("files") or [])]
    if not files:
        return _err("需要 files")
    missing = [f for f in files if not os.path.isfile(f)]
    if missing:
        return _err("文件不存在：%s" % ", ".join(missing))
    dest = str(args.get("destination") or "/Game/Imported")
    tasks = []
    for f in files:
        t = unreal.AssetImportTask()
        t.set_editor_property("filename", f)
        t.set_editor_property("destination_path", dest)
        t.set_editor_property("automated", True)
        t.set_editor_property("replace_existing", bool(args.get("replace", True)))
        t.set_editor_property("save", bool(args.get("save", True)))
        tasks.append(t)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)
    out = []
    for f, t in zip(files, tasks):
        out.append({"file": f, "imported": [str(p) for p in (t.get_editor_property("imported_object_paths") or [])]})
    failed = [o["file"] for o in out if not o["imported"]]
    res = _ok({"destination": dest, "results": out})
    if failed:
        res["result"]["failed"] = failed
    return res


def open_level(args, stop):
    path = str(args.get("level_path") or "")
    if not _level_sub().load_level(path):
        return _err("打开关卡失败：%s" % path)
    return _ok({"level": _world().get_path_name()})


def _save_wp_landscapes():
    """World Partition 地形改过（主地形或任一分块的包未保存）时，用辅助插件把它完整保存：加载全部分块、
    等编辑层合并完再存。只存关卡会留下没同步的分块，下次打开关卡时 UE 修补它们可能崩溃。"""
    lib = getattr(unreal, "HoudiniAgentLandscapeLibrary", None)
    descs = _wp_descs()
    if lib is None or not descs or not hasattr(lib, "save_landscape"):
        return []
    dirty = set()
    for pk in list(unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages() or []):
        dirty.add(pk.get_name())
    touched = False
    for d in descs:
        cls = d.get_editor_property("native_class")
        if cls and cls.get_name() in ("Landscape", "LandscapeStreamingProxy", "LandscapeProxy")                 and str(d.get_editor_property("actor_package")) in dirty:
            touched = True
            break
    out = []
    for land in [a for a in _all_actors() if isinstance(a, unreal.Landscape)]:
        if touched:
            out.append({"landscape": land.get_actor_label(), "saved_packages": lib.save_landscape(land),
                        "error": lib.get_last_error() or None})
    return out


def save(args, stop):
    landscapes = _save_wp_landscapes()
    if args.get("current_level_only"):
        ok = _level_sub().save_current_level()
    else:
        ok = unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
    if not ok:
        return _err("保存失败（可能有只读文件或被取消）")
    res = {"saved": True}
    if landscapes:
        res["landscapes"] = landscapes
    return _ok(res)


def run_console_command(args, stop):
    cmd = str(args.get("command") or "").strip()
    if not cmd:
        return _err("需要 command")
    unreal.SystemLibrary.execute_console_command(_world(), cmd)
    return _ok({"executed": cmd})


_FRAME_FOV = 60.0         # frame 截图的水平视角（度）
_VIEWPORT_FOV = 90.0      # 编辑器透视视口的默认水平视角（Python 读不到视口实际 FOV）


def _frame_view(actors, w, h, pitch=None, yaw=None, margin=1.3):
    """能装下这些 actor 的相机位置与朝向（不给 pitch / yaw 就沿用当前视口的视角方向）。"""
    import math
    center, ext = unreal.GameplayStatics.get_actor_array_bounds(actors, False)
    _loc, cur = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_level_viewport_camera_info()
    rot = unreal.Rotator(pitch=cur.pitch if pitch is None else float(pitch),
                         yaw=cur.yaw if yaw is None else float(yaw), roll=0)
    radius = max(ext.length(), 1.0) * float(margin or 1.3)
    hfov = math.radians(_FRAME_FOV)
    vfov = 2.0 * math.atan(math.tan(hfov / 2.0) * float(h) / float(w))
    dist = radius / math.tan(min(hfov, vfov) / 2.0)
    return center - rot.get_forward_vector() * dist, rot


def capture_viewport(args, stop):
    """截图：当前视口相机位置；camera=相机 actor 的视角；frame=[actor…] 从能框住它们的位置拍。
    都用临时 SceneCapture2D 离屏渲染：不改动编辑器视口，UE 窗口在后台也能截。"""
    w = int(args.get("width") or 1280)
    h = int(args.get("height") or 720)
    if "-nullrhi" in unreal.SystemLibrary.get_command_line().lower():
        return _err("这个 UE 是无渲染模式（-nullrhi）启动的，截不了图")
    path = os.path.join(tempfile.gettempdir(), "hagent_ue_shot_%d.png" % int(time.time() * 1000))
    cam_id, frame = str(args.get("camera") or "").strip(), list(args.get("frame") or [])
    if cam_id and frame:
        return _err("camera 和 frame 二选一")
    if cam_id:
        found, _missing = _find_actors([cam_id])
        cam = next((a for a in found if isinstance(a, unreal.CameraActor)), None)
        if cam is None:
            return _err("没有叫 %s 的相机（CameraActor / CineCameraActor）" % cam_id)
        _scene_capture(cam.get_actor_location(), cam.get_actor_rotation(), _camera_hfov(cam), w, h, path)
        what = "相机 %s 的视角" % cam.get_actor_label()
    elif frame:
        actors, missing = _find_actors(frame)
        if not actors:
            return _err("没有找到要框住的 actor：%s" % ", ".join(missing))
        loc, rot = _frame_view(actors, w, h, args.get("pitch"), args.get("yaw"), args.get("margin"))
        _scene_capture(loc, rot, _FRAME_FOV, w, h, path)
        what = "框住 %d 个 actor 的视角%s" % (len(actors), ("（没找到：%s）" % ", ".join(missing)) if missing else "")
    else:
        # 从视口相机的位置与朝向离屏渲染：UE 窗口在后台不刷新视口时也能截（视口自身的截图要等它渲染）
        loc, rot = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_level_viewport_camera_info()
        _scene_capture(loc, rot, _VIEWPORT_FOV, w, h, path)
        what = "当前关卡视口（视口相机位置）"
    return {"success": True, "result": "%s截图（%dx%d）" % (what, w, h), "_await_file": path,
            "_image_note": "[UE screenshot attached — check the level visually]"}


def _camera_hfov(cam):
    """相机的水平视角（度）。CineCamera 按焦距与胶片宽度算——它的 field_of_view 在被用来渲染之前一直是 90。"""
    import math
    comp = cam.get_component_by_class(unreal.CameraComponent)
    if isinstance(comp, unreal.CineCameraComponent):
        sensor = comp.get_editor_property("filmback").sensor_width
        focal = comp.get_editor_property("current_focal_length")
        if sensor > 0 and focal > 0:
            return math.degrees(2.0 * math.atan(sensor / (2.0 * focal)))
    return comp.get_editor_property("field_of_view")


def _scene_capture(location, rotation, fov, w, h, path):
    """用临时 SceneCapture2D 渲染一张图写到 path（同步）。不碰编辑器视口：
    让视口驾驶相机截图（take_high_res_screenshot 的 camera 参数 / pilot）会把相机的 FOV 留在视口上，Python 改不回来。"""
    world = _world()
    # 和视口亮度一致的两个前提（实测：缺了画面只有视口约 1/4 亮，像夜景）：
    # - sRGB 渲染目标：FinalColorLDR 写进线性 RGBA8 会少一次伽马；
    # - always_persist_rendering_state：没有持久视图状态时自动曝光不生效，用的是默认曝光。
    rt = unreal.RenderingLibrary.create_render_target2d(world, w, h, unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
    cap = _actor_sub().spawn_actor_from_class(unreal.SceneCapture2D, location, rotation)
    try:
        cap.capture_component2d.set_editor_properties({
            "fov_angle": float(fov), "texture_target": rt, "capture_every_frame": False, "capture_on_movement": False,
            "capture_source": unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR, "always_persist_rendering_state": True})
        for _ in range(2):      # 第二次用上第一次的曝光 / Lumen 历史
            cap.capture_component2d.capture_scene()
        unreal.RenderingLibrary.export_render_target(world, rt, os.path.dirname(path), os.path.basename(path))
    finally:
        _actor_sub().destroy_actor(cap)


# ── 内存保护：一次 Python 调用里 UE 不回收内存（导入、改主材质、重编着色器的旧数据一直堆着），
#    连续做重操作会把系统内存吃光，UE 崩溃、整台电脑卡死（2026-12-03 实际发生过两次）。
#    大头是撤销记录：每次调用包在一个撤销事务里，事务把被改对象（网格源数据、贴图源、几十万植被实例）
#    整份序列化存着；引擎的 UndoBufferSize 只是存了个数，从不按它清理，GC 也动不了被事务引用的对象，
#    于是内存只涨不降。一次调用涨得多就丢掉这次的撤销记录（这一步不能 Ctrl+Z），再回收。 ──

MIN_FREE_GB_TO_START = 8.0      # 系统可提交内存低于它：不开始执行
MIN_FREE_GB_WHILE_RUNNING = 5.0 # 执行中低于它：在下一行 Python 中断
GC_AFTER_GROWTH_GB = 3.0        # 一次调用让 UE 内存涨了这么多：结束后回收一次
DROP_UNDO_GROWTH_GB = 1.5       # 一次调用（含执行中）涨了这么多：丢掉这次调用的撤销记录


def _free_commit_gb():
    """系统还能提交的内存（物理内存 + 页面文件余量），GB；拿不到时返回 None。"""
    if sys.platform != "win32":
        return None
    import ctypes

    class _MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = _MS()
    m.dwLength = ctypes.sizeof(_MS)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        return None
    return m.ullAvailPageFile / 2 ** 30


def _process_gb():
    """UE 进程自己的已提交内存（Private Bytes），GB；拿不到时返回 None。"""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class _PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                           "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                                           "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]
    c = _PMC()
    c.cb = ctypes.sizeof(_PMC)
    get = ctypes.windll.psapi.GetProcessMemoryInfo
    get.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    if not get(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb):
        return None
    return c.PrivateUsage / 2 ** 30


def _memory_refusal():
    free = _free_commit_gb()
    if free is not None and free < MIN_FREE_GB_TO_START:
        return ("系统内存快用光了（可提交内存只剩 %.1f GB，UE 占 %.1f GB），没有执行，免得 UE 崩溃或卡死电脑。"
                "先保存（ue_save），再请用户关掉不用的程序或重启 UE；之后把重操作（批量导入、改主材质、重编着色器）"
                "拆成多次调用。" % (free, _process_gb() or 0))
    return None


def execute_python(args, stop):
    code = str(args.get("code") or "")
    if not code.strip():
        return _err("代码为空")
    refusal = _memory_refusal()
    if refusal:
        return _err(refusal)
    timeout = max(5.0, float(args.get("timeout") or 60))
    deadline = time.time() + timeout
    last = [0.0, 0.0]          # 上次检查超时 / 停止，上次检查内存
    mem0 = _process_gb()
    sl = unreal.SystemLibrary
    tx = sl.begin_transaction("HoudiniAgent", "Houdini Agent: execute_python", None)
    recording = [tx >= 0]      # 还在记录撤销

    def drop_undo():
        if recording[0]:
            recording[0] = False
            sl.cancel_transaction(tx)       # 只丢记录，已做的改动保留

    class _Interrupt(Exception):
        pass

    def tracer(frame, event, arg):
        now = time.time()
        if now - last[0] < 0.25:
            return tracer
        last[0] = now
        if now > deadline:
            raise _Interrupt("代码执行超时（%.0fs），已中断。需要更久请加大 timeout。" % timeout)
        if stop.is_set():
            raise _Interrupt("用户已停止执行")
        if now - last[1] >= 1.0:
            last[1] = now
            if recording[0] and mem0 is not None and (_process_gb() or 0) - mem0 >= DROP_UNDO_GROWTH_GB:
                drop_undo()                 # 执行中就停止记录，后面的改动不再往撤销缓冲里堆
            free = _free_commit_gb()
            if free is not None and free < MIN_FREE_GB_WHILE_RUNNING:
                raise _Interrupt(
                    "系统内存快用光了（可提交内存只剩 %.1f GB，UE 占 %.1f GB），已中断这段代码，免得 UE 崩溃或卡死电脑。"
                    "已执行的部分仍然生效。一次调用里 UE 不回收内存：把批量导入、改主材质、重编着色器这类重操作拆成"
                    "多次调用，每次少做一些；继续前先 ue_save。" % (free, _process_gb() or 0))
        return tracer

    buf = io.StringIO()
    g = {"unreal": unreal, "__name__": "__hagent__"}
    old = sys.gettrace()
    t0 = time.time()
    err = None
    try:
        with redirect_stdout(buf), redirect_stderr(buf):
            sys.settrace(tracer)
            try:
                exec(compile(code, "<ue_execute_python>", "exec"), g)
            finally:
                sys.settrace(old)
    except _Interrupt as e:
        err = str(e)
    except Exception:
        err = traceback.format_exc()[-4000:]
    mem1 = _process_gb()
    grew = (mem1 - mem0) if mem0 is not None and mem1 is not None else 0.0
    if recording[0] and grew >= DROP_UNDO_GROWTH_GB:
        drop_undo()
    dropped = tx >= 0 and not recording[0]
    if recording[0]:
        sl.end_transaction()
    note = ""
    if dropped or grew >= GC_AFTER_GROWTH_GB:
        sl.collect_garbage()        # 放掉丢弃的撤销记录、旧着色器、导入中间数据
        note = "这次调用让 UE 内存涨了 %.1f GB%s，已回收（现在 %.1f GB）。" % (
            grew, "；为了不让撤销记录攥住内存，这一步的撤销记录已丢弃（编辑器里不能 Ctrl+Z 这一步）" if dropped else "",
            _process_gb() or mem1 or 0)
    if err is not None:
        out = {"success": False, "error": err, "output": buf.getvalue()[-20000:]}
        if note:
            out["memory_note"] = note
        return out
    res = {"output": buf.getvalue()[-20000:], "execution_time": round(time.time() - t0, 2)}
    if "_result" in g:
        res["value"] = _js(g["_result"])
    if note:
        res["memory_note"] = note
    return _ok(res)


def project_info(args, stop):
    """工程文件、引擎目录、当前已加载的插件、未保存的包（App 侧改插件 / 重启编辑器时用）。"""
    full = unreal.Paths.convert_relative_path_to_full
    dirty = []
    try:
        dirty = [p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()] +                 [p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages()]
    except Exception:
        pass
    return _ok({"project": full(unreal.Paths.get_project_file_path()), "engine_dir": full(unreal.Paths.engine_dir()),
                "engine": unreal.SystemLibrary.get_engine_version(),
                "loaded_plugins": sorted(str(n) for n in unreal.PluginBlueprintLibrary.get_enabled_plugin_names()),
                "unsaved_packages": dirty})


def api_search(args, stop):
    from houdini_agent.plugins.unreal import api_index
    return _ok(api_index.search(unreal, args.get("query", ""), args.get("category", ""), args.get("kind", ""),
                                args.get("limit") or 25))


def api_describe(args, stop):
    from houdini_agent.plugins.unreal import api_index
    res = api_index.describe(unreal, args.get("name", ""), args.get("member_filter", ""), args.get("limit") or 80)
    return _err(res["error"]) if "error" in res else _ok(res)


def api_categories(args, stop):
    from houdini_agent.plugins.unreal import api_index
    return _ok({"engine": unreal.SystemLibrary.get_engine_version(), "categories": api_index.categories(unreal)})


TOOLS = {
    "api_search": api_search, "api_describe": api_describe, "api_categories": api_categories,
    "project_info": project_info,
    "get_editor_state": get_editor_state, "list_actors": list_actors, "get_actor": get_actor,
    "spawn_actor": spawn_actor, "modify_actors": modify_actors, "delete_actors": delete_actors,
    "select_actors": select_actors, "list_assets": list_assets, "get_asset": get_asset,
    "import_files": import_files, "open_level": open_level, "save": save,
    "run_console_command": run_console_command, "capture_viewport": capture_viewport,
    "execute_python": execute_python,
}


def dispatch(name, args, stop):
    fn = TOOLS.get(name)
    if fn is None:
        return _err("UE 侧没有工具 %s" % name)
    return fn(args or {}, stop)
