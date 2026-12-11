// unity_animator_edit / unity_animator_describe: author AnimatorControllers (layers, parameters, states, sub-state
// machines, blend trees, transitions, avatar masks) with UnityEditor.Animations and assign them to Animators.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using UnityEditor;
using UnityEditor.Animations;
using UnityEditor.SceneManagement;
using UnityEngine;
using static HoudiniAgent.Unity.Tools;
using static HoudiniAgent.Unity.AnimUtil;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    static class AnimatorTools
    {
        static AnimatorTools()
        {
            Tools.Register("animator_edit", Edit);
            Tools.Register("animator_describe", Describe);
        }

        const string Label = "Houdini Agent animator";

        // ─────────────────────────── edit ───────────────────────────

        static object Edit(Dictionary<string, object> a)
        {
            string path = Str(a, "controller");
            if (!path.StartsWith("Assets/") || !path.EndsWith(".controller", StringComparison.OrdinalIgnoreCase))
                return Err("controller 要是 Assets/…/X.controller");
            List<Dictionary<string, object>> ops;
            try
            {
                ops = Ops(a);
            }
            catch (Exception e)
            {
                return Err(e.Message);
            }
            var ctx = new Ctx { Path = path, Controller = AssetDatabase.LoadAssetAtPath<AnimatorController>(path) };
            var (results, failed) = RunOps(Label, ops, Bool(a, "stop_on_error"), (name, op) => RunOp(ctx, name, op));
            if (ctx.Controller != null)
            {
                EditorUtility.SetDirty(ctx.Controller);
                AssetDatabase.SaveAssetIfDirty(ctx.Controller);
            }
            var d = new Dictionary<string, object> { ["controller"] = path, ["results"] = results, ["failed"] = failed };
            if (ctx.Controller != null) d["summary"] = Summary(ctx.Controller);
            return Ok(d);
        }

        class Ctx
        {
            public string Path;
            public AnimatorController Controller;
            public AnimatorController C => Controller != null ? Controller : throw new Exception("控制器 " + Path + " 不存在，先 {op:'create'}");
        }

        static Dictionary<string, object> RunOp(Ctx ctx, string name, Dictionary<string, object> op)
        {
            switch (name)
            {
                case "create": return Create(ctx, op);
                case "add_layer": return AddLayer(ctx.C, op);
                case "modify_layer": return ModifyLayer(ctx.C, op);
                case "remove_layer": return RemoveLayer(ctx.C, op);
                case "add_parameter": return AddParameter(ctx.C, op);
                case "remove_parameter": return RemoveParameter(ctx.C, op);
                case "add_state": return AddState(ctx.C, op);
                case "modify_state": return ModifyState(ctx.C, op);
                case "remove_state": return RemoveState(ctx.C, op);
                case "add_state_machine": return AddStateMachine(ctx.C, op);
                case "remove_state_machine": return RemoveStateMachine(ctx.C, op);
                case "add_transition": return AddTransition(ctx.C, op);
                case "modify_transition": return ModifyTransition(ctx.C, op);
                case "remove_transition": return RemoveTransition(ctx.C, op);
                case "set_default_state": return SetDefault(ctx.C, op);
                case "assign": return Assign(ctx.C, op);
                case "create_avatar_mask": return CreateMask(op);
                case "describe": return DescribeController(ctx.C, Bool(op, "include_positions"));
                default:
                    throw new Exception("未知 op：" + name + "。可选 create / add_layer / modify_layer / remove_layer / add_parameter / remove_parameter / " +
                                        "add_state / modify_state / remove_state / add_state_machine / remove_state_machine / add_transition / " +
                                        "modify_transition / remove_transition / set_default_state / assign / create_avatar_mask / describe");
            }
        }

        static Dictionary<string, object> Create(Ctx ctx, Dictionary<string, object> op)
        {
            if (ctx.Controller != null) return new Dictionary<string, object> { ["existed"] = true };
            EnsureFolder(ctx.Path);
            ctx.Controller = AnimatorController.CreateAnimatorControllerAtPath(ctx.Path);
            if (ctx.Controller == null) throw new Exception("创建失败：" + ctx.Path);
            if (Has(op, "base_layer_name"))
            {
                var layers = ctx.Controller.layers;
                layers[0].name = Str(op, "base_layer_name");
                ctx.Controller.layers = layers;
            }
            return new Dictionary<string, object> { ["created"] = ctx.Path };
        }

        // ─────────────────────────── layers ───────────────────────────

        static int LayerIndex(AnimatorController c, Dictionary<string, object> op, string key = "layer")
        {
            if (!Has(op, key)) return 0;
            object v = op[key];
            var layers = c.layers;
            if (v is long || v is double || v is int)
            {
                int i = Convert.ToInt32(v);
                if (i < 0 || i >= layers.Length) throw new Exception("没有第 " + i + " 层（共 " + layers.Length + " 层）");
                return i;
            }
            string n = Convert.ToString(v);
            int idx = Array.FindIndex(layers, l => l.name == n);
            if (idx < 0) throw new Exception("没有层 " + n + "。现有：" + string.Join(", ", layers.Select(l => l.name)));
            return idx;
        }

        static void ApplyLayer(AnimatorController c, AnimatorControllerLayer l, Dictionary<string, object> op)
        {
            if (Has(op, "weight")) l.defaultWeight = Fl(op, "weight");
            if (Has(op, "blending")) l.blendingMode = ParseEnum<AnimatorLayerBlendingMode>(Str(op, "blending"), "blending");
            if (op.ContainsKey("mask"))
            {
                string m = Str(op, "mask");
                if (m.Length == 0) l.avatarMask = null;
                else l.avatarMask = AssetDatabase.LoadAssetAtPath<AvatarMask>(m) ?? throw new Exception("不是 AvatarMask 资产：" + m);
            }
            if (Has(op, "ik_pass")) l.iKPass = Bool(op, "ik_pass");
            if (op.ContainsKey("synced_layer"))
            {
                if (op["synced_layer"] == null) l.syncedLayerIndex = -1;
                else l.syncedLayerIndex = LayerIndex(c, op, "synced_layer");
            }
            if (Has(op, "sync_timing")) l.syncedLayerAffectsTiming = Bool(op, "sync_timing");
        }

        static Dictionary<string, object> AddLayer(AnimatorController c, Dictionary<string, object> op)
        {
            string n = Str(op, "name");
            if (n.Length == 0) throw new Exception("add_layer 要 name");
            if (c.layers.Any(l => l.name == n)) throw new Exception("已有层 " + n + "（改属性用 modify_layer）");
            c.AddLayer(n);
            var layers = c.layers;
            var layer = layers[layers.Length - 1];
            if (!Has(op, "weight")) layer.defaultWeight = 1f;
            ApplyLayer(c, layer, op);
            Undo.RecordObject(c, Label);
            c.layers = layers;
            return new Dictionary<string, object> { ["layer"] = layer.name, ["index"] = layers.Length - 1 };
        }

        static Dictionary<string, object> ModifyLayer(AnimatorController c, Dictionary<string, object> op)
        {
            int i = LayerIndex(c, op);
            var layers = c.layers;
            if (Has(op, "name"))
            {
                string n = Str(op, "name");
                if (layers.Where((l, k) => k != i).Any(l => l.name == n)) throw new Exception("已有层 " + n);
                layers[i].name = n;
            }
            ApplyLayer(c, layers[i], op);
            Undo.RecordObject(c, Label);
            c.layers = layers;
            return new Dictionary<string, object> { ["layer"] = layers[i].name, ["index"] = i };
        }

        static Dictionary<string, object> RemoveLayer(AnimatorController c, Dictionary<string, object> op)
        {
            int i = LayerIndex(c, op);
            if (c.layers.Length == 1) throw new Exception("不能删掉唯一的一层");
            string n = c.layers[i].name;
            var sm = c.layers[i].stateMachine;
            c.RemoveLayer(i);
            // RemoveLayer leaves the state machine of a synced layer in the asset
            if (sm != null && AssetDatabase.GetAssetPath(sm) == AssetDatabase.GetAssetPath(c) && c.layers.All(l => l.stateMachine != sm)) DestroyMachine(c, sm);
            return new Dictionary<string, object> { ["removed"] = n };
        }

        // ─────────────────────────── parameters ───────────────────────────

        static Dictionary<string, object> AddParameter(AnimatorController c, Dictionary<string, object> op)
        {
            string n = Str(op, "name");
            if (n.Length == 0) throw new Exception("add_parameter 要 name");
            var type = ParseEnum<AnimatorControllerParameterType>(Str(op, "type", "float"), "type");
            bool existed = c.parameters.Any(p => p.name == n);
            if (!existed) c.AddParameter(n, type);
            var ps = c.parameters;
            var par = ps.First(p => p.name == n);
            par.type = type;
            if (Has(op, "default"))
            {
                object v = op["default"];
                switch (type)
                {
                    case AnimatorControllerParameterType.Float: par.defaultFloat = F(v); break;
                    case AnimatorControllerParameterType.Int: par.defaultInt = Convert.ToInt32(v); break;
                    default: par.defaultBool = Convert.ToBoolean(v); break;
                }
            }
            Undo.RecordObject(c, Label);
            c.parameters = ps;
            return new Dictionary<string, object> { ["parameter"] = n, ["type"] = type.ToString(), ["existed"] = existed };
        }

        static Dictionary<string, object> RemoveParameter(AnimatorController c, Dictionary<string, object> op)
        {
            string n = Str(op, "name");
            int i = Array.FindIndex(c.parameters, p => p.name == n);
            if (i < 0) throw new Exception("没有参数 " + n);
            c.RemoveParameter(i);
            return new Dictionary<string, object> { ["removed"] = n };
        }

        static AnimatorControllerParameter EnsureParam(AnimatorController c, string n, List<string> added)
        {
            var p = c.parameters.FirstOrDefault(x => x.name == n);
            if (p != null) return p;
            c.AddParameter(n, AnimatorControllerParameterType.Float);
            added.Add(n);
            return c.parameters.First(x => x.name == n);
        }

        // ─────────────────────────── state machines / states ───────────────────────────

        static AnimatorStateMachine Machine(AnimatorController c, Dictionary<string, object> op, int layer)
        {
            var sm = c.layers[layer].stateMachine;
            string mp = Str(op, "machine").Trim('/');
            if (mp.Length == 0) return sm;
            foreach (string part in mp.Split('/'))
            {
                var next = sm.stateMachines.Select(x => x.stateMachine).FirstOrDefault(x => x.name == part);
                sm = next ?? throw new Exception("没有子状态机 " + part + "（在 " + sm.name + " 里）");
            }
            return sm;
        }

        static IEnumerable<(AnimatorState state, AnimatorStateMachine owner, string path)> AllStates(AnimatorStateMachine sm, string prefix = "")
        {
            foreach (var cs in sm.states) yield return (cs.state, sm, prefix + cs.state.name);
            foreach (var csm in sm.stateMachines)
            foreach (var x in AllStates(csm.stateMachine, prefix + csm.stateMachine.name + "/"))
                yield return x;
        }

        /// "Idle" (searched in the whole layer) or "Sub/Inner/Idle" (relative to the layer root).
        static (AnimatorState state, AnimatorStateMachine owner) FindState(AnimatorController c, int layer, string spec, bool required = true)
        {
            var root = c.layers[layer].stateMachine;
            spec = (spec ?? "").Trim('/');
            var all = AllStates(root).ToList();
            var hit = spec.Contains("/") ? all.FirstOrDefault(x => x.path == spec) : all.FirstOrDefault(x => x.state.name == spec);
            if (hit.state == null && required)
                throw new Exception("层 " + c.layers[layer].name + " 里没有状态 " + spec + "。现有：" + string.Join(", ", all.Select(x => x.path).Take(40)));
            return (hit.state, hit.owner);
        }

        static AnimatorStateMachine FindMachine(AnimatorStateMachine sm, string name)
        {
            foreach (var x in sm.stateMachines)
            {
                if (x.stateMachine.name == name) return x.stateMachine;
                var deeper = FindMachine(x.stateMachine, name);
                if (deeper != null) return deeper;
            }
            return null;
        }

        static Dictionary<string, object> AddState(AnimatorController c, Dictionary<string, object> op)
        {
            int layer = LayerIndex(c, op);
            var sm = Machine(c, op, layer);
            string n = Str(op, "name");
            if (n.Length == 0) throw new Exception("add_state 要 name");
            if (sm.states.Any(s => s.state.name == n)) throw new Exception("这个状态机里已有状态 " + n + "（改用 modify_state）");
            CheckMotion(op);
            var st = Has(op, "position") ? sm.AddState(n, (Vector3)Vec2(op["position"])) : sm.AddState(n);
            var res = new Dictionary<string, object> { ["state"] = n, ["layer"] = c.layers[layer].name };
            try
            {
                ApplyState(c, sm, st, op, res);
            }
            catch
            {
                sm.RemoveState(st);
                throw;
            }
            return res;
        }

        static Dictionary<string, object> ModifyState(AnimatorController c, Dictionary<string, object> op)
        {
            int layer = LayerIndex(c, op);
            var (st, owner) = FindState(c, layer, Str(op, "name"));
            CheckMotion(op);
            var res = new Dictionary<string, object> { ["state"] = st.name, ["layer"] = c.layers[layer].name };
            if (Has(op, "new_name"))
            {
                string nn = Str(op, "new_name");
                if (owner.states.Any(s => s.state != st && s.state.name == nn)) throw new Exception("已有状态 " + nn);
                Undo.RecordObject(st, Label);
                st.name = nn;
                res["state"] = nn;
            }
            ApplyState(c, owner, st, op, res);
            return res;
        }

        static void ApplyState(AnimatorController c, AnimatorStateMachine owner, AnimatorState st, Dictionary<string, object> op, Dictionary<string, object> res)
        {
            var addedParams = new List<string>();
            if (Has(op, "blend_tree"))
            {
                var spec = Dict(op, "blend_tree") ?? throw new Exception("blend_tree 要是对象 {type, parameter, children}");
                var old = st.motion as BlendTree;
                var tree = BuildTree(c, spec, st.name, addedParams);
                Undo.RecordObject(st, Label);
                st.motion = tree;
                if (old != null) DestroyTree(c, old);
                res["blend_tree"] = TreeInfo(tree, 2);
            }
            else if (op.ContainsKey("motion"))
            {
                Undo.RecordObject(st, Label);
                var old = st.motion as BlendTree;
                st.motion = Str(op, "motion").Length == 0 ? null : LoadClip(Str(op, "motion"));
                if (old != null) DestroyTree(c, old);
                res["motion"] = ClipSpec(st.motion);
            }
            Undo.RecordObject(st, Label);
            if (Has(op, "speed")) st.speed = Fl(op, "speed");
            if (op.ContainsKey("speed_parameter")) SetParam(c, Str(op, "speed_parameter"), v => st.speedParameter = v, b => st.speedParameterActive = b, addedParams);
            if (Has(op, "mirror")) st.mirror = Bool(op, "mirror");
            if (op.ContainsKey("mirror_parameter")) SetParam(c, Str(op, "mirror_parameter"), v => st.mirrorParameter = v, b => st.mirrorParameterActive = b, null);
            if (Has(op, "cycle_offset")) st.cycleOffset = Fl(op, "cycle_offset");
            if (op.ContainsKey("cycle_offset_parameter")) SetParam(c, Str(op, "cycle_offset_parameter"), v => st.cycleOffsetParameter = v, b => st.cycleOffsetParameterActive = b, addedParams);
            if (op.ContainsKey("time_parameter")) SetParam(c, Str(op, "time_parameter"), v => st.timeParameter = v, b => st.timeParameterActive = b, addedParams);
            if (Has(op, "write_defaults")) st.writeDefaultValues = Bool(op, "write_defaults");
            if (Has(op, "foot_ik")) st.iKOnFeet = Bool(op, "foot_ik");
            if (op.ContainsKey("tag")) st.tag = Str(op, "tag");
            if (Has(op, "position") && Str(op, "op") == "modify_state")
            {
                var states = owner.states;
                int i = Array.FindIndex(states, s => s.state == st);
                states[i].position = Vec2(op["position"]);
                Undo.RecordObject(owner, Label);
                owner.states = states;
            }
            if (Bool(op, "default"))
            {
                Undo.RecordObject(owner, Label);
                owner.defaultState = st;
                res["default"] = true;
            }
            if (addedParams.Count > 0) res["added_parameters"] = addedParams;
        }

        static void SetParam(AnimatorController c, string name, Action<string> set, Action<bool> active, List<string> added)
        {
            if (name.Length == 0)
            {
                active(false);
                return;
            }
            var p = c.parameters.FirstOrDefault(x => x.name == name);
            if (p == null)
            {
                if (added == null) throw new Exception("没有参数 " + name + "（先 add_parameter，镜像参数要 bool）");
                EnsureParam(c, name, added);
            }
            set(name);
            active(true);
        }

        static Dictionary<string, object> RemoveState(AnimatorController c, Dictionary<string, object> op)
        {
            int layer = LayerIndex(c, op);
            var (st, owner) = FindState(c, layer, Str(op, "name"));
            var tree = st.motion as BlendTree;
            owner.RemoveState(st);
            if (tree != null) DestroyTree(c, tree);
            return new Dictionary<string, object> { ["removed"] = Str(op, "name") };
        }

        static Dictionary<string, object> AddStateMachine(AnimatorController c, Dictionary<string, object> op)
        {
            int layer = LayerIndex(c, op);
            var sm = Machine(c, op, layer);
            string n = Str(op, "name");
            if (n.Length == 0) throw new Exception("add_state_machine 要 name");
            if (sm.stateMachines.Any(x => x.stateMachine.name == n)) throw new Exception("已有子状态机 " + n);
            var sub = Has(op, "position") ? sm.AddStateMachine(n, (Vector3)Vec2(op["position"])) : sm.AddStateMachine(n);
            return new Dictionary<string, object> { ["state_machine"] = sub.name, ["path"] = (Str(op, "machine").Trim('/') + "/" + n).Trim('/') };
        }

        static Dictionary<string, object> RemoveStateMachine(AnimatorController c, Dictionary<string, object> op)
        {
            int layer = LayerIndex(c, op);
            var sm = Machine(c, op, layer);
            string n = Str(op, "name");
            var sub = sm.stateMachines.Select(x => x.stateMachine).FirstOrDefault(x => x.name == n) ?? throw new Exception("没有子状态机 " + n);
            foreach (var s in AllStates(sub).ToList())
                if (s.state.motion is BlendTree bt) DestroyTree(c, bt);
            sm.RemoveStateMachine(sub);
            return new Dictionary<string, object> { ["removed"] = n };
        }

        static void DestroyMachine(AnimatorController c, AnimatorStateMachine sm)
        {
            foreach (var csm in sm.stateMachines) DestroyMachine(c, csm.stateMachine);
            foreach (var cs in sm.states)
            {
                if (cs.state.motion is BlendTree bt) DestroyTree(c, bt);
                foreach (var t in cs.state.transitions) Undo.DestroyObjectImmediate(t);
                Undo.DestroyObjectImmediate(cs.state);
            }
            foreach (var t in sm.anyStateTransitions) Undo.DestroyObjectImmediate(t);
            foreach (var t in sm.entryTransitions) Undo.DestroyObjectImmediate(t);
            Undo.DestroyObjectImmediate(sm);
        }

        static Dictionary<string, object> SetDefault(AnimatorController c, Dictionary<string, object> op)
        {
            int layer = LayerIndex(c, op);
            var (st, owner) = FindState(c, layer, Str(op, "state", Str(op, "name")));
            Undo.RecordObject(owner, Label);
            owner.defaultState = st;
            return new Dictionary<string, object> { ["default_state"] = st.name, ["machine"] = owner.name };
        }

        // ─────────────────────────── blend trees ───────────────────────────

        /// Validates motion / blend_tree (clips exist, required fields) before anything is created.
        static void CheckMotion(Dictionary<string, object> op)
        {
            if (Has(op, "blend_tree")) CheckTree(Dict(op, "blend_tree") ?? throw new Exception("blend_tree 要是对象 {type, parameter, children}"));
            else if (Str(op, "motion").Length > 0) LoadClip(Str(op, "motion"));
        }

        static void CheckTree(Dictionary<string, object> spec)
        {
            string t = Norm(Str(spec, "type", "1d"));
            var ok = new[] { "1d", "simple1d", "simpledirectional2d", "2dsimpledirectional", "freeformdirectional2d", "2dfreeformdirectional",
                "freeformcartesian2d", "2dfreeformcartesian", "direct" };
            if (!ok.Contains(t)) throw new Exception("blend_tree.type 可选 1d / simple_directional_2d / freeform_directional_2d / freeform_cartesian_2d / direct");
            bool is1D = t == "1d" || t == "simple1d", direct = t == "direct", is2D = !is1D && !direct;
            if (!direct && Str(spec, "parameter").Length == 0) throw new Exception("blend_tree 要 parameter");
            if (is2D && Str(spec, "parameter_y").Length == 0) throw new Exception("2D blend_tree 要 parameter_y");
            if (!(spec.TryGetValue("children", out var cv) && cv is IList kids) || kids.Count == 0) throw new Exception("blend_tree 要 children 列表");
            foreach (var kid in kids)
            {
                var k = kid as Dictionary<string, object> ?? throw new Exception("children 每项要是对象 {motion, threshold | position}");
                if (Has(k, "blend_tree")) CheckTree(Dict(k, "blend_tree") ?? throw new Exception("嵌套 blend_tree 要是对象"));
                else LoadClip(Str(k, "motion"));
                if (is2D && !Has(k, "position")) throw new Exception("2D blend_tree 的每个 child 要 position [x, y]");
                if (is2D) Vec2(k["position"]);
                if (direct && Str(k, "direct_parameter").Length == 0) throw new Exception("direct blend_tree 的每个 child 要 direct_parameter");
            }
        }

        static BlendTree BuildTree(AnimatorController c, Dictionary<string, object> spec, string name, List<string> addedParams)
        {
            var tree = new BlendTree { name = Str(spec, "name", name), hideFlags = HideFlags.HideInHierarchy };
            AssetDatabase.AddObjectToAsset(tree, c);
            Undo.RegisterCreatedObjectUndo(tree, Label);
            string t = Norm(Str(spec, "type", "1d"));
            switch (t)
            {
                case "1d": case "simple1d": tree.blendType = BlendTreeType.Simple1D; break;
                case "simpledirectional2d": case "2dsimpledirectional": tree.blendType = BlendTreeType.SimpleDirectional2D; break;
                case "freeformdirectional2d": case "2dfreeformdirectional": tree.blendType = BlendTreeType.FreeformDirectional2D; break;
                case "freeformcartesian2d": case "2dfreeformcartesian": tree.blendType = BlendTreeType.FreeformCartesian2D; break;
                case "direct": tree.blendType = BlendTreeType.Direct; break;
                default: throw new Exception("blend_tree.type 可选 1d / simple_directional_2d / freeform_directional_2d / freeform_cartesian_2d / direct");
            }
            bool is2D = tree.blendType != BlendTreeType.Simple1D && tree.blendType != BlendTreeType.Direct;
            if (tree.blendType != BlendTreeType.Direct)
            {
                string px = Str(spec, "parameter");
                if (px.Length == 0) throw new Exception("blend_tree 要 parameter");
                EnsureParam(c, px, addedParams);
                tree.blendParameter = px;
                if (is2D)
                {
                    string py = Str(spec, "parameter_y");
                    if (py.Length == 0) throw new Exception("2D blend_tree 要 parameter_y");
                    EnsureParam(c, py, addedParams);
                    tree.blendParameterY = py;
                }
            }
            if (Has(spec, "normalized"))      // Direct trees: "Normalized Blend Values" (no public C# property)
            {
                var so = new SerializedObject(tree);
                so.FindProperty("m_NormalizedBlendValues").boolValue = Bool(spec, "normalized");
                so.ApplyModifiedPropertiesWithoutUndo();
            }
            if (!(spec.TryGetValue("children", out var cv) && cv is IList kids) || kids.Count == 0) throw new Exception("blend_tree 要 children 列表");
            var children = new ChildMotion[kids.Count];
            for (int i = 0; i < kids.Count; i++)
            {
                var k = kids[i] as Dictionary<string, object> ?? throw new Exception("children 每项要是对象 {motion, threshold | position}");
                var cm = new ChildMotion { timeScale = 1f, directBlendParameter = "Blend" };
                if (Has(k, "blend_tree")) cm.motion = BuildTree(c, Dict(k, "blend_tree"), tree.name + "_" + i, addedParams);
                else cm.motion = LoadClip(Str(k, "motion"));
                if (tree.blendType == BlendTreeType.Simple1D)
                {
                    if (Has(k, "threshold")) cm.threshold = Fl(k, "threshold");
                    else cm.threshold = i;      // thresholds 0, 1, 2… when not given
                }
                else if (is2D)
                {
                    if (!Has(k, "position")) throw new Exception("2D blend_tree 的每个 child 要 position [x, y]");
                    cm.position = Vec2(k["position"]);
                }
                else
                {
                    string dp = Str(k, "direct_parameter");
                    if (dp.Length == 0) throw new Exception("direct blend_tree 的每个 child 要 direct_parameter");
                    EnsureParam(c, dp, addedParams);
                    cm.directBlendParameter = dp;
                }
                if (Has(k, "time_scale")) cm.timeScale = Fl(k, "time_scale");
                if (Has(k, "mirror")) cm.mirror = Bool(k, "mirror");
                if (Has(k, "cycle_offset")) cm.cycleOffset = Fl(k, "cycle_offset");
                children[i] = cm;
            }
            tree.useAutomaticThresholds = false;
            tree.children = children;
            if (Has(spec, "min_threshold")) tree.minThreshold = Fl(spec, "min_threshold");
            if (Has(spec, "max_threshold")) tree.maxThreshold = Fl(spec, "max_threshold");
            return tree;
        }

        static void DestroyTree(AnimatorController c, BlendTree tree)
        {
            if (tree == null || AssetDatabase.GetAssetPath(tree) != AssetDatabase.GetAssetPath(c)) return;
            foreach (var ch in tree.children)
                if (ch.motion is BlendTree sub) DestroyTree(c, sub);
            Undo.DestroyObjectImmediate(tree);
        }

        static object TreeInfo(BlendTree t, int depth)
        {
            var d = new Dictionary<string, object> { ["name"] = t.name, ["type"] = t.blendType.ToString() };
            if (t.blendType != BlendTreeType.Direct) d["parameter"] = t.blendParameter;
            if (t.blendType != BlendTreeType.Simple1D && t.blendType != BlendTreeType.Direct) d["parameter_y"] = t.blendParameterY;
            d["children"] = t.children.Select(ch =>
            {
                var cd = new Dictionary<string, object>();
                if (ch.motion is BlendTree sub) cd["blend_tree"] = depth > 0 ? TreeInfo(sub, depth - 1) : sub.name;
                else cd["motion"] = ClipSpec(ch.motion);
                if (t.blendType == BlendTreeType.Simple1D) cd["threshold"] = R(ch.threshold);
                else if (t.blendType == BlendTreeType.Direct) cd["direct_parameter"] = ch.directBlendParameter;
                else cd["position"] = Value(ch.position, 0);
                if (Math.Abs(ch.timeScale - 1f) > 1e-4f) cd["time_scale"] = R(ch.timeScale);
                if (ch.mirror) cd["mirror"] = true;
                return (object)cd;
            }).ToList();
            return d;
        }

        // ─────────────────────────── transitions ───────────────────────────

        static bool IsAny(string s) => Norm(s) == "anystate" || Norm(s) == "any";
        static bool IsEntry(string s) => Norm(s) == "entry";
        static bool IsExit(string s) => Norm(s) == "exit";

        static AnimatorConditionMode Mode(string m, AnimatorControllerParameterType type)
        {
            switch ((m ?? "").Trim().ToLowerInvariant())
            {
                case "":
                    if (type == AnimatorControllerParameterType.Bool || type == AnimatorControllerParameterType.Trigger) return AnimatorConditionMode.If;
                    throw new Exception("float / int 参数的条件要写 mode（greater / less / equals / not_equal）");
                case "if": case "true": return AnimatorConditionMode.If;
                case "ifnot": case "if_not": case "false": return AnimatorConditionMode.IfNot;
                case "greater": case ">": return AnimatorConditionMode.Greater;
                case "less": case "<": return AnimatorConditionMode.Less;
                case "equals": case "==": case "=": return AnimatorConditionMode.Equals;
                case "notequal": case "not_equal": case "!=": return AnimatorConditionMode.NotEqual;
            }
            throw new Exception("条件 mode 可选 if / if_not / greater / less / equals / not_equal");
        }

        static AnimatorCondition[] Conditions(AnimatorController c, object v)
        {
            var list = new List<AnimatorCondition>();
            if (v == null) return list.ToArray();
            if (!(v is IList items)) throw new Exception("conditions 要是列表 [[参数, mode, 阈值], ...]");
            foreach (var item in items)
            {
                string p, m = "";
                float th = 0;
                if (item is IList l)
                {
                    if (l.Count == 0) continue;
                    p = Convert.ToString(l[0]);
                    if (l.Count > 1) m = l[1] is bool b ? (b ? "if" : "ifnot") : Convert.ToString(l[1], System.Globalization.CultureInfo.InvariantCulture);
                    if (l.Count > 2) th = F(l[2]);
                }
                else if (item is Dictionary<string, object> d)
                {
                    p = Str(d, "parameter");
                    m = Str(d, "mode");
                    th = Fl(d, "threshold");
                }
                else p = Convert.ToString(item);
                var par = c.parameters.FirstOrDefault(x => x.name == p) ?? throw new Exception("条件里的参数 " + p + " 不存在（先 add_parameter）");
                var mode = Mode(m, par.type);
                bool okMode = par.type switch
                {
                    AnimatorControllerParameterType.Float => mode == AnimatorConditionMode.Greater || mode == AnimatorConditionMode.Less,
                    AnimatorControllerParameterType.Int => mode == AnimatorConditionMode.Greater || mode == AnimatorConditionMode.Less ||
                                                           mode == AnimatorConditionMode.Equals || mode == AnimatorConditionMode.NotEqual,
                    AnimatorControllerParameterType.Bool => mode == AnimatorConditionMode.If || mode == AnimatorConditionMode.IfNot,
                    _ => mode == AnimatorConditionMode.If,
                };
                if (!okMode) throw new Exception("参数 " + p + "（" + par.type + "）不能用条件 " + mode);
                list.Add(new AnimatorCondition { parameter = p, mode = mode, threshold = th });
            }
            return list.ToArray();
        }

        static void ApplyTransition(AnimatorController c, AnimatorTransitionBase t, Dictionary<string, object> op, bool created)
        {
            Undo.RecordObject(t, Label);
            if (op.ContainsKey("conditions")) t.conditions = Conditions(c, op["conditions"]);
            if (Has(op, "name")) t.name = Str(op, "name");
            if (Has(op, "solo")) t.solo = Bool(op, "solo");
            if (Has(op, "mute")) t.mute = Bool(op, "mute");
            if (!(t is AnimatorStateTransition st)) return;
            if (Has(op, "has_exit_time")) st.hasExitTime = Bool(op, "has_exit_time");
            else if (created) st.hasExitTime = st.conditions.Length == 0;
            if (Has(op, "exit_time")) st.exitTime = Fl(op, "exit_time");
            if (Has(op, "duration")) st.duration = Fl(op, "duration");
            if (Has(op, "fixed_duration")) st.hasFixedDuration = Bool(op, "fixed_duration");
            if (Has(op, "offset")) st.offset = Fl(op, "offset");
            if (Has(op, "interruption")) st.interruptionSource = ParseEnum<TransitionInterruptionSource>(Str(op, "interruption"), "interruption");
            if (Has(op, "ordered_interruption")) st.orderedInterruption = Bool(op, "ordered_interruption");
            if (Has(op, "can_transition_to_self")) st.canTransitionToSelf = Bool(op, "can_transition_to_self");
        }

        static Dictionary<string, object> AddTransition(AnimatorController c, Dictionary<string, object> op)
        {
            int layer = LayerIndex(c, op);
            string from = Str(op, "from"), to = Str(op, "to");
            if (from.Length == 0 || to.Length == 0) throw new Exception("add_transition 要 from 和 to");
            if (op.ContainsKey("conditions")) Conditions(c, op["conditions"]);      // validate before creating
            var root = c.layers[layer].stateMachine;
            AnimatorTransitionBase t;
            Action undo;
            if (IsExit(to))
            {
                if (IsAny(from) || IsEntry(from)) throw new Exception("Exit 只能从状态过去");
                var src = FindState(c, layer, from).state;
                var st = src.AddExitTransition();
                t = st;
                undo = () => src.RemoveTransition(st);
            }
            else
            {
                var dest = FindState(c, layer, to, false).state;
                AnimatorStateMachine destMachine = dest == null ? FindMachine(root, to.Trim('/').Split('/').Last()) : null;
                if (dest == null && destMachine == null) FindState(c, layer, to);      // throws with the list of states
                if (IsAny(from))
                {
                    var sm = Has(op, "machine") ? Machine(c, op, layer) : root;
                    var st = dest != null ? sm.AddAnyStateTransition(dest) : sm.AddAnyStateTransition(destMachine);
                    t = st;
                    undo = () => sm.RemoveAnyStateTransition(st);
                }
                else if (IsEntry(from))
                {
                    var sm = Has(op, "machine") ? Machine(c, op, layer) : dest != null ? FindState(c, layer, to).owner : root;
                    var et = dest != null ? sm.AddEntryTransition(dest) : sm.AddEntryTransition(destMachine);
                    t = et;
                    undo = () => sm.RemoveEntryTransition(et);
                }
                else
                {
                    var src = FindState(c, layer, from).state;
                    var st = dest != null ? src.AddTransition(dest) : src.AddTransition(destMachine);
                    t = st;
                    undo = () => src.RemoveTransition(st);
                }
            }
            try
            {
                ApplyTransition(c, t, op, true);
            }
            catch
            {
                undo();
                throw;
            }
            return new Dictionary<string, object> { ["transition"] = TransitionInfo(from, t) };
        }

        static (AnimatorTransitionBase t, Action remove) FindTransition(AnimatorController c, Dictionary<string, object> op, int layer, out List<AnimatorTransitionBase> matches)
        {
            string from = Str(op, "from"), to = Str(op, "to");
            var root = c.layers[layer].stateMachine;
            IEnumerable<AnimatorTransitionBase> pool;
            Func<AnimatorTransitionBase, Action> remover;
            if (IsAny(from))
            {
                var sm = Has(op, "machine") ? Machine(c, op, layer) : root;
                pool = sm.anyStateTransitions;
                remover = x => () => sm.RemoveAnyStateTransition((AnimatorStateTransition)x);
            }
            else if (IsEntry(from))
            {
                var sm = Has(op, "machine") ? Machine(c, op, layer) : null;
                if (sm == null)
                {
                    var dest = FindState(c, layer, to, false);
                    sm = dest.owner ?? root;
                }
                pool = sm.entryTransitions;
                remover = x => () => sm.RemoveEntryTransition((AnimatorTransition)x);
            }
            else
            {
                var src = FindState(c, layer, from).state;
                pool = src.transitions;
                remover = x => () => src.RemoveTransition((AnimatorStateTransition)x);
            }
            matches = pool.Where(x => to.Length == 0 || DestName(x) == to || DestName(x).EndsWith("/" + to) ||
                                      (x.destinationState != null && x.destinationState.name == to)).ToList();
            if (matches.Count == 0) throw new Exception("没有 " + from + " → " + (to.Length > 0 ? to : "*") + " 的过渡");
            int idx = Int(op, "index", 0);
            if (idx < 0 || idx >= matches.Count) throw new Exception("index 超出范围（有 " + matches.Count + " 条匹配）");
            var tr = matches[idx];
            return (tr, remover(tr));
        }

        static Dictionary<string, object> ModifyTransition(AnimatorController c, Dictionary<string, object> op)
        {
            int layer = LayerIndex(c, op);
            var (t, _) = FindTransition(c, op, layer, out _);
            ApplyTransition(c, t, op, false);
            return new Dictionary<string, object> { ["transition"] = TransitionInfo(Str(op, "from"), t) };
        }

        static Dictionary<string, object> RemoveTransition(AnimatorController c, Dictionary<string, object> op)
        {
            int layer = LayerIndex(c, op);
            var (t, remove) = FindTransition(c, op, layer, out var matches);
            if (Bool(op, "all"))
            {
                int n = matches.Count;
                for (int i = 0; i < n; i++)
                {
                    var (_, rm) = FindTransition(c, new Dictionary<string, object>(op) { ["index"] = 0L }, layer, out _);
                    rm();
                }
                return new Dictionary<string, object> { ["removed"] = n };
            }
            remove();
            return new Dictionary<string, object> { ["removed"] = 1 };
        }

        static string DestName(AnimatorTransitionBase t)
        {
            if (t.isExit) return "Exit";
            if (t.destinationState != null) return t.destinationState.name;
            if (t.destinationStateMachine != null) return t.destinationStateMachine.name + "/";
            return "?";
        }

        static Dictionary<string, object> TransitionInfo(string from, AnimatorTransitionBase t)
        {
            var d = new Dictionary<string, object> { ["from"] = from, ["to"] = DestName(t) };
            if (t.conditions.Length > 0)
                d["conditions"] = t.conditions.Select(x => (object)(x.mode == AnimatorConditionMode.If || x.mode == AnimatorConditionMode.IfNot
                    ? new List<object> { x.parameter, ModeName(x.mode) }
                    : new List<object> { x.parameter, ModeName(x.mode), R(x.threshold) })).ToList();
            if (t is AnimatorStateTransition st)
            {
                d["has_exit_time"] = st.hasExitTime;
                if (st.hasExitTime) d["exit_time"] = R(st.exitTime);
                d["duration"] = R(st.duration);
                if (!st.hasFixedDuration) d["fixed_duration"] = false;
                if (st.offset != 0) d["offset"] = R(st.offset);
                if (st.interruptionSource != TransitionInterruptionSource.None) d["interruption"] = st.interruptionSource.ToString();
                if (!st.hasExitTime && st.conditions.Length == 0) d["warning"] = "没有条件也没有 exit time，Unity 会忽略这条过渡";
            }
            if (t.solo) d["solo"] = true;
            if (t.mute) d["mute"] = true;
            if (!string.IsNullOrEmpty(t.name)) d["name"] = t.name;
            return d;
        }

        static string ModeName(AnimatorConditionMode m) => m switch
        {
            AnimatorConditionMode.If => "if",
            AnimatorConditionMode.IfNot => "if_not",
            AnimatorConditionMode.Greater => "greater",
            AnimatorConditionMode.Less => "less",
            AnimatorConditionMode.Equals => "equals",
            AnimatorConditionMode.NotEqual => "not_equal",
            _ => m.ToString(),
        };

        // ─────────────────────────── assign / masks ───────────────────────────

        static Dictionary<string, object> Assign(AnimatorController c, Dictionary<string, object> op)
        {
            var missing = new List<string>();
            var objs = FindMany(StrList(op, "objects"), missing);
            if (objs.Count == 0) throw new Exception("一个对象都没找到：" + string.Join(", ", missing));
            Avatar avatar = null;
            if (Has(op, "avatar"))
            {
                string ap = Str(op, "avatar");
                avatar = AssetDatabase.LoadAllAssetsAtPath(ap.Split(':')[0]).OfType<Avatar>().FirstOrDefault()
                         ?? throw new Exception(ap + " 里没有 Avatar（模型的 animation_type 要是 Generic / Human）");
            }
            var done = new List<object>();
            foreach (var go in objs)
            {
                var an = go.GetComponent<Animator>();
                bool added = false;
                if (an == null)
                {
                    an = Undo.AddComponent<Animator>(go);
                    added = true;
                }
                Undo.RecordObject(an, Label);
                an.runtimeAnimatorController = c;
                if (avatar != null) an.avatar = avatar;
                if (Has(op, "apply_root_motion")) an.applyRootMotion = Bool(op, "apply_root_motion");
                if (Has(op, "culling_mode")) an.cullingMode = ParseEnum<AnimatorCullingMode>(Str(op, "culling_mode"), "culling_mode");
                if (Has(op, "update_mode")) an.updateMode = ParseEnum<AnimatorUpdateMode>(Str(op, "update_mode"), "update_mode");
                EditorUtility.SetDirty(an);
                EditorSceneManager.MarkSceneDirty(go.scene);
                var r = new Dictionary<string, object> { ["object"] = PathOf(go), ["avatar"] = an.avatar != null ? an.avatar.name : null };
                if (added) r["added_animator"] = true;
                if (an.avatar != null && an.avatar.isHuman) r["humanoid"] = true;
                done.Add(r);
            }
            var d = new Dictionary<string, object> { ["assigned"] = done };
            if (missing.Count > 0) d["missing"] = missing;
            return d;
        }

        static Dictionary<string, object> CreateMask(Dictionary<string, object> op)
        {
            string path = Str(op, "path");
            if (!path.StartsWith("Assets/") || !path.EndsWith(".mask", StringComparison.OrdinalIgnoreCase)) throw new Exception("create_avatar_mask 的 path 要是 Assets/…/X.mask");
            var mask = AssetDatabase.LoadAssetAtPath<AvatarMask>(path);
            bool created = mask == null;
            if (created)
            {
                EnsureFolder(path);
                mask = new AvatarMask();
                AssetDatabase.CreateAsset(mask, path);
            }
            else Undo.RecordObject(mask, Label);
            bool def = Bool(op, "default", true);
            var humanoid = Dict(op, "humanoid") ?? new Dictionary<string, object>();
            for (var p = AvatarMaskBodyPart.Root; p < AvatarMaskBodyPart.LastBodyPart; p++)
                mask.SetHumanoidBodyPartActive(p, def);
            foreach (var kv in humanoid)
                mask.SetHumanoidBodyPartActive(ParseEnum<AvatarMaskBodyPart>(kv.Key, "humanoid 部位"), Convert.ToBoolean(kv.Value));
            int transforms = 0;
            if (Has(op, "transforms_from"))
            {
                string src = Str(op, "transforms_from");
                GameObject root = src.StartsWith("Assets/") ? AssetDatabase.LoadAssetAtPath<GameObject>(src) : Find(src);
                if (root == null) throw new Exception("transforms_from 找不到：" + src + "（模型资产路径或场景对象）");
                var active = StrList(op, "active_transforms");
                var all = root.GetComponentsInChildren<Transform>(true).Where(t => t != root.transform)
                    .Select(t => AnimationUtility.CalculateTransformPath(t, root.transform)).ToList();
                mask.transformCount = all.Count;
                for (int i = 0; i < all.Count; i++)
                {
                    mask.SetTransformPath(i, all[i]);
                    bool on = active.Count == 0 || active.Any(x => all[i] == x || all[i].StartsWith(x + "/"));
                    mask.SetTransformActive(i, on);
                }
                transforms = all.Count;
            }
            EditorUtility.SetDirty(mask);
            AssetDatabase.SaveAssetIfDirty(mask);
            var parts = new Dictionary<string, object>();
            for (var p = AvatarMaskBodyPart.Root; p < AvatarMaskBodyPart.LastBodyPart; p++) parts[p.ToString()] = mask.GetHumanoidBodyPartActive(p);
            return new Dictionary<string, object> { ["mask"] = path, ["created"] = created, ["humanoid"] = parts, ["transforms"] = transforms };
        }

        // ─────────────────────────── describe ───────────────────────────

        static object Describe(Dictionary<string, object> a)
        {
            AnimatorController c = null;
            Dictionary<string, object> animatorInfo = null;
            Animator an = null;
            if (Has(a, "object"))
            {
                var go = Find(Str(a, "object"));
                if (go == null) return Err("找不到对象 " + Str(a, "object"));
                an = go.GetComponent<Animator>();
                if (an == null) return Err(PathOf(go) + " 上没有 Animator");
                var rc = an.runtimeAnimatorController;
                c = rc as AnimatorController;
                if (c == null && rc is AnimatorOverrideController oc) c = oc.runtimeAnimatorController as AnimatorController;
                animatorInfo = new Dictionary<string, object>
                {
                    ["object"] = PathOf(go), ["controller"] = rc != null ? AssetDatabase.GetAssetPath(rc) : null,
                    ["avatar"] = an.avatar != null ? AssetDatabase.GetAssetPath(an.avatar) + ":" + an.avatar.name : null,
                    ["humanoid"] = an.isHuman, ["avatar_valid"] = an.avatar != null && an.avatar.isValid,
                    ["apply_root_motion"] = an.applyRootMotion, ["culling_mode"] = an.cullingMode.ToString(), ["update_mode"] = an.updateMode.ToString(),
                };
                if (c == null)
                    return Ok(new Dictionary<string, object> { ["animator"] = animatorInfo, ["note"] = "Animator 没有 AnimatorController" });
            }
            else
            {
                string path = Str(a, "controller");
                c = AssetDatabase.LoadAssetAtPath<AnimatorController>(path);
                if (c == null) return Err("不是 AnimatorController：" + path + "（或给 object）");
            }
            var d = DescribeController(c, Bool(a, "include_positions"));
            if (animatorInfo != null)
            {
                d["animator"] = animatorInfo;
                if (EditorApplication.isPlaying && an.isActiveAndEnabled && an.runtimeAnimatorController != null) d["runtime"] = Runtime(an, c);
            }
            return Ok(d);
        }

        static object Runtime(Animator an, AnimatorController c)
        {
            var layers = new List<object>();
            for (int i = 0; i < an.layerCount; i++)
            {
                var info = an.GetCurrentAnimatorStateInfo(i);
                var name = AllStates(c.layers[i].stateMachine).FirstOrDefault(s => Animator.StringToHash(c.layers[i].name + "." + s.path.Replace("/", ".")) == info.fullPathHash
                                                                                    || Animator.StringToHash(s.state.name) == info.shortNameHash).path;
                var l = new Dictionary<string, object>
                {
                    ["layer"] = an.GetLayerName(i), ["state"] = name, ["normalized_time"] = R(info.normalizedTime), ["weight"] = R(an.GetLayerWeight(i)),
                };
                if (an.IsInTransition(i)) l["in_transition"] = true;
                layers.Add(l);
            }
            var pars = new Dictionary<string, object>();
            foreach (var p in an.parameters)
                pars[p.name] = p.type switch
                {
                    AnimatorControllerParameterType.Float => R(an.GetFloat(p.name)),
                    AnimatorControllerParameterType.Int => an.GetInteger(p.name),
                    _ => (object)an.GetBool(p.name),
                };
            return new Dictionary<string, object> { ["layers"] = layers, ["parameters"] = pars };
        }

        static Dictionary<string, object> Summary(AnimatorController c) => new Dictionary<string, object>
        {
            ["layers"] = c.layers.Select(l => (object)new Dictionary<string, object>
            {
                ["name"] = l.name, ["states"] = AllStates(l.stateMachine).Count(), ["default"] = l.stateMachine.defaultState != null ? l.stateMachine.defaultState.name : null,
            }).ToList(),
            ["parameters"] = c.parameters.Select(p => p.name + ":" + p.type).ToList(),
        };

        static object Param(AnimatorControllerParameter p) => new Dictionary<string, object>
        {
            ["name"] = p.name, ["type"] = p.type.ToString(),
            ["default"] = p.type switch
            {
                AnimatorControllerParameterType.Float => R(p.defaultFloat),
                AnimatorControllerParameterType.Int => p.defaultInt,
                _ => (object)p.defaultBool,
            },
        };

        public static Dictionary<string, object> DescribeController(AnimatorController c, bool positions)
        {
            var layers = new List<object>();
            for (int i = 0; i < c.layers.Length; i++)
            {
                var l = c.layers[i];
                var ld = new Dictionary<string, object>
                {
                    ["index"] = i, ["name"] = l.name, ["weight"] = i == 0 ? 1.0 : R(l.defaultWeight), ["blending"] = l.blendingMode.ToString(),
                };
                if (l.avatarMask != null) ld["mask"] = AssetDatabase.GetAssetPath(l.avatarMask);
                if (l.iKPass) ld["ik_pass"] = true;
                if (l.syncedLayerIndex >= 0) ld["synced_layer"] = l.syncedLayerIndex;
                ld["machine"] = MachineInfo(l.stateMachine, positions);
                layers.Add(ld);
            }
            return new Dictionary<string, object>
            {
                ["controller"] = AssetDatabase.GetAssetPath(c), ["parameters"] = c.parameters.Select(Param).ToList(), ["layers"] = layers,
            };
        }

        static Dictionary<string, object> MachineInfo(AnimatorStateMachine sm, bool positions)
        {
            var states = new List<object>();
            foreach (var cs in sm.states)
            {
                var s = cs.state;
                var sd = new Dictionary<string, object> { ["name"] = s.name };
                if (s.motion is BlendTree bt) sd["blend_tree"] = TreeInfo(bt, 3);
                else sd["motion"] = ClipSpec(s.motion);
                if (s.motion is AnimationClip clip) sd["length"] = R(clip.length);
                if (Math.Abs(s.speed - 1f) > 1e-4f) sd["speed"] = R(s.speed);
                if (s.speedParameterActive) sd["speed_parameter"] = s.speedParameter;
                if (s.mirror) sd["mirror"] = true;
                if (s.mirrorParameterActive) sd["mirror_parameter"] = s.mirrorParameter;
                if (s.cycleOffset != 0) sd["cycle_offset"] = R(s.cycleOffset);
                if (s.timeParameterActive) sd["time_parameter"] = s.timeParameter;
                sd["write_defaults"] = s.writeDefaultValues;
                if (s.iKOnFeet) sd["foot_ik"] = true;
                if (!string.IsNullOrEmpty(s.tag)) sd["tag"] = s.tag;
                if (positions) sd["position"] = new[] { R(cs.position.x), R(cs.position.y) };
                if (s.transitions.Length > 0) sd["transitions"] = s.transitions.Select(t => TransitionInfo(s.name, t)).ToList();
                if (s.behaviours.Length > 0) sd["behaviours"] = s.behaviours.Select(b => b.GetType().Name).ToList();
                states.Add(sd);
            }
            var d = new Dictionary<string, object>
            {
                ["name"] = sm.name, ["default_state"] = sm.defaultState != null ? sm.defaultState.name : null, ["states"] = states,
            };
            if (sm.anyStateTransitions.Length > 0) d["any_state_transitions"] = sm.anyStateTransitions.Select(t => TransitionInfo("AnyState", t)).ToList();
            if (sm.entryTransitions.Length > 0) d["entry_transitions"] = sm.entryTransitions.Select(t => TransitionInfo("Entry", t)).ToList();
            if (sm.stateMachines.Length > 0) d["sub_state_machines"] = sm.stateMachines.Select(x => (object)MachineInfo(x.stateMachine, positions)).ToList();
            return d;
        }
    }
}
