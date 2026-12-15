// unity_build: describe build settings, scenes in build, whitelisted player settings, switch target, build player.
// Switching target and building take minutes and block the main thread, longer than the bridge waits for a tool:
// both are started from EditorApplication.delayCall and return at once; the app side polls the editor until the
// main thread is free again, then reads the result (last build → Library/HoudiniAgent/last_build.json).
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;
using static HoudiniAgent.Unity.Tools;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    static class ToolsBuild
    {
        static ToolsBuild()
        {
            Tools.Register("build", Build);
        }

        static object Build(Dictionary<string, object> a)
        {
            switch (Str(a, "action", "describe"))
            {
                case "describe": return Describe();
                case "set_scenes": return SetScenes(a);
                case "set_player_settings": return SetPlayerSettings(a);
                case "switch_target": return SwitchTarget(a);
                case "build": return StartBuild(a);
                case "status": return Ok(ReadStatus() ?? new Dictionary<string, object> { ["state"] = "none" });
            }
            return Err("未知 action：" + Str(a, "action") + "（describe / set_scenes / set_player_settings / switch_target / build / status）");
        }

        static string ProjectRoot => Path.GetDirectoryName(Application.dataPath);
        static string StatusFile => Path.Combine(ProjectRoot, "Library", "HoudiniAgent", "last_build.json");

        // ─────────────────────────── targets ───────────────────────────

        static readonly Dictionary<string, BuildTarget> Aliases = new Dictionary<string, BuildTarget>(StringComparer.OrdinalIgnoreCase)
        {
            ["windows"] = BuildTarget.StandaloneWindows64, ["win64"] = BuildTarget.StandaloneWindows64, ["win"] = BuildTarget.StandaloneWindows64,
            ["mac"] = BuildTarget.StandaloneOSX, ["macos"] = BuildTarget.StandaloneOSX, ["osx"] = BuildTarget.StandaloneOSX,
            ["linux"] = BuildTarget.StandaloneLinux64, ["android"] = BuildTarget.Android, ["ios"] = BuildTarget.iOS, ["webgl"] = BuildTarget.WebGL,
        };

        static readonly BuildTarget[] Common =
        {
            BuildTarget.StandaloneWindows64, BuildTarget.StandaloneOSX, BuildTarget.StandaloneLinux64, BuildTarget.Android, BuildTarget.iOS, BuildTarget.WebGL,
        };

        static BuildTarget ParseTarget(string s)
        {
            if (Aliases.TryGetValue(s, out var t)) return t;
            if (Enum.TryParse(s, true, out t)) return t;
            throw new Exception("未知平台 " + s + "（windows / mac / linux / android / ios / webgl，或 BuildTarget 名）");
        }

        static bool Supported(BuildTarget t) => BuildPipeline.IsBuildTargetSupported(BuildPipeline.GetBuildTargetGroup(t), t);

        static NamedBuildTarget Named(Dictionary<string, object> a)
        {
            if (Has(a, "target"))
            {
                string s = Str(a, "target");
                if (s.Equals("standalone", StringComparison.OrdinalIgnoreCase)) return NamedBuildTarget.Standalone;
                if (s.Equals("server", StringComparison.OrdinalIgnoreCase)) return NamedBuildTarget.Server;
                return NamedBuildTarget.FromBuildTargetGroup(BuildPipeline.GetBuildTargetGroup(ParseTarget(s)));
            }
            var active = EditorUserBuildSettings.activeBuildTarget;
            if (BuildPipeline.GetBuildTargetGroup(active) == BuildTargetGroup.Standalone && EditorUserBuildSettings.standaloneBuildSubtarget == StandaloneBuildSubtarget.Server)
                return NamedBuildTarget.Server;
            return NamedBuildTarget.FromBuildTargetGroup(BuildPipeline.GetBuildTargetGroup(active));
        }

        static string Extension(BuildTarget t)
        {
            switch (t)
            {
                case BuildTarget.StandaloneWindows:
                case BuildTarget.StandaloneWindows64: return ".exe";
                case BuildTarget.StandaloneOSX: return ".app";
                case BuildTarget.StandaloneLinux64: return ".x86_64";
                case BuildTarget.Android: return EditorUserBuildSettings.buildAppBundle ? ".aab" : ".apk";
                default: return "";     // iOS (Xcode project), WebGL and others build into a folder
            }
        }

        static string DefaultOutput(BuildTarget t)
        {
            string product = string.Join("_", PlayerSettings.productName.Split(Path.GetInvalidFileNameChars()));
            if (product.Length == 0) product = "Game";
            string ext = Extension(t);
            string dir = Path.Combine(ProjectRoot, "Builds", t.ToString());
            return ext.Length > 0 ? Path.Combine(dir, product + ext) : Path.Combine(dir, product);
        }

        // ─────────────────────────── describe ───────────────────────────

        static object Describe()
        {
            var target = EditorUserBuildSettings.activeBuildTarget;
            var named = Named(new Dictionary<string, object>());
            var d = new Dictionary<string, object>
            {
                ["active_target"] = target.ToString(), ["target_group"] = BuildPipeline.GetBuildTargetGroup(target).ToString(),
                ["development"] = EditorUserBuildSettings.development,
                ["installed_targets"] = Common.Where(Supported).Select(t => t.ToString()).ToList(),
                ["scenes"] = EditorBuildSettings.scenes.Select(s => (object)new Dictionary<string, object>
                {
                    ["path"] = s.path, ["enabled"] = s.enabled, ["exists"] = File.Exists(Path.Combine(ProjectRoot, s.path)),
                }).ToList(),
                ["default_output"] = DefaultOutput(target),
                ["player"] = PlayerInfo(named),
            };
            if (BuildPipeline.GetBuildTargetGroup(target) == BuildTargetGroup.Standalone)
                d["subtarget"] = EditorUserBuildSettings.standaloneBuildSubtarget.ToString();
            var last = ReadStatus();
            if (last != null)
            {
                last.Remove("messages");
                last.Remove("largest_assets");
                last.Remove("largest_files");
                d["last_build"] = last;
            }
            return Ok(d);
        }

        static Dictionary<string, object> PlayerInfo(NamedBuildTarget named)
        {
            var d = new Dictionary<string, object>
            {
                ["company_name"] = PlayerSettings.companyName, ["product_name"] = PlayerSettings.productName, ["version"] = PlayerSettings.bundleVersion,
                ["bundle_id"] = PlayerSettings.GetApplicationIdentifier(named),
                ["scripting_backend"] = PlayerSettings.GetScriptingBackend(named).ToString(),
                ["api_compatibility"] = PlayerSettings.GetApiCompatibilityLevel(named).ToString(),
                ["managed_stripping"] = PlayerSettings.GetManagedStrippingLevel(named).ToString(),
                ["scripting_defines"] = PlayerSettings.GetScriptingDefineSymbols(named),
                ["color_space"] = PlayerSettings.colorSpace.ToString(),
                ["default_screen"] = new[] { PlayerSettings.defaultScreenWidth, PlayerSettings.defaultScreenHeight },
                ["fullscreen_mode"] = PlayerSettings.fullScreenMode.ToString(), ["resizable_window"] = PlayerSettings.resizableWindow,
                ["run_in_background"] = PlayerSettings.runInBackground,
                ["named_target"] = named.TargetName,
            };
            var icons = PlayerSettings.GetIcons(NamedBuildTarget.Unknown, IconKind.Any);
            d["default_icon"] = icons != null && icons.Length > 0 && icons[0] != null ? AssetDatabase.GetAssetPath(icons[0]) : null;
            if (PlayerSettings.GetScriptingBackend(named) == ScriptingImplementation.IL2CPP)
                d["il2cpp_configuration"] = PlayerSettings.GetIl2CppCompilerConfiguration(named).ToString();
            return d;
        }

        // ─────────────────────────── scenes ───────────────────────────

        static object SetScenes(Dictionary<string, object> a)
        {
            string mode = Str(a, "mode", "replace");
            var given = new List<EditorBuildSettingsScene>();
            var errors = new Dictionary<string, object>();
            if (a.TryGetValue("scenes", out var raw) && raw is IList list)
                foreach (var item in list)
                {
                    string path;
                    bool enabled = true;
                    if (item is Dictionary<string, object> sd)
                    {
                        path = Str(sd, "path");
                        enabled = Bool(sd, "enabled", true);
                    }
                    else path = Convert.ToString(item);
                    path = path.Replace('\\', '/');
                    if (!path.EndsWith(".unity") || AssetDatabase.LoadAssetAtPath<SceneAsset>(path) == null)
                    {
                        errors[path] = "不是工程里的场景（Assets/…/X.unity）";
                        continue;
                    }
                    given.Add(new EditorBuildSettingsScene(path, enabled));
                }
            else if (Bool(a, "add_open_scenes"))
            {
                for (int i = 0; i < SceneManager.sceneCount; i++)
                {
                    var s = SceneManager.GetSceneAt(i);
                    if (string.IsNullOrEmpty(s.path)) errors["(untitled)"] = "场景还没保存，先 unity_save(path=…)";
                    else given.Add(new EditorBuildSettingsScene(s.path, true));
                }
                if (mode == "replace") mode = "add";
            }
            else return Err("给 scenes（[\"Assets/Scenes/Main.unity\", {\"path\": …, \"enabled\": false}]）或 add_open_scenes=true");
            var cur = EditorBuildSettings.scenes.ToList();
            if (mode == "replace") cur = given;
            else if (mode == "add")
            {
                foreach (var g in given)
                {
                    int i = cur.FindIndex(s => s.path == g.path);
                    if (i >= 0) cur[i] = g;
                    else cur.Add(g);
                }
            }
            else if (mode == "remove") cur = cur.Where(s => given.All(g => g.path != s.path)).ToList();
            else return Err("mode 可选 replace / add / remove");
            EditorBuildSettings.scenes = cur.ToArray();
            var res = new Dictionary<string, object>
            {
                ["scenes"] = EditorBuildSettings.scenes.Select((s, i) => (object)new Dictionary<string, object> { ["index"] = i, ["path"] = s.path, ["enabled"] = s.enabled }).ToList(),
                ["note"] = "第一个启用的场景是启动场景（build index 0）",
            };
            if (errors.Count > 0) res["errors"] = errors;
            return Ok(res);
        }

        // ─────────────────────────── player settings ───────────────────────────

        static object SetPlayerSettings(Dictionary<string, object> a)
        {
            var s = Dict(a, "settings");
            if (s == null || s.Count == 0) return Err("给 settings（{company_name, product_name, version, …}）");
            var named = Named(a);
            var ps = Unsupported.GetSerializedAssetInterfaceSingleton("PlayerSettings");
            if (ps != null) Undo.RecordObject(ps, "Houdini Agent player settings");
            var errors = new Dictionary<string, object>();
            var notes = new List<string>();
            foreach (var kv in s)
            {
                try
                {
                    SetOne(kv.Key, kv.Value, named, notes);
                }
                catch (Exception e)
                {
                    errors[kv.Key] = e.Message;
                }
            }
            AssetDatabase.SaveAssets();
            var res = new Dictionary<string, object> { ["player"] = PlayerInfo(named) };
            if (errors.Count > 0) res["errors"] = errors;
            if (notes.Count > 0) res["notes"] = notes;
            if (errors.Count == s.Count) return new Dictionary<string, object> { ["success"] = false, ["error"] = "全部设置失败", ["errors"] = errors };
            return Ok(res);
        }

        static T ParseEnum<T>(object v, params string[] candidates) where T : struct
        {
            string s = Convert.ToString(v).Replace("-", "_");
            foreach (var c in candidates.Prepend(s))
                if (Enum.TryParse(c, true, out T r) && Enum.IsDefined(typeof(T), r)) return r;
            throw new Exception("可选值：" + string.Join(", ", Enum.GetNames(typeof(T))));
        }

        static void SetOne(string key, object v, NamedBuildTarget named, List<string> notes)
        {
            switch (key)
            {
                case "company_name": PlayerSettings.companyName = Convert.ToString(v); return;
                case "product_name": PlayerSettings.productName = Convert.ToString(v); return;
                case "version": PlayerSettings.bundleVersion = Convert.ToString(v); return;
                case "bundle_id": PlayerSettings.SetApplicationIdentifier(named, Convert.ToString(v)); return;
                case "scripting_backend":
                    var sb = Convert.ToString(v).ToLowerInvariant().Contains("il2cpp") ? ScriptingImplementation.IL2CPP : ScriptingImplementation.Mono2x;
                    PlayerSettings.SetScriptingBackend(named, sb);
                    if (sb == ScriptingImplementation.IL2CPP) notes.Add("IL2CPP 需要在 Unity Hub 里装对应平台的 IL2CPP 模块（Windows 还要 Visual Studio C++ 工具链），否则构建失败");
                    return;
                case "api_compatibility":
                    string api = Convert.ToString(v).ToLowerInvariant();
                    var level = api.Contains("framework") || api.Contains("4") ? ParseEnum<ApiCompatibilityLevel>("NET_Unity_4_8", "NET_4_6")
                        : ParseEnum<ApiCompatibilityLevel>("NET_Standard", "NET_Standard_2_1", "NET_Standard_2_0");
                    PlayerSettings.SetApiCompatibilityLevel(named, level);
                    return;
                case "managed_stripping": PlayerSettings.SetManagedStrippingLevel(named, ParseEnum<ManagedStrippingLevel>(v)); return;
                case "il2cpp_configuration": PlayerSettings.SetIl2CppCompilerConfiguration(named, ParseEnum<Il2CppCompilerConfiguration>(v)); return;
                case "scripting_defines":
                    PlayerSettings.SetScriptingDefineSymbols(named, v is IList l ? string.Join(";", l.Cast<object>()) : Convert.ToString(v));
                    notes.Add("改了脚本宏：Unity 会重新编译脚本");
                    return;
                case "color_space":
                    PlayerSettings.colorSpace = ParseEnum<ColorSpace>(v);
                    notes.Add("改色彩空间会重新导入贴图，可能要几分钟");
                    return;
                case "default_screen_width": PlayerSettings.defaultScreenWidth = Convert.ToInt32(v); return;
                case "default_screen_height": PlayerSettings.defaultScreenHeight = Convert.ToInt32(v); return;
                case "fullscreen_mode": PlayerSettings.fullScreenMode = ParseEnum<FullScreenMode>(v); return;
                case "resizable_window": PlayerSettings.resizableWindow = Convert.ToBoolean(v); return;
                case "run_in_background": PlayerSettings.runInBackground = Convert.ToBoolean(v); return;
                case "development": EditorUserBuildSettings.development = Convert.ToBoolean(v); return;
                case "default_icon":
                    var tex = Convert.ToString(v).Length == 0 ? null : AssetDatabase.LoadAssetAtPath<Texture2D>(Convert.ToString(v));
                    if (tex == null && Convert.ToString(v).Length > 0) throw new Exception("找不到贴图 " + v);
                    PlayerSettings.SetIcons(NamedBuildTarget.Unknown, tex == null ? new Texture2D[0] : new[] { tex }, IconKind.Any);
                    return;
            }
            throw new Exception("不支持的设置（可设：company_name, product_name, version, bundle_id, scripting_backend, api_compatibility, managed_stripping, "
                                + "il2cpp_configuration, scripting_defines, color_space, default_screen_width, default_screen_height, fullscreen_mode, "
                                + "resizable_window, run_in_background, development, default_icon；其它用 unity_execute_csharp 改 PlayerSettings）");
        }

        // ─────────────────────────── switch target ───────────────────────────

        static object SwitchTarget(Dictionary<string, object> a)
        {
            if (EditorApplication.isPlaying) return Err("先退出 Play");
            if (!Has(a, "target")) return Err("给 target（windows / mac / linux / android / ios / webgl）");
            var t = ParseTarget(Str(a, "target"));
            var group = BuildPipeline.GetBuildTargetGroup(t);
            if (!Supported(t))
                return Err("这个 Unity 没装 " + t + " 的平台支持模块：请用户在 Unity Hub → Installs → 这个版本 → Add modules 里安装（装完重启编辑器）。已装：" +
                           string.Join(", ", Common.Where(Supported)));
            string sub = Str(a, "subtarget").ToLowerInvariant();
            if (group == BuildTargetGroup.Standalone && sub.Length > 0)
                EditorUserBuildSettings.standaloneBuildSubtarget = sub == "server" ? StandaloneBuildSubtarget.Server : StandaloneBuildSubtarget.Player;
            if (EditorUserBuildSettings.activeBuildTarget == t)
                return Ok(new Dictionary<string, object> { ["active_target"] = t.ToString(), ["switched"] = false, ["note"] = "已经是当前平台" });
            var from = EditorUserBuildSettings.activeBuildTarget;
            // run on the next editor update (after this reply went out): the switch blocks the main thread while it reimports
            EditorApplication.CallbackFunction once = null;
            once = () =>
            {
                EditorApplication.update -= once;
                if (!EditorUserBuildSettings.SwitchActiveBuildTarget(group, t)) Debug.LogError("[Houdini Agent] Unity refused to switch to " + t);
            };
            EditorApplication.update += once;
            return Ok(new Dictionary<string, object>
            {
                ["started"] = true, ["from"] = from.ToString(), ["to"] = t.ToString(),
                ["note"] = "切换平台会重新导入资产（大工程要很久），编辑器在此期间无响应",
            });
        }

        // ─────────────────────────── build ───────────────────────────

        static object StartBuild(Dictionary<string, object> a)
        {
            if (EditorApplication.isPlaying) return Err("先退出 Play");
            if (BuildPipeline.isBuildingPlayer) return Err("已经在构建");
            var target = Has(a, "target") ? ParseTarget(Str(a, "target")) : EditorUserBuildSettings.activeBuildTarget;
            if (!Supported(target)) return Err("这个 Unity 没装 " + target + " 的平台支持模块（请用户在 Unity Hub 里 Add modules）");
            var notes = new List<string>();
            if (target != EditorUserBuildSettings.activeBuildTarget)
                notes.Add("目标平台不是当前平台：构建会先切换到 " + target + "（重新导入资产）");
            string[] scenes;
            if (a.TryGetValue("scenes", out var sc) && sc is IList sl && sl.Count > 0) scenes = sl.Cast<object>().Select(x => Convert.ToString(x)).ToArray();
            else scenes = EditorBuildSettings.scenes.Where(s => s.enabled).Select(s => s.path).ToArray();
            if (scenes.Length == 0) return Err("构建场景列表是空的：先 unity_build(action='set_scenes', scenes=[…]) 或 add_open_scenes=true");
            var missing = scenes.Where(s => !File.Exists(Path.Combine(ProjectRoot, s))).ToList();
            if (missing.Count > 0) return Err("场景文件不存在：" + string.Join(", ", missing));
            for (int i = 0; i < SceneManager.sceneCount; i++)
            {
                var s = SceneManager.GetSceneAt(i);
                if (s.isDirty && scenes.Contains(s.path)) notes.Add(s.path + " 有未保存的改动，构建用的是磁盘上的版本（要包含就先 unity_save）");
            }
            string output = Str(a, "output");
            output = output.Length == 0 ? DefaultOutput(target) : Path.GetFullPath(Path.IsPathRooted(output) ? output : Path.Combine(ProjectRoot, output));
            if (Extension(target).Length > 0 && !output.EndsWith(Extension(target), StringComparison.OrdinalIgnoreCase))
                output = Path.Combine(output, Path.GetFileName(DefaultOutput(target)));
            string full = Path.GetFullPath(output);
            if (full.StartsWith(Path.GetFullPath(Application.dataPath), StringComparison.OrdinalIgnoreCase))
                return Err("输出目录不能在 Assets 里");
            var opts = BuildOptions.None;
            var optNames = new List<string>();
            bool dev = Has(a, "development") ? Bool(a, "development") : EditorUserBuildSettings.development;
            if (dev) { opts |= BuildOptions.Development; optNames.Add("Development"); }
            string comp = Str(a, "compression", "lz4").ToLowerInvariant();
            if (comp == "lz4") { opts |= BuildOptions.CompressWithLz4; optNames.Add("CompressWithLz4"); }
            else if (comp == "lz4hc") { opts |= BuildOptions.CompressWithLz4HC; optNames.Add("CompressWithLz4HC"); }
            if (Bool(a, "clean")) { opts |= BuildOptions.CleanBuildCache; optNames.Add("CleanBuildCache"); }
            foreach (var o in StrList(a, "options"))
            {
                if (Enum.TryParse(o, true, out BuildOptions extra)) { opts |= extra; optNames.Add(extra.ToString()); }
                else return Err("未知 BuildOptions：" + o);
            }
            var bpo = new BuildPlayerOptions
            {
                scenes = scenes, locationPathName = output, target = target, targetGroup = BuildPipeline.GetBuildTargetGroup(target), options = opts,
            };
            if (bpo.targetGroup == BuildTargetGroup.Standalone) bpo.subtarget = (int)EditorUserBuildSettings.standaloneBuildSubtarget;
            var status = new Dictionary<string, object>
            {
                ["state"] = "pending", ["target"] = target.ToString(), ["output"] = output, ["scenes"] = scenes.ToList(), ["options"] = optNames,
                ["requested_at"] = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"),
            };
            WriteStatus(status);
            // one-shot update hook, not delayCall: delayCall is not processed while the editor window is in the background
            EditorApplication.CallbackFunction once = null;
            once = () =>
            {
                EditorApplication.update -= once;
                RunBuild(bpo, status);
            };
            EditorApplication.update += once;
            return Ok(new Dictionary<string, object> { ["started"] = true, ["requested_at"] = status["requested_at"], ["target"] = target.ToString(), ["output"] = output, ["scenes"] = scenes.ToList(), ["options"] = optNames, ["notes"] = notes });
        }

        static void RunBuild(BuildPlayerOptions bpo, Dictionary<string, object> status)
        {
            status["state"] = "running";
            WriteStatus(status);
            var started = DateTime.Now;
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(bpo.locationPathName));
                var report = BuildPipeline.BuildPlayer(bpo);
                Summarize(report, status, started);
            }
            catch (Exception e)
            {
                status["state"] = "failed";
                status["result"] = "Exception";
                status["error"] = e.Message;
            }
            status["finished_at"] = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss");
            WriteStatus(status);
        }

        static void Summarize(BuildReport report, Dictionary<string, object> status, DateTime started)
        {
            var s = report.summary;
            status["state"] = "done";
            status["result"] = s.result.ToString();
            status["duration_s"] = Math.Round(s.totalTime.TotalSeconds > 0 ? s.totalTime.TotalSeconds : (DateTime.Now - started).TotalSeconds, 1);
            status["total_errors"] = s.totalErrors;
            status["total_warnings"] = s.totalWarnings;
            status["report_size_mb"] = Math.Round(s.totalSize / 1048576.0, 2);
            string outPath = s.outputPath;
            if (string.IsNullOrEmpty(outPath)) outPath = (string)status["output"];
            status["output"] = outPath;
            // what is actually on disk: the folder the player was written into (exe + _Data + UnityPlayer.dll …)
            string folder = Directory.Exists(outPath) ? outPath : Path.GetDirectoryName(outPath);
            if (s.result == BuildResult.Succeeded && Directory.Exists(folder))
            {
                var files = new DirectoryInfo(folder).GetFiles("*", SearchOption.AllDirectories);
                status["disk_size_mb"] = Math.Round(files.Sum(f => f.Length) / 1048576.0, 2);
                status["file_count"] = files.Length;
                status["output_folder"] = folder;
                status["largest_files"] = files.OrderByDescending(f => f.Length).Take(8)
                    .Select(f => (object)(f.FullName.Substring(folder.Length).TrimStart('\\', '/') + " " + Math.Round(f.Length / 1048576.0, 2) + " MB")).ToList();
            }
            var msgs = report.steps.SelectMany(st => st.messages).ToList();
            var errs = msgs.Where(m => m.type == LogType.Error || m.type == LogType.Exception || m.type == LogType.Assert).Select(m => Clip(m.content)).Distinct().Take(20).ToList();
            var warns = msgs.Where(m => m.type == LogType.Warning).Select(m => Clip(m.content)).Distinct().Take(20).ToList();
            status["messages"] = new Dictionary<string, object> { ["errors"] = errs, ["warnings"] = warns };
            status["steps"] = report.steps.Where(st => st.duration.TotalSeconds >= 1).OrderByDescending(st => st.duration).Take(8)
                .Select(st => (object)(st.name + " " + Math.Round(st.duration.TotalSeconds, 1) + "s")).ToList();
            var assets = report.packedAssets.SelectMany(p => p.contents).Where(c => !string.IsNullOrEmpty(c.sourceAssetPath))
                .GroupBy(c => c.sourceAssetPath).Select(g => new { path = g.Key, size = g.Sum(c => (double)c.packedSize) })
                .OrderByDescending(x => x.size).Take(15).Select(x => (object)(x.path + " " + Math.Round(x.size / 1024.0, 1) + " KB")).ToList();
            if (assets.Count > 0) status["largest_assets"] = assets;
        }

        static string Clip(string s) => s == null ? null : s.Length > 600 ? s.Substring(0, 600) + "…" : s;

        static void WriteStatus(Dictionary<string, object> status)
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(StatusFile));
                File.WriteAllText(StatusFile, Json.Write(status));
            }
            catch (Exception e)
            {
                Debug.LogWarning("[Houdini Agent] could not write build status: " + e.Message);
            }
        }

        static Dictionary<string, object> ReadStatus()
        {
            try
            {
                return File.Exists(StatusFile) ? Json.Parse(File.ReadAllText(StatusFile)) as Dictionary<string, object> : null;
            }
            catch
            {
                return null;
            }
        }
    }
}
