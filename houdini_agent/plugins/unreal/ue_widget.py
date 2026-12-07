# -*- coding: utf-8 -*-
"""UE 侧：UMG 控件蓝图的控件树（设计器）工具（游戏线程执行，依赖辅助插件的 HoudiniAgentWidgetLibrary）。

控件按名字寻址（同一蓝图里唯一）；批量编辑一次提交，任何一步失败整体撤回（控件树 + 图一起还原）；
每轮第一次改一个控件蓝图前留检查点；改完编译；能把编译后的控件按游戏分辨率渲染成截图给模型看。
事件逻辑（按钮点了做什么）在事件图里，用 ue_blueprint_edit 接：bind_event 只负责放出事件节点。
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time

import unreal

KEEP_CHECKPOINTS = 10
OUTLINE_VALUE = 90          # 概要里每个属性值最多显示多少字

_CHECKPOINTS = globals().get("_CHECKPOINTS") or {}   # 热重载时保留；蓝图路径 → [{"id", "turn", "time", "label", "graphs", "tree"}]

_NO_HELPER = ("UMG 工具需要 Houdini Agent 辅助插件 1.9 以上（ue_status 看是否已加载、版本多少）。"
              "由 Agent 用 ue_setup(action='launch') 打开工程会自动带上；用户自己打开的 UE 需征得同意后 install_helper 并重启。")

# 画布槽位的锚点预设：名字 → (min x, min y, max x, max y)，和设计器锚点菜单一致
ANCHORS = {
    "top_left": (0, 0, 0, 0), "top": (0.5, 0, 0.5, 0), "top_right": (1, 0, 1, 0),
    "left": (0, 0.5, 0, 0.5), "center": (0.5, 0.5, 0.5, 0.5), "right": (1, 0.5, 1, 0.5),
    "bottom_left": (0, 1, 0, 1), "bottom": (0.5, 1, 0.5, 1), "bottom_right": (1, 1, 1, 1),
    "top_stretch": (0, 0, 1, 0), "center_h_stretch": (0, 0.5, 1, 0.5), "bottom_stretch": (0, 1, 1, 1),
    "left_stretch": (0, 0, 0, 1), "center_v_stretch": (0.5, 0, 0.5, 1), "right_stretch": (1, 0, 1, 1),
    "fill": (0, 0, 1, 1),
}
_ALIGN_H = {"left": "HAlign_Left", "center": "HAlign_Center", "right": "HAlign_Right", "fill": "HAlign_Fill"}
_ALIGN_V = {"top": "VAlign_Top", "center": "VAlign_Center", "bottom": "VAlign_Bottom", "fill": "VAlign_Fill"}


def _ok(result, **extra):
    out = {"success": True, "result": result}
    out.update(extra)
    return out


def _err(msg):
    return {"success": False, "error": msg}


def _lib():
    return getattr(unreal, "HoudiniAgentWidgetLibrary", None)


def _graphs():
    return getattr(unreal, "HoudiniAgentBlueprintGraphLibrary", None)


def _last_error():
    try:
        return unreal.HoudiniAgentLandscapeLibrary.get_last_error() or "未知原因"
    except Exception:
        return "未知原因"


def _need(value, what):
    """C++ 返回空 / False 时带上原因抛出。"""
    if not value:
        raise ValueError("%s：%s" % (what, _last_error()))
    return value


def _blueprint(path):
    path = str(path or "").strip()
    if not path:
        return "需要 asset（控件蓝图路径，如 /Game/UI/WBP_MainMenu）"
    if not unreal.EditorAssetLibrary.does_asset_exist(path):
        return "找不到资产 %s（新建用 ue_widget_edit create=true）" % path
    bp = unreal.load_asset(path)
    if not isinstance(bp, unreal.WidgetBlueprint):
        return "%s 是 %s，不是控件蓝图（Widget Blueprint）" % (path, bp.get_class().get_name() if bp else "?")
    return bp


def _class(name):
    name = str(name or "").strip()
    if not name:
        return unreal.UserWidget.static_class()
    if name.startswith("/"):
        cls = unreal.load_class(None, name)
        if cls is None:
            bp = unreal.load_asset(name.split(".")[0])
            cls = bp.generated_class() if isinstance(bp, unreal.Blueprint) else None
        return cls
    py = getattr(unreal, name, None)
    if py is not None and hasattr(py, "static_class"):
        return py.static_class()
    for pkg in ("UMG", "CommonUI", "Engine"):
        cls = unreal.load_class(None, "/Script/%s.%s" % (pkg, name))
        if cls is not None:
            return cls
    return None


def _create(path, parent):
    """新建控件蓝图（父类默认 UserWidget）；已存在就直接用。"""
    path = str(path or "").strip().split(".")[0]
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        return _blueprint(path)
    if not path.startswith("/Game/"):
        return "新建的控件蓝图要放在 /Game/ 下"
    cls = _class(parent)
    if cls is None or not unreal.MathLibrary.class_is_child_of(cls, unreal.UserWidget.static_class()):
        return "父类 %s 不是 UserWidget 的子类" % parent
    factory = unreal.WidgetBlueprintFactory()
    factory.set_editor_property("parent_class", cls)
    folder, name = path.rsplit("/", 1)
    bp = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.WidgetBlueprint, factory)
    if not isinstance(bp, unreal.WidgetBlueprint):
        return "新建控件蓝图 %s 失败" % path
    return bp


# ─────────────────────────── 读 ───────────────────────────

_ZEROS = re.compile(r"(\d)\.(\d*?)0+(?!\d)")


def _tidy(value):
    """0.500000 → 0.5，12.000000 → 12。"""
    return _ZEROS.sub(lambda m: m.group(1) + ("." + m.group(2) if m.group(2) else ""), str(value))


def _short(value):
    value = _tidy(value)
    return value if len(value) <= OUTLINE_VALUE else value[:OUTLINE_VALUE] + "…"


def _outline(node, depth=0, lines=None):
    """一行一个控件：缩进表示层级；名字、类、是否变量、改过的属性、槽位设置。"""
    lines = [] if lines is None else lines
    head = "%s%s (%s%s)" % ("  " * depth, node["name"], node["class"], ", var" if node.get("variable") else "")
    parts = ["%s=%s" % (k, _short(v)) for k, v in (node.get("props") or {}).items()]
    slot = node.get("slot") or {}
    if slot:
        parts.append("slot: " + ", ".join("%s=%s" % (k, _short(v)) for k, v in slot.items()))
    lines.append(head + (" | " + "; ".join(parts) if parts else ""))
    for child in node.get("children") or []:
        _outline(child, depth + 1, lines)
    return lines


def _tree(bp):
    data = json.loads(_need(_lib().describe_widget_tree(bp), "读控件树失败"))
    out = {"asset": bp.get_path_name().split(".")[0], "parent_class": data.get("parent_class"),
           "widget_count": data.get("widget_count", 0)}
    root = data.get("root")
    out["tree"] = _outline(root) if root else []
    if not root:
        out["note"] = "控件树是空的：先 add 一个根面板（通常是 CanvasPanel，或 Overlay / VerticalBox）"
    if data.get("bound_events"):
        out["bound_events"] = ["%s.%s → 节点 %s（%s）" % (e["widget"], e["event"], e["node"], e["graph"])
                               for e in data["bound_events"]]
    if data.get("animations"):
        out["animations"] = data["animations"]
    return out


def _compile(bp):
    return json.loads(_graphs().compile_report(bp) or "{}")


def _capture(bp, width, height):
    rep = _compile(bp)
    if not rep.get("ok"):
        raise ValueError("控件蓝图编译不过，没法渲染：%s" % "; ".join(
            m.get("text", "") for m in rep.get("messages") or [] if m.get("severity") == "error")[:600])
    path = os.path.join(tempfile.gettempdir(), "hagent_ue_widget_%d.png" % int(time.time() * 1000))
    _need(_lib().capture_widget(bp, path, int(width), int(height)), "渲染控件失败")
    return path


def widget_tree(args, stop):
    """看控件蓝图：控件树概要；widget=名字 看一个控件的全部属性、槽位属性和事件；capture=true 渲染截图。"""
    lib = _lib()
    if lib is None or _graphs() is None:
        return _err(_NO_HELPER)
    bp = _blueprint(args.get("asset"))
    if isinstance(bp, str):
        return _err(bp)
    name = str(args.get("widget") or "").strip()
    try:
        if name:
            d = json.loads(_need(lib.describe_widget(bp, name), "读控件失败"))
            filt = str(args.get("filter") or "").lower()

            def rows(items):
                out = {}
                for p in items or []:
                    if filt and filt not in p["name"].lower() and filt not in (p.get("category") or "").lower():
                        continue
                    out[p["name"]] = "%s = %s%s" % (p["type"], _tidy(p["value"]), "  (改过)" if p.get("changed") else "")
                return out
            res = {"name": d["name"], "class": d["class"], "parent": d.get("parent"), "variable": d.get("variable"),
                   "properties": rows(d.get("properties")), "slot_class": d.get("slot_class", ""),
                   "slot_properties": rows(d.get("slot_properties")),
                   "events": [e["event"] + (" → 已绑定，节点 %s" % e["node"] if e.get("node") else "") for e in d.get("events") or []]}
            if "children" in d:
                res["children"] = d["children"]
            return _ok(res)
        res = _tree(bp)
        if args.get("capture"):
            w, h = int(args.get("width") or 1920), int(args.get("height") or 1080)
            path = _capture(bp, w, h)
            return {"success": True, "result": res, "_await_file": path,
                    "_image_note": "[UMG widget rendered at %dx%d — check layout visually]" % (w, h)}
        return _ok(res)
    except ValueError as e:
        return _err(str(e))


# ─────────────────────────── 值 ───────────────────────────

def _fields(text):
    """'(Left=1,Top=2,...)' / '(Minimum=(X=0,Y=0),...)' 的第一层字段名。"""
    text = (text or "").strip()
    if not (text.startswith("(") and text.endswith(")")):
        return []
    keys, depth, token = [], 0, ""
    for ch in text[1:-1]:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0:
            if ch == "=":
                keys.append(token.split(",")[-1].strip())
                token = ""
            else:
                token += ch
    return keys


def _hex(value):
    s = str(value).strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}([0-9a-fA-F]{2})?", s):
        return None
    vals = [int(s[i:i + 2], 16) / 255.0 for i in range(0, len(s), 2)]
    # 十六进制按 sRGB 写的（和取色器一致），UE 的 LinearColor 要线性值
    lin = [(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) for c in vals[:3]]
    return lin + [vals[3] if len(vals) > 3 else 1.0]


def _num(v):
    return ("%.6f" % v).rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def _text(value, current=""):
    """Python 值 → UE 文本形式。按属性当前值的结构（有哪些字段）理解列表、数字和颜色。"""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)) and not current.startswith("("):
        return _num(value)
    keys = _fields(current)
    if "SpecifiedColor" in keys:                 # FSlateColor
        inner = _text(value, "(R=0,G=0,B=0,A=1)")
        return "(SpecifiedColor=%s,ColorUseRule=UseColor_Specified)" % inner
    if isinstance(value, str):
        rgba = _hex(value) if keys[:3] == ["R", "G", "B"] else None
        if rgba:
            return "(R=%s,G=%s,B=%s,A=%s)" % tuple(_num(round(c, 6)) for c in rgba)
        return value
    if isinstance(value, dict):
        return "(" + ",".join("%s=%s" % (k, _text(v)) for k, v in value.items()) + ")"
    if isinstance(value, (int, float)) and keys == ["Left", "Top", "Right", "Bottom"]:
        return "(Left=%s,Top=%s,Right=%s,Bottom=%s)" % ((_num(value),) * 4)
    if isinstance(value, (list, tuple)):
        vals = list(value)
        if keys == ["Left", "Top", "Right", "Bottom"] and len(vals) == 2:     # [水平, 竖直]
            vals = [vals[0], vals[1], vals[0], vals[1]]
        if keys[:3] == ["R", "G", "B"] and len(vals) == 3:
            vals.append(1.0)
        if keys and len(vals) == len(keys):
            return "(" + ",".join("%s=%s" % (k, _text(v)) for k, v in zip(keys, vals)) + ")"
        if not keys:
            return "(" + ",".join(_text(v) for v in vals) + ")"
        raise ValueError("给了 %d 个数，但这个属性的字段是 %s" % (len(vals), ", ".join(keys)))
    return _num(value) if isinstance(value, (int, float)) else str(value)


def _set(bp, widget, path, value):
    lib = _lib()
    text = _text(value, lib.get_widget_property(bp, widget, path) or "")
    if not lib.set_widget_property(bp, widget, path, text):
        raise ValueError("%s.%s = %s：%s" % (widget, path, text, _last_error()))
    return text


def _margin(cur):
    m = dict((k, float(v)) for k, v in re.findall(r"(Left|Top|Right|Bottom)=(-?[\d.eE+-]+)", cur or ""))
    return [m.get("Left", 0.0), m.get("Top", 0.0), m.get("Right", 0.0), m.get("Bottom", 0.0)]


def _slot_class(bp, widget):
    d = json.loads(_need(_lib().describe_widget(bp, widget), "读控件失败"))
    return d.get("slot_class", "")


def _layout(bp, widget, op):
    """按槽位类型摆放：画布槽位用锚点 / 位置 / 尺寸 / 对齐；盒子类槽位用对齐 / 内边距 / 尺寸规则。"""
    slot = _slot_class(bp, widget)
    if not slot:
        raise ValueError("%s 是根控件，没有槽位（根控件铺满整个控件）" % widget)
    done = {}
    if slot == "CanvasPanelSlot":
        anchor = op.get("anchor")
        if anchor is not None:
            a = ANCHORS.get(str(anchor).lower()) if isinstance(anchor, str) else tuple(anchor)
            if not a or len(a) != 4:
                raise ValueError("anchor 是预设名（%s）或 [minX, minY, maxX, maxY]" % " / ".join(ANCHORS))
            done["anchors"] = _set(bp, widget, "Slot.LayoutData.Anchors",
                                   "(Minimum=(X=%s,Y=%s),Maximum=(X=%s,Y=%s))" % tuple(_num(float(v)) for v in a))
            if op.get("alignment") is None and a[0] == a[2] and a[1] == a[3]:
                op = dict(op, alignment=[a[0], a[1]])          # 点锚点：控件的对齐点跟锚点一致，position 就是离锚点的偏移
        else:
            mm = re.findall(r"X=(-?[\d.]+),Y=(-?[\d.]+)", _lib().get_widget_property(bp, widget, "Slot.LayoutData.Anchors"))
            a = (float(mm[0][0]), float(mm[0][1]), float(mm[1][0]), float(mm[1][1])) if len(mm) == 2 else (0, 0, 0, 0)
        off = _margin(_lib().get_widget_property(bp, widget, "Slot.LayoutData.Offsets"))
        pos, size, margin = op.get("position"), op.get("size"), op.get("margin")
        if isinstance(margin, (int, float)):
            margin = [margin] * 4
        for axis in (0, 1):                     # 0 = 水平（Left / Right），1 = 竖直（Top / Bottom）
            stretched = a[axis] != a[axis + 2]
            if stretched:
                if margin is not None:
                    off[axis], off[axis + 2] = float(margin[axis]), float(margin[axis + 2])
            else:
                if pos is not None:
                    off[axis] = float(pos[axis])
                if size is not None:
                    off[axis + 2] = float(size[axis])
        if pos is not None or size is not None or margin is not None:
            done["offsets"] = _set(bp, widget, "Slot.LayoutData.Offsets",
                                   "(Left=%s,Top=%s,Right=%s,Bottom=%s)" % tuple(_num(v) for v in off))
        if op.get("alignment") is not None:
            al = op["alignment"]
            done["alignment"] = _set(bp, widget, "Slot.LayoutData.Alignment", "(X=%s,Y=%s)" % (_num(float(al[0])), _num(float(al[1]))))
        if op.get("auto_size") is not None:
            done["auto_size"] = _set(bp, widget, "Slot.bAutoSize", bool(op["auto_size"]))
        if op.get("z_order") is not None:
            done["z_order"] = _set(bp, widget, "Slot.ZOrder", int(op["z_order"]))
    else:
        if op.get("padding") is not None:
            done["padding"] = _set(bp, widget, "Slot.Padding", op["padding"])
        for key, table, prop in (("h_align", _ALIGN_H, "Slot.HorizontalAlignment"), ("v_align", _ALIGN_V, "Slot.VerticalAlignment")):
            if op.get(key) is not None:
                v = table.get(str(op[key]).lower())
                if not v:
                    raise ValueError("%s 只能是 %s" % (key, " / ".join(table)))
                done[key] = _set(bp, widget, prop, v)
        fill = op.get("fill")
        if fill is not None:
            rule = "(Value=1,SizeRule=Automatic)" if fill in (False, 0, "auto") else "(Value=%s,SizeRule=Fill)" % _num(float(1 if fill is True else fill))
            done["size_rule"] = _set(bp, widget, "Slot.Size", rule)
        for k in ("anchor", "position", "size", "margin", "alignment", "auto_size", "z_order"):
            if op.get(k) is not None:
                raise ValueError("%s 的槽位是 %s，%s 只对画布（CanvasPanel）里的控件有效；这类槽位用 padding / h_align / v_align / fill"
                                 % (widget, slot, k))
    if not done:
        raise ValueError("layout 没给要改的东西")
    return done


# ─────────────────────────── 写 ───────────────────────────

def _uses(package, target, seen=None):
    """package 是否（直接或间接）引用 target 包：嵌套控件蓝图时防止 A 套 B、B 又套 A。"""
    seen = set() if seen is None else seen
    reg = unreal.AssetRegistryHelpers.get_asset_registry()
    opts = unreal.AssetRegistryDependencyOptions(include_soft_package_references=False, include_hard_package_references=True,
                                                 include_searchable_names=False, include_soft_management_references=False,
                                                 include_hard_management_references=False)
    for dep in reg.get_dependencies(package, opts) or []:
        dep = str(dep)
        if dep == target:
            return True
        if dep.startswith("/Game/") and dep not in seen:
            seen.add(dep)
            if _uses(dep, target, seen):
                return True
    return False


def _apply(bp, op, made):
    lib = _lib()
    kind = str(op.get("op") or "").lower()
    w = str(op.get("widget") or "").strip()
    if kind in ("add", "wrap") and str(op.get("class") or "").startswith("/"):
        nested = str(op["class"]).split(".")[0]
        own = bp.get_path_name().split(".")[0]
        if nested != own and _uses(nested, own):
            raise ValueError("%s 里已经（直接或间接）包含 %s，再把它放进来会循环嵌套" % (nested, own))
    if kind == "add":
        name = _need(lib.add_widget(bp, str(op.get("class") or ""), str(op.get("name") or ""),
                                    str(op.get("parent") or ""), int(op.get("index", -1))), "加控件失败")
        made.append(name)
        res = {"op": "add", "widget": name}
        if op.get("props"):
            res["props"] = {p: _set(bp, name, p, v) for p, v in op["props"].items()}
        if op.get("layout"):
            res["layout"] = _layout(bp, name, dict(op["layout"]))
        if op.get("variable") is not None:
            _set(bp, name, "bIsVariable", bool(op["variable"]))
        return res
    if not w:
        raise ValueError("需要 widget（控件名）")
    if kind == "remove":
        _need(lib.remove_widget(bp, w), "删控件失败")
        return {"op": "remove", "widget": w}
    if kind == "move":
        _need(lib.move_widget(bp, w, str(op.get("parent") or ""), int(op.get("index", -1))), "移动失败")
        return {"op": "move", "widget": w, "parent": op.get("parent")}
    if kind == "rename":
        to = str(op.get("to") or "").strip()
        _need(lib.rename_widget(bp, w, to), "改名失败")
        return {"op": "rename", "widget": w, "to": to}
    if kind == "set":
        props = op.get("props") or {}
        if not props:
            raise ValueError("set 需要 props {属性路径: 值}")
        return {"op": "set", "widget": w, "props": {p: _set(bp, w, p, v) for p, v in props.items()}}
    if kind == "layout":
        return {"op": "layout", "widget": w, "layout": _layout(bp, w, op)}
    if kind == "variable":
        return {"op": "variable", "widget": w, "value": _set(bp, w, "bIsVariable", bool(op.get("value", True)))}
    if kind == "wrap":
        d = json.loads(_need(lib.describe_widget(bp, w), "读控件失败"))
        parent = d.get("parent") or ""
        if not parent:
            raise ValueError("%s 是根控件，不能包裹；先 add 新根之外的结构，或删掉重建" % w)
        siblings = json.loads(lib.describe_widget(bp, parent)).get("children") or []
        idx = siblings.index(w) if w in siblings else -1
        box = _need(lib.add_widget(bp, str(op.get("class") or ""), str(op.get("name") or ""), parent, idx), "加外层控件失败")
        made.append(box)
        _need(lib.move_widget(bp, w, box, -1), "移进外层控件失败")
        return {"op": "wrap", "widget": w, "into": box}
    if kind == "bind_event":
        ev = str(op.get("event") or "").strip()
        node = _need(lib.bind_event(bp, w, ev), "绑定事件失败")
        return {"op": "bind_event", "widget": w, "event": ev, "node": node,
                "wire": "在 ue_blueprint_edit（graph=EventGraph）里从 '%s.then' 往后接" % node}
    raise ValueError("不认识的操作 %s（add / remove / move / rename / set / layout / variable / wrap / bind_event）" % kind)


def _checkpoint(bp, turn, label, graphs=None, tree=None):
    key = bp.get_path_name()
    items = _CHECKPOINTS.setdefault(key, [])
    if turn and any(c["turn"] == turn for c in items):
        return None
    graphs = graphs or _graphs().snapshot_graphs(bp)
    tree = tree or _lib().snapshot_widget_tree(bp)
    if not tree:
        return None
    cid = "%s-%d" % (time.strftime("%H%M%S"), len(items) + 1)
    items.append({"id": cid, "turn": turn, "time": time.time(), "label": label, "graphs": graphs, "tree": tree})
    for old in items[:-KEEP_CHECKPOINTS]:
        _lib().release_widget_snapshot(old["tree"])
    del items[:-KEEP_CHECKPOINTS]
    return cid


def _restore(bp, graphs, tree):
    ok = _lib().restore_widget_tree(bp, tree)
    if ok and graphs:
        ok = _graphs().restore_graphs(bp, graphs)
    return ok


def widget_edit(args, stop):
    """一次提交一批控件树操作；任何一步失败整体撤回。改完编译；capture=true 附渲染截图；save=true 且编译通过时保存。"""
    lib = _lib()
    if lib is None or _graphs() is None:
        return _err(_NO_HELPER)
    created = False
    if args.get("create"):
        existed = unreal.EditorAssetLibrary.does_asset_exist(str(args.get("asset") or "").split(".")[0])
        bp = _create(args.get("asset"), args.get("parent_class"))
        created = not existed and not isinstance(bp, str)
    else:
        bp = _blueprint(args.get("asset"))
    if isinstance(bp, str):
        return _err(bp)
    path = bp.get_path_name()
    if path.startswith("/Engine/") or path.startswith("/Script/"):
        return _err("%s 是引擎自带资产，不改" % path)
    ops = list(args.get("ops") or [])
    if not ops and not created and not args.get("save") and not args.get("capture"):
        return _err("需要 ops（操作列表）")
    tree = lib.snapshot_widget_tree(bp)
    graphs = _graphs().snapshot_graphs(bp)
    if not tree:
        return _err("拍快照失败：%s" % _last_error())
    done, made = [], []

    def rollback():
        if not _restore(bp, graphs, tree):
            return "（撤回也失败了：%s，用 ue_widget_restore 回到检查点）" % _last_error()
        _compile(bp)
        return ""

    for i, op in enumerate(ops):
        if stop.is_set():
            msg = "用户停止：本次的 %d 个操作已全部撤回%s" % (len(ops), rollback())
            lib.release_widget_snapshot(tree)
            return _err(msg)
        try:
            done.append(_apply(bp, op, made))
        except Exception as e:
            msg = "第 %d 个操作（%s）失败：%s。本次全部撤回，控件蓝图没有变化%s" % (i + 1, op.get("op"), e, rollback())
            lib.release_widget_snapshot(tree)
            return _err(msg)
    cid = None if created else _checkpoint(bp, str(args.get("_turn") or ""), "ue_widget_edit 之前", graphs, tree)
    if not cid:
        lib.release_widget_snapshot(tree)
    rep = _compile(bp)
    out = {"applied": done, "compiled": bool(rep.get("ok"))}
    if created:
        out["created_asset"] = path.split(".")[0]
    errors = [m["text"] for m in rep.get("messages") or [] if m.get("severity") == "error"]
    if errors:
        out["compile_errors"] = errors[:20]
    if rep.get("nodes"):
        out["node_messages"] = rep["nodes"][:20]
    out.update({k: v for k, v in _tree(bp).items() if k in ("tree", "bound_events", "note")})
    if cid:
        out["checkpoint"] = cid
    out["saved"] = False
    if args.get("save"):
        if rep.get("ok"):
            out["saved"] = bool(unreal.EditorAssetLibrary.save_loaded_asset(bp, False))
        else:
            out["note"] = "有编译错误，没有保存"
    if args.get("capture") and rep.get("ok"):
        w, h = int(args.get("width") or 1920), int(args.get("height") or 1080)
        try:
            return {"success": True, "result": out, "_await_file": _capture(bp, w, h),
                    "_image_note": "[UMG widget rendered at %dx%d after the edit — check layout visually]" % (w, h)}
        except ValueError as e:
            out["capture_error"] = str(e)
    return _ok(out)


def widget_restore(args, stop):
    """列出 / 回滚控件蓝图的检查点（控件树 + 图）。回滚前把当前状态再存一个检查点。"""
    lib = _lib()
    if lib is None or _graphs() is None:
        return _err(_NO_HELPER)
    bp = _blueprint(args.get("asset"))
    if isinstance(bp, str):
        return _err(bp)
    items = _CHECKPOINTS.get(bp.get_path_name()) or []
    cid = str(args.get("checkpoint") or "").strip()
    if not cid:
        return _ok({"asset": bp.get_path_name().split(".")[0], "checkpoints": [
            {"id": c["id"], "label": c["label"], "age_s": int(time.time() - c["time"])} for c in reversed(items)],
            "note": "检查点在 UE 内存里，UE 重启后清空；含控件树和图，不含动画"})
    target = next((c for c in items if c["id"] == cid), None)
    if target is None:
        return _err("没有检查点 %s（不传 checkpoint 列出全部）" % cid)
    keep = _checkpoint(bp, "", "回滚到 %s 之前" % cid)
    if not _restore(bp, target["graphs"], target["tree"]):
        return _err("回滚失败：%s" % _last_error())
    rep = _compile(bp)
    out = {"asset": bp.get_path_name().split(".")[0], "restored": cid, "compiled": bool(rep.get("ok")), "saved": False,
           "tree": _tree(bp)["tree"], "note": "已回滚但没有保存；确认后用 ue_save 或 ue_widget_edit(save=true) 保存"}
    if keep:
        out["undo_checkpoint"] = keep
    return _ok(out)


TOOLS = {"widget_tree": widget_tree, "widget_edit": widget_edit, "widget_restore": widget_restore}
