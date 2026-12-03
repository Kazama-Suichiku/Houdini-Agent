# -*- coding: utf-8 -*-
"""场景面板工具：list_scene_panels / get_scene_panel / save_scene_panel / delete_scene_panel。

面板定义存在当前 .hip 里（core/scene_panels）；这里负责经 app_exec 读写 Houdini，并通知界面 / 同步检查。
ctx 额外可选成员：ctx.app_scene_panels_changed(spec, updated_id)（界面刷新 + 记下本轮已更新的面板）。
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from houdini_agent.core import scene_panels as sp
from houdini_agent.core.app_tools.checkpoints import args_prelude

_PANEL_SCHEMA = {
    "type": "object",
    "description": "面板定义",
    "properties": {
        "id": {"type": "string", "description": "面板 id（英文小写）；与已有面板相同 = 更新它。省略时由 title 生成"},
        "title": {"type": "string", "description": "给用户看的面板名，如「森林地形」"},
        "description": {"type": "string", "description": "一两句话说明这个面板控制什么"},
        "scope": {"type": "array", "items": {"type": "string"},
                  "description": "面板负责的网络路径（如 /obj/terrain）；省略时取控件节点的公共父网络"},
        "groups": {"type": "array", "items": {"type": "object", "properties": {
            "title": {"type": "string", "description": "分组名，按用途，如「地形形状」「植被」"},
            "controls": {"type": "array", "items": {"type": "object", "properties": {
                "id": {"type": "string", "description": "控件 id（省略则自动生成；预设用它引用控件）"},
                "label": {"type": "string", "description": "给用户看的名字，大白话，如「山的高度」"},
                "help": {"type": "string", "description": "一句话说明调大 / 调小会怎样"},
                "node": {"type": "string", "description": "节点完整路径"},
                "parm": {"type": "string", "description": "参数名；向量 / 颜色写参数组名（如 t、scale、color）"},
                "type": {"type": "string", "enum": list(sp.CONTROL_TYPES),
                         "description": "通常留 auto（按参数自动判断）；button = 按下 HDA / 节点上的按钮参数"},
                "min": {"type": "number", "description": "滑块下限（只给合理区间，避免用户把场景调崩）"},
                "max": {"type": "number", "description": "滑块上限"},
                "step": {"type": "number"},
            }, "required": ["label", "node", "parm"]}},
        }, "required": ["title", "controls"]}},
        "presets": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string", "description": "预设名，如「稀疏」「茂密」「黄昏」"},
            "values": {"type": "object", "description": "{控件 id: 值}"},
        }, "required": ["name", "values"]}},
    },
    "required": ["title", "groups"],
}


def _fn(name, desc, props=None, required=None):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props or {}, "required": required or []}}}


TOOLS = [
    _fn("list_scene_panels",
        "列出当前场景（.hip）里的场景面板及每个面板的控件数、失效绑定。场景面板是用户操控场景的主要方式。"),
    _fn("get_scene_panel",
        "读取一个场景面板的完整定义，以及每个控件当前绑定是否有效、参数类型 / 范围 / 当前值。改面板前先读。",
        {"panel": {"type": "string", "description": "面板 id 或标题"}}, ["panel"]),
    _fn("save_scene_panel",
        "新建或整体替换一个场景面板（id 相同 = 替换），定义存进当前 .hip。先 run_skill('scene-panel') 看设计规范。"
        "每个控件的节点和参数都必须存在，否则整个保存被拒并列出问题。保存后记得保存 .hip。",
        {"panel": _PANEL_SCHEMA}, ["panel"]),
    _fn("delete_scene_panel", "删除当前场景里的一个场景面板。",
        {"panel": {"type": "string", "description": "面板 id 或标题"}}, ["panel"]),
]
READONLY = {"list_scene_panels", "get_scene_panel"}
CONFIRM = {"save_scene_panel", "delete_scene_panel"}
DEFERRED: set = set()


# ─────────────────────────── Houdini 读写（controller 也用） ───────────────────────────

def _hpy(ctx, code: str, undo_label: str = "") -> Dict[str, Any]:
    fn = getattr(ctx, "app_houdini_python", None)
    if fn is None:
        return {"success": False, "error": "当前环境不支持 Houdini 执行"}
    res = fn(code, timeout=30, undo_label=undo_label) if undo_label else fn(code, timeout=30)
    if not isinstance(res, dict):
        return {"success": False, "error": "Houdini 返回异常"}
    if res.get("success") and isinstance(res.get("value"), dict) and res["value"].get("error"):
        return {"success": False, "error": str(res["value"]["error"])}
    return res


def _first_line(res: dict) -> str:
    e = str(res.get("error") or "执行失败").strip()
    return (e.splitlines()[0] if e else e)[:600]


def load_spec(ctx) -> Tuple[Optional[dict], str, str]:
    """(spec, hip, error)。没有连接 Houdini 时 spec 为 None。"""
    res = _hpy(ctx, sp.LOAD_CODE)
    if not res.get("success"):
        return None, "", _first_line(res)
    val = res.get("value") or {}
    return sp.parse_spec(val.get("spec")), str(val.get("hip") or ""), ""


def save_spec(ctx, spec: dict, label: str) -> str:
    res = _hpy(ctx, args_prelude({"spec": spec}) + sp.SAVE_CODE, undo_label="Houdini Agent: " + label)
    return "" if res.get("success") else _first_line(res)


def inspect(ctx, controls: List[dict]) -> Tuple[Dict[str, dict], str]:
    if not controls:
        return {}, ""
    res = _hpy(ctx, args_prelude({"controls": [{"id": c["id"], "node": c["node"], "parm": c["parm"]} for c in controls]})
               + sp.INSPECT_CODE)
    if not res.get("success"):
        return {}, _first_line(res)
    return (res.get("value") or {}).get("controls") or {}, ""


def set_values(ctx, sets: List[dict], label: str) -> Tuple[List[str], List[str]]:
    res = _hpy(ctx, args_prelude({"sets": sets}) + sp.SET_CODE, undo_label="Houdini Agent: " + label)
    if not res.get("success"):
        return [], [_first_line(res)]
    val = res.get("value") or {}
    return list(val.get("done") or []), list(val.get("errors") or [])


def _notify(ctx, spec: dict, updated_id: str = "") -> None:
    fn = getattr(ctx, "app_scene_panels_changed", None)
    if fn:
        try:
            fn(spec, updated_id)
        except Exception as e:
            print("[scene_panels] notify failed:", e)


# ─────────────────────────── 工具实现 ───────────────────────────

def _no_scene(err: str) -> dict:
    return {"success": False, "error": "读不到当前场景的面板（%s）。先确认已连接 Houdini。" % err}


def _list(ctx, kw) -> dict:
    spec, hip, err = load_spec(ctx)
    if spec is None:
        return _no_scene(err)
    panels = spec["panels"]
    if not panels:
        return {"success": True, "result": "当前场景（%s）还没有场景面板。搭好用户会想调的设置后，用 save_scene_panel 做一个"
                                           "（先 run_skill('scene-panel')）。" % (hip or "未保存的场景")}
    status, _ = inspect(ctx, [c for p in panels for c in sp.controls_of(p)])
    return {"success": True, "result": sp.summary_text(spec, status)}


def _fmt_control(c: dict, st: dict) -> str:
    head = "  - [%s] %s → %s.%s" % (c["id"], c["label"], c["node"], c["parm"])
    if not st.get("ok", True):
        return head + "  ✗ 失效：%s" % st.get("reason", "")
    bits = [st.get("kind", "?")]
    if st.get("driven"):
        bits.append("只读：%s（%s）——面板改不了，要改就绑定驱动它的参数" % (
            "表达式驱动" if st["driven"] == "expression" else "关键帧动画", st.get("driven_note", "")))
    if "value" in st:
        bits.append("当前=%s" % json.dumps(st["value"], ensure_ascii=False))
    lo, hi = c.get("min", st.get("min")), c.get("max", st.get("max"))
    if st.get("kind") in ("float", "int", "vector", "color") and lo is not None:
        bits.append("范围 %s..%s" % (lo, hi))
    if st.get("kind") == "menu":
        bits.append("选项 %s" % ", ".join(map(str, (st.get("items") or [])[:12])))
    return head + "  (" + "，".join(bits) + ")" + (("  说明：" + c["help"]) if c.get("help") else "")


def _get(ctx, kw) -> dict:
    spec, hip, err = load_spec(ctx)
    if spec is None:
        return _no_scene(err)
    p = sp.find_panel(spec, kw.get("panel"))
    if p is None:
        return {"success": False, "error": "没有面板 %s（现有：%s）" % (
            kw.get("panel"), ", ".join("%s(%s)" % (x["title"], x["id"]) for x in spec["panels"]) or "无")}
    status, ierr = inspect(ctx, sp.controls_of(p))
    lines = ["《%s》 id=%s  覆盖 %s" % (p["title"], p["id"], ", ".join(p.get("scope") or []))]
    if p.get("description"):
        lines.append(p["description"])
    for g in p["groups"]:
        lines.append("■ " + g["title"])
        lines.extend(_fmt_control(c, status.get(c["id"]) or {}) for c in g["controls"])
    if p.get("presets"):
        lines.append("预设：" + "；".join("%s %s" % (x["name"], json.dumps(x["values"], ensure_ascii=False)) for x in p["presets"]))
    if ierr:
        lines.append("（核对绑定失败：%s）" % ierr)
    lines.append("\n完整定义（改动后整体传给 save_scene_panel）：\n" + json.dumps(p, ensure_ascii=False))
    return {"success": True, "result": "\n".join(lines)}


def _save(ctx, kw) -> dict:
    panel = kw.get("panel")
    if isinstance(panel, str):
        try:
            panel = json.loads(panel)
        except ValueError:
            return {"success": False, "error": "panel 要是对象（JSON）"}
    norm, problems = sp.normalize_panel(panel)
    if norm is None:
        return {"success": False, "error": "面板定义有问题，没有保存：\n- " + "\n- ".join(problems)}
    spec, hip, err = load_spec(ctx)
    if spec is None:
        return _no_scene(err)
    status, ierr = inspect(ctx, sp.controls_of(norm))
    if ierr:
        return {"success": False, "error": "核对绑定失败：" + ierr}
    bad = [c for c in sp.controls_of(norm) if not (status.get(c["id"]) or {}).get("ok")]
    if bad:
        return {"success": False, "error": "这些控件的绑定无效，没有保存：\n" + "\n".join(
            "- %s → %s.%s：%s" % (c["label"], c["node"], c["parm"], (status.get(c["id"]) or {}).get("reason", "无效"))
            for c in bad)}
    ramps = [c["label"] for c in sp.controls_of(norm) if (status.get(c["id"]) or {}).get("kind") in ("ramp", "other")]
    old = sp.find_panel(spec, norm["id"])
    spec["panels"] = [p for p in spec["panels"] if p.get("id") != norm["id"]]
    spec["panels"].append(norm)
    serr = save_spec(ctx, spec, "save scene panel")
    if serr:
        return {"success": False, "error": "写入场景失败：" + serr}
    _notify(ctx, spec, norm["id"])
    n = len(sp.controls_of(norm))
    msg = ("%s面板《%s》（%d 个控件），已存进当前场景的定义里。记得保存 .hip。\n"
           "在回复里原样附上这个链接，用户点一下就能打开面板调参数：%s\n"
           "（也可以点顶栏的滑块按钮或按 Ctrl+Shift+P 打开。）") % (
        "已更新" if old else "已新建", norm["title"], n, sp.panel_link(norm))
    if ramps:
        msg += "\n注意：%s 是 ramp / 特殊参数，面板上只显示、需在 Houdini 里编辑。" % "、".join(ramps)
    return {"success": True, "result": msg}


def _delete(ctx, kw) -> dict:
    spec, hip, err = load_spec(ctx)
    if spec is None:
        return _no_scene(err)
    p = sp.find_panel(spec, kw.get("panel"))
    if p is None:
        return {"success": False, "error": "没有面板 %s" % kw.get("panel")}
    spec["panels"] = [x for x in spec["panels"] if x is not p]
    serr = save_spec(ctx, spec, "delete scene panel")
    if serr:
        return {"success": False, "error": "写入场景失败：" + serr}
    _notify(ctx, spec, p["id"])
    return {"success": True, "result": "已删除面板《%s》。记得保存 .hip。" % p["title"]}


_HANDLERS = {"list_scene_panels": _list, "get_scene_panel": _get, "save_scene_panel": _save,
             "delete_scene_panel": _delete}


def handle(ctx, name: str, kw: dict) -> Optional[dict]:
    fn = _HANDLERS.get(name)
    return fn(ctx, kw or {}) if fn else None
