# -*- coding: utf-8 -*-
"""UE 侧：场景面板控件的绑定解析、读值、写值（在游戏线程执行）。

一个控件绑定 target + prop（存在面板定义的 node / parm 字段里）：
  target  actor（label、名字或完整路径；保存时换成完整路径，改 label 不失效）或资产路径（/Game/...）
  prop    actor：location / rotation / scale；属性名（actor 上没有就找根组件）；组件名.属性；
                 属性.结构体字段（settings.bloom_intensity，后处理会顺手勾上对应的 override）；
                 user.参数名 / 组件名.user.参数名（Niagara 组件的用户参数）；按钮控件写函数名（CallInEditor 函数）
          材质实例：参数名（标量 / 向量 / 贴图 / 静态开关）；材质参数集：参数名；Niagara 系统：user.参数名（默认值）；
          其它资产：属性名或属性.字段
读取只看已加载的 actor（World Partition 里没加载的报「没加载」，不会为了刷新面板去加载）。
写入一次算一个 UE 撤销步骤（对象很小，事务开销可以忽略）。
"""

from __future__ import annotations

import re

import unreal

_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_TRANSFORM = ("location", "rotation", "scale")


def _ok(result, **extra):
    out = {"success": True, "result": result}
    out.update(extra)
    return out


def _err(msg):
    return {"success": False, "error": msg}


def _T():
    from houdini_agent.plugins.unreal import ue_tools
    return ue_tools


def _niagara_lib():
    lib = getattr(unreal, "HoudiniAgentNiagaraLibrary", None)
    return lib if lib is not None and hasattr(lib, "get_component_parameter") else None


def _last_error():
    lib = getattr(unreal, "HoudiniAgentLandscapeLibrary", None)
    try:
        return str(lib.get_last_error()) if lib is not None else ""
    except Exception:
        return ""


# ─────────────────────────── 找 target ───────────────────────────

class _Index:
    """一次调用里的 actor 索引（每次刷新面板只扫一遍关卡）。"""

    def __init__(self):
        self.by_key = {}
        for a in _T()._all_actors():
            for k in (a.get_path_name(), a.get_actor_label(), a.get_name()):
                self.by_key.setdefault(k, a)
        self._unloaded = None

    def actor(self, key):
        return self.by_key.get(key)

    def unloaded(self, key):
        if self._unloaded is None:
            self._unloaded = set()
            for d in _T()._unloaded_descs():
                self._unloaded.add(str(d.get_editor_property("label")))
                self._unloaded.add(str(d.get_editor_property("name")))
        return key in self._unloaded or key.rsplit(".", 1)[-1] in self._unloaded


def _resolve(idx, target):
    """(对象, 错误)。对象是 actor 或资产。"""
    target = str(target or "").strip()
    if not target:
        return None, "没有写 target"
    a = idx.actor(target)
    if a is not None:
        return a, ""
    if target.startswith("/") and ":" not in target:
        obj = unreal.load_asset(target)
        if obj is not None:
            return obj, ""
    if idx.unloaded(target):
        return None, "actor 所在区域没有加载（World Partition），在编辑器里加载这片区域后才能调"
    return None, "找不到 %s（actor 被删了，或资产不存在）" % target


# ─────────────────────────── 属性路径 ───────────────────────────

def _components(actor):
    try:
        return list(actor.get_components_by_class(unreal.ActorComponent) or [])
    except Exception:
        return []


def _find_component(actor, name):
    low = name.lower()
    for c in _components(actor):
        if c.get_name().lower() == low:
            return c
    return None


def _first_niagara(actor):
    for c in _components(actor):
        if isinstance(c, unreal.NiagaraComponent):
            return c
    return None


def _readable(obj, name):
    try:
        obj.get_editor_property(name)
        return True
    except Exception:
        return False


class _Bind:
    """解析好的绑定：mode = transform | prop | niagara_comp | niagara_sys | mi | mpc | call。"""

    def __init__(self, mode, obj, path=None, owner=None):
        self.mode, self.obj, self.path, self.owner = mode, obj, path or [], owner


def _bind(obj, prop, button=False):
    """(绑定, 错误)。"""
    prop = str(prop or "").strip()
    if not prop:
        return None, "没有写 prop"
    segs = prop.split(".")
    if isinstance(obj, unreal.Actor):
        if button:
            comp = _find_component(obj, segs[0]) if len(segs) > 1 else None
            return _Bind("call", comp or obj, [segs[-1]], obj), ""
        if prop.lower() in _TRANSFORM:
            return _Bind("transform", obj, [prop.lower()]), ""
        low = [s.lower() for s in segs]
        if "user" in low:
            i = low.index("user")
            comp = _find_component(obj, ".".join(segs[:i])) if i else _first_niagara(obj)
            if not isinstance(comp, unreal.NiagaraComponent):
                return None, "actor 上没有%s Niagara 组件" % ("叫 %s 的" % ".".join(segs[:i]) if i else "")
            if len(segs) <= i + 1:
                return None, "user 后面要写用户参数名，如 user.SpawnRate"
            return _Bind("niagara_comp", comp, [".".join(segs[i + 1:])], obj), ""
        if len(segs) > 1:
            comp = _find_component(obj, segs[0])
            if comp is not None:
                return _Bind("prop", comp, segs[1:], obj), ""
        if _readable(obj, segs[0]):
            return _Bind("prop", obj, segs, obj), ""
        root = obj.root_component
        if root is not None and _readable(root, segs[0]):
            return _Bind("prop", root, segs, obj), ""
        names = ", ".join(c.get_name() for c in _components(obj)[:12])
        return None, "actor 和它的根组件上都没有属性 %s（组件：%s）" % (segs[0], names or "无")
    if button:
        return _Bind("call", obj, [segs[-1]]), ""
    if isinstance(obj, unreal.MaterialInstanceConstant):
        return _Bind("mi", obj, [prop]), ""
    if isinstance(obj, unreal.MaterialParameterCollection):
        return _Bind("mpc", obj, [prop]), ""
    if isinstance(obj, unreal.NiagaraSystem):
        if segs[0].lower() != "user" or len(segs) < 2:
            return None, "Niagara 系统资产写 user.参数名（改的是参数默认值）"
        return _Bind("niagara_sys", obj, [".".join(segs[1:])]), ""
    if isinstance(obj, unreal.MaterialInterface):
        return None, "材质本身的参数要改节点图；面板请绑定它的材质实例（MaterialInstanceConstant）"
    if _readable(obj, segs[0]):
        return _Bind("prop", obj, segs), ""
    return None, "%s 上没有属性 %s" % (obj.get_class().get_name(), segs[0])


# ─────────────────────────── 值的类型 ───────────────────────────

def _enum_items(v):
    cls = type(v)
    out = []
    for n in dir(cls):
        if n.startswith("_") or not n.isupper():
            continue
        try:
            if isinstance(getattr(cls, n), cls):
                out.append(n)
        except Exception:
            pass
    return out


def _describe(v):
    """unreal 值 → (kind, JSON 值, 附加字段)。"""
    if isinstance(v, bool):
        return "toggle", v, {}
    if isinstance(v, int) and not isinstance(v, unreal.EnumBase):
        return "int", v, {}
    if isinstance(v, float):
        return "float", v, {}
    if isinstance(v, unreal.EnumBase):
        items = _enum_items(v)
        return "menu", getattr(v, "name", str(v)), {"items": items, "labels": items}
    if isinstance(v, unreal.LinearColor):
        return "color", [v.r, v.g, v.b, v.a], {}
    if isinstance(v, unreal.Color):
        return "color", [v.r / 255.0, v.g / 255.0, v.b / 255.0, v.a / 255.0], {"bytes": True}
    if isinstance(v, unreal.Rotator):
        return "vector", [v.pitch, v.yaw, v.roll], {"axes": ["Pitch", "Yaw", "Roll"]}
    if isinstance(v, unreal.Vector):
        return "vector", [v.x, v.y, v.z], {}
    if isinstance(v, unreal.Vector2D):
        return "vector", [v.x, v.y], {}
    if isinstance(v, unreal.Vector4):
        return "vector", [v.x, v.y, v.z, v.w], {}
    if isinstance(v, (str, unreal.Name, unreal.Text)):
        return "string", str(v), {}
    if v is None or isinstance(v, unreal.Object):
        return "asset", v.get_path_name() if v is not None else "", {}
    return "other", str(v)[:200], {}


def _coerce(cur, value):
    """JSON 值 → 跟当前值同类型的 unreal 值。"""
    if isinstance(cur, bool):
        return bool(value)
    if isinstance(cur, int) and not isinstance(cur, unreal.EnumBase):
        return int(round(float(value)))
    if isinstance(cur, float):
        return float(value)
    if isinstance(cur, unreal.EnumBase):
        v = getattr(type(cur), str(value).upper(), None)
        if v is None:
            raise ValueError("没有选项 %s" % value)
        return v
    if isinstance(cur, unreal.LinearColor):
        c = (list(value) + [1.0, 1.0, 1.0, 1.0])[:4]
        return unreal.LinearColor(*[float(x) for x in c])
    if isinstance(cur, unreal.Color):
        c = (list(value) + [1.0, 1.0, 1.0, 1.0])[:4]
        r, g, b, a = [max(0, min(255, int(round(float(x) * 255)))) for x in c]
        return unreal.Color(r=r, g=g, b=b, a=a)
    if isinstance(cur, unreal.Rotator):
        p, y, r = (list(value) + [0, 0, 0])[:3]
        return unreal.Rotator(pitch=float(p), yaw=float(y), roll=float(r))
    if isinstance(cur, unreal.Vector):
        x, y, z = (list(value) + [0, 0, 0])[:3]
        return unreal.Vector(float(x), float(y), float(z))
    if isinstance(cur, unreal.Vector2D):
        x, y = (list(value) + [0, 0])[:2]
        return unreal.Vector2D(float(x), float(y))
    if isinstance(cur, unreal.Vector4):
        x, y, z, w = (list(value) + [0, 0, 0, 0])[:4]
        return unreal.Vector4(float(x), float(y), float(z), float(w))
    if isinstance(cur, unreal.Name):
        return unreal.Name(str(value))
    if isinstance(cur, unreal.Text):
        return unreal.Text(str(value))
    if isinstance(cur, str):
        return str(value)
    if cur is None or isinstance(cur, unreal.Object):
        if not value:
            return None
        obj = unreal.load_asset(str(value)) or unreal.load_object(None, str(value))
        if obj is None:
            raise ValueError("找不到资产 %s" % value)
        return obj
    raise ValueError("这种属性（%s）面板改不了" % type(cur).__name__)


# ─────────────────────────── 结构体路径读写 ───────────────────────────

def _get_path(obj, path):
    v = obj.get_editor_property(path[0])
    for p in path[1:]:
        v = v.get_editor_property(p)
    return v


def _set_path(obj, path, value):
    """写 obj.a.b.c：结构体是值拷贝，要从里到外一层层写回去；结构体有 override_<字段> 时顺手打开（后处理设置）。"""
    if len(path) == 1:
        obj.set_editor_property(path[0], value)
        return
    chain = [obj.get_editor_property(path[0])]
    for p in path[1:-1]:
        chain.append(chain[-1].get_editor_property(p))
    leaf = path[-1]
    inner = chain[-1]
    inner.set_editor_property(leaf, value)
    try:
        inner.set_editor_property("override_" + leaf, True)
    except Exception:
        pass
    for i in range(len(chain) - 1, 0, -1):
        chain[i - 1].set_editor_property(path[i], chain[i])
    obj.set_editor_property(path[0], chain[0])


# ─────────────────────────── 各模式的读 / 写 ───────────────────────────

def _mi_kind(mi, name):
    mel = unreal.MaterialEditingLibrary
    for kind, fn in (("float", "get_scalar_parameter_names"), ("color", "get_vector_parameter_names"),
                     ("asset", "get_texture_parameter_names"), ("toggle", "get_static_switch_parameter_names")):
        try:
            if name in [str(x) for x in getattr(mel, fn)(mi)]:
                return kind
        except Exception:
            continue
    return ""


def _mi_param_names(mi):
    mel = unreal.MaterialEditingLibrary
    out = []
    for fn in ("get_scalar_parameter_names", "get_vector_parameter_names", "get_texture_parameter_names",
               "get_static_switch_parameter_names"):
        try:
            out.extend(str(x) for x in getattr(mel, fn)(mi))
        except Exception:
            pass
    return out


def _mpc_params(mpc):
    return {"float": list(mpc.get_editor_property("scalar_parameters") or []),
            "color": list(mpc.get_editor_property("vector_parameters") or [])}


def _niagara_params(system):
    """{短名小写: (短名, 类型名, 值文本)}，来自辅助插件的 "Name: Type = value"。"""
    lib = _niagara_lib()
    out = {}
    for line in lib.get_user_parameters(system) or []:
        line = str(line)
        head, _, val = line.partition(" = ")
        name, _, typ = head.partition(": ")
        short = name.strip()
        if short.lower().startswith("user."):
            short = short[5:]
        out[short.lower()] = (short, typ.strip(), val.strip())
    return out


def _niagara_kind(typ):
    t = typ.lower()
    if "bool" in t:
        return "toggle", 1
    if "linearcolor" in t or t == "color":
        return "color", 4
    if "vector2" in t:
        return "vector", 2
    if "vector4" in t or "quat" in t:
        return "vector", 4
    if "vector" in t or "position" in t:
        return "vector", 3
    if "float" in t:
        return "float", 1
    if "int" in t:
        return "int", 1
    return "string", 1


def _niagara_value(kind, size, text):
    if kind == "toggle":
        return text.strip().lower() == "true"
    if kind in ("float", "int"):
        try:
            return int(text) if kind == "int" else float(text)
        except ValueError:
            return 0
    if kind in ("vector", "color"):
        nums = [float(x) for x in _NUM.findall(text)]
        return (nums + [0.0] * size)[:size]
    return text


def _niagara_text(kind, size, value):
    if kind == "toggle":
        return "true" if value else "false"
    if kind == "float":
        return repr(float(value))
    if kind == "int":
        return str(int(round(float(value))))
    if kind == "color":
        c = (list(value) + [1.0] * 4)[:4]
        return "(R=%r,G=%r,B=%r,A=%r)" % tuple(float(x) for x in c)
    if kind == "vector":
        c = (list(value) + [0.0] * size)[:size]
        return "(" + ",".join("%s=%r" % (k, float(x)) for k, x in zip("XYZW", c)) + ")"
    return str(value)


def _read(b):
    """(状态字典) 不含 ok。"""
    if b.mode == "call":
        return {"kind": "button"}
    if b.mode == "transform":
        a, what = b.obj, b.path[0]
        if what == "location":
            v = a.get_actor_location()
            return {"kind": "vector", "value": [v.x, v.y, v.z], "unit": "cm"}
        if what == "rotation":
            v = a.get_actor_rotation()
            return {"kind": "vector", "value": [v.pitch, v.yaw, v.roll], "axes": ["Pitch", "Yaw", "Roll"]}
        v = a.get_actor_scale3d()
        return {"kind": "vector", "value": [v.x, v.y, v.z]}
    if b.mode == "prop":
        kind, val, extra = _describe(_get_path(b.obj, b.path))
        out = {"kind": kind, "value": val}
        out.update({k: v for k, v in extra.items() if k != "bytes"})
        return out
    if b.mode == "mi":
        mi, name, mel = b.obj, b.path[0], unreal.MaterialEditingLibrary
        kind = _mi_kind(mi, name)
        if not kind:
            raise LookupError("材质实例没有参数 %s（有：%s）" % (name, ", ".join(_mi_param_names(mi)[:20]) or "无"))
        if kind == "float":
            return {"kind": kind, "value": mel.get_material_instance_scalar_parameter_value(mi, name)}
        if kind == "color":
            c = mel.get_material_instance_vector_parameter_value(mi, name)
            return {"kind": kind, "value": [c.r, c.g, c.b, c.a]}
        if kind == "asset":
            t = mel.get_material_instance_texture_parameter_value(mi, name)
            return {"kind": kind, "value": t.get_path_name() if t else ""}
        return {"kind": kind, "value": bool(mel.get_material_instance_static_switch_parameter_value(mi, name))}
    if b.mode == "mpc":
        name = b.path[0].lower()
        for kind, params in _mpc_params(b.obj).items():
            for p in params:
                if str(p.get_editor_property("parameter_name")).lower() == name:
                    v = p.get_editor_property("default_value")
                    return {"kind": kind, "value": [v.r, v.g, v.b, v.a] if kind == "color" else v}
        raise LookupError("材质参数集里没有参数 %s" % b.path[0])
    if _niagara_lib() is None:
        raise LookupError("Niagara 用户参数要用辅助插件（由 Agent 打开 UE 会自动带上）")
    system = b.obj.get_asset() if b.mode == "niagara_comp" else b.obj
    if system is None:
        raise LookupError("Niagara 组件没有设置系统资产")
    params = _niagara_params(system)
    hit = params.get(b.path[0].lower())
    if hit is None:
        raise LookupError("Niagara 系统没有用户参数 %s（有：%s）" % (b.path[0], ", ".join(x[0] for x in params.values()) or "无"))
    short, typ, text = hit
    kind, size = _niagara_kind(typ)
    if b.mode == "niagara_comp":
        text = str(_niagara_lib().get_component_parameter(b.obj, short))
    return {"kind": kind, "value": _niagara_value(kind, size, text), "size": size}


def _write(b, value):
    if b.mode == "call":
        b.obj.modify()
        b.obj.call_method(b.path[0])
        return
    if b.mode == "transform":
        a, what = b.obj, b.path[0]
        a.modify()
        x = (list(value) + [0, 0, 0])[:3]
        if what == "location":
            a.set_actor_location(unreal.Vector(*[float(v) for v in x]), False, True)
        elif what == "rotation":
            a.set_actor_rotation(unreal.Rotator(pitch=float(x[0]), yaw=float(x[1]), roll=float(x[2])), True)
        else:
            a.set_actor_scale3d(unreal.Vector(*[float(v) for v in x]))
        return
    if b.mode == "prop":
        b.obj.modify()
        _set_path(b.obj, b.path, _coerce(_get_path(b.obj, b.path), value))
        return
    if b.mode == "mi":
        mi, name, mel = b.obj, b.path[0], unreal.MaterialEditingLibrary
        kind = _mi_kind(mi, name)
        mi.modify()
        if kind == "float":
            mel.set_material_instance_scalar_parameter_value(mi, name, float(value))
        elif kind == "color":
            c = (list(value) + [1.0] * 4)[:4]
            mel.set_material_instance_vector_parameter_value(mi, name, unreal.LinearColor(*[float(x) for x in c]))
        elif kind == "asset":
            tex = unreal.load_asset(str(value)) if value else None
            if value and tex is None:
                raise ValueError("找不到贴图 %s" % value)
            mel.set_material_instance_texture_parameter_value(mi, name, tex)
        elif kind == "toggle":
            mel.set_material_instance_static_switch_parameter_value(mi, name, bool(value))
        else:
            raise LookupError("材质实例没有参数 %s" % name)
        mel.update_material_instance(mi)
        return
    if b.mode == "mpc":
        name = b.path[0].lower()
        for key, prop in (("float", "scalar_parameters"), ("color", "vector_parameters")):
            params = list(b.obj.get_editor_property(prop) or [])
            for p in params:
                if str(p.get_editor_property("parameter_name")).lower() == name:
                    if key == "color":
                        c = (list(value) + [1.0] * 4)[:4]
                        p.set_editor_property("default_value", unreal.LinearColor(*[float(x) for x in c]))
                    else:
                        p.set_editor_property("default_value", float(value))
                    b.obj.modify()
                    b.obj.set_editor_property(prop, params)
                    return
        raise LookupError("材质参数集里没有参数 %s" % b.path[0])
    lib = _niagara_lib()
    if lib is None:
        raise LookupError("Niagara 用户参数要用辅助插件")
    system = b.obj.get_asset() if b.mode == "niagara_comp" else b.obj
    hit = _niagara_params(system).get(b.path[0].lower()) if system is not None else None
    if hit is None:
        raise LookupError("Niagara 系统没有用户参数 %s" % b.path[0])
    short, typ, _ = hit
    kind, size = _niagara_kind(typ)
    b.obj.modify()
    text = _niagara_text(kind, size, value)
    ok = lib.set_component_parameter(b.obj, short, text) if b.mode == "niagara_comp" else \
        lib.set_user_parameter_default(b.obj, short, text)
    if not ok:
        raise ValueError(_last_error() or "写入 Niagara 参数失败")


# ─────────────────────────── 工具入口 ───────────────────────────

def _display(obj):
    if isinstance(obj, unreal.Actor):
        return obj.get_actor_label(), obj.get_path_name(), "actor"
    path = obj.get_path_name()
    return path.rsplit("/", 1)[-1].split(".")[0], path.split(".")[0], "asset"


def panel_inspect(args, stop):
    """{controls: [{id, node, parm, type}]} → 每个控件的状态（ok / kind / value / 显示名 / 规范路径）+ 当前关卡。"""
    idx = _Index()
    out = {}
    for c in args.get("controls") or []:
        cid = str(c.get("id") or "")
        obj, err = _resolve(idx, c.get("node"))
        if obj is None:
            out[cid] = {"ok": False, "reason": err}
            continue
        b, err = _bind(obj, c.get("parm"), button=str(c.get("type") or "") == "button")
        if b is None:
            out[cid] = {"ok": False, "reason": err}
            continue
        name, canonical, what = _display(obj)
        try:
            st = _read(b)
        except LookupError as e:
            out[cid] = {"ok": False, "reason": str(e)}
            continue
        except Exception as e:
            out[cid] = {"ok": False, "reason": "读取失败：%s" % e}
            continue
        st.update({"ok": True, "target_name": name, "canonical": canonical, "target_kind": what})
        out[cid] = st
    world = _T()._world()
    return _ok({"controls": out, "level": world.get_outermost().get_name() if world else ""})


def panel_set(args, stop):
    """{sets: [{node, parm, value} | {node, parm, press: true}], label} → 一个撤销步骤里写完。"""
    idx = _Index()
    done, errors = [], []
    with unreal.ScopedEditorTransaction("Houdini Agent: " + str(args.get("label") or "scene panel")):
        for s in args.get("sets") or []:
            where = "%s.%s" % (s.get("node"), s.get("parm"))
            obj, err = _resolve(idx, s.get("node"))
            b = None
            if obj is not None:
                b, err = _bind(obj, s.get("parm"), button=bool(s.get("press")))
            if b is None:
                errors.append("%s：%s" % (where, err))
                continue
            try:
                _write(b, s.get("value"))
                done.append(where)
            except Exception as e:
                errors.append("%s：%s" % (where, e))
    return _ok({"done": done, "errors": errors})


TOOLS = {"panel_inspect": panel_inspect, "panel_set": panel_set}
