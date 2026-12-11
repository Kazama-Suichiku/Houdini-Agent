// unity_ui_toolkit (UIDocument + PanelSettings) and unity_ui_inspect (describe UIDocument / Canvas trees, validate UXML / USS).
// UI Toolkit is a built-in module, so this assembly always compiles; the Canvas half of describe lives in the
// uGUI area (ui_describe_canvas) and is called through Tools.Dispatch when that area is present.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.UIElements;
using static HoudiniAgent.Unity.Tools;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    static class ToolsUIToolkit
    {
        static ToolsUIToolkit()
        {
            Tools.Register("ui_toolkit", UiToolkit);
            Tools.Register("ui_inspect", UiInspect);
        }

        const string UndoName = "Houdini Agent UI Toolkit";
        const string StarterUxml =
            "<ui:UXML xmlns:ui=\"UnityEngine.UIElements\" xmlns:uie=\"UnityEditor.UIElements\">\n" +
            "    <ui:VisualElement name=\"root\" style=\"flex-grow: 1;\" />\n" +
            "</ui:UXML>\n";

        // ─────────────────────────── ui_toolkit ───────────────────────────

        static object UiToolkit(Dictionary<string, object> a)
        {
            string action = Str(a, "action", "create_document");
            if (action == "create_document") return CreateDocument(a);
            if (action == "panel_settings")
            {
                var notes = new List<string>();
                var ps = GetOrCreatePanelSettings(Str(a, "panel_settings"), notes);
                ApplyPanelSettings(ps, a);
                return Ok(new Dictionary<string, object> { ["panel_settings"] = AssetDatabase.GetAssetPath(ps), ["settings"] = PanelInfo(ps), ["notes"] = notes });
            }
            return Err("未知 action：" + action + "（create_document / panel_settings）");
        }

        static object CreateDocument(Dictionary<string, object> a)
        {
            if (EditorApplication.isPlaying) return Err("Play 模式里的改动会丢失：先退出 Play");
            var notes = new List<string>();
            string uxml = Str(a, "uxml").Replace('\\', '/');
            VisualTreeAsset vta = null;
            if (uxml.Length > 0)
            {
                if (!uxml.StartsWith("Assets/") || !uxml.EndsWith(".uxml")) return Err("uxml 要是 Assets/…/X.uxml");
                string disk = Path.Combine(ProjectRoot(), uxml);
                if (!File.Exists(disk))
                {
                    Directory.CreateDirectory(Path.GetDirectoryName(disk));
                    File.WriteAllText(disk, StarterUxml);
                    notes.Add("UXML 不存在，已写入一个最小模板：" + uxml);
                }
                var v = Validate(uxml);
                vta = AssetDatabase.LoadAssetAtPath<VisualTreeAsset>(uxml);
                if (vta == null) return Err("UXML 导入失败：" + Json.Write(v));
                if (v.TryGetValue("errors", out var errs) && errs is List<object> el && el.Count > 0) notes.Add("UXML 有导入错误，见 validation");
            }
            var ps = GetOrCreatePanelSettings(Str(a, "panel_settings"), notes);
            ApplyPanelSettings(ps, a);
            var go = new GameObject(Str(a, "name", "UIDocument"));
            if (Has(a, "parent"))
            {
                var p = Find(Str(a, "parent"));
                if (p == null)
                {
                    Object.DestroyImmediate(go);
                    return Err("找不到 parent " + Str(a, "parent"));
                }
                go.transform.SetParent(p.transform, false);
            }
            else StageUtility.PlaceGameObjectInCurrentStage(go);
            GameObjectUtility.EnsureUniqueNameForSibling(go);
            Undo.RegisterCreatedObjectUndo(go, UndoName);
            var doc = Undo.AddComponent<UIDocument>(go);
            doc.panelSettings = ps;
            if (vta != null) doc.visualTreeAsset = vta;
            if (Has(a, "sort_order")) doc.sortingOrder = (float)Num(a, "sort_order");
            EditorUtility.SetDirty(doc);
            EditorSceneManager.MarkSceneDirty(go.scene);
            return Ok(new Dictionary<string, object>
            {
                ["path"] = PathOf(go), ["instance_id"] = go.GetInstanceID(), ["uxml"] = uxml, ["panel_settings"] = AssetDatabase.GetAssetPath(ps),
                ["notes"] = notes,
                ["next"] = "改 UXML / USS 文件后用 unity_ui_inspect(action='validate') 检查导入错误，(action='describe') 看实际布局",
            });
        }

        static string ProjectRoot() => Path.GetDirectoryName(Application.dataPath);

        static PanelSettings GetOrCreatePanelSettings(string path, List<string> notes)
        {
            path = path.Replace('\\', '/');
            if (path.Length > 0)
            {
                var existing = AssetDatabase.LoadAssetAtPath<PanelSettings>(path);
                if (existing != null) return existing;
                if (!path.StartsWith("Assets/") || !path.EndsWith(".asset")) throw new Exception("panel_settings 要是 Assets/…/X.asset");
            }
            else
            {
                var guid = AssetDatabase.FindAssets("t:PanelSettings", new[] { "Assets" }).FirstOrDefault();
                if (guid != null) return AssetDatabase.LoadAssetAtPath<PanelSettings>(AssetDatabase.GUIDToAssetPath(guid));
                path = "Assets/UI/PanelSettings.asset";
            }
            EnsureFolder(Path.GetDirectoryName(path).Replace('\\', '/'));
            var ps = ScriptableObject.CreateInstance<PanelSettings>();
            ps.themeStyleSheet = EnsureTheme(notes);
            ps.scaleMode = PanelScaleMode.ScaleWithScreenSize;
            ps.referenceResolution = new Vector2Int(1920, 1080);
            ps.match = 0.5f;
            AssetDatabase.CreateAsset(ps, path);
            AssetDatabase.SaveAssets();
            notes.Add("已创建 PanelSettings：" + path + "（ScaleWithScreenSize 1920x1080）");
            return ps;
        }

        static void EnsureFolder(string folder)
        {
            if (AssetDatabase.IsValidFolder(folder)) return;
            string parent = Path.GetDirectoryName(folder).Replace('\\', '/');
            EnsureFolder(parent);
            AssetDatabase.CreateFolder(parent, Path.GetFileName(folder));
        }

        /// PanelSettings without a theme renders nothing styled (and warns): reuse the project's theme or write the default one.
        static ThemeStyleSheet EnsureTheme(List<string> notes)
        {
            var guid = AssetDatabase.FindAssets("t:ThemeStyleSheet", new[] { "Assets" }).FirstOrDefault();
            if (guid != null) return AssetDatabase.LoadAssetAtPath<ThemeStyleSheet>(AssetDatabase.GUIDToAssetPath(guid));
            const string path = "Assets/UI/UnityDefaultRuntimeTheme.tss";
            EnsureFolder("Assets/UI");
            File.WriteAllText(Path.Combine(ProjectRoot(), path), "@import url(\"unity-theme://default\");\n");
            AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceSynchronousImport);
            notes.Add("已创建默认运行时主题：" + path);
            return AssetDatabase.LoadAssetAtPath<ThemeStyleSheet>(path);
        }

        static void ApplyPanelSettings(PanelSettings ps, Dictionary<string, object> a)
        {
            Undo.RecordObject(ps, UndoName);
            if (Has(a, "scale_mode"))
            {
                string s = Str(a, "scale_mode").ToLowerInvariant();
                ps.scaleMode = s.StartsWith("constant_pixel") ? PanelScaleMode.ConstantPixelSize
                    : s.StartsWith("constant_physical") ? PanelScaleMode.ConstantPhysicalSize : PanelScaleMode.ScaleWithScreenSize;
            }
            if (Has(a, "reference_resolution") && a["reference_resolution"] is System.Collections.IList r && r.Count >= 2)
                ps.referenceResolution = new Vector2Int(Convert.ToInt32(r[0]), Convert.ToInt32(r[1]));
            if (Has(a, "match")) ps.match = Mathf.Clamp01((float)Num(a, "match"));
            if (Has(a, "scale")) ps.scale = (float)Num(a, "scale");
            if (Has(a, "panel_sort_order")) ps.sortingOrder = (float)Num(a, "panel_sort_order");
            if (Has(a, "theme"))
            {
                var t = AssetDatabase.LoadAssetAtPath<ThemeStyleSheet>(Str(a, "theme"));
                if (t == null) throw new Exception("找不到主题 " + Str(a, "theme"));
                ps.themeStyleSheet = t;
            }
            EditorUtility.SetDirty(ps);
            AssetDatabase.SaveAssetIfDirty(ps);
        }

        static Dictionary<string, object> PanelInfo(PanelSettings ps) => new Dictionary<string, object>
        {
            ["scale_mode"] = ps.scaleMode.ToString(), ["reference_resolution"] = new[] { ps.referenceResolution.x, ps.referenceResolution.y },
            ["match"] = R(ps.match), ["sort_order"] = R(ps.sortingOrder),
            ["theme"] = ps.themeStyleSheet != null ? AssetDatabase.GetAssetPath(ps.themeStyleSheet) : null,
        };

        // ─────────────────────────── ui_inspect ───────────────────────────

        static object UiInspect(Dictionary<string, object> a)
        {
            string action = Str(a, "action", "describe");
            if (action == "validate") return ValidateFiles(a);
            if (action != "describe") return Err("未知 action：" + action + "（describe / validate）");
            var docs = new List<UIDocument>();
            bool canvases = false;
            if (Has(a, "object"))
            {
                var go = Find(Str(a, "object"));
                if (go == null) return Err("找不到对象 " + Str(a, "object"));
                var doc = go.GetComponent<UIDocument>();
                if (doc != null) docs.Add(doc);
                else if (go.transform is RectTransform) canvases = true;
                else return Err(Str(a, "object") + " 既不是 UIDocument 也不在 Canvas 下");
            }
            else
            {
                docs.AddRange(Object.FindObjectsByType<UIDocument>(FindObjectsInactive.Include, FindObjectsSortMode.None).OrderBy(d => PathOf(d.gameObject)));
                canvases = Object.FindObjectsByType<Canvas>(FindObjectsInactive.Include, FindObjectsSortMode.None).Length > 0;
            }
            var res = new Dictionary<string, object>();
            int max = Math.Min(Int(a, "max_nodes", 300), 2000);
            int depth = Int(a, "depth", 12);
            Vector2Int? size = null;
            if (a.TryGetValue("size", out var sz) && sz is System.Collections.IList sl && sl.Count >= 2)
                size = new Vector2Int(Convert.ToInt32(sl[0]), Convert.ToInt32(sl[1]));
            if (docs.Count > 0 || !canvases) res["documents"] = docs.Select(d => DescribeDoc(d, depth, max, size)).ToList();
            if (canvases)
            {
                var c = Tools.Dispatch("ui_describe_canvas", a) as Dictionary<string, object>;
                if (c != null && c.TryGetValue("success", out var ok) && ok is bool okb && okb)
                {
                    c.Remove("success");
                    foreach (var kv in c) res[kv.Key] = kv.Value;
                }
                else res["canvases_error"] = c != null && c.TryGetValue("error", out var e) ? e : "uGUI 描述不可用";
            }
            return Ok(res);
        }

        static Dictionary<string, object> DescribeDoc(UIDocument doc, int depth, int max, Vector2Int? size)
        {
            var d = new Dictionary<string, object>
            {
                ["path"] = PathOf(doc.gameObject),
                ["uxml"] = doc.visualTreeAsset != null ? AssetDatabase.GetAssetPath(doc.visualTreeAsset) : null,
                ["panel_settings"] = doc.panelSettings != null ? AssetDatabase.GetAssetPath(doc.panelSettings) : null,
                ["sort_order"] = R(doc.sortingOrder),
            };
            if (doc.panelSettings != null) d["panel"] = PanelInfo(doc.panelSettings);
            var root = doc.rootVisualElement;
            if (root == null || root.panel == null)
            {
                d["error"] = doc.panelSettings == null ? "没有 PanelSettings：UIDocument 不会显示" : "没有活动面板（对象或组件未激活）";
                return d;
            }
            ForceLayout(root.panel);
            var wb = root.panel.visualTree.worldBound;
            RenderTexture temp = null;
            var ps = doc.panelSettings;
            if ((float.IsNaN(wb.width) || wb.width <= 0 || size != null) && ps.targetTexture == null)
            {
                // the panel takes its size from the Game view; with no Game view drawn yet, lay it out on a temporary
                // target texture of the requested (default: reference) resolution instead
                var s = size ?? (ps.scaleMode == PanelScaleMode.ScaleWithScreenSize ? ps.referenceResolution : new Vector2Int(1920, 1080));
                temp = new RenderTexture(Math.Max(16, s.x), Math.Max(16, s.y), 0);
                ps.targetTexture = temp;
                ApplyPanel(ps);
                ForceLayout(root.panel);
                wb = root.panel.visualTree.worldBound;
                d["layout_at"] = new[] { s.x, s.y };
            }
            try
            {
                d["panel_size"] = new[] { R(wb.width), R(wb.height) };
                if (float.IsNaN(wb.width) || wb.width <= 0) d["note"] = "布局还没算出来（面板尺寸来自 Game 视图：打开 Game 视图后再看）";
                var count = new int[1];
                d["tree"] = Node(root, depth, max, count);
                d["elements"] = count[0];
                if (count[0] >= max) d["truncated"] = true;
            }
            finally
            {
                if (temp != null)
                {
                    ps.targetTexture = null;
                    ApplyPanel(ps);
                    Object.DestroyImmediate(temp);
                }
            }
            return d;
        }

        const BindingFlags AnyMember = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;

        static void ApplyPanel(PanelSettings ps)
        {
            try
            {
                typeof(PanelSettings).GetMethod("ApplyPanelSettings", AnyMember)?.Invoke(ps, null);
            }
            catch
            {
            }
        }

        static void ForceLayout(IPanel panel)
        {
            try
            {
                panel.GetType().GetMethod("ValidateLayout", AnyMember)?.Invoke(panel, null);
            }
            catch
            {
            }
        }

        static Dictionary<string, object> Node(VisualElement ve, int depth, int max, int[] count)
        {
            count[0]++;
            var d = new Dictionary<string, object> { ["type"] = ve.GetType().Name };
            if (!string.IsNullOrEmpty(ve.name)) d["name"] = ve.name;
            var classes = ve.GetClasses().ToList();
            if (classes.Count > 0) d["classes"] = classes;
            if (ve is TextElement te && !string.IsNullOrEmpty(te.text)) d["text"] = te.text.Length > 200 ? te.text.Substring(0, 200) + "…" : te.text;
            if (ve is BindableElement be && !string.IsNullOrEmpty(be.bindingPath)) d["binding_path"] = be.bindingPath;
            var wb = ve.worldBound;
            if (!float.IsNaN(wb.width)) d["rect"] = new[] { R(wb.x), R(wb.y), R(wb.width), R(wb.height) };
            var rs = ve.resolvedStyle;
            if (rs.display == DisplayStyle.None) d["display"] = "none";
            if (rs.visibility == Visibility.Hidden) d["visibility"] = "hidden";
            if (!ve.enabledSelf) d["enabled"] = false;
            int n = ve.hierarchy.childCount;
            if (n > 0)
            {
                if (depth <= 0 || count[0] >= max) d["children_count"] = n;
                else
                {
                    var kids = new List<object>();
                    for (int i = 0; i < n && count[0] < max; i++) kids.Add(Node(ve.hierarchy[i], depth - 1, max, count));
                    d["children"] = kids;
                }
            }
            return d;
        }

        // ─────────────────────────── validate ───────────────────────────

        static object ValidateFiles(Dictionary<string, object> a)
        {
            var paths = new List<string>();
            foreach (var p in StrList(a, "paths"))
            {
                string s = p.Replace('\\', '/').TrimEnd('/');
                string disk = Path.Combine(ProjectRoot(), s);
                if (Directory.Exists(disk))         // from disk, not the AssetDatabase: files just written are not imported yet
                    paths.AddRange(Directory.GetFiles(disk, "*.*", SearchOption.AllDirectories)
                        .Where(x => x.EndsWith(".uxml") || x.EndsWith(".uss") || x.EndsWith(".tss"))
                        .Select(x => s + "/" + x.Substring(disk.Length).Replace('\\', '/').TrimStart('/')).OrderBy(x => x));
                else paths.Add(s);
            }
            if (paths.Count == 0) return Err("paths 为空：给 .uxml / .uss / .tss 文件或文件夹");
            var results = paths.Take(100).Select(p => (object)Validate(p)).ToList();
            int bad = results.Cast<Dictionary<string, object>>().Count(r => !(bool)r["ok"]);
            return Ok(new Dictionary<string, object> { ["files"] = results, ["with_errors"] = bad });
        }

        static string NoStack(string m)
        {
            int i = m.IndexOf("\n  at ", StringComparison.Ordinal);
            return (i > 0 ? m.Substring(0, i) : m).TrimEnd();
        }

        static Dictionary<string, object> Validate(string path)
        {
            var d = new Dictionary<string, object> { ["path"] = path };
            if (!File.Exists(Path.Combine(ProjectRoot(), path)))
            {
                d["ok"] = false;
                d["errors"] = new List<object> { "文件不存在" };
                return d;
            }
            long seq = ConsoleLog.LastSeq;
            AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceUpdate | ImportAssetOptions.ForceSynchronousImport);
            var errors = new List<object>();
            var warnings = new List<object>();
            var main = AssetDatabase.LoadMainAssetAtPath(path);
            if (main == null) errors.Add("导入后没有资产（文件格式错误）");
            else d["type"] = main.GetType().Name;
            if (main is VisualTreeAsset vta)
            {
                try
                {
                    var tree = vta.Instantiate();
                    int n = 0;
                    var names = new List<string>();
                    void Walk(VisualElement e)
                    {
                        n++;
                        if (!string.IsNullOrEmpty(e.name) && names.Count < 60) names.Add(e.GetType().Name + "#" + e.name);
                        for (int i = 0; i < e.hierarchy.childCount; i++) Walk(e.hierarchy[i]);
                    }
                    Walk(tree);
                    d["elements"] = n - 1;
                    d["named"] = names;
                    var sheets = vta.stylesheets.Where(s => s != null).Select(s => AssetDatabase.GetAssetPath(s)).ToList();
                    if (sheets.Count > 0) d["style_sheets"] = sheets;
                    var tpl = vta.templateDependencies.Where(t => t != null).Select(t => AssetDatabase.GetAssetPath(t)).ToList();
                    if (tpl.Count > 0) d["templates"] = tpl;
                }
                catch (Exception e)
                {
                    errors.Add("实例化失败：" + e.Message);
                }
            }
            // console messages from the import and from cloning the tree (unknown elements are reported there), then the importer log
            foreach (var l in ConsoleLog.Read(seq, "warning", null, 50))
                ((string)l["level"] == "error" ? errors : warnings).Add(NoStack((string)l["message"]));
            foreach (var log in AssetDatabase.LoadAllAssetsAtPath(path).OfType<UnityEditor.AssetImporters.ImportLog>())
                foreach (var e in log.logEntries)
                {
                    var list = (e.flags & UnityEditor.AssetImporters.ImportLogFlags.Error) != 0 ? errors : warnings;
                    if (!list.Any(x => ((string)x).Contains(e.message))) list.Add(NoStack(e.line > 0 ? "(" + e.line + ") " + e.message : e.message));
                }
            if (main is StyleSheet ss)
            {
                foreach (string flag in new[] { "importedWithErrors", "importedWithWarnings" })
                {
                    var prop = typeof(StyleSheet).GetProperty(flag, BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
                    if (prop != null && prop.GetValue(ss) is bool f && f && (flag == "importedWithErrors" ? errors.Count : warnings.Count) == 0)
                        (flag == "importedWithErrors" ? errors : warnings).Add("导入器标记了" + (flag == "importedWithErrors" ? "错误" : "警告") + "（详情见 Unity 控制台）");
                }
            }
            d["ok"] = errors.Count == 0;
            if (errors.Count > 0) d["errors"] = errors;
            if (warnings.Count > 0) d["warnings"] = warnings;
            return d;
        }
    }
}
