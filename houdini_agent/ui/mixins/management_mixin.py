# -*- coding: utf-8 -*-
"""ControllerManagementMixin — extracted from controller.py."""

import json
import os
import re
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
        """空会话配角：可靠的 Houdini 程序化起手式。"""
        return json.dumps([self._tpl_loc(r) for r in _TPL_HOU], ensure_ascii=False)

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

    @Slot(result="QVariantList")
    def pluginItems(self):
        try:
            from houdini_agent import plugins
            return plugins.describe(getattr(self, "_lang", "zh"))
        except Exception as e:
            return [{"id": "", "name": "Load failed", "description": str(e), "enabled": False, "tools": [], "skills": []}]

    @Slot(str, bool)
    def setPluginEnabled(self, pid, on):
        """启停插件：写入状态、重载 skill，并立即更新当前会话的工具（下一条消息起生效）。"""
        try:
            from houdini_agent import plugins
            from houdini_agent.core.app_tools import tool_search
            from houdini_agent.skills import reload_skills
            plugins.set_enabled(str(pid), bool(on))
            reload_skills()
            if getattr(self, "_session", None) is not None:
                tool_search.refresh_plugins(self._session)
            p = plugins.get(str(pid))
            name = (p.name_en if getattr(self, "_lang", "zh") == "en" else p.name) if p else str(pid)
            self.toast.emit("%s %s" % (name, self.tr("已启用") if on else self.tr("已停用")))
        except Exception as e:
            self.toast.emit(self.tr("插件设置失败") + ": %s" % e)
        self.managementChanged.emit()
        try:
            self._refresh_tokens()
        except Exception:
            pass

    @Slot(result=str)
    def userSkillDir(self):
        try:
            from houdini_agent.skills import _get_user_skill_dir
            p = _get_user_skill_dir()
            return str(p) if p else ""
        except Exception:
            return ""

    @Slot(str)
    def setUserSkillDir(self, path):
        try:
            if path.startswith("file:///"):
                path = path[8:] if os.name == "nt" else path[7:]
            elif path.startswith("file://"):
                path = path[7:]
            import configparser
            config_dir = Path(__file__).resolve().parents[2] / "config"
            config_dir.mkdir(parents=True, exist_ok=True)
            ini_path = config_dir / "houdini_ai.ini"
            cfg = configparser.ConfigParser()
            if ini_path.exists():
                cfg.read(str(ini_path), encoding="utf-8")
            if not cfg.has_section("skills"):
                cfg.add_section("skills")
            cfg.set("skills", "user_skill_dir", path)
            with open(ini_path, "w", encoding="utf-8") as f:
                cfg.write(f)
            try:
                from houdini_agent.skills import reload_skills
                reload_skills()
            except Exception:
                pass
            self.toast.emit("用户脚本目录已设置")
        except Exception as e:
            self._info("插件管理", "设置脚本目录失败：%s" % e)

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
                     "body": str(fp), "meta": "%s · %d 字符" % ("用户级" if sc == "user" else "项目级", n)}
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

