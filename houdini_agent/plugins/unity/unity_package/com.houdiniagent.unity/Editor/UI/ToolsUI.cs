// unity_ui_edit (uGUI): canvases, EventSystem, controls from DefaultControls / TMP_DefaultControls, rects, layout,
// persistent UnityEvent listeners. Also the canvas half of unity_ui_inspect (registered as ui_describe_canvas).
// Compiles only when com.unity.ugui is installed (HAGENT_UGUI); TextMeshPro parts only with HAGENT_TMP.
#if HAGENT_UGUI
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Reflection;
using UnityEditor;
using UnityEditor.Events;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Events;
using UnityEngine.EventSystems;
using UnityEngine.UI;
#if HAGENT_TMP
using TMPro;
#endif
using static HoudiniAgent.Unity.Tools;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    static class ToolsUI
    {
        static ToolsUI()
        {
            Tools.Register("ui_edit", UiEdit);
            Tools.Register("ui_describe_canvas", DescribeCanvases);
        }

        const string UndoName = "Houdini Agent UI";

        class Batch
        {
            public readonly List<GameObject> Created = new List<GameObject>();
            public readonly List<string> Notes = new List<string>();
        }

        // ─────────────────────────── dispatch ───────────────────────────

        static object UiEdit(Dictionary<string, object> a)
        {
            if (EditorApplication.isPlaying) return Err("Play 模式里改的 UI 退出时会丢失：先 unity_play(action='exit')");
            List<Dictionary<string, object>> ops;
            if (a.TryGetValue("ops", out var o) && o is IList l) ops = l.Cast<object>().OfType<Dictionary<string, object>>().ToList();
            else ops = new List<Dictionary<string, object>> { a };
            if (ops.Count == 0) return Err("ops 为空");
            Undo.SetCurrentGroupName(UndoName);
            int group = Undo.GetCurrentGroup();
            var batch = new Batch();
            var results = new List<object>();
            int failed = 0;
            for (int i = 0; i < ops.Count; i++)
            {
                var op = ops[i];
                string kind = Str(op, "op");
                try
                {
                    var r = RunOp(kind, op, batch);
                    r["index"] = i;
                    results.Add(r);
                }
                catch (Exception e)
                {
                    failed++;
                    results.Add(new Dictionary<string, object> { ["index"] = i, ["op"] = kind, ["error"] = e.Message });
                    batch.Created.Add(null);
                }
            }
            Undo.CollapseUndoOperations(group);
            var scene = EditorSceneManager.GetActiveScene();
            if (batch.Created.Any(g => g != null) || failed < ops.Count) EditorSceneManager.MarkSceneDirty(scene);
            var res = new Dictionary<string, object> { ["results"] = results, ["failed"] = failed };
            if (batch.Notes.Count > 0) res["notes"] = batch.Notes.Distinct().ToList();
            if (failed == ops.Count) return new Dictionary<string, object> { ["success"] = false, ["error"] = "全部操作失败", ["results"] = results };
            return Ok(res);
        }

        static Dictionary<string, object> RunOp(string kind, Dictionary<string, object> op, Batch b)
        {
            switch (kind)
            {
                case "create_canvas": return CreateCanvas(op, b);
                case "event_system": return EventSystemOp(op, b);
                case "add": return AddElement(op, b);
                case "modify": return ModifyElements(op, b);
                case "wire": return Wire(op, b);
                case "import_tmp_essentials": return ImportTmpEssentials(b);
            }
            throw new Exception("未知 op：" + kind + "（create_canvas / event_system / add / modify / wire / import_tmp_essentials）");
        }

        static GameObject Resolve(string spec, Batch b)
        {
            if (spec.StartsWith("$") && int.TryParse(spec.Substring(1), out int i))
            {
                if (i < 0 || i >= b.Created.Count || b.Created[i] == null) throw new Exception(spec + "：这一批里第 " + i + " 个操作没有创建对象");
                return b.Created[i];
            }
            var go = Find(spec);
            if (go == null) throw new Exception("找不到对象 " + spec);
            return go;
        }

        static Dictionary<string, object> Done(string op, GameObject go, Batch b, Dictionary<string, object> errors = null)
        {
            b.Created.Add(go);
            var d = new Dictionary<string, object> { ["op"] = op };
            if (go != null)
            {
                d["path"] = PathOf(go);
                d["instance_id"] = go.GetInstanceID();
            }
            if (errors != null && errors.Count > 0) d["errors"] = errors;
            return d;
        }

        // ─────────────────────────── canvas / event system ───────────────────────────

        static Dictionary<string, object> CreateCanvas(Dictionary<string, object> op, Batch b)
        {
            var go = new GameObject(Str(op, "name", "Canvas"), typeof(RectTransform));
            int ui = LayerMask.NameToLayer("UI");
            if (ui >= 0) go.layer = ui;
            go.AddComponent<Canvas>();
            go.AddComponent<CanvasScaler>();
            go.AddComponent<GraphicRaycaster>();
            if (Has(op, "parent")) go.transform.SetParent(Resolve(Str(op, "parent"), b).transform, false);
            else StageUtility.PlaceGameObjectInCurrentStage(go);
            GameObjectUtility.EnsureUniqueNameForSibling(go);
            Undo.RegisterCreatedObjectUndo(go, UndoName);
            if (!Has(op, "render_mode")) op["render_mode"] = "overlay";
            if (!Has(op, "reference_resolution") && !Has(op, "scale_mode")) op["reference_resolution"] = new List<object> { 1920.0, 1080.0 };
            var errors = new Dictionary<string, object>();
            ApplyCanvas(go, op, errors, b);
            ApplyCommon(go, op, errors, b);
            if (Bool(op, "event_system", true)) EnsureEventSystem(b, false);
            return Done("create_canvas", go, b, errors);
        }

        static void ApplyCanvas(GameObject go, Dictionary<string, object> op, Dictionary<string, object> errors, Batch b)
        {
            var canvas = go.GetComponent<Canvas>();
            if (canvas == null) return;
            var rt = (RectTransform)go.transform;
            Undo.RecordObject(canvas, UndoName);
            if (Has(op, "render_mode"))
            {
                string m = Str(op, "render_mode").ToLowerInvariant();
                if (m == "overlay" || m == "screen_space_overlay") canvas.renderMode = RenderMode.ScreenSpaceOverlay;
                else if (m == "camera" || m == "screen_space_camera")
                {
                    canvas.renderMode = RenderMode.ScreenSpaceCamera;
                    canvas.worldCamera = CameraFor(op);
                    if (canvas.worldCamera == null) errors["camera"] = "没有相机：Screen Space Camera 没有相机时按 Overlay 渲染；传 camera";
                }
                else if (m == "world" || m == "world_space")
                {
                    canvas.renderMode = RenderMode.WorldSpace;
                    canvas.worldCamera = CameraFor(op);
                    Undo.RecordObject(rt, UndoName);
                    var size = Has(op, "size") ? V2(op["size"]) : new Vector2(800, 600);
                    rt.sizeDelta = size;
                    float s = (float)Num(op, "world_scale", 0.002);
                    rt.localScale = new Vector3(s, s, s);
                    if (Has(op, "position") && TryVec3(op["position"], out var p)) rt.position = p;
                    if (Has(op, "rotation") && TryVec3(op["rotation"], out var r)) rt.rotation = Quaternion.Euler(r);
                }
                else errors["render_mode"] = "可选 overlay / camera / world";
            }
            else if (Has(op, "camera")) canvas.worldCamera = CameraFor(op);
            if (Has(op, "plane_distance")) canvas.planeDistance = (float)Num(op, "plane_distance");
            if (Has(op, "sort_order")) canvas.sortingOrder = Int(op, "sort_order");
            if (Has(op, "pixel_perfect")) canvas.pixelPerfect = Bool(op, "pixel_perfect");
            var scaler = go.GetComponent<CanvasScaler>();
            if (scaler == null) return;
            Undo.RecordObject(scaler, UndoName);
            if (Has(op, "scale_mode"))
            {
                string sm = Str(op, "scale_mode").ToLowerInvariant();
                if (sm.StartsWith("constant_pixel")) scaler.uiScaleMode = CanvasScaler.ScaleMode.ConstantPixelSize;
                else if (sm.StartsWith("scale_with")) scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
                else if (sm.StartsWith("constant_physical")) scaler.uiScaleMode = CanvasScaler.ScaleMode.ConstantPhysicalSize;
                else errors["scale_mode"] = "可选 constant_pixel_size / scale_with_screen_size / constant_physical_size";
            }
            if (Has(op, "reference_resolution"))
            {
                if (!Has(op, "scale_mode")) scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
                scaler.referenceResolution = V2(op["reference_resolution"]);
            }
            if (Has(op, "match")) scaler.matchWidthOrHeight = Mathf.Clamp01((float)Num(op, "match"));
            if (Has(op, "scale_factor")) scaler.scaleFactor = (float)Num(op, "scale_factor");
        }

        static Camera CameraFor(Dictionary<string, object> op)
        {
            if (Has(op, "camera"))
            {
                var g = Find(Str(op, "camera"));
                return g != null ? g.GetComponent<Camera>() : null;
            }
            return Camera.main;
        }

        static Dictionary<string, object> EventSystemOp(Dictionary<string, object> op, Batch b)
        {
            var go = EnsureEventSystem(b, true);
            return Done("event_system", go, b);
        }

        static Type InputSystemModuleType()
        {
#if ENABLE_INPUT_SYSTEM
            return FindType("UnityEngine.InputSystem.UI.InputSystemUIInputModule");
#else
            return null;
#endif
        }

        /// One EventSystem with the input module matching Active Input Handling (new Input System → InputSystemUIInputModule).
        static GameObject EnsureEventSystem(Batch b, bool fixModule)
        {
            var existing = Object.FindObjectsByType<EventSystem>(FindObjectsInactive.Include, FindObjectsSortMode.None);
            var want = InputSystemModuleType();
            GameObject go;
            if (existing.Length > 0)
            {
                go = existing[0].gameObject;
                if (existing.Length > 1) b.Notes.Add("场景里有 " + existing.Length + " 个 EventSystem，只能留一个");
                var mod = go.GetComponent<BaseInputModule>();
                bool wrong = mod == null || (want != null && !want.IsInstanceOfType(mod));
#if !ENABLE_LEGACY_INPUT_MANAGER
                if (mod is StandaloneInputModule) wrong = true;
#endif
                if (wrong && fixModule)
                {
                    if (mod != null) Undo.DestroyObjectImmediate(mod);
                    AddInputModule(go, want, b);
                }
                else if (wrong) b.Notes.Add("EventSystem 的输入模块和工程的 Active Input Handling 不匹配：op=event_system 修复");
                return go;
            }
            go = new GameObject("EventSystem", typeof(EventSystem));
            StageUtility.PlaceGameObjectInCurrentStage(go);
            Undo.RegisterCreatedObjectUndo(go, UndoName);
            AddInputModule(go, want, b);
            b.Notes.Add("已创建 EventSystem（" + (go.TryGetComponent(out BaseInputModule bim) ? bim.GetType().Name : "?") + "）");
            return go;
        }

        static void AddInputModule(GameObject go, Type want, Batch b)
        {
            if (want != null) Undo.AddComponent(go, want);
            else
            {
#if !ENABLE_LEGACY_INPUT_MANAGER
                b.Notes.Add("工程只开了新 Input System 但没装 com.unity.inputsystem 包：StandaloneInputModule 会报错");
#endif
                Undo.AddComponent<StandaloneInputModule>(go);
            }
        }

        // ─────────────────────────── create elements ───────────────────────────

        static DefaultControls.Resources Res() => new DefaultControls.Resources
        {
            standard = Sprite("UISprite"), background = Sprite("Background"), inputField = Sprite("InputFieldBackground"),
            knob = Sprite("Knob"), checkmark = Sprite("Checkmark"), dropdown = Sprite("DropdownArrow"), mask = Sprite("UIMask"),
        };

        static Sprite Sprite(string name) => AssetDatabase.GetBuiltinExtraResource<Sprite>("UI/Skin/" + name + ".psd");

#if HAGENT_TMP
        static TMP_DefaultControls.Resources TmpRes() => new TMP_DefaultControls.Resources
        {
            standard = Sprite("UISprite"), background = Sprite("Background"), inputField = Sprite("InputFieldBackground"),
            knob = Sprite("Knob"), checkmark = Sprite("Checkmark"), dropdown = Sprite("DropdownArrow"), mask = Sprite("UIMask"),
        };
#endif

        /// TMP is used only when the package is there AND its essential resources (TMP Settings) are imported:
        /// touching a TMP component without them opens the "Import TMP Essentials" dialog, which would hang the bridge.
        public static bool TmpReady(out string why)
        {
#if HAGENT_TMP
            if (Resources.Load("TMP Settings") == null)
            {
                why = "TextMeshPro 的 Essential Resources 没导入（ui_edit 的 op=import_tmp_essentials 可导入），改用旧版 UnityEngine.UI.Text";
                return false;
            }
            why = null;
            return true;
#else
            why = "工程没装 TextMeshPro，用旧版 UnityEngine.UI.Text";
            return false;
#endif
        }

        static bool UseTmp(Dictionary<string, object> op, Batch b)
        {
            string mode = Str(op, "text_mode", "auto").ToLowerInvariant();
            if (mode == "legacy") return false;
            bool ok = TmpReady(out string why);
            if (!ok && mode == "tmp") throw new Exception(why);
            if (!ok) b.Notes.Add(why);
            return ok;
        }

        static Transform ParentFor(Dictionary<string, object> op, Batch b)
        {
            GameObject p;
            if (Has(op, "parent")) p = Resolve(Str(op, "parent"), b);
            else
            {
                var canvas = Object.FindObjectsByType<Canvas>(FindObjectsSortMode.None).Where(c => c.isRootCanvas)
                    .OrderBy(c => c.GetInstanceID()).FirstOrDefault();
                if (canvas == null)
                {
                    var made = CreateCanvas(new Dictionary<string, object>(), b);
                    p = b.Created[b.Created.Count - 1];
                    b.Created.RemoveAt(b.Created.Count - 1);
                    b.Notes.Add("场景里没有 Canvas，已创建 " + made["path"]);
                }
                else p = canvas.gameObject;
            }
            var sr = p.GetComponent<ScrollRect>();
            if (sr != null && sr.content != null) return sr.content;      // add into a scroll view = into its Content
            if (p.GetComponentInParent<Canvas>() == null) b.Notes.Add(PathOf(p) + " 不在 Canvas 下：UI 元素不会显示");
            return p.transform;
        }

        static Dictionary<string, object> AddElement(Dictionary<string, object> op, Batch b)
        {
            string type = Str(op, "type").ToLowerInvariant();
            var parent = ParentFor(op, b);
            GameObject go;
            bool tmp = type == "text" || type == "button" || type == "dropdown" || type == "input_field" || type == "toggle" ? UseTmp(op, b) : false;
            var res = Res();
            switch (type)
            {
                case "panel": go = DefaultControls.CreatePanel(res); break;
                case "image": go = DefaultControls.CreateImage(res); break;
                case "raw_image": go = DefaultControls.CreateRawImage(res); break;
                case "slider": go = DefaultControls.CreateSlider(res); break;
                case "scrollbar": go = DefaultControls.CreateScrollbar(res); break;
                case "scroll_view": go = DefaultControls.CreateScrollView(res); break;
                case "toggle":
                    go = DefaultControls.CreateToggle(res);
#if HAGENT_TMP
                    if (tmp) ReplaceLegacyLabel(go);
#endif
                    break;
                case "empty":
                    go = new GameObject("GameObject", typeof(RectTransform));
                    break;
#if HAGENT_TMP
                case "text": go = tmp ? TMP_DefaultControls.CreateText(TmpRes()) : DefaultControls.CreateText(res); break;
                case "button": go = tmp ? TMP_DefaultControls.CreateButton(TmpRes()) : DefaultControls.CreateButton(res); break;
                case "dropdown": go = tmp ? TMP_DefaultControls.CreateDropdown(TmpRes()) : DefaultControls.CreateDropdown(res); break;
                case "input_field": go = tmp ? TMP_DefaultControls.CreateInputField(TmpRes()) : DefaultControls.CreateInputField(res); break;
#else
                case "text": go = DefaultControls.CreateText(res); break;
                case "button": go = DefaultControls.CreateButton(res); break;
                case "dropdown": go = DefaultControls.CreateDropdown(res); break;
                case "input_field": go = DefaultControls.CreateInputField(res); break;
#endif
                default:
                    throw new Exception("未知 type：" + type + "（panel / text / image / raw_image / button / toggle / slider / scrollbar / dropdown / input_field / scroll_view / empty）");
            }
            if (Has(op, "name")) go.name = Str(op, "name");
            go.transform.SetParent(parent, false);
            SetLayer(go, parent.gameObject.layer);
            GameObjectUtility.EnsureUniqueNameForSibling(go);
            Undo.RegisterCreatedObjectUndo(go, UndoName);
            if (type == "scroll_view") SetupScrollContent(go, op);
            var errors = new Dictionary<string, object>();
            ApplyCommon(go, op, errors, b);
            var d = Done("add", go, b, errors);
            d["type"] = type;
            if (tmp) d["text_component"] = "TextMeshProUGUI";
            else if (type == "text" || type == "button" || type == "dropdown" || type == "input_field" || type == "toggle") d["text_component"] = "Text (legacy)";
            return d;
        }

        static void SetLayer(GameObject go, int layer)
        {
            go.layer = layer;
            foreach (Transform t in go.transform) SetLayer(t.gameObject, layer);
        }

        /// DefaultControls' Content has a fixed height and no layout: give it a vertical layout + fitter so added items stack and scroll.
        static void SetupScrollContent(GameObject go, Dictionary<string, object> op)
        {
            var sr = go.GetComponent<ScrollRect>();
            if (sr == null || sr.content == null || Has(op, "content_layout") && Str(op, "content_layout") == "none") return;
            var c = sr.content;
            bool horizontal = Str(op, "content_layout", "vertical") == "horizontal";
            sr.horizontal = Bool(op, "horizontal", horizontal);
            sr.vertical = Bool(op, "vertical", !horizontal);
            if (horizontal)
            {
                c.anchorMin = new Vector2(0, 0); c.anchorMax = new Vector2(0, 1); c.pivot = new Vector2(0, 0.5f);
                c.offsetMin = Vector2.zero; c.offsetMax = Vector2.zero;
                var h = c.gameObject.AddComponent<HorizontalLayoutGroup>();
                h.childControlWidth = false; h.childControlHeight = true; h.childForceExpandWidth = false; h.childForceExpandHeight = true;
                h.spacing = 8;
                var f = c.gameObject.AddComponent<ContentSizeFitter>();
                f.horizontalFit = ContentSizeFitter.FitMode.PreferredSize;
            }
            else
            {
                c.anchorMin = new Vector2(0, 1); c.anchorMax = new Vector2(1, 1); c.pivot = new Vector2(0.5f, 1);
                c.offsetMin = Vector2.zero; c.offsetMax = Vector2.zero;
                var v = c.gameObject.AddComponent<VerticalLayoutGroup>();
                v.childControlWidth = true; v.childControlHeight = false; v.childForceExpandWidth = true; v.childForceExpandHeight = false;
                v.spacing = 8;
                var f = c.gameObject.AddComponent<ContentSizeFitter>();
                f.verticalFit = ContentSizeFitter.FitMode.PreferredSize;
            }
        }

#if HAGENT_TMP
        static void ReplaceLegacyLabel(GameObject toggle)
        {
            var old = toggle.GetComponentsInChildren<Text>(true).FirstOrDefault();
            if (old == null) return;
            var holder = old.gameObject;
            string text = old.text;
            Object.DestroyImmediate(old);
            var t = holder.AddComponent<TextMeshProUGUI>();
            t.text = text;
            t.fontSize = 14;
            t.color = new Color(50f / 255f, 50f / 255f, 50f / 255f, 1f);
            t.alignment = TextAlignmentOptions.Left;
        }
#endif

        // ─────────────────────────── modify ───────────────────────────

        static Dictionary<string, object> ModifyElements(Dictionary<string, object> op, Batch b)
        {
            var specs = StrList(op, "objects");
            if (specs.Count == 0 && Has(op, "object")) specs.Add(Str(op, "object"));
            if (specs.Count == 0) throw new Exception("modify 要给 objects");
            var done = new List<object>();
            var errors = new Dictionary<string, object>();
            GameObject last = null;
            foreach (var s in specs)
            {
                GameObject go;
                try
                {
                    go = Resolve(s, b);
                }
                catch (Exception e)
                {
                    errors[s] = e.Message;
                    continue;
                }
                var errs = new Dictionary<string, object>();
                ApplyCanvas(go, op, errs, b);
                ApplyCommon(go, op, errs, b);
                foreach (var e in errs) errors[PathOf(go) + ":" + e.Key] = e.Value;
                done.Add(PathOf(go));
                last = go;
            }
            if (done.Count == 0) throw new Exception(string.Join("; ", errors.Select(e => e.Key + " " + e.Value)));
            var d = Done("modify", specs.Count == 1 ? last : null, b, errors);
            d["modified"] = done;
            return d;
        }

        /// Everything add / modify share: name, active, rect, graphic, text, control values, layout, raw properties.
        static void ApplyCommon(GameObject go, Dictionary<string, object> op, Dictionary<string, object> errors, Batch b)
        {
            void Try(string key, Action f)
            {
                if (!Has(op, key)) return;
                try
                {
                    f();
                }
                catch (Exception e)
                {
                    errors[key] = e.Message;
                }
            }

            if (op.ContainsKey("name") && Str(op, "op") == "modify")
                Try("name", () => { Undo.RecordObject(go, UndoName); go.name = Str(op, "name"); });
            Try("active", () => { Undo.RecordObject(go, UndoName); go.SetActive(Bool(op, "active")); });
            Try("rect", () => ApplyRect((RectTransform)go.transform, Dict(op, "rect")));
            ApplyGraphic(go, op, Try);
            ApplyText(go, op, Try, b);
            ApplyControls(go, op, Try);
            Try("layout", () => ApplyLayout(go, Dict(op, "layout")));
            Try("fitter", () => ApplyFitter(go, Dict(op, "fitter")));
            Try("layout_element", () => ApplyLayoutElement(go, Dict(op, "layout_element")));
            if (Has(op, "properties"))
                foreach (var e in ApplyComponentProps(go, Dict(op, "properties"))) errors["properties." + e.Key] = e.Value;
        }

        // ─────────────────────────── rect ───────────────────────────

        static readonly Dictionary<string, Vector4> Presets = new Dictionary<string, Vector4>
        {
            // (anchorMin.x, anchorMin.y, anchorMax.x, anchorMax.y)
            ["top-left"] = new Vector4(0, 1, 0, 1), ["top"] = new Vector4(.5f, 1, .5f, 1), ["top-center"] = new Vector4(.5f, 1, .5f, 1),
            ["top-right"] = new Vector4(1, 1, 1, 1), ["left"] = new Vector4(0, .5f, 0, .5f), ["middle-left"] = new Vector4(0, .5f, 0, .5f),
            ["center"] = new Vector4(.5f, .5f, .5f, .5f), ["middle"] = new Vector4(.5f, .5f, .5f, .5f), ["right"] = new Vector4(1, .5f, 1, .5f),
            ["middle-right"] = new Vector4(1, .5f, 1, .5f), ["bottom-left"] = new Vector4(0, 0, 0, 0), ["bottom"] = new Vector4(.5f, 0, .5f, 0),
            ["bottom-center"] = new Vector4(.5f, 0, .5f, 0), ["bottom-right"] = new Vector4(1, 0, 1, 0),
            ["top-stretch"] = new Vector4(0, 1, 1, 1), ["middle-stretch"] = new Vector4(0, .5f, 1, .5f), ["horizontal-stretch"] = new Vector4(0, .5f, 1, .5f),
            ["bottom-stretch"] = new Vector4(0, 0, 1, 0), ["left-stretch"] = new Vector4(0, 0, 0, 1), ["center-stretch"] = new Vector4(.5f, 0, .5f, 1),
            ["vertical-stretch"] = new Vector4(.5f, 0, .5f, 1), ["right-stretch"] = new Vector4(1, 0, 1, 1), ["stretch"] = new Vector4(0, 0, 1, 1),
        };

        static Vector2 V2(object v)
        {
            if (v is IList l && l.Count >= 2) return new Vector2(F(l[0]), F(l[1]));
            float f = F(v);
            return new Vector2(f, f);
        }

        static void ApplyRect(RectTransform rt, Dictionary<string, object> r)
        {
            if (r == null) throw new Exception("rect 要是对象 {anchor, pivot, size, position, margins…}");
            Undo.RecordObject(rt, UndoName);
            if (Has(r, "anchor"))
            {
                string name = Str(r, "anchor").ToLowerInvariant().Replace('_', '-');
                if (!Presets.TryGetValue(name, out var p)) throw new Exception("anchor 可选：" + string.Join(", ", Presets.Keys));
                rt.anchorMin = new Vector2(p.x, p.y);
                rt.anchorMax = new Vector2(p.z, p.w);
                if (!Has(r, "pivot"))
                    rt.pivot = new Vector2(p.x == p.z ? p.x : 0.5f, p.y == p.w ? p.y : 0.5f);
                if (!Has(r, "position") && !Has(r, "margins")) rt.anchoredPosition = Vector2.zero;
                if (p.x != p.z && !Has(r, "margins")) rt.sizeDelta = new Vector2(0, rt.sizeDelta.y);      // stretched axis fills the parent
                if (p.y != p.w && !Has(r, "margins")) rt.sizeDelta = new Vector2(rt.sizeDelta.x, 0);
            }
            if (Has(r, "anchor_min")) rt.anchorMin = V2(r["anchor_min"]);
            if (Has(r, "anchor_max")) rt.anchorMax = V2(r["anchor_max"]);
            if (Has(r, "pivot")) rt.pivot = V2(r["pivot"]);
            if (Has(r, "size"))
            {
                var s = V2(r["size"]);
                if (rt.anchorMin.x == rt.anchorMax.x) rt.SetSizeWithCurrentAnchors(RectTransform.Axis.Horizontal, s.x);
                if (rt.anchorMin.y == rt.anchorMax.y) rt.SetSizeWithCurrentAnchors(RectTransform.Axis.Vertical, s.y);
            }
            if (Has(r, "size_delta")) rt.sizeDelta = V2(r["size_delta"]);
            if (Has(r, "position")) rt.anchoredPosition = V2(r["position"]);
            if (Has(r, "margins"))
            {
                var m = r["margins"] as IList;
                if (m == null || m.Count < 4) throw new Exception("margins 是 [left, top, right, bottom]");
                rt.offsetMin = new Vector2(F(m[0]), F(m[3]));
                rt.offsetMax = new Vector2(-F(m[2]), -F(m[1]));
            }
            if (Has(r, "offset_min")) rt.offsetMin = V2(r["offset_min"]);
            if (Has(r, "offset_max")) rt.offsetMax = V2(r["offset_max"]);
            if (Has(r, "rotation")) rt.localEulerAngles = new Vector3(0, 0, (float)Num(r, "rotation"));
            if (Has(r, "scale")) rt.localScale = new Vector3(V2(r["scale"]).x, V2(r["scale"]).y, 1);
        }

        // ─────────────────────────── graphic / text ───────────────────────────

        static void ApplyGraphic(GameObject go, Dictionary<string, object> op, Action<string, Action> Try)
        {
            var g = go.GetComponent<Graphic>();
            Try("color", () =>
            {
                if (g == null) throw new Exception("对象上没有 Graphic（Image / Text / RawImage）");
                Undo.RecordObject(g, UndoName);
                g.color = (Color)ConvertValue(op["color"], typeof(Color));
            });
            Try("raycast_target", () =>
            {
                if (g == null) throw new Exception("对象上没有 Graphic");
                Undo.RecordObject(g, UndoName);
                g.raycastTarget = Bool(op, "raycast_target");
            });
            var img = go.GetComponent<Image>();
            Try("sprite", () =>
            {
                if (img == null) throw new Exception("对象上没有 Image");
                Undo.RecordObject(img, UndoName);
                string s = Str(op, "sprite");
                img.sprite = s.Length == 0 ? null : s.StartsWith("builtin:") ? Sprite(s.Substring(8)) : (Sprite)ResolveObject(s, typeof(Sprite));
                if (s.Length > 0 && img.sprite == null) throw new Exception("找不到 Sprite " + s + "（贴图要导入为 Sprite (2D and UI)）");
                if (img.sprite != null && img.sprite.border != Vector4.zero && !Has(op, "image_type")) img.type = Image.Type.Sliced;
            });
            Try("image_type", () =>
            {
                if (img == null) throw new Exception("对象上没有 Image");
                Undo.RecordObject(img, UndoName);
                img.type = (Image.Type)Enum.Parse(typeof(Image.Type), Str(op, "image_type"), true);
            });
            Try("preserve_aspect", () => { Undo.RecordObject(img, UndoName); img.preserveAspect = Bool(op, "preserve_aspect"); });
            Try("fill_amount", () => { Undo.RecordObject(img, UndoName); img.fillAmount = (float)Num(op, "fill_amount"); });
            Try("fill_method", () => { Undo.RecordObject(img, UndoName); img.fillMethod = (Image.FillMethod)Enum.Parse(typeof(Image.FillMethod), Str(op, "fill_method"), true); });
            Try("texture", () =>
            {
                var raw = go.GetComponent<RawImage>();
                if (raw == null) throw new Exception("对象上没有 RawImage");
                Undo.RecordObject(raw, UndoName);
                raw.texture = (Texture)ResolveObject(Str(op, "texture"), typeof(Texture));
            });
        }

        /// The text component an op means: the object's own Text / TMP_Text, else the first one in its children (button label…).
        static Component TextOf(GameObject go)
        {
#if HAGENT_TMP
            if (go.TryGetComponent(out TMP_Text ownTmp)) return ownTmp;
            if (go.TryGetComponent(out Text ownText)) return ownText;
            if (go.TryGetComponent(out TMP_InputField ti)) return ti.textComponent;
            if (go.TryGetComponent(out InputField li)) return li.textComponent;
            if (!go.TryGetComponent(out Selectable _)) return null;       // a control's label; containers have no "own" text
            return (Component)go.GetComponentsInChildren<TMP_Text>(true).FirstOrDefault() ?? go.GetComponentsInChildren<Text>(true).FirstOrDefault();
#else
            if (go.TryGetComponent(out Text own)) return own;
            if (go.TryGetComponent(out InputField li)) return li.textComponent;
            if (!go.TryGetComponent(out Selectable _)) return null;
            return go.GetComponentsInChildren<Text>(true).FirstOrDefault();
#endif
        }

        static readonly string[] AlignNames = { "top-left", "top", "top-right", "left", "center", "right", "bottom-left", "bottom", "bottom-right" };

        static void ApplyText(GameObject go, Dictionary<string, object> op, Action<string, Action> Try, Batch b)
        {
            string[] keys = { "text", "font_size", "text_color", "alignment", "font_style", "font", "auto_size", "wrap", "rich_text" };
            if (!keys.Any(k => Has(op, k))) return;
            var input = go.GetComponent<InputField>();
#if HAGENT_TMP
            var tinput = go.GetComponent<TMP_InputField>();
#endif
            var c = TextOf(go);
            Try("text", () =>
            {
                string s = Str(op, "text");
                if (input != null) { Undo.RecordObject(input, UndoName); input.text = s; return; }
#if HAGENT_TMP
                if (tinput != null) { Undo.RecordObject(tinput, UndoName); tinput.text = s; return; }
#endif
                if (c == null) throw new Exception("对象和子物体里都没有文字组件");
                Undo.RecordObject(c, UndoName);
                if (c is Text t) t.text = s;
#if HAGENT_TMP
                else if (c is TMP_Text tt) tt.text = s;
#endif
            });
            if (c == null)
            {
                foreach (var k in keys.Skip(1)) Try(k, () => throw new Exception("对象和子物体里都没有文字组件"));
                return;
            }
            Undo.RecordObject(c, UndoName);
            if (c is Text lt)
            {
                Try("font_size", () => lt.fontSize = Int(op, "font_size"));
                Try("text_color", () => lt.color = (Color)ConvertValue(op["text_color"], typeof(Color)));
                Try("alignment", () => lt.alignment = (TextAnchor)AlignIndex(Str(op, "alignment")));
                Try("font_style", () => lt.fontStyle = (FontStyle)Enum.Parse(typeof(FontStyle), Str(op, "font_style").Replace("_", ""), true));
                Try("font", () => lt.font = (Font)ResolveObject(Str(op, "font"), typeof(Font)));
                Try("auto_size", () => lt.resizeTextForBestFit = Bool(op, "auto_size"));
                Try("wrap", () => lt.horizontalOverflow = Bool(op, "wrap") ? HorizontalWrapMode.Wrap : HorizontalWrapMode.Overflow);
                Try("rich_text", () => lt.supportRichText = Bool(op, "rich_text"));
                if (Has(op, "font_size") && Int(op, "font_size") > 0 && !Has(op, "wrap")) lt.verticalOverflow = VerticalWrapMode.Overflow;
            }
#if HAGENT_TMP
            else if (c is TMP_Text tt)
            {
                Try("font_size", () => tt.fontSize = (float)Num(op, "font_size"));
                Try("text_color", () => tt.color = (Color)ConvertValue(op["text_color"], typeof(Color)));
                Try("alignment", () => tt.alignment = TmpAlign(Str(op, "alignment")));
                Try("font_style", () =>
                {
                    string s = Str(op, "font_style").ToLowerInvariant();
                    tt.fontStyle = s == "bold" ? FontStyles.Bold : s == "italic" ? FontStyles.Italic : s.Replace("_", "") == "bolditalic" ? FontStyles.Bold | FontStyles.Italic : FontStyles.Normal;
                });
                Try("font", () => tt.font = (TMP_FontAsset)ResolveObject(Str(op, "font"), typeof(TMP_FontAsset)));
                Try("auto_size", () => tt.enableAutoSizing = Bool(op, "auto_size"));
#if UNITY_6000_0_OR_NEWER
                Try("wrap", () => tt.textWrappingMode = Bool(op, "wrap") ? TextWrappingModes.Normal : TextWrappingModes.NoWrap);
#else
                Try("wrap", () => tt.enableWordWrapping = Bool(op, "wrap"));
#endif
                Try("rich_text", () => tt.richText = Bool(op, "rich_text"));
            }
#endif
            EditorUtility.SetDirty(c);
        }

        static int AlignIndex(string s)
        {
            int i = Array.IndexOf(AlignNames, s.ToLowerInvariant().Replace('_', '-').Replace("upper", "top").Replace("lower", "bottom").Replace("middle-", "").Replace("-center", ""));
            if (s.ToLowerInvariant() == "middle") i = 4;
            if (i < 0) throw new Exception("alignment 可选：" + string.Join(", ", AlignNames));
            return i;
        }

#if HAGENT_TMP
        static TextAlignmentOptions TmpAlign(string s)
        {
            var map = new[]
            {
                TextAlignmentOptions.TopLeft, TextAlignmentOptions.Top, TextAlignmentOptions.TopRight, TextAlignmentOptions.Left,
                TextAlignmentOptions.Center, TextAlignmentOptions.Right, TextAlignmentOptions.BottomLeft, TextAlignmentOptions.Bottom,
                TextAlignmentOptions.BottomRight,
            };
            return map[AlignIndex(s)];
        }
#endif

        // ─────────────────────────── controls ───────────────────────────

        static void ApplyControls(GameObject go, Dictionary<string, object> op, Action<string, Action> Try)
        {
            var sel = go.GetComponent<Selectable>();
            Try("interactable", () =>
            {
                if (sel == null) throw new Exception("对象上没有可交互控件（Selectable）");
                Undo.RecordObject(sel, UndoName);
                sel.interactable = Bool(op, "interactable");
            });
            if (go.TryGetComponent(out Toggle tg))
                Try("is_on", () => { Undo.RecordObject(tg, UndoName); tg.SetIsOnWithoutNotify(Bool(op, "is_on")); });
            if (go.TryGetComponent(out Slider sl))
            {
                Undo.RecordObject(sl, UndoName);
                Try("min", () => sl.minValue = (float)Num(op, "min"));
                Try("max", () => sl.maxValue = (float)Num(op, "max"));
                Try("whole_numbers", () => sl.wholeNumbers = Bool(op, "whole_numbers"));
                Try("direction", () => sl.direction = (Slider.Direction)Enum.Parse(typeof(Slider.Direction), Str(op, "direction").Replace("_", ""), true));
                Try("value", () => sl.SetValueWithoutNotify((float)Num(op, "value")));
            }
            if (go.TryGetComponent(out Dropdown dd))
            {
                Undo.RecordObject(dd, UndoName);
                Try("options", () => { dd.ClearOptions(); dd.AddOptions(StrList(op, "options")); });
                Try("value", () => dd.SetValueWithoutNotify(Int(op, "value")));
            }
            if (go.TryGetComponent(out InputField inf))
            {
                Undo.RecordObject(inf, UndoName);
                Try("content_type", () => inf.contentType = (InputField.ContentType)Enum.Parse(typeof(InputField.ContentType), Str(op, "content_type").Replace("_", ""), true));
                Try("line_type", () => inf.lineType = (InputField.LineType)Enum.Parse(typeof(InputField.LineType), Str(op, "line_type").Replace("_", ""), true));
                Try("character_limit", () => inf.characterLimit = Int(op, "character_limit"));
                Try("placeholder", () => SetPlaceholder(inf.placeholder, Str(op, "placeholder")));
            }
#if HAGENT_TMP
            if (go.TryGetComponent(out TMP_Dropdown tdd))
            {
                Undo.RecordObject(tdd, UndoName);
                Try("options", () => { tdd.ClearOptions(); tdd.AddOptions(StrList(op, "options")); });
                Try("value", () => tdd.SetValueWithoutNotify(Int(op, "value")));
            }
            if (go.TryGetComponent(out TMP_InputField tin))
            {
                Undo.RecordObject(tin, UndoName);
                Try("content_type", () => tin.contentType = (TMP_InputField.ContentType)Enum.Parse(typeof(TMP_InputField.ContentType), Str(op, "content_type").Replace("_", ""), true));
                Try("line_type", () => tin.lineType = (TMP_InputField.LineType)Enum.Parse(typeof(TMP_InputField.LineType), Str(op, "line_type").Replace("_", ""), true));
                Try("character_limit", () => tin.characterLimit = Int(op, "character_limit"));
                Try("placeholder", () => SetPlaceholder(tin.placeholder, Str(op, "placeholder")));
            }
#endif
            if (go.TryGetComponent(out ScrollRect sr) && Str(op, "op") == "modify")
            {
                Undo.RecordObject(sr, UndoName);
                Try("horizontal", () => sr.horizontal = Bool(op, "horizontal"));
                Try("vertical", () => sr.vertical = Bool(op, "vertical"));
                Try("movement_type", () => sr.movementType = (ScrollRect.MovementType)Enum.Parse(typeof(ScrollRect.MovementType), Str(op, "movement_type"), true));
            }
        }

        static void SetPlaceholder(Graphic g, string s)
        {
            if (g == null) throw new Exception("没有 placeholder");
            Undo.RecordObject(g, UndoName);
            if (g is Text t) t.text = s;
#if HAGENT_TMP
            else if (g is TMP_Text tt) tt.text = s;
#endif
        }

        // ─────────────────────────── layout ───────────────────────────

        static void ApplyLayout(GameObject go, Dictionary<string, object> l)
        {
            if (l == null) throw new Exception("layout 要是对象 {type, spacing, padding…}");
            string type = Str(l, "type").ToLowerInvariant();
            var cur = go.GetComponent<LayoutGroup>();
            Type want = type == "vertical" ? typeof(VerticalLayoutGroup) : type == "horizontal" ? typeof(HorizontalLayoutGroup)
                : type == "grid" ? typeof(GridLayoutGroup) : null;
            if (type == "none")
            {
                if (cur != null) Undo.DestroyObjectImmediate(cur);
                return;
            }
            if (type.Length > 0 && want == null) throw new Exception("layout.type 可选 vertical / horizontal / grid / none");
            if (want != null && (cur == null || cur.GetType() != want))
            {
                if (cur != null) Undo.DestroyObjectImmediate(cur);
                cur = (LayoutGroup)Undo.AddComponent(go, want);
                if (cur is HorizontalOrVerticalLayoutGroup fresh)
                {
                    // defaults that work for menus: children keep their own size along the axis, fill across it
                    fresh.childControlWidth = true;
                    fresh.childControlHeight = true;
                    fresh.childForceExpandWidth = type == "vertical";
                    fresh.childForceExpandHeight = type == "horizontal";
                }
            }
            if (cur == null) throw new Exception("对象上没有布局组：给 layout.type");
            Undo.RecordObject(cur, UndoName);
            if (Has(l, "padding"))
            {
                var p = l["padding"] as IList;
                cur.padding = p != null && p.Count >= 4 ? new RectOffset(Convert.ToInt32(p[0]), Convert.ToInt32(p[1]), Convert.ToInt32(p[2]), Convert.ToInt32(p[3]))
                    : new RectOffset(Int(l, "padding"), Int(l, "padding"), Int(l, "padding"), Int(l, "padding"));
            }
            if (Has(l, "child_alignment"))
                cur.childAlignment = (TextAnchor)AlignIndex(Str(l, "child_alignment"));
            if (cur is HorizontalOrVerticalLayoutGroup hv)
            {
                if (Has(l, "spacing")) hv.spacing = (float)Num(l, "spacing");
                if (Has(l, "control_child_size")) { var v = Pair(l["control_child_size"]); hv.childControlWidth = v[0]; hv.childControlHeight = v[1]; }
                if (Has(l, "child_force_expand")) { var v = Pair(l["child_force_expand"]); hv.childForceExpandWidth = v[0]; hv.childForceExpandHeight = v[1]; }
                if (Has(l, "use_child_scale")) { var v = Pair(l["use_child_scale"]); hv.childScaleWidth = v[0]; hv.childScaleHeight = v[1]; }
                if (Has(l, "reverse")) hv.reverseArrangement = Bool(l, "reverse");
            }
            if (cur is GridLayoutGroup g)
            {
                if (Has(l, "cell_size")) g.cellSize = V2(l["cell_size"]);
                if (Has(l, "spacing")) g.spacing = V2(l["spacing"]);
                if (Has(l, "constraint"))
                {
                    string c = Str(l, "constraint").ToLowerInvariant();
                    g.constraint = c.Contains("column") ? GridLayoutGroup.Constraint.FixedColumnCount
                        : c.Contains("row") ? GridLayoutGroup.Constraint.FixedRowCount : GridLayoutGroup.Constraint.Flexible;
                }
                if (Has(l, "constraint_count")) g.constraintCount = Math.Max(1, Int(l, "constraint_count"));
                if (Has(l, "start_axis")) g.startAxis = Str(l, "start_axis").ToLowerInvariant() == "vertical" ? GridLayoutGroup.Axis.Vertical : GridLayoutGroup.Axis.Horizontal;
            }
        }

        static bool[] Pair(object v)
        {
            if (v is IList l && l.Count >= 2) return new[] { Convert.ToBoolean(l[0]), Convert.ToBoolean(l[1]) };
            bool x = Convert.ToBoolean(v);
            return new[] { x, x };
        }

        static void ApplyFitter(GameObject go, Dictionary<string, object> f)
        {
            if (f == null) throw new Exception("fitter 要是对象 {horizontal, vertical}");
            var cur = go.GetComponent<ContentSizeFitter>();
            if (Str(f, "type") == "none")
            {
                if (cur != null) Undo.DestroyObjectImmediate(cur);
                return;
            }
            if (cur == null) cur = Undo.AddComponent<ContentSizeFitter>(go);
            Undo.RecordObject(cur, UndoName);
            ContentSizeFitter.FitMode Mode(string s)
            {
                s = s.ToLowerInvariant();
                return s.StartsWith("pref") ? ContentSizeFitter.FitMode.PreferredSize : s.StartsWith("min") ? ContentSizeFitter.FitMode.MinSize : ContentSizeFitter.FitMode.Unconstrained;
            }
            if (Has(f, "horizontal")) cur.horizontalFit = Mode(Str(f, "horizontal"));
            if (Has(f, "vertical")) cur.verticalFit = Mode(Str(f, "vertical"));
        }

        static void ApplyLayoutElement(GameObject go, Dictionary<string, object> e)
        {
            if (e == null) throw new Exception("layout_element 要是对象");
            var le = go.GetComponent<LayoutElement>();
            if (le == null) le = Undo.AddComponent<LayoutElement>(go);
            Undo.RecordObject(le, UndoName);
            if (Has(e, "min_width")) le.minWidth = (float)Num(e, "min_width");
            if (Has(e, "min_height")) le.minHeight = (float)Num(e, "min_height");
            if (Has(e, "preferred_width")) le.preferredWidth = (float)Num(e, "preferred_width");
            if (Has(e, "preferred_height")) le.preferredHeight = (float)Num(e, "preferred_height");
            if (Has(e, "flexible_width")) le.flexibleWidth = (float)Num(e, "flexible_width");
            if (Has(e, "flexible_height")) le.flexibleHeight = (float)Num(e, "flexible_height");
            if (Has(e, "ignore_layout")) le.ignoreLayout = Bool(e, "ignore_layout");
        }

        // ─────────────────────────── UnityEvents ───────────────────────────

        static UnityEventBase FindEvent(GameObject go, string name, out Component owner, out string evName)
        {
            owner = null;
            evName = name;
            var comps = go.GetComponents<Component>().Where(c => c != null).ToList();
            if (string.IsNullOrEmpty(name))
            {
                var sel = comps.FirstOrDefault(c => c is Selectable || c is ScrollRect);
                if (sel == null) throw new Exception("对象上没有带事件的控件；给 event");
                string tn = sel.GetType().Name;
                evName = tn.Contains("Button") ? "onClick" : tn.Contains("InputField") ? "onEndEdit" : "onValueChanged";
            }
            foreach (var c in comps)
            {
                var t = c.GetType();
                var p = t.GetProperty(evName, BindingFlags.Public | BindingFlags.Instance | BindingFlags.IgnoreCase);
                object v = p != null && typeof(UnityEventBase).IsAssignableFrom(p.PropertyType) && p.GetIndexParameters().Length == 0 ? p.GetValue(c) : null;
                if (v == null)
                {
                    var f = t.GetField(evName, BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.IgnoreCase);
                    if (f != null && typeof(UnityEventBase).IsAssignableFrom(f.FieldType)) v = f.GetValue(c);
                }
                if (v is UnityEventBase ev)
                {
                    owner = c;
                    return ev;
                }
            }
            throw new Exception(PathOf(go) + " 上没有事件 " + evName);
        }

        static Type[] EventArgs(UnityEventBase ev)
        {
            for (var t = ev.GetType(); t != null; t = t.BaseType)
                if (t.IsGenericType && t.GetGenericTypeDefinition().Name.StartsWith("UnityEvent`")) return t.GetGenericArguments();
            return Type.EmptyTypes;
        }

        static string Describe(UnityEventBase ev, int i)
        {
            var target = ev.GetPersistentTarget(i);
            string who = target == null ? "(missing)" : target is Component c ? PathOf(c.gameObject) + "." + c.GetType().Name : target is GameObject g ? PathOf(g) : target.name;
            return who + "." + ev.GetPersistentMethodName(i);
        }

        static Dictionary<string, object> Wire(Dictionary<string, object> op, Batch b)
        {
            var go = Resolve(Str(op, "target"), b);
            var ev = FindEvent(go, Str(op, "event"), out var owner, out string evName);
            Undo.RecordObject(owner, UndoName);
            int removed = 0;
            if (Bool(op, "clear"))
                for (int i = ev.GetPersistentEventCount() - 1; i >= 0; i--, removed++) UnityEventTools.RemovePersistentListener(ev, i);
            var d = new Dictionary<string, object> { ["op"] = "wire", ["path"] = PathOf(go), ["event"] = owner.GetType().Name + "." + evName };
            if (removed > 0) d["removed"] = removed;
            if (!Has(op, "method"))
            {
                if (removed == 0) throw new Exception("wire 要给 object + method（或 clear=true 只清空）");
                EditorUtility.SetDirty(owner);
                b.Created.Add(go);
                d["listeners"] = Enumerable.Range(0, ev.GetPersistentEventCount()).Select(i => Describe(ev, i)).ToList();
                return d;
            }
            var targetGo = Resolve(Str(op, "object"), b);
            string compName = Str(op, "component", "GameObject");
            Object target = compName == "GameObject" ? targetGo : (Object)FindComponent(targetGo, compName);
            if (target == null) throw new Exception(PathOf(targetGo) + " 上没有组件 " + compName);
            string method = Str(op, "method");
            var evArgs = EventArgs(ev);
            var methods = target.GetType().GetMethods(BindingFlags.Public | BindingFlags.Instance).Where(m => m.Name == method && m.ReturnType == typeof(void)).ToList();
            if (methods.Count == 0)
                throw new Exception(target.GetType().Name + " 没有公开的 void " + method + "(…)。可用：" + string.Join(", ",
                    target.GetType().GetMethods(BindingFlags.Public | BindingFlags.Instance | BindingFlags.DeclaredOnly)
                        .Where(m => m.ReturnType == typeof(void) && !m.IsSpecialName && m.GetParameters().Length <= 1).Select(m => m.Name).Distinct().Take(30)));
            for (int i = 0; i < ev.GetPersistentEventCount(); i++)
                if (ev.GetPersistentTarget(i) == target && ev.GetPersistentMethodName(i) == method && !Bool(op, "allow_duplicate"))
                {
                    d["note"] = "已经连着这个方法，没有重复添加";
                    d["listeners"] = Enumerable.Range(0, ev.GetPersistentEventCount()).Select(k => Describe(ev, k)).ToList();
                    b.Created.Add(go);
                    return d;
                }
            string mode;
            bool hasArg = op.ContainsKey("argument");
            MethodInfo mi;
            if (hasArg)
            {
                mi = methods.FirstOrDefault(m => m.GetParameters().Length == 1) ?? throw new Exception(method + " 没有单参数重载，不能带 argument");
                var pt = mi.GetParameters()[0].ParameterType;
                object arg = op["argument"];
                if (pt == typeof(int)) UnityEventTools.AddIntPersistentListener(ev, (UnityAction<int>)Delegate.CreateDelegate(typeof(UnityAction<int>), target, mi), Convert.ToInt32(arg));
                else if (pt == typeof(float)) UnityEventTools.AddFloatPersistentListener(ev, (UnityAction<float>)Delegate.CreateDelegate(typeof(UnityAction<float>), target, mi), Convert.ToSingle(arg, CultureInfo.InvariantCulture));
                else if (pt == typeof(string)) UnityEventTools.AddStringPersistentListener(ev, (UnityAction<string>)Delegate.CreateDelegate(typeof(UnityAction<string>), target, mi), Convert.ToString(arg, CultureInfo.InvariantCulture));
                else if (pt == typeof(bool)) UnityEventTools.AddBoolPersistentListener(ev, (UnityAction<bool>)Delegate.CreateDelegate(typeof(UnityAction<bool>), target, mi), Convert.ToBoolean(arg));
                else if (typeof(Object).IsAssignableFrom(pt))
                {
                    var objArg = ResolveObject(arg as string, pt);
                    var gm = typeof(UnityEventTools).GetMethods().First(m => m.Name == "AddObjectPersistentListener" && m.IsGenericMethodDefinition).MakeGenericMethod(pt);
                    gm.Invoke(null, new object[] { ev, Delegate.CreateDelegate(typeof(UnityAction<>).MakeGenericType(pt), target, mi), objArg });
                }
                else throw new Exception("固定参数只支持 int / float / string / bool / Object，" + method + " 要 " + pt.Name);
                mode = "static " + pt.Name + " = " + Convert.ToString(arg, CultureInfo.InvariantCulture);
            }
            else
            {
                mi = evArgs.Length == 1 && !Bool(op, "void") ? methods.FirstOrDefault(m => m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == evArgs[0]) : null;
                if (mi != null)
                {
                    var gm = typeof(UnityEventTools).GetMethods().First(m => m.Name == "AddPersistentListener" && m.IsGenericMethodDefinition && m.GetGenericArguments().Length == 1);
                    gm.MakeGenericMethod(evArgs[0]).Invoke(null, new object[] { ev, Delegate.CreateDelegate(typeof(UnityAction<>).MakeGenericType(evArgs[0]), target, mi) });
                    mode = "dynamic " + evArgs[0].Name + "（事件的值）";
                }
                else
                {
                    mi = methods.FirstOrDefault(m => m.GetParameters().Length == 0);
                    if (mi == null)
                        throw new Exception(method + " 要参数：给 argument（固定值）" + (evArgs.Length == 1 ? "，或让方法参数类型为 " + evArgs[0].Name + " 接收事件值" : ""));
                    UnityEventTools.AddVoidPersistentListener(ev, (UnityAction)Delegate.CreateDelegate(typeof(UnityAction), target, mi));
                    mode = "void";
                }
            }
            EditorUtility.SetDirty(owner);
            b.Created.Add(go);
            d["mode"] = mode;
            d["listeners"] = Enumerable.Range(0, ev.GetPersistentEventCount()).Select(i => Describe(ev, i)).ToList();
            return d;
        }

        // ─────────────────────────── TMP essentials ───────────────────────────

        static Dictionary<string, object> ImportTmpEssentials(Batch b)
        {
#if HAGENT_TMP
            b.Created.Add(null);
            if (Resources.Load("TMP Settings") != null) return new Dictionary<string, object> { ["op"] = "import_tmp_essentials", ["note"] = "已经导入过" };
            foreach (string pkg in new[] { "com.unity.textmeshpro", "com.unity.ugui" })
            {
                var info = UnityEditor.PackageManager.PackageInfo.FindForAssetPath("Packages/" + pkg);
                if (info == null) continue;
                string file = System.IO.Path.Combine(info.resolvedPath, "Package Resources", "TMP Essential Resources.unitypackage");
                if (!System.IO.File.Exists(file)) continue;
                AssetDatabase.ImportPackage(file, false);
                AssetDatabase.Refresh();
                return new Dictionary<string, object>
                {
                    ["op"] = "import_tmp_essentials", ["package"] = file,
                    ["imported"] = Resources.Load("TMP Settings") != null,
                    ["note"] = "已导入到 Assets/TextMesh Pro（如果 imported=false，导入在后台进行，下一次调用时就绪）",
                };
            }
            throw new Exception("找不到 TMP Essential Resources.unitypackage");
#else
            throw new Exception("工程没装 TextMeshPro（2022.3：com.unity.textmeshpro；Unity 6 在 com.unity.ugui 2.x 里）");
#endif
        }

        // ─────────────────────────── describe ───────────────────────────

        static object DescribeCanvases(Dictionary<string, object> a)
        {
            int depth = Int(a, "depth", 8);
            int max = Math.Min(Int(a, "max_nodes", 300), 2000);
            bool compact = Bool(a, "compact", true);
            var roots = new List<GameObject>();
            if (Has(a, "object"))
            {
                var g = Find(Str(a, "object"));
                if (g == null) return Err("找不到对象 " + Str(a, "object"));
                roots.Add(g);
            }
            else
                roots.AddRange(Object.FindObjectsByType<Canvas>(FindObjectsInactive.Include, FindObjectsSortMode.None)
                    .Where(c => c.isRootCanvas && (c.hideFlags & HideFlags.HideInHierarchy) == 0).Select(c => c.gameObject).OrderBy(PathOf));
            var count = new int[1];
            var trees = new List<object>();
            var warnings = new List<string>();
            foreach (var r in roots)
            {
                var rootCanvas = r.GetComponentInParent<Canvas>();
                if (rootCanvas == null || !(r.transform is RectTransform))
                {
                    warnings.Add(PathOf(r) + " 不在 Canvas 下");
                    continue;
                }
                rootCanvas = rootCanvas.rootCanvas;
                trees.Add(Node((RectTransform)r.transform, (RectTransform)rootCanvas.transform, depth, max, compact, count));
            }
            var es = Object.FindObjectsByType<EventSystem>(FindObjectsInactive.Include, FindObjectsSortMode.None);
            bool interactive = roots.Any(r => r.GetComponentInChildren<Selectable>(true) != null);
            if (interactive && es.Length == 0) warnings.Add("场景里没有 EventSystem：按钮等控件收不到点击（ui_edit op=event_system）");
            if (es.Length > 1) warnings.Add("有 " + es.Length + " 个 EventSystem");
#if HAGENT_TMP
            if (!TmpReady(out _) && roots.Any(r => r.GetComponentInChildren<TMP_Text>(true) != null))
                warnings.Add("有 TextMeshPro 文字但 TMP Essential Resources 没导入：文字不显示");
#endif
            var d = new Dictionary<string, object> { ["canvases"] = trees, ["nodes"] = count[0] };
            if (es.Length > 0) d["event_system"] = PathOf(es[0].gameObject) + " (" + (es[0].TryGetComponent(out BaseInputModule m0) ? m0.GetType().Name : "无输入模块") + ")";
            if (count[0] >= max) warnings.Add("节点太多，只列了前 " + max + " 个（给 object 看子树）");
            if (warnings.Count > 0) d["warnings"] = warnings;
            return Ok(d);
        }

        static string Kind(GameObject go)
        {
            string[] order = { "Canvas", "Button", "Toggle", "Slider", "Scrollbar", "TMP_Dropdown", "Dropdown", "TMP_InputField", "InputField", "ScrollRect",
                "TextMeshProUGUI", "Text", "RawImage", "Image", "Mask", "RectMask2D" };
            var names = go.GetComponents<Component>().Where(c => c != null).Select(c => c.GetType().Name).ToList();
            foreach (var o in order) if (names.Contains(o)) return o;
            return "RectTransform";
        }

        static Dictionary<string, object> Node(RectTransform rt, RectTransform root, int depth, int max, bool compact, int[] count)
        {
            count[0]++;
            var go = rt.gameObject;
            string kind = Kind(go);
            var d = new Dictionary<string, object> { ["name"] = go.name, ["kind"] = kind };
            if (!go.activeSelf) d["active"] = false;
            // resolved rect in root-canvas units, top-left origin (what you see on screen, before canvas scaling)
            var corners = new Vector3[4];
            rt.GetWorldCorners(corners);
            float x0 = float.MaxValue, y0 = float.MaxValue, x1 = float.MinValue, y1 = float.MinValue;
            var rr = root.rect;
            foreach (var c in corners)
            {
                var p = root.InverseTransformPoint(c);
                float x = p.x - rr.xMin, y = rr.yMax - p.y;
                x0 = Math.Min(x0, x); x1 = Math.Max(x1, x); y0 = Math.Min(y0, y); y1 = Math.Max(y1, y);
            }
            d["rect"] = new[] { R(x0), R(y0), R(x1 - x0), R(y1 - y0) };
            if (rt != root || go.GetComponent<Canvas>() == null)
                d["layout"] = new Dictionary<string, object>
                {
                    ["anchor_min"] = Value(rt.anchorMin, 0), ["anchor_max"] = Value(rt.anchorMax, 0), ["pivot"] = Value(rt.pivot, 0),
                    ["position"] = Value(rt.anchoredPosition, 0), ["size_delta"] = Value(rt.sizeDelta, 0),
                };
            if (go.TryGetComponent(out Canvas cv))
            {
                d["render_mode"] = cv.renderMode.ToString();
                d["sort_order"] = cv.sortingOrder;
                if (cv.renderMode != RenderMode.ScreenSpaceOverlay) d["camera"] = cv.worldCamera != null ? PathOf(cv.worldCamera.gameObject) : null;
                if (go.TryGetComponent(out CanvasScaler cs))
                    d["scaler"] = cs.uiScaleMode == CanvasScaler.ScaleMode.ScaleWithScreenSize
                        ? (object)new Dictionary<string, object> { ["mode"] = "ScaleWithScreenSize", ["reference_resolution"] = Value(cs.referenceResolution, 0), ["match"] = R(cs.matchWidthOrHeight) }
                        : cs.uiScaleMode.ToString();
                d["canvas_size"] = Value(rt.rect.size, 0);
            }
            var txt = TextOf(go);
            if (txt is Text lt) { d["text"] = Clip(lt.text); d["font_size"] = lt.fontSize; }
#if HAGENT_TMP
            else if (txt is TMP_Text tt) { d["text"] = Clip(tt.text); d["font_size"] = R(tt.fontSize); }
#endif
            if (go.TryGetComponent(out Graphic g))
            {
                d["color"] = Value(g.color, 0);
                if (!g.raycastTarget) d["raycast_target"] = false;
                if (g is Image img && img.sprite != null) d["sprite"] = img.sprite.name;
            }
            if (go.TryGetComponent(out Selectable s) && !s.interactable) d["interactable"] = false;
            if (go.TryGetComponent(out Toggle tg)) d["is_on"] = tg.isOn;
            if (go.TryGetComponent(out Slider sl)) { d["value"] = R(sl.value); d["range"] = new[] { R(sl.minValue), R(sl.maxValue) }; }
            if (go.TryGetComponent(out Dropdown dd)) { d["value"] = dd.value; d["options"] = dd.options.Select(o => o.text).ToList(); }
#if HAGENT_TMP
            if (go.TryGetComponent(out TMP_Dropdown tdd)) { d["value"] = tdd.value; d["options"] = tdd.options.Select(o => o.text).ToList(); }
#endif
            if (go.TryGetComponent(out LayoutGroup lg)) d["layout_group"] = lg.GetType().Name;
            if (go.GetComponent<ContentSizeFitter>() != null) d["content_size_fitter"] = true;
            var events = new List<object>();
            foreach (var c in go.GetComponents<Component>())
            {
                if (!(c is Selectable) && !(c is ScrollRect) && !(c is EventTrigger)) continue;
                var found = new List<(string name, object value)>();
                foreach (var p in c.GetType().GetProperties(BindingFlags.Public | BindingFlags.Instance))
                    if (typeof(UnityEventBase).IsAssignableFrom(p.PropertyType) && p.GetIndexParameters().Length == 0) found.Add((p.Name, p.GetValue(c)));
                foreach (var f in c.GetType().GetFields(BindingFlags.Public | BindingFlags.Instance))
                    if (typeof(UnityEventBase).IsAssignableFrom(f.FieldType)) found.Add((f.Name, f.GetValue(c)));
                foreach (var (evName, val) in found)
                {
                    if (!(val is UnityEventBase ev) || ev.GetPersistentEventCount() == 0) continue;
                    events.Add(new Dictionary<string, object> { ["event"] = evName, ["listeners"] = Enumerable.Range(0, ev.GetPersistentEventCount()).Select(i => Describe(ev, i)).ToList() });
                }
            }
            if (events.Count > 0) d["events"] = events;
            // composite controls: their internal children (label, fill, handle, template) are noise unless compact=false
            IEnumerable<Transform> kids = rt.Cast<Transform>();
            if (compact)
            {
                if (go.TryGetComponent(out ScrollRect sr)) kids = sr.content != null ? sr.content.Cast<Transform>() : Enumerable.Empty<Transform>();
                else if (go.GetComponent<Selectable>() != null) kids = Enumerable.Empty<Transform>();
            }
            var list = kids.OfType<RectTransform>().ToList();
            if (list.Count > 0)
            {
                if (depth <= 0 || count[0] >= max) d["children_count"] = list.Count;
                else d["children"] = list.TakeWhile(_ => count[0] < max).Select(c => (object)Node(c, root, depth - 1, max, compact, count)).ToList();
            }
            return d;
        }

        static string Clip(string s) => s == null ? null : s.Length > 200 ? s.Substring(0, 200) + "…" : s;
    }
}
#endif
