// Editor state, hierarchy and GameObject tools, scenes, play mode, compile, console.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Compilation;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.SceneManagement;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    public static partial class Tools
    {
        public static string RenderPipelineName()
        {
            var rp = GraphicsSettings.currentRenderPipeline;
            if (rp == null) return "Built-in";
            string n = rp.GetType().Name;
            if (n.Contains("Universal")) return "URP";
            if (n.Contains("HD")) return "HDRP";
            return n;
        }

        static object GetEditorState(Dictionary<string, object> a)
        {
            var scenes = new List<object>();
            for (int i = 0; i < SceneManager.sceneCount; i++)
            {
                var s = SceneManager.GetSceneAt(i);
                scenes.Add(new Dictionary<string, object>
                {
                    ["name"] = s.name, ["path"] = s.path, ["loaded"] = s.isLoaded, ["dirty"] = s.isDirty,
                    ["roots"] = s.isLoaded ? s.rootCount : 0, ["active"] = s == SceneManager.GetActiveScene(),
                });
            }
            var d = new Dictionary<string, object>
            {
                ["unity"] = Application.unityVersion, ["project"] = Path.GetDirectoryName(Application.dataPath),
                ["render_pipeline"] = RenderPipelineName(), ["color_space"] = PlayerSettings.colorSpace.ToString(),
                ["build_target"] = EditorUserBuildSettings.activeBuildTarget.ToString(), ["scenes"] = scenes,
                ["selection"] = Selection.gameObjects.Select(PathOf).Take(50).ToList(),
                ["selected_assets"] = Selection.assetGUIDs.Select(AssetDatabase.GUIDToAssetPath).Take(50).ToList(),
                ["playing"] = EditorApplication.isPlaying, ["paused"] = EditorApplication.isPaused, ["compiling"] = EditorApplication.isCompiling,
                ["object_count"] = AllObjects().Count(),
            };
            var stage = PrefabStageUtility.GetCurrentPrefabStage();
            if (stage != null) d["prefab_stage"] = stage.assetPath;
            var sv = SceneView.lastActiveSceneView;
            if (sv != null)
                d["scene_view"] = new Dictionary<string, object>
                {
                    ["pivot"] = Value(sv.pivot, 0), ["rotation"] = Value(sv.rotation, 0), ["size"] = Math.Round(sv.size, 3),
                    ["camera_position"] = Value(sv.camera.transform.position, 0), ["orthographic"] = sv.orthographic,
                };
            return Ok(d);
        }

        static object ListObjects(Dictionary<string, object> a)
        {
            string name = Str(a, "name_filter");
            string comp = Str(a, "component");
            string tag = Str(a, "tag");
            string root = Str(a, "root").Trim('/');
            bool inactive = Bool(a, "include_inactive", true);
            bool selected = Bool(a, "selected_only");
            int limit = Math.Min(Int(a, "limit", 200), 1000);
            var sel = new HashSet<GameObject>(Selection.gameObjects);
            var rows = new List<object>();
            int total = 0;
            foreach (var go in AllObjects())
            {
                if (!inactive && !go.activeInHierarchy) continue;
                if (selected && !sel.Contains(go)) continue;
                string path = PathOf(go);
                if (root.Length > 0 && path != root && !path.StartsWith(root + "/")) continue;
                if (name.Length > 0 && go.name.IndexOf(name, StringComparison.OrdinalIgnoreCase) < 0) continue;
                if (tag.Length > 0 && !go.CompareTag(tag)) continue;
                var comps = go.GetComponents<Component>().Where(c => c != null).Select(c => c.GetType().Name).ToList();
                if (comp.Length > 0 && !comps.Any(c => c.IndexOf(comp, StringComparison.OrdinalIgnoreCase) >= 0)) continue;
                total++;
                if (rows.Count >= limit) continue;
                var row = new Dictionary<string, object>
                {
                    ["path"] = path, ["active"] = go.activeSelf, ["components"] = comps.Where(c => c != "Transform").ToList(),
                };
                if (go.transform.childCount > 0) row["children"] = go.transform.childCount;
                if (PrefabUtility.IsAnyPrefabInstanceRoot(go)) row["prefab"] = PrefabUtility.GetPrefabAssetPathOfNearestInstanceRoot(go);
                if (!go.CompareTag("Untagged")) row["tag"] = go.tag;
                rows.Add(row);
            }
            return Ok(new Dictionary<string, object> { ["objects"] = rows, ["total"] = total, ["truncated"] = total > rows.Count });
        }

        static object GetObject(Dictionary<string, object> a)
        {
            var go = Find(Str(a, "object"));
            if (go == null) return Err("找不到对象 " + Str(a, "object") + "（用 unity_list_objects 查路径）");
            var t = go.transform;
            var want = StrList(a, "components");
            int depth = Int(a, "depth", 2);
            var comps = new List<object>();
            var counts = new Dictionary<string, int>();
            foreach (var c in go.GetComponents<Component>())
            {
                if (c == null)
                {
                    comps.Add(new Dictionary<string, object> { ["type"] = "(Missing Script)" });
                    continue;
                }
                string tn = c.GetType().Name;
                counts[tn] = counts.TryGetValue(tn, out int k) ? k + 1 : 0;
                string key = counts[tn] == 0 ? tn : tn + "#" + counts[tn];
                var row = new Dictionary<string, object> { ["type"] = key };
                if (c is Behaviour b) row["enabled"] = b.enabled;
                if (c is Renderer r) row["enabled"] = r.enabled;
                if (want.Contains(key) || want.Contains(tn) || want.Contains("*")) row["properties"] = ReadProps(c, depth);
                comps.Add(row);
            }
            var d = new Dictionary<string, object>
            {
                ["path"] = PathOf(go), ["instance_id"] = go.GetInstanceID(), ["active_self"] = go.activeSelf, ["active_in_hierarchy"] = go.activeInHierarchy,
                ["tag"] = go.tag, ["layer"] = LayerMask.LayerToName(go.layer), ["static"] = go.isStatic, ["scene"] = go.scene.path,
                ["position"] = Value(t.position, 0), ["rotation"] = Value(t.eulerAngles, 0), ["lossy_scale"] = Value(t.lossyScale, 0),
                ["local_position"] = Value(t.localPosition, 0), ["local_rotation"] = Value(t.localEulerAngles, 0), ["local_scale"] = Value(t.localScale, 0),
                ["children"] = Enumerable.Range(0, Math.Min(t.childCount, 100)).Select(i => t.GetChild(i).name).ToList(), ["components"] = comps,
            };
            var renderers = go.GetComponentsInChildren<Renderer>();
            if (renderers.Length > 0)
            {
                var bounds = renderers[0].bounds;
                foreach (var r in renderers) bounds.Encapsulate(r.bounds);
                d["bounds"] = Value(bounds, 0);
            }
            if (PrefabUtility.IsPartOfPrefabInstance(go)) d["prefab"] = PrefabUtility.GetPrefabAssetPathOfNearestInstanceRoot(go);
            return Ok(d);
        }

        public static void ApplyTransform(Transform t, Dictionary<string, object> a)
        {
            if (Has(a, "position") && TryVec3(a["position"], out var p)) t.position = p;
            if (Has(a, "local_position") && TryVec3(a["local_position"], out var lp)) t.localPosition = lp;
            if (Has(a, "offset") && TryVec3(a["offset"], out var o)) t.position += o;
            if (Has(a, "rotation") && TryVec3(a["rotation"], out var r)) t.rotation = Quaternion.Euler(r);
            if (Has(a, "local_rotation") && TryVec3(a["local_rotation"], out var lr)) t.localRotation = Quaternion.Euler(lr);
            if (Has(a, "scale") && TryVec3(a["scale"], out var s)) t.localScale = s;
        }

        /// {"Light": {"m_Intensity": 2}, "MeshRenderer": {"m_Materials": ["Assets/M/Rock.mat"]}}
        public static Dictionary<string, object> ApplyComponentProps(GameObject go, Dictionary<string, object> props)
        {
            var errors = new Dictionary<string, object>();
            if (props == null) return errors;
            foreach (var kv in props)
            {
                Object target = kv.Key == "GameObject" ? (Object)go : FindComponent(go, kv.Key);
                if (target == null)
                {
                    errors[kv.Key] = "对象上没有这个组件";
                    continue;
                }
                if (!(kv.Value is Dictionary<string, object> values))
                {
                    errors[kv.Key] = "值要是 {属性: 值}";
                    continue;
                }
                foreach (var e in WriteProps(target, values)) errors[kv.Key + "." + e.Key] = e.Value;
            }
            return errors;
        }

        public static List<string> AddComponents(GameObject go, IEnumerable<string> names, Dictionary<string, object> errors)
        {
            var added = new List<string>();
            foreach (string n in names)
            {
                var type = FindType(n, typeof(Component));
                if (type == null)
                {
                    errors["add:" + n] = "找不到组件类型（脚本没编译通过或名字不对）";
                    continue;
                }
                if (Undo.AddComponent(go, type) == null) errors["add:" + n] = "Unity 拒绝添加（可能和已有组件冲突）";
                else added.Add(type.Name);
            }
            return added;
        }

        static object CreateObject(Dictionary<string, object> a)
        {
            GameObject go;
            string asset = Str(a, "asset");
            string prim = Str(a, "primitive").ToLowerInvariant();
            if (asset.Length > 0)
            {
                var src = AssetDatabase.LoadAssetAtPath<GameObject>(asset);
                if (src == null) return Err("不是预制体或模型：" + asset);
                go = (GameObject)PrefabUtility.InstantiatePrefab(src);
            }
            else if (prim.Length > 0)
            {
                if (!Enum.TryParse(prim, true, out PrimitiveType pt)) return Err("primitive 可选 cube / sphere / capsule / cylinder / plane / quad");
                go = GameObject.CreatePrimitive(pt);
            }
            else
            {
                go = new GameObject();
            }
            Undo.RegisterCreatedObjectUndo(go, "Houdini Agent create");
            if (Has(a, "name")) go.name = Str(a, "name");
            else if (asset.Length == 0 && prim.Length == 0) go.name = "GameObject";
            if (Has(a, "parent"))
            {
                var parent = Find(Str(a, "parent"));
                if (parent == null) return Err("找不到父对象 " + Str(a, "parent"));
                Undo.SetTransformParent(go.transform, parent.transform, "Houdini Agent parent");
                go.transform.localPosition = Vector3.zero;
                go.transform.localRotation = Quaternion.identity;
            }
            ApplyTransform(go.transform, a);
            if (Has(a, "tag")) go.tag = Str(a, "tag");
            if (Has(a, "layer")) go.layer = LayerMask.NameToLayer(Str(a, "layer"));
            if (Has(a, "static")) go.isStatic = Bool(a, "static");
            var errors = new Dictionary<string, object>();
            var added = AddComponents(go, StrList(a, "components"), errors);
            foreach (var e in ApplyComponentProps(go, Dict(a, "properties"))) errors[e.Key] = e.Value;
            EditorSceneManager.MarkSceneDirty(go.scene);
            var d = new Dictionary<string, object> { ["path"] = PathOf(go), ["instance_id"] = go.GetInstanceID(), ["added_components"] = added };
            if (errors.Count > 0) d["errors"] = errors;
            return Ok(d);
        }

        static object ModifyObjects(Dictionary<string, object> a)
        {
            var missing = new List<string>();
            var objs = FindMany(StrList(a, "objects"), missing);
            if (objs.Count == 0) return Err("一个对象都没找到：" + string.Join(", ", missing));
            var errors = new Dictionary<string, object>();
            GameObject parent = null;
            bool reparent = a.ContainsKey("parent");
            if (reparent && !string.IsNullOrEmpty(Str(a, "parent")))
            {
                parent = Find(Str(a, "parent"));
                if (parent == null) return Err("找不到父对象 " + Str(a, "parent"));
            }
            var results = new List<object>();
            foreach (var go in objs)
            {
                Undo.RecordObject(go, "Houdini Agent modify");
                Undo.RecordObject(go.transform, "Houdini Agent modify");
                if (reparent) Undo.SetTransformParent(go.transform, parent != null ? parent.transform : null, true, "Houdini Agent parent");
                ApplyTransform(go.transform, a);
                if (Has(a, "name")) go.name = Str(a, "name");
                if (Has(a, "active")) go.SetActive(Bool(a, "active"));
                if (Has(a, "tag")) go.tag = Str(a, "tag");
                if (Has(a, "layer")) go.layer = LayerMask.NameToLayer(Str(a, "layer"));
                if (Has(a, "static")) go.isStatic = Bool(a, "static");
                var local = new Dictionary<string, object>();
                AddComponents(go, StrList(a, "add_components"), local);
                foreach (string rc in StrList(a, "remove_components"))
                {
                    var c = FindComponent(go, rc);
                    if (c == null) local["remove:" + rc] = "对象上没有这个组件";
                    else Undo.DestroyObjectImmediate(c);
                }
                foreach (var e in ApplyComponentProps(go, Dict(a, "properties"))) local[e.Key] = e.Value;
                foreach (var e in local) errors[go.name + ": " + e.Key] = e.Value;
                EditorSceneManager.MarkSceneDirty(go.scene);
                results.Add(PathOf(go));
            }
            var d = new Dictionary<string, object> { ["modified"] = results };
            if (missing.Count > 0) d["missing"] = missing;
            if (errors.Count > 0) d["property_errors"] = errors;
            return Ok(d);
        }

        static object DeleteObjects(Dictionary<string, object> a)
        {
            var missing = new List<string>();
            var objs = FindMany(StrList(a, "objects"), missing);
            var deleted = new List<string>();
            foreach (var go in objs)
            {
                if (go == null) continue;      // already gone with a deleted parent
                var scene = go.scene;
                deleted.Add(PathOf(go));
                Undo.DestroyObjectImmediate(go);
                EditorSceneManager.MarkSceneDirty(scene);
            }
            var d = new Dictionary<string, object> { ["deleted"] = deleted };
            if (missing.Count > 0) d["missing"] = missing;
            return Ok(d);
        }

        static object SelectObjects(Dictionary<string, object> a)
        {
            var missing = new List<string>();
            var objs = FindMany(StrList(a, "objects"), missing);
            Selection.objects = objs.Cast<Object>().ToArray();
            if (objs.Count > 0 && Bool(a, "focus", true) && SceneView.lastActiveSceneView != null) SceneView.lastActiveSceneView.FrameSelected();
            var d = new Dictionary<string, object> { ["selected"] = objs.Select(PathOf).ToList() };
            if (missing.Count > 0) d["missing"] = missing;
            return Ok(d);
        }

        // ─────────────────────────── scenes ───────────────────────────

        static object OpenScene(Dictionary<string, object> a)
        {
            string path = Str(a, "path");
            bool additive = Str(a, "mode") == "additive";
            bool create = Bool(a, "new");
            if (!additive && !Bool(a, "discard_changes"))
            {
                var dirty = Enumerable.Range(0, SceneManager.sceneCount).Select(SceneManager.GetSceneAt).Where(s => s.isDirty).ToList();
                if (dirty.Count > 0)
                    return Err("有未保存的场景：" + string.Join(", ", dirty.Select(s => s.name == "" ? "(未命名)" : s.name))
                               + "。先 unity_save，或传 discard_changes=true 丢弃改动。");
            }
            Scene scene;
            if (create)
            {
                scene = EditorSceneManager.NewScene(Bool(a, "empty") ? NewSceneSetup.EmptyScene : NewSceneSetup.DefaultGameObjects,
                    additive ? NewSceneMode.Additive : NewSceneMode.Single);
                if (path.Length > 0)
                {
                    Directory.CreateDirectory(Path.GetDirectoryName(path) ?? "Assets");
                    if (!EditorSceneManager.SaveScene(scene, path)) return Err("保存新场景失败：" + path);
                }
            }
            else
            {
                if (!File.Exists(path)) return Err("场景不存在：" + path + "（用 unity_list_assets type=Scene 查）");
                scene = EditorSceneManager.OpenScene(path, additive ? OpenSceneMode.Additive : OpenSceneMode.Single);
            }
            return Ok(new Dictionary<string, object> { ["scene"] = scene.path, ["name"] = scene.name, ["roots"] = scene.rootCount });
        }

        static object Save(Dictionary<string, object> a)
        {
            string path = Str(a, "path");
            var saved = new List<string>();
            for (int i = 0; i < SceneManager.sceneCount; i++)
            {
                var s = SceneManager.GetSceneAt(i);
                if (!s.isLoaded || !s.isDirty) continue;
                if (string.IsNullOrEmpty(s.path))
                {
                    if (path.Length == 0) return Err("当前场景还没有文件名：传 path，如 Assets/Scenes/Main.unity");
                    Directory.CreateDirectory(Path.GetDirectoryName(path) ?? "Assets");
                    if (!EditorSceneManager.SaveScene(s, path)) return Err("保存失败：" + path);
                    saved.Add(path);
                }
                else
                {
                    if (!EditorSceneManager.SaveScene(s)) return Err("保存失败：" + s.path);
                    saved.Add(s.path);
                }
            }
            var stage = PrefabStageUtility.GetCurrentPrefabStage();
            if (stage != null && stage.scene.isDirty)
            {
                PrefabUtility.SaveAsPrefabAsset(stage.prefabContentsRoot, stage.assetPath);
                saved.Add(stage.assetPath);
            }
            AssetDatabase.SaveAssets();
            return Ok(new Dictionary<string, object> { ["saved_scenes"] = saved, ["assets_saved"] = true });
        }

        // ─────────────────────────── play / compile / console ───────────────────────────

        static object Play(Dictionary<string, object> a)
        {
            string action = Str(a, "action", "enter");
            switch (action)
            {
                case "enter":
                    if (EditorApplication.isCompiling) return Err("脚本还在编译，等编译完再进 Play");
                    if (EditorUtility.scriptCompilationFailed) return Err("脚本有编译错误，进不了 Play。先用 unity_compile 看错误");
                    EditorApplication.isPlaying = true;
                    break;
                case "exit": EditorApplication.isPlaying = false; break;
                case "pause": EditorApplication.isPaused = true; break;
                case "resume": EditorApplication.isPaused = false; break;
                case "step": EditorApplication.Step(); break;
                default: return Err("action 可选 enter / exit / pause / resume / step");
            }
            var d = new Dictionary<string, object> { ["requested"] = action, ["playing"] = EditorApplication.isPlaying };
            if (action == "enter" || action == "exit")
                d["reload_domain"] = !(EditorSettings.enterPlayModeOptionsEnabled
                                       && (EditorSettings.enterPlayModeOptions & EnterPlayModeOptions.DisableDomainReload) != 0);
            return Ok(d);
        }

        static object Compile(Dictionary<string, object> a)
        {
            AssetDatabase.Refresh();
            if (Bool(a, "force")) CompilationPipeline.RequestScriptCompilation();
            return Ok(new Dictionary<string, object>
            {
                ["compiling"] = EditorApplication.isCompiling || Bool(a, "force"), ["compilation_failed"] = EditorUtility.scriptCompilationFailed,
            });
        }

        static object ReadConsole(Dictionary<string, object> a)
        {
            long after = (long)Num(a, "after_seq", 0);
            var entries = ConsoleLog.Read(after, Str(a, "level", "all"), Str(a, "filter"), Math.Min(Int(a, "limit", 100), 500));
            return Ok(new Dictionary<string, object>
            {
                ["entries"] = entries, ["last_seq"] = ConsoleLog.LastSeq, ["compilation_failed"] = EditorUtility.scriptCompilationFailed,
            });
        }
    }
}
