# SPDX-License-Identifier: GPL-3.0-or-later
# Houdini Agent bridge for Blender (4.2 and later).
#
# Houdini Agent copies this file into <Blender config>/<version>/scripts/startup/ and deletes it when its
# Blender plugin is turned off. Blender imports startup scripts and calls register() at launch, so the bridge
# runs with every Blender session: a local JSON-lines server on 127.0.0.1 (port 45600 upward) that only the
# Houdini Agent app on this computer talks to. ping / stop are answered on the socket thread; every tool runs
# on Blender's main thread (bpy.app.timers) and each modifying call ends with one undo step.
#
# Each running Blender registers <data root>/HoudiniAgent/blender_bridges/<pid>.json so the app can find it.

import ast
import base64
import contextlib
import io
import json
import math
import os
import queue
import re
import socket
import struct
import sys
import tempfile
import threading
import time
import traceback
import zlib

import bpy
import bmesh
import mathutils
from mathutils import Euler, Matrix, Vector

try:
    import numpy as np
except Exception:  # pragma: no cover - Blender ships numpy
    np = None

REV = 3
BASE_PORT = 45600
AGENT_FILE = "<houdini-agent>"
MODIFYING = {"create_object", "modify_objects", "delete_objects", "import_files", "execute_python", "node_edit", "bake",
             "bake_material", "animate"}
_py_changed = [True]      # 上一次 execute_python 有没有改动场景（没改就不推撤销步骤，免得弄乱用户的撤销历史）

_jobs = queue.Queue()
_stop = threading.Event()
_info = {"blender": bpy.app.version_string, "file": "", "dirty": False, "scene": "", "busy": "", "last_pump": time.time()}
_srv = {"sock": None, "port": 0, "thread": None, "reg": None}
_ns = {}


# ───────────────────────────── registration & server ─────────────────────────────

def _data_root():
    over = os.environ.get("HAGENT_STATE_DIR")
    if over:
        return over
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    elif sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "HoudiniAgent")


def _register_file():
    d = os.path.join(_data_root(), "blender_bridges")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "%d.json" % os.getpid())
    data = {"pid": os.getpid(), "port": _srv["port"], "started_at": time.time(), "bridge_rev": REV,
            "blender": bpy.app.version_string, "exe": bpy.app.binary_path}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    _srv["reg"] = path


def _unregister_file():
    p = _srv.get("reg")
    if p:
        try:
            os.remove(p)
        except OSError:
            pass
        _srv["reg"] = None


def _ping():
    return {"status": "ok", "pid": os.getpid(), "port": _srv["port"], "bridge_rev": REV, "blender": _info["blender"],
            "file": _info["file"], "dirty": _info["dirty"], "scene": _info["scene"], "busy": _info["busy"],
            "main_lag": round(time.time() - _info["last_pump"], 2)}


def _send(conn, obj):
    conn.sendall((json.dumps(obj, ensure_ascii=False, default=_jsonable) + "\n").encode("utf-8"))


def _client(conn):
    try:
        conn.settimeout(None)
        data = b""
        while not data.endswith(b"\n"):
            chunk = conn.recv(65536)
            if not chunk:
                return
            data += chunk
        msg = json.loads(data.decode("utf-8", "replace"))
        mid, action, payload = msg.get("id"), msg.get("action"), msg.get("payload") or {}
        if action == "ping":
            return _send(conn, {"id": mid, "success": True, "result": _ping()})
        if action == "stop":
            _stop.set()
            return _send(conn, {"id": mid, "success": True, "result": {"stopped": True}})
        if action != "execute_tool":
            return _send(conn, {"id": mid, "success": False, "error": "unknown action %r" % action})
        done = threading.Event()
        box = {}
        _jobs.put((payload.get("name") or "", payload.get("args") or {}, done, box))
        done.wait()
        _send(conn, {"id": mid, "success": True, "result": box.get("result")})
    except Exception as e:
        try:
            _send(conn, {"id": None, "success": False, "error": str(e)})
        except Exception:
            pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _serve(sock):
    while True:
        try:
            conn, _ = sock.accept()
        except OSError:
            return
        threading.Thread(target=_client, args=(conn,), daemon=True).start()


def _start_server():
    for port in range(BASE_PORT, BASE_PORT + 50):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform == "win32":
            s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", 0x4), 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            s.close()
            continue
        s.listen(8)
        _srv.update(sock=s, port=port)
        _srv["thread"] = threading.Thread(target=_serve, args=(s,), daemon=True, name="houdini-agent-bridge")
        _srv["thread"].start()
        return True
    return False


def _refresh_info():
    try:
        _info["file"] = bpy.data.filepath
        _info["dirty"] = bool(bpy.data.is_dirty)
        _info["scene"] = bpy.context.scene.name if bpy.context.scene else ""
    except Exception:
        pass


def _pump():
    _info["last_pump"] = time.time()
    try:
        name, args, done, box = _jobs.get_nowait()
    except queue.Empty:
        _refresh_info()
        return 0.05
    _info["busy"] = name
    _stop.clear()
    try:
        box["result"] = _run_tool(name, args)
    except BaseException as e:  # noqa: B902 - KeyboardInterrupt from stop must not kill the timer
        box["result"] = {"success": False, "error": "%s: %s" % (type(e).__name__, e)}
    finally:
        _info["busy"] = ""
        _refresh_info()
        _info["last_pump"] = time.time()
        done.set()
    return 0.0 if not _jobs.empty() else 0.05


# ───────────────────────────── helpers ─────────────────────────────

class ToolError(Exception):
    pass


def _jsonable(v):
    if isinstance(v, (Vector, Euler, mathutils.Color, mathutils.Quaternion)):
        return [round(x, 5) for x in v]
    if isinstance(v, Matrix):
        return [[round(x, 5) for x in row] for row in v]
    if isinstance(v, bpy.types.ID):
        return v.name
    if isinstance(v, set):
        return sorted(v)
    try:
        return [_jsonable(x) for x in v]
    except TypeError:
        return str(v)


def _js(v, depth=0):
    """Plain JSON value for an RNA / mathutils value."""
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return round(v, 5)
    if isinstance(v, (Vector, Euler, mathutils.Color, mathutils.Quaternion)):
        return [round(x, 5) for x in v]
    if isinstance(v, Matrix):
        return [[round(x, 5) for x in row] for row in v]
    if isinstance(v, bpy.types.ID):
        return v.name
    if isinstance(v, set):
        return sorted(v)
    if isinstance(v, bpy.types.bpy_struct):
        return getattr(v, "name", None) or v.__class__.__name__
    if depth < 2:
        try:
            return [_js(x, depth + 1) for x in v]
        except TypeError:
            pass
    return str(v)


def _override():
    wm = bpy.context.window_manager
    for win in wm.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                region = next((r for r in area.regions if r.type == "WINDOW"), None)
                return {"window": win, "screen": win.screen, "area": area, "region": region}
    if wm.windows:
        return {"window": wm.windows[0], "screen": wm.windows[0].screen}
    return {}


def _view3d():
    ov = _override()
    area = ov.get("area")
    if not area:
        raise ToolError("没有 3D 视图：请用户在 Blender 里打开一个 3D Viewport")
    return area, ov["region"], area.spaces.active


def _undo_push(msg):
    try:
        bpy.ops.ed.undo_push(message=msg)
    except Exception:
        pass


def _obj(name):
    o = bpy.data.objects.get(str(name))
    if o is None:
        raise ToolError("没有物体 %r（用 blender_list_objects 查名字）" % name)
    return o


def _objs(names):
    if not names:
        raise ToolError("objects 为空")
    return [_obj(n) for n in names]


def _object_mode():
    if bpy.context.mode != "OBJECT" and bpy.context.view_layer.objects.active is not None:
        try:
            bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            pass


def _collection(name, create=True):
    if not name:
        return bpy.context.collection or bpy.context.scene.collection
    sc = bpy.context.scene
    if name == sc.collection.name or name in ("Scene Collection", "场景集合"):
        return sc.collection
    c = bpy.data.collections.get(name)
    if c is None:
        if not create:
            raise ToolError("没有集合 %r" % name)
        c = bpy.data.collections.new(name)
        sc.collection.children.link(c)
    return c


_ID_COLLECTIONS = {
    "Object": "objects", "Material": "materials", "Image": "images", "NodeTree": "node_groups", "Collection": "collections",
    "Mesh": "meshes", "Camera": "cameras", "Light": "lights", "World": "worlds", "Action": "actions", "Texture": "textures",
    "Curve": "curves", "Armature": "armatures", "Scene": "scenes", "Text": "texts", "VectorFont": "fonts",
    "ParticleSettings": "particles", "GeometryNodeTree": "node_groups", "ShaderNodeTree": "node_groups",
}


def _id_by_name(type_name, value):
    coll = getattr(bpy.data, _ID_COLLECTIONS.get(type_name, ""), None)
    if coll is None:
        raise ToolError("不知道怎么按名字找 %s" % type_name)
    v = coll.get(value)
    if v is None:
        raise ToolError("没有 %s %r" % (type_name, value))
    return v


def _coerce(prop, value):
    if prop is None:
        return value
    if prop.type == "POINTER" and isinstance(value, str):
        return _id_by_name(prop.fixed_type.identifier, value)
    if prop.type == "POINTER" and value is None:
        return None
    if prop.type == "ENUM" and getattr(prop, "is_enum_flag", False) and isinstance(value, str):
        return {value}
    if prop.type == "FLOAT" and getattr(prop, "array_length", 0) == 4 and isinstance(value, (list, tuple)) and len(value) == 3:
        return list(value) + [1.0]
    if prop.type in ("FLOAT", "INT") and getattr(prop, "array_length", 0) == 0 and isinstance(value, (list, tuple)):
        raise ToolError("%s 是单个数值" % prop.identifier)
    if prop.type == "FLOAT" and getattr(prop, "subtype", "") in ("ANGLE", "EULER") and isinstance(value, (int, float)):
        return value  # radians, as stored
    return value


_SQ_KEY = re.compile(r"\['([^'\]]*)'\]")


def _set_path(root, path, value):
    path = _SQ_KEY.sub(lambda m: '["%s"]' % m.group(1), str(path).strip())     # path_resolve 只认双引号
    if path.endswith("]"):
        i = path.rfind("[")
        parent = root.path_resolve(path[:i]) if i > 0 else root
        key = ast.literal_eval(path[i + 1:-1])
        if isinstance(value, str) and path[:i].endswith("materials"):
            value = _id_by_name("Material", value)
        parent[key] = value
        return
    i = path.rfind(".")
    parent = root.path_resolve(path[:i]) if i > 0 else root
    attr = path[i + 1:]
    prop = parent.bl_rna.properties.get(attr) if hasattr(parent, "bl_rna") else None
    if prop is None and not hasattr(parent, attr):
        raise ToolError("%s 没有属性 %s（用 blender_api_describe 查）" % (type(parent).__name__, attr))
    setattr(parent, attr, _coerce(prop, value))


def _set_props(root, props, errors):
    for k, v in (props or {}).items():
        try:
            _set_path(root, k, v)
        except Exception as e:
            errors.append({"property": k, "error": str(e)})


def _rna_props(struct, skip=(), limit=200):
    out = {}
    for p in struct.bl_rna.properties:
        k = p.identifier
        if k in ("rna_type",) or k in skip or p.type == "COLLECTION":
            continue
        try:
            v = getattr(struct, k)
        except Exception:
            continue
        if p.type == "POINTER" and v is not None and not isinstance(v, bpy.types.ID):
            continue
        out[k] = _js(v)
        if len(out) >= limit:
            break
    return out


def _world_bbox(o):
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def _deg(e):
    return [round(math.degrees(x), 3) for x in e]


def _modifiers_info(o, full=True):
    out = []
    for m in o.modifiers:
        d = {"name": m.name, "type": m.type, "show_viewport": m.show_viewport, "show_render": m.show_render}
        if full:
            d["props"] = _rna_props(m, skip=("name", "type", "show_viewport", "show_render", "show_in_editmode",
                                             "show_on_cage", "show_expanded", "is_active", "is_override_data",
                                             "use_apply_on_spline", "persistent_uid", "execution_time", "use_pin_to_last"))
        if m.type == "NODES" and m.node_group:
            d["node_group"] = m.node_group.name
            ins = {}
            for item in m.node_group.interface.items_tree:
                if getattr(item, "item_type", "") == "SOCKET" and item.in_out == "INPUT" and item.socket_type != "NodeSocketGeometry":
                    try:
                        ins[item.name] = {"identifier": item.identifier, "value": _js(m[item.identifier])}
                    except Exception:
                        ins[item.name] = {"identifier": item.identifier}
            d["inputs"] = ins
            warns = [{"type": w.type, "message": w.message} for w in getattr(m, "node_warnings", ())]
            if warns:
                d["warnings"] = warns
        ms = float(getattr(m, "execution_time", 0.0) or 0.0) * 1000.0
        if ms >= 0.1:
            d["ms"] = round(ms, 2)
        out.append(d)
    return out


# ── 修改器 / 几何节点计算后的几何 ──────────────────────────────────────────
# data_type → (foreach_get 的字段, 分量数)
_ATTR_FIELD = {"FLOAT": ("value", 1), "INT": ("value", 1), "INT8": ("value", 1), "BOOLEAN": ("value", 1),
               "FLOAT_VECTOR": ("vector", 3), "FLOAT2": ("vector", 2), "INT32_2D": ("value", 2),
               "FLOAT_COLOR": ("color", 4), "BYTE_COLOR": ("color", 4), "QUATERNION": ("value", 4),
               "FLOAT4X4": ("value", 16)}


def _attr_list(owner, domain=None):
    return [{"name": at.name, "domain": domain or at.domain, "type": at.data_type} for at in owner.attributes
            if not at.name.startswith(".")]


def _eval_components(o):
    """计算后的几何：({组件名: 数据块}, 实例信息, 持有者)。4.5+ 用 evaluated_geometry，更早的版本退回到网格 + depsgraph 实例。
    持有者（GeometrySet）要一直引用着，被回收后里面的数据块就失效了。"""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = o.evaluated_get(dg)
    comps, inst, g = {}, None, None
    if hasattr(ev, "evaluated_geometry"):
        g = ev.evaluated_geometry()
        for k in ("mesh", "pointcloud", "curves", "volume", "grease_pencil"):
            v = getattr(g, k, None)
            if v is not None:
                comps[k] = v
        ipc = g.instances_pointcloud()
        if ipc is not None and len(ipc.points):
            comps["instances"] = ipc
            refs = []
            for r in g.instance_references():
                refs.append(getattr(r, "name", "") or type(r).__name__)
            inst = {"count": len(ipc.points), "references": refs[:20]}
    else:
        if ev.type == "MESH":
            comps["mesh"] = ev.data
        n = sum(1 for i in dg.object_instances if i.is_instance and i.parent and i.parent.original == o)
        if n:
            inst = {"count": n}
    return comps, inst, g


def _eval_summary(o):
    comps, inst, _keep = _eval_components(o)
    out = {}
    for k, v in comps.items():
        if k == "mesh":
            loops = np.zeros(len(v.polygons), dtype=np.int32)
            v.polygons.foreach_get("loop_total", loops)
            out[k] = {"verts": len(v.vertices), "edges": len(v.edges), "faces": len(v.polygons),
                      "triangles": int((loops - 2).sum()) if len(loops) else 0, "attributes": _attr_list(v)}
        elif k == "pointcloud":
            out[k] = {"points": len(v.points), "attributes": _attr_list(v)}
        elif k == "curves":
            out[k] = {"curves": len(v.curves), "points": len(v.points), "attributes": _attr_list(v)}
        elif k == "volume":
            out[k] = {"grids": [gr.name for gr in v.grids]}
        elif k == "grease_pencil":
            out[k] = {"layers": [la.name for la in v.layers]}
        elif k == "instances":
            out[k] = dict(inst or {}, attributes=_attr_list(v, "INSTANCE"))
    if inst and "instances" not in out:
        out["instances"] = inst
    return out


def _eval_attribute(o, name, limit):
    """读一个计算后属性的数值：个数、每个分量的 min / max / mean，前 limit 个值。"""
    comps, _inst, _keep = _eval_components(o)
    for k, v in comps.items():
        at = getattr(v, "attributes", None)
        at = at.get(name) if at is not None else None
        if at is None:
            continue
        domain = "INSTANCE" if k == "instances" else at.domain
        if at.data_type not in _ATTR_FIELD:
            return {"component": k, "domain": domain, "type": at.data_type, "count": len(at.data),
                    "values": [getattr(x, "value", None) for x in list(at.data)[:limit]]}
        field, width = _ATTR_FIELD[at.data_type]
        n = len(at.data)
        arr = np.zeros(n * width, dtype=np.float64 if at.data_type not in ("INT", "INT8", "INT32_2D", "BOOLEAN") else np.int64)
        if at.data_type == "BOOLEAN":
            b = np.zeros(n, dtype=bool)
            at.data.foreach_get("value", b)
            arr = b.astype(np.int64)
        else:
            tmp = np.zeros(n * width, dtype=np.float32 if arr.dtype == np.float64 else np.int32)
            at.data.foreach_get(field, tmp)
            arr = tmp.astype(arr.dtype)
        arr = arr.reshape(n, width) if width > 1 else arr.reshape(n, 1)
        res = {"component": k, "domain": domain, "type": at.data_type, "count": n}
        if n:
            res.update(min=_js(arr.min(axis=0).tolist()), max=_js(arr.max(axis=0).tolist()),
                       mean=_js(arr.mean(axis=0).tolist()))
            if width == 1:
                res = {kk: (vv[0] if kk in ("min", "max", "mean") else vv) for kk, vv in res.items()}
            vals = arr[:limit]
            res["values"] = _js((vals[:, 0] if width == 1 else vals).tolist())
        return res
    have = sorted({a["name"] for c in _eval_summary(o).values() if isinstance(c, dict) for a in c.get("attributes") or []})
    raise ToolError("计算后的几何里没有属性 %r；有：%s" % (name, ", ".join(have) or "（无）"))


def _add_modifiers(o, mods, errors):
    for spec in mods or []:
        try:
            typ = str(spec.get("type") or "").upper()
            items = bpy.types.Modifier.bl_rna.properties["type"].enum_items
            if typ not in items:
                raise ToolError("未知修改器类型 %r" % typ)
            m = o.modifiers.new(spec.get("name") or items[typ].name, typ)
            if m is None:
                raise ToolError("这个物体类型不能加 %s 修改器" % typ)
            if typ == "NODES" and spec.get("node_group"):
                m.node_group = _id_by_name("NodeTree", spec["node_group"])
            _set_props(m, spec.get("props"), errors)
            if spec.get("inputs"):
                if not m.node_group:
                    raise ToolError("inputs 需要 node_group")
                ids = {it.name: it.identifier for it in m.node_group.interface.items_tree
                       if getattr(it, "item_type", "") == "SOCKET" and it.in_out == "INPUT"}
                for k, v in spec["inputs"].items():
                    ident = ids.get(k, k)
                    try:
                        if isinstance(v, str) and k in ids:
                            cur = m.get(ident)
                            if cur is None or isinstance(cur, bpy.types.ID):
                                for coll in ("objects", "collections", "materials", "images"):
                                    hit = getattr(bpy.data, coll).get(v)
                                    if hit is not None:
                                        v = hit
                                        break
                        m[ident] = v
                    except Exception as e:
                        errors.append({"property": "inputs.%s" % k, "error": str(e)})
                o.update_tag()
        except Exception as e:
            errors.append({"modifier": spec.get("type"), "error": str(e)})


def _material(name):
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        try:
            m.use_nodes = True
        except Exception:
            pass
    return m


def _assign_material(o, mat):
    data = o.data
    if data is None or not hasattr(data, "materials"):
        raise ToolError("%s 不能有材质" % o.name)
    if len(data.materials) == 0:
        data.materials.append(mat)
    else:
        for i in range(len(data.materials)):
            data.materials[i] = mat


def _set_parent(o, parent_name):
    mw = o.matrix_world.copy()
    if parent_name:
        o.parent = _obj(parent_name)
        o.matrix_parent_inverse = o.parent.matrix_world.inverted()
    else:
        o.parent = None
    o.matrix_world = mw


def _move_to_collection(o, coll):
    for c in list(o.users_collection):
        c.objects.unlink(o)
    coll.objects.link(o)


def _brief(o):
    d = {"name": o.name, "type": o.type, "location": _js(o.matrix_world.translation)}
    if o.type == "MESH" and o.data:
        d["verts"], d["faces"] = len(o.data.vertices), len(o.data.polygons)
    d["dimensions"] = _js(o.dimensions)
    if o.modifiers:
        d["modifiers"] = [m.name for m in o.modifiers]
    return d


# ───────────────────────────── tools: state & objects ─────────────────────────────

def t_get_state(a):
    C = bpy.context
    sc = C.scene
    us = sc.unit_settings
    fps = sc.render.fps / (sc.render.fps_base or 1)

    def coll_tree(c, depth=0):
        d = {"name": c.name, "objects": len(c.objects)}
        if c.children and depth < 3:
            d["children"] = [coll_tree(x, depth + 1) for x in c.children]
        return d

    st = {
        "blender": bpy.app.version_string, "file": bpy.data.filepath or "(未保存的新文件)", "dirty": bpy.data.is_dirty,
        "scene": sc.name, "scenes": [s.name for s in bpy.data.scenes],
        "units": {"system": us.system, "scale_length": us.scale_length, "length_unit": us.length_unit},
        "frames": {"start": sc.frame_start, "end": sc.frame_end, "current": sc.frame_current, "fps": round(fps, 3)},
        "render": {"engine": sc.render.engine, "resolution": [sc.render.resolution_x, sc.render.resolution_y],
                   "percentage": sc.render.resolution_percentage},
        "camera": sc.camera.name if sc.camera else None, "mode": C.mode,
        "active": C.view_layer.objects.active.name if C.view_layer.objects.active else None,
        "selected": [o.name for o in C.selected_objects][:50],
        "objects": len(sc.objects), "view_layer": C.view_layer.name,
        "collections": coll_tree(sc.collection),
    }
    try:
        area, region, space = _view3d()
        r3d = space.region_3d
        st["view"] = {"target": _js(r3d.view_location), "distance": round(r3d.view_distance, 3),
                      "rotation": _deg(r3d.view_rotation.to_euler()), "perspective": r3d.view_perspective,
                      "shading": space.shading.type}
    except ToolError:
        st["view"] = None
    return {"success": True, "result": st}


def t_list_objects(a):
    sc = bpy.context.scene
    objs = sc.objects
    if a.get("collection"):
        objs = _collection(a["collection"], create=False).all_objects
    nf = str(a.get("name_filter") or "").lower()
    typ = str(a.get("type") or "").upper()
    limit = max(1, min(int(a.get("limit") or 200), 2000))
    out, total = [], 0
    for o in objs:
        if nf and nf not in o.name.lower():
            continue
        if typ and o.type != typ:
            continue
        if a.get("selected_only") and not o.select_get():
            continue
        total += 1
        if len(out) >= limit:
            continue
        d = {"name": o.name, "type": o.type, "location": _js(o.matrix_world.translation)}
        if o.parent:
            d["parent"] = o.parent.name
        d["collections"] = [c.name for c in o.users_collection]
        if not o.visible_get():
            d["hidden"] = True
        if o.data is not None:
            d["data"] = o.data.name
        if o.type == "MESH":
            d["verts"], d["faces"] = len(o.data.vertices), len(o.data.polygons)
        if o.modifiers:
            d["modifiers"] = [m.name for m in o.modifiers]
        if o.material_slots:
            d["materials"] = [s.material.name if s.material else None for s in o.material_slots]
        out.append(d)
    return {"success": True, "result": {"count": total, "objects": out, "truncated": total > len(out)}}


def t_get_object(a):
    o = _obj(a.get("object"))
    lo, hi = _world_bbox(o)
    d = {"name": o.name, "type": o.type, "location": _js(o.location), "rotation": _deg(o.rotation_euler),
         "rotation_mode": o.rotation_mode, "scale": _js(o.scale), "dimensions": _js(o.dimensions),
         "world_location": _js(o.matrix_world.translation), "bbox_world": {"min": _js(lo), "max": _js(hi)},
         "parent": o.parent.name if o.parent else None, "children": [c.name for c in o.children],
         "collections": [c.name for c in o.users_collection], "visible": o.visible_get(), "hide_render": o.hide_render}
    data = o.data
    if o.type == "MESH":
        me = data
        d["mesh"] = {"name": me.name, "users": me.users, "verts": len(me.vertices), "edges": len(me.edges),
                     "faces": len(me.polygons), "triangles": sum(len(p.vertices) - 2 for p in me.polygons),
                     "uv_layers": [u.name for u in me.uv_layers],
                     "attributes": [{"name": at.name, "domain": at.domain, "type": at.data_type} for at in me.attributes
                                    if not at.name.startswith(".")],
                     "vertex_groups": [g.name for g in o.vertex_groups],
                     "shape_keys": [k.name for k in me.shape_keys.key_blocks] if me.shape_keys else []}
    elif data is not None:
        d["data"] = dict({"name": data.name, "type": type(data).__name__}, **_rna_props(data, limit=60))
        if o.type == "ARMATURE":
            d["data"]["bones"] = len(data.bones)
            d["data"]["root_bones"] = [b.name for b in data.bones if b.parent is None][:20]
    d["modifiers"] = _modifiers_info(o)
    if o.modifiers or o.type in ("CURVES", "POINTCLOUD", "VOLUME") or a.get("attribute"):
        d["evaluated"] = _eval_summary(o)
        if a.get("attribute"):
            d["attribute"] = _eval_attribute(o, str(a["attribute"]), max(0, min(int(a.get("values") or 10), 500)))
    d["constraints"] = [{"name": c.name, "type": c.type, "target": getattr(getattr(c, "target", None), "name", None)}
                        for c in o.constraints]
    d["material_slots"] = [{"slot": i, "material": s.material.name if s.material else None, "link": s.link}
                           for i, s in enumerate(o.material_slots)]
    custom = {k: _js(o[k]) for k in o.keys() if not k.startswith("_")}
    if custom:
        d["custom_properties"] = custom
    ad = o.animation_data
    if ad and ad.action:
        d["animation"] = {"action": ad.action.name, "frame_range": _js(ad.action.frame_range)}
    return {"success": True, "result": d}


def _torus(bm, major, minor, seg_major=48, seg_minor=12):
    rings = []
    for i in range(seg_major):
        u = 2 * math.pi * i / seg_major
        ring = []
        for j in range(seg_minor):
            v = 2 * math.pi * j / seg_minor
            r = major + minor * math.cos(v)
            ring.append(bm.verts.new((r * math.cos(u), r * math.sin(u), minor * math.sin(v))))
        rings.append(ring)
    for i in range(seg_major):
        for j in range(seg_minor):
            a, b = rings[i][j], rings[(i + 1) % seg_major][j]
            c, d = rings[(i + 1) % seg_major][(j + 1) % seg_minor], rings[i][(j + 1) % seg_minor]
            bm.faces.new((a, b, c, d))


def _primitive_mesh(kind, size, seg, name):
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    r = size / 2.0
    if kind == "cube":
        bmesh.ops.create_cube(bm, size=size, calc_uvs=True)
    elif kind == "plane":
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=r, calc_uvs=True)
    elif kind == "grid":
        n = seg or 10
        bmesh.ops.create_grid(bm, x_segments=n, y_segments=n, size=r, calc_uvs=True)
    elif kind == "circle":
        bmesh.ops.create_circle(bm, cap_ends=False, radius=r, segments=seg or 32, calc_uvs=True)
    elif kind == "uv_sphere":
        n = seg or 32
        bmesh.ops.create_uvsphere(bm, u_segments=n, v_segments=max(3, n // 2), radius=r, calc_uvs=True)
    elif kind == "ico_sphere":
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=r, calc_uvs=True)
    elif kind in ("cylinder", "cone"):
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg or 32, radius1=r,
                              radius2=r if kind == "cylinder" else 0.0, depth=size, calc_uvs=True)
    elif kind == "torus":
        _torus(bm, r * 0.75, r * 0.25, seg or 48, max(6, (seg or 48) // 4))
    elif kind == "monkey":
        bmesh.ops.create_monkey(bm, calc_uvs=True)
        bmesh.ops.scale(bm, vec=(r, r, r), verts=bm.verts)
    else:
        bm.free()
        raise ToolError("未知 primitive %r" % kind)
    del uv
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return me


def t_create_object(a):
    _object_mode()
    kind = str(a.get("kind") or "mesh").lower()
    size = float(a.get("size") or 2.0)
    seg = int(a.get("segments") or 0)
    prim = str(a.get("primitive") or ("cube" if kind == "mesh" else "")).lower()
    name = str(a.get("name") or (prim.replace("_", " ").title().replace(" ", "") if kind == "mesh" else kind.title()))
    if kind == "mesh":
        data = _primitive_mesh(prim, size, seg, name)
    elif kind == "empty":
        data = None
    elif kind == "light":
        lt = str(a.get("light_type") or "POINT").upper()
        data = bpy.data.lights.new(name, lt)
        data.energy = {"POINT": 1000.0, "SPOT": 1000.0, "AREA": 500.0, "SUN": 3.0}.get(lt, 1000.0)
    elif kind == "camera":
        data = bpy.data.cameras.new(name)
    elif kind == "curve":
        data = bpy.data.curves.new(name, "CURVE")
        data.dimensions = "3D"
        sp = data.splines.new("BEZIER")
        sp.bezier_points.add(1)
        for i, p in enumerate(sp.bezier_points):
            x = (-0.5 + i) * size
            p.co = (x, 0, 0)
            p.handle_left_type = p.handle_right_type = "AUTO"
    elif kind == "text":
        data = bpy.data.curves.new(name, "FONT")
        data.body = str(a.get("text") or "Text")
        data.size = size / 2.0
    else:
        raise ToolError("未知 kind %r" % kind)
    o = bpy.data.objects.new(name, data)
    if kind == "empty":
        o.empty_display_type = "PLAIN_AXES"
        o.empty_display_size = size / 2.0
    _collection(a.get("collection")).objects.link(o)
    errors = []
    if a.get("location") is not None:
        o.location = a["location"]
    if a.get("rotation") is not None:
        o.rotation_euler = [math.radians(x) for x in a["rotation"]]
    if a.get("scale") is not None:
        s = a["scale"]
        o.scale = (s, s, s) if isinstance(s, (int, float)) else s
    if a.get("parent"):
        bpy.context.view_layer.update()
        _set_parent(o, a["parent"])
    if a.get("material"):
        try:
            _assign_material(o, _material(a["material"]))
        except Exception as e:
            errors.append({"material": a["material"], "error": str(e)})
    _add_modifiers(o, a.get("add_modifiers"), errors)
    _set_props(o, a.get("properties"), errors)
    for x in bpy.context.selected_objects:
        x.select_set(False)
    try:
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
    except Exception:
        pass
    bpy.context.view_layer.update()
    res = {"success": True, "result": _brief(o)}
    if errors:
        res["property_errors"] = errors
    return res


def t_modify_objects(a):
    _object_mode()
    objs = _objs(a.get("objects"))
    if a.get("name") and len(objs) > 1:
        raise ToolError("name 只能用在单个物体上")
    errors = []
    for o in objs:
        try:
            if a.get("location") is not None:
                o.location = a["location"]
            if a.get("offset") is not None:
                o.location = o.location + Vector(a["offset"])
            if a.get("rotation") is not None:
                o.rotation_euler = [math.radians(x) for x in a["rotation"]]
            if a.get("scale") is not None:
                s = a["scale"]
                o.scale = (s, s, s) if isinstance(s, (int, float)) else s
            if a.get("name"):
                o.name = a["name"]
            if "parent" in a and a["parent"] is not None:
                bpy.context.view_layer.update()
                _set_parent(o, a["parent"])
            if a.get("hide") is not None:
                o.hide_set(bool(a["hide"]))
                o.hide_render = bool(a["hide"])
            if a.get("collection"):
                _move_to_collection(o, _collection(a["collection"]))
            if a.get("material"):
                _assign_material(o, _material(a["material"]))
            for mn in a.get("remove_modifiers") or []:
                m = o.modifiers.get(mn)
                if m is None:
                    errors.append({"object": o.name, "modifier": mn, "error": "没有这个修改器"})
                else:
                    o.modifiers.remove(m)
            _add_modifiers(o, a.get("add_modifiers"), errors)
            before = len(errors)
            _set_props(o, a.get("properties"), errors)
            for e in errors[before:]:
                e["object"] = o.name
        except Exception as e:
            errors.append({"object": o.name, "error": str(e)})
    bpy.context.view_layer.update()
    res = {"success": True, "result": [_brief(o) for o in objs]}
    if errors:
        res["property_errors"] = errors
    return res


def t_delete_objects(a):
    _object_mode()
    objs = _objs(a.get("objects"))
    gone = []
    todo = list(objs)
    if a.get("children"):
        for o in objs:
            todo += [c for c in o.children_recursive if c not in todo]
    else:
        for o in objs:
            for c in o.children:
                if c not in objs:
                    mw = c.matrix_world.copy()
                    c.parent = None
                    c.matrix_world = mw
    for o in todo:
        gone.append(o.name)
        bpy.data.objects.remove(o, do_unlink=True)
    return {"success": True, "result": {"deleted": gone}}


def t_select_objects(a):
    objs = _objs(a.get("objects"))
    for x in bpy.context.selected_objects:
        x.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    framed = False
    if a.get("focus", True):
        try:
            area, region, _ = _view3d()
            with bpy.context.temp_override(area=area, region=region):
                bpy.ops.view3d.view_selected()
            framed = True
        except Exception:
            pass
    return {"success": True, "result": {"selected": [o.name for o in objs], "active": objs[0].name, "framed": framed}}


# ───────────────────────────── tools: data blocks & node graphs ─────────────────────────────

def _data_coll(kind):
    coll = getattr(bpy.data, str(kind or ""), None)
    if not isinstance(coll, bpy.types.bpy_prop_collection):
        raise ToolError("未知 kind %r" % kind)
    return coll


def t_list_data(a):
    kind = a.get("kind")
    coll = _data_coll(kind)
    nf = str(a.get("name_filter") or "").lower()
    limit = max(1, min(int(a.get("limit") or 200), 2000))
    out, total = [], 0
    for d in coll:
        if nf and nf not in d.name.lower():
            continue
        total += 1
        if len(out) >= limit:
            continue
        e = {"name": d.name, "users": d.users}
        if d.use_fake_user:
            e["fake_user"] = True
        if d.library:
            e["library"] = d.library.filepath
        if kind == "images":
            e.update(size=list(d.size), filepath=d.filepath, packed=d.packed_file is not None, source=d.source,
                     colorspace=d.colorspace_settings.name)
        elif kind == "node_groups":
            e["type"] = d.bl_idname
        elif kind == "collections":
            e.update(objects=len(d.objects), children=[c.name for c in d.children])
        elif kind == "meshes":
            e.update(verts=len(d.vertices), faces=len(d.polygons))
        elif kind == "actions":
            e["frame_range"] = _js(d.frame_range)
        elif kind == "objects":
            e["type"] = d.type
        elif kind == "materials":
            e["node_tree"] = bool(getattr(d, "node_tree", None))
        out.append(e)
    return {"success": True, "result": {"count": total, "items": out, "truncated": total > len(out)}}


def _sock_key(sockets, s):
    same = [x for x in sockets if x.name == s.name]
    return s.name if len(same) == 1 else s.identifier


_NODE_BASE = None


def _graph(tree):
    global _NODE_BASE
    if _NODE_BASE is None:
        _NODE_BASE = {p.identifier for p in bpy.types.Node.bl_rna.properties}
    nodes = []
    for n in tree.nodes:
        d = {"name": n.name, "type": n.bl_idname}
        if n.label:
            d["label"] = n.label
        d["location"] = [round(n.location.x), round(n.location.y)]
        if n.parent:
            d["parent"] = n.parent.name
        props = {}
        for p in n.bl_rna.properties:
            k = p.identifier
            if k in _NODE_BASE or p.type == "COLLECTION":
                continue
            try:
                v = getattr(n, k)
            except Exception:
                continue
            if p.type == "POINTER" and v is not None and not isinstance(v, bpy.types.ID):
                continue
            props[k] = _js(v)
        if props:
            d["props"] = props
        ins = {}
        for s in n.inputs:
            if s.is_linked or not s.enabled or not hasattr(s, "default_value"):
                continue
            try:
                ins[_sock_key(n.inputs, s)] = _js(s.default_value)
            except Exception:
                pass
        if ins:
            d["inputs"] = ins
        d["outputs"] = [_sock_key(n.outputs, s) for s in n.outputs if s.enabled and s.bl_idname != "NodeSocketVirtual"]
        nodes.append(d)
    links = []
    for l in tree.links:
        links.append({"from": "%s.%s" % (l.from_node.name, _sock_key(l.from_node.outputs, l.from_socket)),
                      "to": "%s.%s" % (l.to_node.name, _sock_key(l.to_node.inputs, l.to_socket))})
        if not l.is_valid:
            links[-1]["invalid"] = True
    return {"nodes": nodes, "links": links}


def _interface(tree):
    out = []
    for it in tree.interface.items_tree:
        if getattr(it, "item_type", "") != "SOCKET":
            out.append({"panel": it.name})
            continue
        e = {"in_out": it.in_out, "name": it.name, "socket_type": it.socket_type, "identifier": it.identifier}
        if hasattr(it, "default_value"):
            try:
                e["default"] = _js(it.default_value)
            except Exception:
                pass
        for k in ("min_value", "max_value"):
            if hasattr(it, k):
                e[k] = _js(getattr(it, k))
        out.append(e)
    return out


def t_get_data(a):
    kind = a.get("kind")
    d = _data_coll(kind).get(str(a.get("name") or ""))
    if d is None:
        raise ToolError("没有 %s %r（用 blender_list_data 查）" % (kind, a.get("name")))
    out = {"name": d.name, "type": d.bl_rna.identifier, "users": d.users}
    out["props"] = _rna_props(d, skip=("name", "name_full", "session_uid", "is_evaluated", "original", "users",
                                       "is_embedded_data", "tag", "is_runtime_data", "is_editable", "is_missing",
                                       "preview", "library_weak_reference", "asset_data", "override_library",
                                       "is_library_indirect", "library", "id_type", "use_extra_user", "is_linked_packed"),
                              limit=80)
    tree = d if isinstance(d, bpy.types.NodeTree) else getattr(d, "node_tree", None)
    if tree is not None:
        out["node_tree"] = "%d 个节点；看图用 blender_node_graph(%s=%r)" % (
            len(tree.nodes), {"materials": "material", "worlds": "world"}.get(kind, "node_group"), d.name)
    if kind == "collections":
        out["objects"] = [o.name for o in d.objects][:200]
        out["children"] = [c.name for c in d.children]
    return {"success": True, "result": out}


# ───────────────────────────── tools: node graphs ─────────────────────────────

_TYPE_PREFIX = {"GeometryNodeTree": ("GeometryNode", "FunctionNode", "ShaderNode", "Node"),
                "ShaderNodeTree": ("ShaderNode", "Node"), "CompositorNodeTree": ("CompositorNode", "Node"),
                "TextureNodeTree": ("TextureNode", "Node")}
_GROUP_NODE = {"GeometryNodeTree": "GeometryNodeGroup", "ShaderNodeTree": "ShaderNodeGroup",
               "CompositorNodeTree": "CompositorNodeGroup", "TextureNodeTree": "TextureNodeGroup"}
PAGE = 80


def _comp_tree(sc):
    t = getattr(sc, "compositing_node_group", None)      # 5.0+
    if t is None:
        t = getattr(sc, "node_tree", None)
    return t


def _tree_target(a):
    """(tree, owner, trail)。owner 是可整体复制试跑的数据块（材质 / 世界 / 节点组），合成器为场景。"""
    if a.get("material"):
        owner = bpy.data.materials.get(str(a["material"]))
        if owner is None:
            raise ToolError("没有材质 %r（blender_list_data kind=materials）" % a["material"])
        if owner.node_tree is None:
            owner.use_nodes = True
        tree, trail = owner.node_tree, ["材质 " + owner.name]
    elif a.get("world"):
        owner = bpy.data.worlds.get(str(a["world"]))
        if owner is None:
            raise ToolError("没有世界 %r" % a["world"])
        if owner.node_tree is None:
            owner.use_nodes = True
        tree, trail = owner.node_tree, ["世界 " + owner.name]
    elif a.get("node_group"):
        owner = tree = bpy.data.node_groups.get(str(a["node_group"]))
        if tree is None:
            raise ToolError("没有节点组 %r（blender_list_data kind=node_groups）" % a["node_group"])
        trail = ["节点组 " + tree.name]
    elif a.get("object"):
        o = _obj(a["object"])
        mods = [m for m in o.modifiers if m.type == "NODES" and (not a.get("modifier") or m.name == a["modifier"])]
        if not mods:
            raise ToolError("物体 %s 没有%s几何节点修改器" % (o.name, (" 名为 %s 的" % a["modifier"]) if a.get("modifier") else ""))
        if mods[0].node_group is None:
            raise ToolError("修改器 %s 没有指定节点组" % mods[0].name)
        owner = tree = mods[0].node_group
        trail = ["%s › %s → 节点组 %s" % (o.name, mods[0].name, tree.name)]
    elif a.get("compositor"):
        owner = bpy.context.scene
        tree = _comp_tree(owner)
        if tree is None:
            raise ToolError("场景还没有合成节点树（先用 blender_execute_python 建：4.x scene.use_nodes=True；5.x 新建 "
                            "CompositorNodeTree 赋给 scene.compositing_node_group）")
        trail = ["合成器（场景 %s）" % owner.name]
    else:
        raise ToolError("指定节点图：material / world / node_group / object（几何节点修改器，可加 modifier）/ compositor 之一")
    for seg in [s.strip() for s in str(a.get("path") or "").split("/") if s.strip()]:
        n = tree.nodes.get(seg)
        if n is None:
            raise ToolError("%s 里没有节点 %s" % (trail[-1], seg))
        sub = getattr(n, "node_tree", None)
        if sub is None:
            raise ToolError("%s 不是节点组节点，进不去" % seg)
        owner = tree = sub
        trail.append("%s → 节点组 %s" % (seg, sub.name))
    return tree, owner, trail


def _output_nodes(tree):
    t = tree.bl_idname
    if t == "ShaderNodeTree":
        outs = [n for n in tree.nodes if n.bl_idname in ("ShaderNodeOutputMaterial", "ShaderNodeOutputWorld",
                                                         "ShaderNodeOutputLight", "NodeGroupOutput")]
        act = [n for n in outs if getattr(n, "is_active_output", False)]
        return act or outs
    if t == "CompositorNodeTree":
        return [n for n in tree.nodes if n.bl_idname in ("CompositorNodeComposite", "CompositorNodeViewer",
                                                         "CompositorNodeOutputFile", "NodeGroupOutput")]
    return [n for n in tree.nodes if n.bl_idname == "NodeGroupOutput"]


def _reachable(tree):
    seen = set()
    stack = list(_output_nodes(tree))
    into = {}
    for l in tree.links:
        into.setdefault(l.to_node.name, []).append(l.from_node)
    while stack:
        n = stack.pop()
        if n.name in seen:
            continue
        seen.add(n.name)
        stack.extend(into.get(n.name, ()))
    return seen


def _graph_notes(tree):
    notes = {}
    outs = _output_nodes(tree)
    if not outs:
        notes["no_output"] = "没有输出节点，整张图不生效"
    else:
        dead = [n.name for n in outs if not any(s.is_linked for s in n.inputs if s.enabled)]
        if dead:
            notes["output_unlinked"] = dead
    live = _reachable(tree)
    orphans = [n.name for n in tree.nodes if n.name not in live and n.bl_idname not in ("NodeFrame", "NodeGroupInput", "NodeReroute")
               and not n.bl_idname.startswith("ShaderNodeOutput")]
    if orphans:
        notes["unused_nodes"] = orphans[:40]
    bad = ["%s.%s → %s.%s" % (l.from_node.name, l.from_socket.name, l.to_node.name, l.to_socket.name)
           for l in tree.links if not l.is_valid]
    if bad:
        notes["invalid_links"] = bad
    return notes


def _sock_info(s, inputs):
    d = {"name": s.name, "identifier": s.identifier, "type": s.bl_idname.replace("NodeSocket", "")}
    if not s.enabled:
        d["enabled"] = False
    if s.is_linked:
        d["links"] = (["%s.%s" % (l.from_node.name, _sock_key(l.from_node.outputs, l.from_socket)) for l in s.links] if inputs
                      else ["%s.%s" % (l.to_node.name, _sock_key(l.to_node.inputs, l.to_socket)) for l in s.links])
    elif inputs and hasattr(s, "default_value"):
        try:
            d["value"] = _js(s.default_value)
        except Exception:
            pass
    return d


def _node_detail(tree, n):
    d = {"name": n.name, "type": n.bl_idname, "label": n.label, "location": [round(n.location.x), round(n.location.y)],
         "parent": n.parent.name if n.parent else None, "mute": n.mute}
    props = []
    for p in n.bl_rna.properties:
        if p.identifier in _NODE_BASE or p.type == "COLLECTION":
            continue
        e = _prop_info(p)
        try:
            e["value"] = _js(getattr(n, p.identifier))
        except Exception:
            pass
        props.append(e)
    d["props"] = props
    d["inputs"] = [_sock_info(s, True) for s in n.inputs]
    d["outputs"] = [_sock_info(s, False) for s in n.outputs]
    if getattr(n, "node_tree", None) is not None:
        d["node_tree"] = n.node_tree.name
        d["hint"] = "path='%s' 进入这个节点组" % n.name
    return d


def t_node_graph(a):
    global _NODE_BASE
    if _NODE_BASE is None:
        _NODE_BASE = {p.identifier for p in bpy.types.Node.bl_rna.properties}
    tree, owner, trail = _tree_target(a)
    out = {"tree": tree.name, "tree_type": tree.bl_idname, "where": " / ".join(trail)}
    if a.get("node"):
        n = tree.nodes.get(str(a["node"]))
        if n is None:
            raise ToolError("%s 里没有节点 %s" % (trail[-1], a["node"]))
        out["node"] = _node_detail(tree, n)
        return {"success": True, "result": out}
    if not tree.is_embedded_data:
        out["interface"] = _interface(tree)
    g = _graph(tree)
    nodes = g["nodes"]
    q = [w for w in str(a.get("search") or "").lower().split() if w]
    if q:
        nodes = [d for d in nodes if all(w in json.dumps(d, ensure_ascii=False).lower() for w in q)]
    off = max(0, int(a.get("offset") or 0))
    lim = max(1, min(int(a.get("limit") or PAGE), 200))
    out["node_count"] = len(tree.nodes)
    out["nodes"] = nodes[off:off + lim]
    if off + lim < len(nodes):
        out["next_offset"] = off + lim
    keep = {d["name"] for d in out["nodes"]}
    out["links"] = [l for l in g["links"] if not q or l["from"].split(".")[0] in keep or l["to"].split(".")[0] in keep]
    if any(getattr(n, "node_tree", None) is not None for n in tree.nodes):
        out["group_nodes"] = ["%s（节点组 %s）" % (n.name, n.node_tree.name) for n in tree.nodes
                              if getattr(n, "node_tree", None) is not None][:40]
    out.update(_graph_notes(tree))
    if isinstance(owner, bpy.types.NodeTree) and owner.bl_idname == "GeometryNodeTree":
        users = ["%s › %s" % (o.name, m.name) for o in bpy.data.objects for m in o.modifiers
                 if m.type == "NODES" and m.node_group == owner]
        if users:
            out["used_by"] = users[:20]
    return {"success": True, "result": out}


# ---- node_edit ----

def _node_type(tree, t):
    t = str(t or "").strip()
    if not t:
        raise ToolError("add 需要 type（节点类型，如 GeometryNodeSetPosition、ShaderNodeTexNoise）")
    if t.lower() == "group":
        return _GROUP_NODE.get(tree.bl_idname, "GeometryNodeGroup")
    cands = [t] + [p + t for p in _TYPE_PREFIX.get(tree.bl_idname, ("Node",)) if not t.startswith(p)]
    for c in cands:
        cls = getattr(bpy.types, c, None)
        if cls is not None and issubclass(cls, bpy.types.Node):
            return c
    raise ToolError("没有节点类型 %s（blender_api_search 查类名，如 'SetPosition'）" % t)


def _find_node(tree, ref, ids):
    ref = str(ref or "")
    name = ids.get(ref, ref)
    n = tree.nodes.get(name)
    if n is None:
        raise ToolError("没有节点 %s" % ref)
    return n


def _pick_socket(node, key, outputs, peer=None):
    socks = list(node.outputs if outputs else node.inputs)
    side = "输出" if outputs else "输入"
    if key is None or key == "":
        en = [s for s in socks if s.enabled and s.bl_idname != "NodeSocketVirtual"]
        if not outputs:
            free = [s for s in en if not s.is_linked]
            if peer is not None:
                same = [s for s in free if s.type == peer.type]
                if same:
                    return same[0]
            en = free or en
        if not en:
            raise ToolError("节点 %s 没有可用的%s口" % (node.name, side))
        return en[0]
    if isinstance(key, int):
        if 0 <= key < len(socks):
            return socks[key]
        raise ToolError("节点 %s 没有第 %d 个%s口" % (node.name, key, side))
    key = str(key)
    for s in socks:
        if s.identifier == key:
            return s
    named = [s for s in socks if s.name == key] or [s for s in socks if s.name.lower() == key.lower()]
    on = [s for s in named if s.enabled]
    if on:
        if peer is not None and len(on) > 1:
            same = [s for s in on if s.type == peer.type]
            if same:
                return same[0]
        return on[0]
    if named:
        raise ToolError("节点 %s 的%s口 %s 当前不可用（要先改节点设置，如 data_type / mode）" % (node.name, side, key))
    avail = ["%s%s" % (s.name, "" if s.name == s.identifier else "[%s]" % s.identifier) for s in socks if s.enabled]
    raise ToolError("节点 %s 没有%s口 %s；可用：%s" % (node.name, side, key, ", ".join(avail)))


def _split_ref(v):
    """'Node.Socket' → (node, socket)；节点名里可能有点，按最后一个点分。"""
    v = str(v)
    if "." in v:
        i = v.rfind(".")
        return v[:i], v[i + 1:]
    return v, None


def _set_input(node, key, value):
    s = _pick_socket(node, key, False)
    if not hasattr(s, "default_value"):
        raise ToolError("%s.%s 没有可设的值（只能连线）" % (node.name, s.name))
    prop = s.bl_rna.properties.get("default_value")
    s.default_value = _coerce(prop, value)


def _set_node(tree, n, op, warns):
    if op.get("name"):
        n.name = str(op["name"])
    if "label" in op:
        n.label = str(op.get("label") or "")
    if op.get("location"):
        n.location = (float(op["location"][0]), float(op["location"][1]))
    if "mute" in op:
        n.mute = bool(op["mute"])
    if op.get("parent") is not None:
        n.parent = tree.nodes.get(str(op["parent"])) if op["parent"] else None
    props = dict(op.get("props") or {})
    nt = props.pop("node_tree", None)          # 先换节点组，插口才会出现
    if nt is not None:
        g = bpy.data.node_groups.get(str(nt))
        if g is None:
            raise ToolError("没有节点组 %s" % nt)
        n.node_tree = g
    for k, v in props.items():
        if "." in k or "[" in k:
            _set_path(n, k, v)
            continue
        prop = n.bl_rna.properties.get(k)
        if prop is None:
            raise ToolError("节点 %s（%s）没有属性 %s（blender_node_graph node=… 看可设属性）" % (n.name, n.bl_idname, k))
        setattr(n, k, _coerce(prop, v))
    for k, v in (op.get("inputs") or {}).items():
        _set_input(n, int(k) if isinstance(k, str) and k.isdigit() else k, v)


def _apply_ops(tree, ops):
    ids, created, warns = {}, [], []
    right = max([n.location.x + n.width for n in tree.nodes] or [0.0])
    for i, op in enumerate(ops):
        kind = str(op.get("op") or "")
        try:
            if kind == "add":
                n = tree.nodes.new(_node_type(tree, op.get("type")))
                if not op.get("location"):
                    right += 220
                    n.location = (right, 0)
                _set_node(tree, n, op, warns)
                if op.get("id"):
                    ids[str(op["id"])] = n.name
                created.append(n.name)
            elif kind == "set":
                _set_node(tree, _find_node(tree, op.get("node"), ids), op, warns)
            elif kind == "connect":
                fn, fs = _split_ref(op.get("from"))
                tn, ts = _split_ref(op.get("to"))
                fn, tn = _find_node(tree, fn, ids), _find_node(tree, tn, ids)
                fsock = _pick_socket(fn, op.get("from_output", fs), True)
                tsock = _pick_socket(tn, op.get("to_input", ts), False, peer=fsock)
                l = tree.links.new(fsock, tsock)
                if not l.is_valid:
                    warns.append("第 %d 步：%s.%s → %s.%s 类型不兼容（连线标红）" % (i, fn.name, fsock.name, tn.name, tsock.name))
            elif kind == "disconnect":
                tn, ts = _split_ref(op.get("to") or op.get("node"))
                n = _find_node(tree, tn, ids)
                key = op.get("to_input", ts)
                socks = [_pick_socket(n, key, False)] if key not in (None, "") else list(n.inputs)
                removed = 0
                for s in socks:
                    for l in list(s.links):
                        if op.get("from") and l.from_node.name != ids.get(_split_ref(op["from"])[0], _split_ref(op["from"])[0]):
                            continue
                        tree.links.remove(l)
                        removed += 1
                if not removed:
                    warns.append("第 %d 步：%s 上没有要断开的连线" % (i, n.name))
            elif kind == "delete":
                names = op.get("nodes") or [op.get("node")]
                for ref in names:
                    tree.nodes.remove(_find_node(tree, ref, ids))
            elif kind == "frame":
                fr = tree.nodes.new("NodeFrame")
                fr.label = str(op.get("label") or op.get("text") or "")
                if op.get("id"):
                    ids[str(op["id"])] = fr.name
                for ref in op.get("nodes") or []:
                    _find_node(tree, ref, ids).parent = fr
                created.append(fr.name)
            elif kind == "interface":
                _interface_op(tree, op)
            elif kind == "layout":
                _layout(tree)
            else:
                raise ToolError("未知操作 %r（add / set / connect / disconnect / delete / frame / interface / layout）" % kind)
        except ToolError as e:
            raise ToolError("第 %d 步（%s）失败：%s" % (i, kind or "?", e))
        except Exception as e:
            raise ToolError("第 %d 步（%s）失败：%s: %s" % (i, kind or "?", type(e).__name__, e))
    return ids, created, warns


_SOCKET_TYPES = {"FLOAT": "NodeSocketFloat", "INT": "NodeSocketInt", "BOOLEAN": "NodeSocketBool", "VECTOR": "NodeSocketVector",
                 "COLOR": "NodeSocketColor", "RGBA": "NodeSocketColor", "STRING": "NodeSocketString", "GEOMETRY": "NodeSocketGeometry",
                 "OBJECT": "NodeSocketObject", "COLLECTION": "NodeSocketCollection", "MATERIAL": "NodeSocketMaterial",
                 "IMAGE": "NodeSocketImage", "ROTATION": "NodeSocketRotation", "MATRIX": "NodeSocketMatrix",
                 "SHADER": "NodeSocketShader", "MENU": "NodeSocketMenu", "TEXTURE": "NodeSocketTexture"}


def _interface_op(tree, op):
    if not hasattr(tree, "interface") or not isinstance(tree, bpy.types.NodeTree) or tree.is_embedded_data:
        raise ToolError("只有节点组有接口（材质 / 世界的节点树没有）")
    action = str(op.get("action") or "add")
    in_out = str(op.get("in_out") or "INPUT").upper()
    name = str(op.get("name") or "")
    items = [it for it in tree.interface.items_tree if getattr(it, "item_type", "") == "SOCKET"]
    item = next((it for it in items if it.name == name and it.in_out == in_out), None)
    if action == "remove":
        if item is None:
            raise ToolError("接口里没有 %s %s" % (in_out, name))
        tree.interface.remove(item)
        return
    if action == "add":
        st = str(op.get("socket_type") or "FLOAT")
        st = _SOCKET_TYPES.get(st.upper(), st)
        item = tree.interface.new_socket(name, in_out=in_out, socket_type=st)
    elif item is None:
        raise ToolError("接口里没有 %s %s" % (in_out, name))
    for k, attr in (("default", "default_value"), ("min", "min_value"), ("max", "max_value"), ("description", "description"),
                    ("subtype", "subtype")):
        if k in op and hasattr(item, attr):
            prop = item.bl_rna.properties.get(attr)
            setattr(item, attr, _coerce(prop, op[k]))
    if op.get("rename"):
        item.name = str(op["rename"])
    if action == "add" and in_out == "INPUT" and "default" in op:
        # 已经挂着这个节点组的修改器按新建时的值（0）补了输入，改成新默认值
        for o in bpy.data.objects:
            for m in o.modifiers:
                if m.type == "NODES" and m.node_group == tree and item.identifier in m.keys():
                    try:
                        m[item.identifier] = item.default_value
                    except Exception:
                        pass


def _layout(tree):
    """按到输出的最长距离分列，从右往左排；列内按原来的纵向顺序。"""
    nodes = [n for n in tree.nodes if n.bl_idname != "NodeFrame"]
    outs = {l.from_node.name: [] for l in tree.links}
    for l in tree.links:
        outs[l.from_node.name].append(l.to_node.name)
    depth = {}

    def d(name, seen=()):
        if name in depth:
            return depth[name]
        if name in seen:
            return 0
        v = 1 + max([d(t, seen + (name,)) for t in outs.get(name, [])] or [-1])
        depth[name] = v
        return v

    cols = {}
    for n in nodes:
        cols.setdefault(d(n.name), []).append(n)
    for c, ns in cols.items():
        ns.sort(key=lambda n: -n.location.y)
        y = 0.0
        for n in ns:
            n.location = (-c * 260.0, y)
            y -= max(n.dimensions.y, 120.0) + 40.0


def _copy_owner(owner):
    if isinstance(owner, bpy.types.Material):
        coll = "materials"
    elif isinstance(owner, bpy.types.World):
        coll = "worlds"
    elif isinstance(owner, bpy.types.NodeTree) and not owner.is_embedded_data:
        coll = "node_groups"
    else:
        return None, None, None              # 4.x 合成器的节点树嵌在场景里，直接改
    cp = owner.copy()
    return cp, coll, (cp if coll == "node_groups" else cp.node_tree)


def t_node_edit(a):
    global _NODE_BASE
    if _NODE_BASE is None:
        _NODE_BASE = {p.identifier for p in bpy.types.Node.bl_rna.properties}
    ops = a.get("ops") or []
    if not isinstance(ops, list) or not ops:
        raise ToolError("ops 为空")
    tree, owner, trail = _tree_target(a)
    if getattr(owner, "library", None) is not None:
        raise ToolError("%s 是链接进来的数据块，不能改" % trail[-1])
    cp, coll, cp_tree = _copy_owner(owner)
    if cp is not None:                       # 先在副本上试跑：任何一步失败，原图不动
        try:
            _apply_ops(cp_tree, ops)
        finally:
            getattr(bpy.data, coll).remove(cp)
    ids, created, warns = _apply_ops(tree, ops)
    out = {"where": " / ".join(trail), "node_count": len(tree.nodes)}
    if ids:
        out["ids"] = ids
    if created:
        out["created"] = created
    if warns:
        out["warnings"] = warns
    out.update(_graph_notes(tree))
    if tree.bl_idname == "GeometryNodeTree":
        errs = _gn_errors(tree)
        if errs:
            out["node_errors"] = errs
    return {"success": True, "result": out}


def _gn_errors(tree):
    """改完几何节点后：用到这个节点组的修改器现在报的错误 / 警告（求值一次再读）。"""
    try:
        bpy.context.view_layer.update()
    except Exception:
        pass
    out = []
    for o in bpy.data.objects:
        for m in o.modifiers:
            if m.type == "NODES" and m.node_group == tree:
                for w in getattr(m, "node_warnings", ()):
                    out.append({"object": o.name, "modifier": m.name, "type": w.type, "message": w.message})
    return out[:30]


# ───────────────────────────── tools: animation ─────────────────────────────

_INTERP = ("CONSTANT", "LINEAR", "BEZIER", "SINE", "QUAD", "CUBIC", "QUART", "QUINT", "EXPO", "CIRC", "BACK", "BOUNCE",
           "ELASTIC")
_EASING = ("AUTO", "EASE_IN", "EASE_OUT", "EASE_IN_OUT")


def _anim_owner(a, o=None):
    """关键帧挂在哪个数据块上：物体本身、它的数据（灯光能量、相机焦距…）、形态键、材质节点树、世界、场景。"""
    on = str(a.get("on") or "object").lower()
    if on == "scene":
        return bpy.context.scene, "场景"
    if on == "world":
        w = bpy.context.scene.world
        if w is None or w.node_tree is None:
            raise ToolError("场景没有带节点的世界")
        return w.node_tree, "世界节点"
    if on == "material":
        m = _id_by_name("Material", a.get("material"))
        if m.node_tree is None:
            raise ToolError("材质 %s 没有节点" % m.name)
        return m.node_tree, "材质 %s 的节点" % m.name
    o = o or _obj(a.get("object"))
    if on == "object":
        return o, "物体 %s" % o.name
    if on == "data":
        if o.data is None:
            raise ToolError("%s 没有数据块" % o.name)
        return o.data, "%s 的数据 %s" % (o.name, o.data.name)
    if on == "shape_keys":
        sk = getattr(o.data, "shape_keys", None)
        if sk is None:
            raise ToolError("%s 没有形态键" % o.name)
        return sk, "%s 的形态键" % o.name
    raise ToolError("on 只能是 object / data / shape_keys / material / world / scene")


def _fcurves(owner):
    """当前动作里属于这个数据块的曲线。4.4+ 分层动作按槽位取通道包；更早的版本直接 action.fcurves。"""
    ad = owner.animation_data
    act = ad.action if ad else None
    if act is None:
        return []
    slot = getattr(ad, "action_slot", None)
    if slot is not None and hasattr(act, "layers"):
        try:
            from bpy_extras import anim_utils
            cb = anim_utils.action_get_channelbag_for_slot(act, slot)
            return list(cb.fcurves) if cb else []
        except (ImportError, AttributeError):
            pass
    return list(getattr(act, "fcurves", []) or [])


def _fc_find(owner, path, index):
    for fc in _fcurves(owner):
        if fc.data_path == path and fc.array_index == index:
            return fc
    return None


def _is_angle(owner, path):
    i = path.rfind(".")
    try:
        parent = owner.path_resolve(path[:i]) if i > 0 else owner
        prop = parent.bl_rna.properties.get(path[i + 1:])
    except Exception:
        return False
    return prop is not None and getattr(prop, "subtype", "") in ("EULER", "ANGLE")


def _prop_len(owner, path):
    try:
        v = owner.path_resolve(path)
    except Exception:
        raise ToolError("%s 上没有属性路径 %r（用 blender_api_describe 查，键用双引号）" % (type(owner).__name__, path))
    try:
        return len(v)
    except TypeError:
        return 0


def _norm_path(path, owner=None):
    """双引号键；给了 owner 时换成 Blender 存曲线用的写法（如 inputs["Roughness"] → inputs[2]）。"""
    path = _SQ_KEY.sub(lambda m: '["%s"]' % m.group(1), str(path or "").strip())
    if owner is None:
        return path
    i = path.rfind(".")
    if i <= 0:
        return path
    try:
        parent = owner.path_resolve(path[:i])
        canon = parent.path_from_id(path[i + 1:])
    except Exception:
        return path
    return canon if getattr(parent, "id_data", None) == owner and canon else path


def _curve_info(fc, angle, limit):
    kps = fc.keyframe_points
    n = len(kps)
    conv = math.degrees if angle else (lambda x: x)
    d = {"path": fc.data_path, "index": fc.array_index, "keys": n}
    if fc.group:
        d["group"] = fc.group.name
    if n:
        d["range"] = [round(kps[0].co.x, 3), round(kps[-1].co.x, 3)]
        interp = sorted({k.interpolation for k in kps})
        d["interpolation"] = interp[0] if len(interp) == 1 else interp
        if limit:
            d["values"] = [[round(k.co.x, 3), round(conv(k.co.y), 5)] for k in list(kps)[:limit]]
            if n > limit:
                d["values_truncated"] = n - limit
    if fc.modifiers:
        d["modifiers"] = [m.type for m in fc.modifiers]
    if fc.extrapolation != "CONSTANT":
        d["extrapolation"] = fc.extrapolation
    if fc.mute:
        d["mute"] = True
    return d


def _anim_report(owner, label, path_filter, limit, max_curves=150):
    ad = owner.animation_data
    d = {"owner": label}
    if ad is None:
        d["animated"] = False
        return d
    act = ad.action
    if act is not None:
        d["action"] = act.name
        slot = getattr(ad, "action_slot", None)
        if slot is not None:
            d["slot"] = slot.identifier
        d["frame_range"] = _js(act.frame_range)
    curves = [fc for fc in _fcurves(owner) if not path_filter or path_filter in fc.data_path]
    d["curve_count"] = len(curves)
    d["curves"] = [_curve_info(fc, _is_angle(owner, fc.data_path), limit) for fc in curves[:max_curves]]
    if len(curves) > max_curves:
        d["curves_truncated"] = len(curves) - max_curves
    if ad.nla_tracks:
        d["nla"] = [{"track": t.name, "mute": t.mute,
                     "strips": [{"name": st.name, "action": st.action.name if st.action else None,
                                 "frames": [st.frame_start, st.frame_end]} for st in t.strips]} for t in ad.nla_tracks]
    if ad.drivers:
        d["drivers"] = [{"path": dr.data_path, "index": dr.array_index, "expression": dr.driver.expression}
                        for dr in list(ad.drivers)[:40]]
    return d


def t_get_animation(a):
    sc = bpy.context.scene
    out = {"scene": {"frame_start": sc.frame_start, "frame_end": sc.frame_end, "frame_current": sc.frame_current,
                     "fps": round(sc.render.fps / sc.render.fps_base, 3)}}
    limit = max(0, min(int(a.get("keys") if a.get("keys") is not None else 20), 1000))
    flt = _norm_path(a.get("path")) if a.get("path") else ""
    if a.get("on") and str(a["on"]).lower() != "object":
        owner, label = _anim_owner(a)
        out["animation"] = [_anim_report(owner, label, flt, limit)]
        return {"success": True, "result": out}
    if not a.get("object"):
        out["animated_objects"] = [o.name for o in bpy.context.scene.objects
                                   if (o.animation_data and (o.animation_data.action or o.animation_data.nla_tracks))
                                   or (getattr(o.data, "animation_data", None) and o.data.animation_data.action)][:200]
        return {"success": True, "result": out}
    o = _obj(a.get("object"))
    reps = [_anim_report(o, "物体 %s" % o.name, flt, limit)]
    if o.data is not None and getattr(o.data, "animation_data", None):
        reps.append(_anim_report(o.data, "%s 的数据" % o.name, flt, limit))
    sk = getattr(o.data, "shape_keys", None)
    if sk is not None and sk.animation_data:
        reps.append(_anim_report(sk, "%s 的形态键" % o.name, flt, limit))
    out["animation"] = reps
    return {"success": True, "result": out}


def _set_value(owner, path, index, value):
    if index < 0:
        _set_path(owner, path, value)
        return
    i = path.rfind(".")
    parent = owner.path_resolve(path[:i]) if i > 0 else owner
    getattr(parent, path[i + 1:])[index] = value


def _key_curve(owner, path, index, frame, value):
    """拿到（必要时新建）这条曲线：第一次用 keyframe_insert 建，自动处理动作、槽位、图层和分组。"""
    fc = _fc_find(owner, path, index)
    if fc is not None:
        return fc
    _set_value(owner, path, index, value)
    i = path.rfind(".")
    parent = owner.path_resolve(path[:i]) if i > 0 else owner
    kw = {}
    if path.startswith('pose.bones["'):
        kw["group"] = path[len('pose.bones["'):].split('"]', 1)[0]
    ok = parent.keyframe_insert(path[i + 1:], index=index, frame=frame, **kw)
    fc = _fc_find(owner, path, index)
    if not ok or fc is None:
        raise ToolError("%s 不能打关键帧（属性不可动画？）" % path)
    return fc


def t_animate(a):
    sc = bpy.context.scene
    done = []
    scene = a.get("scene") or {}
    for k in ("frame_start", "frame_end", "frame_current"):
        if scene.get(k) is not None:
            setattr(sc, k, int(scene[k]))
    if scene.get("fps"):
        fps = float(scene["fps"])
        sc.render.fps, sc.render.fps_base = (round(fps), 1.0) if abs(fps - round(fps)) < 1e-6 else (math.ceil(fps), math.ceil(fps) / fps)
    if scene:
        done.append("场景：%d–%d 帧，%.3g fps" % (sc.frame_start, sc.frame_end, sc.render.fps / sc.render.fps_base))
    if not (a.get("set") or a.get("delete") or a.get("cycle") or a.get("action")):
        if not scene:
            raise ToolError("没有要做的事：给 set / delete / cycle / action / scene")
        return {"success": True, "result": {"done": done}}
    owner, label = _anim_owner(a)
    touched = {}
    for spec in a.get("set") or []:
        path = _norm_path(spec.get("path"), owner)
        n = _prop_len(owner, path)
        angle = _is_angle(owner, path) and spec.get("degrees", True)
        idx0 = int(spec["index"]) if spec.get("index") is not None else (-1 if n else 0)
        keys = spec.get("keys") or []
        if not keys:
            raise ToolError("%s 的 keys 为空（格式 [[帧, 值], …]，向量属性的值给列表）" % path)
        for fr, val in keys:
            vals = list(val) if isinstance(val, (list, tuple)) else [val]
            if idx0 >= 0:
                pairs = [(idx0, vals[0])]
            elif n:
                if len(vals) != n:
                    raise ToolError("%s 有 %d 个分量，第 %s 帧给了 %d 个值" % (path, n, fr, len(vals)))
                pairs = list(enumerate(vals))
            else:
                pairs = [(0, vals[0])]
            for idx, v in pairs:
                if v is None:
                    continue
                v = math.radians(float(v)) if angle else (float(v) if not isinstance(v, bool) else float(v))
                fc = _key_curve(owner, path, idx if n else 0, float(fr), v) if n else _key_curve_scalar(owner, path, float(fr), v)
                kp = fc.keyframe_points.insert(float(fr), v)
                if spec.get("interpolation"):
                    kp.interpolation = str(spec["interpolation"]).upper()
                if spec.get("easing"):
                    kp.easing = str(spec["easing"]).upper()
                touched[(fc.data_path, fc.array_index)] = fc
    for spec in a.get("delete") or []:
        path = _norm_path(spec.get("path"), owner)
        idxs = [int(spec["index"])] if spec.get("index") is not None else None
        fr = spec.get("frames")
        for fc in [f for f in _fcurves(owner) if f.data_path == path and (idxs is None or f.array_index in idxs)]:
            if fr:
                lo, hi = float(fr[0]), float(fr[-1])
                for kp in reversed(list(fc.keyframe_points)):
                    if lo - 1e-4 <= kp.co.x <= hi + 1e-4:
                        fc.keyframe_points.remove(kp)
                fc.update()
                touched[(fc.data_path, fc.array_index)] = fc
            else:
                idx = fc.array_index
                touched.pop((path, idx), None)
                _remove_curve(owner, fc)
                done.append("删除曲线 %s[%d]" % (path, idx))
    for spec in a.get("cycle") or []:
        path = _norm_path(spec.get("path"), owner) if spec.get("path") else ""
        on = spec.get("on", True)
        for fc in _fcurves(owner):
            if path and fc.data_path != path:
                continue
            cyc = [m for m in fc.modifiers if m.type == "CYCLES"]
            if on and not cyc:
                fc.modifiers.new("CYCLES")
            elif not on:
                for m in cyc:
                    fc.modifiers.remove(m)
            touched[(fc.data_path, fc.array_index)] = fc
    if a.get("action"):
        ad = owner.animation_data
        if ad is None or ad.action is None:
            raise ToolError("%s 还没有动作，先 set 关键帧" % label)
        ad.action.name = str(a["action"])
    for fc in touched.values():
        try:
            fc.update()
        except ReferenceError:
            pass
    sc.frame_set(sc.frame_current)
    curves = []
    for (path, idx), fc in touched.items():
        try:
            curves.append(_curve_info(fc, _is_angle(owner, path), 0))
        except ReferenceError:
            continue
    out = {"owner": label, "curves": curves}
    if owner.animation_data and owner.animation_data.action:
        out["action"] = owner.animation_data.action.name
        out["frame_range"] = _js(owner.animation_data.action.frame_range)
    if done:
        out["done"] = done
    return {"success": True, "result": out}


def _key_curve_scalar(owner, path, frame, value):
    fc = _fc_find(owner, path, 0)
    if fc is not None:
        return fc
    _set_path(owner, path, value)
    if not owner.keyframe_insert(path, frame=frame):
        raise ToolError("%s 不能打关键帧（属性不可动画？）" % path)
    fc = _fc_find(owner, path, 0)
    if fc is None:
        raise ToolError("%s 打了关键帧但找不到曲线" % path)
    return fc


def _remove_curve(owner, fc):
    ad = owner.animation_data
    act = ad.action
    slot = getattr(ad, "action_slot", None)
    if slot is not None and hasattr(act, "layers"):
        from bpy_extras import anim_utils
        cb = anim_utils.action_get_channelbag_for_slot(act, slot)
        cb.fcurves.remove(fc)
    else:
        act.fcurves.remove(fc)


# ───────────────────────────── tools: bake ─────────────────────────────

# 通道 → (Cycles 烘焙类型, 色彩空间, 借道自发光读的 Principled 输入)
_BAKE = {
    "BASE_COLOR": ("EMIT", "sRGB", "Base Color"),
    "METALLIC": ("EMIT", "Non-Color", "Metallic"),
    "ROUGHNESS": ("ROUGHNESS", "Non-Color", None),
    "NORMAL": ("NORMAL", "Non-Color", None),
    "EMISSION": ("EMIT", "sRGB", None),
    "ALPHA": ("EMIT", "Non-Color", "Alpha"),
    "AO": ("AO", "Non-Color", None),
    "COMBINED": ("COMBINED", "sRGB", None),
    "DIFFUSE": ("DIFFUSE", "sRGB", None),
}
_BAKE_SAMPLES = {"AO": 64, "COMBINED": 128, "DIFFUSE": 64}


def _active_output(tree):
    outs = [n for n in tree.nodes if n.bl_idname == "ShaderNodeOutputMaterial"]
    for n in outs:
        if n.is_active_output and n.target in ("ALL", "CYCLES"):
            return n
    return outs[0] if outs else None


def _principled_of(tree, out):
    """沿材质输出的 Surface 往上找第一个 Principled BSDF（经过 Mix Shader 时取第一个）。"""
    if out is None or not out.inputs["Surface"].is_linked:
        return None
    stack, seen = [out.inputs["Surface"].links[0].from_node], set()
    while stack:
        n = stack.pop(0)
        if n.name in seen:
            continue
        seen.add(n.name)
        if n.bl_idname == "ShaderNodeBsdfPrincipled":
            return n
        for s in n.inputs:
            stack.extend(l.from_node for l in s.links)
    return next((n for n in tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"), None)


class _EmitRoute:
    """临时把 Principled 的某个输入接到自发光再接到材质输出，烘 EMIT 就得到这个通道；结束后恢复原连线。"""

    def __init__(self, mats, channel):
        self.mats, self.channel, self.saved, self.missing = mats, channel, [], []

    def __enter__(self):
        for m in self.mats:
            t = m.node_tree
            out = _active_output(t)
            p = _principled_of(t, out)
            if out is None or p is None or self.channel not in p.inputs:
                self.missing.append(m.name)
                continue
            src = p.inputs[self.channel]
            em = t.nodes.new("ShaderNodeEmission")
            em.inputs["Strength"].default_value = 1.0
            if src.is_linked:
                t.links.new(src.links[0].from_socket, em.inputs["Color"])
            else:
                v = src.default_value
                em.inputs["Color"].default_value = (list(v)[:3] + [1.0]) if hasattr(v, "__len__") else (v, v, v, 1.0)
            prev = out.inputs["Surface"].links[0].from_socket if out.inputs["Surface"].is_linked else None
            t.links.new(em.outputs["Emission"], out.inputs["Surface"])
            self.saved.append((t, out, em, prev))
        return self

    def __exit__(self, *exc):
        for t, out, em, prev in self.saved:
            t.nodes.remove(em)
            if prev is not None:
                t.links.new(prev, out.inputs["Surface"])


def _bake_mats(o):
    mats = [s.material for s in o.material_slots if s.material is not None]
    if not mats:
        m = bpy.data.materials.new(o.name + "_bake")
        m.use_nodes = True
        o.data.materials.append(m)
        mats = [m]
    for m in mats:
        if m.node_tree is None:
            m.use_nodes = True
    return mats


def t_bake(a):
    o = _obj(a.get("object"))
    if o.type != "MESH":
        raise ToolError("%s 不是网格" % o.name)
    if not o.data.uv_layers:
        raise ToolError("%s 没有 UV：先展 UV（run_skill('blender-uv-bake')）" % o.name)
    chans = [str(c).upper() for c in (a.get("channels") or ["BASE_COLOR", "ROUGHNESS", "NORMAL"])]
    bad = [c for c in chans if c not in _BAKE]
    if bad:
        raise ToolError("不支持的通道 %s；可选 %s" % (bad, ", ".join(_BAKE)))
    sources = [_obj(n) for n in a.get("from_objects") or []]
    res = int(a.get("resolution") or 1024)
    ext = str(a.get("format") or "png").lower().lstrip(".")
    if ext not in ("png", "exr", "tif", "jpg"):
        raise ToolError("format 只支持 png / exr / tif / jpg")
    fmt = {"png": "PNG", "exr": "OPEN_EXR", "tif": "TIFF", "jpg": "JPEG"}[ext]
    folder = a.get("output_dir")
    if not folder:
        base = bpy.data.filepath
        folder = os.path.join(os.path.dirname(base), "textures") if base else os.path.join(tempfile.gettempdir(), "houdini_agent_bake")
    folder = os.path.abspath(folder)
    os.makedirs(folder, exist_ok=True)
    uv = a.get("uv_map")
    if uv and uv not in o.data.uv_layers:
        raise ToolError("%s 没有 UV %s（有：%s）" % (o.name, uv, ", ".join(l.name for l in o.data.uv_layers)))

    sc = bpy.context.scene
    vl = bpy.context.view_layer
    _object_mode()
    saved = {"engine": sc.render.engine, "samples": sc.cycles.samples, "sel": [x for x in vl.objects if x.select_get()],
             "active": vl.objects.active, "uv": o.data.uv_layers.active.name if o.data.uv_layers.active else None,
             "use_denoise": getattr(sc.cycles, "use_denoising", None)}
    target_mats = _bake_mats(o)
    src_mats = []
    for s in (sources or [o]):
        if s.type != "MESH":
            raise ToolError("%s 不是网格" % s.name)
        src_mats += [m for m in _bake_mats(s) if m not in src_mats]
    results, notes = {}, []
    t0 = time.time()
    tmp_nodes = []
    try:
        sc.render.engine = "CYCLES"
        if saved["use_denoise"] is not None:
            sc.cycles.use_denoising = False
        if uv:
            o.data.uv_layers.active = o.data.uv_layers[uv]
        for x in saved["sel"]:
            x.select_set(False)
        for s in sources:
            s.select_set(True)
        o.select_set(True)
        vl.objects.active = o
        bk = sc.render.bake
        bk.use_selected_to_active = bool(sources)
        if sources:
            diag = (Vector(_world_bbox(o)[1]) - Vector(_world_bbox(o)[0])).length
            bk.cage_extrusion = float(a["cage_extrusion"]) if a.get("cage_extrusion") is not None else round(0.03 * diag, 4)
            bk.max_ray_distance = float(a.get("max_ray_distance", 0.0))
        bk.margin = int(a.get("margin", 16))
        bk.target = "IMAGE_TEXTURES"
        for ch in chans:
            btype, cs, route = _BAKE[ch]
            img_name = "%s_%s" % (o.name, ch.lower())
            img = bpy.data.images.get(img_name)
            if img is not None and (img.size[0] != res or img.size[1] != res):
                bpy.data.images.remove(img)
                img = None
            if img is None:
                img = bpy.data.images.new(img_name, res, res, alpha=(ch == "ALPHA"), float_buffer=(ext == "exr"))
            img.colorspace_settings.name = cs
            for m in target_mats:
                n = m.node_tree.nodes.new("ShaderNodeTexImage")
                n.image = img
                n.location = (-600, -600)
                m.node_tree.nodes.active = n
                tmp_nodes.append((m.node_tree, n))
            sc.cycles.samples = int(a.get("samples") or _BAKE_SAMPLES.get(ch, 1))
            kw = {"type": btype, "use_selected_to_active": bool(sources), "margin": int(a.get("margin", 16))}
            if uv:
                kw["uv_layer"] = uv
            if btype == "DIFFUSE":
                kw["pass_filter"] = {"COLOR"} if ch == "DIFFUSE" and not a.get("lit") else {"DIRECT", "INDIRECT", "COLOR"}
            if btype == "NORMAL":
                kw["normal_space"] = str(a.get("normal_space") or "TANGENT")
            if route:
                with _EmitRoute(src_mats, route) as r:
                    if r.missing:
                        notes.append("%s：这些材质没找到 Principled BSDF，按黑色处理：%s" % (ch, ", ".join(r.missing)))
                    bpy.ops.object.bake(**kw)
            else:
                bpy.ops.object.bake(**kw)
            path = os.path.join(folder, "%s.%s" % (img_name, ext))
            img.filepath_raw = path
            img.file_format = fmt
            img.save()
            results[ch] = path
            for t, n in tmp_nodes:
                t.nodes.remove(n)
            tmp_nodes = []
    finally:
        for t, n in tmp_nodes:
            try:
                t.nodes.remove(n)
            except Exception:
                pass
        sc.render.engine = saved["engine"]
        sc.cycles.samples = saved["samples"]
        if saved["use_denoise"] is not None:
            sc.cycles.use_denoising = saved["use_denoise"]
        if saved["uv"] and saved["uv"] in o.data.uv_layers:
            o.data.uv_layers.active = o.data.uv_layers[saved["uv"]]
        for x in vl.objects:
            x.select_set(x in saved["sel"])
        vl.objects.active = saved["active"]
    out = {"object": o.name, "textures": results, "resolution": res, "seconds": round(time.time() - t0, 1)}
    if notes:
        out["notes"] = notes
    if a.get("make_material", True):
        m = _baked_material(o, results)
        out["material"] = m.name
        if a.get("assign"):
            o.data.materials.clear()
            o.data.materials.append(m)
            out["assigned"] = True
    return {"success": True, "result": out}


def _baked_material(o, tex):
    name = o.name + "_baked"
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    out = t.nodes.new("ShaderNodeOutputMaterial")
    out.location = (400, 0)
    p = t.nodes.new("ShaderNodeBsdfPrincipled")
    t.links.new(p.outputs[0], out.inputs["Surface"])
    y = 300

    def img(ch):
        nonlocal y
        n = t.nodes.new("ShaderNodeTexImage")
        n.image = bpy.data.images.load(tex[ch], check_existing=True)
        n.image.colorspace_settings.name = _BAKE[ch][1]
        n.label = ch.lower()
        n.location = (-500, y)
        y -= 300
        return n

    color = "BASE_COLOR" if "BASE_COLOR" in tex else ("DIFFUSE" if "DIFFUSE" in tex else ("COMBINED" if "COMBINED" in tex else None))
    if color:
        t.links.new(img(color).outputs["Color"], p.inputs["Base Color"])
    for ch, sock in (("METALLIC", "Metallic"), ("ROUGHNESS", "Roughness"), ("ALPHA", "Alpha")):
        if ch in tex:
            t.links.new(img(ch).outputs["Color"], p.inputs[sock])
    if "NORMAL" in tex:
        nm = t.nodes.new("ShaderNodeNormalMap")
        nm.location = (-200, -400)
        t.links.new(img("NORMAL").outputs["Color"], nm.inputs["Color"])
        t.links.new(nm.outputs["Normal"], p.inputs["Normal"])
    if "EMISSION" in tex:
        es = "Emission Color" if "Emission Color" in p.inputs else "Emission"
        t.links.new(img("EMISSION").outputs["Color"], p.inputs[es])
        p.inputs["Emission Strength"].default_value = 1.0
    return m


# ───────────────────────────── tools: files ─────────────────────────────

_IMPORT = {".glb": ("import_scene", "gltf"), ".gltf": ("import_scene", "gltf"), ".fbx": ("import_scene", "fbx"),
           ".obj": ("wm", "obj_import"), ".usd": ("wm", "usd_import"), ".usda": ("wm", "usd_import"),
           ".usdc": ("wm", "usd_import"), ".usdz": ("wm", "usd_import"), ".abc": ("wm", "alembic_import"),
           ".stl": ("wm", "stl_import"), ".ply": ("wm", "ply_import")}
_EXPORT = {".glb": ("export_scene", "gltf", "use_selection"), ".gltf": ("export_scene", "gltf", "use_selection"),
           ".fbx": ("export_scene", "fbx", "use_selection"), ".obj": ("wm", "obj_export", "export_selected_objects"),
           ".usd": ("wm", "usd_export", "selected_objects_only"), ".usdc": ("wm", "usd_export", "selected_objects_only"),
           ".usda": ("wm", "usd_export", "selected_objects_only"), ".usdz": ("wm", "usd_export", "selected_objects_only"),
           ".abc": ("wm", "alembic_export", "selected"), ".stl": ("wm", "stl_export", "export_selected_objects"),
           ".ply": ("wm", "ply_export", "export_selected_objects")}


def _op(mod, name):
    return getattr(getattr(bpy.ops, mod), name)


def t_import_files(a):
    _object_mode()
    files = a.get("files") or []
    opts = dict(a.get("options") or {})
    before = set(bpy.data.objects)
    done, errors = [], []
    for f in files:
        ext = os.path.splitext(f)[1].lower()
        spec = _IMPORT.get(ext)
        if spec is None:
            errors.append({"file": f, "error": "不支持的格式 %s" % ext})
            continue
        try:
            res = _op(*spec)(filepath=f, **opts)
            if "FINISHED" not in res:
                errors.append({"file": f, "error": "导入器返回 %s" % sorted(res)})
            else:
                done.append(f)
        except Exception as e:
            errors.append({"file": f, "error": str(e)})
    new = [o for o in bpy.data.objects if o not in before]
    if a.get("collection") and new:
        coll = _collection(a["collection"])
        for o in new:
            _move_to_collection(o, coll)
    bpy.context.view_layer.update()
    res = {"success": bool(done), "result": {"imported": done, "new_objects": [_brief(o) for o in new[:100]],
                                             "new_count": len(new)}}
    if errors:
        res["errors" if not done else "warnings"] = errors
        if not done:
            res["error"] = "; ".join("%s: %s" % (e["file"], e["error"]) for e in errors)
    return res


def t_export(a):
    path = os.path.abspath(str(a.get("path") or ""))
    ext = os.path.splitext(path)[1].lower()
    spec = _EXPORT.get(ext)
    if spec is None:
        raise ToolError("不支持的导出格式 %s" % ext)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _object_mode()
    opts = dict(a.get("options") or {})
    if ext in (".glb", ".gltf") and "export_format" not in opts:
        opts["export_format"] = "GLB" if ext == ".glb" else "GLTF_SEPARATE"
    names = a.get("objects") or []
    sel_before = [o for o in bpy.context.selected_objects]
    act_before = bpy.context.view_layer.objects.active
    try:
        if names:
            objs = _objs(names)
            for x in bpy.context.selected_objects:
                x.select_set(False)
            for o in objs:
                for x in [o] + list(o.children_recursive):
                    try:
                        x.select_set(True)
                    except Exception:
                        pass
            bpy.context.view_layer.objects.active = objs[0]
            opts.setdefault(spec[2], True)
        res = _op(spec[0], spec[1])(filepath=path, **opts)
    finally:
        if names:
            for x in bpy.context.selected_objects:
                x.select_set(False)
            for o in sel_before:
                try:
                    o.select_set(True)
                except Exception:
                    pass
            bpy.context.view_layer.objects.active = act_before
    if "FINISHED" not in res or not os.path.exists(path):
        raise ToolError("导出失败（%s）" % sorted(res))
    return {"success": True, "result": {"path": path, "bytes": os.path.getsize(path)}}


def _deferred_open(path, new):
    def go():
        try:
            if new:
                bpy.ops.wm.read_homefile()
            else:
                bpy.ops.wm.open_mainfile(filepath=path)
        except Exception as e:
            print("Houdini Agent: open failed:", e)
        return None
    bpy.app.timers.register(go, first_interval=0.05)


def t_open_file(a):
    path, new = str(a.get("path") or ""), bool(a.get("new"))
    if not path and not new:
        raise ToolError("给 path，或 new=true")
    if path and not os.path.isfile(path):
        raise ToolError("文件不存在：%s" % path)
    if bpy.data.is_dirty and not a.get("discard_changes"):
        raise ToolError("当前文件有未保存的改动：先 blender_save，或传 discard_changes=true 放弃")
    _deferred_open(os.path.abspath(path) if path else "", new)
    return {"success": True, "result": {"opening": path or "new", "pending": True}}


def t_snapshot(a):
    """把当前场景另存一份副本（检查点、后台任务用）：不改当前文件名，也不清“未保存”标记。"""
    path = os.path.abspath(str(a.get("path") or ""))
    if not path.lower().endswith(".blend"):
        raise ToolError("path 要是 .blend")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    t0 = time.time()
    _object_mode()
    res = bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, check_existing=False)
    if "FINISHED" not in res or not os.path.isfile(path):
        raise ToolError("保存副本失败（%s）" % sorted(res))
    return {"success": True, "result": {"path": path, "bytes": os.path.getsize(path), "file": bpy.data.filepath,
                                        "dirty": bpy.data.is_dirty, "seconds": round(time.time() - t0, 2)}}


def t_bake_material(a):
    """后台烘焙完成后，在正在用的 Blender 里用烘好的贴图建材质。"""
    o = _obj(a.get("object"))
    tex = {k: v for k, v in (a.get("textures") or {}).items() if os.path.isfile(str(v))}
    if not tex:
        raise ToolError("没有可用的贴图文件")
    m = _baked_material(o, tex)
    out = {"material": m.name}
    if a.get("assign"):
        o.data.materials.clear()
        o.data.materials.append(m)
        out["assigned"] = True
    return {"success": True, "result": out}


def t_save(a):
    path = str(a.get("path") or "")
    if path:
        path = os.path.abspath(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        res = bpy.ops.wm.save_as_mainfile(filepath=path)
    else:
        if not bpy.data.filepath:
            raise ToolError("这是没保存过的新文件，要给 path")
        res = bpy.ops.wm.save_mainfile()
    if "FINISHED" not in res:
        raise ToolError("保存失败（%s）" % sorted(res))
    return {"success": True, "result": {"path": bpy.data.filepath}}


# ───────────────────────────── tools: capture & render ─────────────────────────────

def _png(rgba, w, h):
    """rgba: numpy uint8 array (h, w, 4), bottom row first (OpenGL)."""
    rows = rgba[::-1, :, :3]
    raw = b"".join(b"\x00" + rows[y].tobytes() for y in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _pixels(buf, w, h):
    """GPU 读回的 Buffer → (h, w, 4) uint8。Buffer 的数组接口报的步长不对（按列主序），底层内存其实是逐行排列的：
    按原始内存顺序重新解释。"""
    a = np.asarray(buf)
    flat = np.lib.stride_tricks.as_strided(a, shape=(a.size,), strides=(a.itemsize,)).copy()
    if flat.dtype != np.uint8:
        flat = (np.clip(flat.astype(np.float32), 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    return flat.reshape(h, w, 4)


def _perspective(fovy, aspect, near, far):
    f = 1.0 / math.tan(fovy / 2.0)
    m = Matrix.Identity(4)
    m[0][0], m[1][1] = f / aspect, f
    m[2][2], m[2][3] = (far + near) / (near - far), (2 * far * near) / (near - far)
    m[3][2], m[3][3] = -1.0, 0.0
    return m


def _look_at(eye, target):
    rot = (target - eye).to_track_quat("-Z", "Y").to_matrix().to_4x4()
    return (Matrix.Translation(eye) @ rot).inverted()


def _project(view_proj, p, w, h):
    co = view_proj @ Vector((p[0], p[1], p[2], 1.0))
    if co.w <= 1e-6:
        return None
    x, y = (co.x / co.w + 1) * 0.5 * w, (co.y / co.w + 1) * 0.5 * h
    return x, y, co.z / co.w


def _grid_spacing(d):
    for s in (0.1, 0.5, 1, 2, 5, 10, 20, 50, 100, 500):
        if d / s <= 25:
            return s
    return 1000


def _draw_annotations(off, view, proj, w, h, eye, fwd, persp, max_labels):
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    vp = proj @ view
    dg = bpy.context.evaluated_depsgraph_get()
    scene = bpy.context.scene
    # ground point under the view centre
    if abs(fwd.z) > 1e-4 and (-eye.z / fwd.z) > 0:
        g = eye + fwd * (-eye.z / fwd.z)
        dist = (g - eye).length
    else:
        g, dist = Vector((eye.x, eye.y, 0.0)), 20.0
    sp = _grid_spacing(dist)
    n = 30
    cx, cy = round(g.x / sp) * sp, round(g.y / sp) * sp
    lines, axes_x, axes_y = [], [], []
    for i in range(-n, n + 1):
        x, y = cx + i * sp, cy + i * sp
        lines += [(x, cy - n * sp, 0), (x, cy + n * sp, 0), (cx - n * sp, y, 0), (cx + n * sp, y, 0)]
    axes_x = [(cx - n * sp, 0, 0), (cx + n * sp, 0, 0)]
    axes_y = [(0, cy - n * sp, 0), (0, cy + n * sp, 0)]
    labels = []
    cands = []
    for o in scene.objects:
        if not o.visible_get() or o.type in ("LIGHT_PROBE",):
            continue
        if o.type in ("MESH", "CURVE", "SURFACE", "META", "FONT", "CURVES", "POINTCLOUD", "VOLUME", "GPENCIL", "GREASEPENCIL"):
            lo, hi = _world_bbox(o)
            c = (lo + hi) * 0.5
        else:
            c = o.matrix_world.translation.copy()
        pr = _project(vp, c, w, h)
        if pr is None or not (0 <= pr[0] < w and 0 <= pr[1] < h) or not (-1 <= pr[2] <= 1):
            continue
        origin = eye if persp else c - fwd * 10000.0
        to = c - origin
        d = to.length
        if d < 1e-6:
            continue
        hit, loc, _nrm, _idx, hob, _m = scene.ray_cast(dg, origin, to.normalized(), distance=d)
        if hit and hob is not None and hob.original != o and (loc - origin).length < d * 0.97 and \
                o.type in ("MESH", "CURVE", "FONT", "CURVES"):
            # centre is hidden behind something else; accept if the object itself is hit first along the ray
            continue
        cands.append((d, o, pr, c))
    cands.sort(key=lambda t: t[0])
    for i, (d, o, pr, c) in enumerate(cands[:max_labels]):
        labels.append({"n": i + 1, "name": o.name, "type": o.type, "screen": [round(pr[0]), round(h - pr[1])],
                       "location": _js(c)})
    with off.bind():
        shader = gpu.shader.from_builtin("UNIFORM_COLOR")
        gpu.state.blend_set("ALPHA")
        gpu.state.depth_test_set("NONE")
        gpu.state.line_width_set(1.0)
        with gpu.matrix.push_pop():
            with gpu.matrix.push_pop_projection():
                gpu.matrix.load_matrix(view)
                gpu.matrix.load_projection_matrix(proj)
                for pts, col in ((lines, (0.55, 0.65, 0.85, 0.35)), (axes_x, (0.95, 0.25, 0.25, 0.9)),
                                 (axes_y, (0.35, 0.9, 0.35, 0.9))):
                    b = batch_for_shader(shader, "LINES", {"pos": pts})
                    shader.bind()
                    shader.uniform_float("color", col)
                    b.draw(shader)
        with gpu.matrix.push_pop():
            with gpu.matrix.push_pop_projection():
                gpu.matrix.load_identity()
                ortho = Matrix.Identity(4)
                ortho[0][0], ortho[1][1], ortho[0][3], ortho[1][3] = 2.0 / w, 2.0 / h, -1.0, -1.0
                gpu.matrix.load_projection_matrix(ortho)
                fs = 15
                blf.size(0, fs)
                for lab in labels:
                    x, y = lab["screen"][0], h - lab["screen"][1]
                    t = str(lab["n"])
                    tw, th = blf.dimensions(0, t)
                    pad = 3
                    quad = [(x - pad, y - pad), (x + tw + pad, y - pad), (x + tw + pad, y + th + pad), (x - pad, y + th + pad)]
                    b = batch_for_shader(shader, "TRIS", {"pos": quad}, indices=((0, 1, 2), (0, 2, 3)))
                    shader.bind()
                    shader.uniform_float("color", (0.0, 0.0, 0.0, 0.72))
                    b.draw(shader)
                    blf.position(0, x, y, 0)
                    blf.color(0, 1.0, 0.85, 0.1, 1.0)
                    blf.draw(0, t)
        gpu.state.blend_set("NONE")
    return labels, {"plane_z": 0.0, "spacing_m": sp}


def t_capture_view(a):
    if bpy.app.background:
        raise ToolError("Blender 在后台模式下运行，没有视图可截")
    import gpu
    w = max(64, min(int(a.get("width") or 1280), 3840))
    h = max(64, min(int(a.get("height") or 720), 2160))
    area, region, space = _view3d()
    scene, vl = bpy.context.scene, bpy.context.view_layer
    dg = bpy.context.evaluated_depsgraph_get()
    source = str(a.get("source") or "viewport")
    r3d = space.region_3d
    persp = True
    if source == "camera":
        cam = bpy.data.objects.get(a["camera"]) if a.get("camera") else scene.camera
        if cam is None or cam.type != "CAMERA":
            raise ToolError("没有相机 %r（场景没有活动相机时给 camera 名字）" % (a.get("camera") or ""))
        if not a.get("height"):
            ra = (scene.render.resolution_y * scene.render.pixel_aspect_y) / max(1, scene.render.resolution_x * scene.render.pixel_aspect_x)
            h = max(64, int(round(w * ra)))
        view = cam.matrix_world.inverted()
        proj = cam.calc_matrix_camera(dg, x=w, y=h, scale_x=scene.render.pixel_aspect_x, scale_y=scene.render.pixel_aspect_y)
        persp = cam.data.type != "ORTHO"
        cam_info = {"camera": cam.name, "lens": round(cam.data.lens, 3)}
    elif a.get("frame"):
        objs = _objs(a["frame"])
        pts = []
        for o in objs:
            lo, hi = _world_bbox(o)
            pts += [lo, hi]
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        c, rad = (lo + hi) * 0.5, max((hi - lo).length * 0.5, 0.05)
        pitch, yaw = math.radians(float(a.get("pitch", 25))), math.radians(float(a.get("yaw", 45)))
        fovy = math.radians(40.0)
        fov = min(fovy, 2 * math.atan(math.tan(fovy / 2) * w / h))
        d = rad * float(a.get("margin") or 1.2) / math.sin(fov / 2)
        fwd = Vector((math.sin(yaw) * math.cos(pitch), math.cos(yaw) * math.cos(pitch), -math.sin(pitch)))
        eye = c - fwd * d
        view = _look_at(eye, c)
        proj = _perspective(fovy, w / h, max(0.01, d * 0.01), d * 20 + rad * 4)
        cam_info = {"framed": [o.name for o in objs], "fov_v_deg": 40.0}
    else:
        view = r3d.view_matrix.copy()
        proj = r3d.window_matrix.copy()
        ra, oa = region.width / max(1, region.height), w / h
        proj[0][0] *= ra / oa
        persp = r3d.is_perspective
        cam_info = {"view": r3d.view_perspective}
    vinv = view.inverted()
    eye = vinv.translation.copy()
    fwd = (vinv.to_3x3() @ Vector((0, 0, -1))).normalized()
    cam_info.update(location=_js(eye), rotation=_deg(vinv.to_euler()), width=w, height=h)
    shading_map = {"solid": "SOLID", "material": "MATERIAL", "rendered": "RENDERED", "wireframe": "WIREFRAME"}
    old_shading = space.shading.type
    old_overlays = space.overlay.show_overlays
    try:
        if a.get("shading"):
            space.shading.type = shading_map.get(str(a["shading"]).lower(), old_shading)
        if source == "camera" or a.get("annotate"):
            space.overlay.show_overlays = False
        off = gpu.types.GPUOffScreen(w, h)
        try:
            off.draw_view3d(scene, vl, space, region, view, proj, do_color_management=True)
            labels, grid = ([], None)
            if a.get("annotate"):
                labels, grid = _draw_annotations(off, view, proj, w, h, eye, fwd, persp,
                                                 max(1, int(a.get("max_labels") or 40)))
            arr = _pixels(off.texture_color.read(), w, h)
        finally:
            off.free()
    finally:
        space.shading.type = old_shading
        space.overlay.show_overlays = old_overlays
    png = _png(arr, w, h)
    text = "%s截图 %dx%d" % ({"camera": "相机 %s " % cam_info.get("camera", "")}.get(source, "3D 视图"), w, h)
    res = {"camera": cam_info, "text": text, "_viewport_image": base64.b64encode(png).decode("ascii"),
           "_image_media_type": "image/png"}
    if a.get("annotate"):
        res["annotations"] = labels
        res["grid"] = grid
        res["text"] += "。黄色编号对应 annotations；地面网格在 Z=0，每格 %s 米，红线 X 轴、绿线 Y 轴" % grid["spacing_m"]
    return {"success": True, "result": res}


def _engine_id(name):
    items = {i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    name = str(name).upper()
    if name == "EEVEE":
        return "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in items else "BLENDER_EEVEE"
    if name == "WORKBENCH":
        return "BLENDER_WORKBENCH"
    return name


def t_render(a):
    sc = bpy.context.scene
    r = sc.render
    saved = {"engine": r.engine, "rx": r.resolution_x, "ry": r.resolution_y, "pct": r.resolution_percentage,
             "camera": sc.camera, "frame": sc.frame_current, "filepath": r.filepath, "fmt": r.image_settings.file_format}
    out = str(a.get("output") or os.path.join(tempfile.gettempdir(), "houdini_agent_render_%d.png" % int(time.time())))
    out = os.path.abspath(out)
    ext = os.path.splitext(out)[1].lower()
    fmt = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".exr": "OPEN_EXR", ".tif": "TIFF", ".tiff": "TIFF"}.get(ext)
    if fmt is None:
        raise ToolError("输出格式只支持 png / jpg / exr / tif")
    saved_samples = None
    t0 = time.time()
    try:
        if a.get("engine"):
            r.engine = _engine_id(a["engine"])
        if a.get("samples"):
            if r.engine == "CYCLES":
                saved_samples = ("cycles", sc.cycles.samples)
                sc.cycles.samples = int(a["samples"])
            elif "EEVEE" in r.engine:
                saved_samples = ("eevee", sc.eevee.taa_render_samples)
                sc.eevee.taa_render_samples = int(a["samples"])
        if a.get("resolution"):
            r.resolution_x, r.resolution_y = int(a["resolution"][0]), int(a["resolution"][1])
        if a.get("resolution_percentage"):
            r.resolution_percentage = int(a["resolution_percentage"])
        if a.get("camera"):
            sc.camera = _obj(a["camera"])
        if sc.camera is None:
            raise ToolError("场景没有活动相机：先建相机或给 camera")
        if a.get("frame") is not None:
            sc.frame_set(int(a["frame"]))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        r.filepath = out
        r.image_settings.file_format = fmt
        res = bpy.ops.render.render(write_still=True)
        if "FINISHED" not in res:
            raise ToolError("渲染没有完成（%s）" % sorted(res))
    finally:
        engine_used = r.engine
        if saved_samples:
            setattr(sc.cycles if saved_samples[0] == "cycles" else sc.eevee,
                    "samples" if saved_samples[0] == "cycles" else "taa_render_samples", saved_samples[1])
        r.engine, r.resolution_x, r.resolution_y, r.resolution_percentage = saved["engine"], saved["rx"], saved["ry"], saved["pct"]
        sc.camera = saved["camera"]
        if sc.frame_current != saved["frame"]:
            sc.frame_set(saved["frame"])
        r.filepath, r.image_settings.file_format = saved["filepath"], saved["fmt"]
    real = out if os.path.exists(out) else None
    if real is None:
        raise ToolError("渲染完成但没找到输出文件 %s" % out)
    result = {"path": real, "engine": engine_used, "seconds": round(time.time() - t0, 1),
              "text": "渲染完成（%s，%.1f 秒）：%s" % (engine_used, time.time() - t0, real)}
    if fmt in ("PNG", "JPEG") and os.path.getsize(real) < 8 * 1024 * 1024:
        with open(real, "rb") as f:
            result["_viewport_image"] = base64.b64encode(f.read()).decode("ascii")
        result["_image_media_type"] = "image/png" if fmt == "PNG" else "image/jpeg"
    return {"success": True, "result": result}


# ───────────────────────────── tools: python & API ─────────────────────────────

def t_execute_python(a):
    code = str(a.get("code") or "")
    timeout = max(1.0, min(float(a.get("timeout") or 120), 3600.0))
    ns = _ns
    ns.update(bpy=bpy, bmesh=bmesh, mathutils=mathutils, Vector=Vector, Matrix=Matrix, Euler=Euler, np=np,
              C=bpy.context, D=bpy.data, math=math)
    ns.pop("_result", None)
    buf = io.StringIO()
    deadline = time.time() + timeout

    def local(frame, event, arg):
        if _stop.is_set():
            raise KeyboardInterrupt("用户已停止")
        if time.time() > deadline:
            raise TimeoutError("超过 %d 秒，已中断" % timeout)
        return local

    def tracer(frame, event, arg):
        return local if frame.f_code.co_filename == AGENT_FILE else None

    try:
        compiled = compile(code, AGENT_FILE, "exec")
    except SyntaxError as e:
        return {"success": False, "error": "SyntaxError: %s (第 %s 行)" % (e.msg, e.lineno)}
    old = sys.gettrace()
    err = None
    t0 = time.time()
    updates = [0]

    def on_update(*_args):
        updates[0] += 1

    was_dirty = bpy.data.is_dirty
    bpy.app.handlers.depsgraph_update_post.append(on_update)
    try:
        sys.settrace(tracer)
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            exec(compiled, ns)
    except BaseException as e:  # noqa: B902
        tb = traceback.extract_tb(e.__traceback__)
        src = code.splitlines()
        lines = ["  第 %d 行: %s" % (fr.lineno, src[fr.lineno - 1].strip() if 0 < fr.lineno <= len(src) else "")
                 for fr in tb if fr.filename == AGENT_FILE]
        err = "%s: %s%s" % (type(e).__name__, e, ("\n" + "\n".join(lines[-4:])) if lines else "")
    finally:
        sys.settrace(old)
        try:
            bpy.context.evaluated_depsgraph_get()      # 让脚本里打了标记的改动现在就求值，触发上面的回调
        except Exception:
            pass
        bpy.app.handlers.depsgraph_update_post.remove(on_update)
        _py_changed[0] = bool(updates[0]) or (bpy.data.is_dirty and not was_dirty)
    out = buf.getvalue()
    if len(out) > 30000:
        out = out[:20000] + "\n…[省略 %d 字符]…\n" % (len(out) - 28000) + out[-8000:]
    res = {"output": out}
    if "_result" in ns:
        res["result"] = _js(ns["_result"], 0) if not isinstance(ns["_result"], (dict, list)) else json.loads(
            json.dumps(ns["_result"], default=_jsonable))
    if time.time() - t0 >= 1:
        res["seconds"] = round(time.time() - t0, 1)
    if err:
        return {"success": False, "error": err, "output": out}
    return {"success": True, "result": res}


def _prop_info(p):
    d = {"name": p.identifier, "type": p.type}
    if p.subtype and p.subtype != "NONE":
        d["subtype"] = p.subtype
    if getattr(p, "array_length", 0):
        d["array"] = p.array_length
    if p.type == "ENUM":
        d["enum"] = [i.identifier for i in p.enum_items][:60]
        if getattr(p, "is_enum_flag", False):
            d["flag"] = True
    if p.type in ("POINTER", "COLLECTION") and p.fixed_type:
        d["fixed_type"] = p.fixed_type.identifier
    if p.type in ("INT", "FLOAT"):
        try:
            d["default"] = _js(p.default_array) if getattr(p, "array_length", 0) else _js(p.default)
            d["range"] = [_js(p.hard_min), _js(p.hard_max)]
        except Exception:
            pass
    elif p.type in ("BOOLEAN", "STRING", "ENUM"):
        try:
            d["default"] = _js(p.default) if p.type != "BOOLEAN" or not getattr(p, "array_length", 0) else _js(p.default_array)
        except Exception:
            pass
    if p.is_readonly:
        d["readonly"] = True
    if p.description:
        d["desc"] = p.description[:160]
    return d


def t_api_search(a):
    q = str(a.get("query") or "").strip().lower().replace("bpy.types.", "").replace("bpy.ops.", "")
    if not q:
        raise ToolError("query 为空")
    limit = max(1, min(int(a.get("limit") or 40), 200))
    hits = []

    def score(name):
        n = name.lower()
        return 0 if n == q else (1 if n.startswith(q) else 2)

    for tname in dir(bpy.types):
        cls = getattr(bpy.types, tname, None)
        rna = getattr(cls, "bl_rna", None)
        if q in tname.lower():
            hits.append((score(tname), "bpy.types." + tname, (rna.description if rna else "")[:120]))
        if rna is None:
            continue
        for p in rna.properties:
            if q in p.identifier.lower():
                hits.append((score(p.identifier) + 1, "bpy.types.%s.%s" % (tname, p.identifier),
                             ("%s %s" % (p.type, p.description))[:120]))
        for f in rna.functions:
            if q in f.identifier.lower():
                hits.append((score(f.identifier) + 1, "bpy.types.%s.%s()" % (tname, f.identifier), f.description[:120]))
    for mod in dir(bpy.ops):
        if mod.startswith("_"):
            continue
        sub = getattr(bpy.ops, mod)
        for op in dir(sub):
            full = "%s.%s" % (mod, op)
            if q in full.lower():
                hits.append((score(op), "bpy.ops." + full, ""))
    hits.sort(key=lambda t: (t[0], len(t[1])))
    out = []
    for s, name, desc in hits[:limit]:
        if name.startswith("bpy.ops.") and not desc:
            try:
                desc = _op(*name[8:].split(".", 1)).get_rna_type().description[:120]
            except Exception:
                pass
        out.append({"name": name, "desc": desc})
    return {"success": True, "result": {"count": len(hits), "results": out}}


_TREE_FOR = (("GeometryNode", "GeometryNodeTree"), ("FunctionNode", "GeometryNodeTree"), ("ShaderNode", "ShaderNodeTree"),
             ("CompositorNode", "CompositorNodeTree"), ("TextureNode", "TextureNodeTree"), ("NodeGroup", "GeometryNodeTree"))


def _node_sockets(tname):
    tree_type = next((t for p, t in _TREE_FOR if tname.startswith(p)), None)
    if tree_type is None:
        return None
    tmp = bpy.data.node_groups.new("_houdini_agent_tmp", tree_type)
    try:
        n = tmp.nodes.new(tname)

        def socks(ss):
            out = []
            for s in ss:
                d = {"name": s.name, "identifier": s.identifier, "type": s.bl_idname}
                if not s.enabled:
                    d["enabled"] = False
                if hasattr(s, "default_value"):
                    try:
                        d["default"] = _js(s.default_value)
                    except Exception:
                        pass
                out.append(d)
            return out

        return {"inputs": socks(n.inputs), "outputs": socks(n.outputs),
                "note": "插口按节点默认设置列出；enabled=false 的插口要改节点设置（如 data_type、mode）后才出现"}
    finally:
        bpy.data.node_groups.remove(tmp)


def t_api_describe(a):
    name = str(a.get("name") or "").strip()
    flt = str(a.get("member_filter") or "").lower()
    if name.startswith("bpy.ops."):
        try:
            rna = _op(*name[8:].split(".", 1)).get_rna_type()
        except Exception:
            raise ToolError("没有操作符 %s（用 blender_api_search 查）" % name)
        props = [_prop_info(p) for p in rna.properties if p.identifier != "rna_type" and flt in p.identifier.lower()]
        return {"success": True, "result": {"operator": name, "desc": rna.description, "params": props}}
    tname = name.replace("bpy.types.", "")
    cls = getattr(bpy.types, tname, None)
    if cls is None or not hasattr(cls, "bl_rna"):
        raise ToolError("没有类型 %s（用 blender_api_search 查）" % name)
    rna = cls.bl_rna
    base = rna.base.identifier if rna.base else None
    out = {"type": "bpy.types." + tname, "base": base, "desc": rna.description}
    out["properties"] = [_prop_info(p) for p in rna.properties if p.identifier != "rna_type" and flt in p.identifier.lower()]
    funcs = []
    for f in rna.functions:
        if flt and flt not in f.identifier.lower():
            continue
        params = [("%s: %s%s" % (p.identifier, p.type, "" if p.is_required else "?")) for p in f.parameters if not p.is_output]
        rets = [p.identifier for p in f.parameters if p.is_output]
        funcs.append({"name": f.identifier, "signature": "%s(%s)%s" % (f.identifier, ", ".join(params),
                                                                      (" -> " + ", ".join(rets)) if rets else ""),
                      "desc": f.description[:160]})
    out["functions"] = funcs
    subs = sorted(n for n in dir(bpy.types)
                  if getattr(getattr(getattr(bpy.types, n, None), "bl_rna", None), "base", None) is not None
                  and getattr(bpy.types, n).bl_rna.base.identifier == tname)
    if subs:
        out["subclasses"] = subs[:40]
    if issubclass(cls, bpy.types.Node) and tname not in ("Node", "ShaderNode", "GeometryNode", "CompositorNode"):
        try:
            sockets = _node_sockets(tname)
            if sockets:
                out["sockets"] = sockets
        except Exception as e:
            out["sockets_error"] = str(e)
    return {"success": True, "result": out}


# ───────────────────────────── dispatch ─────────────────────────────

TOOLS = {
    "get_state": t_get_state, "list_objects": t_list_objects, "get_object": t_get_object,
    "create_object": t_create_object, "modify_objects": t_modify_objects, "delete_objects": t_delete_objects,
    "select_objects": t_select_objects, "list_data": t_list_data, "get_data": t_get_data,
    "import_files": t_import_files, "export": t_export, "open_file": t_open_file, "save": t_save,
    "capture_view": t_capture_view, "render": t_render, "execute_python": t_execute_python,
    "api_search": t_api_search, "api_describe": t_api_describe,
    "node_graph": t_node_graph, "node_edit": t_node_edit, "bake": t_bake,
    "snapshot": t_snapshot, "bake_material": t_bake_material,
    "get_animation": t_get_animation, "animate": t_animate,
}


def _run_tool(name, args):
    fn = TOOLS.get(name)
    if fn is None:
        return {"success": False, "error": "Bridge 不认识工具 %r（Bridge 版本 %d，可能要重启 Blender 更新）" % (name, REV)}
    ov = _override()
    try:
        with bpy.context.temp_override(**ov):
            try:
                res = fn(args)
            except ToolError as e:
                return {"success": False, "error": str(e)}
            except KeyboardInterrupt:
                return {"success": False, "error": "用户已停止"}
            except Exception as e:
                return {"success": False, "error": "%s: %s" % (type(e).__name__, e)}
            if name in MODIFYING and (name != "execute_python" or _py_changed[0]):
                _undo_push("Houdini Agent: %s" % name)
            return res
    except Exception as e:
        return {"success": False, "error": "%s: %s" % (type(e).__name__, e)}


# ───────────────────────────── Blender module entry points ─────────────────────────────

def register():
    if bpy.app.background or _srv["sock"] is not None:
        return
    if not _start_server():
        print("Houdini Agent: no free port in %d-%d" % (BASE_PORT, BASE_PORT + 49))
        return
    _register_file()
    if not bpy.app.timers.is_registered(_pump):
        bpy.app.timers.register(_pump, first_interval=0.5, persistent=True)
    import atexit
    atexit.register(_unregister_file)


def unregister():
    if bpy.app.timers.is_registered(_pump):
        bpy.app.timers.unregister(_pump)
    s = _srv.get("sock")
    if s is not None:
        try:
            s.close()
        except OSError:
            pass
        _srv["sock"] = None
    _unregister_file()
