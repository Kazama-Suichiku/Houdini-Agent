# -*- coding: utf-8 -*-
"""UE Python API 索引：分类、搜索、查看（在 UE 里运行；只依赖标准库，unreal 由调用方传入）。

分类按类型所属的 C++ 模块（/Script/<Module>.X）归到功能领域；Engine 模块太大，再按基类与名字细分。
索引在首次调用时从运行中的 unreal 模块现建（约 1 秒），反映当前编辑器真正启用的插件与引擎版本。
"""

from __future__ import annotations

import inspect
import re

# (领域, 模块名正则)；按顺序匹配，第一个命中的生效
CATEGORIES = [
    ("pcg", "PCG 程序化生成", r"^PCG"),
    ("geometry", "几何建模与网格处理", r"^(GeometryScript|GeometryFramework|ModelingComponents|ModelingOperators|MeshModeling|"
                                  r"MeshLODToolset|MeshDescription|StaticMeshDescription|SkeletalMeshDescription|StaticMeshEditor|"
                                  r"ProceduralMeshComponent|CustomMeshComponent|InteractiveToolsFramework|EditorInteractiveToolsFramework|"
                                  r"UVEditor|SkeletalMeshModelingTools|GeometryCache|DynamicMesh)"),
    ("landscape", "地形、植被、水体与环境", r"^(Landscape|Foliage|Water|Landmass|ProceduralVegetation|DynamicWind|Volumetrics)"),
    ("world", "世界分区、关卡与图层", r"^(WorldPartition|DataLayer|LevelInstance|WorldBookmark|ActorLayerUtilities)"),
    ("import", "资产导入导出", r"^(Interchange|Datasmith|Alembic|GLTF|SpeedTree|Fab|Megascans|USD|Usd|PaperSpriteSheet|PaperTiled)"),
    ("anim", "动画、绑定与角色", r"^(Anim|IKRig|ControlRig|RigVM|RigLogic|PoseSearch|Persona|SkeletalMesh|FullBodyIK|PBIK|ACL|Optimus|"
                            r"HairStrands|Chooser|MetaHuman|FacialAnimation|LiveLink|Constraints|AnimationSharing|Mover|MotionWarping|"
                            r"AnimationWarping|Clothing|ChaosCloth|AnimationData)"),
    ("sequencer", "Sequencer、影视与渲染输出", r"^(MovieScene|Sequencer|LevelSequence|TemplateSequence|Take|ActorSequence|CinematicCamera|"
                                       r"MovieRenderPipeline|MoviePipeline|SequenceRecorder|CacheTrackRecorder|Compositing|CompositeCore|"
                                       r"Overlay|EaseCurve|CurveEditor|SequenceNavigator)"),
    ("niagara", "Niagara 特效", r"^(Niagara|Cascade)"),
    ("physics", "物理、破碎与 Dataflow", r"^(Chaos|PhysicsCore|GeometryCollection|Fracture|FieldSystem|Dataflow|ISMPool|Geometry.*Dataflow)"),
    ("audio", "音频", r"^(Audio|Metasound|Synthesis|Sound|Quartz|ResonanceAudio|WaveTable|SoundFields|AudioLink)"),
    ("ui", "UI（UMG / Slate）", r"^(UMG|Slate|CommonUI|AdvancedWidgets|WidgetCarousel|ScriptableEditorWidgets|SVGDistanceField|WidgetRegistration|ToolWidgets)"),
    ("gameplay", "玩法、AI 与输入", r"^(AIModule|NavigationSystem|StateTree|GameplayTags|GameplayTasks|GameplayAbilities|EnhancedInput|InputCore|"
                               r"InputBlueprint|Mass|SmartObject|GameplayCameras|EngineCameras|ZoneGraph|BehaviorTree|EnvironmentQuery|"
                               r"GameplayDebugger|ArchVisCharacter|CableComponent|Paper2D)"),
    ("media", "媒体播放", r"^(Media|ImgMedia|WmfMedia|AvfMedia|WebMMedia|AndroidMedia|MediaPlate)"),
    ("vp", "虚拟制片与远程控制", r"^(RemoteControl|Concert|OpenColorIO|VariantManager|ColorGrading|LightMixer|ObjectMixer)"),
    ("render", "渲染", r"^(Renderer|RenderCore|SlateRHIRenderer|VirtualTexturing|SparseVolumeTexture|NNE|MaterialBaking|ImageCore|ImageWriteQueue)"),
    ("material", "材质与贴图", r"^(MaterialEditor)"),
    ("blueprint", "蓝图（类、组件、变量、图表节点）", r"^(BlueprintGraph|Kismet|BlueprintEditorLibrary|SubobjectData|SubobjectEditor)"),
    ("editor", "编辑器框架、资产管理与脚本", r"^(UnrealEd|EditorSubsystem|EditorFramework|LevelEditor|Blutility|ToolMenus|EditorScripting|TypedElement|"
                                    r"ContentBrowser|AssetTools|AssetRegistry|AssetTags|AssetDefinition|UserAssetTags|DataValidation|"
                                    r"SourceControl|EditorConfig|PythonScriptPlugin|"
                                    r"PropertyPath|NamingTokens|ViewportInteraction|ComponentVisualizers|"
                                    r"DeveloperSettings|EngineSettings|ConsoleVariables|GlobalConfigurationData|JsonUtilities|JsonObjectGraph)"),
    ("platform", "平台与 XR", r"^(Android|Apple|GooglePAD|HeadMountedDisplay|VREditor|MRMesh|LocationServices|MobilePatching|XR|OpenXR)"),
    ("online", "网络与在线服务", r"^(Online|NetCore|CoreOnline)"),
    ("testing", "测试、调试与性能分析", r"(Test|^FunctionalTesting|^AutomationUtils|^LogVisualizer|^ChaosVD|^Trace|Insights|^RewindDebugger)"),
    ("core", "核心类型（CoreUObject）", r"^(CoreUObject|FieldNotification|LocalizableMessage|UniversalObjectLocator)$"),
]
LABELS = {k: label for k, label, _ in CATEGORIES}
# 领域 → 对应的 UE skill（run_skill 加载）；没有的领域直接用 ue_api_search / ue_api_describe
SKILLS = {"editor": "ue-editor-core", "actor": "ue-editor-core", "python": "ue-editor-core",
          "import": "ue-import", "mesh": "ue-mesh", "geometry": "ue-geometry-script", "material": "ue-materials",
          "landscape": "ue-landscape", "pcg": "ue-pcg", "world": "ue-world",
          "light": "ue-lighting-render", "render": "ue-lighting-render", "sequencer": "ue-sequencer",
          "blueprint": "ue-blueprint", "anim": "ue-animation", "niagara": "ue-niagara", "audio": "ue-niagara"}
LABELS.update({"actor": "Actor 与组件（关卡里的对象）", "mesh": "静态 / 骨骼网格资产", "light": "灯光、相机与后期",
               "engine": "引擎通用（其它）", "python": "Python 入口函数与工具类型", "delegate": "事件 / 委托签名类型",
               "other": "其它"})
_COMPILED = [(k, re.compile(p)) for k, _, p in CATEGORIES]


def _engine_category(name, bases):
    """Engine 模块（约 1900 个类型）按基类与名字细分。"""
    chain = [name] + list(bases)
    s = " ".join(chain)
    if re.search(r"Material|Texture|Substrate|Strata|RenderTarget", name):
        return "material"
    if re.search(r"Light|Camera|PostProcess|Fog|SkyAtmosphere|VolumetricCloud|Exposure|ReflectionCapture|Lumen", name):
        return "light"
    if re.search(r"StaticMesh|SkeletalMesh|Nanite|MeshLOD|LODSetting|BodySetup|Collision|InstancedStaticMesh|HierarchicalInstanced", s):
        return "mesh"
    if re.search(r"Landscape|Foliage|Grass", name):
        return "landscape"
    if re.search(r"Anim|Skeleton|Bone|Pose|Montage|BlendSpace|Curve", name):
        return "anim"
    if re.search(r"Sound|Audio|Reverb|Attenuation", name):
        return "audio"
    if re.search(r"WorldPartition|DataLayer|LevelInstance|HLOD|LevelStreaming", name):
        return "world"
    if re.search(r"Physic|Constraint|Chaos|Collision", name):
        return "physics"
    if "Actor" in bases or "ActorComponent" in bases or name in ("Actor", "ActorComponent") or name.endswith(("Actor", "Component")):
        return "actor"
    return "engine"


def categorize(name, module, bases):
    if not module:
        if bases and bases[0] in ("DelegateBase", "MulticastDelegateBase"):
            return "delegate"
        return "python"
    if module == "Engine":
        return _engine_category(name, bases)
    if module == "HoudiniAgentUE":                 # Houdini Agent 辅助插件：按库名归类，其余归编辑器
        return ("landscape" if "Landscape" in name else "blueprint" if "Blueprint" in name
                else "niagara" if "Niagara" in name else "anim" if "AnimGraph" in name else "editor")
    for key, rx in _COMPILED:
        if rx.search(module):
            return key
    return "other"


# ─────────────────────────── 运行时索引（在 UE 里） ───────────────────────────

_INDEX = {"items": None}
_BOILERPLATE = {"static_class", "static_struct", "static_enum"}     # 每个类型都有，搜索 / 说明里不列


def _module_of(obj):
    for getter in ("static_class", "static_struct", "static_enum"):
        f = getattr(obj, getter, None)
        if f is None:
            continue
        try:
            return f().get_path_name().split(".")[0].replace("/Script/", "")
        except Exception:
            pass
    return ""


def _doc_head(doc, n=160):
    doc = (doc or "").strip()
    line = doc.split("\n", 1)[0].rstrip("\r")
    return line[:n]


def _kind(unreal, obj):
    if not inspect.isclass(obj):
        return "function" if callable(obj) else "value"
    if issubclass(obj, unreal.EnumBase):
        return "enum"
    if issubclass(obj, unreal.StructBase):
        return "struct"
    if issubclass(obj, unreal.Object):
        return "class"
    return "py_class"


def build(unreal):
    """扫描 unreal 模块建索引（每个编辑器进程建一次）。"""
    if _INDEX["items"] is not None:
        return _INDEX["items"]
    items = []
    for name in dir(unreal):
        if name.startswith("_"):
            continue
        obj = getattr(unreal, name)
        kind = _kind(unreal, obj)
        module = _module_of(obj) if inspect.isclass(obj) else ""
        bases = [b.__name__ for b in obj.__mro__[1:6]] if inspect.isclass(obj) else []
        members, deprecated = [], set()
        if inspect.isclass(obj) and kind != "enum":
            for k, v in obj.__dict__.items():
                if k.startswith("_") or k in _BOILERPLATE:
                    continue
                members.append(k)
                if "deprecat" in (getattr(v, "__doc__", "") or "").lower():
                    deprecated.add(k)
        # 成员大多已弃用的类型（如 EditorStaticMeshLibrary → StaticMeshEditorSubsystem）
        mostly_dep = bool(members) and len(deprecated) >= 0.8 * len(members)
        items.append({"name": name, "kind": kind, "module": module, "bases": bases,
                      "category": categorize(name, module, bases), "members": members,
                      "deprecated_members": deprecated, "deprecated": mostly_dep,
                      "doc": _doc_head(getattr(obj, "__doc__", ""))})
    _INDEX["items"] = items
    return items


def _score(item, words):
    name = item["name"].lower()
    if "".join(words) == name:
        return 1000                                     # 「pcg graph」→ PCGGraph
    s = 0
    for w in words:
        if w == name:
            s += 100 if len(words) == 1 else 35        # 多词查询时，单个词恰好等于类名不该压过真正相关的入口
        elif w in name:
            s += 30 if name.startswith(w) else 20
        elif any(w in m.lower() for m in item["members"]):
            s += 8
        elif w in item["doc"].lower():
            s += 3
        else:
            return 0
    if item["kind"] == "class" and re.search(r"(Subsystem|Library)$", item["name"]):
        s += 6                                          # 入口类优先
    if len(words) > 1:
        dep = item.get("deprecated_members") or set()
        if any(all(w in m.lower() for w in words) for m in item["members"] if m not in dep):
            s += 40                                     # 有一个成员同时含所有词（spawn_actor_from_class）
    if item.get("deprecated"):
        s -= 25                                         # 大多已弃用的类型往后放
    return s - len(name) / 100.0                        # 同分时短名字（更通用的类型）在前


def _member_hits(item, words):
    """命中的成员：优先含有「类名里没有的词」的成员，再按命中词数排序。"""
    name = item["name"].lower()
    extra = [w for w in words if w not in name] or words
    dep = item.get("deprecated_members") or set()
    scored = []
    for m in item["members"]:
        if m in dep:
            continue
        ml = m.lower()
        k = sum(2 for w in extra if w in ml) + sum(1 for w in words if w in ml)
        if k:
            scored.append((-k, m))
    return [m for _, m in sorted(scored)][:8]


def search(unreal, query, category="", kind="", limit=25):
    items = build(unreal)
    words = [w for w in re.split(r"[\s,]+", str(query or "").lower()) if w]
    out = []
    for it in items:
        if category and it["category"] != category:
            continue
        if kind and it["kind"] != kind:
            continue
        sc = _score(it, words) if words else 1
        if sc:
            hits = _member_hits(it, words) if words else []
            out.append((sc, it, hits))
    out.sort(key=lambda x: (-x[0], x[1]["name"]))
    return {"total": len(out), "results": [
        dict({"name": it["name"], "kind": it["kind"], "category": it["category"], "module": it["module"],
              "doc": it["doc"], "matching_members": hits},
             **({"skill": SKILLS[it["category"]]} if it["category"] in SKILLS else {}),
             **({"deprecated": "大部分成员已弃用，优先用同领域的 Subsystem"} if it.get("deprecated") else {}))
        for _, it, hits in out[:max(1, min(int(limit or 25), 100))]]}


_ENTRY_BASES = {"BlueprintFunctionLibrary", "EditorSubsystem", "EngineSubsystem", "WorldSubsystem",
                "EditorSubsystemBlueprintLibrary", "LocalPlayerSubsystem", "GameInstanceSubsystem"}


def _is_entry(it):
    """入口类型：函数库、子系统（不含大多已弃用的）。"""
    return (it["kind"] == "class" and not it.get("deprecated")
            and (bool(_ENTRY_BASES & set(it["bases"])) or re.search(r"(Subsystem|Library|Utilities|Helpers)$", it["name"])))


def categories(unreal):
    """各领域的类型数与主要入口（子系统、函数库，按方法数从多到少）。"""
    items = build(unreal)
    stats = {}
    for it in items:
        st = stats.setdefault(it["category"], {"label": LABELS.get(it["category"], it["category"]), "count": 0,
                                               "entry_points": []})
        if it["category"] in SKILLS:
            st["skill"] = SKILLS[it["category"]]
        st["count"] += 1
        if _is_entry(it):
            st["entry_points"].append((len(it["members"]), it["name"]))
    for st in stats.values():
        st["entry_points"] = [n for _, n in sorted(st["entry_points"], key=lambda x: (-x[0], x[1]))][:20]
    return dict(sorted(stats.items(), key=lambda kv: -kv[1]["count"]))


def describe(unreal, name, member_filter="", limit=80):
    """一个类型（或 Class.member）的完整说明：文档、基类、方法签名与属性。"""
    cls_name, _, member = str(name or "").partition(".")
    obj = getattr(unreal, cls_name, None)
    if obj is None:
        return {"error": "unreal 里没有 %s（先用 ue_api_search 搜）" % cls_name}
    if member:
        m = getattr(obj, member, None)
        if m is None:
            return {"error": "%s 没有成员 %s" % (cls_name, member)}
        return {"name": name, "doc": (getattr(m, "__doc__", "") or "").replace("\r", "").strip()[:4000]}
    kind = _kind(unreal, obj)
    module = _module_of(obj) if inspect.isclass(obj) else ""
    out = {"name": cls_name, "kind": kind, "module": module,
           "category": categorize(cls_name, module, [b.__name__ for b in obj.__mro__[1:6]] if inspect.isclass(obj) else []),
           "doc": (getattr(obj, "__doc__", "") or "").strip()[:3000]}
    if not inspect.isclass(obj):
        return out
    out["bases"] = [b.__name__ for b in obj.__mro__[1:8]]
    if kind == "enum":
        out["values"] = [k for k in obj.__dict__ if k.isupper()][:200]
        return out
    f = str(member_filter or "").lower()
    methods, props = [], []
    for k, v in obj.__dict__.items():
        if k.startswith("_") or k in _BOILERPLATE or (f and f not in k.lower()):
            continue
        doc = (getattr(v, "__doc__", "") or "").strip()
        if callable(v) or type(v).__name__ in ("method_descriptor", "builtin_function_or_method"):
            m = {"name": k, "signature": _doc_head(doc, 300), "doc": doc.replace("\r", "")[:600]}
            if "deprecat" in doc.lower():
                m["deprecated"] = True
            methods.append(m)
        else:
            props.append({"name": k, "doc": _doc_head(doc, 300)})
    out["methods"] = methods[:limit]
    out["properties"] = props[:limit]
    if len(methods) > limit or len(props) > limit:
        out["truncated"] = "方法 %d / 属性 %d 个，用 member_filter 缩小范围" % (len(methods), len(props))
    # 编辑器属性（get_editor_property 可读写的）在类文档的 Editor Properties 段里
    return out
