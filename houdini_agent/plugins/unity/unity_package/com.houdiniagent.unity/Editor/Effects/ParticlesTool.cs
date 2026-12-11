// unity_particles_edit: create Particle Systems (empty or presets), set any module property by name through the module wrappers
// (they write through to the system), describe enabled modules, and simulate / play / stop / clear for previews.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Reflection;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using Object = UnityEngine.Object;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    static class ParticlesTool
    {
        static ParticlesTool()
        {
            Tools.Register("particles_edit", Run);
        }

        static object Run(Dictionary<string, object> a)
        {
            try
            {
                string action = Tools.Str(a, "action", "describe");
                Undo.IncrementCurrentGroup();       // one tool call = one undo step
                Undo.SetCurrentGroupName("Houdini Agent particles " + action);
                switch (action)
                {
                    case "create": return Create(a);
                    case "set": return Set(a);
                    case "describe": return Describe(a);
                    case "simulate": case "play": case "stop": case "clear": case "pause": return Playback(a, action);
                    case "presets": return Tools.Ok(new Dictionary<string, object> { ["presets"] = Presets.Keys.ToList() });
                }
                return Tools.Err("未知 action：" + action + "（create / set / describe / simulate / play / pause / stop / clear / presets）");
            }
            catch (Exception e)
            {
                return Tools.Err((e.InnerException ?? e).Message);
            }
        }

        // ─────────────────────────── module access ───────────────────────────

        static readonly Dictionary<string, PropertyInfo> Modules = typeof(ParticleSystem).GetProperties(BindingFlags.Public | BindingFlags.Instance)
            .Where(p => p.PropertyType.IsValueType && p.PropertyType.Name.EndsWith("Module") && p.GetCustomAttribute<ObsoleteAttribute>() == null)
            .ToDictionary(p => p.Name.ToLowerInvariant(), p => p);

        static readonly Dictionary<string, string> ModuleAlias = new Dictionary<string, string>
        {
            ["velocity"] = "velocityoverlifetime", ["limitvelocity"] = "limitvelocityoverlifetime", ["force"] = "forceoverlifetime",
            ["color"] = "coloroverlifetime", ["size"] = "sizeoverlifetime", ["rotation"] = "rotationoverlifetime",
            ["texturesheet"] = "texturesheetanimation", ["subemitter"] = "subemitters",
        };

        static PropertyInfo Module(string name)
        {
            string k = name.ToLowerInvariant().Replace("_", "");
            if (ModuleAlias.TryGetValue(k, out var al)) k = al;
            if (Modules.TryGetValue(k, out var p) || Modules.TryGetValue(k + "overlifetime", out p)) return p;
            return null;
        }

        static PropertyInfo Member(Type t, string name)
        {
            var p = t.GetProperty(name, BindingFlags.Public | BindingFlags.Instance | BindingFlags.IgnoreCase);
            if (p != null && p.GetCustomAttribute<ObsoleteAttribute>() != null)
                p = t.GetProperties(BindingFlags.Public | BindingFlags.Instance).FirstOrDefault(x => string.Equals(x.Name, name, StringComparison.OrdinalIgnoreCase) && x.GetCustomAttribute<ObsoleteAttribute>() == null) ?? p;
            return p;
        }

        // ─────────────────────────── value conversion ───────────────────────────

        static bool IsNumber(object v) => v is double || v is long || v is int || v is float;

        static bool IsColorLike(object v) => v is string || (v is IList l && l.Count >= 3 && l.Count <= 4 && l.Cast<object>().All(IsNumber));

        static AnimationCurve ToAnimCurve(object v)
        {
            var keys = new List<Keyframe>();
            bool tangents = false;
            foreach (var k in (IList)v)
            {
                if (k is IList kl)
                {
                    var kf = new Keyframe(Tools.F(kl[0]), Tools.F(kl[1]));
                    if (kl.Count >= 4)
                    {
                        kf.inTangent = Tools.F(kl[2]);
                        kf.outTangent = Tools.F(kl[3]);
                        tangents = true;
                    }
                    keys.Add(kf);
                }
                else if (k is Dictionary<string, object> kd) keys.Add(new Keyframe((float)Tools.Num(kd, "time"), (float)Tools.Num(kd, "value")));
            }
            var c = new AnimationCurve(keys.ToArray());
            if (!tangents)
                for (int i = 0; i < c.length; i++)
                {
                    AnimationUtility.SetKeyLeftTangentMode(c, i, AnimationUtility.TangentMode.ClampedAuto);
                    AnimationUtility.SetKeyRightTangentMode(c, i, AnimationUtility.TangentMode.ClampedAuto);
                }
            return c;
        }

        static ParticleSystem.MinMaxCurve ToCurve(object v)
        {
            if (IsNumber(v)) return new ParticleSystem.MinMaxCurve(Tools.F(v));
            if (v is IList l)
            {
                if (l.Count == 2 && IsNumber(l[0]) && IsNumber(l[1])) return new ParticleSystem.MinMaxCurve(Tools.F(l[0]), Tools.F(l[1]));
                return new ParticleSystem.MinMaxCurve(1f, ToAnimCurve(l));
            }
            if (v is Dictionary<string, object> d)
            {
                float mul = (float)Tools.Num(d, "multiplier", 1);
                if (Tools.Has(d, "constant")) return new ParticleSystem.MinMaxCurve((float)Tools.Num(d, "constant"));
                if (Tools.Has(d, "min_curve") && Tools.Has(d, "max_curve")) return new ParticleSystem.MinMaxCurve(mul, ToAnimCurve(d["min_curve"]), ToAnimCurve(d["max_curve"]));
                if (Tools.Has(d, "curve")) return new ParticleSystem.MinMaxCurve(mul, ToAnimCurve(d["curve"]));
                if (Tools.Has(d, "min") && Tools.Has(d, "max")) return new ParticleSystem.MinMaxCurve((float)Tools.Num(d, "min"), (float)Tools.Num(d, "max"));
            }
            throw new Exception("MinMaxCurve 写法：数字、[min, max]、{curve: [[t, v], …], multiplier}、{min_curve, max_curve, multiplier}");
        }

        static Gradient ToGradientObj(object v)
        {
            var colors = new List<GradientColorKey>();
            var alphas = new List<GradientAlphaKey>();
            IList ck = null, ak = null;
            var g = new Gradient();
            if (v is IList l) ck = l;
            else if (v is Dictionary<string, object> d)
            {
                ck = d.TryGetValue("colors", out var c) ? c as IList : null;
                ak = d.TryGetValue("alphas", out var al) ? al as IList : null;
                if (Tools.Has(d, "mode")) g.mode = (GradientMode)Enum.Parse(typeof(GradientMode), Tools.Str(d, "mode"), true);
            }
            if (ck == null) throw new Exception("渐变写法：[[t, 颜色], …] 或 {colors: [[t, 颜色]…], alphas: [[t, a]…], mode}");
            foreach (var k in ck)
            {
                var kl = (IList)k;
                var col = (Color)Tools.ConvertValue(kl[1], typeof(Color));
                colors.Add(new GradientColorKey(col, Tools.F(kl[0])));
                if (ak == null) alphas.Add(new GradientAlphaKey(col.a, Tools.F(kl[0])));
            }
            if (ak != null)
                foreach (var k in ak)
                {
                    var kl = (IList)k;
                    alphas.Add(new GradientAlphaKey(Tools.F(kl[1]), Tools.F(kl[0])));
                }
            g.SetKeys(colors.Take(8).ToArray(), alphas.Take(8).ToArray());
            return g;
        }

        static ParticleSystem.MinMaxGradient ToGradient(object v)
        {
            if (IsColorLike(v)) return new ParticleSystem.MinMaxGradient((Color)Tools.ConvertValue(v, typeof(Color)));
            if (v is IList l && l.Count == 2 && IsColorLike(l[0]) && IsColorLike(l[1]))
                return new ParticleSystem.MinMaxGradient((Color)Tools.ConvertValue(l[0], typeof(Color)), (Color)Tools.ConvertValue(l[1], typeof(Color)));
            if (v is Dictionary<string, object> d)
            {
                if (Tools.Has(d, "color")) return new ParticleSystem.MinMaxGradient((Color)Tools.ConvertValue(d["color"], typeof(Color)));
                if (Tools.Has(d, "min_gradient") && Tools.Has(d, "max_gradient")) return new ParticleSystem.MinMaxGradient(ToGradientObj(d["min_gradient"]), ToGradientObj(d["max_gradient"]));
                if (Tools.Has(d, "random_color"))
                    return new ParticleSystem.MinMaxGradient(ToGradientObj(d["random_color"])) { mode = ParticleSystemGradientMode.RandomColor };
                if (Tools.Has(d, "gradient")) return new ParticleSystem.MinMaxGradient(ToGradientObj(d["gradient"]));
                if (Tools.Has(d, "colors")) return new ParticleSystem.MinMaxGradient(ToGradientObj(d));
            }
            if (v is IList gl) return new ParticleSystem.MinMaxGradient(ToGradientObj(gl));
            throw new Exception("MinMaxGradient 写法：颜色 [r,g,b,a] / #RRGGBB(AA)、[颜色1, 颜色2]、{gradient: [[t, 颜色]…] 或 {colors, alphas}}、{random_color: 渐变}");
        }

        static object Convert(object v, Type t)
        {
            if (t == typeof(ParticleSystem.MinMaxCurve)) return ToCurve(v);
            if (t == typeof(ParticleSystem.MinMaxGradient)) return ToGradient(v);
            if (t == typeof(AnimationCurve)) return ToAnimCurve(v);
            if (t == typeof(Gradient)) return ToGradientObj(v);
            if (t == typeof(LayerMask))
                return v is IList names ? (LayerMask)LayerMask.GetMask(names.Cast<object>().Select(x => x.ToString()).ToArray()) : (LayerMask)System.Convert.ToInt32(v);
            if (t == typeof(uint)) return System.Convert.ToUInt32(v, CultureInfo.InvariantCulture);
            if (t == typeof(float)) return Tools.F(v);
            if (t == typeof(int)) return System.Convert.ToInt32(v, CultureInfo.InvariantCulture);
            if (t == typeof(bool)) return System.Convert.ToBoolean(v, CultureInfo.InvariantCulture);
            if (typeof(Object).IsAssignableFrom(t) && v is string s && s == "default") return DefaultMaterial();
            return Tools.ConvertValue(v, t);
        }

        // ─────────────────────────── values → JSON ───────────────────────────

        static object Keys(AnimationCurve c) => c == null ? null : c.keys.Select(k => (object)new[] { Tools.R(k.time), Tools.R(k.value) }).ToList();

        static object GradientOut(Gradient g) => g == null ? null : new Dictionary<string, object>
        {
            ["colors"] = g.colorKeys.Select(k => (object)new object[] { Tools.R(k.time), Tools.Value(k.color, 0) }).ToList(),
            ["alphas"] = g.alphaKeys.Select(k => (object)new[] { Tools.R(k.time), Tools.R(k.alpha) }).ToList(),
        };

        static object Out(object v)
        {
            switch (v)
            {
                case ParticleSystem.MinMaxCurve c:
                    switch (c.mode)
                    {
                        case ParticleSystemCurveMode.Constant: return Tools.R(c.constant);
                        case ParticleSystemCurveMode.TwoConstants: return new[] { Tools.R(c.constantMin), Tools.R(c.constantMax) };
                        case ParticleSystemCurveMode.Curve: return new Dictionary<string, object> { ["curve"] = Keys(c.curve), ["multiplier"] = Tools.R(c.curveMultiplier) };
                        default: return new Dictionary<string, object> { ["min_curve"] = Keys(c.curveMin), ["max_curve"] = Keys(c.curveMax), ["multiplier"] = Tools.R(c.curveMultiplier) };
                    }
                case ParticleSystem.MinMaxGradient g:
                    switch (g.mode)
                    {
                        case ParticleSystemGradientMode.Color: return Tools.Value(g.color, 0);
                        case ParticleSystemGradientMode.TwoColors: return new[] { Tools.Value(g.colorMin, 0), Tools.Value(g.colorMax, 0) };
                        case ParticleSystemGradientMode.Gradient: return new Dictionary<string, object> { ["gradient"] = GradientOut(g.gradient) };
                        case ParticleSystemGradientMode.RandomColor: return new Dictionary<string, object> { ["random_color"] = GradientOut(g.gradient) };
                        default: return new Dictionary<string, object> { ["min_gradient"] = GradientOut(g.gradientMin), ["max_gradient"] = GradientOut(g.gradientMax) };
                    }
                case AnimationCurve ac: return Keys(ac);
                case Gradient gr: return GradientOut(gr);
                case LayerMask lm: return lm.value;
            }
            return Tools.Value(v, 1);
        }

        static readonly HashSet<string> Skip = new HashSet<string> { "enabled", "subEmittersCount", "spriteCount", "lightsCount", "burstCount", "planeCount", "colliderCount", "influenceCount", "vectorComponentCount" };

        static Dictionary<string, object> ModuleOut(object m, bool full)
        {
            var t = m.GetType();
            var props = t.GetProperties(BindingFlags.Public | BindingFlags.Instance)
                .Where(p => p.CanRead && p.GetIndexParameters().Length == 0 && p.GetCustomAttribute<ObsoleteAttribute>() == null).ToList();
            var names = new HashSet<string>(props.Select(p => p.Name));
            var d = new Dictionary<string, object>();
            foreach (var p in props)
            {
                if (Skip.Contains(p.Name)) continue;
                if (p.Name.EndsWith("Multiplier") && names.Contains(p.Name.Substring(0, p.Name.Length - "Multiplier".Length))) continue;
                try
                {
                    d[p.Name] = Out(p.GetValue(m));
                }
                catch
                {
                }
            }
            return d;
        }

        // ─────────────────────────── apply ───────────────────────────

        static Material DefaultMaterial()
        {
            var rp = GraphicsSettings.currentRenderPipeline;     // property read by name: obsolete in newer SRP versions
            Material m = null;
            if (rp != null)
                try
                {
                    m = rp.GetType().GetProperty("defaultParticleMaterial")?.GetValue(rp) as Material;
                }
                catch
                {
                }
            if (m != null) return m;
            return AssetDatabase.GetBuiltinExtraResource<Material>("Default-ParticleSystem.mat") ?? AssetDatabase.GetBuiltinExtraResource<Material>("Default-Particle.mat");
        }

        static readonly Dictionary<string, string> RendererAlias = new Dictionary<string, string>
        {
            ["material"] = "sharedMaterial", ["materials"] = "sharedMaterials",
        };

        /// modules = {"main": {...}, "emission": {...}, "renderer": {...}}. Errors per "module.property".
        static void Apply(ParticleSystem ps, Dictionary<string, object> modules, Dictionary<string, object> errors)
        {
            if (modules == null) return;
            Undo.RecordObject(ps, "Houdini Agent particles");
            foreach (var kv in modules)
            {
                var values = kv.Value as Dictionary<string, object>;
                if (values == null)
                {
                    errors[kv.Key] = "值要是 {属性: 值}";
                    continue;
                }
                if (kv.Key.Equals("renderer", StringComparison.OrdinalIgnoreCase))
                {
                    var r = ps.GetComponent<ParticleSystemRenderer>();
                    Undo.RecordObject(r, "Houdini Agent particles");
                    foreach (var pv in values)
                    {
                        string n = RendererAlias.TryGetValue(pv.Key, out var al) ? al : pv.Key;
                        var p = Member(typeof(ParticleSystemRenderer), n);
                        if (p == null || !p.CanWrite)
                        {
                            errors["renderer." + pv.Key] = "ParticleSystemRenderer 没有可写属性 " + pv.Key;
                            continue;
                        }
                        try
                        {
                            p.SetValue(r, Convert(pv.Value, p.PropertyType));
                        }
                        catch (Exception e)
                        {
                            errors["renderer." + pv.Key] = (e.InnerException ?? e).Message;
                        }
                    }
                    EditorUtility.SetDirty(r);
                    continue;
                }
                var mp = Module(kv.Key);
                if (mp == null)
                {
                    errors[kv.Key] = "没有这个模块（可用：" + string.Join(", ", Modules.Values.Select(x => x.Name)) + ", renderer）";
                    continue;
                }
                object m = mp.GetValue(ps);     // boxed wrapper struct; its setters write straight into the particle system
                var mt = mp.PropertyType;
                foreach (var pv in values.OrderBy(x => x.Key == "enabled" ? 0 : 1))
                {
                    try
                    {
                        if (SetSpecial(ps, m, mp.Name, pv.Key, pv.Value)) continue;
                        var p = Member(mt, pv.Key);
                        if (p == null || !p.CanWrite)
                            throw new Exception("没有可写属性 " + pv.Key + "（可用：" + string.Join(", ", mt.GetProperties().Where(x => x.CanWrite && x.GetCustomAttribute<ObsoleteAttribute>() == null).Select(x => x.Name)) + "）");
                        p.SetValue(m, Convert(pv.Value, p.PropertyType));
                    }
                    catch (Exception e)
                    {
                        errors[mp.Name + "." + pv.Key] = (e.InnerException ?? e).Message;
                    }
                }
            }
            var trails = ps.trails;
            var rr = ps.GetComponent<ParticleSystemRenderer>();
            if (trails.enabled && rr.trailMaterial == null)
            {
                Undo.RecordObject(rr, "Houdini Agent particles");
                rr.trailMaterial = DefaultMaterial();
            }
            EditorUtility.SetDirty(ps);
        }

        static bool SetSpecial(ParticleSystem ps, object module, string moduleName, string key, object value)
        {
            if (moduleName == "emission" && key == "bursts")
            {
                var em = ps.emission;
                var bursts = new List<ParticleSystem.Burst>();
                foreach (var b in (IList)value)
                {
                    var d = (Dictionary<string, object>)b;
                    var burst = new ParticleSystem.Burst((float)Tools.Num(d, "time"), Tools.Has(d, "count") ? ToCurve(d["count"]) : new ParticleSystem.MinMaxCurve(30));
                    burst.cycleCount = Tools.Int(d, "cycles", 1);
                    burst.repeatInterval = (float)Tools.Num(d, "interval", 0.01);
                    burst.probability = (float)Tools.Num(d, "probability", 1);
                    bursts.Add(burst);
                }
                em.SetBursts(bursts.ToArray());
                return true;
            }
            if (moduleName == "subEmitters" && (key == "emitters" || key == "list"))
            {
                var se = ps.subEmitters;
                for (int i = se.subEmittersCount - 1; i >= 0; i--) se.RemoveSubEmitter(i);
                foreach (var e in (IList)value)
                {
                    var d = (Dictionary<string, object>)e;
                    var go = Tools.Find(Tools.Str(d, "system"));
                    var sub = go != null ? go.GetComponent<ParticleSystem>() : null;
                    if (sub == null) throw new Exception("子发射器找不到粒子系统 " + Tools.Str(d, "system"));
                    var type = (ParticleSystemSubEmitterType)Enum.Parse(typeof(ParticleSystemSubEmitterType), Tools.Str(d, "type", "Death"), true);
                    var props = ParticleSystemSubEmitterProperties.InheritNothing;
                    foreach (var pn in Tools.StrList(d, "inherit"))
                        props |= (ParticleSystemSubEmitterProperties)Enum.Parse(typeof(ParticleSystemSubEmitterProperties), pn, true);
                    se.AddSubEmitter(sub, type, props, (float)Tools.Num(d, "probability", 1));
                }
                return true;
            }
            if (moduleName == "textureSheetAnimation" && key == "sprites")
            {
                var ts = ps.textureSheetAnimation;
                for (int i = ts.spriteCount - 1; i >= 0; i--) ts.RemoveSprite(i);
                foreach (var s in (IList)value) ts.AddSprite((Sprite)Tools.ResolveObject(s as string, typeof(Sprite)));
                return true;
            }
            return false;
        }

        // ─────────────────────────── presets ───────────────────────────

        const string UpCone = "\"rotation\": [-90, 0, 0]";
        const string SkyBox = "\"shapeType\": \"Box\", \"position\": [0, 12, 0], \"rotation\": [90, 0, 0], \"scale\": [20, 20, 1]";

        static readonly Dictionary<string, string> Presets = new Dictionary<string, string>
        {
            ["fire"] = "{\"main\": {\"duration\": 1, \"loop\": true, \"startLifetime\": [0.6, 1.1], \"startSpeed\": [1.2, 2.4], \"startSize\": [0.6, 1.2], " +
                       "\"startRotation\": [0, 6.28], \"startColor\": [\"#FFC040\", \"#FF6A10\"], \"gravityModifier\": -0.15, \"simulationSpace\": \"World\", \"maxParticles\": 300}," +
                       "\"emission\": {\"rateOverTime\": 70}, \"shape\": {\"shapeType\": \"Cone\", \"angle\": 10, \"radius\": 0.4, " + UpCone + "}," +
                       "\"colorOverLifetime\": {\"enabled\": true, \"color\": {\"gradient\": {\"colors\": [[0, \"#FFE080\"], [0.4, \"#FF8020\"], [1, \"#802010\"]], \"alphas\": [[0, 0], [0.1, 1], [0.6, 0.7], [1, 0]]}}}," +
                       "\"sizeOverLifetime\": {\"enabled\": true, \"size\": {\"curve\": [[0, 0.6], [0.3, 1], [1, 0.2]]}}," +
                       "\"noise\": {\"enabled\": true, \"strength\": 0.4, \"frequency\": 1.2, \"scrollSpeed\": 0.8}}",
            ["smoke"] = "{\"main\": {\"duration\": 5, \"loop\": true, \"prewarm\": true, \"startLifetime\": [3.5, 5], \"startSpeed\": [0.6, 1.2], \"startSize\": [0.8, 1.6], " +
                        "\"startRotation\": [0, 6.28], \"startColor\": [\"#8A8A8A\", \"#5A5A5A\"], \"gravityModifier\": -0.03, \"simulationSpace\": \"World\", \"maxParticles\": 200}," +
                        "\"emission\": {\"rateOverTime\": 10}, \"shape\": {\"shapeType\": \"Cone\", \"angle\": 15, \"radius\": 0.4, " + UpCone + "}," +
                        "\"colorOverLifetime\": {\"enabled\": true, \"color\": {\"gradient\": {\"colors\": [[0, \"#B0B0B0\"], [1, \"#606060\"]], \"alphas\": [[0, 0], [0.15, 0.55], [1, 0]]}}}," +
                        "\"sizeOverLifetime\": {\"enabled\": true, \"size\": {\"curve\": [[0, 0.4], [1, 1]], \"multiplier\": 2.5}}," +
                        "\"rotationOverLifetime\": {\"enabled\": true, \"z\": [-0.6, 0.6]}, \"noise\": {\"enabled\": true, \"strength\": 0.5, \"frequency\": 0.4}}",
            ["sparks"] = "{\"main\": {\"duration\": 1, \"loop\": true, \"startLifetime\": [0.4, 1.0], \"startSpeed\": [4, 9], \"startSize\": [0.03, 0.07], " +
                         "\"startColor\": [\"#FFF2C0\", \"#FFB040\"], \"gravityModifier\": 1, \"simulationSpace\": \"World\", \"maxParticles\": 500}," +
                         "\"emission\": {\"rateOverTime\": 0, \"bursts\": [{\"time\": 0, \"count\": [20, 40], \"cycles\": 0, \"interval\": 0.25}]}," +
                         "\"shape\": {\"shapeType\": \"Cone\", \"angle\": 35, \"radius\": 0.05, " + UpCone + "}," +
                         "\"colorOverLifetime\": {\"enabled\": true, \"color\": {\"gradient\": {\"colors\": [[0, \"#FFFFFF\"], [0.3, \"#FFC040\"], [1, \"#FF4000\"]], \"alphas\": [[0, 1], [0.7, 1], [1, 0]]}}}," +
                         "\"collision\": {\"enabled\": true, \"type\": \"World\", \"bounce\": 0.3, \"dampen\": 0.2, \"lifetimeLoss\": 0.2}," +
                         "\"renderer\": {\"renderMode\": \"Stretch\", \"velocityScale\": 0.04, \"lengthScale\": 1.5}}",
            ["rain"] = "{\"main\": {\"duration\": 1, \"loop\": true, \"prewarm\": true, \"startLifetime\": 1.2, \"startSpeed\": 14, \"startSize\": 0.04, " +
                       "\"startColor\": \"#B8C8D8A0\", \"gravityModifier\": 0.3, \"simulationSpace\": \"World\", \"maxParticles\": 3000}," +
                       "\"emission\": {\"rateOverTime\": 1500}, \"shape\": {" + SkyBox + "}," +
                       "\"renderer\": {\"renderMode\": \"Stretch\", \"velocityScale\": 0.06, \"lengthScale\": 2}}",
            ["snow"] = "{\"main\": {\"duration\": 5, \"loop\": true, \"prewarm\": true, \"startLifetime\": 12, \"startSpeed\": 1.2, \"startSize\": [0.05, 0.14], " +
                       "\"startColor\": \"#FFFFFF\", \"gravityModifier\": 0.02, \"simulationSpace\": \"World\", \"maxParticles\": 3000}," +
                       "\"emission\": {\"rateOverTime\": 200}, \"shape\": {" + SkyBox + "}," +
                       "\"noise\": {\"enabled\": true, \"strength\": 0.6, \"frequency\": 0.25, \"scrollSpeed\": 0.2}}",
            ["dust"] = "{\"main\": {\"duration\": 5, \"loop\": true, \"prewarm\": true, \"startLifetime\": [6, 10], \"startSpeed\": [0.02, 0.1], \"startSize\": [0.02, 0.06], " +
                       "\"startColor\": \"#FFF4DD\", \"simulationSpace\": \"World\", \"maxParticles\": 400}," +
                       "\"emission\": {\"rateOverTime\": 40}, \"shape\": {\"shapeType\": \"Box\", \"position\": [0, 1.5, 0], \"scale\": [6, 3, 6], \"randomDirectionAmount\": 1}," +
                       "\"colorOverLifetime\": {\"enabled\": true, \"color\": {\"gradient\": {\"colors\": [[0, \"#FFFFFF\"], [1, \"#FFFFFF\"]], \"alphas\": [[0, 0], [0.3, 0.7], [0.7, 0.7], [1, 0]]}}}," +
                       "\"noise\": {\"enabled\": true, \"strength\": 0.15, \"frequency\": 0.3}}",
            ["magic"] = "{\"main\": {\"duration\": 2, \"loop\": true, \"prewarm\": true, \"startLifetime\": [1.2, 2.0], \"startSpeed\": [0.3, 0.8], \"startSize\": [0.15, 0.3], " +
                        "\"startColor\": [\"#60E0FF\", \"#C060FF\"], \"gravityModifier\": -0.05, \"simulationSpace\": \"Local\", \"maxParticles\": 400}," +
                        "\"emission\": {\"rateOverTime\": 60}, \"shape\": {\"shapeType\": \"Circle\", \"radius\": 0.8, " + UpCone + "}," +
                        "\"velocityOverLifetime\": {\"enabled\": true, \"space\": \"Local\", \"x\": [0, 0], \"y\": [0.6, 1.2], \"z\": [0, 0], \"orbitalY\": 2.0, \"radial\": -0.4}," +
                        "\"colorOverLifetime\": {\"enabled\": true, \"color\": {\"gradient\": {\"colors\": [[0, \"#FFFFFF\"], [0.3, \"#80E8FF\"], [1, \"#A040FF\"]], \"alphas\": [[0, 0], [0.15, 1], [1, 0]]}}}," +
                        "\"sizeOverLifetime\": {\"enabled\": true, \"size\": {\"curve\": [[0, 1], [1, 0]]}}," +
                        "\"trails\": {\"enabled\": true, \"ratio\": 0.6, \"lifetime\": 0.25, \"widthOverTrail\": {\"curve\": [[0, 1], [1, 0]]}, \"dieWithParticles\": true, \"inheritParticleColor\": true}}",
            ["explosion"] = "{\"main\": {\"duration\": 2, \"loop\": false, \"startLifetime\": [0.6, 1.4], \"startSpeed\": [3, 9], \"startSize\": [0.6, 1.6], \"startRotation\": [0, 6.28], " +
                            "\"startColor\": [\"#FFE6A0\", \"#FF7A20\"], \"gravityModifier\": -0.1, \"simulationSpace\": \"World\", \"maxParticles\": 200}," +
                            "\"emission\": {\"rateOverTime\": 0, \"bursts\": [{\"time\": 0, \"count\": 60}]}, \"shape\": {\"shapeType\": \"Sphere\", \"radius\": 0.4}," +
                            "\"limitVelocityOverLifetime\": {\"enabled\": true, \"limit\": 0.5, \"dampen\": 0.15}," +
                            "\"colorOverLifetime\": {\"enabled\": true, \"color\": {\"gradient\": {\"colors\": [[0, \"#FFFFFF\"], [0.15, \"#FFB040\"], [0.45, \"#A03010\"], [1, \"#202020\"]], \"alphas\": [[0, 1], [0.5, 0.8], [1, 0]]}}}," +
                            "\"sizeOverLifetime\": {\"enabled\": true, \"size\": {\"curve\": [[0, 0.5], [0.3, 1], [1, 1.3]]}}," +
                            "\"rotationOverLifetime\": {\"enabled\": true, \"z\": [-1, 1]}}",
        };

        // ─────────────────────────── actions ───────────────────────────

        static List<ParticleSystem> Systems(Dictionary<string, object> a, List<string> missing)
        {
            var objs = Tools.FindMany(Tools.StrList(a, "objects"), missing);
            var list = new List<ParticleSystem>();
            foreach (var o in objs)
            {
                var ps = o.GetComponent<ParticleSystem>();
                if (ps == null) missing.Add(Tools.PathOf(o) + "（没有 ParticleSystem）");
                else list.Add(ps);
            }
            return list;
        }

        static object Create(Dictionary<string, object> a)
        {
            string preset = Tools.Str(a, "preset").ToLowerInvariant();
            if (preset.Length > 0 && preset != "empty" && !Presets.ContainsKey(preset))
                return Tools.Err("没有预设 " + preset + "（可选：empty, " + string.Join(", ", Presets.Keys) + "）");
            var go = new GameObject(Tools.Str(a, "name", preset.Length > 0 && preset != "empty" ? "FX_" + char.ToUpperInvariant(preset[0]) + preset.Substring(1) : "Particle System"));
            Undo.RegisterCreatedObjectUndo(go, "Houdini Agent particles");
            if (Tools.Has(a, "parent"))
            {
                var parent = Tools.Find(Tools.Str(a, "parent"));
                if (parent == null) return Tools.Err("找不到父对象 " + Tools.Str(a, "parent"));
                Undo.SetTransformParent(go.transform, parent.transform, "Houdini Agent parent");
                go.transform.localPosition = Vector3.zero;
            }
            Tools.ApplyTransform(go.transform, a);
            var ps = Undo.AddComponent<ParticleSystem>(go);
            var r = go.GetComponent<ParticleSystemRenderer>();
            r.sharedMaterial = Tools.Has(a, "material") ? (Material)Tools.ResolveObject(Tools.Str(a, "material"), typeof(Material)) : DefaultMaterial();
            var errors = new Dictionary<string, object>();
            if (preset.Length > 0 && preset != "empty") Apply(ps, (Dictionary<string, object>)Json.Parse(Presets[preset]), errors);
            Apply(ps, Tools.Dict(a, "modules"), errors);
            var d = new Dictionary<string, object> { ["path"] = Tools.PathOf(go), ["instance_id"] = go.GetInstanceID(), ["preset"] = preset.Length > 0 ? preset : "empty", ["material"] = Tools.Ref(r.sharedMaterial) };
            if (Tools.Has(a, "simulate"))
            {
                ps.Simulate((float)Tools.Num(a, "simulate", 1), true, true, true);
                d["particle_count"] = ps.particleCount;
            }
            if (errors.Count > 0) d["errors"] = errors;
            EditorSceneManager.MarkSceneDirty(go.scene);
            d["success"] = true;
            return d;
        }

        static object Set(Dictionary<string, object> a)
        {
            var missing = new List<string>();
            var list = Systems(a, missing);
            if (list.Count == 0) return Tools.Err("没找到粒子系统：" + string.Join(", ", missing));
            var errors = new Dictionary<string, object>();
            foreach (var ps in list)
            {
                var e = new Dictionary<string, object>();
                if (Tools.Has(a, "material"))
                {
                    var r = ps.GetComponent<ParticleSystemRenderer>();
                    Undo.RecordObject(r, "Houdini Agent particles");
                    r.sharedMaterial = Tools.Str(a, "material") == "default" ? DefaultMaterial() : (Material)Tools.ResolveObject(Tools.Str(a, "material"), typeof(Material));
                }
                Apply(ps, Tools.Dict(a, "modules"), e);
                if (Tools.Has(a, "simulate")) ps.Simulate((float)Tools.Num(a, "simulate", 1), true, true, true);
                foreach (var kv in e) errors[Tools.PathOf(ps.gameObject) + ":" + kv.Key] = kv.Value;
                EditorSceneManager.MarkSceneDirty(ps.gameObject.scene);
            }
            var d = new Dictionary<string, object> { ["modified"] = list.Select(p => (object)Tools.PathOf(p.gameObject)).ToList() };
            if (errors.Count > 0) d["errors"] = errors;
            if (missing.Count > 0) d["missing"] = missing;
            return Tools.Ok(d);
        }

        static object Describe(Dictionary<string, object> a)
        {
            var missing = new List<string>();
            var list = Tools.Has(a, "objects") ? Systems(a, missing) : Tools.AllObjects().Select(g => g.GetComponent<ParticleSystem>()).Where(p => p != null).Take(50).ToList();
            bool brief = !Tools.Has(a, "objects");
            var want = Tools.StrList(a, "module_filter").Select(m => Module(m)?.Name ?? m).ToList();
            bool all = Tools.Bool(a, "all_modules");
            var rows = new List<object>();
            foreach (var ps in list)
            {
                var row = new Dictionary<string, object>
                {
                    ["path"] = Tools.PathOf(ps.gameObject), ["particle_count"] = ps.particleCount, ["time"] = Tools.R(ps.time),
                    ["playing"] = ps.isPlaying, ["paused"] = ps.isPaused,
                };
                var enabled = new List<string>();
                var mods = new Dictionary<string, object>();
                foreach (var mp in Modules.Values)
                {
                    object m = mp.GetValue(ps);
                    var en = mp.PropertyType.GetProperty("enabled");
                    bool on = mp.Name == "main" || (en != null && (bool)en.GetValue(m));
                    if (on) enabled.Add(mp.Name);
                    if (brief) continue;
                    if (want.Count > 0 ? want.Contains(mp.Name) : (on || all)) mods[mp.Name] = ModuleOut(m, all);
                }
                row["enabled_modules"] = enabled;
                var r = ps.GetComponent<ParticleSystemRenderer>();
                if (r != null)
                {
                    var rd = new Dictionary<string, object>
                    {
                        ["enabled"] = r.enabled, ["renderMode"] = r.renderMode.ToString(), ["material"] = Tools.Ref(r.sharedMaterial),
                        ["trailMaterial"] = Tools.Ref(r.trailMaterial), ["sortMode"] = r.sortMode.ToString(), ["sortingFudge"] = Tools.R(r.sortingFudge),
                        ["sortingOrder"] = r.sortingOrder, ["alignment"] = r.alignment.ToString(), ["shadowCastingMode"] = r.shadowCastingMode.ToString(),
                    };
                    if (r.renderMode == ParticleSystemRenderMode.Stretch)
                    {
                        rd["velocityScale"] = Tools.R(r.velocityScale);
                        rd["lengthScale"] = Tools.R(r.lengthScale);
                    }
                    if (r.renderMode == ParticleSystemRenderMode.Mesh) rd["mesh"] = Tools.Ref(r.mesh);
                    if (brief) row["material"] = Tools.Ref(r.sharedMaterial);
                    else mods["renderer"] = rd;
                }
                if (!brief)
                {
                    var em = ps.emission;
                    if (em.burstCount > 0)
                    {
                        var bursts = new ParticleSystem.Burst[em.burstCount];
                        em.GetBursts(bursts);
                        if (mods.TryGetValue("emission", out var emo) && emo is Dictionary<string, object> emd)
                            emd["bursts"] = bursts.Select(b => (object)new Dictionary<string, object>
                            {
                                ["time"] = Tools.R(b.time), ["count"] = Out(b.count), ["cycles"] = b.cycleCount, ["interval"] = Tools.R(b.repeatInterval), ["probability"] = Tools.R(b.probability),
                            }).ToList();
                    }
                    row["modules"] = mods;
                }
                rows.Add(row);
            }
            var d = new Dictionary<string, object> { ["systems"] = rows };
            if (missing.Count > 0) d["missing"] = missing;
            return Tools.Ok(d);
        }

        static object Playback(Dictionary<string, object> a, string action)
        {
            var missing = new List<string>();
            var list = Tools.Has(a, "objects") ? Systems(a, missing) : Tools.AllObjects().Select(g => g.GetComponent<ParticleSystem>()).Where(p => p != null && (p.transform.parent == null || p.transform.parent.GetComponentInParent<ParticleSystem>() == null)).ToList();
            if (list.Count == 0) return Tools.Err("没找到粒子系统" + (missing.Count > 0 ? "：" + string.Join(", ", missing) : ""));
            float t = (float)Tools.Num(a, "time", 1);
            bool children = Tools.Bool(a, "with_children", true);
            var rows = new List<object>();
            foreach (var ps in list)
            {
                switch (action)
                {
                    case "simulate": ps.Simulate(t, children, Tools.Bool(a, "restart", true), true); break;
                    case "play": ps.Play(children); break;
                    case "pause": ps.Pause(children); break;
                    case "stop": ps.Stop(children, Tools.Bool(a, "clear", true) ? ParticleSystemStopBehavior.StopEmittingAndClear : ParticleSystemStopBehavior.StopEmitting); break;
                    case "clear": ps.Clear(children); break;
                }
                rows.Add(new Dictionary<string, object> { ["path"] = Tools.PathOf(ps.gameObject), ["particle_count"] = ps.particleCount, ["time"] = Tools.R(ps.time) });
            }
            SceneView.RepaintAll();
            var d = new Dictionary<string, object> { ["systems"] = rows };
            if (action == "simulate") d["note"] = "已模拟到 " + t + " 秒并暂停在这一帧：unity_capture_view 能看到；选中该对象时场景视图会接着播放";
            if (action == "play") d["note"] = "编辑模式下只有选中的粒子在场景视图里播放；截图预览用 action=simulate";
            if (missing.Count > 0) d["missing"] = missing;
            return Tools.Ok(d);
        }
    }
}
