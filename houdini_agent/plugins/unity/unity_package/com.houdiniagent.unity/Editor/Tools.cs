// Tool dispatch and shared helpers: argument reading, finding GameObjects, converting values to / from JSON,
// reading and writing serialized properties.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using UnityEditor;
using UnityEngine;
using UnityEngine.SceneManagement;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    public static partial class Tools
    {
        static readonly Dictionary<string, Func<Dictionary<string, object>, object>> Table =
            new Dictionary<string, Func<Dictionary<string, object>, object>>
            {
                ["get_editor_state"] = GetEditorState,
                ["list_objects"] = ListObjects,
                ["get_object"] = GetObject,
                ["create_object"] = CreateObject,
                ["modify_objects"] = ModifyObjects,
                ["delete_objects"] = DeleteObjects,
                ["select_objects"] = SelectObjects,
                ["list_assets"] = ListAssets,
                ["get_asset"] = GetAsset,
                ["import_files"] = ImportFiles,
                ["open_scene"] = OpenScene,
                ["save"] = Save,
                ["capture_view"] = CaptureView,
                ["read_console"] = ReadConsole,
                ["play"] = Play,
                ["compile"] = Compile,
                ["compile_messages"] = a => Ok(CompileWatch.Last()),
                ["api_search"] = ApiSearch,
                ["api_describe"] = ApiDescribe,
            };

        // Feature areas live in their own assemblies (Editor/<Area>/, some only compile when an optional package
        // is installed) and add their tools here from an [InitializeOnLoad] static constructor.
        static readonly Dictionary<string, Func<Dictionary<string, object>, object>> Extra =
            new Dictionary<string, Func<Dictionary<string, object>, object>>();

        public static void Register(string name, Func<Dictionary<string, object>, object> fn)
        {
            lock (Extra) Extra[name] = fn;
        }

        public static object Dispatch(string name, Dictionary<string, object> args)
        {
            Func<Dictionary<string, object>, object> fn;
            if (!Table.TryGetValue(name, out fn))
                lock (Extra)
                    if (!Extra.TryGetValue(name, out fn))
                        return Err("unknown tool: " + name + " (its feature needs a package this project doesn't have, or the Houdini Agent package failed to compile)");
            return fn(args);
        }

        // ─────────────────────────── results ───────────────────────────

        public static Dictionary<string, object> Ok(Dictionary<string, object> result = null)
        {
            var d = new Dictionary<string, object> { ["success"] = true };
            if (result != null)
                foreach (var kv in result) d[kv.Key] = kv.Value;
            return d;
        }

        public static Dictionary<string, object> Err(string msg) =>
            new Dictionary<string, object> { ["success"] = false, ["error"] = msg };

        // ─────────────────────────── arguments ───────────────────────────

        public static bool Has(Dictionary<string, object> a, string k) => a.TryGetValue(k, out var v) && v != null;

        public static string Str(Dictionary<string, object> a, string k, string def = "") =>
            a.TryGetValue(k, out var v) && v != null ? Convert.ToString(v, CultureInfo.InvariantCulture) : def;

        public static double Num(Dictionary<string, object> a, string k, double def = 0) =>
            a.TryGetValue(k, out var v) && v != null ? Convert.ToDouble(v, CultureInfo.InvariantCulture) : def;

        public static int Int(Dictionary<string, object> a, string k, int def = 0) => (int)Num(a, k, def);

        public static bool Bool(Dictionary<string, object> a, string k, bool def = false) =>
            a.TryGetValue(k, out var v) && v != null ? Convert.ToBoolean(v, CultureInfo.InvariantCulture) : def;

        public static List<string> StrList(Dictionary<string, object> a, string k)
        {
            if (!a.TryGetValue(k, out var v) || v == null) return new List<string>();
            if (v is string s) return new List<string> { s };
            return ((IEnumerable)v).Cast<object>().Select(x => Convert.ToString(x, CultureInfo.InvariantCulture)).ToList();
        }

        public static Dictionary<string, object> Dict(Dictionary<string, object> a, string k) =>
            a.TryGetValue(k, out var v) ? v as Dictionary<string, object> : null;

        public static bool TryVec3(object v, out Vector3 r)
        {
            r = Vector3.zero;
            if (v is IList l && l.Count >= 3)
            {
                r = new Vector3(F(l[0]), F(l[1]), F(l[2]));
                return true;
            }
            if (v is double || v is long)
            {
                float f = F(v);
                r = new Vector3(f, f, f);
                return true;
            }
            return false;
        }

        public static float F(object v) => Convert.ToSingle(v, CultureInfo.InvariantCulture);

        // ─────────────────────────── GameObjects ───────────────────────────

        public static IEnumerable<GameObject> AllObjects()
        {
            var stage = UnityEditor.SceneManagement.PrefabStageUtility.GetCurrentPrefabStage();
            if (stage != null)
            {
                foreach (var t in stage.prefabContentsRoot.GetComponentsInChildren<Transform>(true)) yield return t.gameObject;
                yield break;
            }
            for (int i = 0; i < SceneManager.sceneCount; i++)
            {
                var scene = SceneManager.GetSceneAt(i);
                if (!scene.isLoaded) continue;
                foreach (var root in scene.GetRootGameObjects())
                foreach (var t in root.GetComponentsInChildren<Transform>(true))
                    yield return t.gameObject;
            }
        }

        public static string PathOf(GameObject go)
        {
            var parts = new List<string>();
            for (var t = go.transform; t != null; t = t.parent) parts.Add(t.name);
            parts.Reverse();
            return string.Join("/", parts);
        }

        /// "#1234" = instance id; "A/B/C" = hierarchy path; otherwise the first object with that name.
        public static GameObject Find(string spec)
        {
            if (string.IsNullOrEmpty(spec)) return null;
            if (spec.StartsWith("#") && int.TryParse(spec.Substring(1), out int id))
                return EditorUtility.InstanceIDToObject(id) as GameObject;
            var all = AllObjects().ToList();
            string s = spec.Trim('/');
            return all.FirstOrDefault(g => PathOf(g) == s) ?? all.FirstOrDefault(g => g.name == s);
        }

        public static List<GameObject> FindMany(IEnumerable<string> specs, List<string> missing)
        {
            var out_ = new List<GameObject>();
            foreach (string s in specs)
            {
                var g = Find(s);
                if (g == null) missing.Add(s);
                else if (!out_.Contains(g)) out_.Add(g);
            }
            return out_;
        }

        public static Type FindType(string name, Type baseType = null)
        {
            if (string.IsNullOrEmpty(name)) return null;
            Type best = null;
            foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
            {
                Type[] types;
                try
                {
                    types = asm.GetTypes();
                }
                catch (System.Reflection.ReflectionTypeLoadException e)
                {
                    types = e.Types.Where(t => t != null).ToArray();
                }
                foreach (var t in types)
                {
                    if (t.FullName != name && t.Name != name) continue;
                    if (baseType != null && !baseType.IsAssignableFrom(t)) continue;
                    if (t.FullName == name) return t;
                    if (best == null || (t.Namespace ?? "").StartsWith("UnityEngine")) best = t;
                }
            }
            return best;
        }

        /// "Light", "Light#1" (second Light), or a full type name.
        public static Component FindComponent(GameObject go, string spec)
        {
            string name = spec;
            int index = 0;
            int hash = spec.LastIndexOf('#');
            if (hash > 0 && int.TryParse(spec.Substring(hash + 1), out int i))
            {
                name = spec.Substring(0, hash);
                index = i;
            }
            var matches = go.GetComponents<Component>().Where(c => c != null && (c.GetType().Name == name || c.GetType().FullName == name)).ToList();
            return index < matches.Count ? matches[index] : null;
        }

        // ─────────────────────────── values → JSON ───────────────────────────

        public static double R(float f) => Math.Round(f, 4);

        public static object Ref(Object o)
        {
            if (o == null) return null;
            var d = new Dictionary<string, object> { ["name"] = o.name, ["type"] = o.GetType().Name };
            string path = AssetDatabase.GetAssetPath(o);
            if (!string.IsNullOrEmpty(path)) d["asset"] = path;
            else if (o is GameObject g) d["path"] = PathOf(g);
            else if (o is Component c) d["path"] = PathOf(c.gameObject);
            return d;
        }

        public static object Value(object v, int depth)
        {
            switch (v)
            {
                case null: return null;
                case string _: case bool _: case int _: case long _: case double _: return v;
                case float f: return R(f);
                case Enum e: return e.ToString();
                case Vector2 a: return new[] { R(a.x), R(a.y) };
                case Vector3 a: return new[] { R(a.x), R(a.y), R(a.z) };
                case Vector4 a: return new[] { R(a.x), R(a.y), R(a.z), R(a.w) };
                case Vector2Int a: return new[] { a.x, a.y };
                case Vector3Int a: return new[] { a.x, a.y, a.z };
                case Quaternion q: return Value(q.eulerAngles, depth);
                case Color c: return new[] { R(c.r), R(c.g), R(c.b), R(c.a) };
                case Color32 c: return new[] { c.r, c.g, c.b, c.a };
                case Rect r: return new[] { R(r.x), R(r.y), R(r.width), R(r.height) };
                case Bounds b: return new Dictionary<string, object> { ["center"] = Value(b.center, 0), ["size"] = Value(b.size, 0) };
                case Object o: return Ref(o);
            }
            if (v.GetType().IsPrimitive) return v;
            if (depth <= 0) return v.ToString();
            if (v is IDictionary dict)
            {
                var d = new Dictionary<string, object>();
                foreach (DictionaryEntry kv in dict)
                {
                    if (d.Count >= 100) break;
                    d[Convert.ToString(kv.Key, CultureInfo.InvariantCulture)] = Value(kv.Value, depth - 1);
                }
                return d;
            }
            if (v is IEnumerable seq)
                return seq.Cast<object>().Take(200).Select(x => Value(x, depth - 1)).ToList();
            var fields = new Dictionary<string, object>();
            foreach (var p in v.GetType().GetProperties(System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.Instance))
            {
                if (fields.Count >= 40 || p.GetIndexParameters().Length > 0 || !p.CanRead) continue;
                try
                {
                    fields[p.Name] = Value(p.GetValue(v), depth - 1);
                }
                catch
                {
                }
            }
            foreach (var f in v.GetType().GetFields(System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.Instance))
                if (fields.Count < 40) fields[f.Name] = Value(f.GetValue(v), depth - 1);
            return fields.Count > 0 ? (object)fields : v.ToString();
        }

        // ─────────────────────────── serialized properties ───────────────────────────

        static readonly HashSet<string> SkipProps = new HashSet<string> { "m_ObjectHideFlags", "m_CorrespondingSourceObject", "m_PrefabInstance",
            "m_PrefabAsset", "m_GameObject", "m_Script", "m_EditorHideFlags", "m_EditorClassIdentifier" };

        public static Dictionary<string, object> ReadProps(Object target, int depth, int maxProps = 120)
        {
            var so = new SerializedObject(target);
            var d = new Dictionary<string, object>();
            var it = so.GetIterator();
            bool enter = true;
            while (it.NextVisible(enter))
            {
                enter = false;
                if (SkipProps.Contains(it.propertyPath)) continue;
                if (d.Count >= maxProps)
                {
                    d["…"] = "more properties omitted";
                    break;
                }
                d[it.propertyPath] = ReadProp(it.Copy(), depth);
            }
            return d;
        }

        public static object ReadProp(SerializedProperty p, int depth)
        {
            switch (p.propertyType)
            {
                case SerializedPropertyType.Integer: return p.longValue;
                case SerializedPropertyType.Boolean: return p.boolValue;
                case SerializedPropertyType.Float: return Math.Round(p.doubleValue, 5);
                case SerializedPropertyType.String: return p.stringValue;
                case SerializedPropertyType.Color: return Value(p.colorValue, 0);
                case SerializedPropertyType.ObjectReference: return Ref(p.objectReferenceValue);
                case SerializedPropertyType.LayerMask: return p.intValue;
                case SerializedPropertyType.Enum:
                    return p.enumValueIndex >= 0 && p.enumValueIndex < p.enumNames.Length ? p.enumNames[p.enumValueIndex] : (object)p.intValue;
                case SerializedPropertyType.Vector2: return Value(p.vector2Value, 0);
                case SerializedPropertyType.Vector3: return Value(p.vector3Value, 0);
                case SerializedPropertyType.Vector4: return Value(p.vector4Value, 0);
                case SerializedPropertyType.Vector2Int: return Value(p.vector2IntValue, 0);
                case SerializedPropertyType.Vector3Int: return Value(p.vector3IntValue, 0);
                case SerializedPropertyType.Rect: return Value(p.rectValue, 0);
                case SerializedPropertyType.Bounds: return Value(p.boundsValue, 0);
                case SerializedPropertyType.Quaternion: return Value(p.quaternionValue.eulerAngles, 0);
                case SerializedPropertyType.ArraySize: return p.intValue;
                case SerializedPropertyType.Character: return ((char)p.intValue).ToString();
                case SerializedPropertyType.AnimationCurve: return "AnimationCurve(" + p.animationCurveValue.length + " keys)";
                case SerializedPropertyType.Gradient: return "Gradient";
                case SerializedPropertyType.ManagedReference: return p.managedReferenceFullTypename;
            }
            if (p.isArray && p.propertyType == SerializedPropertyType.Generic)
            {
                if (depth <= 0) return "array(" + p.arraySize + ")";
                var l = new List<object>();
                for (int i = 0; i < Math.Min(p.arraySize, 50); i++) l.Add(ReadProp(p.GetArrayElementAtIndex(i), depth - 1));
                if (p.arraySize > 50) l.Add("… " + (p.arraySize - 50) + " more");
                return l;
            }
            if (p.hasVisibleChildren)
            {
                if (depth <= 0) return p.type;
                var d = new Dictionary<string, object>();
                var end = p.GetEndProperty();
                var c = p.Copy();
                bool enter = true;
                while (c.NextVisible(enter) && !SerializedProperty.EqualContents(c, end))
                {
                    enter = false;
                    d[c.name] = ReadProp(c.Copy(), depth - 1);
                }
                return d;
            }
            return p.type;
        }

        /// Sets properties on target. Keys are serialized property paths (m_Intensity, m_Materials.Array.data[0])
        /// or C# names (intensity → m_Intensity). Returns the errors per key.
        public static Dictionary<string, object> WriteProps(Object target, Dictionary<string, object> values)
        {
            var errors = new Dictionary<string, object>();
            var so = new SerializedObject(target);
            foreach (var kv in values)
            {
                var p = ResolveProp(so, kv.Key);
                if (p == null)
                {
                    so.ApplyModifiedProperties();       // keep what was set so far; Update() below would discard it
                    if (!TrySetMember(target, kv.Key, kv.Value, out string why)) errors[kv.Key] = why;
                    so.Update();
                    continue;
                }
                try
                {
                    SetProp(p, kv.Value);
                }
                catch (Exception e)
                {
                    errors[kv.Key] = e.Message;
                }
            }
            so.ApplyModifiedProperties();
            return errors;
        }

        static SerializedProperty ResolveProp(SerializedObject so, string key)
        {
            var p = so.FindProperty(key);
            if (p != null) return p;
            if (key.Length == 0) return null;
            string m = "m_" + char.ToUpperInvariant(key[0]) + key.Substring(1);
            return so.FindProperty(m);
        }

        static bool TrySetMember(Object target, string name, object value, out string why)
        {
            why = "没有这个属性（序列化属性路径或 C# 属性名）";
            var t = target.GetType();
            var prop = t.GetProperty(name);
            var field = prop == null ? t.GetField(name) : null;
            Type type = prop?.PropertyType ?? field?.FieldType;
            if (type == null || (prop != null && !prop.CanWrite)) return false;
            try
            {
                object v = ConvertValue(value, type);
                Undo.RecordObject(target, "Houdini Agent set " + name);
                if (prop != null) prop.SetValue(target, v);
                else field.SetValue(target, v);
                EditorUtility.SetDirty(target);
                return true;
            }
            catch (Exception e)
            {
                why = e.Message;
                return false;
            }
        }

        public static object ConvertValue(object value, Type type)
        {
            if (value == null) return null;
            if (type == typeof(Vector3) && TryVec3(value, out var v3)) return v3;
            if (type == typeof(Vector2) && value is IList l2) return new Vector2(F(l2[0]), F(l2[1]));
            if (type == typeof(Vector4) && value is IList l4) return new Vector4(F(l4[0]), F(l4[1]), F(l4[2]), F(l4[3]));
            if (type == typeof(Quaternion) && TryVec3(value, out var e)) return Quaternion.Euler(e);
            if (type == typeof(Color) && value is IList c) return new Color(F(c[0]), F(c[1]), F(c[2]), c.Count > 3 ? F(c[3]) : 1f);
            if (type == typeof(Color) && value is string hex && ColorUtility.TryParseHtmlString(hex, out var col)) return col;
            if (type.IsEnum) return value is string s ? Enum.Parse(type, s, true) : Enum.ToObject(type, System.Convert.ToInt32(value));
            if (typeof(Object).IsAssignableFrom(type)) return ResolveObject(value as string, type);
            return System.Convert.ChangeType(value, type, CultureInfo.InvariantCulture);
        }

        /// Asset path ("Assets/M/Rock.mat"), "Assets/Model.fbx:SubMeshName", or a hierarchy path / name.
        public static Object ResolveObject(string spec, Type type)
        {
            if (string.IsNullOrEmpty(spec)) return null;
            type = type ?? typeof(Object);
            string sub = null;
            string path = spec;
            int colon = spec.LastIndexOf(':');
            if (colon > 2 && spec.StartsWith("Assets") || colon > 2 && spec.StartsWith("Packages"))
            {
                path = spec.Substring(0, colon);
                sub = spec.Substring(colon + 1);
            }
            if (path.StartsWith("Assets") || path.StartsWith("Packages"))
            {
                var all = AssetDatabase.LoadAllAssetsAtPath(path).Where(o => o != null && type.IsInstanceOfType(o)).ToList();
                if (sub != null) return all.FirstOrDefault(o => o.name == sub);
                var main = AssetDatabase.LoadMainAssetAtPath(path);
                return main != null && type.IsInstanceOfType(main) ? main : all.FirstOrDefault();
            }
            if (spec == "builtin:Default-Material") return AssetDatabase.GetBuiltinExtraResource<Material>("Default-Material.mat");
            var go = Find(spec);
            if (go == null) throw new Exception("找不到对象 " + spec);
            if (type.IsInstanceOfType(go)) return go;
            if (typeof(Component).IsAssignableFrom(type)) return go.GetComponent(type);
            throw new Exception(spec + " 不是 " + type.Name);
        }

        public static void SetProp(SerializedProperty p, object v)
        {
            switch (p.propertyType)
            {
                case SerializedPropertyType.Integer: p.longValue = System.Convert.ToInt64(v); return;
                case SerializedPropertyType.LayerMask: p.intValue = System.Convert.ToInt32(v); return;
                case SerializedPropertyType.Boolean: p.boolValue = System.Convert.ToBoolean(v); return;
                case SerializedPropertyType.Float: p.doubleValue = System.Convert.ToDouble(v); return;
                case SerializedPropertyType.String: p.stringValue = System.Convert.ToString(v); return;
                case SerializedPropertyType.Color: p.colorValue = (Color)ConvertValue(v, typeof(Color)); return;
                case SerializedPropertyType.Vector2: p.vector2Value = (Vector2)ConvertValue(v, typeof(Vector2)); return;
                case SerializedPropertyType.Vector3: p.vector3Value = (Vector3)ConvertValue(v, typeof(Vector3)); return;
                case SerializedPropertyType.Vector4: p.vector4Value = (Vector4)ConvertValue(v, typeof(Vector4)); return;
                case SerializedPropertyType.Quaternion: p.quaternionValue = (Quaternion)ConvertValue(v, typeof(Quaternion)); return;
                case SerializedPropertyType.ArraySize: p.intValue = System.Convert.ToInt32(v); return;
                case SerializedPropertyType.Enum:
                    if (v is string s)
                    {
                        int idx = Array.FindIndex(p.enumNames, n => string.Equals(n, s, StringComparison.OrdinalIgnoreCase));
                        if (idx < 0) idx = Array.FindIndex(p.enumDisplayNames, n => string.Equals(n, s, StringComparison.OrdinalIgnoreCase));
                        if (idx < 0) throw new Exception("可选值：" + string.Join(", ", p.enumNames));
                        p.enumValueIndex = idx;
                    }
                    else p.intValue = System.Convert.ToInt32(v);
                    return;
                case SerializedPropertyType.ObjectReference:
                    p.objectReferenceValue = ResolveObject(v as string, null);
                    return;
            }
            if (p.isArray && v is IList list)
            {
                p.arraySize = list.Count;
                for (int i = 0; i < list.Count; i++) SetProp(p.GetArrayElementAtIndex(i), list[i]);
                return;
            }
            if (v is Dictionary<string, object> d)
            {
                foreach (var kv in d)
                {
                    var child = p.FindPropertyRelative(kv.Key) ?? p.FindPropertyRelative("m_" + char.ToUpperInvariant(kv.Key[0]) + kv.Key.Substring(1));
                    if (child == null) throw new Exception(p.propertyPath + " 下没有 " + kv.Key);
                    SetProp(child, kv.Value);
                }
                return;
            }
            throw new Exception("不支持直接设置 " + p.propertyType + " 类型的属性 " + p.propertyPath);
        }
    }
}
