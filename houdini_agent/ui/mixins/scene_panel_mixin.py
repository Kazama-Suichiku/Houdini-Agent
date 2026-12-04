# -*- coding: utf-8 -*-
"""场景面板（controller 侧）：界面读写面板、每轮给模型的面板概况、改场景后的同步检查与回合结束提醒。

面板定义存在 .hip 里（core/scene_panels）；Houdini 读写走 core/app_tools/scene_panel_tools 的 helper。
所有 Houdini 调用都在后台线程里做（app_houdini_python 会等 Houdini 主线程），结果用信号送回界面。
"""

from __future__ import annotations

import json
import threading

from PySide6.QtCore import Slot

from houdini_agent.core import scene_panels as sp
from houdini_agent.core.app_tools import scene_panel_tools as spt

# 会改变网络结构（可能让面板该增删控件）的工具；改参数值不算
_STRUCTURAL_TOOLS = frozenset({
    "create_node", "create_nodes_batch", "create_wrangle_node", "delete_node", "connect_nodes", "copy_node",
    "collapse_into_subnet", "execute_python", "edit_node_code", "save_as_hda", "delete_selected", "import_3d_asset",
    "import_rigged_character", "transfer_nodes_between_instances",
})
_PATH_ARGS = ("node_path", "parent_path", "path", "node_paths", "nodes", "target_path", "source_path")


class ControllerScenePanelMixin:
    # ---- 状态 ----
    def _init_scene_panels(self):
        self._panels_spec = sp.empty_spec()       # 最近一次读到的当前 .hip 的面板定义
        self._panels_hip = ""
        self._panels_lock = threading.RLock()     # 面板的 Houdini 读写串行执行（界面请求 / 回合开始与结束）
        self._panels_reset_turn()

    def _panels_reset_turn(self):
        self._panels_turn = {"touched": set(), "updated": set(), "created": [], "nudged": False}

    # ---- 给 scene_panel_tools 的回调：保存 / 删除面板后 ----
    def app_scene_panels_changed(self, spec, updated_id=""):
        self._panels_spec = spec
        if updated_id:
            self._panels_turn["updated"].add(updated_id)
        self._emit_panels(spec, None, "")

    def _emit_panels(self, spec, status, error, hip=None):
        payload = {"hip": hip if hip is not None else self._panels_hip, "panels": (spec or {}).get("panels") or [],
                   "status": status, "error": error}
        try:
            self.scenePanelsData.emit(json.dumps(payload, ensure_ascii=False, default=str))
        except Exception as e:
            print("[scene_panels] emit failed:", e)

    def _panels_load(self):
        """读当前 .hip 的面板与全部控件状态（后台线程里调用）。返回 (spec, status, hip, error)。"""
        with self._panels_lock:
            spec, hip, err = spt.load_spec(self)
            if spec is None:
                return None, {}, "", err
            self._panels_spec, self._panels_hip = spec, hip
            status, ierr = spt.inspect(self, [c for p in spec["panels"] for c in sp.controls_of(p)])
            return spec, status, hip, ierr

    # ---- 每轮开始（worker 线程）：把面板概况交给会话，附在本轮用户消息后 ----
    def _panels_turn_start(self):
        self._panels_reset_turn()
        reminder = ""
        try:
            if getattr(self._session, "bridge", None) is not None:
                spec, status, hip, _ = self._panels_load()
                if spec is not None:
                    text = sp.summary_text(spec, status)
                    if text:
                        reminder = "<system-reminder>\n%s\n</system-reminder>" % text
                    self._emit_panels(spec, status, "", hip)
        except Exception as e:
            print("[scene_panels] turn start failed:", e)
        if self._session is not None:
            self._session.panel_reminder = reminder

    # ---- 每次工具成功后：记下改到的面板范围；改名时自动改写绑定 ----
    def _panels_after_tool(self, tool_name, kwargs, res):
        if not isinstance(res, dict) or not res.get("success"):
            return
        spec = self._panels_spec
        if tool_name == "rename_node":
            self._panels_follow_rename(kwargs, res)
            return
        if tool_name not in _STRUCTURAL_TOOLS:
            return
        changes = res.get("_node_changes") or {}
        created = [str(n.get("path") or "") for n in changes.get("created") or [] if isinstance(n, dict)]
        deleted = [str(n.get("path") or "") for n in changes.get("deleted") or [] if isinstance(n, dict)]
        paths = created + deleted
        for key in _PATH_ARGS:
            v = (kwargs or {}).get(key)
            if isinstance(v, str):
                paths.append(v)
            elif isinstance(v, list):
                paths.extend(str(x) for x in v if isinstance(x, str))
        if tool_name in ("execute_python",) and not (created or deleted):
            return          # 只改了参数值（或没动场景）的 Python 不算结构变化
        for path in paths:
            for p in sp.covering_panels(spec, path):
                self._panels_turn["touched"].add(p["id"])
        for path in created:
            if path and not sp.covering_panels(spec, path):
                self._panels_turn["created"].append(path)

    def _panels_follow_rename(self, kwargs, res):
        old = str((kwargs or {}).get("node_path") or "")
        new = ""
        text = str(res.get("result") or "")
        parent = old.rsplit("/", 1)[0]
        name = str((kwargs or {}).get("new_name") or "")
        # rename_node 的结果里带新路径；拿不到就按父路径 + 新名字推
        for tok in text.replace("→", " ").split():
            if tok.startswith(parent + "/") and tok != old:
                new = tok.strip("，。,;")
                break
        new = new or (parent + "/" + name if name else "")
        spec = json.loads(json.dumps(self._panels_spec))
        if not new or not sp.rewrite_paths(spec, old, new):
            return
        err = spt.save_spec(self, spec, "update scene panels after rename")
        if not err:
            self._panels_spec = spec
            self._emit_panels(spec, None, "")
            res["result"] = text + "\n（场景面板里绑定 %s 的控件已自动改成新路径。）" % old

    # ---- 回合结束（worker 线程）：改了面板范围却没更新面板 / 有失效绑定 / 新网络没有面板 ----
    def _panels_turn_end_nudge(self):
        t = self._panels_turn
        if t["nudged"] or getattr(self._session, "bridge", None) is None:
            return None
        if not (t["touched"] or len(t["created"]) >= sp.UNPANELED_NODES_NUDGE):
            return None
        try:
            spec, status, _, _ = self._panels_load()
        except Exception as e:
            print("[scene_panels] turn end check failed:", e)
            return None
        if spec is None:
            return None
        # 本轮新建的节点后来被面板覆盖了（模型已经做了面板）就不再算
        created = [p for p in t["created"] if not sp.covering_panels(spec, p)]
        msg = sp.nudge_message(spec, t["touched"], t["updated"], created, status)
        if msg:
            t["nudged"] = True
            self._emit_panels(spec, status, "")
        return msg

    # ─────────────────────────── 界面 ───────────────────────────
    def _panels_async(self, fn):
        def run():
            with self._panels_lock:
                try:
                    fn()
                except Exception as e:
                    self._emit_panels(self._panels_spec, None, str(e))
        threading.Thread(target=run, daemon=True).start()

    def _panels_refresh_now(self, note=""):
        spec, status, hip, err = self._panels_load()
        if spec is None:
            self._emit_panels(sp.empty_spec(), {}, err or "未连接 Houdini", "")
        else:
            self._emit_panels(spec, status, note or err, hip)

    @Slot()
    def refreshScenePanels(self):
        """读当前场景的面板与控件当前值（结果经 scenePanelsData 送回）。
        没有在线的 Houdini 时直接回"未连接"，不去问 Houdini；上一次读取还没回来时不再排队（界面每 2 秒轮询）。"""
        if not getattr(self, "_houdini_instances", None):
            self._emit_panels(sp.empty_spec(), {}, "未连接 Houdini", "")
            return
        if getattr(self, "_panels_refreshing", False):
            return
        self._panels_refreshing = True

        def run():
            try:
                self._panels_refresh_now()
            finally:
                self._panels_refreshing = False
        self._panels_async(run)

    @Slot(str, str)
    def setScenePanelValues(self, panel_id, values_json):
        """一次写入多个控件的值 {control_id: value}，在 Houdini 里算一步撤销（手动同步 / 自动更新的合并写入）。"""
        def run():
            p = sp.find_panel(self._panels_spec, panel_id)
            by_id = {c["id"]: c for c in sp.controls_of(p)} if p else {}
            try:
                values = json.loads(values_json or "{}")
            except ValueError:
                values = {}
            ids = [k for k in values if k in by_id]
            sets = [{"node": by_id[k]["node"], "parm": by_id[k]["parm"], "value": values[k]} for k in ids]
            if not sets:
                return self._panels_refresh_now("面板或控件已不存在")
            label = by_id[ids[0]]["label"] if len(ids) == 1 else "%d 个参数" % len(ids)
            _, errs = spt.set_values(self, sets, "scene panel: " + label)
            self._panels_refresh_now("；".join(errs))
        self._panels_async(run)

    def _panel_control(self, panel_id, control_id):
        p = sp.find_panel(self._panels_spec, panel_id)
        c = next((x for x in sp.controls_of(p) if x["id"] == control_id), None) if p else None
        return p, c

    @Slot(str, str)
    def pressScenePanelButton(self, panel_id, control_id):
        def run():
            _, c = self._panel_control(panel_id, control_id)
            if c is None:
                return self._panels_refresh_now("面板或控件已不存在")
            _, errs = spt.set_values(self, [{"node": c["node"], "parm": c["parm"], "press": True}],
                                     "scene panel: " + c["label"])
            self._panels_refresh_now("；".join(errs))
        self._panels_async(run)

    @Slot(str, str)
    def applyScenePanelPreset(self, panel_id, preset_name):
        def run():
            p = sp.find_panel(self._panels_spec, panel_id)
            preset = next((x for x in (p or {}).get("presets") or [] if x.get("name") == preset_name), None)
            if preset is None:
                return self._panels_refresh_now("预设不存在")
            by_id = {c["id"]: c for c in sp.controls_of(p)}
            sets = [{"node": by_id[k]["node"], "parm": by_id[k]["parm"], "value": v}
                    for k, v in preset["values"].items() if k in by_id]
            _, errs = spt.set_values(self, sets, "scene panel preset: " + preset_name)
            self._panels_refresh_now("；".join(errs))
        self._panels_async(run)

    @Slot(str, str)
    def saveScenePanelPreset(self, panel_id, preset_name):
        """把面板当前的值存成预设（同名覆盖），写回 .hip 里的面板定义。"""
        name = str(preset_name or "").strip()

        def run():
            spec, status, _, err = self._panels_load()
            p = sp.find_panel(spec, panel_id) if spec else None
            if p is None or not name:
                return self._panels_refresh_now(err or "面板不存在或没有预设名")
            values = {c["id"]: (status.get(c["id"]) or {}).get("value") for c in sp.controls_of(p)
                      if (status.get(c["id"]) or {}).get("ok") and "value" in (status.get(c["id"]) or {})}
            p["presets"] = [x for x in p.get("presets") or [] if x.get("name") != name] + [{"name": name, "values": values}]
            serr = spt.save_spec(self, spec, "save scene panel preset")
            self._panels_refresh_now(serr)
        self._panels_async(run)

    @Slot(str, str)
    def deleteScenePanelPreset(self, panel_id, preset_name):
        def run():
            spec, _, _, err = self._panels_load()
            p = sp.find_panel(spec, panel_id) if spec else None
            if p is None:
                return self._panels_refresh_now(err or "面板不存在")
            p["presets"] = [x for x in p.get("presets") or [] if x.get("name") != preset_name]
            self._panels_refresh_now(spt.save_spec(self, spec, "delete scene panel preset"))
        self._panels_async(run)

    @Slot(str, str)
    def removeScenePanelControl(self, panel_id, control_id):
        def run():
            spec, _, _, err = self._panels_load()
            p = sp.find_panel(spec, panel_id) if spec else None
            if p is None:
                return self._panels_refresh_now(err or "面板不存在")
            for g in p["groups"]:
                g["controls"] = [c for c in g["controls"] if c["id"] != control_id]
            p["groups"] = [g for g in p["groups"] if g["controls"]]
            if not p["groups"]:
                spec["panels"] = [x for x in spec["panels"] if x is not p]
            self._panels_refresh_now(spt.save_spec(self, spec, "remove scene panel control"))
        self._panels_async(run)

    @Slot(str)
    def deleteScenePanel(self, panel_id):
        def run():
            spec, _, _, err = self._panels_load()
            if spec is None:
                return self._panels_refresh_now(err)
            spec["panels"] = [x for x in spec["panels"] if x.get("id") != panel_id]
            self._panels_refresh_now(spt.save_spec(self, spec, "delete scene panel"))
        self._panels_async(run)
