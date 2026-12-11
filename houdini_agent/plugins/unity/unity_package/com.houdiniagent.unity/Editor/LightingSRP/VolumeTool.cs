// unity_post_processing: SRP (URP / HDRP) Volumes and Volume profiles — create volumes, add / modify / remove overrides by type name,
// parameters set by reflection over VolumeParameter fields. Compiles only when com.unity.render-pipelines.core is installed.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    static class VolumeTool
    {
        static VolumeTool()
        {
            Tools.Register("post_processing", Run);
        }

        static object Run(Dictionary<string, object> a)
        {
            try
            {
                string action = Tools.Str(a, "action", "describe");
                Undo.IncrementCurrentGroup();       // one tool call = one undo step
                Undo.SetCurrentGroupName("Houdini Agent post-processing " + action);
                switch (action)
                {
                    case "describe": return Describe(a);
                    case "list_types": return ListTypes();
                    case "create_volume": return CreateVolume(a);
                    case "set_overrides": return SetOverrides(a);
                }
                return Tools.Err("未知 action：" + action + "（describe / list_types / create_volume / set_overrides）");
            }
            catch (Exception e)
            {
                return Tools.Err((e.InnerException ?? e).Message);
            }
        }

        static IEnumerable<Type> ComponentTypes()
        {
            string rp = Tools.RenderPipelineName();
            foreach (var t in TypeCache.GetTypesDerivedFrom<VolumeComponent>())
            {
                if (t.IsAbstract || t.GetCustomAttribute<ObsoleteAttribute>() != null || t.GetCustomAttribute<HideInInspector>() != null) continue;
                string ns = t.Namespace ?? "";
                if (ns.Contains("Universal") && rp != "URP") continue;
                if (ns.Contains("HighDefinition") && rp != "HDRP") continue;
                yield return t;
            }
        }

        static Type FindComponentType(string name)
        {
            var all = TypeCache.GetTypesDerivedFrom<VolumeComponent>().Where(t => !t.IsAbstract).ToList();
            var hits = all.Where(t => t.FullName == name || string.Equals(t.Name, name, StringComparison.OrdinalIgnoreCase)).ToList();
            if (hits.Count == 0) throw new Exception("没有 Volume 覆盖类型 " + name + "（action=list_types 看可用的）");
            string rp = Tools.RenderPipelineName();
            return hits.FirstOrDefault(t => (t.Namespace ?? "").Contains(rp == "URP" ? "Universal" : rp == "HDRP" ? "HighDefinition" : "\u0000")) ?? hits[0];
        }

        static IEnumerable<FieldInfo> ParamFields(Type t) =>
            t.GetFields(BindingFlags.Public | BindingFlags.Instance).Where(f => typeof(VolumeParameter).IsAssignableFrom(f.FieldType));

        static Type ValueType(Type paramType)
        {
            for (var t = paramType; t != null; t = t.BaseType)
                if (t.IsGenericType && t.GetGenericTypeDefinition() == typeof(VolumeParameter<>)) return t.GetGenericArguments()[0];
            return null;
        }

        static object ParamValue(VolumeParameter p)
        {
            var prop = p.GetType().GetProperty("value", BindingFlags.Public | BindingFlags.Instance);
            try
            {
                return prop != null ? Tools.Value(prop.GetValue(p), 1) : null;
            }
            catch
            {
                return "?";
            }
        }

        static Dictionary<string, object> DescribeComponent(VolumeComponent c, bool all)
        {
            var ps = new Dictionary<string, object>();
            foreach (var f in ParamFields(c.GetType()))
            {
                var p = (VolumeParameter)f.GetValue(c);
                if (p == null || (!all && !p.overrideState)) continue;
                ps[f.Name] = all ? new Dictionary<string, object> { ["override"] = p.overrideState, ["value"] = ParamValue(p) } : ParamValue(p);
            }
            return new Dictionary<string, object> { ["type"] = c.GetType().Name, ["active"] = c.active, ["parameters"] = ps };
        }

        static Dictionary<string, object> DescribeProfile(VolumeProfile p, bool all) => new Dictionary<string, object>
        {
            ["asset"] = AssetDatabase.GetAssetPath(p), ["overrides"] = p.components.Where(c => c != null).Select(c => (object)DescribeComponent(c, all)).ToList(),
        };

        static object Describe(Dictionary<string, object> a)
        {
            bool all = Tools.Bool(a, "all_parameters");
            if (Tools.Has(a, "profile"))
            {
                var prof = AssetDatabase.LoadAssetAtPath<VolumeProfile>(Tools.Str(a, "profile"));
                if (prof == null) return Tools.Err("不是 VolumeProfile：" + Tools.Str(a, "profile"));
                return Tools.Ok(DescribeProfile(prof, all));
            }
            var vols = Tools.AllObjects().SelectMany(g => g.GetComponents<Volume>()).ToList();
            var rows = vols.Select(v => (object)new Dictionary<string, object>
            {
                ["path"] = Tools.PathOf(v.gameObject), ["enabled"] = v.enabled && v.gameObject.activeInHierarchy, ["global"] = v.isGlobal,
                ["priority"] = Tools.R(v.priority), ["weight"] = Tools.R(v.weight), ["blend_distance"] = Tools.R(v.blendDistance),
                ["profile"] = v.sharedProfile != null ? DescribeProfile(v.sharedProfile, all) : null,
            }).ToList();
            var d = new Dictionary<string, object> { ["render_pipeline"] = Tools.RenderPipelineName(), ["volumes"] = rows };
            var cam = Camera.main;
            if (cam != null && Tools.RenderPipelineName() == "URP")
            {
                var t = Tools.FindType("UniversalAdditionalCameraData");
                var data = t != null ? cam.GetComponent(t) : null;
                var prop = t?.GetProperty("renderPostProcessing");
                d["main_camera_post_processing"] = data != null && prop != null ? prop.GetValue(data) : (object)false;
            }
            if (Tools.RenderPipelineName() == "Built-in") d["note"] = "当前是内置管线：SRP Volume 不起作用（内置管线后处理用 Post Processing Stack v2）";
            return Tools.Ok(d);
        }

        static object ListTypes()
        {
            var rows = ComponentTypes().OrderBy(t => t.Namespace).ThenBy(t => t.Name).Select(t => (object)new Dictionary<string, object>
            {
                ["type"] = t.Name, ["namespace"] = t.Namespace, ["parameters"] = ParamFields(t).Select(f => f.Name + ":" + (ValueType(f.FieldType)?.Name ?? f.FieldType.Name)).ToList(),
            }).ToList();
            return Tools.Ok(new Dictionary<string, object> { ["render_pipeline"] = Tools.RenderPipelineName(), ["types"] = rows });
        }

        static VolumeProfile NewProfile(string path)
        {
            if (!path.StartsWith("Assets/") || !path.EndsWith(".asset")) throw new Exception("profile_path 要是 Assets/…/X.asset");
            var existing = AssetDatabase.LoadAssetAtPath<VolumeProfile>(path);
            if (existing != null) return existing;
            EnsureFolder(System.IO.Path.GetDirectoryName(path).Replace('\\', '/'));
            var p = ScriptableObject.CreateInstance<VolumeProfile>();
            AssetDatabase.CreateAsset(p, path);
            return p;
        }

        static void EnsureFolder(string folder)
        {
            if (AssetDatabase.IsValidFolder(folder)) return;
            string parent = System.IO.Path.GetDirectoryName(folder)?.Replace('\\', '/');
            if (string.IsNullOrEmpty(parent)) throw new Exception("文件夹要在 Assets 下：" + folder);
            EnsureFolder(parent);
            AssetDatabase.CreateFolder(parent, System.IO.Path.GetFileName(folder));
        }

        static object CreateVolume(Dictionary<string, object> a)
        {
            string name = Tools.Str(a, "name", Tools.Bool(a, "global", true) ? "Global Volume" : "Local Volume");
            VolumeProfile profile;
            if (Tools.Has(a, "profile"))
            {
                profile = AssetDatabase.LoadAssetAtPath<VolumeProfile>(Tools.Str(a, "profile"));
                if (profile == null) return Tools.Err("不是 VolumeProfile：" + Tools.Str(a, "profile"));
            }
            else profile = NewProfile(Tools.Str(a, "profile_path", "Assets/Settings/" + name.Replace(" ", "_") + "_Profile.asset"));
            var go = new GameObject(name);
            Undo.RegisterCreatedObjectUndo(go, "Houdini Agent volume");
            if (Tools.Has(a, "parent"))
            {
                var parent = Tools.Find(Tools.Str(a, "parent"));
                if (parent == null) return Tools.Err("找不到父对象 " + Tools.Str(a, "parent"));
                Undo.SetTransformParent(go.transform, parent.transform, "Houdini Agent parent");
            }
            var v = Undo.AddComponent<Volume>(go);
            v.isGlobal = Tools.Bool(a, "global", true);
            v.priority = (float)Tools.Num(a, "priority", 0);
            v.weight = (float)Tools.Num(a, "weight", 1);
            v.blendDistance = (float)Tools.Num(a, "blend_distance", 0);
            v.sharedProfile = profile;
            if (!v.isGlobal)
            {
                var objs = Tools.FindMany(Tools.StrList(a, "bounds_of"), new List<string>());
                Bounds? b = null;
                foreach (var r in objs.SelectMany(o => o.GetComponentsInChildren<Renderer>()))
                {
                    if (b == null) b = r.bounds;
                    else
                    {
                        var bb = b.Value;
                        bb.Encapsulate(r.bounds);
                        b = bb;
                    }
                }
                Vector3 size = b.HasValue ? b.Value.size : new Vector3(10, 10, 10);
                if (Tools.Has(a, "size") && Tools.TryVec3(a["size"], out var s)) size = s;
                go.transform.position = b.HasValue ? b.Value.center : Vector3.zero;
                var box = Undo.AddComponent<BoxCollider>(go);
                box.isTrigger = true;
                box.size = size;
            }
            if (Tools.Has(a, "position") && Tools.TryVec3(a["position"], out var p)) go.transform.position = p;
            var d = new Dictionary<string, object> { ["path"] = Tools.PathOf(go), ["global"] = v.isGlobal, ["profile"] = AssetDatabase.GetAssetPath(profile) };
            if (Tools.Has(a, "overrides") || Tools.Has(a, "remove"))
                foreach (var kv in Apply(profile, a)) d[kv.Key] = kv.Value;
            else d["camera"] = CameraPost(a);
            EditorSceneManager.MarkSceneDirty(go.scene);
            d["success"] = true;
            return d;
        }

        static object SetOverrides(Dictionary<string, object> a)
        {
            VolumeProfile profile;
            if (Tools.Has(a, "profile"))
            {
                profile = AssetDatabase.LoadAssetAtPath<VolumeProfile>(Tools.Str(a, "profile"));
                if (profile == null) return Tools.Err("不是 VolumeProfile：" + Tools.Str(a, "profile"));
            }
            else
            {
                var vols = Tools.Has(a, "volume")
                    ? new List<Volume> { Tools.Find(Tools.Str(a, "volume"))?.GetComponent<Volume>() }
                    : Tools.AllObjects().SelectMany(g => g.GetComponents<Volume>()).Where(x => x.isGlobal).ToList();
                if (vols.Count != 1 || vols[0] == null)
                    return Tools.Err(Tools.Has(a, "volume") ? "找不到 Volume " + Tools.Str(a, "volume") : "给 volume 或 profile（场景里全局 Volume 不是正好一个）");
                var v = vols[0];
                if (v.sharedProfile == null)
                {
                    Undo.RecordObject(v, "Houdini Agent volume profile");
                    v.sharedProfile = NewProfile("Assets/Settings/" + v.gameObject.name.Replace(" ", "_") + "_Profile.asset");
                }
                profile = v.sharedProfile;
            }
            var d = Apply(profile, a);
            d["success"] = true;
            return d;
        }

        static Dictionary<string, object> Apply(VolumeProfile profile, Dictionary<string, object> a)
        {
            var errors = new Dictionary<string, object>();
            bool isAsset = AssetDatabase.Contains(profile);
            Undo.RecordObject(profile, "Houdini Agent volume overrides");
            if (Tools.Dict(a, "overrides") is Dictionary<string, object> ov)
                foreach (var kv in ov)
                {
                    Type type;
                    try
                    {
                        type = FindComponentType(kv.Key);
                    }
                    catch (Exception e)
                    {
                        errors[kv.Key] = e.Message;
                        continue;
                    }
                    var comp = profile.components.FirstOrDefault(c => c != null && c.GetType() == type);
                    if (comp == null)
                    {
                        comp = profile.Add(type, false);
                        comp.name = type.Name;
                        if (isAsset) AssetDatabase.AddObjectToAsset(comp, profile);
                        Undo.RegisterCreatedObjectUndo(comp, "Houdini Agent volume overrides");
                    }
                    Undo.RecordObject(comp, "Houdini Agent volume overrides");
                    var values = kv.Value as Dictionary<string, object> ?? new Dictionary<string, object>();
                    var fields = ParamFields(type).ToList();
                    foreach (var pv in values)
                    {
                        if (pv.Key == "active")
                        {
                            comp.active = Convert.ToBoolean(pv.Value);
                            continue;
                        }
                        var f = fields.FirstOrDefault(x => string.Equals(x.Name, pv.Key, StringComparison.OrdinalIgnoreCase));
                        if (f == null)
                        {
                            errors[kv.Key + "." + pv.Key] = "没有这个参数（可用：" + string.Join(", ", fields.Select(x => x.Name)) + "）";
                            continue;
                        }
                        var p = (VolumeParameter)f.GetValue(comp);
                        try
                        {
                            if (pv.Value == null)
                            {
                                p.overrideState = false;
                                continue;
                            }
                            var vt = ValueType(f.FieldType);
                            var prop = p.GetType().GetProperty("value", BindingFlags.Public | BindingFlags.Instance);
                            if (vt == null || prop == null) throw new Exception("不支持的参数类型 " + f.FieldType.Name);
                            object val = vt == typeof(float) || vt == typeof(int) || vt == typeof(bool)
                                ? Convert.ChangeType(pv.Value, vt, System.Globalization.CultureInfo.InvariantCulture)
                                : Tools.ConvertValue(pv.Value, vt);
                            prop.SetValue(p, val);
                            p.overrideState = true;
                        }
                        catch (Exception e)
                        {
                            errors[kv.Key + "." + pv.Key] = (e.InnerException ?? e).Message;
                        }
                    }
                    EditorUtility.SetDirty(comp);
                }
            foreach (string r in Tools.StrList(a, "remove"))
            {
                var comp = profile.components.FirstOrDefault(c => c != null && (c.GetType().Name == r || c.GetType().FullName == r));
                if (comp == null)
                {
                    errors["remove " + r] = "profile 里没有这个覆盖";
                    continue;
                }
                profile.components.Remove(comp);
                if (isAsset) Undo.DestroyObjectImmediate(comp);
            }
            profile.isDirty = true;
            EditorUtility.SetDirty(profile);
            if (isAsset) AssetDatabase.SaveAssetIfDirty(profile);
            var d = DescribeProfile(profile, false);
            d["camera"] = CameraPost(a);
            if (errors.Count > 0) d["errors"] = errors;
            return d;
        }

        /// URP cameras render post-processing only when UniversalAdditionalCameraData.renderPostProcessing is on.
        static object CameraPost(Dictionary<string, object> a)
        {
            if (Tools.RenderPipelineName() != "URP" || !Tools.Bool(a, "camera_post_processing", true)) return null;
            var cam = Camera.main;
            if (cam == null) return "没有 Main Camera";
            var t = Tools.FindType("UniversalAdditionalCameraData");
            if (t == null) return null;
            var data = cam.GetComponent(t);
            if (data == null) data = Undo.AddComponent(cam.gameObject, t);
            var prop = t.GetProperty("renderPostProcessing");
            if (prop == null) return null;
            if (!(bool)prop.GetValue(data))
            {
                Undo.RecordObject(data, "Houdini Agent camera post-processing");
                prop.SetValue(data, true);
                EditorUtility.SetDirty(data);
                return Tools.PathOf(cam.gameObject) + "：已打开 Post Processing";
            }
            return Tools.PathOf(cam.gameObject) + "：Post Processing 已开";
        }
    }
}
