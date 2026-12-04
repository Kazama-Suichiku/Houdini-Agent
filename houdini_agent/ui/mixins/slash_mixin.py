# -*- coding: utf-8 -*-
"""斜杠命令（对照 Claude 桌面版）：输入框里 / 开头。内置命令 + 每个 skill 一条 /<skill 名>。

runSlash(text) 返回 {"ok", "ui", "send", "keep"}：
  ui   —— 交给前端做的动作（切模式、打开侧栏 / 命令面板等）
  send —— 要作为一条消息发出去的文字（/init、/recap、skill 命令）
  keep —— 留在输入框里的文字（缺参数时补上命令名，等用户填）
"""

from __future__ import annotations

from PySide6.QtCore import Slot

# name, 参数提示, 中文说明, 英文说明, 别名
_COMMANDS = (
    ("clear", "", "开始一个空白会话（当前会话保留在列表里）", "Start a fresh session (the current one stays in the list)", ("new",)),
    ("resume", "", "切换到以前的会话", "Switch to an earlier session", ()),
    ("rename", "<名字>", "重命名当前会话", "Rename this session", ()),
    ("fork", "", "从当前位置分叉出一个新会话", "Branch this conversation into a new session", ("branch",)),
    ("compact", "", "压缩上下文：把目前的对话总结成摘要，释放空间", "Summarize the conversation so far to free context", ()),
    ("context", "", "查看上下文与 Token 用量", "Show context and token usage", ("usage", "cost")),
    ("model", "[模型名]", "切换模型（不带参数打开选择列表）", "Switch model (no argument opens the picker)", ()),
    ("effort", "[强度]", "设置推理强度", "Set reasoning effort", ()),
    ("plan", "", "切到计划模式：先出计划，确认后再动手", "Plan mode: draft a plan to approve first", ()),
    ("ask", "", "切到只读问答模式", "Ask mode: read-only answers", ()),
    ("agent", "", "切回执行模式", "Agent mode: act directly in the scene", ()),
    ("permissions", "[on|off]", "执行前确认开关", "Toggle confirm-before-run", ()),
    ("tasks", "", "打开任务面板（后台任务与历史）", "Open the tasks panel", ("bashes",)),
    ("panels", "", "打开场景面板", "Open scene panels", ()),
    ("library", "", "打开 Meshy 资产库", "Open the Meshy asset library", ()),
    ("watch", "", "打开值班 / 定时任务", "Open scheduled tasks", ()),
    ("memory", "", "管理长期记忆", "Manage long-term memory", ()),
    ("skills", "", "查看可用的 Skill", "List available skills", ()),
    ("config", "", "打开设置", "Open settings", ("settings",)),
    ("theme", "", "切换深色 / 浅色主题", "Toggle dark / light theme", ()),
    ("export", "", "把当前对话导出成 Markdown", "Export this conversation to Markdown", ()),
    ("copy", "[n]", "复制最后一条回复（/copy 2 = 倒数第二条）", "Copy the last reply (/copy 2 for the one before)", ()),
    ("find", "", "在当前对话里查找", "Search this conversation", ()),
    ("status", "", "查看版本、模型、Houdini 连接等状态", "Show version, model, Houdini connection", ()),
    ("init", "", "分析当前场景，写一份项目说明供以后的对话使用", "Study the current scene and write project notes", ()),
    ("recap", "", "用一句话总结目前的进度", "One-line recap of where things stand", ()),
    ("voice", "", "语音输入", "Voice dictation", ()),
    ("stop", "", "停止当前回复", "Stop the current reply", ()),
    ("help", "", "列出全部斜杠命令", "List slash commands", ()),
)

_INIT_PROMPT = (
    "请分析当前打开的 Houdini 场景（网络结构、主要节点和 HDA、渲染 / 输出设置、外部文件路径），"
    "整理成一份简洁的项目说明：场景是做什么的、关键网络在哪、命名和组织约定、需要注意的地方。"
    "写完存进当前项目的说明（项目说明 / 长期记忆），以后的对话会自动带上。")
_RECAP_PROMPT = "用一句话总结这个会话目前的进度和下一步，不要调用工具。"


# 只给模型读的参考 / 运行时 skill，不当成用户命令列出来
_HIDDEN_SKILLS = {"agent-runtime", "houdini-python-common", "labs-nodes", "memory-consolidate", "scene-panel"}

# 菜单里显示的短标题（zh, en）；用户自己的 skill 取描述开头一句
_SKILL_TITLES = {
    "copernicus": ("Copernicus 图像 / 体积处理（COP）", "Copernicus image & volume (COP)"),
    "crowds": ("群集动画", "Crowds"),
    "curves-sweep": ("程序化曲线与扫掠建模", "Procedural curves & sweeps"),
    "dop-simulation": ("模拟总览（DOP / 解算器 / 缓存）", "Simulation overview (DOPs, solvers, caching)"),
    "expressions-channels": ("参数表达式、关键帧与通道", "Expressions, keyframes & channels"),
    "flip-ocean": ("液体与海洋（FLIP）", "Liquids & oceans (FLIP)"),
    "game-asset-pipeline": ("游戏资产整理（减面 / UV / 烘焙 / LOD）", "Game asset prep (reduce, UV, bake, LOD)"),
    "game-engine-export": ("导出 FBX / glTF / USD / Alembic", "Export FBX / glTF / USD / Alembic"),
    "groom": ("毛发与羽毛", "Hair, fur & feathers"),
    "hda-authoring": ("制作 HDA 数字资产", "Author HDAs"),
    "kinefx": ("角色绑定与动画（KineFX / APEX）", "Rigging & animation (KineFX / APEX)"),
    "labs-geometry-fx": ("Labs 几何与特效工具", "Labs geometry & FX tools"),
    "labs-photogrammetry": ("Labs 摄影测量", "Labs photogrammetry"),
    "labs-render-materials": ("Labs 渲染与材质工具", "Labs render & material tools"),
    "labs-terrain-biome": ("Labs 地形与生态散布", "Labs terrain & biomes"),
    "labs-tops-pipeline": ("Labs TOPs 流水线工具", "Labs TOPs pipeline tools"),
    "labs-uv-texturing": ("Labs UV 与贴图烘焙", "Labs UV & texture baking"),
    "meshy-3d-workflow": ("Meshy AI 生成 3D 资产", "Generate 3D assets with Meshy AI"),
    "ml-tools": ("机器学习节点", "Machine learning nodes"),
    "muscles-tissue": ("肌肉与软组织", "Muscles & soft tissue"),
    "pyro": ("烟火：烟、火、爆炸（Pyro）", "Smoke, fire & explosions (Pyro)"),
    "rbd-destruction": ("刚体破碎（RBD）", "Rigid-body destruction (RBD)"),
    "render-preview": ("快速出预览渲染", "Quick preview renders"),
    "shading-materials": ("材质与着色", "Materials & shading"),
    "solaris-usd": ("Solaris / USD / Karma", "Solaris / USD / Karma"),
    "sop-attributes": ("属性处理", "Attribute work"),
    "sop-deform-animation": ("变形与程序化动画", "Deformers & procedural animation"),
    "sop-modeling": ("SOP 建模", "SOP modeling"),
    "sop-particles": ("粒子（POP）", "Particles (POP)"),
    "sop-scatter-copy": ("散布、复制与实例化", "Scatter, copy & instancing"),
    "sop-volumes-vdb": ("体积与 VDB", "Volumes & VDB"),
    "terrain-heightfield": ("HeightField 地形", "HeightField terrain"),
    "tops-pdg": ("TOPs / PDG 批处理", "TOPs / PDG batch work"),
    "uv-native": ("UV 展开", "UV unwrapping"),
    "vellum": ("Vellum 布料 / 软体 / 毛发", "Vellum cloth, softbody & hair"),
    "vex-language": ("VEX 与 Wrangle", "VEX & wrangles"),
    "ue-animation": ("UE 角色与动画", "UE characters & animation"),
    "ue-blueprint": ("UE 蓝图", "UE Blueprints"),
    "ue-cpp": ("UE C++", "UE C++"),
    "ue-debug": ("UE 排错（日志 / 崩溃 / 引擎源码）", "UE debugging (logs, crashes, engine source)"),
    "ue-editor-core": ("UE 编辑器 Python 基础", "UE editor Python basics"),
    "ue-geometry-script": ("UE Geometry Script 程序化几何", "UE Geometry Script"),
    "ue-import": ("导入资产到 UE", "Import assets into UE"),
    "ue-landscape": ("UE 地形", "UE Landscape"),
    "ue-lighting-render": ("UE 灯光与画面", "UE lighting & look"),
    "ue-materials": ("UE 材质", "UE materials"),
    "ue-mesh": ("UE 静态网格与实例", "UE static meshes & instancing"),
    "ue-niagara": ("UE Niagara 特效", "UE Niagara VFX"),
    "ue-pcg": ("UE PCG 程序化生成", "UE PCG"),
    "ue-render-debug": ("UE 画面问题排查", "UE rendering issues"),
    "ue-sequencer": ("UE Sequencer 过场", "UE Sequencer"),
    "ue-world": ("UE 大世界（World Partition）", "UE large worlds (World Partition)"),
}


def _skill_title(name, desc, en):
    t = _SKILL_TITLES.get(name)
    if t:
        return t[1] if en else t[0]
    head = str(desc or "").strip().splitlines()[0] if str(desc or "").strip() else ""
    for sep in (" — ", " - ", "：", ":", "。", ". "):
        if sep in head:
            head = head.split(sep, 1)[0]
            break
    return head[:48]


_ARGS_EN = {"<名字>": "<name>", "[模型名]": "[model]", "[强度]": "[effort]", "[要求]": "[request]"}


class ControllerSlashMixin:
    def _slash_table(self):
        en = getattr(self, "_lang", "zh") == "en"
        out = []
        for name, args, zh, eng, aliases in _COMMANDS:
            out.append({"cmd": "/" + name, "args": _ARGS_EN.get(args, args) if en else args, "desc": eng if en else zh, "aliases": list(aliases), "kind": "builtin"})
        try:
            from houdini_agent.skills import list_skills
            names = {c["cmd"][1:] for c in out}
            for s in list_skills() or []:
                n = str(s.get("name") or "")
                if n and n not in names and " " not in n and n not in _HIDDEN_SKILLS:
                    out.append({"cmd": "/" + n, "args": "[request]" if en else "[要求]",
                                "desc": _skill_title(n, s.get("description"), en), "aliases": [], "kind": "skill"})
        except Exception as e:
            print("[slash] list skills failed:", e)
        return out

    @Slot(result="QVariantList")
    def slashCommands(self):
        return self._slash_table()

    def _slash_lookup(self, name):
        for c in self._slash_table():
            if c["cmd"][1:] == name or name in c["aliases"]:
                return c
        return None

    @Slot(str, result=bool)
    def isSlashCommand(self, text):
        t = (text or "").strip()
        return t.startswith("/") and self._slash_lookup(t[1:].split(None, 1)[0] if len(t) > 1 else "") is not None

    @Slot(str, result="QVariantMap")
    def runSlash(self, text):
        t = (text or "").strip()
        name, _, arg = t[1:].partition(" ")
        arg = arg.strip()
        c = self._slash_lookup(name)
        if c is None:
            return {"ok": False}
        name = c["cmd"][1:]
        if c["kind"] == "skill":
            ask = arg or self.tr("按这个 skill 的流程来做")
            return {"ok": True, "send": "%s\n\n（先用 run_skill('%s') 读这个 skill，再照它做。）" % (ask, name)}
        fn = getattr(self, "_slash_" + name.replace("-", "_"), None)
        if fn is None:
            return {"ok": False}
        res = fn(arg) or {}
        res.setdefault("ok", True)
        return res

    # ---- 会话 ----
    def _slash_clear(self, arg):
        self.newSession()

    def _slash_resume(self, arg):
        return {"ui": "open_palette"}

    def _slash_rename(self, arg):
        if not arg:
            return {"keep": "/rename "}
        self.renameSession(float(self._active), arg)
        self.toast.emit(self.tr("已重命名为") + " " + arg)

    def _slash_fork(self, arg):
        self.forkSession(-1)

    def _slash_compact(self, arg):
        self.menuAction("optimize")

    def _slash_context(self, arg):
        self.menuAction("tokens")

    def _slash_export(self, arg):
        self.menuAction("export")

    def _slash_copy(self, arg):
        try:
            n = max(1, int(arg or 1))
        except ValueError:
            n = 1
        rows = [i for i, it in enumerate(self._model._items) if it.get("type") == "ai"]
        texts = [md for md in (self._extract_row_markdown(i) for i in rows) if md and md.strip()]
        if len(texts) < n:
            self.toast.emit(self.tr("没有可复制的回复"))
            return
        self.copyToClipboard(texts[-n])
        self.toast.emit(self.tr("已复制回复"))

    def _slash_find(self, arg):
        return {"ui": "toggle_find"}

    # ---- 模型与模式 ----
    def _slash_model(self, arg):
        if not arg:
            return {"ui": "open_palette"}
        items = self.modelItems()
        low = arg.lower()
        hit = next((m for m in items if str(m.get("value", "")).lower() == low), None) \
            or next((m for m in items if low in str(m.get("value", "")).lower() or low in str(m.get("label", "")).lower()), None)
        if hit is None:
            self.toast.emit(self.tr("没有这个模型：") + arg)
            return {"ok": False}
        self.setModel(hit.get("value"))
        self.toast.emit(self.tr("已切换到") + " " + str(hit.get("label") or hit.get("value")))

    def _slash_effort(self, arg):
        levels = self._effort_levels()
        if not arg:
            self.toast.emit(self.tr("当前推理强度：%s；可选：%s") % (self._current_effort(), " / ".join(levels)))
            return
        if arg not in levels:
            self.toast.emit(self.tr("可选：") + " / ".join(levels))
            return {"ok": False}
        self.setReasoningEffort(arg)
        self.toast.emit(self.tr("推理强度") + "：" + arg)

    def _slash_plan(self, arg):
        return {"ui": "mode:Plan", "send": arg} if arg else {"ui": "mode:Plan"}

    def _slash_ask(self, arg):
        return {"ui": "mode:Ask", "send": arg} if arg else {"ui": "mode:Ask"}

    def _slash_agent(self, arg):
        return {"ui": "mode:Agent", "send": arg} if arg else {"ui": "mode:Agent"}

    def _slash_permissions(self, arg):
        a = arg.lower()
        self.setConfirmMode(not self._confirm_mode if a not in ("on", "off") else a == "on")

    # ---- 面板与设置 ----
    def _slash_tasks(self, arg):
        return {"ui": "open_tasks"}

    def _slash_panels(self, arg):
        return {"ui": "open_panels"}

    def _slash_library(self, arg):
        self.setLibraryOpen(True)

    def _slash_watch(self, arg):
        return {"ui": "open_watch"}

    def _slash_memory(self, arg):
        self.menuAction("memory_mgr")

    def _slash_skills(self, arg):
        self.menuAction("skills")

    def _slash_config(self, arg):
        self.menuAction("settings")

    def _slash_theme(self, arg):
        self.setAppTheme("noir" if self._app_theme == "day" else "day")

    def _slash_voice(self, arg):
        self.triggerVoiceDictation()

    def _slash_stop(self, arg):
        if self._running:
            self.stop()

    def _slash_status(self, arg):
        st = {}
        try:
            st = self.inspectorState() or {}
        except Exception:
            pass
        try:
            from houdini_agent.meshy.telemetry import app_version
            ver = app_version()
        except Exception:
            ver = "?"
        lines = [
            self.tr("版本") + "：%s" % ver,
            self.tr("模型") + "：%s · %s" % (self._get_provider_label(), self._model_name),
            self.tr("推理强度") + "：%s" % self._current_effort(),
            self.tr("Houdini") + "：%s" % (st.get("instanceLabel") or self.tr("未连接") if st.get("houdiniConnected") else self.tr("未连接")),
            self.tr("场景") + "：%s" % (st.get("hipPath") or "—"),
            self.tr("上下文") + "：%s" % (st.get("ctxText") or "—"),
            self.tr("执行前确认") + "：%s" % ("ON" if self._confirm_mode else "OFF"),
            self.tr("长期记忆") + "：%s" % ("ON" if self._memory_enabled else "OFF"),
        ]
        self._info(self.tr("状态"), "\n".join(lines))

    def _slash_help(self, arg):
        rows = ["%s %s — %s" % (c["cmd"], c["args"], c["desc"]) if c["args"] else "%s — %s" % (c["cmd"], c["desc"])
                for c in self._slash_table() if c["kind"] == "builtin"]
        rows.append("")
        rows.append(self.tr("每个 Skill 也可以用 /<skill 名> [要求] 直接调用。"))
        self._info(self.tr("斜杠命令"), "\n".join(rows))

    # ---- 交给 Agent 的 ----
    def _slash_init(self, arg):
        return {"send": _INIT_PROMPT + ("\n\n补充要求：" + arg if arg else "")}

    def _slash_recap(self, arg):
        return {"send": _RECAP_PROMPT}

