# -*- coding: utf-8 -*-
"""ControllerManagementMixin — extracted from controller.py."""

import json
import os
import re
import threading
import time
from pathlib import Path
from PySide6.QtCore import Slot

from ..controller_shared import _TPL_HOU, _TPL_MESHY


class ControllerManagementMixin:
    def _tpl_loc(self, row):
        """把一条内置模板按当前语言取出（ty/cat/t/body/note）。"""
        en = self._lang == "en"
        sfx = "_en" if en else "_zh"
        def pick(k):
            return row.get(k + sfx) or row.get(k + "_zh", "")
        return {"ty": pick("ty"), "cat": pick("cat"), "t": pick("t"),
                "body": pick("b"), "note": pick("note")}

    @Slot(result=str)
    def starterMeshy(self):
        """空会话主推：可从零开始的 Meshy 起手式。"""
        return json.dumps([self._tpl_loc(r) for r in _TPL_MESHY],
                          ensure_ascii=False)

    @Slot(result=str)
    def starterHou(self):
        """空会话配角：可靠的 Houdini 程序化起手式（Houdini 关掉时没有）。"""
        from houdini_agent.core.apps import houdini_enabled
        return json.dumps([self._tpl_loc(r) for r in _TPL_HOU] if houdini_enabled() else [], ensure_ascii=False)

    def _tpl_plain(self, body):
        """把 {{名称:默认值}} 渲染成纯文本（取默认值；没默认值就取名称）。"""
        return re.sub(r"\{\{([^:}]+):?([^}]*)\}\}",
                      lambda m: (m.group(2) or m.group(1)), str(body or ""))

    @Slot(str)
    def insertStarter(self, body):
        """把空会话起手式填进输入框（占位符取默认值），复用 prefillComposer。"""
        try:
            self.prefillComposer.emit(self._tpl_plain(body))
        except Exception:
            pass

    @Slot(str, str, bool, result=str)
    def pickFile(self, title, name_filter, save):
        """title 对话框标题；name_filter 如 "JSON (*.json)"；save=True 为另存为。返回本机路径或空串。"""
        from PySide6.QtWidgets import QFileDialog
        fn = QFileDialog.getSaveFileName if save else QFileDialog.getOpenFileName
        path, _ = fn(None, title or "", "", name_filter or "")
        return path or ""

    @Slot(str, result=str)
    def pickFolder(self, title):
        from PySide6.QtWidgets import QFileDialog
        return QFileDialog.getExistingDirectory(None, title or "") or ""

    @Slot()
    def openHoudini(self):
        """请求宿主启动/重连 Houdini（独立 App 里弹出版本选择并启动）。"""
        self.requestOpenHoudini.emit()

    @staticmethod
    def _open_path(path):
        import os
        import subprocess
        import sys as _sys
        if _sys.platform == "win32":
            os.startfile(path)
        elif _sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])

    @Slot(result="QVariantList")
    def skillItems(self):
        try:
            from houdini_agent.skills import list_skills
            return list_skills()
        except Exception as e:
            return [{"name": "Load failed", "description": str(e), "parameters": {}}]

    # ---- 软件（Houdini + 插件带来的 UE…）：设置「软件」页、首页、首次选择 ----
    @Slot(result="QVariantList")
    def appItems(self):
        """每个软件：说明、开关、状态（connected / running / stopped）、工具与 skill 数、能否从这里打开。
        running 要查进程表（每个软件几百毫秒），不在界面线程里查：这里用上次的结果，
        同时在后台重查，结果变了发 appStatusChanged 让页面重新读取。"""
        from houdini_agent import plugins
        from houdini_agent.core import apps
        en = getattr(self, "_lang", "zh") == "en"
        connected = {a.get("id") for a in (self._connected_apps or [])}
        running_cache = getattr(self, "_app_running", {})
        self._probe_apps_running([a["id"] for a in apps.all_apps() if apps.is_enabled(a["id"])])
        out = []
        for a in apps.all_apps():
            on = apps.is_enabled(a["id"])
            item = {"id": a["id"], "name": a["name_en"] if en else a["name"],
                    "description": a["description_en"] if en else a["description"],
                    "builtin": a["builtin"], "enabled": on, "status": "stopped", "detail": [],
                    "tools": 0, "skills": 0}
            try:
                if a["id"] == apps.HOUDINI:
                    item["tools"] = len(apps.houdini_tool_names())
                    from houdini_agent.skills import list_skills
                    item["skills"] = sum(1 for s in list_skills()
                                         if s.get("source") == "builtin" and s.get("name") not in apps.GENERIC_SKILLS)
                    item["detail"] = [str(i.get("label") or "") for i in self._houdini_instances]
                else:
                    item["tools"] = len(plugins.tool_names(a["id"]))
                    item["skills"] = len(plugins.skill_names(a["id"]))
                    item["detail"] = plugins.host_status(a["id"]) if on else []
            except Exception as e:
                print("[apps] status of %s failed: %s" % (a["id"], e))
            running = on and running_cache.get(a["id"], False)
            if on and a["id"] in connected:
                item["status"] = "connected"
            elif running:
                item["status"] = "running"
            out.append(item)
        return out

    def _probe_apps_running(self, ids):
        """后台查一次各软件是否在运行；刚查过（2 秒内）或正在查就不再查。"""
        if getattr(self, "_app_probe_busy", False) or time.time() - getattr(self, "_app_probe_at", 0) < 2:
            return
        self._app_probe_busy = True

        def work():
            from houdini_agent import plugins
            from houdini_agent.core import apps
            res = {}
            for app_id in ids:
                try:
                    if app_id == apps.HOUDINI:
                        from houdini_agent.launcher.houdini_discovery import is_houdini_running
                        res[app_id] = bool(is_houdini_running())
                    else:
                        res[app_id] = bool(plugins.host_call(app_id, "running", default=False))
                except Exception as e:
                    print("[apps] running check of %s failed: %s" % (app_id, e))
            self._sigAppRunning.emit(json.dumps(res))
        threading.Thread(target=work, daemon=True).start()

    def _on_app_running(self, payload):
        self._app_probe_busy = False
        self._app_probe_at = time.time()
        try:
            res = json.loads(payload) or {}
        except ValueError:
            return
        if res != getattr(self, "_app_running", {}):
            self._app_running = res
            self.appStatusChanged.emit()

    @Slot(str, bool)
    def setAppEnabled(self, app_id, on):
        """开关软件：写入状态、重载 skill，并立即重建当前会话的工具和系统提示词（下一条消息起生效）。"""
        from houdini_agent.core import apps
        app_id, on = str(app_id), bool(on)
        try:
            apps.set_enabled(app_id, on)
            self._apply_apps_change()
            name = next((a["name_en"] if getattr(self, "_lang", "zh") == "en" else a["name"]
                         for a in apps.all_apps() if a["id"] == app_id), app_id)
            self.toast.emit("%s %s" % (name, self.tr("已开启") if on else self.tr("已关闭")))
        except Exception as e:
            self.toast.emit(self.tr("软件设置失败") + ": %s" % e)
        if app_id == apps.HOUDINI:
            self.houdiniEnabledChanged.emit(on)

    @Slot(result=bool)
    def appsOnboarded(self):
        from houdini_agent.core import apps
        return apps.onboarded()

    @Slot("QVariantList")
    def chooseApps(self, ids):
        """首次打开时选「主要用哪些软件」：勾上的开启，其余关闭。"""
        from houdini_agent.core import apps
        ids = [str(x) for x in (ids or [])]
        try:
            was_hou = apps.houdini_enabled()
            apps.choose(ids)
            self._apply_apps_change()
            if apps.houdini_enabled() != was_hou:
                self.houdiniEnabledChanged.emit(apps.houdini_enabled())
        except Exception as e:
            self.toast.emit(self.tr("软件设置失败") + ": %s" % e)

    def _apply_apps_change(self):
        from houdini_agent.core import apps
        from houdini_agent.skills import reload_skills
        reload_skills()
        if getattr(self, "_session", None) is not None:
            apps.refresh_session(self._session)    # 其它会话在它们下一轮开始时重建（hosts.turn_start）
        self.managementChanged.emit()
        self._poll_apps()
        try:
            self._refresh_tokens()
        except Exception:
            pass

    @Slot(str, result="QVariantList")
    def appOpenTargets(self, app_id):
        """「打开」菜单里的选项（UE：最近工程 + 只开编辑器）。Houdini 用版本选择框，不走这里。"""
        from houdini_agent import plugins
        try:
            return plugins.host_call(str(app_id), "open_targets", getattr(self, "_lang", "zh"), default=[]) or []
        except Exception as e:
            self.toast.emit(self.tr("读取最近工程失败") + ": %s" % e)
            return []

    @Slot(str, str)
    def openApp(self, app_id, target):
        """从设置页 / 首页打开软件。Houdini 弹版本选择（排队到 RPC 返回之后，见 external_app）。"""
        from houdini_agent import plugins
        from houdini_agent.core import apps
        app_id = str(app_id)
        if app_id == apps.HOUDINI:
            self.requestOpenHoudini.emit()
            return
        try:
            msg = plugins.host_call(app_id, "open_app", str(target or ""), getattr(self, "_lang", "zh"))
            if msg:
                self.toast.emit(str(msg))
        except Exception as e:
            self.toast.emit(self.tr("打开失败") + ": %s" % e)

    @Slot(result=str)
    def userSkillDir(self):
        try:
            from houdini_agent.skills import user_skill_dir_setting
            return user_skill_dir_setting()
        except Exception:
            return ""

    @Slot(str)
    def setUserSkillDir(self, path):
        """设置 → Skills → 用户 Skill 目录：保存后立即重载 Skill，并告诉用户加载到了几个。"""
        path = str(path or "").strip()
        if path.startswith("file:///"):
            path = path[8:] if os.name == "nt" else path[7:]
        elif path.startswith("file://"):
            path = path[7:]
        if path and not Path(path).is_dir():
            self._info(self.tr("Skill 管理"), self.tr("目录不存在：") + path)
            return
        try:
            from houdini_agent.skills import list_skills, reload_skills, set_user_skill_dir_setting
            set_user_skill_dir_setting(path)
            reload_skills()
            n = sum(1 for s in list_skills() if s.get("source") == "user_config") if path else 0
        except Exception as e:
            self._info(self.tr("Skill 管理"), self.tr("设置 Skill 目录失败：") + str(e))
            return
        if path:
            self.toast.emit(self.tr("已设置用户 Skill 目录，载入 %d 个 Skill") % n)
        else:
            self.toast.emit(self.tr("已清除用户 Skill 目录"))
        self.managementChanged.emit()

    @Slot(result="QVariantMap")
    def memoryStats(self):
        from houdini_agent.core import memory_files, instructions
        hip = self.app_active_hip()
        mems = memory_files.list_memories(hip)
        return {"global": sum(1 for m in mems if m.scope == "global"),
                "project": sum(1 for m in mems if m.scope == "project"),
                "instructions": len(instructions.loaded_files(hip)),
                "has_project": memory_files.project_dir(hip) is not None}

    @Slot(str, result="QVariantList")
    def memoryItems(self, kind):
        """kind: global / project / instructions。id 即文件路径。"""
        from houdini_agent.core import memory_files, instructions
        hip = self.app_active_hip()
        if kind == "instructions":
            return [{"id": str(fp), "title": fp.name,
                     "body": str(fp), "meta": self.tr("%s · %d 字符") % (self.tr("用户级") if sc == "user" else self.tr("项目级"), n)}
                    for sc, fp, n in instructions.loaded_files(hip)]
        out = []
        for m in memory_files.list_memories(hip):
            if m.scope != kind:
                continue
            out.append({"id": str(m.path), "title": m.name,
                        "body": (m.description + " — " + m.body.replace("\n", " "))[:300],
                        "meta": "%s · %s" % (m.type, m.modified.replace("T", " ")[:16])})
        out.sort(key=lambda x: x["meta"].split(" · ")[-1], reverse=True)
        return out

    @Slot(str, str)
    def deleteMemory(self, kind, record_id):
        if not record_id or kind == "instructions":
            return
        self._request_confirm("删除记忆", "确定要删除这条长期记忆吗？（同时从 MEMORY.md 索引移除）",
                              lambda rid=record_id: self._delete_memory_now(rid))

    def _delete_memory_now(self, path):
        from houdini_agent.core import memory_files
        if memory_files.delete_path(path):
            self.toast.emit("记忆已删除")
            self.managementChanged.emit()
        else:
            self._info("记忆管理", "删除失败：不是记忆文件或已不存在")

    def _editable_memory_path(self, path):
        """界面里能直接查看 / 编辑的文件：记忆目录里的 .md，或载入的 HOUDINI_AGENT.md 说明文件。"""
        from pathlib import Path
        from houdini_agent.core import memory_files, instructions
        if not path:
            return None
        p = Path(path)
        hip = self.app_active_hip()
        if p.suffix.lower() == ".md" and memory_files.is_memory_path(str(p), hip):
            return p
        if p.name == instructions.NAME:
            allowed = {str(fp) for _sc, fp, _n in instructions.loaded_files(hip)}
            allowed.add(str(memory_files.base_dir() / instructions.NAME))
            root = memory_files.project_root(hip)
            if root is not None:
                allowed.add(str(root / instructions.NAME))
            if str(p) in allowed:
                return p
        return None

    @Slot(str, result="QVariantMap")
    def readMemoryFile(self, path):
        """在设置里直接查看 / 编辑记忆和说明文件（不交给系统找外部程序打开 .md）。"""
        p = self._editable_memory_path(path)
        if p is None:
            return {"ok": False, "error": "不是记忆或说明文件"}
        try:
            return {"ok": True, "path": str(p), "name": p.name, "text": p.read_text(encoding="utf-8")}
        except OSError as e:
            return {"ok": False, "error": str(e)}

    @Slot(str, str, result=bool)
    def writeMemoryFile(self, path, text):
        p = self._editable_memory_path(path)
        if p is None:
            self.toast.emit(self.tr("不是记忆或说明文件，没有保存"))
            return False
        try:
            tmp = p.with_name(p.name + ".part")
            tmp.write_text(str(text or ""), encoding="utf-8")
            tmp.replace(p)
        except OSError as e:
            self._info(self.tr("记忆管理"), self.tr("保存失败：") + str(e))
            return False
        self.toast.emit(self.tr("已保存"))
        self.managementChanged.emit()
        return True

    @Slot(str)
    def openMemoryFile(self, path):
        """用系统里的编辑器打开（编辑框里的"在外部编辑器打开"）。"""
        if path:
            self._open_path(path)

    @Slot(str)
    def openMemoryFolder(self, kind):
        """打开记忆目录（global / project）；目录不存在先创建。"""
        from houdini_agent.core import memory_files
        d = dict(memory_files.scopes(self.app_active_hip())).get(kind or "global")
        if d is None:
            self.toast.emit("当前没有已保存的 .hip，没有项目记忆目录")
            return
        d.mkdir(parents=True, exist_ok=True)
        self._open_path(str(d))

    @Slot(str, result=str)
    def editInstructions(self, scope):
        """确保说明文件存在并返回路径（界面里的编辑框打开它）：user → <base>/HOUDINI_AGENT.md；
        project → .hip 所在项目根的 HOUDINI_AGENT.md。对应 Claude Code 的 /memory。"""
        from houdini_agent.core import memory_files, instructions
        if scope == "project":
            root = memory_files.project_root(self.app_active_hip())
            if root is None:
                self.toast.emit("先保存 .hip，才能确定项目目录")
                return ""
            f = root / instructions.NAME
        else:
            f = memory_files.base_dir() / instructions.NAME
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("# Houdini Agent 说明\n\n<!-- 这里写给 Agent 的长期指令，例如命名规范、单位制、渲染器、"
                         "项目目录约定。可用 @相对路径 导入其它 .md。 -->\n", encoding="utf-8")
        self.managementChanged.emit()
        return str(f)

