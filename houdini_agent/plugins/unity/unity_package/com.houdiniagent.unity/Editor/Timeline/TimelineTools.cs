// unity_timeline_edit / unity_timeline_describe / unity_timeline_preview (com.unity.timeline): TimelineAssets,
// PlayableDirectors, tracks, bindings, clips, signal markers, and edit-mode preview of a frame through AnimationMode.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEditor.Timeline;
using UnityEngine;
using UnityEngine.Playables;
using UnityEngine.Timeline;
using static HoudiniAgent.Unity.Tools;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    static class TimelineTools
    {
        static TimelineTools()
        {
            Tools.Register("timeline_edit", Edit);
            Tools.Register("timeline_describe", Describe);
            Tools.Register("timeline_preview", Preview);
            EditorSceneManager.sceneSaving += (s, p) => StopPreview();
            EditorApplication.playModeStateChanged += s =>
            {
                if (s == PlayModeStateChange.ExitingEditMode) StopPreview();
            };
            AssemblyReloadEvents.beforeAssemblyReload += () => StopPreview();
        }

        const string Label = "Houdini Agent timeline";

        // ─────────────────────────── helpers ───────────────────────────

        static string Norm(string s) => (s ?? "").Replace("_", "").Replace(" ", "").Replace("-", "").ToLowerInvariant();

        static T ParseEnum<T>(string s, string what) where T : struct
        {
            foreach (T v in Enum.GetValues(typeof(T)))
                if (Norm(v.ToString()) == Norm(s)) return v;
            throw new Exception(what + " 可选：" + string.Join(", ", Enum.GetNames(typeof(T))));
        }

        static double D(Dictionary<string, object> a, string k, double def = 0) => Num(a, k, def);

        static void EnsureFolder(string assetPath)
        {
            string dir = System.IO.Path.GetDirectoryName(assetPath)?.Replace('\\', '/');
            if (string.IsNullOrEmpty(dir) || AssetDatabase.IsValidFolder(dir)) return;
            EnsureFolder(dir);
            AssetDatabase.CreateFolder(System.IO.Path.GetDirectoryName(dir).Replace('\\', '/'), System.IO.Path.GetFileName(dir));
        }

        static AnimationClip LoadClip(string spec)
        {
            string path = spec, sub = null;
            int colon = spec.LastIndexOf(':');
            if (colon > 2)
            {
                path = spec.Substring(0, colon);
                sub = spec.Substring(colon + 1);
            }
            var clips = AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>().Where(c => !c.name.StartsWith("__preview__")).ToList();
            if (clips.Count == 0) throw new Exception(path + " 不存在或里面没有动画片段");
            if (sub == null)
            {
                if (clips.Count > 1 && !path.EndsWith(".anim")) throw new Exception(path + " 里有多个片段，写成 path:片段名。可选：" + string.Join(", ", clips.Select(c => c.name)));
                return clips[0];
            }
            return clips.FirstOrDefault(c => c.name == sub) ?? throw new Exception(path + " 里没有片段 " + sub + "。可选：" + string.Join(", ", clips.Select(c => c.name)));
        }

        static string AssetSpec(Object o)
        {
            if (o == null) return null;
            string p = AssetDatabase.GetAssetPath(o);
            if (string.IsNullOrEmpty(p)) return o.name;
            return AssetDatabase.LoadMainAssetAtPath(p) == o ? p : p + ":" + o.name;
        }

        static IEnumerable<(TrackAsset track, string path)> AllTracks(TimelineAsset tl)
        {
            foreach (var t in tl.GetRootTracks())
                if (t != tl.markerTrack)      // the timeline's own marker row: "markers" in add_marker, timeline_markers in describe
                    foreach (var x in WithChildren(t, ""))
                yield return x;
        }

        static IEnumerable<(TrackAsset track, string path)> WithChildren(TrackAsset t, string prefix)
        {
            string p = prefix + t.name;
            yield return (t, p);
            foreach (var c in t.GetChildTracks())
            foreach (var x in WithChildren(c, p + "/"))
                yield return x;
        }

        /// "Name", "Group/Name", or "#3" (index in the flattened track list of describe).
        static TrackAsset FindTrack(TimelineAsset tl, string spec)
        {
            var all = AllTracks(tl).ToList();
            if (spec.StartsWith("#") && int.TryParse(spec.Substring(1), out int i))
                return i >= 0 && i < all.Count ? all[i].track : throw new Exception("没有第 " + i + " 条轨道（共 " + all.Count + " 条）");
            var hit = all.FirstOrDefault(x => x.path == spec).track ?? all.FirstOrDefault(x => x.track.name == spec).track;
            return hit ?? throw new Exception("没有轨道 " + spec + "。现有：" + string.Join(", ", all.Select(x => x.path)));
        }

        static TimelineClip FindClip(TrackAsset t, object spec)
        {
            var clips = t.GetClips().ToList();
            if (spec is long || spec is double || spec is int)
            {
                int i = Convert.ToInt32(spec);
                return i >= 0 && i < clips.Count ? clips[i] : throw new Exception("轨道 " + t.name + " 没有第 " + i + " 个片段（共 " + clips.Count + " 个）");
            }
            string n = Convert.ToString(spec, CultureInfo.InvariantCulture);
            return clips.FirstOrDefault(c => c.displayName == n) ?? throw new Exception("轨道 " + t.name + " 没有片段 " + n + "。现有：" + string.Join(", ", clips.Select(c => c.displayName)));
        }

        static Type TrackType(string s)
        {
            switch (Norm(s))
            {
                case "animation": return typeof(AnimationTrack);
                case "activation": return typeof(ActivationTrack);
                case "audio": return typeof(AudioTrack);
                case "control": return typeof(ControlTrack);
                case "group": return typeof(GroupTrack);
                case "signal": return typeof(SignalTrack);
                case "playable": return typeof(PlayableTrack);
            }
            return FindType(s, typeof(TrackAsset)) ?? throw new Exception("type 可选 animation / activation / audio / control / group / signal / playable，或其他包的轨道类型全名");
        }

        static Type BindingType(TrackAsset t) => t.outputs.Select(o => o.outputTargetType).FirstOrDefault(x => x != null);

        // ─────────────────────────── edit ───────────────────────────

        class Ctx
        {
            public string Path;
            public TimelineAsset Timeline;
            public PlayableDirector Director;
            public string DirectorSpec;
            public TimelineAsset T => Timeline != null ? Timeline : throw new Exception("时间线 " + (Path ?? "") + " 不存在，先 {op:'create'}");
            public PlayableDirector Dir => Director != null ? Director : throw new Exception("这一步要 director（带 PlayableDirector 的对象）；先 {op:'create'} 或给 director");
        }

        static object Edit(Dictionary<string, object> a)
        {
            var ctx = new Ctx { Path = Str(a, "timeline"), DirectorSpec = Str(a, "director") };
            if (ctx.Path.Length > 0 && (!ctx.Path.StartsWith("Assets/") || !ctx.Path.EndsWith(".playable", StringComparison.OrdinalIgnoreCase)))
                return Err("timeline 要是 Assets/…/X.playable");
            if (ctx.DirectorSpec.Length > 0)
            {
                var go = Find(ctx.DirectorSpec);
                if (go != null) ctx.Director = go.GetComponent<PlayableDirector>();
            }
            if (ctx.Path.Length > 0) ctx.Timeline = AssetDatabase.LoadAssetAtPath<TimelineAsset>(ctx.Path);
            else if (ctx.Director != null) ctx.Timeline = ctx.Director.playableAsset as TimelineAsset;
            if (!(a.TryGetValue("ops", out var ov) && ov is IList opsList)) return Err("ops 要是操作列表 [{op: ...}, ...]");
            StopPreview();
            Undo.IncrementCurrentGroup();
            Undo.SetCurrentGroupName(Label);
            int group = Undo.GetCurrentGroup();
            var results = new List<object>();
            int failed = 0;
            bool stopOnError = Bool(a, "stop_on_error");
            for (int i = 0; i < opsList.Count; i++)
            {
                var op = opsList[i] as Dictionary<string, object>;
                string name = op != null ? Str(op, "op") : "";
                var r = new Dictionary<string, object> { ["i"] = i, ["op"] = name };
                if (failed > 0 && stopOnError)
                {
                    r["skipped"] = true;
                    results.Add(r);
                    continue;
                }
                try
                {
                    if (op == null) throw new Exception("ops 里每一项要是对象 {op: ...}");
                    if (ctx.Timeline != null && name != "create" && name != "describe") UndoExtensions.RegisterCompleteTimeline(ctx.Timeline, Label);
                    var res = RunOp(ctx, name, op);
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
            if (ctx.Timeline != null)
            {
                EditorUtility.SetDirty(ctx.Timeline);
                AssetDatabase.SaveAssetIfDirty(ctx.Timeline);
            }
            if (ctx.Director != null)
            {
                if (ctx.Director.playableGraph.IsValid()) ctx.Director.RebuildGraph();
                EditorSceneManager.MarkSceneDirty(ctx.Director.gameObject.scene);
            }
            TimelineEditor.Refresh(RefreshReason.ContentsModified);
            var d = new Dictionary<string, object> { ["results"] = results, ["failed"] = failed };
            if (ctx.Timeline != null)
            {
                d["timeline"] = AssetDatabase.GetAssetPath(ctx.Timeline);
                d["duration"] = Math.Round(ctx.Timeline.duration, 4);
                d["tracks"] = AllTracks(ctx.Timeline).Select(x => x.path + " (" + x.track.GetType().Name.Replace("Track", "") + ", " + x.track.GetClips().Count() + " clips)").ToList();
            }
            if (ctx.Director != null) d["director"] = PathOf(ctx.Director.gameObject);
            return Ok(d);
        }

        static Dictionary<string, object> RunOp(Ctx ctx, string name, Dictionary<string, object> op)
        {
            switch (name)
            {
                case "create": return Create(ctx, op);
                case "settings": return Settings(ctx, op);
                case "add_track": return AddTrack(ctx, op);
                case "modify_track": return ModifyTrack(ctx, op);
                case "remove_track": return RemoveTrack(ctx, op);
                case "bind": return Bind(ctx, FindTrack(ctx.T, Str(op, "track")), op.TryGetValue("object", out var o) ? o as string : null);
                case "add_clip": return AddClip(ctx, op);
                case "modify_clip": return ModifyClip(ctx, op);
                case "remove_clip": return RemoveClip(ctx, op);
                case "add_marker": return AddMarker(ctx, op);
                case "remove_marker": return RemoveMarker(ctx, op);
                case "describe": return DescribeTimeline(ctx.T, ctx.Director);
                default:
                    throw new Exception("未知 op：" + name + "。可选 create / settings / add_track / modify_track / remove_track / bind / add_clip / modify_clip / " +
                                        "remove_clip / add_marker / remove_marker / describe");
            }
        }

        static Dictionary<string, object> Create(Ctx ctx, Dictionary<string, object> op)
        {
            var res = new Dictionary<string, object>();
            if (ctx.Timeline == null)
            {
                if (string.IsNullOrEmpty(ctx.Path)) throw new Exception("create 要 timeline（Assets/…/X.playable）");
                EnsureFolder(ctx.Path);
                ctx.Timeline = ScriptableObject.CreateInstance<TimelineAsset>();
                AssetDatabase.CreateAsset(ctx.Timeline, ctx.Path);
                res["created"] = ctx.Path;
            }
            else res["existed"] = AssetDatabase.GetAssetPath(ctx.Timeline);
            if (ctx.DirectorSpec.Length > 0)
            {
                var go = Find(ctx.DirectorSpec);
                if (go == null)
                {
                    go = new GameObject(ctx.DirectorSpec.Split('/').Last());
                    Undo.RegisterCreatedObjectUndo(go, Label);
                    res["created_object"] = go.name;
                }
                var dir = go.GetComponent<PlayableDirector>();
                if (dir == null)
                {
                    dir = Undo.AddComponent<PlayableDirector>(go);
                    res["added_director"] = true;
                }
                Undo.RecordObject(dir, Label);
                dir.playableAsset = ctx.Timeline;
                if (!op.ContainsKey("play_on_awake")) dir.playOnAwake = true;
                ctx.Director = dir;
                res["director"] = PathOf(go);
            }
            Settings(ctx, op);
            return res;
        }

        static Dictionary<string, object> Settings(Ctx ctx, Dictionary<string, object> op)
        {
            var tl = ctx.T;
            Undo.RecordObject(tl, Label);
            if (Has(op, "duration"))
            {
                tl.durationMode = TimelineAsset.DurationMode.FixedLength;
                tl.fixedDuration = D(op, "duration");
            }
            if (Has(op, "duration_mode"))
                tl.durationMode = Norm(Str(op, "duration_mode")) == "fixed" || Norm(Str(op, "duration_mode")) == "fixedlength"
                    ? TimelineAsset.DurationMode.FixedLength : TimelineAsset.DurationMode.BasedOnClips;
            if (Has(op, "frame_rate")) tl.editorSettings.frameRate = D(op, "frame_rate");
            bool dirOps = Has(op, "wrap_mode") || Has(op, "play_on_awake") || Has(op, "initial_time") || Has(op, "update_mode");
            if (dirOps)
            {
                var dir = ctx.Dir;
                Undo.RecordObject(dir, Label);
                if (Has(op, "wrap_mode")) dir.extrapolationMode = ParseEnum<DirectorWrapMode>(Str(op, "wrap_mode"), "wrap_mode");
                if (Has(op, "play_on_awake")) dir.playOnAwake = Bool(op, "play_on_awake");
                if (Has(op, "initial_time")) dir.initialTime = D(op, "initial_time");
                if (Has(op, "update_mode")) dir.timeUpdateMode = ParseEnum<DirectorUpdateMode>(Str(op, "update_mode"), "update_mode");
            }
            EditorUtility.SetDirty(tl);
            var d = new Dictionary<string, object> { ["duration"] = Math.Round(tl.duration, 4), ["duration_mode"] = tl.durationMode.ToString(), ["frame_rate"] = tl.editorSettings.frameRate };
            if (ctx.Director != null) d["wrap_mode"] = ctx.Director.extrapolationMode.ToString();
            return d;
        }

        static Dictionary<string, object> AddTrack(Ctx ctx, Dictionary<string, object> op)
        {
            var tl = ctx.T;
            var type = TrackType(Str(op, "type"));
            TrackAsset parent = Has(op, "group") ? FindTrack(tl, Str(op, "group")) : null;
            string n = Str(op, "name");
            if (n.Length > 0 && AllTracks(tl).Any(x => x.track.name == n && x.track.parent == (parent != null ? (PlayableAsset)parent : tl)))
                throw new Exception("已有轨道 " + n + "（改用 modify_track）");
            var track = tl.CreateTrack(type, parent, n.Length > 0 ? n : null);
            var res = new Dictionary<string, object> { ["track"] = track.name, ["type"] = type.Name };
            ApplyTrack(ctx, track, op, res);
            return res;
        }

        static Dictionary<string, object> ModifyTrack(Ctx ctx, Dictionary<string, object> op)
        {
            var track = FindTrack(ctx.T, Str(op, "track"));
            var res = new Dictionary<string, object>();
            UndoExtensions.RegisterTrack(track, Label);
            if (Has(op, "name")) track.name = Str(op, "name");
            ApplyTrack(ctx, track, op, res);
            res["track"] = track.name;
            return res;
        }

        static void ApplyTrack(Ctx ctx, TrackAsset track, Dictionary<string, object> op, Dictionary<string, object> res)
        {
            if (Has(op, "muted")) track.muted = Bool(op, "muted");
            if (Has(op, "locked")) track.locked = Bool(op, "locked");
            if (track is ActivationTrack at && Has(op, "post_playback")) at.postPlaybackState = ParseEnum<ActivationTrack.PostPlaybackState>(Str(op, "post_playback"), "post_playback");
            if (track is AnimationTrack an)
            {
                if (Has(op, "track_offset")) an.trackOffset = ParseEnum<TrackOffset>(Str(op, "track_offset"), "track_offset");
                if (Has(op, "position") && TryVec3(op["position"], out var p)) an.position = p;
                if (Has(op, "rotation") && TryVec3(op["rotation"], out var r)) an.eulerAngles = r;
            }
            EditorUtility.SetDirty(track);
            if (op.ContainsKey("bind"))
                foreach (var kv in Bind(ctx, track, op["bind"] as string)) res[kv.Key] = kv.Value;
        }

        static Dictionary<string, object> RemoveTrack(Ctx ctx, Dictionary<string, object> op)
        {
            var tl = ctx.T;
            var track = FindTrack(tl, Str(op, "track"));
            string n = track.name;
            if (ctx.Director != null)
            {
                Undo.RecordObject(ctx.Director, Label);
                ctx.Director.ClearGenericBinding(track);
            }
            if (!tl.DeleteTrack(track)) throw new Exception("删除轨道失败：" + n);
            return new Dictionary<string, object> { ["removed"] = n };
        }

        static Dictionary<string, object> Bind(Ctx ctx, TrackAsset track, string spec)
        {
            var dir = ctx.Dir;
            var type = BindingType(track);
            if (type == null) throw new Exception(track.name + "（" + track.GetType().Name + "）不需要绑定");
            Undo.RecordObject(dir, Label);
            if (string.IsNullOrEmpty(spec))
            {
                dir.ClearGenericBinding(track);
                return new Dictionary<string, object> { ["binding"] = null };
            }
            var go = Find(spec) ?? throw new Exception("找不到对象 " + spec);
            Object target = go;
            bool added = false;
            if (typeof(Component).IsAssignableFrom(type))
            {
                var c = go.GetComponent(type);
                if (c == null)
                {
                    c = Undo.AddComponent(go, type);
                    if (c == null) throw new Exception("没法给 " + spec + " 加 " + type.Name);
                    added = true;
                }
                target = c;
            }
            dir.SetGenericBinding(track, target);
            EditorSceneManager.MarkSceneDirty(dir.gameObject.scene);
            var d = new Dictionary<string, object> { ["binding"] = PathOf(go) + " (" + type.Name + ")" };
            if (added) d["added_component"] = type.Name;
            return d;
        }

        static Dictionary<string, object> AddClip(Ctx ctx, Dictionary<string, object> op)
        {
            var track = FindTrack(ctx.T, Str(op, "track"));
            TimelineClip clip;
            switch (track)
            {
                case AnimationTrack an:
                    clip = an.CreateClip(LoadClip(Str(op, "clip")));
                    break;
                case AudioTrack au:
                    var ac = AssetDatabase.LoadAssetAtPath<AudioClip>(Str(op, "clip")) ?? throw new Exception("不是音频资产：" + Str(op, "clip"));
                    clip = au.CreateClip(ac);
                    break;
                case ControlTrack _:
                    if (!Has(op, "source") && !Has(op, "prefab")) throw new Exception("control 片段要 source（场景对象）或 prefab（预制体路径）");
                    clip = track.CreateDefaultClip();
                    break;
                case SignalTrack _:
                case GroupTrack _:
                    throw new Exception(track.GetType().Name + " 不放片段（signal 用 add_marker）");
                default:
                    clip = track.CreateDefaultClip();
                    break;
            }
            if (clip == null)
                throw new Exception(track.GetType().Name + " 没有默认片段类型（PlayableTrack 要指定自定义 PlayableAsset 脚本），用 unity_execute_csharp 的 track.CreateClip<T>()");
            try
            {
                ApplyClip(ctx, clip, op, true);
            }
            catch
            {
                track.DeleteClip(clip);
                throw;
            }
            return new Dictionary<string, object> { ["clip"] = ClipInfo(ctx.Director, clip, track.GetClips().ToList().IndexOf(clip)) };
        }

        static Dictionary<string, object> ModifyClip(Ctx ctx, Dictionary<string, object> op)
        {
            var track = FindTrack(ctx.T, Str(op, "track"));
            var clip = FindClip(track, ClipRef(op));
            UndoExtensions.RegisterClip(clip, Label);
            ApplyClip(ctx, clip, op, false);
            return new Dictionary<string, object> { ["clip"] = ClipInfo(ctx.Director, clip, track.GetClips().ToList().IndexOf(clip)) };
        }

        static object ClipRef(Dictionary<string, object> op)
        {
            if (Has(op, "index")) return op["index"];
            if (Has(op, "clip_name")) return Str(op, "clip_name");
            throw new Exception("要 index（轨道上第几个片段，按开始时间排序）或 clip_name（片段显示名）");
        }

        static Dictionary<string, object> RemoveClip(Ctx ctx, Dictionary<string, object> op)
        {
            var track = FindTrack(ctx.T, Str(op, "track"));
            var clip = FindClip(track, ClipRef(op));
            string n = clip.displayName;
            if (!track.DeleteClip(clip)) throw new Exception("删除片段失败：" + n);
            return new Dictionary<string, object> { ["removed"] = n };
        }

        static void ApplyClip(Ctx ctx, TimelineClip clip, Dictionary<string, object> op, bool created)
        {
            if (!created && Has(op, "clip") && clip.asset is AnimationPlayableAsset apa0)
            {
                UndoExtensions.RegisterPlayableAsset(apa0, Label);
                apa0.clip = LoadClip(Str(op, "clip"));
                clip.duration = apa0.clip.length / clip.timeScale;
            }
            if (Has(op, "start")) clip.start = Math.Max(0, D(op, "start"));
            if (Has(op, "speed"))
            {
                if ((clip.clipCaps & ClipCaps.SpeedMultiplier) == 0) throw new Exception(clip.displayName + " 不支持 speed");
                double oldDur = clip.duration * clip.timeScale;
                clip.timeScale = D(op, "speed");
                if (!Has(op, "duration")) clip.duration = oldDur / clip.timeScale;
            }
            if (Has(op, "clip_in"))
            {
                if ((clip.clipCaps & ClipCaps.ClipIn) == 0) throw new Exception(clip.displayName + " 不支持 clip_in");
                clip.clipIn = D(op, "clip_in");
            }
            if (Has(op, "duration")) clip.duration = Math.Max(1e-3, D(op, "duration"));
            if (Has(op, "name")) clip.displayName = Str(op, "name");
            if (Has(op, "ease_in") || Has(op, "ease_out"))
            {
                if ((clip.clipCaps & ClipCaps.Blending) == 0) throw new Exception(clip.displayName + " 不支持 ease（只有动画 / 音频等可混合片段可以）");
                if (Has(op, "ease_in")) clip.easeInDuration = D(op, "ease_in");
                if (Has(op, "ease_out")) clip.easeOutDuration = D(op, "ease_out");
            }
            if (clip.asset is AnimationPlayableAsset apa)
            {
                if (Has(op, "loop") || Has(op, "position") || Has(op, "rotation")) UndoExtensions.RegisterPlayableAsset(apa, Label);
                if (Has(op, "loop")) apa.loop = op["loop"] is bool b ? (b ? AnimationPlayableAsset.LoopMode.On : AnimationPlayableAsset.LoopMode.Off)
                    : ParseEnum<AnimationPlayableAsset.LoopMode>(Str(op, "loop"), "loop");
                if (Has(op, "position") && TryVec3(op["position"], out var p)) apa.position = p;
                if (Has(op, "rotation") && TryVec3(op["rotation"], out var r)) apa.eulerAngles = r;
            }
            if (clip.asset is ControlPlayableAsset cp)
            {
                UndoExtensions.RegisterPlayableAsset(cp, Label);
                if (Has(op, "source"))
                {
                    var go = Find(Str(op, "source")) ?? throw new Exception("找不到对象 " + Str(op, "source"));
                    var dir = ctx.Dir;
                    if (PropertyName.IsNullOrEmpty(cp.sourceGameObject.exposedName))
                        cp.sourceGameObject.exposedName = GUID.Generate().ToString();
                    Undo.RecordObject(dir, Label);
                    dir.SetReferenceValue(cp.sourceGameObject.exposedName, go);
                    if (created && !Has(op, "name")) clip.displayName = go.name;
                }
                if (Has(op, "prefab"))
                {
                    cp.prefabGameObject = AssetDatabase.LoadAssetAtPath<GameObject>(Str(op, "prefab")) ?? throw new Exception("不是预制体：" + Str(op, "prefab"));
                    if (created && !Has(op, "name")) clip.displayName = cp.prefabGameObject.name;
                }
                if (Has(op, "active")) cp.active = Bool(op, "active");
                if (Has(op, "post_playback")) cp.postPlayback = ParseEnum<ActivationControlPlayable.PostPlaybackState>(Str(op, "post_playback"), "post_playback");
                if (Has(op, "update_director")) cp.updateDirector = Bool(op, "update_director");
                if (Has(op, "update_particle")) cp.updateParticle = Bool(op, "update_particle");
                EditorUtility.SetDirty(cp);
            }
            if (clip.GetParentTrack() != null) EditorUtility.SetDirty(clip.GetParentTrack());
        }

        static SignalAsset LoadOrCreateSignal(string path)
        {
            var s = AssetDatabase.LoadAssetAtPath<SignalAsset>(path);
            if (s != null) return s;
            if (!path.StartsWith("Assets/") || !path.EndsWith(".signal", StringComparison.OrdinalIgnoreCase)) throw new Exception("signal 要是 Assets/…/X.signal（不存在会新建）");
            EnsureFolder(path);
            s = ScriptableObject.CreateInstance<SignalAsset>();
            AssetDatabase.CreateAsset(s, path);
            return s;
        }

        static TrackAsset MarkerTrackOf(TimelineAsset tl, string spec)
        {
            if (spec.Length == 0 || Norm(spec) == "markers")
            {
                if (tl.markerTrack == null) tl.CreateMarkerTrack();
                return tl.markerTrack;
            }
            return FindTrack(tl, spec);
        }

        static Dictionary<string, object> AddMarker(Ctx ctx, Dictionary<string, object> op)
        {
            var tl = ctx.T;
            var track = MarkerTrackOf(tl, Str(op, "track"));
            var signal = LoadOrCreateSignal(Str(op, "signal"));
            var m = track.CreateMarker<SignalEmitter>(D(op, "time"));
            m.asset = signal;
            if (Has(op, "emit_once")) m.emitOnce = Bool(op, "emit_once");
            if (Has(op, "retroactive")) m.retroactive = Bool(op, "retroactive");
            if (Has(op, "name")) m.name = Str(op, "name");
            EditorUtility.SetDirty(m);
            var d = new Dictionary<string, object> { ["marker"] = Math.Round(m.time, 4), ["signal"] = AssetDatabase.GetAssetPath(signal), ["track"] = track == tl.markerTrack ? "Markers" : track.name };
            var bound = ctx.Director != null && track is SignalTrack ? ctx.Director.GetGenericBinding(track) as SignalReceiver : null;
            if (track is SignalTrack && bound == null) d["note"] = "信号轨道还没绑定 SignalReceiver（bind 会自动加）；收到信号后做什么要在 SignalReceiver 上配 reaction";
            return d;
        }

        static Dictionary<string, object> RemoveMarker(Ctx ctx, Dictionary<string, object> op)
        {
            var tl = ctx.T;
            var track = MarkerTrackOf(tl, Str(op, "track"));
            var markers = track.GetMarkers().OrderBy(x => x.time).ToList();
            IMarker m;
            if (Has(op, "index"))
            {
                int i = Int(op, "index");
                m = i >= 0 && i < markers.Count ? markers[i] : throw new Exception("没有第 " + i + " 个标记（共 " + markers.Count + " 个）");
            }
            else
            {
                double t = D(op, "time");
                m = markers.FirstOrDefault(x => Math.Abs(x.time - t) < 1e-3) ?? throw new Exception("时间 " + t + " 没有标记");
            }
            track.DeleteMarker(m);
            return new Dictionary<string, object> { ["removed"] = Math.Round(m.time, 4) };
        }

        // ─────────────────────────── describe ───────────────────────────

        static (TimelineAsset, PlayableDirector, string) Resolve(Dictionary<string, object> a)
        {
            PlayableDirector dir = null;
            if (Has(a, "director"))
            {
                var go = Find(Str(a, "director"));
                if (go == null) return (null, null, "找不到对象 " + Str(a, "director"));
                dir = go.GetComponent<PlayableDirector>();
                if (dir == null) return (null, null, PathOf(go) + " 上没有 PlayableDirector");
            }
            TimelineAsset tl = Has(a, "timeline") ? AssetDatabase.LoadAssetAtPath<TimelineAsset>(Str(a, "timeline")) : dir != null ? dir.playableAsset as TimelineAsset : null;
            if (tl == null) return (null, dir, "没有时间线（给 timeline=Assets/…/X.playable 或带 PlayableDirector 的 director）");
            return (tl, dir, null);
        }

        static object Describe(Dictionary<string, object> a)
        {
            var (tl, dir, err) = Resolve(a);
            if (err != null) return Err(err);
            return Ok(DescribeTimeline(tl, dir));
        }

        static object ClipInfo(PlayableDirector dir, TimelineClip c, int index)
        {
            var d = new Dictionary<string, object>
            {
                ["index"] = index, ["name"] = c.displayName, ["start"] = Math.Round(c.start, 4), ["end"] = Math.Round(c.end, 4), ["duration"] = Math.Round(c.duration, 4),
            };
            if (c.clipIn != 0) d["clip_in"] = Math.Round(c.clipIn, 4);
            if (Math.Abs(c.timeScale - 1) > 1e-6) d["speed"] = Math.Round(c.timeScale, 4);
            if (c.easeInDuration > 0) d["ease_in"] = Math.Round(c.easeInDuration, 4);
            if (c.easeOutDuration > 0) d["ease_out"] = Math.Round(c.easeOutDuration, 4);
            if (c.hasBlendIn) d["blend_in"] = Math.Round(c.blendInDuration, 4);
            if (c.hasBlendOut) d["blend_out"] = Math.Round(c.blendOutDuration, 4);
            switch (c.asset)
            {
                case AnimationPlayableAsset ap:
                    d["clip"] = AssetSpec(ap.clip);
                    if (ap.loop != AnimationPlayableAsset.LoopMode.UseSourceAsset) d["loop"] = ap.loop.ToString();
                    break;
                case AudioPlayableAsset au:
                    d["clip"] = AssetSpec(au.clip);
                    break;
                case ControlPlayableAsset cp:
                    if (dir != null)
                    {
                        var src = dir.GetReferenceValue(cp.sourceGameObject.exposedName, out bool valid) as GameObject;
                        d["source"] = valid && src != null ? PathOf(src) : null;
                    }
                    if (cp.prefabGameObject != null) d["prefab"] = AssetDatabase.GetAssetPath(cp.prefabGameObject);
                    if (!cp.active) d["active"] = false;
                    break;
            }
            return d;
        }

        static Dictionary<string, object> DescribeTimeline(TimelineAsset tl, PlayableDirector dir)
        {
            var tracks = new List<object>();
            int idx = 0;
            foreach (var (t, path) in AllTracks(tl))
            {
                var td = new Dictionary<string, object> { ["index"] = idx++, ["path"] = path, ["type"] = t.GetType().Name };
                if (t.muted) td["muted"] = true;
                if (t.locked) td["locked"] = true;
                var bt = BindingType(t);
                if (bt != null && dir != null)
                {
                    var b = dir.GetGenericBinding(t);
                    td["binding"] = b == null ? "(unbound, needs " + bt.Name + ")" : b is Component bc ? PathOf(bc.gameObject) + " (" + bc.GetType().Name + ")" : b is GameObject bg ? PathOf(bg) : b.name;
                }
                if (t is ActivationTrack at) td["post_playback"] = at.postPlaybackState.ToString();
                if (t is AnimationTrack an && an.trackOffset != TrackOffset.Auto) td["track_offset"] = an.trackOffset.ToString();
                var clips = t.GetClips().ToList();
                if (clips.Count > 0) td["clips"] = clips.Select((c, i) => ClipInfo(dir, c, i)).ToList();
                var markers = t.GetMarkers().OrderBy(m => m.time).ToList();
                if (markers.Count > 0) td["markers"] = markers.Select(MarkerInfo).ToList();
                tracks.Add(td);
            }
            var d = new Dictionary<string, object>
            {
                ["timeline"] = AssetDatabase.GetAssetPath(tl), ["duration"] = Math.Round(tl.duration, 4), ["duration_mode"] = tl.durationMode.ToString(),
                ["frame_rate"] = tl.editorSettings.frameRate, ["tracks"] = tracks,
            };
            if (tl.markerTrack != null && tl.markerTrack.GetMarkers().Any()) d["timeline_markers"] = tl.markerTrack.GetMarkers().OrderBy(m => m.time).Select(MarkerInfo).ToList();
            if (dir != null)
                d["director"] = new Dictionary<string, object>
                {
                    ["object"] = PathOf(dir.gameObject), ["wrap_mode"] = dir.extrapolationMode.ToString(), ["play_on_awake"] = dir.playOnAwake,
                    ["initial_time"] = Math.Round(dir.initialTime, 4), ["update_mode"] = dir.timeUpdateMode.ToString(), ["time"] = Math.Round(dir.time, 4),
                    ["playing"] = dir.state == PlayState.Playing, ["timeline_asset"] = dir.playableAsset == tl,
                };
            return d;
        }

        static object MarkerInfo(IMarker m)
        {
            var d = new Dictionary<string, object> { ["time"] = Math.Round(m.time, 4), ["type"] = m.GetType().Name };
            if (m is SignalEmitter se)
            {
                d["signal"] = se.asset != null ? AssetDatabase.GetAssetPath(se.asset) : null;
                d["emit_once"] = se.emitOnce;
                d["retroactive"] = se.retroactive;
            }
            return d;
        }

        // ─────────────────────────── preview ───────────────────────────

        static AnimationModeDriver driver;
        static readonly List<PlayableDirector> previewed = new List<PlayableDirector>();
        static readonly List<SkinnedMeshRenderer> forced = new List<SkinnedMeshRenderer>();
        const string PreviewKey = "HoudiniAgent.TimelinePreview";

        static AnimationModeDriver Driver()
        {
            if (driver == null)
            {
                driver = ScriptableObject.CreateInstance<AnimationModeDriver>();
                driver.name = "Houdini Agent timeline preview";
                driver.hideFlags = HideFlags.HideAndDontSave;
            }
            return driver;
        }

        static bool StopPreview()
        {
            bool was = false;
            foreach (var d in previewed)
                if (d != null && d.playableGraph.IsValid() && !EditorApplication.isPlaying)
                    d.Stop();
            previewed.Clear();
            foreach (var s in forced)
                if (s != null) s.forceMatrixRecalculationPerRender = false;
            forced.Clear();
            if (driver != null && AnimationMode.InAnimationMode(driver))
            {
                AnimationMode.StopAnimationMode(driver);
                was = true;
            }
            else if (SessionState.GetBool(PreviewKey, false) && AnimationMode.InAnimationMode())
            {
                AnimationMode.StopAnimationMode();
                was = true;
            }
            SessionState.SetBool(PreviewKey, false);
            if (was) SceneView.RepaintAll();
            return was;
        }

        static object Preview(Dictionary<string, object> a)
        {
            if (Str(a, "action") == "stop") return Ok(new Dictionary<string, object> { ["stopped"] = StopPreview() });
            if (EditorApplication.isPlaying) return Err("Play 模式里 Timeline 由游戏自己播放；预览只在编辑模式用");
            var (tl, dir, err) = Resolve(a);
            if (err != null) return Err(err);
            if (dir == null) return Err("预览要 director（带 PlayableDirector 的对象）");
            if (dir.playableAsset != tl) return Err("这个 director 播的不是 " + AssetDatabase.GetAssetPath(tl));
            double t = Has(a, "frame") ? Num(a, "frame") / tl.editorSettings.frameRate : Num(a, "time");
            if (AnimationMode.InAnimationMode() && !AnimationMode.InAnimationMode(Driver()))
                return Err("AnimationMode 被占用（动画窗口 / Timeline 窗口在预览，或 unity_animation_sample 在采样）；先结束那边的预览");
            if (!AnimationMode.InAnimationMode(Driver()))
            {
                AnimationMode.StartAnimationMode(Driver());
                SessionState.SetBool(PreviewKey, true);
            }
            foreach (var (track, _) in AllTracks(tl))
            {
                var go = BoundObject(dir, track);
                if (go == null || !(track is AnimationTrack)) continue;
                foreach (var smr in go.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                    if (!smr.forceMatrixRecalculationPerRender)
                    {
                        smr.forceMatrixRecalculationPerRender = true;
                        forced.Add(smr);
                    }
            }
            if (!dir.playableGraph.IsValid()) dir.RebuildGraph();
            var warnings = new List<string>();
            // like the Timeline window: record what the tracks drive, then evaluate the director directly (no
            // Begin/EndSampling: EndSampling resets recorded properties to their recorded values)
            {
                if (!previewed.Contains(dir))
                {
                    // record everything the tracks drive, so stopping the preview restores the scene
                    var collector = new Collector();
                    foreach (var (track, _) in AllTracks(tl))
                    {
                        if (track.muted || track.parent is AnimationTrack) continue;
                        var go = BoundObject(dir, track);
                        if (track is AnimationTrack an)
                        {
                            // AnimationTrack.GatherProperties needs the Timeline window's internal preview driver:
                            // record the whole bound hierarchy and the clips' other properties ourselves
                            if (go == null) continue;
                            collector.AddHierarchy(go);
                            var clips = an.GetClips().Select(c => (c.asset as AnimationPlayableAsset)?.clip)
                                .Concat(an.GetChildTracks().SelectMany(ct => ct.GetClips()).Select(c => (c.asset as AnimationPlayableAsset)?.clip))
                                .Where(c => c != null);
                            foreach (var clip in clips) collector.AddObjectBindings(go, clip);
                            continue;
                        }
                        collector.PushActiveGameObject(go);
                        try
                        {
                            track.GatherProperties(dir, collector);
                        }
                        catch (Exception e)
                        {
                            warnings.Add(track.name + ": " + e.Message);
                        }
                        collector.PopActiveGameObject();
                    }
                    previewed.Add(dir);
                }
            }
            dir.time = t;
            dir.Evaluate();
            SceneView.RepaintAll();
            var unbound = AllTracks(tl).Where(x => BindingType(x.track) != null && dir.GetGenericBinding(x.track) == null && !(x.track is GroupTrack)).Select(x => x.path).ToList();
            var d = new Dictionary<string, object>
            {
                ["director"] = PathOf(dir.gameObject), ["time"] = Math.Round(t, 4), ["frame"] = Math.Round(t * tl.editorSettings.frameRate, 2), ["duration"] = Math.Round(tl.duration, 4),
                ["note"] = "预览中（不改场景数据）。看图用 unity_capture_view；结束用 action='stop'（保存场景、进 Play、再编辑时间线时也会自动结束）",
            };
            if (unbound.Count > 0) d["unbound_tracks"] = unbound;
            if (warnings.Count > 0) d["warnings"] = warnings;
            return Ok(d);
        }

        static GameObject BoundObject(PlayableDirector dir, TrackAsset t)
        {
            var b = dir.GetGenericBinding(t);
            return b is GameObject g ? g : b is Component c ? c.gameObject : null;
        }

        /// IPropertyCollector that records the current value of every property a track will drive with
        /// AnimationMode, so StopAnimationMode restores it (the Timeline window's own collector is internal).
        class Collector : IPropertyCollector
        {
            readonly Stack<GameObject> stack = new Stack<GameObject>();
            readonly HashSet<string> seen = new HashSet<string>();

            public void PushActiveGameObject(GameObject go) => stack.Push(go);
            public void PopActiveGameObject() => stack.Pop();
            GameObject Top => stack.Count > 0 ? stack.Peek() : null;

            public void AddFromClip(AnimationClip clip) => AddFromClip(Top, clip);
            public void AddFromClips(IEnumerable<AnimationClip> clips) => AddFromClips(Top, clips);
            public void AddFromName<T>(string name) where T : Component => AddFromName<T>(Top, name);
            public void AddFromName(string name) => AddFromName(Top, name);

            static readonly string[] TransformProps = { "m_LocalPosition.x", "m_LocalPosition.y", "m_LocalPosition.z", "m_LocalRotation.x",
                "m_LocalRotation.y", "m_LocalRotation.z", "m_LocalRotation.w", "m_LocalScale.x", "m_LocalScale.y", "m_LocalScale.z" };

            /// Every transform under root (what an Animator can write, humanoid or generic).
            public void AddHierarchy(GameObject root)
            {
                if (!seen.Add(root.GetInstanceID() + "|hierarchy")) return;
                foreach (var t in root.GetComponentsInChildren<Transform>(true))
                {
                    string rel = AnimationUtility.CalculateTransformPath(t, root.transform);
                    var p = t.localPosition;
                    var q = t.localRotation;
                    var sc = t.localScale;
                    float[] values = { p.x, p.y, p.z, q.x, q.y, q.z, q.w, sc.x, sc.y, sc.z };
                    for (int i = 0; i < TransformProps.Length; i++)
                        AnimationMode.AddPropertyModification(EditorCurveBinding.FloatCurve(rel, typeof(Transform), TransformProps[i]),
                            new PropertyModification { target = t, propertyPath = TransformProps[i], value = values[i].ToString(CultureInfo.InvariantCulture) }, true);
                }
            }

            /// Non-transform properties a clip animates (m_IsActive, light intensity, material values…).
            public void AddObjectBindings(GameObject root, AnimationClip clip)
            {
                foreach (var b in AnimationUtility.GetCurveBindings(clip))
                {
                    if (b.type == typeof(Transform) || b.type == typeof(Animator)) continue;
                    var target = AnimationUtility.GetAnimatedObject(root, b);
                    if (target != null) Record(target, b.propertyName);
                }
            }

            public void AddFromClip(GameObject go, AnimationClip clip)
            {
                if (go == null || clip == null) return;
                foreach (var b in AnimationUtility.GetCurveBindings(clip))
                    AnimationMode.AddEditorCurveBinding(go, b);
            }

            public void AddFromClips(GameObject go, IEnumerable<AnimationClip> clips)
            {
                foreach (var c in clips) AddFromClip(go, c);
            }

            public void AddFromName<T>(GameObject go, string name) where T : Component
            {
                if (go != null) Record(go.GetComponent<T>(), name);
            }

            public void AddFromName(GameObject go, string name)
            {
                if (go != null) Record(go, name);
            }

            public void AddFromName(Component component, string name) => Record(component, name);

            public void AddFromComponent(GameObject go, Component component)
            {
                if (component == null) return;
                var so = new SerializedObject(component);
                var it = so.GetIterator();
                while (it.NextVisible(true))
                    if (!it.hasVisibleChildren) Record(component, it.propertyPath);
            }

            public void AddObjectProperties(Object obj, AnimationClip clip)
            {
                if (obj == null || clip == null) return;
                foreach (var b in AnimationUtility.GetCurveBindings(clip)) Record(obj, b.propertyName);
            }

            void Record(Object target, string path)
            {
                if (target == null || string.IsNullOrEmpty(path) || path == "m_Script") return;
                if (!seen.Add(target.GetInstanceID() + "|" + path)) return;
                var so = new SerializedObject(target);
                var p = so.FindProperty(path);
                if (p == null) return;
                var end = p.GetEndProperty();
                var it = p.Copy();
                bool first = true;
                while (first || (it.Next(true) && !SerializedProperty.EqualContents(it, end)))
                {
                    first = false;
                    string v;
                    switch (it.propertyType)
                    {
                        case SerializedPropertyType.Float: v = it.floatValue.ToString(CultureInfo.InvariantCulture); break;
                        case SerializedPropertyType.Integer:
                        case SerializedPropertyType.Enum:
                        case SerializedPropertyType.LayerMask: v = it.intValue.ToString(CultureInfo.InvariantCulture); break;
                        case SerializedPropertyType.Boolean: v = it.boolValue ? "1" : "0"; break;
                        default: continue;
                    }
                    var binding = EditorCurveBinding.FloatCurve("", target is GameObject ? typeof(GameObject) : target.GetType(), it.propertyPath);
                    AnimationMode.AddPropertyModification(binding, new PropertyModification { target = target, propertyPath = it.propertyPath, value = v }, true);
                }
            }
        }
    }
}
