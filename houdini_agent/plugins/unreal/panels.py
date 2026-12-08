# -*- coding: utf-8 -*-
"""App 侧：UE 场景面板的存储、读写与 Agent 工具（ue_list_panels / ue_get_panel / ue_save_panel / ue_delete_panel）。

面板定义存在工程的 Config/HoudiniAgent/ScenePanels.json（跟着工程走，能进版本管理）。格式与 Houdini 面板相同
（core/scene_panels），另有 level 字段：绑了 actor 的面板属于保存时的关卡，只在这个关卡打开时显示；
只绑资产（材质实例、材质参数集、Niagara 系统）的面板 level 为空，整个工程都显示。
绑定的解析和读写在 UE 里做（ue_panels.panel_inspect / panel_set）。

load_spec / save_spec / inspect / set_values 与 core/app_tools/scene_panel_tools 的同名函数同签名，
场景面板的界面逻辑（scene_panel_mixin）按 app 换用这一组。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from houdini_agent.core import scene_panels as sp

APP = "unreal"
_REL = ("Config", "HoudiniAgent", "ScenePanels.json")
NOT_CONNECTED = "没有连着的 UE 编辑器"
OLD_BRIDGE = "这个 UE 编辑器启动时加载的是旧版 Bridge，没有场景面板功能。请重启 UE 后再用"


def _client():
    from houdini_agent.plugins.unreal import client
    return client


def active_project() -> str:
    act = next((b for b in _client().discover() if b.get("active")), None)
    return str((act or {}).get("project") or "")


def spec_file(project: str) -> Path:
    return Path(project).parent.joinpath(*_REL)


def read_file(project: str) -> dict:
    f = spec_file(project)
    try:
        return sp.parse_spec(f.read_text(encoding="utf-8")) if f.is_file() else sp.empty_spec()
    except OSError:
        return sp.empty_spec()


def write_file(project: str, spec: dict) -> None:
    f = spec_file(project)
    panels = [p for p in spec.get("panels") or [] if p.get("id")]
    if not panels:
        if f.is_file():
            f.unlink()
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": sp.SPEC_VERSION, "panels": panels}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(f)


def _call(name: str, args: dict, timeout: float = 30.0) -> dict:
    """在 UE 里执行；连不上 / 忙 / 旧 Bridge 时抛 RuntimeError（说明给用户 / 模型看）。"""
    c = _client()
    try:
        res = c.call(name, args, timeout=timeout)
    except LookupError:
        raise RuntimeError(NOT_CONNECTED)
    except c.BridgeBusyError:
        raise RuntimeError("UE 正忙（Agent 正在 UE 里执行操作，或编辑器在编译 / 导入），稍后再试")
    except c.BridgeNoReplyError:
        raise RuntimeError("UE 编辑器暂时没有回应")
    if not isinstance(res, dict):
        raise RuntimeError("UE 返回异常")
    if not res.get("success"):
        err = str(res.get("error") or "UE 执行失败")
        raise RuntimeError(OLD_BRIDGE if "没有工具 panel_" in err else err)
    return res.get("result") or {}


def _visible(p: dict, level: str) -> bool:
    return not p.get("level") or p.get("level") == level


# ─────────────────────────── 与 scene_panel_tools 同签名的一组 ───────────────────────────

def load_spec(ctx=None) -> Tuple[Optional[dict], str, str]:
    """(spec, 当前关卡, error)。spec["panels"] 只有当前关卡能用的面板，其余放在 spec["_hidden"]，save_spec 时原样写回。"""
    project = active_project()
    if not project:
        return None, "", NOT_CONNECTED
    try:
        level = str(_call("panel_inspect", {"controls": []}, timeout=10).get("level") or "")
    except RuntimeError as e:
        return None, "", str(e)
    full = read_file(project)
    spec = {"version": sp.SPEC_VERSION, "project": project,
            "panels": [p for p in full["panels"] if _visible(p, level)],
            "_hidden": [p for p in full["panels"] if not _visible(p, level)]}
    return spec, level, ""


def save_spec(ctx, spec: dict, label: str = "") -> str:
    project = str(spec.get("project") or "") or active_project()
    if not project:
        return NOT_CONNECTED
    try:
        write_file(project, {"panels": list(spec.get("_hidden") or []) + list(spec.get("panels") or [])})
    except OSError as e:
        return "写面板文件失败：%s" % e
    return ""


def inspect(ctx, controls: List[dict]) -> Tuple[Dict[str, dict], str]:
    if not controls:
        return {}, ""
    try:
        res = _call("panel_inspect", {"controls": [{"id": c["id"], "node": c["node"], "parm": c["parm"],
                                                    "type": c.get("type", "auto")} for c in controls]})
    except RuntimeError as e:
        return {}, str(e)
    return res.get("controls") or {}, ""


def set_values(ctx, sets: List[dict], label: str) -> Tuple[List[str], List[str]]:
    try:
        res = _call("panel_set", {"sets": sets, "label": label}, timeout=60)
    except RuntimeError as e:
        return [], [str(e)]
    return list(res.get("done") or []), list(res.get("errors") or [])


# ─────────────────────────── 给模型的文本 ───────────────────────────

def summary_text(spec: dict, level: str) -> str:
    """每轮附在用户消息后的 UE 面板概况（没有面板时为空）。"""
    panels = list(spec.get("panels") or [])
    if not panels:
        return ""
    lines = ["当前 UE 关卡（%s）能用的场景面板——用户通过它们调参数（定义存在工程 Config/HoudiniAgent/ScenePanels.json）：" % (level or "?")]
    for p in panels:
        lines.append("- 《%s》(id=%s)%s，%d 个控件，链接 %s" % (
            p.get("title"), p.get("id"), "" if p.get("level") else "，整个工程通用", len(sp.controls_of(p)), sp.panel_link(p, APP)))
    lines.append("改了这些面板绑定的 actor / 资产（删掉、换掉、改结构）时，同一轮里用 ue_get_panel / ue_save_panel 保持面板同步；"
                 "让用户去调某个效果时，原样附上对应面板的链接。")
    return "\n".join(lines)


# ─────────────────────────── Agent 工具 ───────────────────────────

def _no_editor(err: str) -> dict:
    return {"success": False, "error": "读不到 UE 的场景面板（%s）。" % err}


def _fmt_control(c: dict, st: dict) -> str:
    head = "  - [%s] %s → %s · %s" % (c["id"], c["label"], st.get("target_name") or c["node"], c["parm"])
    if not st.get("ok", True):
        return head + "  ✗ 失效：%s" % st.get("reason", "")
    bits = [st.get("kind", "?")]
    if "value" in st:
        bits.append("当前=%s" % json.dumps(st["value"], ensure_ascii=False))
    if c.get("min") is not None:
        bits.append("范围 %s..%s" % (c.get("min"), c.get("max")))
    if st.get("kind") == "menu":
        bits.append("选项 %s" % ", ".join(map(str, (st.get("items") or [])[:12])))
    return head + "  (" + "，".join(bits) + ")" + (("  说明：" + c["help"]) if c.get("help") else "")


def _list(kw) -> dict:
    project = active_project()
    if not project:
        return _no_editor(NOT_CONNECTED)
    spec, level, err = load_spec()
    if spec is None:
        return _no_editor(err)
    if not spec["panels"] and not spec["_hidden"]:
        return {"success": True, "result": "这个工程还没有 UE 场景面板。把用户会想调的参数做成面板用 ue_save_panel"
                                           "（先 run_skill('ue-scene-panel')）。"}
    status, _ = inspect(None, [c for p in spec["panels"] for c in sp.controls_of(p)])
    lines = [summary_text(spec, level)] if spec["panels"] else ["当前关卡（%s）没有可用的面板。" % level]
    for p in spec["panels"]:
        bad = [c for c in sp.controls_of(p) if not (status.get(c["id"]) or {}).get("ok", True)]
        if bad:
            lines.append("《%s》有 %d 个失效控件：%s" % (p["title"], len(bad), "; ".join(
                "%s（%s）" % (c["label"], (status.get(c["id"]) or {}).get("reason", "")) for c in bad[:6])))
    if spec["_hidden"]:
        lines.append("其它关卡的面板：" + "；".join("《%s》(%s，关卡 %s)" % (p["title"], p["id"], p.get("level"))
                                               for p in spec["_hidden"]))
    return {"success": True, "result": "\n".join(lines)}


def _get(kw) -> dict:
    spec, level, err = load_spec()
    if spec is None:
        return _no_editor(err)
    p = sp.find_panel(spec, kw.get("panel"))
    if p is None:
        hidden = sp.find_panel({"panels": spec["_hidden"]}, kw.get("panel"))
        if hidden is not None:
            return {"success": False, "error": "面板《%s》属于关卡 %s，先打开那个关卡" % (hidden["title"], hidden.get("level"))}
        return {"success": False, "error": "没有面板 %s（当前关卡能用的：%s）" % (
            kw.get("panel"), ", ".join("%s(%s)" % (x["title"], x["id"]) for x in spec["panels"]) or "无")}
    status, ierr = inspect(None, sp.controls_of(p))
    lines = ["《%s》 id=%s  %s" % (p["title"], p["id"], "关卡 %s" % p["level"] if p.get("level") else "整个工程通用")]
    if p.get("description"):
        lines.append(p["description"])
    for g in p["groups"]:
        lines.append("■ " + g["title"])
        lines.extend(_fmt_control(c, status.get(c["id"]) or {}) for c in g["controls"])
    if p.get("presets"):
        lines.append("预设：" + "；".join("%s %s" % (x["name"], json.dumps(x["values"], ensure_ascii=False)) for x in p["presets"]))
    if ierr:
        lines.append("（核对绑定失败：%s）" % ierr)
    defn = {k: v for k, v in p.items() if k not in ("level", "scope")}
    lines.append("\n完整定义（改动后整体传给 ue_save_panel）：\n" + json.dumps(defn, ensure_ascii=False))
    return {"success": True, "result": "\n".join(lines)}


def save_panel(panel: Any) -> dict:
    if isinstance(panel, str):
        try:
            panel = json.loads(panel)
        except ValueError:
            return {"success": False, "error": "panel 要是对象（JSON）"}
    norm, problems = sp.normalize_panel(panel, app=APP)
    if norm is None:
        return {"success": False, "error": "面板定义有问题，没有保存：\n- " + "\n- ".join(problems)}
    spec, level, err = load_spec()
    if spec is None:
        return _no_editor(err)
    status, ierr = inspect(None, sp.controls_of(norm))
    if ierr:
        return {"success": False, "error": "核对绑定失败：" + ierr}
    bad = [c for c in sp.controls_of(norm) if not (status.get(c["id"]) or {}).get("ok")]
    if bad:
        return {"success": False, "error": "这些控件的绑定无效，没有保存：\n" + "\n".join(
            "- %s → %s · %s：%s" % (c["label"], c["node"], c["parm"], (status.get(c["id"]) or {}).get("reason", "无效"))
            for c in bad)}
    on_actor = False
    for c in sp.controls_of(norm):
        st = status[c["id"]]
        c["node"] = st.get("canonical") or c["node"]        # actor 存完整路径：改 label 不会失效
        on_actor = on_actor or st.get("target_kind") == "actor"
    norm["level"] = level if on_actor else ""
    others = [x for x in spec["_hidden"] if x.get("id") != norm["id"]]
    old = sp.find_panel(spec, norm["id"]) or sp.find_panel({"panels": spec["_hidden"]}, norm["id"])
    spec["panels"] = [x for x in spec["panels"] if x.get("id") != norm["id"]] + [norm]
    spec["_hidden"] = others
    serr = save_spec(None, spec)
    if serr:
        return {"success": False, "error": serr}
    others_note = [c["label"] for c in sp.controls_of(norm) if status[c["id"]].get("kind") == "other"]
    msg = ("%s面板《%s》（%d 个控件，%s），定义存在工程的 Config/HoudiniAgent/ScenePanels.json。\n"
           "在回复里原样附上这个链接，用户点一下就能打开面板调参数：%s\n"
           "面板里的改动直接写进 UE（每次一个撤销步骤），关卡 / 资产要保存才落盘。") % (
        "已更新" if old else "已新建", norm["title"], len(sp.controls_of(norm)),
        "属于关卡 %s" % level if on_actor else "整个工程通用", sp.panel_link(norm, APP))
    if others_note:
        msg += "\n注意：%s 是面板改不了的类型，只显示文字。" % "、".join(others_note)
    return {"success": True, "result": msg, "_panels_changed": True}


def _delete(kw) -> dict:
    spec, level, err = load_spec()
    if spec is None:
        return _no_editor(err)
    key = kw.get("panel")
    p = sp.find_panel(spec, key) or sp.find_panel({"panels": spec["_hidden"]}, key)
    if p is None:
        return {"success": False, "error": "没有面板 %s" % key}
    spec["panels"] = [x for x in spec["panels"] if x is not p]
    spec["_hidden"] = [x for x in spec["_hidden"] if x is not p]
    serr = save_spec(None, spec)
    if serr:
        return {"success": False, "error": serr}
    return {"success": True, "result": "已删除面板《%s》（绑定的参数保持不变）。" % p["title"], "_panels_changed": True}


NAMES = ("ue_list_panels", "ue_get_panel", "ue_save_panel", "ue_delete_panel")


def handle(name: str, kw: dict) -> Optional[dict]:
    kw = kw or {}
    if name == "ue_list_panels":
        return _list(kw)
    if name == "ue_get_panel":
        return _get(kw)
    if name == "ue_save_panel":
        return save_panel(kw.get("panel"))
    if name == "ue_delete_panel":
        return _delete(kw)
    return None
