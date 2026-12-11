// unity_animation_clips (list / describe clips), unity_animation_clip_edit (model clip import settings, keyframed
// .anim assets, events), unity_animation_sample (pose an object with a clip in edit mode via AnimationMode).
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Animations;
using UnityEngine.Playables;
using static HoudiniAgent.Unity.Tools;
using static HoudiniAgent.Unity.AnimUtil;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    static class ClipTools
    {
        static ClipTools()
        {
            Tools.Register("animation_clips", List);
            Tools.Register("animation_clip_edit", Edit);
            Tools.Register("animation_sample", Sample);
            EditorSceneManager.sceneSaving += (s, p) => StopSampling();
            EditorApplication.playModeStateChanged += s =>
            {
                if (s == PlayModeStateChange.ExitingEditMode) StopSampling();
            };
            AssemblyReloadEvents.beforeAssemblyReload += () => StopSampling();
        }

        // ─────────────────────────── list / describe ───────────────────────────

        static object List(Dictionary<string, object> a)
        {
            string path = Str(a, "path").TrimEnd('/');
            string filter = Str(a, "name_filter");
            bool details = Bool(a, "details");
            int limit = Math.Min(Int(a, "limit", 100), 500);
            if (path.Length == 0) return Err("要 path：模型 / .anim / 文件夹");
            var files = new List<string>();
            if (AssetDatabase.IsValidFolder(path))
                files = AssetDatabase.FindAssets("t:AnimationClip", new[] { path }).Concat(AssetDatabase.FindAssets("t:Model", new[] { path }))
                    .Select(AssetDatabase.GUIDToAssetPath).Distinct().OrderBy(p => p).ToList();
            else if (AssetDatabase.LoadMainAssetAtPath(path.Split(':')[0]) != null) files.Add(path.Split(':')[0]);
            else return Err("资产或文件夹不存在：" + path);
            string only = path.Contains(":") ? path.Substring(path.LastIndexOf(':') + 1) : null;
            var rows = new List<object>();
            int total = 0;
            foreach (string f in files)
            {
                var importer = AssetImporter.GetAtPath(f) as ModelImporter;
                var clips = ClipsAt(f);
                if (clips.Count == 0 && importer == null) continue;
                var settings = importer != null ? (importer.clipAnimations.Length > 0 ? importer.clipAnimations : importer.defaultClipAnimations) : null;
                var fileClips = new List<object>();
                foreach (var c in clips)
                {
                    if (only != null && c.name != only) continue;
                    if (filter.Length > 0 && c.name.IndexOf(filter, StringComparison.OrdinalIgnoreCase) < 0) continue;
                    total++;
                    if (total > limit) continue;
                    var cd = ClipInfo(c, details);
                    var s = settings?.FirstOrDefault(x => x.name == c.name);
                    if (s != null) cd["import"] = ImportInfo(s, importer);
                    fileClips.Add(cd);
                }
                if (fileClips.Count == 0 && files.Count > 1) continue;
                var row = new Dictionary<string, object> { ["path"] = f, ["clips"] = fileClips };
                if (importer != null)
                {
                    row["animation_type"] = importer.animationType.ToString();
                    row["import_animation"] = importer.importAnimation;
                    if (importer.animationType == ModelImporterAnimationType.Human || importer.animationType == ModelImporterAnimationType.Generic)
                    {
                        row["avatar_setup"] = importer.avatarSetup.ToString();
                        if (importer.sourceAvatar != null) row["source_avatar"] = AssetDatabase.GetAssetPath(importer.sourceAvatar);
                        var av = AssetDatabase.LoadAllAssetsAtPath(f).OfType<Avatar>().FirstOrDefault();
                        if (av != null) row["avatar"] = new Dictionary<string, object> { ["name"] = av.name, ["valid"] = av.isValid, ["human"] = av.isHuman };
                    }
                    if (importer.animationType == ModelImporterAnimationType.Generic && !string.IsNullOrEmpty(importer.motionNodeName)) row["root_motion_node"] = importer.motionNodeName;
                    row["takes"] = importer.importedTakeInfos.Select(t => (object)new Dictionary<string, object>
                    {
                        ["name"] = t.name, ["start_frame"] = R(t.startTime * t.sampleRate), ["end_frame"] = R(t.stopTime * t.sampleRate), ["sample_rate"] = R(t.sampleRate),
                    }).ToList();
                    if (importer.clipAnimations.Length == 0) row["note"] = "clips 为默认（每个 take 一个），还没有自定义切分";
                }
                rows.Add(row);
            }
            return Ok(new Dictionary<string, object> { ["files"] = rows, ["total_clips"] = total, ["truncated"] = total > limit });
        }

        static Dictionary<string, object> ClipInfo(AnimationClip c, bool details)
        {
            var settings = AnimationUtility.GetAnimationClipSettings(c);
            var curves = AnimationUtility.GetCurveBindings(c);
            var refs = AnimationUtility.GetObjectReferenceCurveBindings(c);
            var d = new Dictionary<string, object>
            {
                ["name"] = c.name, ["length"] = R(c.length), ["frame_rate"] = R(c.frameRate), ["frames"] = Math.Round(c.length * c.frameRate, 2),
                ["loop_time"] = settings.loopTime, ["humanoid"] = c.isHumanMotion, ["curve_bindings"] = curves.Length + refs.Length,
            };
            if (settings.loopTime && settings.loopBlend) d["loop_pose"] = true;
            if (c.legacy) d["legacy"] = true;
            if (c.hasRootCurves || c.hasMotionCurves || c.hasGenericRootTransform)
            {
                d["root_motion"] = true;
                d["average_speed"] = Value(c.averageSpeed, 0);
                d["average_angular_speed"] = R(c.averageAngularSpeed);
            }
            var ev = AnimationUtility.GetAnimationEvents(c);
            if (ev.Length > 0)
                d["events"] = ev.Take(50).Select(e => (object)new Dictionary<string, object>
                {
                    ["time"] = R(e.time), ["function"] = e.functionName, ["string"] = e.stringParameter, ["float"] = R(e.floatParameter), ["int"] = e.intParameter,
                }).ToList();
            if (details)
            {
                d["bindings"] = curves.Concat(refs).Take(150).Select(b => (object)((b.path.Length > 0 ? b.path : "(root)") + " | " + (b.type != null ? b.type.Name : "?") + " | " + b.propertyName)).ToList();
                var paths = curves.Select(b => b.path).Distinct().Count();
                d["animated_paths"] = paths;
            }
            return d;
        }

        static Dictionary<string, object> ImportInfo(ModelImporterClipAnimation s, ModelImporter mi)
        {
            var d = new Dictionary<string, object>
            {
                ["take"] = s.takeName, ["first_frame"] = R(s.firstFrame), ["last_frame"] = R(s.lastFrame), ["loop_time"] = s.loopTime,
                ["loop_pose"] = s.loopPose, ["cycle_offset"] = R(s.cycleOffset), ["mirror"] = s.mirror,
            };
            if (mi.animationType == ModelImporterAnimationType.Human || mi.animationType == ModelImporterAnimationType.Generic)
            {
                d["root_rotation"] = new Dictionary<string, object>
                {
                    ["bake_into_pose"] = s.lockRootRotation, ["based_upon"] = s.keepOriginalOrientation ? "original" : "body_orientation", ["offset"] = R(s.rotationOffset),
                };
                d["root_y"] = new Dictionary<string, object>
                {
                    ["bake_into_pose"] = s.lockRootHeightY, ["based_upon"] = s.keepOriginalPositionY ? "original" : s.heightFromFeet ? "feet" : "center_of_mass",
                    ["offset"] = R(s.heightOffset),
                };
                d["root_xz"] = new Dictionary<string, object>
                {
                    ["bake_into_pose"] = s.lockRootPositionXZ, ["based_upon"] = s.keepOriginalPositionXZ ? "original" : "center_of_mass",
                };
            }
            if (s.events.Length > 0) d["events"] = s.events.Select(e => (object)new Dictionary<string, object> { ["normalized_time"] = R(e.time), ["function"] = e.functionName }).ToList();
            return d;
        }

        // ─────────────────────────── edit ───────────────────────────

        static object Edit(Dictionary<string, object> a)
        {
            try
            {
                switch (Str(a, "action"))
                {
                    case "import_settings": return ImportSettings(a);
                    case "create": return CreateClip(a);
                    case "set_events": return SetEvents(a);
                    default: return Err("action 可选 import_settings / create / set_events");
                }
            }
            catch (Exception e)
            {
                return Err(e.Message);
            }
        }

        static object ImportSettings(Dictionary<string, object> a)
        {
            string path = Str(a, "path");
            var mi = AssetImporter.GetAtPath(path) as ModelImporter ?? throw new Exception("不是模型文件（FBX 等）：" + path);
            var warnings = new List<string>();
            if (Has(a, "animation_type")) mi.animationType = ParseEnum<ModelImporterAnimationType>(Str(a, "animation_type"), "animation_type");
            if (Has(a, "import_animation")) mi.importAnimation = Bool(a, "import_animation");
            if (a.ContainsKey("avatar_from"))
            {
                string src = Str(a, "avatar_from");
                if (src.Length == 0 || src == path)
                {
                    mi.avatarSetup = ModelImporterAvatarSetup.CreateFromThisModel;
                    mi.sourceAvatar = null;
                }
                else
                {
                    var av = AssetDatabase.LoadAllAssetsAtPath(src).OfType<Avatar>().FirstOrDefault() ?? throw new Exception(src + " 里没有 Avatar");
                    mi.avatarSetup = ModelImporterAvatarSetup.CopyFromOther;
                    mi.sourceAvatar = av;
                }
            }
            if (Has(a, "root_motion_node")) mi.motionNodeName = Str(a, "root_motion_node");
            if (Has(a, "resample_curves")) mi.resampleCurves = Bool(a, "resample_curves");
            if (Has(a, "compression")) mi.animationCompression = ParseEnum<ModelImporterAnimationCompression>(Str(a, "compression"), "compression");

            var takes = mi.importedTakeInfos;
            var list = (mi.clipAnimations.Length > 0 ? mi.clipAnimations : mi.defaultClipAnimations).ToList();
            if (Bool(a, "replace_clips")) list.Clear();
            foreach (string rm in StrList(a, "remove_clips"))
                if (list.RemoveAll(x => x.name == rm) == 0) warnings.Add("没有片段 " + rm);
            if (a.TryGetValue("clips", out var cv) && cv != null)
            {
                if (!(cv is IList items)) throw new Exception("clips 要是列表");
                foreach (var it in items)
                {
                    var c = it as Dictionary<string, object> ?? throw new Exception("clips 每项要是对象 {name, first_frame, last_frame, ...}");
                    string name = Str(c, "name");
                    if (name.Length == 0) throw new Exception("clips 每项要 name");
                    var s = list.FirstOrDefault(x => x.name == name);
                    if (s == null)
                    {
                        string takeName = Str(c, "take", takes.Length > 0 ? takes[0].name : "");
                        var take = takes.FirstOrDefault(t => t.name == takeName);
                        if (takes.Length > 0 && take.name == null) throw new Exception("没有 take " + takeName + "。可选：" + string.Join(", ", takes.Select(t => t.name)));
                        s = new ModelImporterClipAnimation { name = name, takeName = takeName };
                        if (take.name != null)
                        {
                            s.firstFrame = (float)(take.startTime * take.sampleRate);
                            s.lastFrame = (float)(take.stopTime * take.sampleRate);
                        }
                        // new clips start with Unity's defaults for root motion (same as the Inspector "+")
                        s.keepOriginalOrientation = s.keepOriginalPositionY = s.keepOriginalPositionXZ = true;
                        list.Add(s);
                    }
                    ApplyClip(s, c, takes);
                }
            }
            mi.clipAnimations = list.ToArray();
            mi.SaveAndReimport();
            var res = List(new Dictionary<string, object> { ["path"] = path });
            if (res is Dictionary<string, object> d && warnings.Count > 0) d["warnings"] = warnings;
            return res;
        }

        static void ApplyClip(ModelImporterClipAnimation s, Dictionary<string, object> c, TakeInfo[] takes)
        {
            if (Has(c, "new_name")) s.name = Str(c, "new_name");
            if (Has(c, "take")) s.takeName = Str(c, "take");
            if (Has(c, "first_frame")) s.firstFrame = Fl(c, "first_frame");
            if (Has(c, "last_frame")) s.lastFrame = Fl(c, "last_frame");
            if (s.lastFrame <= s.firstFrame) throw new Exception(s.name + "：last_frame 要大于 first_frame");
            if (Has(c, "loop_time")) s.loopTime = Bool(c, "loop_time");
            if (Has(c, "loop_pose")) s.loopPose = Bool(c, "loop_pose");
            if (Has(c, "cycle_offset")) s.cycleOffset = Fl(c, "cycle_offset");
            if (Has(c, "mirror")) s.mirror = Bool(c, "mirror");
            var rr = Dict(c, "root_rotation");
            if (rr != null)
            {
                if (Has(rr, "bake_into_pose")) s.lockRootRotation = Bool(rr, "bake_into_pose");
                if (Has(rr, "based_upon"))
                {
                    string b = Norm(Str(rr, "based_upon"));
                    if (b != "original" && b != "bodyorientation") throw new Exception("root_rotation.based_upon 可选 original / body_orientation");
                    s.keepOriginalOrientation = b == "original";
                }
                if (Has(rr, "offset")) s.rotationOffset = Fl(rr, "offset");
            }
            var ry = Dict(c, "root_y");
            if (ry != null)
            {
                if (Has(ry, "bake_into_pose")) s.lockRootHeightY = Bool(ry, "bake_into_pose");
                if (Has(ry, "based_upon"))
                {
                    string b = Norm(Str(ry, "based_upon"));
                    if (b != "original" && b != "centerofmass" && b != "feet") throw new Exception("root_y.based_upon 可选 original / center_of_mass / feet");
                    s.keepOriginalPositionY = b == "original";
                    s.heightFromFeet = b == "feet";
                }
                if (Has(ry, "offset")) s.heightOffset = Fl(ry, "offset");
            }
            var rxz = Dict(c, "root_xz");
            if (rxz != null)
            {
                if (Has(rxz, "bake_into_pose")) s.lockRootPositionXZ = Bool(rxz, "bake_into_pose");
                if (Has(rxz, "based_upon"))
                {
                    string b = Norm(Str(rxz, "based_upon"));
                    if (b != "original" && b != "centerofmass") throw new Exception("root_xz.based_upon 可选 original / center_of_mass");
                    s.keepOriginalPositionXZ = b == "original";
                }
            }
            if (c.ContainsKey("events"))
            {
                var take = takes.FirstOrDefault(t => t.name == s.takeName);
                float rate = take.name != null ? take.sampleRate : 30f;
                float lengthSec = (s.lastFrame - s.firstFrame) / rate;
                s.events = Events(c["events"], lengthSec, rate, true);
            }
        }

        /// [{time (s) | frame | normalized_time, function, string, float, int}] → AnimationEvent[]; normalized for model clips.
        static AnimationEvent[] Events(object v, float lengthSec, float rate, bool normalized)
        {
            if (v == null) return new AnimationEvent[0];
            if (!(v is IList items)) throw new Exception("events 要是列表");
            var list = new List<AnimationEvent>();
            foreach (var it in items)
            {
                var e = it as Dictionary<string, object> ?? throw new Exception("events 每项要是对象 {time, function}");
                string fn = Str(e, "function");
                if (fn.Length == 0) throw new Exception("事件要 function（接收脚本上的方法名）");
                float sec;
                if (Has(e, "normalized_time")) sec = Fl(e, "normalized_time") * lengthSec;
                else if (Has(e, "frame")) sec = Fl(e, "frame") / rate;
                else sec = Fl(e, "time");
                list.Add(new AnimationEvent
                {
                    time = normalized ? (lengthSec > 0 ? sec / lengthSec : 0) : sec, functionName = fn, stringParameter = Str(e, "string"),
                    floatParameter = Fl(e, "float"), intParameter = Int(e, "int"),
                });
            }
            return list.ToArray();
        }

        static readonly Dictionary<string, (string prop, int n)> TransformAlias = new Dictionary<string, (string, int)>
        {
            ["localposition"] = ("m_LocalPosition", 3), ["position"] = ("m_LocalPosition", 3), ["mlocalposition"] = ("m_LocalPosition", 3),
            ["localscale"] = ("m_LocalScale", 3), ["scale"] = ("m_LocalScale", 3), ["mlocalscale"] = ("m_LocalScale", 3),
            ["localeulerangles"] = ("localEulerAnglesRaw", 3), ["rotation"] = ("localEulerAnglesRaw", 3), ["euler"] = ("localEulerAnglesRaw", 3),
            ["localeuleranglesraw"] = ("localEulerAnglesRaw", 3), ["localrotation"] = ("m_LocalRotation", 4), ["mlocalrotation"] = ("m_LocalRotation", 4),
        };

        static readonly string[] Axes = { "x", "y", "z", "w" };

        static object CreateClip(Dictionary<string, object> a)
        {
            string path = Str(a, "path");
            if (!path.StartsWith("Assets/") || !path.EndsWith(".anim", StringComparison.OrdinalIgnoreCase)) throw new Exception("path 要是 Assets/…/X.anim");
            var clip = AssetDatabase.LoadAssetAtPath<AnimationClip>(path);
            bool existed = clip != null;
            if (existed && !Bool(a, "overwrite")) throw new Exception(path + " 已存在；overwrite=true 会清掉它的曲线重写（GUID 和引用保留）");
            if (existed)
            {
                Undo.RegisterCompleteObjectUndo(clip, "Houdini Agent clip");
                clip.ClearCurves();
                AnimationUtility.SetAnimationEvents(clip, new AnimationEvent[0]);
            }
            else clip = new AnimationClip { name = Path.GetFileNameWithoutExtension(path) };
            clip.frameRate = Fl(a, "frame_rate", 60);
            clip.legacy = Bool(a, "legacy");
            if (!(a.TryGetValue("curves", out var cv) && cv is IList curves) || curves.Count == 0) throw new Exception("curves 要是非空列表");
            var written = new List<string>();
            foreach (var it in curves)
            {
                var c = it as Dictionary<string, object> ?? throw new Exception("curves 每项要是对象 {path, type, property, keys}");
                string typeName = Str(c, "type", "Transform");
                var type = typeName == "GameObject" ? typeof(GameObject) : FindType(typeName, typeof(Component)) ?? throw new Exception("找不到组件类型 " + typeName);
                string prop = Str(c, "property");
                if (prop.Length == 0) throw new Exception("curve 要 property");
                string interp = Norm(Str(c, "interpolation", "smooth"));
                if (!(c.TryGetValue("keys", out var kv) && kv is IList keys) || keys.Count == 0) throw new Exception(prop + "：keys 要是 [[time, value], ...]");
                string rel = Str(c, "path");
                // vector shorthand: Transform localPosition / rotation / scale with [x, y, z] values
                var props = new List<(string name, int comp)>();
                if (type == typeof(Transform) && TransformAlias.TryGetValue(Norm(prop.Split('.')[0]), out var alias))
                {
                    if (prop.Contains("."))
                        props.Add((alias.prop + "." + prop.Substring(prop.IndexOf('.') + 1), -1));
                    else
                        for (int i = 0; i < alias.n; i++) props.Add((alias.prop + "." + Axes[i], i));
                }
                else if (type == typeof(GameObject) && (Norm(prop) == "active" || Norm(prop) == "misactive"))
                {
                    props.Add(("m_IsActive", -1));
                    interp = "constant";
                }
                else props.Add((prop, -1));
                foreach (var (pname, comp) in props)
                {
                    var curve = new AnimationCurve();
                    foreach (var k in keys)
                    {
                        float t, v;
                        float? tin = null, tout = null;
                        if (k is IList kl && kl.Count >= 2)
                        {
                            t = F(kl[0]);
                            v = Comp(kl[1], comp, pname);
                        }
                        else if (k is Dictionary<string, object> kd)
                        {
                            t = Fl(kd, "time");
                            v = Comp(kd["value"], comp, pname);
                            if (Has(kd, "in_tangent")) tin = Fl(kd, "in_tangent");
                            if (Has(kd, "out_tangent")) tout = Fl(kd, "out_tangent");
                        }
                        else throw new Exception(pname + "：每个 key 要是 [time, value] 或 {time, value}");
                        int idx = curve.AddKey(new Keyframe(t, v));
                        if (idx < 0) throw new Exception(pname + "：time " + t + " 重复");
                        if (tin != null || tout != null)
                        {
                            var key = curve[idx];
                            if (tin != null) key.inTangent = tin.Value;
                            if (tout != null) key.outTangent = tout.Value;
                            curve.MoveKey(idx, key);
                            AnimationUtility.SetKeyLeftTangentMode(curve, idx, AnimationUtility.TangentMode.Free);
                            AnimationUtility.SetKeyRightTangentMode(curve, idx, AnimationUtility.TangentMode.Free);
                        }
                    }
                    var mode = interp switch
                    {
                        "linear" => AnimationUtility.TangentMode.Linear,
                        "constant" or "step" => AnimationUtility.TangentMode.Constant,
                        "smooth" or "auto" => AnimationUtility.TangentMode.ClampedAuto,
                        _ => throw new Exception("interpolation 可选 smooth / linear / constant"),
                    };
                    for (int i = 0; i < curve.length; i++)
                    {
                        if (AnimationUtility.GetKeyLeftTangentMode(curve, i) == AnimationUtility.TangentMode.Free) continue;
                        AnimationUtility.SetKeyLeftTangentMode(curve, i, mode);
                        AnimationUtility.SetKeyRightTangentMode(curve, i, mode);
                    }
                    AnimationUtility.SetEditorCurve(clip, EditorCurveBinding.FloatCurve(rel, type, pname), curve);
                    written.Add((rel.Length > 0 ? rel : "(root)") + " " + type.Name + "." + pname);
                }
                // a single Euler component animates the whole rotation: fill the missing axes with 0
                if (props.Count == 1 && props[0].name.StartsWith("localEulerAnglesRaw."))
                    foreach (string ax in new[] { "x", "y", "z" })
                    {
                        var b = EditorCurveBinding.FloatCurve(rel, type, "localEulerAnglesRaw." + ax);
                        if (AnimationUtility.GetEditorCurve(clip, b) == null)
                        {
                            var first = (IList)keys[0];
                            var last = (IList)keys[keys.Count - 1];
                            AnimationUtility.SetEditorCurve(clip, b, AnimationCurve.Constant(F(first[0]), F(last[0]), 0));
                        }
                    }
            }
            var settings = AnimationUtility.GetAnimationClipSettings(clip);
            settings.loopTime = Bool(a, "loop");
            AnimationUtility.SetAnimationClipSettings(clip, settings);
            if (clip.legacy) clip.wrapMode = Bool(a, "loop") ? WrapMode.Loop : WrapMode.Once;
            if (a.ContainsKey("events")) AnimationUtility.SetAnimationEvents(clip, Events(a["events"], clip.length, clip.frameRate, false));
            if (!existed)
            {
                EnsureFolder(path);
                AssetDatabase.CreateAsset(clip, path);
            }
            EditorUtility.SetDirty(clip);
            AssetDatabase.SaveAssetIfDirty(clip);
            var d = ClipInfo(clip, false);
            d["path"] = path;
            d["curves"] = written;
            d["overwritten"] = existed;
            return Ok(d);
        }

        static float Comp(object v, int comp, string pname)
        {
            if (v is IList l)
            {
                if (comp < 0 || comp >= l.Count) throw new Exception(pname + "：值的分量个数不对");
                return F(l[comp]);
            }
            if (v is bool b) return b ? 1 : 0;
            if (comp >= 0) throw new Exception(pname + "：向量属性的值要是 [x, y, z]");
            return F(v);
        }

        static object SetEvents(Dictionary<string, object> a)
        {
            string path = Str(a, "path");
            var clip = AssetDatabase.LoadAssetAtPath<AnimationClip>(path);
            if (clip == null || !path.EndsWith(".anim", StringComparison.OrdinalIgnoreCase))
                throw new Exception("set_events 只用于 .anim；模型里的片段用 action=import_settings 的 clips[].events");
            Undo.RegisterCompleteObjectUndo(clip, "Houdini Agent clip events");
            AnimationUtility.SetAnimationEvents(clip, Events(a.TryGetValue("events", out var ev) ? ev : null, clip.length, clip.frameRate, false));
            EditorUtility.SetDirty(clip);
            AssetDatabase.SaveAssetIfDirty(clip);
            return Ok(ClipInfo(clip, false));
        }

        // ─────────────────────────── sample ───────────────────────────

        static AnimationModeDriver driver;
        const string SamplingKey = "HoudiniAgent.AnimSampling";

        static AnimationModeDriver Driver()
        {
            if (driver == null)
            {
                driver = ScriptableObject.CreateInstance<AnimationModeDriver>();
                driver.name = "Houdini Agent sample";
                driver.hideFlags = HideFlags.HideAndDontSave;
            }
            return driver;
        }

        static readonly HashSet<int> registered = new HashSet<int>();
        static readonly string[] TransformProps = { "m_LocalPosition.x", "m_LocalPosition.y", "m_LocalPosition.z", "m_LocalRotation.x",
            "m_LocalRotation.y", "m_LocalRotation.z", "m_LocalRotation.w", "m_LocalScale.x", "m_LocalScale.y", "m_LocalScale.z" };

        /// Returns an action that records every transform under root with its pre-sample value, so stopping
        /// AnimationMode restores it (SamplePlayableGraph does not record what the Animator writes, and a property
        /// recorded outside a sampling block is reset by EndSampling). Null when root was already recorded.
        static Action Snapshot(GameObject root)
        {
            if (!registered.Add(root.GetInstanceID())) return null;
            var mods = new List<(EditorCurveBinding, PropertyModification)>();
            foreach (var t in root.GetComponentsInChildren<Transform>(true))
            {
                string rel = AnimationUtility.CalculateTransformPath(t, root.transform);
                var p = t.localPosition;
                var q = t.localRotation;
                var sc = t.localScale;
                float[] values = { p.x, p.y, p.z, q.x, q.y, q.z, q.w, sc.x, sc.y, sc.z };
                for (int i = 0; i < TransformProps.Length; i++)
                    mods.Add((EditorCurveBinding.FloatCurve(rel, typeof(Transform), TransformProps[i]),
                        new PropertyModification { target = t, propertyPath = TransformProps[i], value = Inv(values[i]) }));
            }
            return () =>
            {
                foreach (var (b, m) in mods) AnimationMode.AddPropertyModification(b, m, true);
            };
        }

        static readonly List<SkinnedMeshRenderer> forced = new List<SkinnedMeshRenderer>();

        public static bool StopSampling()
        {
            registered.Clear();
            foreach (var smr in forced)
                if (smr != null) smr.forceMatrixRecalculationPerRender = false;
            forced.Clear();
            bool was = false;
            if (driver != null && AnimationMode.InAnimationMode(driver))
            {
                AnimationMode.StopAnimationMode(driver);
                was = true;
            }
            else if (SessionState.GetBool(SamplingKey, false) && AnimationMode.InAnimationMode())
            {
                AnimationMode.StopAnimationMode();      // driver lost in a domain reload
                was = true;
            }
            SessionState.SetBool(SamplingKey, false);
            if (was) SceneView.RepaintAll();
            return was;
        }

        static object Sample(Dictionary<string, object> a)
        {
            if (Str(a, "action") == "stop")
                return Ok(new Dictionary<string, object> { ["stopped"] = StopSampling() });
            if (EditorApplication.isPlaying) return Err("Play 模式里不能预览采样（游戏在跑动画）；先 unity_play(action='exit')");
            var go = Find(Str(a, "object"));
            if (go == null) return Err("找不到对象 " + Str(a, "object"));
            AnimationClip clip;
            try
            {
                clip = LoadClip(Str(a, "clip"));
            }
            catch (Exception e)
            {
                return Err(e.Message);
            }
            var an = go.GetComponent<Animator>();
            if (clip.isHumanMotion && (an == null || an.avatar == null || !an.avatar.isHuman))
                return Err("Humanoid 片段要对象上有 Animator 且 avatar 是 Humanoid（unity_animator_edit 的 assign 可以加，或换成 Generic 片段）");
            float t;
            if (Has(a, "normalized_time")) t = Fl(a, "normalized_time") * clip.length;
            else if (Has(a, "frame")) t = Fl(a, "frame") / clip.frameRate;
            else t = Fl(a, "time");
            t = Mathf.Clamp(t, 0, clip.length);
            if (AnimationMode.InAnimationMode() && !AnimationMode.InAnimationMode(Driver()))
                return Err("动画窗口或 Timeline 正在预览（AnimationMode 被占用）；先在那里关掉预览，或 unity_timeline_preview(action='stop')");
            if (!AnimationMode.InAnimationMode(Driver()))
            {
                AnimationMode.StartAnimationMode(Driver());
                SessionState.SetBool(SamplingKey, true);
            }
            var restore = Snapshot(go);
            // the Animator is disabled while AnimationMode samples it, so skinned meshes would keep their old skinning
            // in off-screen renders (unity_capture_view): recompute it per render until sampling stops
            foreach (var smr in go.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                if (!smr.forceMatrixRecalculationPerRender)
                {
                    smr.forceMatrixRecalculationPerRender = true;
                    forced.Add(smr);
                }
            AnimationMode.BeginSampling();
            try
            {
                if (clip.isHumanMotion)
                {
                    // SampleAnimationClip only applies the root curves of a humanoid clip; run it through the Animator
                    var graph = PlayableGraph.Create("Houdini Agent sample");
                    try
                    {
                        var output = AnimationPlayableOutput.Create(graph, "sample", an);
                        var playable = AnimationClipPlayable.Create(graph, clip);
                        playable.SetApplyFootIK(Bool(a, "foot_ik", true));
                        output.SetSourcePlayable(playable);
                        AnimationMode.SamplePlayableGraph(graph, 0, t);
                    }
                    finally
                    {
                        graph.Destroy();
                    }
                }
                else AnimationMode.SampleAnimationClip(go, clip, t);
            }
            finally
            {
                restore?.Invoke();      // inside the sampling block: recorded outside it, EndSampling would reset the pose
                AnimationMode.EndSampling();
            }
            SceneView.RepaintAll();
            var d = new Dictionary<string, object>
            {
                ["object"] = PathOf(go), ["clip"] = ClipSpec(clip), ["time"] = R(t), ["frame"] = Math.Round(t * clip.frameRate, 2), ["length"] = R(clip.length),
                ["root_position"] = Value(go.transform.position, 0), ["root_rotation"] = Value(go.transform.eulerAngles, 0),
                ["note"] = "预览中（不改场景数据）。看图用 unity_capture_view；结束用 action='stop'（保存场景或进 Play 时也会自动停止）",
            };
            return Ok(d);
        }
    }
}
