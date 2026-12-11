// unity_lighting: environment (skybox, ambient, fog, reflections), LightingSettings assets, async lightmap bakes
// (start / status / cancel / clear), GI static flags, reflection probes and light probe groups.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.SceneManagement;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    static class LightingTool
    {
        static DateTime requested = DateTime.MinValue, finished = DateTime.MinValue;
        static int completedSinceRequest;
        static bool cancelled;

        static LightingTool()
        {
            Tools.Register("lighting", Run);
            Lightmapping.bakeCompleted += () =>
            {
                completedSinceRequest++;
                finished = DateTime.Now;
            };
        }

        static object Run(Dictionary<string, object> a)
        {
            try
            {
                string action = Tools.Str(a, "action", "describe");
                Undo.IncrementCurrentGroup();       // one tool call = one undo step
                Undo.SetCurrentGroupName("Houdini Agent lighting " + action);
                switch (action)
                {
                    case "describe": return Describe(a);
                    case "set_environment": return SetEnvironment(a);
                    case "settings": return Settings(a);
                    case "bake": return Bake(a);
                    case "bake_status": return Status();
                    case "cancel": return Cancel();
                    case "clear": return Clear(a);
                    case "set_static": return SetStatic(a);
                    case "add_reflection_probe": return AddReflectionProbe(a);
                    case "add_light_probes": return AddLightProbes(a);
                    case "bake_reflection_probes": return BakeReflectionProbes(a);
                }
                return Tools.Err("未知 action：" + action + "（describe / set_environment / settings / bake / bake_status / cancel / clear / set_static / " +
                                 "add_reflection_probe / add_light_probes / bake_reflection_probes）");
            }
            catch (Exception e)
            {
                return Tools.Err((e.InnerException ?? e).Message);
            }
        }

        // ─────────────────────────── helpers ───────────────────────────

        static IEnumerable<T> All<T>() where T : Component => Tools.AllObjects().SelectMany(g => g.GetComponents<T>());

        static bool IsGIStatic(GameObject g) => (GameObjectUtility.GetStaticEditorFlags(g) & StaticEditorFlags.ContributeGI) != 0;

        static void DirtyScenes()
        {
            for (int i = 0; i < SceneManager.sceneCount; i++)
                if (SceneManager.GetSceneAt(i).isLoaded) EditorSceneManager.MarkSceneDirty(SceneManager.GetSceneAt(i));
        }

        static Object RenderSettingsObject()
        {
            var m = typeof(RenderSettings).GetMethod("GetRenderSettings", BindingFlags.NonPublic | BindingFlags.Static);
            return m != null ? m.Invoke(null, null) as Object : null;
        }

        static Bounds? BoundsOf(Dictionary<string, object> a, List<string> missing)
        {
            var objs = Tools.FindMany(Tools.StrList(a, "bounds_of"), missing);
            Bounds? b = null;
            foreach (var r in objs.SelectMany(o => o.GetComponentsInChildren<Renderer>()))
            {
                if (r is ParticleSystemRenderer) continue;
                if (b == null) b = r.bounds;
                else
                {
                    var bb = b.Value;
                    bb.Encapsulate(r.bounds);
                    b = bb;
                }
            }
            foreach (var t in objs.SelectMany(o => o.GetComponentsInChildren<Terrain>()))
            {
                if (t.terrainData == null) continue;
                var tb = new Bounds(t.transform.position + t.terrainData.bounds.center, t.terrainData.bounds.size);
                if (b == null) b = tb;
                else
                {
                    var bb = b.Value;
                    bb.Encapsulate(tb);
                    b = bb;
                }
            }
            if (Tools.Has(a, "center") && Tools.Has(a, "size") && Tools.TryVec3(a["center"], out var c) && Tools.TryVec3(a["size"], out var s))
                b = new Bounds(c, s);
            return b;
        }

        static readonly string[] SettingNames =
        {
            "bakedGI", "realtimeGI", "realtimeEnvironmentLighting", "autoGenerate", "mixedBakeMode", "lightmapper", "lightmapResolution",
            "indirectResolution", "lightmapPadding", "lightmapMaxSize", "lightmapCompression", "directionalityMode", "ao", "aoMaxDistance",
            "maxBounces", "directSampleCount", "indirectSampleCount", "environmentSampleCount", "lightProbeSampleCountMultiplier",
            "filteringMode", "denoiserTypeDirect", "denoiserTypeIndirect", "prioritizeView", "albedoBoost", "indirectScale",
        };

        /// Enum value name that is not an obsolete alias (LightmapsMode 1 = CombinedDirectional, not "Dual").
        static string EnumName(Enum e)
        {
            foreach (var f in e.GetType().GetFields(BindingFlags.Public | BindingFlags.Static))
                if (Equals(f.GetValue(null), e) && f.GetCustomAttribute<ObsoleteAttribute>() == null) return f.Name;
            return e.ToString();
        }

        static Dictionary<string, object> SettingsValues(LightingSettings ls)
        {
            var d = new Dictionary<string, object>();
            foreach (string n in SettingNames)
            {
                var p = typeof(LightingSettings).GetProperty(n);
                if (p == null || p.GetCustomAttribute<ObsoleteAttribute>() != null) continue;
                try
                {
                    object v = p.GetValue(ls);
                    d[n] = v is Enum e ? EnumName(e) : Tools.Value(v, 0);
                }
                catch
                {
                }
            }
            return d;
        }

        // ─────────────────────────── describe ───────────────────────────

        static object Describe(Dictionary<string, object> a)
        {
            string rp = Tools.RenderPipelineName();
            var sky = RenderSettings.skybox;
            var env = new Dictionary<string, object>
            {
                ["skybox"] = sky != null ? new Dictionary<string, object> { ["material"] = Tools.Ref(sky), ["shader"] = sky.shader.name } : null,
                ["ambient_mode"] = RenderSettings.ambientMode.ToString(), ["ambient_intensity"] = Tools.R(RenderSettings.ambientIntensity),
                ["sun"] = RenderSettings.sun != null ? Tools.PathOf(RenderSettings.sun.gameObject) : null,
                ["fog"] = RenderSettings.fog, ["reflection_mode"] = RenderSettings.defaultReflectionMode.ToString(),
                ["reflection_intensity"] = Tools.R(RenderSettings.reflectionIntensity), ["reflection_bounces"] = RenderSettings.reflectionBounces,
                ["reflection_resolution"] = RenderSettings.defaultReflectionResolution,
            };
            if (RenderSettings.ambientMode == AmbientMode.Trilight)
            {
                env["ambient_sky"] = Tools.Value(RenderSettings.ambientSkyColor, 0);
                env["ambient_equator"] = Tools.Value(RenderSettings.ambientEquatorColor, 0);
                env["ambient_ground"] = Tools.Value(RenderSettings.ambientGroundColor, 0);
            }
            else if (RenderSettings.ambientMode == AmbientMode.Flat) env["ambient_color"] = Tools.Value(RenderSettings.ambientLight, 0);
            if (RenderSettings.fog)
            {
                env["fog_mode"] = RenderSettings.fogMode.ToString();
                env["fog_color"] = Tools.Value(RenderSettings.fogColor, 0);
                if (RenderSettings.fogMode == FogMode.Linear) env["fog_start_end"] = new[] { Tools.R(RenderSettings.fogStartDistance), Tools.R(RenderSettings.fogEndDistance) };
                else env["fog_density"] = Tools.R(RenderSettings.fogDensity);
            }
            if (RenderSettings.defaultReflectionMode == DefaultReflectionMode.Custom) env["custom_reflection"] = Tools.Ref(RenderSettings.customReflectionTexture);

            var lights = All<Light>().ToList();
            var lightRows = lights.Take(Tools.Int(a, "limit", 50)).Select(l => (object)new Dictionary<string, object>
            {
                ["path"] = Tools.PathOf(l.gameObject), ["type"] = l.type.ToString(), ["mode"] = l.lightmapBakeType.ToString(),
                ["intensity"] = Tools.R(l.intensity), ["color"] = Tools.Value(l.color, 0), ["shadows"] = l.shadows.ToString(),
                ["range"] = l.type == LightType.Directional ? null : (object)Tools.R(l.range), ["enabled"] = l.enabled && l.gameObject.activeInHierarchy,
            }).ToList();

            var settings = new Dictionary<string, object>();
            if (Lightmapping.TryGetLightingSettings(out var ls) && ls != null)
            {
                settings["asset"] = AssetDatabase.GetAssetPath(ls);
                foreach (var kv in SettingsValues(ls)) settings[kv.Key] = kv.Value;
            }
            else settings["asset"] = "(none: scene uses default settings; action=settings creates one)";

            var renderers = All<MeshRenderer>().ToList();
            var giStatic = renderers.Where(r => IsGIStatic(r.gameObject)).ToList();
            int noUv2 = 0;
            foreach (var r in giStatic)
            {
                var mf = r.GetComponent<MeshFilter>();
                if (mf != null && mf.sharedMesh != null && mf.sharedMesh.uv2.Length == 0 && r.receiveGI == ReceiveGI.Lightmaps) noUv2++;
            }
            var terrains = All<Terrain>().ToList();
            var rprobes = All<ReflectionProbe>().Select(p => (object)new Dictionary<string, object>
            {
                ["path"] = Tools.PathOf(p.gameObject), ["mode"] = p.mode.ToString(), ["size"] = Tools.Value(p.size, 0), ["resolution"] = p.resolution,
                ["box_projection"] = p.boxProjection, ["baked"] = p.bakedTexture != null,
            }).Take(50).ToList();
            var groups = All<LightProbeGroup>().ToList();
            var lpData = LightmapSettings.lightProbes;
            var d = new Dictionary<string, object>
            {
                ["render_pipeline"] = rp, ["environment"] = env, ["lights"] = lightRows, ["light_count"] = lights.Count,
                ["lights_by_mode"] = lights.GroupBy(l => l.lightmapBakeType.ToString()).ToDictionary(g => g.Key, g => (object)g.Count()),
                ["lighting_settings"] = settings,
                ["bake"] = new Dictionary<string, object>
                {
                    ["running"] = Lightmapping.isRunning, ["lightmaps"] = LightmapSettings.lightmaps.Length, ["lightmaps_mode"] = EnumName(LightmapSettings.lightmapsMode),
                    ["lighting_data_asset"] = Lightmapping.lightingDataAsset != null ? AssetDatabase.GetAssetPath(Lightmapping.lightingDataAsset) : null,
                    ["baked_light_probes"] = lpData != null ? lpData.count : 0,
                },
                ["gi_static"] = new Dictionary<string, object>
                {
                    ["mesh_renderers"] = renderers.Count, ["contribute_gi"] = giStatic.Count,
                    ["receive_lightmaps"] = giStatic.Count(r => r.receiveGI == ReceiveGI.Lightmaps), ["receive_light_probes"] = giStatic.Count(r => r.receiveGI == ReceiveGI.LightProbes),
                    ["lightmapped_without_uv2"] = noUv2, ["terrains_contribute_gi"] = terrains.Count(t => IsGIStatic(t.gameObject)),
                },
                ["reflection_probes"] = rprobes,
                ["light_probe_groups"] = groups.Select(g => (object)(Tools.PathOf(g.gameObject) + " (" + g.probePositions.Length + " probes)")).ToList(),
            };
            var notes = new List<string>();
            if (rp == "HDRP") notes.Add("HDRP：天空、雾、曝光来自 Volume（Visual Environment / HDRI Sky / Fog / Exposure），RenderSettings 的天空和雾基本不起作用；灯光强度是物理单位");
            if (noUv2 > 0) notes.Add(noUv2 + " 个参与烘焙的网格没有第二套 UV（lightmap UV）：模型导入设置开 Generate Lightmap UVs（set_static 的 generate_lightmap_uvs=true）");
            if (giStatic.Count == 0 && terrains.Count(t => IsGIStatic(t.gameObject)) == 0) notes.Add("没有 ContributeGI 静态物体：烘焙只会得到环境光照 / 光照探针");
            if (notes.Count > 0) d["notes"] = notes;
            return Tools.Ok(d);
        }

        // ─────────────────────────── environment ───────────────────────────

        static void SetMaterialProps(Material m, Dictionary<string, object> props, Dictionary<string, object> errors)
        {
            Undo.RecordObject(m, "Houdini Agent skybox");
            foreach (var kv in props)
            {
                if (!m.HasProperty(kv.Key))
                {
                    errors["skybox." + kv.Key] = "着色器 " + m.shader.name + " 没有这个属性";
                    continue;
                }
                int idx = m.shader.FindPropertyIndex(kv.Key);
                var type = m.shader.GetPropertyType(idx);
                try
                {
                    switch (type)
                    {
                        case ShaderPropertyType.Color: m.SetColor(kv.Key, (Color)Tools.ConvertValue(kv.Value, typeof(Color))); break;
                        case ShaderPropertyType.Vector: m.SetVector(kv.Key, (Vector4)Tools.ConvertValue(kv.Value, typeof(Vector4))); break;
                        case ShaderPropertyType.Texture: m.SetTexture(kv.Key, (Texture)Tools.ResolveObject(kv.Value as string, typeof(Texture))); break;
                        default: m.SetFloat(kv.Key, Tools.F(kv.Value)); break;
                    }
                }
                catch (Exception e)
                {
                    errors["skybox." + kv.Key] = e.Message;
                }
            }
            EditorUtility.SetDirty(m);
        }

        static object SetEnvironment(Dictionary<string, object> a)
        {
            var errors = new Dictionary<string, object>();
            var rs = RenderSettingsObject();
            if (rs != null) Undo.RecordObject(rs, "Houdini Agent environment");
            if (Tools.Has(a, "skybox"))
            {
                string s = Tools.Str(a, "skybox");
                if (s == "none") RenderSettings.skybox = null;
                else if (s == "default") RenderSettings.skybox = AssetDatabase.GetBuiltinExtraResource<Material>("Default-Skybox.mat");
                else if (s == "procedural" || s == "panoramic" || s == "cubemap" || s == "6sided")
                {
                    string shader = s == "procedural" ? "Skybox/Procedural" : s == "panoramic" ? "Skybox/Panoramic" : s == "cubemap" ? "Skybox/Cubemap" : "Skybox/6 Sided";
                    var sh = Shader.Find(shader);
                    if (sh == null) return Tools.Err("找不到着色器 " + shader + "（HDRP 不用天空盒材质，改 Volume 的 Sky 设置）");
                    string path = Tools.Str(a, "skybox_path", "Assets/Lighting/Skybox_" + s + ".mat");
                    var mat = AssetDatabase.LoadAssetAtPath<Material>(path);
                    if (mat == null)
                    {
                        EnsureFolder(Path.GetDirectoryName(path).Replace('\\', '/'));
                        mat = new Material(sh);
                        AssetDatabase.CreateAsset(mat, path);
                    }
                    RenderSettings.skybox = mat;
                }
                else RenderSettings.skybox = (Material)Tools.ResolveObject(s, typeof(Material));
            }
            if (Tools.Dict(a, "skybox_properties") is Dictionary<string, object> sp)
            {
                if (RenderSettings.skybox == null) errors["skybox_properties"] = "没有天空盒材质";
                else if (AssetDatabase.GetAssetPath(RenderSettings.skybox).StartsWith("Resources/"))
                    errors["skybox_properties"] = "内置 Default-Skybox 不能改：先 skybox='procedural' 建一个可编辑的";
                else SetMaterialProps(RenderSettings.skybox, sp, errors);
            }
            void Try(string k, Action f)
            {
                if (!Tools.Has(a, k)) return;
                try
                {
                    f();
                }
                catch (Exception e)
                {
                    errors[k] = e.Message;
                }
            }
            Color C(string k) => (Color)Tools.ConvertValue(a[k], typeof(Color));
            Try("ambient_mode", () => RenderSettings.ambientMode = (AmbientMode)Enum.Parse(typeof(AmbientMode), Tools.Str(a, "ambient_mode"), true));
            Try("ambient_color", () => RenderSettings.ambientLight = C("ambient_color"));
            Try("ambient_sky", () => RenderSettings.ambientSkyColor = C("ambient_sky"));
            Try("ambient_equator", () => RenderSettings.ambientEquatorColor = C("ambient_equator"));
            Try("ambient_ground", () => RenderSettings.ambientGroundColor = C("ambient_ground"));
            Try("ambient_intensity", () => RenderSettings.ambientIntensity = (float)Tools.Num(a, "ambient_intensity"));
            Try("fog", () => RenderSettings.fog = Tools.Bool(a, "fog"));
            Try("fog_mode", () => RenderSettings.fogMode = (FogMode)Enum.Parse(typeof(FogMode), Tools.Str(a, "fog_mode"), true));
            Try("fog_color", () => RenderSettings.fogColor = C("fog_color"));
            Try("fog_density", () => RenderSettings.fogDensity = (float)Tools.Num(a, "fog_density"));
            Try("fog_start", () => RenderSettings.fogStartDistance = (float)Tools.Num(a, "fog_start"));
            Try("fog_end", () => RenderSettings.fogEndDistance = (float)Tools.Num(a, "fog_end"));
            Try("sun", () =>
            {
                string s = Tools.Str(a, "sun");
                if (s.Length == 0)
                {
                    RenderSettings.sun = null;
                    return;
                }
                var go = Tools.Find(s);
                var l = go != null ? go.GetComponent<Light>() : null;
                if (l == null) throw new Exception("找不到灯光 " + s);
                RenderSettings.sun = l;
            });
            Try("reflection_mode", () => RenderSettings.defaultReflectionMode = (DefaultReflectionMode)Enum.Parse(typeof(DefaultReflectionMode), Tools.Str(a, "reflection_mode"), true));
            Try("reflection_intensity", () => RenderSettings.reflectionIntensity = (float)Tools.Num(a, "reflection_intensity"));
            Try("reflection_bounces", () => RenderSettings.reflectionBounces = Tools.Int(a, "reflection_bounces"));
            Try("reflection_resolution", () => RenderSettings.defaultReflectionResolution = Tools.Int(a, "reflection_resolution"));
            Try("custom_reflection", () => RenderSettings.customReflectionTexture = (Texture)Tools.ResolveObject(Tools.Str(a, "custom_reflection"), typeof(Texture)));
            if (rs != null) EditorUtility.SetDirty(rs);
            DynamicGI.UpdateEnvironment();
            DirtyScenes();
            var r = Describe(new Dictionary<string, object>()) as Dictionary<string, object>;
            var d = new Dictionary<string, object> { ["environment"] = r?["environment"] };
            if (errors.Count > 0) d["errors"] = errors;
            if (Tools.RenderPipelineName() == "HDRP") d["note"] = "HDRP 的天空 / 雾 / 环境光在 Volume 里设置（unity_post_processing 的 HDRI Sky、Fog 等覆盖）";
            return Tools.Ok(d);
        }

        public static void EnsureFolder(string folder)
        {
            folder = folder.TrimEnd('/');
            if (AssetDatabase.IsValidFolder(folder)) return;
            string parent = Path.GetDirectoryName(folder)?.Replace('\\', '/');
            if (string.IsNullOrEmpty(parent)) throw new Exception("文件夹要在 Assets 下：" + folder);
            EnsureFolder(parent);
            AssetDatabase.CreateFolder(parent, Path.GetFileName(folder));
        }

        // ─────────────────────────── lighting settings ───────────────────────────

        static readonly Dictionary<string, Dictionary<string, object>> Presets = new Dictionary<string, Dictionary<string, object>>
        {
            ["preview"] = new Dictionary<string, object>
            {
                ["lightmapper"] = "ProgressiveGPU", ["lightmapResolution"] = 10.0, ["directSampleCount"] = 16L, ["indirectSampleCount"] = 128L,
                ["environmentSampleCount"] = 64L, ["maxBounces"] = 2L, ["lightmapMaxSize"] = 1024L, ["filteringMode"] = "Auto",
            },
            ["production"] = new Dictionary<string, object>
            {
                ["lightmapper"] = "ProgressiveGPU", ["lightmapResolution"] = 40.0, ["directSampleCount"] = 64L, ["indirectSampleCount"] = 1024L,
                ["environmentSampleCount"] = 512L, ["maxBounces"] = 4L, ["lightmapMaxSize"] = 2048L, ["filteringMode"] = "Auto", ["ao"] = true,
            },
        };

        static object Settings(Dictionary<string, object> a)
        {
            LightingSettings ls = null;
            string created = null;
            if (Tools.Has(a, "asset"))
            {
                ls = AssetDatabase.LoadAssetAtPath<LightingSettings>(Tools.Str(a, "asset"));
                if (ls == null) return Tools.Err("不是 LightingSettings 资产（.lighting）：" + Tools.Str(a, "asset"));
            }
            else if (!Tools.Has(a, "create") || a["create"] is bool cb && !cb)
                Lightmapping.TryGetLightingSettings(out ls);
            if (ls == null)
            {
                var scene = SceneManager.GetActiveScene();
                string path = a.TryGetValue("create", out var cv) && cv is string cs && cs.Length > 0 ? cs
                    : string.IsNullOrEmpty(scene.path) ? "Assets/Lighting/LightingSettings.lighting"
                    : Path.ChangeExtension(scene.path, null) + "_Lighting.lighting";
                path = path.Replace('\\', '/');
                if (!path.EndsWith(".lighting")) path += ".lighting";
                ls = AssetDatabase.LoadAssetAtPath<LightingSettings>(path);
                if (ls == null)
                {
                    EnsureFolder(Path.GetDirectoryName(path).Replace('\\', '/'));
                    ls = new LightingSettings { name = Path.GetFileNameWithoutExtension(path) };
                    AssetDatabase.CreateAsset(ls, path);
                    created = path;
                }
            }
            Lightmapping.TryGetLightingSettings(out var current);
            if (current != ls)
            {
                Lightmapping.lightingSettings = ls;     // the scene's LightmapSettings object holds the reference
                DirtyScenes();
            }
            var values = new Dictionary<string, object>();
            string preset = Tools.Str(a, "preset");
            if (preset.Length > 0)
            {
                if (!Presets.TryGetValue(preset, out var pv)) return Tools.Err("preset 可选 preview / production");
                foreach (var kv in pv) values[kv.Key] = kv.Value;
            }
            if (Tools.Dict(a, "values") is Dictionary<string, object> vals)
                foreach (var kv in vals) values[kv.Key] = kv.Value;
            Undo.RecordObject(ls, "Houdini Agent lighting settings");
            var errors = new Dictionary<string, object>();
            foreach (var kv in values)
            {
                var p = typeof(LightingSettings).GetProperty(kv.Key);
                if (p == null || !p.CanWrite)
                {
                    errors[kv.Key] = "LightingSettings 没有可写属性 " + kv.Key + "（可用：" + string.Join(", ", SettingNames) + "）";
                    continue;
                }
                try
                {
                    p.SetValue(ls, Tools.ConvertValue(kv.Value, p.PropertyType));
                }
                catch (Exception e)
                {
                    errors[kv.Key] = (e.InnerException ?? e).Message;
                }
            }
            EditorUtility.SetDirty(ls);
            AssetDatabase.SaveAssetIfDirty(ls);
            var d = new Dictionary<string, object> { ["asset"] = AssetDatabase.GetAssetPath(ls), ["values"] = SettingsValues(ls) };
            if (created != null) d["created"] = created;
            if (errors.Count > 0) d["errors"] = errors;
            if (string.IsNullOrEmpty(SceneManager.GetActiveScene().path)) d["note"] = "场景还没保存：保存场景（unity_save path=…）后设置才随场景保存，烘焙也需要已保存的场景";
            return Tools.Ok(d);
        }

        // ─────────────────────────── bake ───────────────────────────

        static object Bake(Dictionary<string, object> a)
        {
            if (Lightmapping.isRunning) return Tools.Err("已经在烘焙（action=bake_status 看进度，cancel 取消）");
            if (EditorApplication.isPlayingOrWillChangePlaymode) return Tools.Err("Play 模式下不能烘焙");
            for (int i = 0; i < SceneManager.sceneCount; i++)
            {
                var s = SceneManager.GetSceneAt(i);
                if (s.isLoaded && string.IsNullOrEmpty(s.path)) return Tools.Err("场景还没保存过：先 unity_save(path='Assets/Scenes/X.unity')，烘焙结果存在场景旁边的同名文件夹");
            }
            var warnings = new List<string>();
            if (!Lightmapping.TryGetLightingSettings(out var ls) || ls == null) warnings.Add("场景没有 LightingSettings 资产，用默认设置烘焙（action=settings 可建一个）");
            else if (!ls.bakedGI && !ls.realtimeGI) warnings.Add("LightingSettings 里 Baked GI 和 Realtime GI 都关着：只会烘焙环境 / 反射探针");
            int statics = All<MeshRenderer>().Count(r => IsGIStatic(r.gameObject)) + All<Terrain>().Count(t => IsGIStatic(t.gameObject));
            int bakedLights = All<Light>().Count(l => l.lightmapBakeType != LightmapBakeType.Realtime && l.enabled);
            if (statics == 0) warnings.Add("没有 ContributeGI 静态物体，不会生成光照贴图");
            if (bakedLights == 0) warnings.Add("没有 Baked / Mixed 灯光：光照贴图里只有环境光和自发光");
            if (Tools.Bool(a, "clear_first")) Lightmapping.Clear();
            completedSinceRequest = 0;
            cancelled = false;
            requested = DateTime.Now;
            if (!Lightmapping.BakeAsync()) return Tools.Err("Unity 没有开始烘焙（看 unity_read_console(level='error')）");
            var d = new Dictionary<string, object>
            {
                ["started"] = true, ["static_objects"] = statics, ["baked_or_mixed_lights"] = bakedLights,
                ["lightmapper"] = ls != null ? ls.lightmapper.ToString() : "default",
                ["note"] = "异步烘焙已开始：action=bake_status 看进度，cancel 取消",
            };
            if (warnings.Count > 0) d["warnings"] = warnings;
            return Tools.Ok(d);
        }

        static object Status()
        {
            bool running = Lightmapping.isRunning;
            var d = new Dictionary<string, object>
            {
                ["running"] = running, ["progress"] = running ? Math.Round(Lightmapping.buildProgress, 3) : (object)null,
                ["completed"] = completedSinceRequest > 0, ["cancelled"] = cancelled,
                ["seconds_since_request"] = requested == DateTime.MinValue ? (object)null : Math.Round((DateTime.Now - requested).TotalSeconds, 1),
                ["lightmaps"] = LightmapSettings.lightmaps.Length,
                ["lighting_data_asset"] = Lightmapping.lightingDataAsset != null ? AssetDatabase.GetAssetPath(Lightmapping.lightingDataAsset) : null,
                ["baked_light_probes"] = LightmapSettings.lightProbes != null ? LightmapSettings.lightProbes.count : 0,
            };
            if (completedSinceRequest > 0 && requested != DateTime.MinValue) d["bake_seconds"] = Math.Round((finished - requested).TotalSeconds, 1);
            var lm = LightmapSettings.lightmaps;
            if (lm.Length > 0 && lm[0].lightmapColor != null) d["lightmap_size"] = new[] { lm[0].lightmapColor.width, lm[0].lightmapColor.height };
            return Tools.Ok(d);
        }

        static object Cancel()
        {
            bool was = Lightmapping.isRunning;
            if (was)
            {
                Lightmapping.Cancel();
                cancelled = true;
            }
            return Tools.Ok(new Dictionary<string, object> { ["cancelled"] = was, ["note"] = was ? "已取消烘焙（已有的光照贴图保持上次结果）" : "没有在烘焙" });
        }

        static object Clear(Dictionary<string, object> a)
        {
            if (Lightmapping.isRunning) Lightmapping.Cancel();
            Lightmapping.Clear();
            if (Tools.Bool(a, "clear_disk_cache")) Lightmapping.ClearDiskCache();
            DirtyScenes();
            return Tools.Ok(new Dictionary<string, object>
            {
                ["cleared"] = true, ["lightmaps"] = LightmapSettings.lightmaps.Length,
                ["note"] = "已清除这些场景的烘焙数据（光照贴图、探针、LightingData 引用）；磁盘上的 LightingData / 贴图文件不删除",
            });
        }

        // ─────────────────────────── static flags ───────────────────────────

        static object SetStatic(Dictionary<string, object> a)
        {
            var missing = new List<string>();
            var objs = Tools.FindMany(Tools.StrList(a, "objects"), missing);
            if (objs.Count == 0) return Tools.Err("一个对象都没找到：" + string.Join(", ", missing));
            bool children = Tools.Bool(a, "children", true);
            bool value = Tools.Bool(a, "value", true);
            var names = Tools.Has(a, "flags") ? Tools.StrList(a, "flags") : new List<string> { "ContributeGI", "ReflectionProbeStatic" };
            StaticEditorFlags flags = 0;
            foreach (string n in names)
            {
                if (n == "Everything" || n == "all")
                {
                    flags = (StaticEditorFlags)~0;
                    continue;
                }
                if (!Enum.TryParse(n, true, out StaticEditorFlags f))
                    return Tools.Err("未知静态标记 " + n + "（可选：" + string.Join(", ", Enum.GetNames(typeof(StaticEditorFlags))) + "）");
                flags |= f;
            }
            var targets = children ? objs.SelectMany(o => o.GetComponentsInChildren<Transform>(true)).Select(t => t.gameObject).Distinct().ToList() : objs;
            Undo.RecordObjects(targets.ToArray(), "Houdini Agent static flags");
            ReceiveGI? receive = Tools.Has(a, "receive_gi") ? (ReceiveGI?)Enum.Parse(typeof(ReceiveGI), Tools.Str(a, "receive_gi"), true) : null;
            float? scale = Tools.Has(a, "scale_in_lightmap") ? (float?)Tools.Num(a, "scale_in_lightmap") : null;
            int renderers = 0;
            var models = new HashSet<string>();
            foreach (var g in targets)
            {
                var cur = GameObjectUtility.GetStaticEditorFlags(g);
                GameObjectUtility.SetStaticEditorFlags(g, value ? cur | flags : cur & ~flags);
                var mr = g.GetComponent<MeshRenderer>();
                if (mr != null)
                {
                    renderers++;
                    if (receive.HasValue || scale.HasValue)
                    {
                        Undo.RecordObject(mr, "Houdini Agent static flags");
                        if (receive.HasValue) mr.receiveGI = receive.Value;
                        if (scale.HasValue) mr.scaleInLightmap = scale.Value;
                    }
                    var mf = g.GetComponent<MeshFilter>();
                    if (mf != null && mf.sharedMesh != null)
                    {
                        string p = AssetDatabase.GetAssetPath(mf.sharedMesh);
                        if (AssetImporter.GetAtPath(p) is ModelImporter) models.Add(p);
                    }
                }
            }
            var reimported = new List<string>();
            if (Tools.Bool(a, "generate_lightmap_uvs"))
                foreach (string p in models)
                {
                    var mi = (ModelImporter)AssetImporter.GetAtPath(p);
                    if (mi.generateSecondaryUV) continue;
                    mi.generateSecondaryUV = true;
                    mi.SaveAndReimport();
                    reimported.Add(p);
                }
            DirtyScenes();
            var d = new Dictionary<string, object>
            {
                ["objects"] = targets.Count, ["mesh_renderers"] = renderers, ["flags"] = flags.ToString(), ["value"] = value,
                ["models"] = models.ToList(),
            };
            if (reimported.Count > 0) d["generated_lightmap_uvs"] = reimported;
            if (missing.Count > 0) d["missing"] = missing;
            return Tools.Ok(d);
        }

        // ─────────────────────────── probes ───────────────────────────

        static GameObject NewObject(Dictionary<string, object> a, string defName)
        {
            var go = new GameObject(Tools.Str(a, "name", defName));
            Undo.RegisterCreatedObjectUndo(go, "Houdini Agent " + defName);
            if (Tools.Has(a, "parent"))
            {
                var parent = Tools.Find(Tools.Str(a, "parent"));
                if (parent == null) throw new Exception("找不到父对象 " + Tools.Str(a, "parent"));
                Undo.SetTransformParent(go.transform, parent.transform, "Houdini Agent parent");
            }
            return go;
        }

        static object AddReflectionProbe(Dictionary<string, object> a)
        {
            var missing = new List<string>();
            var b = BoundsOf(a, missing);
            var go = NewObject(a, "Reflection Probe");
            float pad = (float)Tools.Num(a, "padding", 0.5);
            Vector3 size = b.HasValue ? b.Value.size + Vector3.one * pad * 2 : new Vector3(10, 10, 10);
            if (Tools.Has(a, "size") && !Tools.Has(a, "center") && Tools.TryVec3(a["size"], out var s)) size = s;
            go.transform.position = b.HasValue ? b.Value.center : Vector3.zero;
            if (Tools.Has(a, "position") && Tools.TryVec3(a["position"], out var p)) go.transform.position = p;
            var rp = Undo.AddComponent<ReflectionProbe>(go);
            rp.size = size;
            rp.center = Vector3.zero;
            rp.mode = (ReflectionProbeMode)Enum.Parse(typeof(ReflectionProbeMode), Tools.Str(a, "mode", "Baked"), true);
            rp.resolution = Tools.Int(a, "resolution", 128);
            rp.boxProjection = Tools.Bool(a, "box_projection", true);
            rp.importance = Tools.Int(a, "importance", 1);
            rp.intensity = (float)Tools.Num(a, "intensity", 1);
            rp.blendDistance = (float)Tools.Num(a, "blend_distance", 1);
            if (Tools.Has(a, "hdr")) rp.hdr = Tools.Bool(a, "hdr");
            if (Tools.Has(a, "shadow_distance")) rp.shadowDistance = (float)Tools.Num(a, "shadow_distance");
            if (rp.mode == ReflectionProbeMode.Realtime)
            {
                rp.refreshMode = (ReflectionProbeRefreshMode)Enum.Parse(typeof(ReflectionProbeRefreshMode), Tools.Str(a, "refresh_mode", "OnAwake"), true);
                rp.timeSlicingMode = (ReflectionProbeTimeSlicingMode)Enum.Parse(typeof(ReflectionProbeTimeSlicingMode), Tools.Str(a, "time_slicing", "AllFacesAtOnce"), true);
            }
            EditorSceneManager.MarkSceneDirty(go.scene);
            var d = new Dictionary<string, object>
            {
                ["path"] = Tools.PathOf(go), ["position"] = Tools.Value(go.transform.position, 0), ["size"] = Tools.Value(rp.size, 0),
                ["mode"] = rp.mode.ToString(), ["resolution"] = rp.resolution,
                ["note"] = rp.mode == ReflectionProbeMode.Baked ? "烘焙型：action=bake_reflection_probes 或整场景 bake 后才有内容（周围物体要勾 ReflectionProbeStatic）" : "实时型：运行时按 refresh_mode 更新",
            };
            if (missing.Count > 0) d["missing"] = missing;
            return Tools.Ok(d);
        }

        static object AddLightProbes(Dictionary<string, object> a)
        {
            var missing = new List<string>();
            var bn = BoundsOf(a, missing);
            if (!bn.HasValue) return Tools.Err("要给 bounds_of（对象，取它们的包围盒）或 center + size");
            var b = bn.Value;
            float inset = (float)Tools.Num(a, "inset", 0.25);
            var min = b.min + new Vector3(inset, 0, inset);
            var max = b.max - new Vector3(inset, 0, inset);
            min.y = b.min.y + (float)Tools.Num(a, "height_offset", 0.5);
            if (Tools.Has(a, "height")) max.y = min.y + (float)Tools.Num(a, "height");
            int maxProbes = Tools.Int(a, "max_probes", 2000);
            int[] n = new int[3];
            if (Tools.Has(a, "counts") && a["counts"] is IList cl && cl.Count >= 3)
                for (int i = 0; i < 3; i++) n[i] = Math.Max(1, Convert.ToInt32(cl[i]));
            else
            {
                float spacing = (float)Tools.Num(a, "spacing", 0);
                var ext = max - min;
                if (spacing <= 0) spacing = Mathf.Max(1f, Mathf.Pow(ext.x * ext.z * Mathf.Max(ext.y, 1f) / Mathf.Max(1, maxProbes / 2), 1f / 3f));
                for (int i = 0; i < 3; i++) n[i] = Math.Max(2, Mathf.CeilToInt(ext[i] / spacing) + 1);
                if (Tools.Has(a, "layers")) n[1] = Math.Max(1, Tools.Int(a, "layers"));
            }
            long total = (long)n[0] * n[1] * n[2];
            if (total > maxProbes) return Tools.Err("会生成 " + total + " 个探针，超过 max_probes=" + maxProbes + "：加大 spacing 或调 max_probes");
            var go = NewObject(a, "Light Probe Group");
            go.transform.position = b.center;
            var g = Undo.AddComponent<LightProbeGroup>(go);
            var pts = new List<Vector3>();
            for (int y = 0; y < n[1]; y++)
            for (int z = 0; z < n[2]; z++)
            for (int x = 0; x < n[0]; x++)
            {
                var w = new Vector3(
                    n[0] > 1 ? Mathf.Lerp(min.x, max.x, (float)x / (n[0] - 1)) : b.center.x,
                    n[1] > 1 ? Mathf.Lerp(min.y, max.y, (float)y / (n[1] - 1)) : min.y,
                    n[2] > 1 ? Mathf.Lerp(min.z, max.z, (float)z / (n[2] - 1)) : b.center.z);
                pts.Add(go.transform.InverseTransformPoint(w));
            }
            g.probePositions = pts.ToArray();
            EditorSceneManager.MarkSceneDirty(go.scene);
            var d = new Dictionary<string, object>
            {
                ["path"] = Tools.PathOf(go), ["probes"] = pts.Count, ["grid"] = n, ["min"] = Tools.Value(min, 0), ["max"] = Tools.Value(max, 0),
                ["note"] = "探针在下次 bake 时计算；动态物体（非静态）和 receive_gi=LightProbes 的物体用它们取间接光",
            };
            if (missing.Count > 0) d["missing"] = missing;
            return Tools.Ok(d);
        }

        static object BakeReflectionProbes(Dictionary<string, object> a)
        {
            var probes = Tools.Has(a, "objects")
                ? Tools.FindMany(Tools.StrList(a, "objects"), new List<string>()).Select(o => o.GetComponent<ReflectionProbe>()).Where(p => p != null).ToList()
                : All<ReflectionProbe>().ToList();
            if (probes.Count == 0) return Tools.Err("没有反射探针");
            var scene = SceneManager.GetActiveScene();
            if (string.IsNullOrEmpty(scene.path)) return Tools.Err("场景还没保存：先 unity_save(path=…)");
            string folder = Path.ChangeExtension(scene.path, null).Replace('\\', '/');
            EnsureFolder(folder);
            var rows = new List<object>();
            for (int i = 0; i < probes.Count; i++)
            {
                var p = probes[i];
                if (p.mode == ReflectionProbeMode.Realtime)
                {
                    p.RenderProbe();
                    rows.Add(Tools.PathOf(p.gameObject) + ": realtime, rendered");
                    continue;
                }
                if (p.mode == ReflectionProbeMode.Custom)
                {
                    rows.Add(Tools.PathOf(p.gameObject) + ": custom（用 customBakedTexture，跳过）");
                    continue;
                }
                string path = folder + "/ReflectionProbe-" + i + (p.hdr ? ".exr" : ".png");
                bool ok = Lightmapping.BakeReflectionProbe(p, path);
                rows.Add(Tools.PathOf(p.gameObject) + ": " + (ok ? path : "烘焙失败"));
            }
            DirtyScenes();
            return Tools.Ok(new Dictionary<string, object> { ["probes"] = rows });
        }
    }
}
