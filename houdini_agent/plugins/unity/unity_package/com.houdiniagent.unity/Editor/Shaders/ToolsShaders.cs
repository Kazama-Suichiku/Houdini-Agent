// unity_shader_info (read-only): list shaders, describe one (properties, keywords, subshaders / passes / tags),
// compile errors and warnings (ShaderUtil.GetShaderMessages), and whether the active render pipeline can draw it.
using System;
using System.Collections.Generic;
using System.Linq;
using UnityEditor;
using UnityEditor.Rendering;
using UnityEngine;
using UnityEngine.Rendering;
using static HoudiniAgent.Unity.Tools;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    static class ToolsShaders
    {
        static ToolsShaders()
        {
            Tools.Register("shader_info", ShaderInfo);
        }

        static object ShaderInfo(Dictionary<string, object> a)
        {
            switch (Str(a, "action", Has(a, "shader") ? "describe" : "list"))
            {
                case "list": return List(a);
                case "describe": return DescribeOne(a);
                case "errors": return Errors(a);
            }
            return Err("未知 action：" + Str(a, "action") + "（list / describe / errors）");
        }

        static Shader Resolve(string spec, out string path)
        {
            path = null;
            Shader s = null;
            if (spec.StartsWith("Assets/") || spec.StartsWith("Packages/"))
            {
                s = AssetDatabase.LoadAssetAtPath<Shader>(spec);
                if (s == null && AssetDatabase.LoadAssetAtPath<Material>(spec) is Material m) s = m.shader;
            }
            else s = Shader.Find(spec);
            if (s == null) throw new Exception("找不到着色器 " + spec + "（着色器名如 Universal Render Pipeline/Lit，或 .shader / .shadergraph / .mat 资产路径）");
            path = AssetDatabase.GetAssetPath(s);
            return s;
        }

        /// Importer log (Shader Graph validation errors such as a missing Sub Graph land here, not in GetShaderMessages:
        /// the graph then imports as an error shader).
        static List<(bool error, string message)> ImportLogOf(string path)
        {
            var r = new List<(bool, string)>();
            if (string.IsNullOrEmpty(path) || !(path.StartsWith("Assets/") || path.StartsWith("Packages/"))) return r;
            foreach (var log in AssetDatabase.LoadAllAssetsAtPath(path).OfType<UnityEditor.AssetImporters.ImportLog>())
                foreach (var e in log.logEntries)
                    r.Add(((e.flags & UnityEditor.AssetImporters.ImportLogFlags.Error) != 0, e.message));
            return r;
        }

        static bool IsGraph(string path) => path != null && (path.EndsWith(".shadergraph") || path.EndsWith(".shadersubgraph"));

        // ─────────────────────────── pipeline compatibility ───────────────────────────

        static readonly HashSet<string> LegacyLightModes = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
            { "ForwardBase", "ForwardAdd", "Deferred", "PrepassBase", "PrepassFinal", "Vertex", "VertexLMRGBM", "VertexLM" };
        static readonly HashSet<string> NeutralLightModes = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
            { "ShadowCaster", "Meta", "DepthOnly", "DepthNormals", "MotionVectors", "SceneSelectionPass", "Picking", "META" };

        static string PipelineTag(string rp) => rp == "URP" ? "UniversalPipeline" : rp == "HDRP" ? "HDRenderPipeline" : "";

        /// "ok", or why the active pipeline draws it pink / not at all.
        static string PipelineVerdict(Shader s)
        {
            if (ShaderUtil.ShaderHasError(s)) return "有编译错误（会显示为粉色）";
            if (ImportLogOf(AssetDatabase.GetAssetPath(s)).Any(e => e.error)) return "导入错误（Shader Graph 校验失败时用错误着色器代替，会显示为粉色）";
            if (!s.isSupported) return "当前平台 / 显卡不支持（会显示为粉色）";
            string rp = RenderPipelineName();
            var rpTag = new ShaderTagId("RenderPipeline");
            var lm = new ShaderTagId("LightMode");
            var usable = new List<int>();
            var tags = new List<string>();
            for (int i = 0; i < s.subshaderCount; i++)
            {
                string t = s.FindSubshaderTagValue(i, rpTag).name ?? "";
                tags.Add(t);
                bool ok = t.Length == 0 || t == PipelineTag(rp) || (rp == "Built-in" && t == "BuiltInPipeline");
                if (ok) usable.Add(i);
            }
            if (usable.Count == 0) return "没有适用于 " + rp + " 的 SubShader（RenderPipeline 标签：" + string.Join(", ", tags.Distinct()) + "，会显示为粉色）";
            if (rp != "Built-in")
            {
                bool anyDrawable = false;
                foreach (int i in usable)
                    for (int p = 0; p < s.GetPassCountInSubshader(i); p++)
                    {
                        string mode = s.FindPassTagValue(i, p, lm).name ?? "";
                        if (NeutralLightModes.Contains(mode)) continue;
                        if (!LegacyLightModes.Contains(mode)) anyDrawable = true;
                    }
                if (!anyDrawable) return "只有内置管线的光照 Pass（ForwardBase 等），" + rp + " 下显示为粉色";
            }
            return "ok";
        }

        // ─────────────────────────── list ───────────────────────────

        static object List(Dictionary<string, object> a)
        {
            string filter = Str(a, "filter");
            string scope = Str(a, "scope", "project");
            bool hidden = Bool(a, "include_hidden");
            int limit = Math.Min(Int(a, "limit", 200), 1000);
            var rows = new List<object>();
            var seen = new HashSet<Shader>();
            int total = 0;

            void Add(Shader s, string path)
            {
                if (s == null || !seen.Add(s)) return;
                if (!hidden && s.name.StartsWith("Hidden/")) return;
                if (filter.Length > 0 && s.name.IndexOf(filter, StringComparison.OrdinalIgnoreCase) < 0
                    && (path ?? "").IndexOf(filter, StringComparison.OrdinalIgnoreCase) < 0) return;
                total++;
                if (rows.Count >= limit) return;
                var msgs = ShaderUtil.GetShaderMessages(s);
                var row = new Dictionary<string, object> { ["name"] = s.name };
                if (!string.IsNullOrEmpty(path) && !path.StartsWith("Resources/")) row["path"] = path;
                else row["builtin"] = true;
                if (IsGraph(path)) row["shader_graph"] = true;
                var log = ImportLogOf(path);
                int e = msgs.Count(m => m.severity == ShaderCompilerMessageSeverity.Error) + log.Count(x => x.error);
                int w = msgs.Length + log.Count - e;
                if (e > 0) row["errors"] = e;
                if (w > 0) row["warnings"] = w;
                string v = PipelineVerdict(s);
                row["pipeline"] = v;
                rows.Add(row);
            }

            if (scope == "all")
                foreach (var info in ShaderUtil.GetAllShaderInfo())
                {
                    var s = Shader.Find(info.name);
                    if (s != null) Add(s, AssetDatabase.GetAssetPath(s));
                }
            else
            {
                var folders = scope == "packages" ? new[] { "Packages" } : scope == "project+packages" ? new[] { "Assets", "Packages" } : new[] { "Assets" };
                foreach (var guid in AssetDatabase.FindAssets("t:Shader", folders))
                {
                    string p = AssetDatabase.GUIDToAssetPath(guid);
                    Add(AssetDatabase.LoadAssetAtPath<Shader>(p), p);
                }
            }
            return Ok(new Dictionary<string, object>
            {
                ["render_pipeline"] = RenderPipelineName(), ["scope"] = scope, ["shaders"] = rows, ["total"] = total, ["truncated"] = total > rows.Count,
            });
        }

        // ─────────────────────────── describe ───────────────────────────

        static object DescribeOne(Dictionary<string, object> a)
        {
            if (!Has(a, "shader")) return Err("给 shader（名字或资产路径）");
            var s = Resolve(Str(a, "shader"), out string path);
            var props = new List<object>();
            for (int i = 0; i < s.GetPropertyCount(); i++)
            {
                var type = s.GetPropertyType(i);
                var p = new Dictionary<string, object> { ["name"] = s.GetPropertyName(i), ["description"] = s.GetPropertyDescription(i), ["type"] = type.ToString() };
                switch (type)
                {
                    case ShaderPropertyType.Float: p["default"] = R(s.GetPropertyDefaultFloatValue(i)); break;
                    case ShaderPropertyType.Range:
                        p["default"] = R(s.GetPropertyDefaultFloatValue(i));
                        var lim = s.GetPropertyRangeLimits(i);
                        p["range"] = new[] { R(lim.x), R(lim.y) };
                        break;
                    case ShaderPropertyType.Int: p["default"] = s.GetPropertyDefaultIntValue(i); break;
                    case ShaderPropertyType.Color:
                    case ShaderPropertyType.Vector: p["default"] = Value(s.GetPropertyDefaultVectorValue(i), 0); break;
                    case ShaderPropertyType.Texture:
                        p["default"] = s.GetPropertyTextureDefaultName(i);
                        p["dimension"] = s.GetPropertyTextureDimension(i).ToString();
                        break;
                }
                var flags = s.GetPropertyFlags(i);
                if (flags != ShaderPropertyFlags.None)
                    p["flags"] = Enum.GetValues(typeof(ShaderPropertyFlags)).Cast<ShaderPropertyFlags>()
                        .Where(f => f != ShaderPropertyFlags.None && (flags & f) == f).Select(f => f.ToString()).ToList();
                var attrs = s.GetPropertyAttributes(i);
                if (attrs.Length > 0) p["attributes"] = attrs.ToList();
                props.Add(p);
            }
            var keywords = s.keywordSpace.keywords.Select(k => (object)new Dictionary<string, object>
            {
                ["name"] = k.name, ["type"] = k.type.ToString(), ["global"] = k.isOverridable,
            }).ToList();
            var rpTag = new ShaderTagId("RenderPipeline");
            var lm = new ShaderTagId("LightMode");
            ShaderData data = null;
            try
            {
                data = ShaderUtil.GetShaderData(s);
            }
            catch
            {
            }
            var subs = new List<object>();
            for (int i = 0; i < s.subshaderCount; i++)
            {
                var sub = new Dictionary<string, object>();
                foreach (var tag in new[] { "RenderPipeline", "RenderType", "Queue" })
                {
                    string v = s.FindSubshaderTagValue(i, new ShaderTagId(tag)).name;
                    if (!string.IsNullOrEmpty(v)) sub[tag] = v;
                }
                var passes = new List<object>();
                for (int p = 0; p < s.GetPassCountInSubshader(i); p++)
                {
                    var pd = new Dictionary<string, object>();
                    try
                    {
                        string name = data?.GetSubshader(i)?.GetPass(p)?.Name;
                        if (!string.IsNullOrEmpty(name)) pd["name"] = name;
                    }
                    catch
                    {
                    }
                    string mode = s.FindPassTagValue(i, p, lm).name;
                    if (!string.IsNullOrEmpty(mode)) pd["LightMode"] = mode;
                    passes.Add(pd);
                }
                sub["passes"] = passes;
                subs.Add(sub);
            }
            var msgs = ShaderUtil.GetShaderMessages(s);
            var log = ImportLogOf(path);
            var d = new Dictionary<string, object>
            {
                ["name"] = s.name, ["path"] = path, ["shader_graph"] = IsGraph(path), ["render_queue"] = s.renderQueue, ["max_lod"] = s.maximumLOD,
                ["supported"] = s.isSupported, ["render_pipeline"] = RenderPipelineName(), ["pipeline"] = PipelineVerdict(s),
                ["properties"] = props, ["keywords"] = keywords, ["subshaders"] = subs,
                ["errors"] = msgs.Count(m => m.severity == ShaderCompilerMessageSeverity.Error) + log.Count(x => x.error),
                ["warnings"] = msgs.Count(m => m.severity != ShaderCompilerMessageSeverity.Error) + log.Count(x => !x.error),
            };
            if (log.Count > 0) d["import_log"] = log.Select(x => (object)((x.error ? "error: " : "warning: ") + x.message)).Take(20).ToList();
            if (s.subshaderCount > 0 && data != null && !IsGraph(path) && path != null && path.EndsWith(".shader"))
                d["note"] = "properties 里的 attributes 就是源码 Properties 块里的 [MainTexture] / [HDR] / [Toggle(…)] 等";
            return Ok(d);
        }

        // ─────────────────────────── errors ───────────────────────────

        static object Errors(Dictionary<string, object> a)
        {
            var shaders = new List<(Shader s, string path)>();
            var importLogs = new List<object>();
            if (Has(a, "shader"))
            {
                string spec = Str(a, "shader");
                if (Bool(a, "reimport") && (spec.StartsWith("Assets/") || spec.StartsWith("Packages/")))
                {
                    long seq = ConsoleLog.LastSeq;
                    AssetDatabase.ImportAsset(spec, ImportAssetOptions.ForceUpdate | ImportAssetOptions.ForceSynchronousImport);
                    importLogs.AddRange(ConsoleLog.Read(seq, "warning", null, 30).Select(l => l["message"]));
                }
                var s = Resolve(spec, out string p);
                shaders.Add((s, p));
            }
            else
                foreach (var guid in AssetDatabase.FindAssets("t:Shader", new[] { "Assets" }))
                {
                    string p = AssetDatabase.GUIDToAssetPath(guid);
                    var s = AssetDatabase.LoadAssetAtPath<Shader>(p);
                    if (s != null) shaders.Add((s, p));
                }
            bool warnings = Bool(a, "warnings", true);
            var rows = new List<object>();
            int errTotal = 0, warnTotal = 0;
            foreach (var (s, path) in shaders)
            {
                var msgs = ShaderUtil.GetShaderMessages(s);
                var log = ImportLogOf(path);
                if (msgs.Length == 0 && log.Count == 0 && !Has(a, "shader")) continue;
                // the same message comes once per graphics API: merge them
                var merged = msgs.Where(m => warnings || m.severity == ShaderCompilerMessageSeverity.Error)
                    .GroupBy(m => (m.severity, m.message, m.file, m.line))
                    .Select(g => (object)new Dictionary<string, object>
                    {
                        ["severity"] = g.Key.severity.ToString(), ["message"] = g.Key.message, ["file"] = g.Key.file, ["line"] = g.Key.line,
                        ["platforms"] = g.Select(m => m.platform.ToString()).Distinct().ToList(),
                        ["details"] = Clip(g.First().messageDetails),
                    }).Take(40).ToList();
                foreach (var x in log.Where(x => warnings || x.error))
                    merged.Add(new Dictionary<string, object> { ["severity"] = x.error ? "Error" : "Warning", ["message"] = x.message, ["source"] = "import" });
                int e = msgs.Count(m => m.severity == ShaderCompilerMessageSeverity.Error) + log.Count(x => x.error);
                int total = msgs.Length + log.Count;
                errTotal += e;
                warnTotal += total - e;
                var row = new Dictionary<string, object> { ["shader"] = s.name, ["path"] = path, ["errors"] = e, ["warnings"] = total - e, ["messages"] = merged };
                if (IsGraph(path) && e > 0) row["note"] = "Shader Graph 的错误：缺 Sub Graph / Custom Function 的 .hlsl 文件或函数名不对、节点连线类型不匹配；有错误时整张图用错误着色器（粉色）代替";
                rows.Add(row);
            }
            var res = new Dictionary<string, object> { ["shaders"] = rows, ["checked"] = shaders.Count, ["errors"] = errTotal, ["warnings"] = warnTotal };
            if (importLogs.Count > 0) res["import_log"] = importLogs;
            if (!Has(a, "shader")) res["note"] = "只列有消息的工程着色器（Assets 下）；变体在用到时才编译，运行时才出现的错误看 unity_read_console";
            return Ok(res);
        }

        /// Message details repeat the platform defines and keyword lists: keep the "Compiling Subshader … Pass …" line.
        static string Clip(string s)
        {
            if (string.IsNullOrEmpty(s)) return null;
            string first = s.Split('\n')[0].Trim();
            return first.Length > 300 ? first.Substring(0, 300) + "…" : first;
        }
    }
}
