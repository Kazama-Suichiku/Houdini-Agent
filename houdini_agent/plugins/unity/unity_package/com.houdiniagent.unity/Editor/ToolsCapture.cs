// unity_capture_view: render the scene view's camera, a scene camera or a framing of objects to a PNG.
// ui: Screen Space Overlay canvases are drawn by no camera, so for the capture they are switched to Screen Space
// Camera on the capture camera (restored right after). annotate: world grid on the ground + numbered object labels,
// drawn on the CPU into the image with a small built-in bitmap font (no dependencies).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Reflection;
using UnityEditor;
using UnityEngine;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    public static partial class Tools
    {
        static object CaptureView(Dictionary<string, object> a)
        {
            int w = Mathf.Clamp(Int(a, "width", 1280), 64, 3840);
            int h = Mathf.Clamp(Int(a, "height", 720), 64, 2160);
            string source = Str(a, "source", "scene");
            var frame = StrList(a, "frame");
            Camera cam;
            GameObject temp = null;
            string described;
            if (source == "camera" || source == "game")
            {
                string name = Str(a, "camera");
                if (name.Length > 0)
                {
                    var go = Find(name);
                    cam = go != null ? go.GetComponent<Camera>() : null;
                    if (cam == null) return Err("找不到相机 " + name);
                }
                else
                {
                    cam = Camera.main ?? Object.FindObjectsByType<Camera>(FindObjectsSortMode.None).FirstOrDefault(c => c.enabled && c.gameObject.activeInHierarchy);
                    if (cam == null) return Err("场景里没有可用的相机（没有 MainCamera 标签的相机）");
                }
                described = "camera " + PathOf(cam.gameObject);
            }
            else
            {
                var sv = SceneView.lastActiveSceneView;
                temp = new GameObject("HoudiniAgentCapture") { hideFlags = HideFlags.HideAndDontSave };
                cam = temp.AddComponent<Camera>();
                if (sv != null)
                {
                    cam.CopyFrom(sv.camera);
                    cam.cameraType = CameraType.Game;
                }
                cam.enabled = false;
                described = "scene view";
                if (frame.Count > 0)
                {
                    var missing = new List<string>();
                    var objs = FindMany(frame, missing);
                    // Terrains have no Renderer: use their data's world bounds.
                    var rs = objs.SelectMany(o => o.GetComponentsInChildren<Renderer>()).Select(r => r.bounds)
                        .Concat(objs.SelectMany(o => o.GetComponentsInChildren<Terrain>())
                            .Where(t => t.terrainData != null)
                            .Select(t => new Bounds(t.transform.position + t.terrainData.bounds.center, t.terrainData.bounds.size)))
                        .ToList();
                    Bounds b;
                    if (rs.Count > 0)
                    {
                        b = rs[0];
                        foreach (var r in rs) b.Encapsulate(r);
                    }
                    else if (objs.Count > 0)
                    {
                        b = new Bounds(objs[0].transform.position, Vector3.one);
                        foreach (var o in objs) b.Encapsulate(o.transform.position);
                    }
                    else
                    {
                        Object.DestroyImmediate(temp);
                        return Err("要框住的对象都没找到：" + string.Join(", ", missing));
                    }
                    float pitch = (float)Num(a, "pitch", 25);
                    float yaw = (float)Num(a, "yaw", 45);
                    var rot = Quaternion.Euler(pitch, yaw, 0);
                    cam.orthographic = false;
                    cam.fieldOfView = 50;
                    float radius = Mathf.Max(b.extents.magnitude, 0.01f) * (float)Num(a, "margin", 1.2);
                    float dist = radius / Mathf.Sin(cam.fieldOfView * 0.5f * Mathf.Deg2Rad * Mathf.Min(1f, (float)w / h));
                    cam.transform.rotation = rot;
                    cam.transform.position = b.center - rot * Vector3.forward * dist;
                    cam.nearClipPlane = Mathf.Max(0.01f, dist - radius * 2);
                    cam.farClipPlane = dist + radius * 4 + 1000;
                    described = "framing " + string.Join(", ", objs.Select(o => o.name));
                }
                else if (sv == null)
                {
                    Object.DestroyImmediate(temp);
                    return Err("没有打开的场景视图：传 frame 指定要看的对象，或 source=camera");
                }
            }
            bool annotate = Bool(a, "annotate");
            bool ui = Has(a, "ui") ? Bool(a, "ui") : temp == null && !annotate;     // labels over a HUD confuse more than they help
            var rt = RenderTexture.GetTemporary(w, h, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB);
            var prevTarget = cam.targetTexture;
            var prevActive = RenderTexture.active;
            var prevAspect = cam.aspect;
            int prevMask = cam.cullingMask;
            List<OverlaySwap> swapped = null;
            try
            {
                cam.targetTexture = rt;
                cam.aspect = (float)w / h;
                if (ui) swapped = OverlayToCamera(cam);
                cam.Render();
                var docs = ui ? RenderUIToolkit(rt) : null;
                RenderTexture.active = rt;
                var tex = new Texture2D(w, h, TextureFormat.RGB24, false);
                tex.ReadPixels(new Rect(0, 0, w, h), 0, 0);
                var result = new Dictionary<string, object>
                {
                    ["view"] = described, ["width"] = w, ["height"] = h, ["camera_position"] = Value(cam.transform.position, 0),
                    ["camera_rotation"] = Value(cam.transform.eulerAngles, 0),
                };
                if (swapped != null && swapped.Count > 0) result["overlay_canvases"] = swapped.Select(s => PathOf(s.Canvas.gameObject)).ToList();
                if (docs != null && docs.Count > 0) result["ui_documents"] = docs;
                if (annotate)
                {
                    var px = tex.GetPixels32();
                    var ann = new Annotator(cam, w, h, px, Math.Max(1, Int(a, "max_labels", 40)));
                    result["annotations"] = ann.Run(out var grid);
                    if (grid != null) result["grid"] = grid;
                    result["annotation_note"] = "黄色编号对应 annotations（screen 为图片像素坐标，左上角原点）；" + (grid != null
                        ? "灰蓝网格画在 y=" + Fmt((float)(double)grid["plane_y"]) + " m 的地面上，每格 " + Fmt((float)(double)grid["spacing"]) + " m，红线是 X 轴（z=0），蓝线是 Z 轴（x=0）"
                        : "没有画网格（地面和相机同高）");
                    tex.SetPixels32(px);
                }
                tex.Apply();
                byte[] png = tex.EncodeToPNG();
                Object.DestroyImmediate(tex);
                result["_viewport_image"] = Convert.ToBase64String(png);
                result["_image_media_type"] = "image/png";
                return Ok(result);
            }
            finally
            {
                if (swapped != null) RestoreOverlays(swapped);
                cam.cullingMask = prevMask;
                cam.targetTexture = prevTarget;
                cam.aspect = prevAspect;
                if (temp == null) cam.ResetAspect();
                RenderTexture.active = prevActive;
                RenderTexture.ReleaseTemporary(rt);
                if (temp != null) Object.DestroyImmediate(temp);
            }
        }

        static string Fmt(float m)
        {
            double r = Math.Round(m, 1) + 0.0;
            return Math.Abs(r - Math.Round(r)) < 1e-6 ? Math.Round(r).ToString("0", CultureInfo.InvariantCulture) : r.ToString("0.0", CultureInfo.InvariantCulture);
        }

        // ─────────────────────────── overlay canvases ───────────────────────────

        struct OverlaySwap
        {
            public Canvas Canvas;
            public RenderMode Mode;
            public Camera Camera;
            public float Distance;
        }

        static List<OverlaySwap> OverlayToCamera(Camera cam)
        {
            var list = new List<OverlaySwap>();
            foreach (var c in Object.FindObjectsByType<Canvas>(FindObjectsSortMode.None))
            {
                if (!c.isRootCanvas || !c.isActiveAndEnabled) continue;
                bool overlay = c.renderMode == RenderMode.ScreenSpaceOverlay || (c.renderMode == RenderMode.ScreenSpaceCamera && c.worldCamera == null);
                if (!overlay) continue;
                list.Add(new OverlaySwap { Canvas = c, Mode = c.renderMode, Camera = c.worldCamera, Distance = c.planeDistance });
                c.renderMode = RenderMode.ScreenSpaceCamera;
                c.worldCamera = cam;
                c.planeDistance = cam.nearClipPlane * 1.05f + 0.001f;
            }
            if (list.Count > 0)
            {
                // the capture camera has the capture culling mask: make sure the canvases' layers are drawn
                foreach (var s in list) cam.cullingMask |= 1 << s.Canvas.gameObject.layer;
                RefreshScalers(list);
            }
            return list;
        }

        static void RestoreOverlays(List<OverlaySwap> list)
        {
            foreach (var s in list)
            {
                if (s.Canvas == null) continue;
                s.Canvas.renderMode = s.Mode;
                s.Canvas.worldCamera = s.Camera;
                s.Canvas.planeDistance = s.Distance;
            }
            if (list.Count > 0) RefreshScalers(list);
        }

        /// CanvasScaler (uGUI package, not referenced by the core) recomputes its scale factor only in Update: call its Handle().
        static void RefreshScalers(List<OverlaySwap> list)
        {
            foreach (var s in list)
            {
                if (s.Canvas == null) continue;
                foreach (var mb in s.Canvas.GetComponents<MonoBehaviour>())
                {
                    if (mb == null || mb.GetType().Name != "CanvasScaler") continue;
                    try
                    {
                        mb.GetType().GetMethod("Handle", BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public)?.Invoke(mb, null);
                    }
                    catch
                    {
                    }
                }
            }
            Canvas.ForceUpdateCanvases();
        }

        /// UI Toolkit runtime panels draw into the Game view only. For the capture, point their PanelSettings at the capture
        /// texture (panels do not clear it by default), lay out and repaint them through the internal offscreen path, restore.
        static List<string> RenderUIToolkit(RenderTexture rt)
        {
            var drawn = new List<string>();
            var docs = Object.FindObjectsByType<UnityEngine.UIElements.UIDocument>(FindObjectsSortMode.None)
                .Where(d => d.isActiveAndEnabled && d.panelSettings != null && d.panelSettings.targetTexture == null).ToList();
            if (docs.Count == 0) return drawn;
            const BindingFlags all = BindingFlags.Static | BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public;
            var util = typeof(UnityEngine.UIElements.PanelSettings).Assembly.GetType("UnityEngine.UIElements.UIElementsRuntimeUtility");
            var repaint = util?.GetMethod("RepaintOffscreenPanels", all);
            var apply = typeof(UnityEngine.UIElements.PanelSettings).GetMethod("ApplyPanelSettings", all);
            if (repaint == null || apply == null) return drawn;        // internals changed in this Unity version: skip UI Toolkit
            var settings = docs.Select(d => d.panelSettings).Distinct().ToList();
            try
            {
                foreach (var ps in settings)
                {
                    ps.targetTexture = rt;
                    apply.Invoke(ps, null);
                }
                util.GetMethod("UpdateRuntimePanels", all)?.Invoke(null, null);
                foreach (var d in docs)
                {
                    var panel = d.rootVisualElement?.panel;
                    panel?.GetType().GetMethod("ValidateLayout", all)?.Invoke(panel, null);
                }
                repaint.Invoke(null, null);
                drawn.AddRange(docs.Select(d => PathOf(d.gameObject)));
            }
            catch (Exception e)
            {
                Debug.LogWarning("[Houdini Agent] UI Toolkit panels not captured: " + e.Message);
            }
            finally
            {
                foreach (var ps in settings)
                {
                    ps.targetTexture = null;
                    try
                    {
                        apply.Invoke(ps, null);
                    }
                    catch
                    {
                    }
                }
            }
            return drawn;
        }

        // ─────────────────────────── annotation ───────────────────────────

        class Annotator
        {
            readonly Camera _cam;
            readonly int _w, _h, _max;
            readonly Color32[] _px;
            readonly List<RectInt> _taken = new List<RectInt>();

            public Annotator(Camera cam, int w, int h, Color32[] px, int max)
            {
                _cam = cam;
                _w = w;
                _h = h;
                _px = px;
                _max = max;
            }

            /// Image coordinates (top-left origin) and view depth; null when behind the camera.
            Vector3? Project(Vector3 world)
            {
                var sp = _cam.WorldToScreenPoint(world);
                if (sp.z <= _cam.nearClipPlane * 0.5f) return null;
                return new Vector3(sp.x, _h - sp.y, sp.z);
            }

            struct Cand
            {
                public GameObject Go;
                public Vector3 Center;
                public float Radius, Size;
                public Vector3 Screen;
            }

            static GameObject Owner(GameObject go)
            {
                var root = PrefabUtility.GetOutermostPrefabInstanceRoot(go);
                return root != null ? root : go;
            }

            public List<object> Run(out Dictionary<string, object> grid)
            {
                var labels = Candidates();
                // reserve the label boxes first so grid numbers never cover them
                var placed = new List<(Cand c, RectInt box)>();
                foreach (var c in labels)
                {
                    string s = (placed.Count + 1).ToString(CultureInfo.InvariantCulture);
                    int tw = TextWidth(s, 2) + 6, th = 7 * 2 + 4;
                    int x = (int)c.Screen.x, y = (int)c.Screen.y;
                    var options = new[]
                    {
                        new RectInt(x + 6, y - th - 4, tw, th), new RectInt(x + 6, y + 6, tw, th),
                        new RectInt(x - 6 - tw, y - th - 4, tw, th), new RectInt(x - 6 - tw, y + 6, tw, th),
                    };
                    var box = options.FirstOrDefault(o => Inside(o) && Free(o));
                    if (box.width == 0) box = options[0];
                    _taken.Add(box);
                    placed.Add((c, box));
                }
                grid = DrawGrid();
                var yellow = new Color32(255, 217, 26, 255);
                var outList = new List<object>();
                for (int i = 0; i < placed.Count; i++)
                {
                    var (c, box) = placed[i];
                    int x = (int)c.Screen.x, y = (int)c.Screen.y;
                    FillRect(x - 4, y - 4, 8, 8, new Color32(0, 0, 0, 255), 1f);
                    FillRect(x - 3, y - 3, 6, 6, yellow, 1f);
                    FillRect(box.x, box.y, box.width, box.height, new Color32(0, 0, 0, 255), 0.72f);
                    DrawText((i + 1).ToString(CultureInfo.InvariantCulture), box.x + 3, box.y + 2, 2, yellow);
                    outList.Add(new Dictionary<string, object>
                    {
                        ["n"] = i + 1, ["path"] = PathOf(c.Go), ["screen"] = new[] { x, y }, ["position"] = Value(c.Center, 0),
                        ["distance"] = Math.Round(Vector3.Distance(_cam.transform.position, c.Center), 2),
                    });
                }
                return outList;
            }

            List<Cand> Candidates()
            {
                var bounds = new Dictionary<GameObject, Bounds>();
                foreach (var r in Object.FindObjectsByType<Renderer>(FindObjectsSortMode.None))
                {
                    if (!r.enabled || !r.gameObject.activeInHierarchy || (r.gameObject.hideFlags & HideFlags.HideInHierarchy) != 0) continue;
                    if (r is ParticleSystemRenderer || r is TrailRenderer || r is LineRenderer) continue;
                    if ((_cam.cullingMask & (1 << r.gameObject.layer)) == 0) continue;
                    var o = Owner(r.gameObject);
                    if (bounds.TryGetValue(o, out var b))
                    {
                        b.Encapsulate(r.bounds);
                        bounds[o] = b;
                    }
                    else bounds[o] = r.bounds;
                }
                var pos = _cam.transform.position;
                float tanHalf = Mathf.Tan(_cam.fieldOfView * 0.5f * Mathf.Deg2Rad);
                var cands = new List<Cand>();
                void Consider(GameObject go, Vector3 center, float radius, bool point)
                {
                    var s = Project(center);
                    if (s == null) return;
                    var sv = s.Value;
                    if (sv.x < 0 || sv.x >= _w || sv.y < 0 || sv.y >= _h) return;
                    float size = point ? 12f : _cam.orthographic ? radius / _cam.orthographicSize * _h * 0.5f : radius / (sv.z * tanHalf) * _h * 0.5f;
                    if (size < 6f) return;
                    cands.Add(new Cand { Go = go, Center = center, Radius = radius, Size = size, Screen = sv });
                }
                foreach (var kv in bounds)
                {
                    var b = kv.Value;
                    if (b.Contains(pos)) continue;          // camera inside it (sky dome, big volume): nothing to point at
                    Consider(kv.Key, b.center, b.extents.magnitude, false);
                }
                foreach (var l in Object.FindObjectsByType<Light>(FindObjectsSortMode.None))
                    if (l.isActiveAndEnabled && !bounds.ContainsKey(Owner(l.gameObject)) && l.type != LightType.Directional)
                        Consider(l.gameObject, l.transform.position, 0, true);
                foreach (var c in Object.FindObjectsByType<Camera>(FindObjectsSortMode.None))
                    if (c != _cam && c.isActiveAndEnabled && (c.hideFlags & HideFlags.HideAndDontSave) == 0 && !bounds.ContainsKey(Owner(c.gameObject)))
                        Consider(c.gameObject, c.transform.position, 0, true);
                cands.Sort((x, y) => y.Size.CompareTo(x.Size));
                var outList = new List<Cand>();
                foreach (var c in cands.Take(_max * 2))
                {
                    // occluded: the first collider on the way belongs to something else and is well in front of the centre
                    var d = c.Center - pos;
                    float dist = d.magnitude;
                    if (dist > 1e-4f && Physics.Raycast(pos, d / dist, out var hit, dist, ~0, QueryTriggerInteraction.Ignore)
                        && hit.distance < dist - Mathf.Max(c.Radius * 0.5f, 0.05f))
                    {
                        var hitOwner = Owner(hit.collider.gameObject);
                        if (hitOwner != c.Go && !hit.collider.transform.IsChildOf(c.Go.transform)) continue;
                    }
                    outList.Add(c);
                    if (outList.Count >= _max) break;
                }
                return outList;
            }

            static float NiceSpacing(float dist)
            {
                foreach (float s in new[] { 0.1f, 0.2f, 0.5f, 1f, 2f, 5f, 10f, 20f, 50f, 100f, 200f, 500f, 1000f, 2000f, 5000f })
                    if (s >= dist / 8f) return s;
                return 10000f;
            }

            /// Ground height: the largest (by horizontal area) surface under the view centre, so a crate the centre ray
            /// happens to hit does not lift the grid; no colliders → straight down from the camera; nothing → y = 0.
            bool Ground(out Vector3 focus, out float gy)
            {
                var o = _cam.transform.position;
                var f = _cam.transform.forward;
                focus = Vector3.zero;
                gy = 0;
                if (Physics.Raycast(o, f, out var hit, _cam.farClipPlane, ~0, QueryTriggerInteraction.Ignore))
                {
                    var best = hit;
                    float area = Area(hit.collider);
                    foreach (var h in Physics.RaycastAll(hit.point + Vector3.up * 0.05f, Vector3.down, 10000f, ~0, QueryTriggerInteraction.Ignore))
                        if (h.normal.y > 0.5f && Area(h.collider) > area)
                        {
                            best = h;
                            area = Area(h.collider);
                        }
                    gy = best.point.y;
                }
                else if (Physics.Raycast(o, Vector3.down, out var down, 100000f, ~0, QueryTriggerInteraction.Ignore)) gy = down.point.y;
                float height = Mathf.Abs(o.y - gy);
                if (height < 0.01f) return false;
                if (f.y * (gy - o.y) > 1e-4f) focus = o + f * ((gy - o.y) / f.y);
                else
                {
                    var flat = new Vector3(f.x, 0, f.z);
                    flat = flat.sqrMagnitude > 1e-8f ? flat.normalized : Vector3.forward;
                    focus = new Vector3(o.x, gy, o.z) + flat * Mathf.Max(10f, height * 4f);
                }
                return true;
            }

            static float Area(Collider c)
            {
                var s = c.bounds.size;
                return s.x * s.z;
            }

            Dictionary<string, object> DrawGrid()
            {
                if (!Ground(out var focus, out float gy)) return null;
                float spacing = NiceSpacing(Vector3.Distance(focus, _cam.transform.position));
                const int n = 10;
                float fx = Mathf.Round(focus.x / spacing) * spacing, fz = Mathf.Round(focus.z / spacing) * spacing;
                float span = n * spacing;
                var thin = new Color32(150, 170, 195, 255);
                var labelColor = new Color32(220, 232, 255, 255);
                foreach (bool alongZ in new[] { true, false })       // alongZ: lines x = const (parallel to Z)
                    for (int i = -n; i <= n; i++)
                    {
                        float c = (alongZ ? fx : fz) + i * spacing;
                        bool axis = Mathf.Abs(c) < spacing * 1e-3f;
                        var col = axis ? (alongZ ? new Color32(60, 120, 255, 255) : new Color32(255, 60, 60, 255)) : thin;
                        Vector3? prev = null;
                        for (int k = 0; k <= 64; k++)
                        {
                            float t = -span + 2f * span * k / 64f;
                            var p = Project(alongZ ? new Vector3(c, gy, fz + t) : new Vector3(fx + t, gy, c));
                            if (p != null && prev != null)
                            {
                                var a = prev.Value;
                                var b = p.Value;
                                if (Mathf.Max(Mathf.Abs(a.x), Mathf.Abs(b.x)) < _w * 4 && Mathf.Max(Mathf.Abs(a.y), Mathf.Abs(b.y)) < _h * 4)
                                {
                                    Line(a.x, a.y, b.x, b.y, col, axis ? 0.95f : 0.55f);
                                    if (axis) Line(a.x + 1, a.y + 1, b.x + 1, b.y + 1, col, 0.95f);
                                }
                            }
                            prev = p;
                        }
                        if (i % 2 != 0) continue;
                        var q = Project(alongZ ? new Vector3(c, gy, fz) : new Vector3(fx, gy, c));
                        if (q == null) continue;
                        string tag = (alongZ ? "x=" : "z=") + Fmt(c) + "m";
                        var box = new RectInt((int)q.Value.x + 2, (int)q.Value.y + 3, TextWidth(tag, 1) + 6, 7 + 4);
                        if (!Inside(box) || !Free(box)) continue;
                        _taken.Add(box);
                        FillRect(box.x, box.y, box.width, box.height, new Color32(0, 0, 0, 255), 0.6f);
                        DrawText(tag, box.x + 3, box.y + 2, 1, labelColor);
                    }
                return new Dictionary<string, object>
                {
                    ["plane_y"] = Math.Round(gy, 3), ["spacing"] = (double)spacing, ["focus"] = Value(focus, 0),
                };
            }

            bool Inside(RectInt r) => r.x >= 0 && r.y >= 0 && r.xMax <= _w && r.yMax <= _h;
            bool Free(RectInt r) => !_taken.Any(t => t.Overlaps(r));

            // ── raster ops (top-left coordinates; the pixel buffer is bottom-up) ──

            void Blend(int x, int y, Color32 c, float alpha)
            {
                if (x < 0 || y < 0 || x >= _w || y >= _h) return;
                int i = (_h - 1 - y) * _w + x;
                var d = _px[i];
                _px[i] = new Color32((byte)(d.r + (c.r - d.r) * alpha), (byte)(d.g + (c.g - d.g) * alpha), (byte)(d.b + (c.b - d.b) * alpha), 255);
            }

            void FillRect(int x, int y, int w, int h, Color32 c, float alpha)
            {
                for (int yy = y; yy < y + h; yy++)
                for (int xx = x; xx < x + w; xx++)
                    Blend(xx, yy, c, alpha);
            }

            void Line(float x0, float y0, float x1, float y1, Color32 c, float alpha)
            {
                float dx = x1 - x0, dy = y1 - y0;
                int steps = (int)Mathf.Ceil(Mathf.Max(Mathf.Abs(dx), Mathf.Abs(dy)));
                if (steps > 20000) return;
                int lx = int.MinValue, ly = int.MinValue;
                for (int s = 0; s <= steps; s++)
                {
                    float t = steps == 0 ? 0 : (float)s / steps;
                    int x = Mathf.RoundToInt(x0 + dx * t), y = Mathf.RoundToInt(y0 + dy * t);
                    if (x == lx && y == ly) continue;
                    lx = x;
                    ly = y;
                    Blend(x, y, c, alpha);
                }
            }

            static int TextWidth(string s, int scale) => s.Length * 6 * scale - scale;

            void DrawText(string s, int x, int y, int scale, Color32 c)
            {
                foreach (char ch in s)
                {
                    if (Glyphs.TryGetValue(ch, out var rows))
                        for (int r = 0; r < 7; r++)
                        for (int col = 0; col < 5; col++)
                            if (rows[r][col] == '#')
                                for (int sy = 0; sy < scale; sy++)
                                for (int sx = 0; sx < scale; sx++)
                                    Blend(x + col * scale + sx, y + r * scale + sy, c, 1f);
                    x += 6 * scale;
                }
            }

            static readonly Dictionary<char, string[]> Glyphs = new Dictionary<char, string[]>
            {
                ['0'] = new[] { " ### ", "#   #", "#  ##", "# # #", "##  #", "#   #", " ### " },
                ['1'] = new[] { "  #  ", " ##  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### " },
                ['2'] = new[] { " ### ", "#   #", "    #", "   # ", "  #  ", " #   ", "#####" },
                ['3'] = new[] { "#####", "   # ", "  #  ", "   # ", "    #", "#   #", " ### " },
                ['4'] = new[] { "   # ", "  ## ", " # # ", "#  # ", "#####", "   # ", "   # " },
                ['5'] = new[] { "#####", "#    ", "#### ", "    #", "    #", "#   #", " ### " },
                ['6'] = new[] { "  ## ", " #   ", "#    ", "#### ", "#   #", "#   #", " ### " },
                ['7'] = new[] { "#####", "    #", "   # ", "  #  ", " #   ", " #   ", " #   " },
                ['8'] = new[] { " ### ", "#   #", "#   #", " ### ", "#   #", "#   #", " ### " },
                ['9'] = new[] { " ### ", "#   #", "#   #", " ####", "    #", "   # ", " ##  " },
                ['-'] = new[] { "     ", "     ", "     ", " ### ", "     ", "     ", "     " },
                ['.'] = new[] { "     ", "     ", "     ", "     ", "     ", " ##  ", " ##  " },
                ['='] = new[] { "     ", "     ", "#####", "     ", "#####", "     ", "     " },
                ['m'] = new[] { "     ", "     ", "## # ", "# # #", "# # #", "# # #", "# # #" },
                ['x'] = new[] { "     ", "     ", "#   #", " # # ", "  #  ", " # # ", "#   #" },
                ['z'] = new[] { "     ", "     ", "#####", "   # ", "  #  ", " #   ", "#####" },
            };
        }
    }
}
