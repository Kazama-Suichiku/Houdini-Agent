# -*- coding: utf-8 -*-
"""场景面板（controller 侧）：界面读写面板、每轮给模型的面板概况、改场景后的同步检查与回合结束提醒。

两个来源，界面的每个 Slot 第一个参数是 app：
  houdini  定义存在 .hip 里（core/scene_panels），读写走 core/app_tools/scene_panel_tools
  unreal   定义存在 UE 工程的 Config/HoudiniAgent/ScenePanels.json，读写走 plugins/unreal/panels
两组 helper 同签名（load_spec / save_spec / inspect / set_values）。改场景后的同步检查与回合结束提醒只做 Houdini。
所有读写都在后台线程里做，结果经 scenePanelsData（带 app 字段）送回界面。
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
        self._ue_panels_spec = sp.empty_spec()    # 最近一次读到的当前 UE 关卡能用的面板（含 _hidden / project）
        self._ue_panels_level = ""
        self._panels_lock = threading.RLock()     # 面板的 Houdini 读写串行执行（界面请求 / 回合开始与结束）
        self._panels_reset_turn()

    def _panels_reset_turn(self):
        self._panels_turn = {"touched": set(), "updated": set(), "created": [], "nudged": False}

    # ---- 给 scene_panel_tools / UE 面板工具的回调：保存 / 删除面板后 ----
    def app_scene_panels_changed(self, spec, updated_id="", app="houdini"):
        if app == "unreal":
            self._panels_async(lambda: self._panels_refresh_now(app="unreal"), "unreal")
            return
        self._panels_spec = spec
        if updated_id:
            self._panels_turn["updated"].add(updated_id)
        self._emit_panels(spec, None, "")

    def _panels_backend(self, app):
        if app == "unreal":
            from houdini_agent.plugins.unreal import panels as uep
            return uep
        return spt

    def _panels_cached(self, app):
        return self._ue_panels_spec if app == "unreal" else self._panels_spec

    def _emit_panels(self, spec, status, error, hip=None, app="houdini"):
        place = hip if hip is not None else (getattr(self, "_ue_panels_level", "") if app == "unreal" else self._panels_hip)
        payload = {"app": app, "hip": place, "panels": (spec or {}).get("panels") or [],
                   "status": status, "error": error}
        try:
            self.scenePanelsData.emit(json.dumps(payload, ensure_ascii=False, default=str))
        except Exception as e:
            print("[scene_panels] emit failed:", e)

    def _panels_load(self, app="houdini"):
        """读当前场景（.hip / UE 关卡）的面板与全部控件状态（后台线程里调用）。返回 (spec, status, 场景, error)。"""
        be = self._panels_backend(app)
        with self._panels_lock:
            spec, hip, err = be.load_spec(self)
            if spec is None:
                return None, {}, "", err
            if app == "unreal":
                self._ue_panels_spec, self._ue_panels_level = spec, hip
            else:
                self._panels_spec, self._panels_hip = spec, hip
            status, ierr = be.inspect(self, [c for p in spec["panels"] for c in sp.controls_of(p)])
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
        ue = self._ue_panels_turn_text()
        if ue:
            reminder = (reminder + "\n" if reminder else "") + "<system-reminder>\n%s\n</system-reminder>" % ue
        if self._session is not None:
            self._session.panel_reminder = reminder

    def _ue_panels_turn_text(self):
        """连着 UE、工程里有面板时：当前关卡能用的 UE 面板概况（只读面板文件和当前关卡，不核对每个控件）。"""
        try:
            from houdini_agent import plugins
            if not plugins.is_enabled("unreal"):
                return ""
            from houdini_agent.plugins.unreal import client, panels as uep
            if not client.registrations():
                return ""
            project = uep.active_project()
            if not project or not uep.read_file(project)["panels"]:
                return ""
            spec, level, err = uep.load_spec()
            if spec is None:
                return ""
            self._ue_panels_spec, self._ue_panels_level = spec, level
            self._emit_panels(spec, None, "", level, app="unreal")
            return uep.summary_text(spec, level)
        except Exception as e:
            print("[scene_panels] UE turn start failed:", e)
            return ""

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
    def _panels_async(self, fn, app="houdini"):
        def run():
            with self._panels_lock:
                try:
                    fn()
                except Exception as e:
                    self._emit_panels(self._panels_cached(app), None, str(e), app=app)
        threading.Thread(target=run, daemon=True).start()

    def _panels_refresh_now(self, note="", app="houdini"):
        spec, status, hip, err = self._panels_load(app)
        if spec is None:
            fallback = "未连接 UE" if app == "unreal" else "未连接 Houdini"
            self._emit_panels(sp.empty_spec(), {}, err or fallback, "", app=app)
        else:
            self._emit_panels(spec, status, note or err, hip, app=app)

    def _panels_online(self, app):
        if app == "unreal":
            from houdini_agent.plugins.unreal import client
            return bool(client.registrations())
        return bool(getattr(self, "_houdini_instances", None))

    @Slot(str)
    def refreshScenePanels(self, app):
        """读当前场景的面板与控件当前值（结果经 scenePanelsData 送回）。
        没有在线的 Houdini / UE 时直接回"未连接"，不去问；上一次读取还没回来时不再排队（界面每 2 秒轮询）。"""
        app = "unreal" if app == "unreal" else "houdini"
        if not self._panels_online(app):
            self._emit_panels(sp.empty_spec(), {}, "未连接 UE" if app == "unreal" else "未连接 Houdini", "", app=app)
            return
        flag = "_panels_refreshing_" + app
        if getattr(self, flag, False):
            return
        setattr(self, flag, True)

        def run():
            try:
                self._panels_refresh_now(app=app)
            finally:
                setattr(self, flag, False)
        self._panels_async(run, app)

    def _panel_control(self, app, panel_id, control_id):
        p = sp.find_panel(self._panels_cached(app), panel_id)
        c = next((x for x in sp.controls_of(p) if x["id"] == control_id), None) if p else None
        return p, c

    @Slot(str, str, str)
    def setScenePanelValues(self, app, panel_id, values_json):
        """一次写入多个控件的值 {control_id: value}，在 Houdini / UE 里算一步撤销（手动同步 / 自动更新的合并写入）。"""
        be = self._panels_backend(app)

        def run():
            p = sp.find_panel(self._panels_cached(app), panel_id)
            by_id = {c["id"]: c for c in sp.controls_of(p)} if p else {}
            try:
                values = json.loads(values_json or "{}")
            except ValueError:
                values = {}
            ids = [k for k in values if k in by_id]
            sets = [{"node": by_id[k]["node"], "parm": by_id[k]["parm"], "value": values[k]} for k in ids]
            if not sets:
                return self._panels_refresh_now("面板或控件已不存在", app=app)
            label = by_id[ids[0]]["label"] if len(ids) == 1 else "%d 个参数" % len(ids)
            _, errs = be.set_values(self, sets, "scene panel: " + label)
            self._panels_refresh_now("；".join(errs), app=app)
        self._panels_async(run, app)

    @Slot(str, str, str)
    def pressScenePanelButton(self, app, panel_id, control_id):
        be = self._panels_backend(app)

        def run():
            _, c = self._panel_control(app, panel_id, control_id)
            if c is None:
                return self._panels_refresh_now("面板或控件已不存在", app=app)
            _, errs = be.set_values(self, [{"node": c["node"], "parm": c["parm"], "press": True}],
                                    "scene panel: " + c["label"])
            self._panels_refresh_now("；".join(errs), app=app)
        self._panels_async(run, app)

    @Slot(str, str, str)
    def applyScenePanelPreset(self, app, panel_id, preset_name):
        be = self._panels_backend(app)

        def run():
            p = sp.find_panel(self._panels_cached(app), panel_id)
            preset = next((x for x in (p or {}).get("presets") or [] if x.get("name") == preset_name), None)
            if preset is None:
                return self._panels_refresh_now("预设不存在", app=app)
            by_id = {c["id"]: c for c in sp.controls_of(p)}
            sets = [{"node": by_id[k]["node"], "parm": by_id[k]["parm"], "value": v}
                    for k, v in preset["values"].items() if k in by_id]
            _, errs = be.set_values(self, sets, "scene panel preset: " + preset_name)
            self._panels_refresh_now("；".join(errs), app=app)
        self._panels_async(run, app)

    def _panels_edit(self, app, panel_id, label, edit):
        """重新读面板定义，edit(spec, panel, status) 改完写回（预设、移除控件、删面板）；返回字符串 = 出错说明。"""
        be = self._panels_backend(app)

        def run():
            spec, status, _, err = self._panels_load(app)
            p = sp.find_panel(spec, panel_id) if spec else None
            if p is None:
                return self._panels_refresh_now(err or "面板不存在", app=app)
            problem = edit(spec, p, status)
            if problem:
                return self._panels_refresh_now(problem, app=app)
            self._panels_refresh_now(be.save_spec(self, spec, label), app=app)
        self._panels_async(run, app)

    @Slot(str, str, str)
    def saveScenePanelPreset(self, app, panel_id, preset_name):
        """把面板当前的值存成预设（同名覆盖），写回面板定义。"""
        name = str(preset_name or "").strip()

        def edit(spec, p, status):
            if not name:
                return "没有预设名"
            values = {c["id"]: (status.get(c["id"]) or {}).get("value") for c in sp.controls_of(p)
                      if (status.get(c["id"]) or {}).get("ok") and "value" in (status.get(c["id"]) or {})}
            p["presets"] = [x for x in p.get("presets") or [] if x.get("name") != name] + [{"name": name, "values": values}]
            return ""
        self._panels_edit(app, panel_id, "save scene panel preset", edit)

    @Slot(str, str, str)
    def deleteScenePanelPreset(self, app, panel_id, preset_name):
        def edit(spec, p, status):
            p["presets"] = [x for x in p.get("presets") or [] if x.get("name") != preset_name]
            return ""
        self._panels_edit(app, panel_id, "delete scene panel preset", edit)

    @Slot(str, str, str)
    def removeScenePanelControl(self, app, panel_id, control_id):
        def edit(spec, p, status):
            for g in p["groups"]:
                g["controls"] = [c for c in g["controls"] if c["id"] != control_id]
            p["groups"] = [g for g in p["groups"] if g["controls"]]
            if not p["groups"]:
                spec["panels"] = [x for x in spec["panels"] if x is not p]
            return ""
        self._panels_edit(app, panel_id, "remove scene panel control", edit)

    @Slot(str, str)
    def deleteScenePanel(self, app, panel_id):
        def edit(spec, p, status):
            spec["panels"] = [x for x in spec["panels"] if x is not p]
            return ""
        self._panels_edit(app, panel_id, "delete scene panel", edit)
