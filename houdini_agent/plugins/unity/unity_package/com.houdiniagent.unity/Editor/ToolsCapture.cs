// unity_capture_view: render the scene view's camera, a scene camera or a framing of objects to a PNG.
using System;
using System.Collections.Generic;
using System.Linq;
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
                    cam = Camera.main ?? Object.FindObjectsOfType<Camera>().FirstOrDefault(c => c.enabled && c.gameObject.activeInHierarchy);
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
                    var rs = objs.SelectMany(o => o.GetComponentsInChildren<Renderer>()).ToList();
                    Bounds b;
                    if (rs.Count > 0)
                    {
                        b = rs[0].bounds;
                        foreach (var r in rs) b.Encapsulate(r.bounds);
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
            var rt = RenderTexture.GetTemporary(w, h, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB);
            var prevTarget = cam.targetTexture;
            var prevActive = RenderTexture.active;
            var prevAspect = cam.aspect;
            try
            {
                cam.targetTexture = rt;
                cam.aspect = (float)w / h;
                cam.Render();
                RenderTexture.active = rt;
                var tex = new Texture2D(w, h, TextureFormat.RGB24, false);
                tex.ReadPixels(new Rect(0, 0, w, h), 0, 0);
                tex.Apply();
                byte[] png = tex.EncodeToPNG();
                Object.DestroyImmediate(tex);
                return Ok(new Dictionary<string, object>
                {
                    ["view"] = described, ["width"] = w, ["height"] = h, ["camera_position"] = Value(cam.transform.position, 0),
                    ["camera_rotation"] = Value(cam.transform.eulerAngles, 0),
                    ["_viewport_image"] = Convert.ToBase64String(png), ["_image_media_type"] = "image/png",
                });
            }
            finally
            {
                cam.targetTexture = prevTarget;
                cam.aspect = prevAspect;
                if (temp == null) cam.ResetAspect();
                RenderTexture.active = prevActive;
                RenderTexture.ReleaseTemporary(rt);
                if (temp != null) Object.DestroyImmediate(temp);
            }
        }
    }
}
