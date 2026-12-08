# -*- coding: utf-8 -*-
"""UE 侧工具实现（在游戏线程执行，只依赖标准库 + unreal）。

dispatch(name, args, stop_event) -> {"success": bool, "result" | "error", ...}
不开撤销事务：Agent 的改动不进 UE 撤销栈（事务会整份复制被改对象，几十 GB 的内存就是这么堆起来的）。
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import time
import types
import traceback
from contextlib import redirect_stderr, redirect_stdout

import unreal

from houdini_agent.plugins.unreal import ue_blueprint, ue_code, ue_material, ue_panels, ue_widget
from houdini_agent.utils import sysmem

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
    lib = getattr(unreal, "HoudiniAgentEditorLibrary", None)
    if lib is not None and hasattr(lib, "get_editor_world"):     # PIE 时也能拿到，不往日志里写错误
        return lib.get_editor_world()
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


# ── 改动审阅：工具把改了什么、怎么撤回记在结果的 _ue_changes 里（不发给模型），App 把它们列进「待确认的改动」，
#    用户逐条或全部撤销时调 undo_change。不用 UE 的撤销事务（见文件开头）：撤销要的只是改动前的值 / 被删 actor 的文本。 ──

_STASH = {}             # 被删 actor 的导出文本（可能很大，留在 UE 里，只把编号交给 App）
_STASH_SEQ = [0]


def _editor_lib():
    lib = getattr(unreal, "HoudiniAgentEditorLibrary", None)
    return lib if lib is not None and hasattr(lib, "export_actors_text") else None


def _actor_paths(actors):
    return [a.get_path_name() for a in actors]


def _actors_by_path(paths):
    want = set(paths)
    return [a for a in _all_actors() if a.get_path_name() in want]


def _snapshot_actor(a, args):
    """modify_actors 要改的那些字段改之前的值。"""
    before = {}
    try:
        before["location"] = _js(a.get_actor_location())
        before["rotation"] = _js(a.get_actor_rotation())
        before["scale"] = _js(a.get_actor_scale3d())
    except Exception:
        pass
    if args.get("label"):
        before["label"] = a.get_actor_label()
    if args.get("folder") is not None:
        f = str(a.get_folder_path() or "")
        before["folder"] = "" if f == "None" else f
    if args.get("hidden") is not None:
        before["hidden"] = bool(a.is_temporarily_hidden_in_editor())
    props = {}
    for k in (args.get("properties") or {}):
        v = _get_prop(a, k)
        if not (isinstance(v, str) and v.startswith("<读取失败")):     # 没有这个属性：改也会失败，不用记
            props[k] = v
    if props:
        before["properties"] = props
    comps = {}
    for comp_name, cprops in (args.get("component_properties") or {}).items():
        hit = [c for c in a.get_components_by_class(unreal.ActorComponent) if c.get_name() == comp_name]
        if hit:
            vals = {k: _get_prop(hit[0], k) for k in cprops}
            comps[comp_name] = {k: v for k, v in vals.items() if not (isinstance(v, str) and v.startswith("<读取失败"))}
    if comps:
        before["component_properties"] = comps
    return {"path": a.get_path_name(), "label": a.get_actor_label(), "before": before}


def _restore_actor(a, before):
    errors = {}
    a.modify()
    if a.root_component is not None:
        a.root_component.modify()
    if before.get("location") is not None:
        a.set_actor_location(_vec(before["location"]), False, True)
    if before.get("rotation") is not None:
        a.set_actor_rotation(_rot(before["rotation"]), True)
    if before.get("scale") is not None:
        a.set_actor_scale3d(_vec(before["scale"]))
    if before.get("label"):
        a.set_actor_label(str(before["label"]))
    if "folder" in before:
        a.set_folder_path(str(before["folder"]))
    if "hidden" in before:
        a.set_is_temporarily_hidden_in_editor(bool(before["hidden"]))
    if before.get("properties"):
        _, errs = _set_props(a, before["properties"])
        errors.update(errs)
    for comp_name, cprops in (before.get("component_properties") or {}).items():
        hit = [c for c in a.get_components_by_class(unreal.ActorComponent) if c.get_name() == comp_name]
        if hit:
            _, errs = _set_props(hit[0], cprops)
            errors.update({"%s.%s" % (comp_name, k): e for k, e in errs.items()})
    return errors


def _asset_paths_under(dest):
    try:
        return set(str(p).split(".")[0] for p in unreal.EditorAssetLibrary.list_assets(dest, True, False))
    except Exception:
        return set()


def flush_log(args, stop):
    """把还在缓冲里的日志写进文件（App 读日志前调；不给模型用）。"""
    unreal.SystemLibrary.execute_console_command(None, "FLUSHLOG")
    return _ok(True)


def undo_change(args, stop):
    """撤回一条记录下来的改动（App 的「撤销」调用，不给模型用）。"""
    op = str(args.get("op") or "")
    if op == "spawned":
        actors = _actors_by_path(args.get("actors") or [])
        if actors:
            _actor_sub().destroy_actors(actors)
        return _ok({"removed": len(actors)})
    if op == "modified":
        errors, missing = {}, []
        for item in args.get("actors") or []:
            hit = _actors_by_path([item.get("path")])
            if not hit:
                missing.append(item.get("label") or item.get("path"))
                continue
            errors.update({"%s.%s" % (item.get("label"), k): e for k, e in _restore_actor(hit[0], item.get("before") or {}).items()})
        if missing and len(missing) == len(args.get("actors") or []):
            return _err("这些 actor 已经不在关卡里了：%s" % ", ".join(missing))
        res = {"restored": len(args.get("actors") or []) - len(missing)}
        if missing:
            res["missing"] = missing
        if errors:
            res["property_errors"] = errors
        return _ok(res)
    if op == "deleted":
        text = _STASH.get(str(args.get("stash") or ""))
        lib = _editor_lib()
        if text is None or lib is None:
            return _err("没有被删 actor 的存档（UE 重启过，或辅助插件没加载）")
        made = lib.import_actors_text(text)
        if not made:
            return _err("恢复失败：%s" % unreal.HoudiniAgentLandscapeLibrary.get_last_error())
        _STASH.pop(str(args.get("stash")), None)
        return _ok({"restored": [a.get_actor_label() for a in made]})
    if op == "imported":
        gone, failed = [], []
        for p in args.get("assets") or []:
            if not unreal.EditorAssetLibrary.does_asset_exist(p):
                continue
            (gone if unreal.EditorAssetLibrary.delete_asset(p) else failed).append(p)
        if failed:
            return _err("这些资产删不掉（可能正被别的资产或关卡引用）：%s" % ", ".join(failed))
        return _ok({"deleted": gone})
    if op == "asset":
        tool = {"material": ue_material.TOOLS.get("material_restore"), "blueprint": ue_blueprint.TOOLS.get("blueprint_restore"),
                "widget": ue_widget.TOOLS.get("widget_restore")}.get(str(args.get("kind") or ""))
        if tool is None:
            return _err("不认识的资产类型 %s" % args.get("kind"))
        return tool({"asset": args.get("asset"), "checkpoint": args.get("checkpoint")}, stop)
    return _err("不认识的改动类型 %s" % op)


def spawn_actor(args, stop):
    loc = _vec(args.get("location"), unreal.Vector(0, 0, 0))
    rot = _rot(args.get("rotation"), unreal.Rotator(0, 0, 0))
    sub = _actor_sub()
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
    return _ok(res, _ue_changes=[{"op": "spawned", "actors": [actor.get_path_name()], "labels": [actor.get_actor_label()]}])


def modify_actors(args, stop):
    found, missing = _find_actors(args.get("actors"))
    if not found:
        return _err("找不到 actor：%s" % ", ".join(missing))
    changed, errors = [], {}
    snaps = [_snapshot_actor(a, args) for a in found]
    for a in found:
        a.modify()                  # 标记关卡为已修改（变换类调用自己不标）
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
    return _ok(res, _ue_changes=[{"op": "modified", "actors": snaps, "labels": [x["label"] for x in snaps]}])


def delete_actors(args, stop):
    found, missing = _find_actors(args.get("actors"))
    if not found:
        return _err("找不到 actor：%s" % ", ".join(missing))
    labels = [a.get_actor_label() for a in found]
    lib, change = _editor_lib(), None
    text = lib.export_actors_text(found) if lib is not None else ""
    if text:
        _STASH_SEQ[0] += 1
        sid = str(_STASH_SEQ[0])
        _STASH[sid] = text
        change = {"op": "deleted", "stash": sid, "labels": labels}
    _actor_sub().destroy_actors(found)
    res = {"deleted": labels, "not_found": missing}
    if change is None:
        res["note"] = "辅助插件没有加载，这次删除不能从改动列表撤销"
        return _ok(res)
    return _ok(res, _ue_changes=[change])


def play(args, stop):
    """PIE：action=start 开始（mode=play 在编辑器里玩，simulate 只模拟不附身玩家）、stop 结束、status 看状态。
    开始 / 结束都在下一帧才生效，App 这边会等到状态变了再返回。"""
    sub = _level_sub()
    action = str(args.get("action") or "status").lower()
    running = bool(sub.is_in_play_in_editor())
    if action == "start":
        if running:
            return _ok(_play_status(note="已经在 PIE 里"))
        mode = str(args.get("mode") or "play").lower()
        if mode not in ("play", "simulate"):
            return _err("mode 只能是 play 或 simulate")
        if mode == "simulate":
            sub.editor_play_simulate()
        else:
            sub.editor_request_begin_play()
        return _ok({"requested": "start", "mode": mode})
    if action == "stop":
        if not running:
            return _ok(_play_status(note="没有在运行 PIE"))
        sub.editor_request_end_play()
        return _ok({"requested": "stop"})
    if action != "status":
        return _err("action 只能是 start / stop / status")
    return _ok(_play_status())


def _play_status(note=""):
    gw = _game_world()
    out = {"playing": gw is not None}
    if gw is not None:
        GS = unreal.GameplayStatics
        out["world"] = gw.get_name()
        out["game_time_s"] = round(GS.get_time_seconds(gw), 2)
        pawn = GS.get_player_pawn(gw, 0)
        if pawn is not None:
            out["player_pawn"] = {"label": pawn.get_actor_label(), "class": pawn.get_class().get_name(),
                                  "location": _js(pawn.get_actor_location()), "rotation": _js(pawn.get_actor_rotation())}
            try:
                out["player_pawn"]["velocity"] = _js(pawn.get_velocity())
            except Exception:
                pass
    if note:
        out["note"] = note
    return out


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
        d["flip_green_channel"] = asset.get_editor_property("flip_green_channel")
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
    existed = _asset_paths_under(dest)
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
    created = sorted(_asset_paths_under(dest) - existed)
    if created:     # 覆盖掉的旧资产回不去，只记新建的
        res["_ue_changes"] = [{"op": "imported", "assets": created, "labels": [c.rsplit("/", 1)[-1] for c in created]}]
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
    level_path = str(args.get("level_path") or "").strip()
    world = _world()
    untitled = [n for n in (p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages()) if n.startswith("/Temp/")]
    if level_path:
        if not level_path.startswith("/Game/"):
            return _err("level_path 要在 /Game/ 下，如 /Game/Maps/MyLevel")
        if not unreal.EditorLoadingAndSavingUtils.save_map(world, level_path.split(".")[0]):
            return _err("把当前关卡存成 %s 失败" % level_path)
    elif untitled:
        return _err("当前是未命名关卡（%s），保存会弹另存为对话框：给 level_path=/Game/Maps/名字" % untitled[0])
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


def _game_world():
    """PIE 正在运行时的游戏世界，否则 None。"""
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()


def _resolve_view(args, w, h):
    """截图 / 取像素用的相机：camera=相机 actor；frame=[actor…] 框住它们；pie=true 是 PIE 里玩家相机看到的游戏画面；
    都不给就是当前视口相机。返回 (location, rotation, 水平视角, 说明, 世界) 或 错误文本。"""
    cam_id, frame = str(args.get("camera") or "").strip(), list(args.get("frame") or [])
    if args.get("pie"):
        if cam_id or frame:
            return "pie 不能和 camera / frame 一起用（PIE 画面就是玩家相机的视角）"
        gw = _game_world()
        if gw is None:
            return "没有在运行 PIE（先 ue_play(action='start')）"
        pcm = unreal.GameplayStatics.get_player_camera_manager(gw, 0)
        if pcm is None:
            return "PIE 里没有玩家相机（关卡没有玩家控制器）"
        return pcm.get_camera_location(), pcm.get_camera_rotation(), pcm.get_fov_angle(), "PIE 玩家相机", gw
    if cam_id and frame:
        return "camera 和 frame 二选一"
    if cam_id:
        found, _missing = _find_actors([cam_id])
        cam = next((a for a in found if isinstance(a, unreal.CameraActor)), None)
        if cam is None:
            return "没有叫 %s 的相机（CameraActor / CineCameraActor）" % cam_id
        return cam.get_actor_location(), cam.get_actor_rotation(), _camera_hfov(cam), "相机 %s 的视角" % cam.get_actor_label(), _world()
    if frame:
        actors, missing = _find_actors(frame)
        if not actors:
            return "没有找到要框住的 actor：%s" % ", ".join(missing)
        loc, rot = _frame_view(actors, w, h, args.get("pitch"), args.get("yaw"), args.get("margin"))
        return loc, rot, _FRAME_FOV, "框住 %d 个 actor 的视角%s" % (
            len(actors), ("（没找到：%s）" % ", ".join(missing)) if missing else ""), _world()
    # 从视口相机的位置与朝向离屏渲染：UE 窗口在后台不刷新视口时也能截（视口自身的截图要等它渲染）
    loc, rot = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_level_viewport_camera_info()
    return loc, rot, _VIEWPORT_FOV, "当前关卡视口（视口相机位置）", _world()


# ── 渲染排查：按 GBuffer 图层看画面、关掉某类渲染功能做排除、只渲染指定 actor ──

# 图层视图 → (场景纹理, 编码)。用后处理材质（替换色调映射）把 GBuffer 原值写出来，不受曝光、色调映射影响；
# normal 编码成 n*0.5+0.5，depth 编码成 log2(厘米)/20（1 厘米到约 10 公里），取像素时解码回原值。
_BUFFER_VIEWS = {
    "basecolor": ("PPI_BASE_COLOR", "rgb"), "normal": ("PPI_WORLD_NORMAL", "normal"),
    "roughness": ("PPI_ROUGHNESS", "r"), "metallic": ("PPI_METALLIC", "r"), "specular": ("PPI_SPECULAR", "r"),
    "ao": ("PPI_MATERIAL_AO", "r"), "depth": ("PPI_SCENE_DEPTH", "depth"),
    "shadingmodel": ("PPI_SHADING_MODEL_COLOR", "rgb"),
}
VIEWS = ("lit", "unlit") + tuple(_BUFFER_VIEWS)
# hide 的别名 → 引擎显示标志（也可以直接写标志名，如 Bloom、Particles）
_HIDE_ALIASES = {
    "fog": ["Fog", "VolumetricFog"], "atmosphere": ["Atmosphere"], "clouds": ["Cloud"], "sky": ["Atmosphere", "Cloud"],
    "post": ["PostProcessing"], "bloom": ["Bloom"], "exposure": ["EyeAdaptation"], "tonemap": ["ToneCurve"],
    "translucency": ["Translucency"], "foliage": ["InstancedFoliage", "InstancedGrass", "InstancedStaticMeshes"],
    "landscape": ["Landscape"], "shadows": ["DynamicShadows"], "particles": ["Particles"], "decals": ["Decals"],
    "skylight": ["SkyLighting"], "gi": ["GlobalIllumination", "LumenGlobalIllumination"],
    "reflections": ["LumenReflections", "ScreenSpaceReflections", "ReflectionEnvironment"],
    "ao": ["AmbientOcclusion", "DistanceFieldAO"], "lights": ["DirectionalLights", "PointLights", "SpotLights", "RectLights"],
    "directional": ["DirectionalLights"], "nanite": ["NaniteMeshes"], "skeletal": ["SkeletalMeshes"],
    "staticmesh": ["StaticMeshes"],
}
_VIEW_MATS = {}         # view → 临时后处理材质（transient，不进工程）
_VIEW_READY = set()     # 已确认着色器编译好、确实生效的视图
_SENTINEL = (0.25, 0.5, 0.75)


def _view_material(view):
    m = _VIEW_MATS.get(view) or unreal.find_object(None, "/Engine/Transient.HAgentBufVis2_" + view)
    if m is None:
        sid, enc = _BUFFER_VIEWS[view]
        MEL = unreal.MaterialEditingLibrary
        m = unreal.new_object(unreal.Material, name="HAgentBufVis2_" + view)
        m.set_editor_property("material_domain", unreal.MaterialDomain.MD_POST_PROCESS)
        m.set_editor_property("blendable_location", unreal.BlendableLocation.BL_REPLACING_TONEMAPPER)
        pos = [-1200]

        def node(cls, props=None, *inputs):
            """新建表达式节点；inputs 依次接到它的输入（(节点, 输出名) 或 None 跳过）。"""
            pos[0] += 150
            n = MEL.create_material_expression(m, cls, pos[0], 0)
            if props:
                n.set_editor_properties(props)
            names = MEL.get_material_expression_input_names(n)
            for i, src in enumerate(inputs):
                if src is not None:
                    MEL.connect_material_expressions(src[0], src[1], n, names[i] if i < len(names) else "")
            return (n, "")

        tex = node(unreal.MaterialExpressionSceneTexture, {"scene_texture_id": getattr(unreal.SceneTextureId, sid)})
        out = node(unreal.MaterialExpressionComponentMask, {"r": True, "g": enc not in ("r", "depth"),
                                                            "b": enc not in ("r", "depth"), "a": False}, (tex[0], "Color"))
        if enc == "normal":
            out = node(unreal.MaterialExpressionAdd, {"const_b": 0.5},
                       node(unreal.MaterialExpressionMultiply, {"const_b": 0.5}, out))
        elif enc == "depth":
            out = node(unreal.MaterialExpressionDivide, {"const_b": 20.0},
                       node(unreal.MaterialExpressionLogarithm2, None, node(unreal.MaterialExpressionMax, {"const_b": 1.0}, out)))
        # 左上角几个像素写哨兵色（捕获有缩放重采样，单个像素会被周围混淡）：读到它说明着色器已编译好、材质确实生效（编译完成前引擎用占位材质渲染）
        px = (node(unreal.MaterialExpressionScreenPosition)[0], "PixelPosition")
        corner = node(unreal.MaterialExpressionAdd, None,
                      node(unreal.MaterialExpressionComponentMask, {"r": True, "g": False, "b": False, "a": False}, px),
                      node(unreal.MaterialExpressionComponentMask, {"r": False, "g": True, "b": False, "a": False}, px))
        two = node(unreal.MaterialExpressionConstant, {"r": 6.0})
        mark = node(unreal.MaterialExpressionConstant3Vector, {"constant": unreal.LinearColor(*_SENTINEL, 1.0)})
        out = node(unreal.MaterialExpressionIf, None, corner, two, out, out, mark)
        MEL.connect_material_property(out[0], "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
        MEL.recompile_material(m)
    _VIEW_MATS[view] = m
    return m


def _decode(view, c):
    """取像素：图层视图的编码值 → 原值。"""
    enc = _BUFFER_VIEWS.get(view, (None, "rgb"))[1]
    if enc == "normal":
        return [round(c.r * 2 - 1, 3), round(c.g * 2 - 1, 3), round(c.b * 2 - 1, 3)]
    if enc == "depth":
        d = 2.0 ** (c.r * 20.0)
        return "无穷远（天空）" if d > 500000.0 else round(d, 1)
    if enc == "r":
        return round(c.r, 3)
    return [round(c.r, 3), round(c.g, 3), round(c.b, 3)]


def _show_flags(view, hide):
    """(引擎显示标志 → 开关, 不认识的名字)。只影响这次捕获，不动编辑器视口。"""
    flags, unknown = {}, []
    for h in hide or []:
        key = str(h).strip()
        names = _HIDE_ALIASES.get(key.lower())
        if names is None:
            if not key or not key[0].isalpha():
                unknown.append(key)
                continue
            names = [key]
        for n in names:
            flags[n] = False
    if view == "unlit":
        flags["Lighting"] = False
    return flags, unknown


def _capture_rt(location, rotation, fov, w, h, fmt, view="lit", hide=None, only=None, hidden=None, world=None):
    """用临时 SceneCapture2D 渲染到新建的渲染目标（同步）。不碰编辑器视口：
    让视口驾驶相机截图（take_high_res_screenshot 的 camera 参数 / pilot）会把相机的 FOV 留在视口上，Python 改不回来。
    world 是 PIE 的游戏世界时在游戏世界里放捕获（编辑器的 actor 子系统只往编辑器世界里放）。"""
    editor_world = _world()
    world = world or editor_world
    rt = unreal.RenderingLibrary.create_render_target2d(world, w, h, fmt)
    if world == editor_world:
        cap = _actor_sub().spawn_actor_from_class(unreal.SceneCapture2D, location, rotation)
    else:
        lib = _editor_lib()
        if lib is None or not hasattr(lib, "spawn_actor_in_world"):
            raise RuntimeError("截 PIE 画面需要 Houdini Agent 辅助插件 1.10 以上")
        cap = lib.spawn_actor_in_world(world, unreal.SceneCapture2D, location, rotation)
        if cap is None:
            raise RuntimeError("没能在 PIE 世界里放置场景捕获")
    try:
        cc = cap.capture_component2d
        # 和视口亮度一致的两个前提（实测：缺了画面只有视口约 1/4 亮，像夜景）：
        # - lit 用 sRGB 渲染目标：FinalColorLDR 写进线性 RGBA8 会少一次伽马；
        # - always_persist_rendering_state：没有持久视图状态时自动曝光不生效，用的是默认曝光。
        cc.set_editor_properties({
            "fov_angle": float(fov), "texture_target": rt, "capture_every_frame": False, "capture_on_movement": False,
            "capture_source": unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR, "always_persist_rendering_state": True})
        if view in _BUFFER_VIEWS:
            pps = cc.get_editor_property("post_process_settings")
            pps.set_editor_property("weighted_blendables", unreal.WeightedBlendables(
                array=[unreal.WeightedBlendable(weight=1.0, object=_view_material(view))]))
            cc.set_editor_property("post_process_settings", pps)
            cc.set_editor_property("post_process_blend_weight", 1.0)
        flags, _unknown = _show_flags(view, hide)
        if flags:
            cc.set_editor_property("show_flag_settings",
                                   [unreal.EngineShowFlagsSetting(show_flag_name=k, enabled=v) for k, v in flags.items()])
        if only:    # show_only_actors / hidden_actors 属性在这里不可写（“cannot be edited on templates”），用方法加
            cc.set_editor_property("primitive_render_mode", unreal.SceneCapturePrimitiveRenderMode.PRM_USE_SHOW_ONLY_LIST)
            for a in only:
                cc.show_only_actor_components(a)
        for a in hidden or []:
            cc.hide_actor_components(a)
        for _ in range(2):      # 第二次用上第一次的曝光 / Lumen 历史
            cc.capture_scene()
    finally:
        if world == editor_world:
            _actor_sub().destroy_actor(cap)
        else:
            cap.destroy_actor()
    return rt



def _views_pending(views, location, rotation, fov, hide, only, hidden, world=None):
    """图层视图的后处理材质第一次用时要异步编译着色器，编译完之前引擎用占位材质渲染。
    小图读左上角像素看哨兵色确认；返回还没生效的视图。"""
    world, fmt, pending = world or _world(), unreal.TextureRenderTargetFormat.RTF_RGBA16F, []
    for view in views:
        if view not in _BUFFER_VIEWS or view in _VIEW_READY:
            continue
        rt = _capture_rt(location, rotation, fov, 64, 36, fmt, view, hide, only, hidden, world)
        c = unreal.RenderingLibrary.read_render_target_raw_uv(world, rt, 0.5 / 64, 0.5 / 36)
        if abs(c.r - _SENTINEL[0]) + abs(c.g - _SENTINEL[1]) + abs(c.b - _SENTINEL[2]) < 0.02:
            _VIEW_READY.add(view)
        else:
            pending.append(view)
    return pending


def _render_args(args):
    """view / hide / only / hidden_actors 参数 → (view, hide, only, hidden, 错误, 备注)。"""
    view = str(args.get("view") or "lit").strip().lower()
    if view not in VIEWS:
        return None, None, None, None, "view 只能是 %s" % " / ".join(VIEWS), ""
    hide = [str(h) for h in (args.get("hide") or [])]
    _flags, unknown = _show_flags(view, hide)
    notes = []
    if unknown:
        notes.append("hide 里不认识：%s" % "、".join(unknown))
    only = hidden = None
    if args.get("only"):
        only, missing = _find_actors(list(args.get("only")))
        if not only:
            return None, None, None, None, "only 里的 actor 一个都没找到：%s" % ", ".join(missing), ""
        if missing:
            notes.append("only 里没找到：%s" % ", ".join(missing))
    if args.get("hidden_actors"):
        hidden, missing = _find_actors(list(args.get("hidden_actors")))
        if missing:
            notes.append("hidden_actors 里没找到：%s" % ", ".join(missing))
    return view, hide, only, hidden, "", "；".join(notes)


def _camera_json(loc, rot, fov, w, h):
    """截图的相机，供按像素推算方向（ue_probe_pixel 用同样的相机参数从像素打射线）。"""
    import math
    return {"location": _js(loc), "rotation": _js(rot), "hfov_deg": round(float(fov), 3),
            "vfov_deg": round(math.degrees(2.0 * math.atan(math.tan(math.radians(float(fov)) / 2.0) * h / float(w))), 3),
            "width": w, "height": h}


class _Proj:
    """世界坐标 → 截图像素（和渲染用同一个透视：水平视角 fov，宽高比 w:h）。"""

    def __init__(self, loc, rot, fov, w, h):
        import math
        self.o = loc
        self.f, self.r, self.u = rot.get_forward_vector(), rot.get_right_vector(), rot.get_up_vector()
        self.th = math.tan(math.radians(float(fov)) / 2.0)
        self.tv = self.th * float(h) / float(w)
        self.w, self.h = float(w), float(h)

    def __call__(self, p, near=10.0):
        """(x, y, 深度)；在相机后面或太近时返回 None。"""
        d = p - self.o
        z = d.x * self.f.x + d.y * self.f.y + d.z * self.f.z
        if z < near:
            return None
        x = (d.x * self.r.x + d.y * self.r.y + d.z * self.r.z) / (z * self.th)
        y = (d.x * self.u.x + d.y * self.u.y + d.z * self.u.z) / (z * self.tv)
        return (x + 1.0) * 0.5 * self.w, (1.0 - y) * 0.5 * self.h, z


# 不标注的 actor：关卡设置、体积、信息类、天空与大气（位置没有意义，或盖住整个画面）
_NO_LABEL_CLASSES = {"WorldSettings", "WorldDataLayers", "WorldPartitionMiniMap", "LevelBounds", "Brush",
                     "SkyAtmosphere", "VolumetricCloud", "ExponentialHeightFog", "SkyLight", "SceneCapture2D",
                     "AbstractNavData", "RecastNavMesh", "NavigationData", "GameplayDebuggerPlayerManager",
                     "LandscapeGizmoActiveActor", "InstancedFoliageActor", "WorldPartitionHLOD"}
_MAX_LABELS = 40


def _label_candidates(proj, world, only, hidden, in_editor=True):
    """画面里看得见的 actor：包围盒中心在画面内、在相机前、投影够大，并且从相机到中心的射线没被别的东西先挡住。"""
    hidden_set = set(hidden or [])
    if only:
        pool = list(only)
    elif in_editor:
        pool = [a for a in _all_actors() if a not in hidden_set]
    else:                               # PIE：游戏世界里的 actor（编辑器的 actor 子系统只看编辑器世界）
        pool = list(unreal.GameplayStatics.get_all_actors_of_class(world, unreal.Actor) or [])
    cands = []
    for a in pool:
        cls = a.get_class().get_name()
        if cls in _NO_LABEL_CLASSES or cls.endswith("Volume") or cls.endswith("Info"):
            continue
        try:
            if a.is_hidden_ed() or a.is_temporarily_hidden_in_editor():
                continue
        except Exception:
            pass
        try:
            center, ext = a.get_actor_bounds(False, False)
        except Exception:
            continue
        radius = ext.length()
        d = center - proj.o
        if abs(d.x) <= ext.x and abs(d.y) <= ext.y and abs(d.z) <= ext.z:
            continue                    # 相机在它的包围盒里（天空球、大体积）：没有可指的位置
        point = radius < 1.0
        if point:                       # 灯光、相机等没有几何的 actor：按位置标
            center = a.get_actor_location()
        hit = proj(center)
        if hit is None:
            continue
        x, y, z = hit
        if not (0.0 <= x < proj.w and 0.0 <= y < proj.h):
            continue
        size = 12.0 if point else radius / (z * proj.th) * proj.w * 0.5
        if size < 6.0:
            continue
        cands.append((size, a, center, x, y, z, radius))
    cands.sort(key=lambda c: -c[0])
    out = []
    only_set = set(only or [])
    for _size, a, center, x, y, z, radius in cands[:_MAX_LABELS * 2]:
        dist = (center - proj.o).length()
        hit = unreal.SystemLibrary.line_trace_single(world, proj.o, center, unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, True,
                                                     list(hidden or []), unreal.DrawDebugTrace.NONE, True)
        t = hit.to_tuple() if hit else None
        if t and t[0] and t[9] is not None and t[9] != a and t[3] < dist - max(radius * 0.5, 50.0):
            if not only_set or t[9] in only_set:
                continue                # 被别的东西挡住了
        out.append((a, center, x, y, z))
        if len(out) >= _MAX_LABELS:
            break
    return out


def _nice_spacing(dist):
    for s in (100.0, 200.0, 500.0, 1000.0, 2000.0, 5000.0, 10000.0, 20000.0, 50000.0, 100000.0):
        if s >= dist / 8.0:
            return s
    return 100000.0


def _trace_solid(world, start, end, hidden):
    """第一个命中点；跳过把起点包在里面的东西（天空球、大体积），返回 HitResult 元组或 None。"""
    ignore = list(hidden or [])
    for _ in range(4):
        hit = unreal.SystemLibrary.line_trace_single(world, start, end, unreal.TraceTypeQuery.TRACE_TYPE_QUERY1,
                                                     True, ignore, unreal.DrawDebugTrace.NONE, True)
        t = hit.to_tuple() if hit else None
        if not (t and t[0]):
            return None
        a = t[9]
        if a is None:
            return t
        try:
            center, ext = a.get_actor_bounds(False, False)
        except Exception:
            return t
        d = start - center
        if not (abs(d.x) <= ext.x and abs(d.y) <= ext.y and abs(d.z) <= ext.z):
            return t
        ignore.append(a)
    return None


def _grid_plane(proj, world, hidden):
    """网格画在画面中心看到的地面高度上（中心射线命中点的 Z）。中心射线打空（看向天边）时用相机正下方的地面高度
    （下面也是空的就用 Z=0），焦点取相机前方地面上的一点。返回 (焦点, 平面高度) 或 None（平面和相机等高，看不到）。"""
    d = proj.f
    t = _trace_solid(world, proj.o, proj.o + d * 2000000.0, hidden)
    if t:
        return t[5], float(t[5].z)
    down = _trace_solid(world, proj.o, proj.o - unreal.Vector(0.0, 0.0, 2000000.0), hidden)
    gz = float(down[5].z) if down else 0.0
    height = abs(proj.o.z - gz)
    if height < 1.0:
        return None
    if d.z * (gz - proj.o.z) > 1e-4:          # 朝着平面看：取视线和平面的交点
        return proj.o + d * ((gz - proj.o.z) / d.z), gz
    flat = unreal.Vector(d.x, d.y, 0.0)
    flat = flat * (1.0 / flat.length()) if flat.length() > 1e-4 else unreal.Vector(1.0, 0.0, 0.0)
    return unreal.Vector(proj.o.x, proj.o.y, gz) + flat * max(1000.0, height * 4.0), gz


def _fmt_m(cm):
    m = round(cm / 100.0, 1) + 0.0         # + 0.0：-0.0 → 0.0
    return ("%d" % round(m)) if abs(m - round(m)) < 1e-6 else ("%.1f" % m)


def _text(canvas, font, s, x, y, scale, color):
    """带深色底的文字（画在任何画面上都看得清）。"""
    black = unreal.LinearColor(0.0, 0.0, 0.0, 1.0)
    size = canvas.clipped_text_size(font, s, unreal.Vector2D(scale, scale))
    canvas.draw_texture(None, unreal.Vector2D(x - 3, y - 1), unreal.Vector2D(size.x + 6, size.y + 2), unreal.Vector2D(0, 0),
                        unreal.Vector2D(1, 1), unreal.LinearColor(0.0, 0.0, 0.0, 0.7), unreal.BlendMode.BLEND_TRANSLUCENT,
                        0.0, unreal.Vector2D(0.5, 0.5))
    canvas.draw_text(font, s, unreal.Vector2D(x, y), unreal.Vector2D(scale, scale), color, 0.0, black,
                     unreal.Vector2D(1, 1), False, False, False, black)


def _annotate(rt, world, proj, labels, plane):
    """在渲染目标上画世界网格（标出坐标，单位米）和 actor 编号；返回网格参数。"""
    font = unreal.load_object(None, "/Engine/EngineFonts/Roboto.Roboto")
    canvas, _size, ctx = unreal.RenderingLibrary.begin_draw_canvas_to_render_target(world, rt)
    grid = None
    # 已占用的文字区域：actor 编号先占，坐标数字和它们或彼此重叠时不画（远处网格线挤在一起时数字会叠成一团）
    taken = [(x + 3, y - 24, x + 22, y) for (_a, _c, x, y, _z) in labels]

    def free(x0, y0, x1, y1):
        if any(x0 < b[2] and b[0] < x1 and y0 < b[3] and b[1] < y1 for b in taken):
            return False
        taken.append((x0, y0, x1, y1))
        return True
    try:
        if plane is not None:
            focus, gz = plane
            spacing = _nice_spacing((focus - proj.o).length())
            n = 10
            fx, fy = round(focus.x / spacing) * spacing, round(focus.y / spacing) * spacing
            span = n * spacing
            thin = unreal.LinearColor(0.55, 0.62, 0.7, 1.0)     # 画布画线不混合透明度：用偏暗的灰蓝，不盖住画面
            for axis in ("x", "y"):
                for i in range(-n, n + 1):
                    c = (fx if axis == "x" else fy) + i * spacing
                    pts = []
                    for k in range(65):
                        t = -span + 2.0 * span * k / 64.0
                        pts.append(proj(unreal.Vector(c, fy + t, gz) if axis == "x" else unreal.Vector(fx + t, c, gz)))
                    on_axis = abs(c) < 1e-3
                    # x=常数 的线平行于 Y 轴：x=0 那条就是 Y 轴，按 UE 的轴色画绿色；y=0 那条是 X 轴，画红色
                    col = (unreal.LinearColor(0.2, 1.0, 0.2, 0.9) if axis == "x" else unreal.LinearColor(1.0, 0.25, 0.25, 0.9)) \
                        if on_axis else thin
                    for a, b in zip(pts, pts[1:]):
                        if a is None or b is None:
                            continue
                        if max(abs(a[0]), abs(b[0])) > proj.w * 4 or max(abs(a[1]), abs(b[1])) > proj.h * 4:
                            continue
                        canvas.draw_line(unreal.Vector2D(a[0], a[1]), unreal.Vector2D(b[0], b[1]), 2.0 if on_axis else 1.0, col)
                    if i % 2 == 0:      # 坐标数字标在这条线和过焦点的另一方向线的交点上
                        q = proj(unreal.Vector(c, fy, gz) if axis == "x" else unreal.Vector(fx, c, gz))
                        tag = "%s=%sm" % (axis, _fmt_m(c))
                        if q and 0 <= q[0] < proj.w - 40 and 0 <= q[1] < proj.h - 12:
                            size = canvas.clipped_text_size(font, tag, unreal.Vector2D(1.0, 1.0))
                            if free(q[0] + 1, q[1] + 2, q[0] + size.x + 7, q[1] + size.y + 4):
                                _text(canvas, font, tag, q[0] + 4, q[1] + 3, 1.0, unreal.LinearColor(0.85, 0.9, 1.0, 1.0))
            grid = {"plane_z_cm": round(gz, 1), "spacing_cm": spacing, "focus": _js(focus)}
        yellow = unreal.LinearColor(1.0, 0.85, 0.1, 1.0)
        for i, (a, center, x, y, z) in enumerate(labels, 1):
            canvas.draw_texture(None, unreal.Vector2D(x - 3, y - 3), unreal.Vector2D(6, 6), unreal.Vector2D(0, 0),
                                unreal.Vector2D(1, 1), yellow, unreal.BlendMode.BLEND_OPAQUE, 0.0, unreal.Vector2D(0.5, 0.5))
            _text(canvas, font, str(i), x + 6, y - 22, 1.3, yellow)
    finally:
        unreal.RenderingLibrary.end_draw_canvas_to_render_target(world, ctx)
    return grid


def capture_viewport(args, stop):
    """截图：当前视口相机位置；camera=相机 actor 的视角；frame=[actor…] 从能框住它们的位置拍；pie=true 是 PIE 的玩家画面。
    view 看单个 GBuffer 图层，hide 关掉某类渲染功能，only / hidden_actors 只渲染 / 不渲染指定 actor。
    annotate=true 时在图上画世界网格（地面高度，坐标单位米）并给看得见的 actor 标编号，编号对应 result.annotations。
    都用临时 SceneCapture2D 离屏渲染：不改动编辑器视口，UE 窗口在后台也能截。"""
    w = int(args.get("width") or 1280)
    h = int(args.get("height") or 720)
    if "-nullrhi" in unreal.SystemLibrary.get_command_line().lower():
        return _err("这个 UE 是无渲染模式（-nullrhi）启动的，截不了图")
    if args.get("pie") and (args.get("only") or args.get("hidden_actors")):
        return _err("pie 截图不支持 only / hidden_actors（它们指的是编辑器里的 actor，不是游戏里的副本）")
    cam = _resolve_view(args, w, h)
    if isinstance(cam, str):
        return _err(cam)
    loc, rot, fov, what, world = cam
    view, hide, only, hidden, error, note = _render_args(args)
    if error:
        return _err(error)
    if _views_pending([view], loc, rot, fov, hide, only, hidden, world):
        return {"success": False, "compiling": True, "error": "图层视图 %s 的着色器还在编译，几秒后重试" % view}
    path = os.path.join(tempfile.gettempdir(), "hagent_ue_shot_%d.png" % int(time.time() * 1000))
    F = unreal.TextureRenderTargetFormat
    # 数据图层（粗糙度、法线、深度…）写进线性目标，PNG 里的数值就是原值；颜色（lit / unlit / basecolor）要 sRGB 才和视口观感一致
    data = _BUFFER_VIEWS.get(view, (None, "rgb"))[1] != "rgb"
    rt = _capture_rt(loc, rot, fov, w, h, F.RTF_RGBA8 if data else F.RTF_RGBA8_SRGB, view, hide, only, hidden, world)
    out = {"camera": _camera_json(loc, rot, fov, w, h)}
    in_editor = world == _world()
    if args.get("annotate"):
        proj = _Proj(loc, rot, fov, w, h)
        labels = _label_candidates(proj, world, only, hidden, in_editor)
        grid = _annotate(rt, world, proj, labels, _grid_plane(proj, world, hidden))
        out["annotations"] = [{"n": i, "label": a.get_actor_label(), "name": a.get_name(), "class": a.get_class().get_name(),
                               "location": _js(a.get_actor_location()), "pixel": [int(x), int(y)],
                               "distance_m": round(z / 100.0, 1)} for i, (a, _c, x, y, z) in enumerate(labels, 1)]
        if grid:
            out["grid"] = grid
    unreal.RenderingLibrary.export_render_target(world, rt, os.path.dirname(path), os.path.basename(path))
    extra = []
    if view != "lit":
        extra.append("图层 %s" % view)
    if hide:
        extra.append("关掉 %s" % "、".join(hide))
    if only:
        extra.append("只渲染 %d 个 actor" % len(only))
    if hidden:
        extra.append("不渲染 %d 个 actor" % len(hidden))
    text = "%s截图（%dx%d%s）" % (what, w, h, ("，" + "，".join(extra)) if extra else "")
    if view == "normal":
        text += "。法线按 n*0.5+0.5 显示（世界空间，+Z 朝上偏蓝）"
    elif view == "depth":
        text += "。深度按 log2(厘米)/20 显示，越亮越远"
    if args.get("annotate"):
        text += "。图上黄色编号对应 annotations（只标看得见、没被挡住的 actor，最多 %d 个）" % _MAX_LABELS
        if out.get("grid"):
            text += "；灰蓝色网格画在 Z=%s 米的地面上，每格 %s 米，红线是 X 轴（y=0），绿线是 Y 轴（x=0）" % (
                _fmt_m(out["grid"]["plane_z_cm"]), _fmt_m(out["grid"]["spacing_cm"]))
        if not in_editor:
            text += "；PIE 里标的是游戏中的 actor（位置是此刻的位置，结束 PIE 后就没了）"
    text += "。想知道某个像素是什么物体、在世界哪里：用同样的相机参数调 ue_probe_pixel"
    if note:
        text += "。" + note
    out["text"] = text
    return {"success": True, "result": out, "_await_file": path,
            "_image_note": "[UE screenshot attached — check the level visually]"}


def _material_info(mat):
    """材质的排查信息：实例链、各级覆盖的参数值、用到的贴图、混合模式 / 着色模型 / 双面。"""
    MEL = unreal.MaterialEditingLibrary
    info, chain, cur = {"path": mat.get_path_name()}, [], mat
    while isinstance(cur, unreal.MaterialInstance) and len(chain) < 8:
        params = {}
        for n in MEL.get_scalar_parameter_names(cur):
            params[str(n)] = round(MEL.get_material_instance_scalar_parameter_value(cur, n), 4)
        for n in MEL.get_vector_parameter_names(cur):
            c = MEL.get_material_instance_vector_parameter_value(cur, n)
            params[str(n)] = [round(c.r, 4), round(c.g, 4), round(c.b, 4), round(c.a, 4)]
        for n in MEL.get_texture_parameter_names(cur):
            t = MEL.get_material_instance_texture_parameter_value(cur, n)
            params[str(n)] = t.get_path_name() if t else None
        for n in MEL.get_static_switch_parameter_names(cur):
            params[str(n)] = bool(MEL.get_material_instance_static_switch_parameter_value(cur, n))
        chain.append({"instance": cur.get_path_name(), "params": dict(list(params.items())[:60])})
        cur = cur.get_editor_property("parent")
    if chain:
        info["instance_chain"] = chain
    base = cur if isinstance(cur, unreal.Material) else None
    if base is not None:
        info["base_material"] = base.get_path_name()
        for prop in ("blend_mode", "shading_model", "two_sided", "material_domain"):
            try:
                info[prop] = _js(base.get_editor_property(prop))
            except Exception:
                pass
        try:
            info["textures"] = [t.get_path_name() for t in MEL.get_used_textures(base)][:30]
        except Exception:
            pass
    return info


def probe_pixel(args, stop):
    """画面上一个像素：各图层的数值，以及从相机穿过这个像素打一条射线命中的 actor / 组件 / 材质（含实例参数、贴图）。
    像素位置用 x / y（按 width × height 的截图算）或 u / v（0~1）给出。"""
    w = int(args.get("width") or 1280)
    h = int(args.get("height") or 720)
    if args.get("u") is not None and args.get("v") is not None:
        u, v = float(args["u"]), float(args["v"])
    elif args.get("x") is not None and args.get("y") is not None:
        u, v = (float(args["x"]) + 0.5) / w, (float(args["y"]) + 0.5) / h
    else:
        return _err("需要 x / y（像素）或 u / v（0~1）")
    if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0):
        return _err("像素位置在画面外")
    cam = _resolve_view(args, w, h)
    if isinstance(cam, str):
        return _err(cam)
    loc, rot, fov, what, world_ = cam
    if args.get("pie") and (args.get("only") or args.get("hidden_actors")):
        return _err("pie 不支持 only / hidden_actors")
    view, hide, only, hidden, error, note = _render_args(dict(args, view="lit"))
    if error:
        return _err(error)
    views = [str(x).lower() for x in (args.get("views") or VIEWS)]
    bad = [x for x in views if x not in VIEWS]
    if bad:
        return _err("views 里不认识：%s（可选 %s）" % ("、".join(bad), " / ".join(VIEWS)))
    out = {"camera": what, "uv": [round(u, 4), round(v, 4)]}
    if "-nullrhi" not in unreal.SystemLibrary.get_command_line().lower():
        pending = _views_pending(views, loc, rot, fov, hide, only, hidden, world_)
        if pending:
            return {"success": False, "compiling": True, "error": "图层视图 %s 的着色器还在编译，几秒后重试" % "、".join(pending)}
        # 低分辨率渲染（保持宽高比）读一个点，够看数值
        sw = min(w, 480)
        sh = max(1, int(round(h * sw / float(w))))
        world, fmt, values = world_, unreal.TextureRenderTargetFormat.RTF_RGBA16F, {}
        for vw in views:
            rt = _capture_rt(loc, rot, fov, sw, sh, fmt, vw, hide, only, hidden, world_)
            c = unreal.RenderingLibrary.read_render_target_raw_uv(world, rt, u, v)
            values[vw] = _decode(vw, c) if vw in _BUFFER_VIEWS else [round(c.r, 3), round(c.g, 3), round(c.b, 3)]
        out["values"] = values
    out["hit"] = _trace_pixel(loc, rot, fov, w, h, u, v, hidden, world_)
    if note:
        out["note"] = note
    return _ok(out)


def _trace_pixel(loc, rot, fov, w, h, u, v, hidden=None, world=None):
    """从相机穿过像素打可见性射线（复杂碰撞），返回命中的对象与材质。没有碰撞的东西（常见：植被、粒子、半透明）打不到。"""
    import math
    tan_h = math.tan(math.radians(float(fov)) / 2.0)
    tan_v = tan_h * float(h) / float(w)
    d = rot.get_forward_vector() + rot.get_right_vector() * ((2.0 * u - 1.0) * tan_h) \
        + rot.get_up_vector() * ((1.0 - 2.0 * v) * tan_v)
    d = d.normal()
    hit = unreal.SystemLibrary.line_trace_single(world or _world(), loc, loc + d * 2000000.0, unreal.TraceTypeQuery.TRACE_TYPE_QUERY1,
                                                 True, list(hidden or []), unreal.DrawDebugTrace.NONE, True)
    t = hit.to_tuple() if hit else None
    if not t or not t[0]:
        return {"hit": False, "note": "射线没打到有碰撞的物体（天空，或没有碰撞的植被 / 粒子 / 半透明）"}
    actor, comp, item, face = t[9], t[10], t[13], t[15]
    res = {"hit": True, "distance_cm": round(t[3], 1), "location": _js(t[5]), "normal": _js(t[7])}
    if actor:
        res["actor"] = {"label": actor.get_actor_label(), "name": actor.get_name(), "class": actor.get_class().get_name()}
    if comp:
        res["component"] = {"name": comp.get_name(), "class": comp.get_class().get_name()}
        if item is not None and item >= 0 and isinstance(comp, unreal.InstancedStaticMeshComponent):
            res["component"]["instance_index"] = item
        if isinstance(comp, unreal.StaticMeshComponent):
            sm = comp.get_editor_property("static_mesh")
            res["component"]["static_mesh"] = sm.get_path_name() if sm else None
        mat, section = None, -1
        try:
            mat, section = comp.get_material_from_collision_face_index(face)
        except Exception:
            pass
        if mat is None and comp.get_num_materials() == 1:
            mat, section = comp.get_material(0), 0
        if mat is not None:
            res["material_slot"] = section
            res["material"] = _material_info(mat)
        else:
            res["materials"] = [m.get_path_name() for m in comp.get_materials() if m][:16]
            res["note"] = "没能从碰撞面定位到具体材质槽，列出组件的全部材质"
    return res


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


# ── 内存保护：一次 Python 调用里 UE 不回收内存（导入、改主材质、重编着色器的旧数据一直堆着），
#    连续做重操作会把系统内存吃光，UE 崩溃、整台电脑卡死（2026-12-03 实际发生过两次）。
#    所以不开撤销事务（事务把被改对象整份序列化存着，引擎从不按 UndoBufferSize 清理，GC 也释放不了）；
#    一次调用涨得多就结束后回收一次。 ──

MIN_FREE_GB_TO_START = 8.0      # 系统可提交内存低于它：不开始执行
MIN_FREE_GB_WHILE_RUNNING = 5.0 # 执行中低于它：在下一行 Python 中断
GC_AFTER_GROWTH_GB = 3.0        # 一次调用让 UE 内存涨了这么多：结束后回收一次


_free_commit_gb = sysmem.free_commit_gb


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


def trim_memory(args, stop):
    """App 的内存保护在系统内存吃紧时调用（不给模型用）：回收已经没人引用的对象
    （旧着色器、导入中间数据、卸掉的分区里的 Actor）。内存紧张时也必须能跑，所以不做 _memory_refusal。"""
    before = _process_gb()
    unreal.SystemLibrary.collect_garbage()
    after = _process_gb()
    return _ok({"before_gb": round(before, 2) if before is not None else None,
                "after_gb": round(after, 2) if after is not None else None})


_UE_STATIC_FN = "builtin_function_or_method_with_closure"


def _safe_static_fn(v):
    """UE 的静态函数对象（从类上取下来的 unreal.SomeLibrary.func）→ 行为一样、每次按名字现查的 Python 函数。"""
    owner, name = getattr(v, "__self__", None), getattr(v, "__name__", None)
    if owner is None or not name:
        return None

    def call(*a, **kw):
        return getattr(owner, name)(*a, **kw)
    call.__name__, call.__qualname__, call.__doc__ = name, getattr(v, "__qualname__", name), getattr(v, "__doc__", None)
    return call


def _detach_static_fns(g):
    """UE 5.7 的 Python：静态函数对象活过创建它的那次调用后，下一次 Python 垃圾回收（UE 回收内存、开 PIE 时都会触发）
    遍历到它就会让 UE 崩溃。代码里定义了函数时，全局变量和函数互相引用、调用结束后不会马上释放，
    `load = unreal.EditorAssetLibrary.load_asset` 这类写法就会留下它：调用结束时换成等价的 Python 函数。
    全局变量和其中的列表 / 元组 / 字典 / 集合、全局函数的默认参数都换。"""
    def fix(v):
        return _safe_static_fn(v) if type(v).__name__ == _UE_STATIC_FN else v

    for k, v in list(g.items()):
        if type(v).__name__ == _UE_STATIC_FN:
            g[k] = fix(v)
        elif isinstance(v, list):
            v[:] = [fix(x) for x in v]
        elif isinstance(v, tuple) and any(type(x).__name__ == _UE_STATIC_FN for x in v):
            g[k] = tuple(fix(x) for x in v)
        elif isinstance(v, dict) and v is not g:
            for dk, dv in list(v.items()):
                if type(dv).__name__ == _UE_STATIC_FN:
                    v[dk] = fix(dv)
        elif isinstance(v, set) and any(type(x).__name__ == _UE_STATIC_FN for x in v):
            g[k] = set(fix(x) for x in v)
        elif isinstance(v, types.FunctionType) and v.__defaults__ and any(type(x).__name__ == _UE_STATIC_FN for x in v.__defaults__):
            v.__defaults__ = tuple(fix(x) for x in v.__defaults__)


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
    # 代码新建的 actor 记进改动列表（能撤销），按引擎的「生成了 actor」通知记：打开地图、加载分区进来的不算；
    # 其它改动没法自动追踪。没有辅助插件时不记
    lib = _editor_lib()
    tracking = lib is not None and hasattr(lib, "begin_tracking_spawned_actors")
    world0 = _world()
    if tracking:
        lib.begin_tracking_spawned_actors()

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
                _detach_static_fns(g)
    except _Interrupt as e:
        err = str(e)
    except Exception:
        err = traceback.format_exc()[-4000:]
    mem1 = _process_gb()
    grew = (mem1 - mem0) if mem0 is not None and mem1 is not None else 0.0
    note = ""
    if grew >= GC_AFTER_GROWTH_GB:
        unreal.SystemLibrary.collect_garbage()      # 放掉旧着色器、导入中间数据
        note = "这次调用让 UE 内存涨了 %.1f GB，已回收（现在 %.1f GB）。重操作请分批做。" % (
            grew, _process_gb() or mem1 or 0)
    new = list(lib.end_tracking_spawned_actors() or []) if tracking else []
    if _world() != world0:      # 代码打开了别的关卡：新关卡初始化时引擎生成的 actor 不是改动
        new = []
    changes = [{"op": "spawned", "actors": _actor_paths(new), "labels": [a.get_actor_label() for a in new]}] if new else []
    if err is not None:
        out = {"success": False, "error": err, "output": buf.getvalue()[-20000:]}
        if note:
            out["memory_note"] = note
        if changes:
            out["_ue_changes"] = changes
        return out
    res = {"output": buf.getvalue()[-20000:], "execution_time": round(time.time() - t0, 2)}
    if "_result" in g:
        res["value"] = _js(g["_result"])
    if note:
        res["memory_note"] = note
    return _ok(res, **({"_ue_changes": changes} if changes else {}))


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
    "run_console_command": run_console_command, "capture_viewport": capture_viewport, "probe_pixel": probe_pixel, "play": play, "undo_change": undo_change, "flush_log": flush_log,
    "execute_python": execute_python, "trim_memory": trim_memory,
    **ue_material.TOOLS,
    **ue_blueprint.TOOLS,
    **ue_widget.TOOLS,
    **ue_code.TOOLS,
    **ue_panels.TOOLS,
}


def dispatch(name, args, stop):
    fn = TOOLS.get(name)
    if fn is None:
        return _err("UE 侧没有工具 %s" % name)
    return fn(args or {}, stop)
