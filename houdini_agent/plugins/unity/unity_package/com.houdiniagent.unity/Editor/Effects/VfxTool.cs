// unity_vfx_graph: VisualEffect assets and components — list / describe (exposed properties, events), create from an asset or a
// package template copy, serialized exposed-property overrides (persist in the scene, Undo-able), events and playback for previews.
// Graph editing itself has no public API in the VFX Graph package, so it is not offered.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.VFX;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    static class VfxTool
    {
        static VfxTool()
        {
            Tools.Register("vfx_graph", Run);
        }

        static object Run(Dictionary<string, object> a)
        {
            try
            {
                string action = Tools.Str(a, "action", "list");
                Undo.IncrementCurrentGroup();       // one tool call = one undo step
                Undo.SetCurrentGroupName("Houdini Agent vfx " + action);
                switch (action)
                {
                    case "list": return List(a);
                    case "describe": return Describe(a);
                    case "create": return Create(a);
                    case "set_properties": return SetProperties(a);
                    case "clear_overrides": return ClearOverrides(a);
                    case "send_event": case "play": case "stop": case "pause": case "resume": case "reinit": case "simulate": return Playback(a, action);
                }
                return Tools.Err("未知 action：" + action + "（list / describe / create / set_properties / clear_overrides / send_event / play / stop / pause / resume / reinit / simulate）");
            }
            catch (Exception e)
            {
                return Tools.Err((e.InnerException ?? e).Message);
            }
        }

        const string Package = "Packages/com.unity.visualeffectgraph";

        static bool PackageInstalled => AssetDatabase.IsValidFolder(Package);

        static List<string> Notes()
        {
            var n = new List<string>();
            if (!PackageInstalled) n.Add("工程没装 VFX Graph 包（com.unity.visualeffectgraph）：没有 .vfx 资产和模板，只能操作已有的 VisualEffect 组件");
            if (Tools.RenderPipelineName() == "Built-in") n.Add("内置渲染管线不渲染 VFX Graph（需要 URP / HDRP，且显卡支持 compute shader）；内置管线用 Particle System（unity_particles_edit）");
            if (!SystemInfo.supportsComputeShaders) n.Add("当前图形设备不支持 compute shader，VFX Graph 不会运行");
            return n;
        }

        static List<VFXExposedProperty> Exposed(VisualEffectAsset asset)
        {
            var l = new List<VFXExposedProperty>();
            if (asset != null) asset.GetExposedProperties(l);
            return l;
        }

        static List<string> Events(VisualEffectAsset asset)
        {
            var l = new List<string>();
            if (asset != null) asset.GetEvents(l);
            return l;
        }

        static object List(Dictionary<string, object> a)
        {
            var folders = new List<string> { Tools.Str(a, "folder", "Assets") };
            var rows = AssetDatabase.FindAssets("t:VisualEffectAsset", folders.ToArray()).Select(AssetDatabase.GUIDToAssetPath).Distinct()
                .Take(Tools.Int(a, "limit", 200)).Select(p => (object)p).ToList();
            var d = new Dictionary<string, object> { ["assets"] = rows };
            if (PackageInstalled)
                d["templates"] = AssetDatabase.FindAssets("t:VisualEffectAsset", new[] { Package }).Select(g => (object)Path.GetFileNameWithoutExtension(AssetDatabase.GUIDToAssetPath(g))).Distinct().ToList();
            d["components"] = Tools.AllObjects().Select(g => g.GetComponent<VisualEffect>()).Where(v => v != null).Take(100)
                .Select(v => (object)(Tools.PathOf(v.gameObject) + " ← " + (v.visualEffectAsset != null ? AssetDatabase.GetAssetPath(v.visualEffectAsset) : "(no asset)"))).ToList();
            var n = Notes();
            if (n.Count > 0) d["notes"] = n;
            return Tools.Ok(d);
        }

        static object TypeName(Type t) => t == null ? "?" : t == typeof(float) ? "float" : t == typeof(int) ? "int" : t == typeof(uint) ? "uint" : t == typeof(bool) ? "bool" : t.Name;

        static object Current(VisualEffect v, string n, Type t)
        {
            try
            {
                if (t == typeof(float)) return v.HasFloat(n) ? Tools.R(v.GetFloat(n)) : null;
                if (t == typeof(int)) return v.HasInt(n) ? v.GetInt(n) : (object)null;
                if (t == typeof(uint)) return v.HasUInt(n) ? v.GetUInt(n) : (object)null;
                if (t == typeof(bool)) return v.HasBool(n) ? v.GetBool(n) : (object)null;
                if (t == typeof(Vector2)) return v.HasVector2(n) ? Tools.Value(v.GetVector2(n), 0) : null;
                if (t == typeof(Vector3)) return v.HasVector3(n) ? Tools.Value(v.GetVector3(n), 0) : null;
                if (t == typeof(Vector4) || t == typeof(Color)) return v.HasVector4(n) ? Tools.Value(v.GetVector4(n), 0) : null;
                if (t == typeof(AnimationCurve)) return v.HasAnimationCurve(n) ? v.GetAnimationCurve(n).keys.Select(k => (object)new[] { Tools.R(k.time), Tools.R(k.value) }).ToList() : null;
                if (t == typeof(Gradient))
                    return v.HasGradient(n) ? v.GetGradient(n).colorKeys.Select(k => (object)new object[] { Tools.R(k.time), Tools.Value(k.color, 0) }).ToList() : null;
                if (typeof(Texture).IsAssignableFrom(t)) return v.HasTexture(n) ? Tools.Ref(v.GetTexture(n)) : null;
                if (t == typeof(Mesh)) return v.HasMesh(n) ? Tools.Ref(v.GetMesh(n)) : null;
            }
            catch
            {
            }
            return null;
        }

        static object Describe(Dictionary<string, object> a)
        {
            VisualEffectAsset asset;
            VisualEffect comp = null;
            if (Tools.Has(a, "object"))
            {
                var go = Tools.Find(Tools.Str(a, "object"));
                comp = go != null ? go.GetComponent<VisualEffect>() : null;
                if (comp == null) return Tools.Err("找不到 VisualEffect 组件：" + Tools.Str(a, "object"));
                asset = comp.visualEffectAsset;
            }
            else
            {
                asset = AssetDatabase.LoadAssetAtPath<VisualEffectAsset>(Tools.Str(a, "asset"));
                if (asset == null) return Tools.Err("给 object（VisualEffect 所在对象）或 asset（.vfx 路径）");
            }
            var overridden = comp != null ? Overrides(comp) : new Dictionary<string, bool>();
            var props = Exposed(asset).Select(p => (object)new Dictionary<string, object>
            {
                ["name"] = p.name, ["type"] = TypeName(p.type),
                ["value"] = comp != null ? Current(comp, p.name, p.type) : null,
                ["overridden"] = comp != null ? overridden.TryGetValue(p.name, out bool o) && o : (object)null,
            }).ToList();
            var d = new Dictionary<string, object>
            {
                ["asset"] = asset != null ? AssetDatabase.GetAssetPath(asset) : null, ["exposed_properties"] = props, ["events"] = Events(asset),
            };
            if (comp != null)
            {
                d["object"] = Tools.PathOf(comp.gameObject);
                d["alive_particles"] = comp.aliveParticleCount;
                d["paused"] = comp.pause;
                d["play_rate"] = Tools.R(comp.playRate);
                d["initial_event"] = comp.initialEventName;
                d["culled"] = comp.culled;
            }
            if (asset == null) d["note"] = "组件没有指定 .vfx 资产";
            var n = Notes();
            if (n.Count > 0) d["notes"] = n;
            return Tools.Ok(d);
        }

        static object Create(Dictionary<string, object> a)
        {
            VisualEffectAsset asset = null;
            string copied = null;
            if (Tools.Has(a, "template"))
            {
                if (!PackageInstalled) return Tools.Err("没装 VFX Graph 包，没有模板");
                string t = Tools.Str(a, "template");
                var src = AssetDatabase.FindAssets("t:VisualEffectAsset", new[] { Package }).Select(AssetDatabase.GUIDToAssetPath)
                    .FirstOrDefault(p => string.Equals(Path.GetFileNameWithoutExtension(p), t, StringComparison.OrdinalIgnoreCase));
                if (src == null)
                    return Tools.Err("没有模板 " + t + "（可选：" + string.Join(", ", AssetDatabase.FindAssets("t:VisualEffectAsset", new[] { Package })
                        .Select(g => Path.GetFileNameWithoutExtension(AssetDatabase.GUIDToAssetPath(g)))) + "）");
                string dest = Tools.Str(a, "asset_path", "Assets/VFX/" + Path.GetFileName(src));
                if (!dest.StartsWith("Assets/") || !dest.EndsWith(".vfx")) return Tools.Err("asset_path 要是 Assets/…/X.vfx");
                EnsureFolder(Path.GetDirectoryName(dest).Replace('\\', '/'));
                dest = AssetDatabase.GenerateUniqueAssetPath(dest);
                if (!AssetDatabase.CopyAsset(src, dest)) return Tools.Err("复制模板失败：" + src + " → " + dest);
                asset = AssetDatabase.LoadAssetAtPath<VisualEffectAsset>(dest);
                copied = dest;
            }
            else if (Tools.Has(a, "asset"))
            {
                asset = AssetDatabase.LoadAssetAtPath<VisualEffectAsset>(Tools.Str(a, "asset"));
                if (asset == null) return Tools.Err("不是 .vfx 资产：" + Tools.Str(a, "asset"));
            }
            else return Tools.Err("给 asset（已有 .vfx）或 template（复制 VFX Graph 包自带的模板）");
            var d = new Dictionary<string, object> { ["asset"] = AssetDatabase.GetAssetPath(asset) };
            if (copied != null) d["copied_template_to"] = copied;
            if (Tools.Bool(a, "no_object"))
            {
                d["success"] = true;
                return d;
            }
            var go = new GameObject(Tools.Str(a, "name", Path.GetFileNameWithoutExtension(AssetDatabase.GetAssetPath(asset))));
            Undo.RegisterCreatedObjectUndo(go, "Houdini Agent VFX");
            if (Tools.Has(a, "parent"))
            {
                var parent = Tools.Find(Tools.Str(a, "parent"));
                if (parent == null) return Tools.Err("找不到父对象 " + Tools.Str(a, "parent"));
                Undo.SetTransformParent(go.transform, parent.transform, "Houdini Agent parent");
                go.transform.localPosition = Vector3.zero;
            }
            Tools.ApplyTransform(go.transform, a);
            var v = Undo.AddComponent<VisualEffect>(go);
            v.visualEffectAsset = asset;
            EditorUtility.SetDirty(v);
            d["object"] = Tools.PathOf(go);
            d["instance_id"] = go.GetInstanceID();
            if (Tools.Dict(a, "properties") is Dictionary<string, object> props)
            {
                var errs = Write(v, props);
                if (errs.Count > 0) d["errors"] = errs;
            }
            d["exposed_properties"] = Exposed(asset).Select(p => (object)(p.name + ":" + TypeName(p.type))).ToList();
            d["events"] = Events(asset);
            var n = Notes();
            if (n.Count > 0) d["notes"] = n;
            EditorSceneManager.MarkSceneDirty(go.scene);
            d["success"] = true;
            return d;
        }

        static void EnsureFolder(string folder)
        {
            if (AssetDatabase.IsValidFolder(folder)) return;
            string parent = Path.GetDirectoryName(folder)?.Replace('\\', '/');
            if (string.IsNullOrEmpty(parent)) throw new Exception("文件夹要在 Assets 下：" + folder);
            EnsureFolder(parent);
            AssetDatabase.CreateFolder(parent, Path.GetFileName(folder));
        }

        // ─────────────────────────── exposed property overrides (serialized property sheet) ───────────────────────────

        static string Sheet(Type t)
        {
            if (t == typeof(float)) return "m_Float";
            if (t == typeof(Vector2)) return "m_Vector2f";
            if (t == typeof(Vector3)) return "m_Vector3f";
            if (t == typeof(Vector4) || t == typeof(Color)) return "m_Vector4f";
            if (t == typeof(uint)) return "m_Uint";
            if (t == typeof(int)) return "m_Int";
            if (t == typeof(bool)) return "m_Bool";
            if (t == typeof(AnimationCurve)) return "m_AnimationCurve";
            if (t == typeof(Gradient)) return "m_Gradient";
            if (t == typeof(Matrix4x4)) return "m_Matrix4x4f";
            if (typeof(Object).IsAssignableFrom(t)) return "m_NamedObject";
            return null;
        }

        static Dictionary<string, bool> Overrides(VisualEffect v)
        {
            var d = new Dictionary<string, bool>();
            var so = new SerializedObject(v);
            foreach (var s in new[] { "m_Float", "m_Vector2f", "m_Vector3f", "m_Vector4f", "m_Uint", "m_Int", "m_Bool", "m_AnimationCurve", "m_Gradient", "m_Matrix4x4f", "m_NamedObject" })
            {
                var arr = so.FindProperty("m_PropertySheet." + s + ".m_Array");
                if (arr == null) continue;
                for (int i = 0; i < arr.arraySize; i++)
                {
                    var e = arr.GetArrayElementAtIndex(i);
                    d[e.FindPropertyRelative("m_Name").stringValue] = e.FindPropertyRelative("m_Overridden").boolValue;
                }
            }
            return d;
        }

        static AnimationCurve Curve(object v)
        {
            var keys = new List<Keyframe>();
            foreach (var k in (IList)v)
            {
                var kl = (IList)k;
                keys.Add(new Keyframe(Tools.F(kl[0]), Tools.F(kl[1])));
            }
            var c = new AnimationCurve(keys.ToArray());
            for (int i = 0; i < c.length; i++) c.SmoothTangents(i, 0);
            return c;
        }

        static Gradient GradientOf(object v)
        {
            IList ck = v as IList, ak = null;
            if (v is Dictionary<string, object> d)
            {
                ck = d.TryGetValue("colors", out var c) ? c as IList : null;
                ak = d.TryGetValue("alphas", out var al) ? al as IList : null;
            }
            if (ck == null) throw new Exception("渐变写法：[[t, 颜色], …] 或 {colors: [[t, 颜色]…], alphas: [[t, a]…]}");
            var colors = new List<GradientColorKey>();
            var alphas = new List<GradientAlphaKey>();
            foreach (IList k in ck)
            {
                var col = (Color)Tools.ConvertValue(k[1], typeof(Color));
                colors.Add(new GradientColorKey(col, Tools.F(k[0])));
                if (ak == null) alphas.Add(new GradientAlphaKey(col.a, Tools.F(k[0])));
            }
            if (ak != null)
                foreach (IList k in ak) alphas.Add(new GradientAlphaKey(Tools.F(k[1]), Tools.F(k[0])));
            var g = new Gradient();
            g.SetKeys(colors.Take(8).ToArray(), alphas.Take(8).ToArray());
            return g;
        }

        /// values {exposed name: value}; null value removes the override. Returns errors per name.
        static Dictionary<string, object> Write(VisualEffect v, Dictionary<string, object> values)
        {
            var errors = new Dictionary<string, object>();
            var types = Exposed(v.visualEffectAsset).ToDictionary(p => p.name, p => p.type);
            var so = new SerializedObject(v);
            foreach (var kv in values)
            {
                try
                {
                    if (!types.TryGetValue(kv.Key, out var t))
                        throw new Exception("资产没有暴露这个属性（可用：" + string.Join(", ", types.Keys) + "）");
                    string sheet = Sheet(t);
                    if (sheet == null || sheet == "m_Matrix4x4f") throw new Exception("不支持写 " + t.Name + " 类型");
                    var arr = so.FindProperty("m_PropertySheet." + sheet + ".m_Array");
                    SerializedProperty e = null;
                    for (int i = 0; i < arr.arraySize; i++)
                        if (arr.GetArrayElementAtIndex(i).FindPropertyRelative("m_Name").stringValue == kv.Key)
                        {
                            e = arr.GetArrayElementAtIndex(i);
                            break;
                        }
                    if (kv.Value == null)
                    {
                        if (e != null) e.FindPropertyRelative("m_Overridden").boolValue = false;
                        continue;
                    }
                    if (e == null)
                    {
                        arr.arraySize++;
                        e = arr.GetArrayElementAtIndex(arr.arraySize - 1);
                        e.FindPropertyRelative("m_Name").stringValue = kv.Key;
                    }
                    var val = e.FindPropertyRelative("m_Value");
                    switch (sheet)
                    {
                        case "m_Float": val.floatValue = Tools.F(kv.Value); break;
                        case "m_Int": val.intValue = Convert.ToInt32(kv.Value); break;
                        case "m_Uint": val.longValue = Convert.ToUInt32(kv.Value); break;
                        case "m_Bool": val.boolValue = Convert.ToBoolean(kv.Value); break;
                        case "m_Vector2f": val.vector2Value = (Vector2)Tools.ConvertValue(kv.Value, typeof(Vector2)); break;
                        case "m_Vector3f": val.vector3Value = (Vector3)Tools.ConvertValue(kv.Value, typeof(Vector3)); break;
                        case "m_Vector4f":
                            val.vector4Value = kv.Value is string || (kv.Value is IList l && l.Count == 3)
                                ? (Vector4)(Color)Tools.ConvertValue(kv.Value, typeof(Color))
                                : (Vector4)Tools.ConvertValue(kv.Value, typeof(Vector4));
                            break;
                        case "m_AnimationCurve": val.animationCurveValue = Curve(kv.Value); break;
                        case "m_Gradient": val.gradientValue = GradientOf(kv.Value); break;
                        case "m_NamedObject": val.objectReferenceValue = Tools.ResolveObject(kv.Value as string, t); break;
                    }
                    e.FindPropertyRelative("m_Overridden").boolValue = true;
                }
                catch (Exception ex)
                {
                    errors[kv.Key] = (ex.InnerException ?? ex).Message;
                }
            }
            so.ApplyModifiedProperties();      // records Undo, dirties the scene; the component picks up the sheet
            return errors;
        }

        static List<VisualEffect> Components(Dictionary<string, object> a, List<string> missing)
        {
            var objs = Tools.Has(a, "objects") ? Tools.FindMany(Tools.StrList(a, "objects"), missing)
                : Tools.Has(a, "object") ? Tools.FindMany(new[] { Tools.Str(a, "object") }, missing) : new List<GameObject>();
            var l = new List<VisualEffect>();
            foreach (var o in objs)
            {
                var v = o.GetComponent<VisualEffect>();
                if (v == null) missing.Add(Tools.PathOf(o) + "（没有 VisualEffect）");
                else l.Add(v);
            }
            return l;
        }

        static object SetProperties(Dictionary<string, object> a)
        {
            var missing = new List<string>();
            var list = Components(a, missing);
            if (list.Count == 0) return Tools.Err("没找到 VisualEffect：" + string.Join(", ", missing));
            var values = Tools.Dict(a, "properties");
            if (values == null) return Tools.Err("缺少 properties：{暴露属性名: 值}");
            var errors = new Dictionary<string, object>();
            var rows = new List<object>();
            foreach (var v in list)
            {
                foreach (var e in Write(v, values)) errors[Tools.PathOf(v.gameObject) + ":" + e.Key] = e.Value;
                rows.Add(new Dictionary<string, object>
                {
                    ["object"] = Tools.PathOf(v.gameObject),
                    ["values"] = Exposed(v.visualEffectAsset).Where(p => values.ContainsKey(p.name)).ToDictionary(p => p.name, p => Current(v, p.name, p.type)),
                });
            }
            var d = new Dictionary<string, object> { ["modified"] = rows };
            if (errors.Count > 0) d["errors"] = errors;
            if (missing.Count > 0) d["missing"] = missing;
            return Tools.Ok(d);
        }

        static object ClearOverrides(Dictionary<string, object> a)
        {
            var missing = new List<string>();
            var list = Components(a, missing);
            if (list.Count == 0) return Tools.Err("没找到 VisualEffect：" + string.Join(", ", missing));
            var names = Tools.StrList(a, "names");
            foreach (var v in list)
            {
                var so = new SerializedObject(v);
                foreach (var s in new[] { "m_Float", "m_Vector2f", "m_Vector3f", "m_Vector4f", "m_Uint", "m_Int", "m_Bool", "m_AnimationCurve", "m_Gradient", "m_Matrix4x4f", "m_NamedObject" })
                {
                    var arr = so.FindProperty("m_PropertySheet." + s + ".m_Array");
                    for (int i = 0; arr != null && i < arr.arraySize; i++)
                    {
                        var e = arr.GetArrayElementAtIndex(i);
                        if (names.Count == 0 || names.Contains(e.FindPropertyRelative("m_Name").stringValue)) e.FindPropertyRelative("m_Overridden").boolValue = false;
                    }
                }
                so.ApplyModifiedProperties();
            }
            return Tools.Ok(new Dictionary<string, object> { ["cleared"] = list.Select(v => (object)Tools.PathOf(v.gameObject)).ToList(), ["names"] = names.Count > 0 ? (object)names : "all" });
        }

        static object Playback(Dictionary<string, object> a, string action)
        {
            var missing = new List<string>();
            var list = Components(a, missing);
            if (list.Count == 0 && !Tools.Has(a, "objects") && !Tools.Has(a, "object"))
                list = Tools.AllObjects().Select(g => g.GetComponent<VisualEffect>()).Where(v => v != null).ToList();
            if (list.Count == 0) return Tools.Err("没找到 VisualEffect" + (missing.Count > 0 ? "：" + string.Join(", ", missing) : ""));
            var rows = new List<object>();
            foreach (var v in list)
            {
                switch (action)
                {
                    case "send_event":
                        string ev = Tools.Str(a, "event");
                        if (ev.Length == 0) return Tools.Err("send_event 要 event（事件名，见 describe 的 events）");
                        v.SendEvent(ev);
                        break;
                    case "play": v.pause = false; v.Play(); break;
                    case "stop": v.Stop(); break;
                    case "pause": v.pause = true; break;
                    case "resume": v.pause = false; break;
                    case "reinit": v.Reinit(); break;
                    case "simulate":
                        float dt = (float)Tools.Num(a, "step", 1f / 60f);
                        int n = Mathf.Clamp(Mathf.CeilToInt((float)Tools.Num(a, "time", 1) / dt), 1, 10000);
                        if (Tools.Bool(a, "restart", true)) v.Reinit();
                        v.Simulate(dt, (uint)n);
                        break;
                }
                rows.Add(new Dictionary<string, object> { ["object"] = Tools.PathOf(v.gameObject), ["alive_particles"] = v.aliveParticleCount, ["paused"] = v.pause });
            }
            SceneView.RepaintAll();
            var d = new Dictionary<string, object> { ["effects"] = rows };
            if (action == "simulate" || action == "send_event")
                d["note"] = "VFX Graph 在 GPU 上、随 Unity 的帧循环模拟：aliveParticleCount 过一两帧才更新；编辑模式下只有场景 / 游戏视图在刷新（Unity 窗口在前台）时才推进，" +
                            "Unity 在后台时截图看不到粒子——用 unity_play(action='enter') 后再 unity_capture_view(source='camera')，看完退出 Play";
            if (missing.Count > 0) d["missing"] = missing;
            var notes = Notes();
            if (notes.Count > 0) d["notes"] = notes;
            return Tools.Ok(d);
        }
    }
}
