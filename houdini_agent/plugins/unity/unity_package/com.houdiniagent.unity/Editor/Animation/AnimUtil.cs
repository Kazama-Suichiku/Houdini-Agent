// Shared helpers of the Animation area: loading clips ("Assets/X.fbx:Clip", .anim), folders, op-list execution.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using UnityEditor;
using UnityEngine;
using static HoudiniAgent.Unity.Tools;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    static class AnimUtil
    {
        public static bool IsPreview(Object o) => o.name.StartsWith("__preview__", StringComparison.Ordinal);

        /// Real clips of an asset (model sub-clips without Unity's "__preview__" copies, or the .anim itself).
        public static List<AnimationClip> ClipsAt(string path) =>
            AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>().Where(c => !IsPreview(c)).ToList();

        /// "Assets/A/Walk.anim", "Assets/A/Char.fbx:Walk" or "Assets/A/Char.fbx" (its only / first clip).
        public static AnimationClip LoadClip(string spec)
        {
            if (string.IsNullOrEmpty(spec)) throw new Exception("没有给动画片段");
            string path = spec, sub = null;
            int colon = spec.LastIndexOf(':');
            if (colon > 2)
            {
                path = spec.Substring(0, colon);
                sub = spec.Substring(colon + 1);
            }
            if (AssetDatabase.LoadMainAssetAtPath(path) == null) throw new Exception("资产不存在：" + path);
            var clips = ClipsAt(path);
            if (clips.Count == 0) throw new Exception(path + " 里没有动画片段（模型的 import_animation 关了，或不是动画资产）");
            if (sub == null)
            {
                if (clips.Count > 1 && !path.EndsWith(".anim", StringComparison.OrdinalIgnoreCase))
                    throw new Exception(path + " 里有多个片段，写成 path:片段名。可选：" + string.Join(", ", clips.Select(c => c.name)));
                return clips[0];
            }
            var c = clips.FirstOrDefault(x => x.name == sub) ?? clips.FirstOrDefault(x => string.Equals(x.name, sub, StringComparison.OrdinalIgnoreCase));
            if (c == null) throw new Exception(path + " 里没有片段 " + sub + "。可选：" + string.Join(", ", clips.Select(x => x.name)));
            return c;
        }

        public static string ClipSpec(Motion m)
        {
            if (m == null) return null;
            string p = AssetDatabase.GetAssetPath(m);
            if (string.IsNullOrEmpty(p)) return m.name;
            return p.EndsWith(".anim", StringComparison.OrdinalIgnoreCase) ? p : p + ":" + m.name;
        }

        public static void EnsureFolder(string assetPath)
        {
            string dir = System.IO.Path.GetDirectoryName(assetPath)?.Replace('\\', '/');
            if (string.IsNullOrEmpty(dir) || AssetDatabase.IsValidFolder(dir)) return;
            EnsureFolder(dir);
            string parent = System.IO.Path.GetDirectoryName(dir).Replace('\\', '/');
            AssetDatabase.CreateFolder(parent, System.IO.Path.GetFileName(dir));
        }

        public static List<Dictionary<string, object>> Ops(Dictionary<string, object> a)
        {
            if (!a.TryGetValue("ops", out var v) || !(v is IList l)) throw new Exception("ops 要是操作列表 [{op: ...}, ...]");
            return l.Cast<object>().Select(x => x as Dictionary<string, object> ?? throw new Exception("ops 里每一项要是对象 {op: ...}")).ToList();
        }

        /// Runs ops in order inside one Undo group; each op's result or error is reported, later ops still run
        /// unless stop_on_error.
        public static (List<object> results, int failed) RunOps(string label, List<Dictionary<string, object>> ops, bool stopOnError,
            Func<string, Dictionary<string, object>, Dictionary<string, object>> run)
        {
            Undo.IncrementCurrentGroup();
            Undo.SetCurrentGroupName(label);
            int group = Undo.GetCurrentGroup();
            var results = new List<object>();
            int failed = 0;
            for (int i = 0; i < ops.Count; i++)
            {
                var op = ops[i];
                string name = Str(op, "op");
                var r = new Dictionary<string, object> { ["i"] = i, ["op"] = name };
                if (failed > 0 && stopOnError)
                {
                    r["skipped"] = true;
                    results.Add(r);
                    continue;
                }
                try
                {
                    var res = run(name, op);
                    r["ok"] = true;
                    if (res != null)
                        foreach (var kv in res) r[kv.Key] = kv.Value;
                }
                catch (Exception e)
                {
                    failed++;
                    r["ok"] = false;
                    r["error"] = e.Message;
                }
                results.Add(r);
            }
            Undo.CollapseUndoOperations(group);
            return (results, failed);
        }

        public static string Norm(string s) => (s ?? "").Replace("_", "").Replace(" ", "").Replace("-", "").ToLowerInvariant();

        public static T ParseEnum<T>(string s, string what) where T : struct
        {
            foreach (T v in Enum.GetValues(typeof(T)))
                if (Norm(v.ToString()) == Norm(s)) return v;
            throw new Exception(what + " 可选：" + string.Join(", ", Enum.GetNames(typeof(T))));
        }

        public static Vector2 Vec2(object v)
        {
            if (v is IList l && l.Count >= 2) return new Vector2(F(l[0]), F(l[1]));
            throw new Exception("要是 [x, y]");
        }

        public static float Fl(Dictionary<string, object> a, string k, float def = 0) => (float)Num(a, k, def);

        public static string Inv(double d) => d.ToString(CultureInfo.InvariantCulture);
    }
}
