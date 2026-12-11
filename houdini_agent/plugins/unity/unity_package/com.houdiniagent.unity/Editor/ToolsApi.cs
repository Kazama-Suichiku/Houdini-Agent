// unity_api_search / unity_api_describe: look up types and members in the assemblies loaded in this editor,
// including obsolete markers, so the agent checks the API of the user's actual Unity version.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;

namespace HoudiniAgent.Unity
{
    public static partial class Tools
    {
        static IEnumerable<Type> ApiTypes(bool includeProject)
        {
            foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
            {
                string n = asm.GetName().Name;
                bool unity = n.StartsWith("UnityEngine") || n.StartsWith("UnityEditor") || n.StartsWith("Unity.");
                bool project = n.StartsWith("Assembly-CSharp") || (!unity && !n.StartsWith("System") && !n.StartsWith("Mono")
                                                                    && !n.StartsWith("mscorlib") && !n.StartsWith("netstandard")
                                                                    && !n.StartsWith("Microsoft") && !n.StartsWith("HoudiniAgentScripts")
                                                                    && !n.StartsWith("HAScript_") && !n.StartsWith("nunit")
                                                                    && !n.StartsWith("Bee.") && !n.StartsWith("ExCSS") && n != "HoudiniAgent.Unity.Editor");
                if (!unity && !(includeProject && project)) continue;
                Type[] types;
                try
                {
                    types = asm.GetExportedTypes();
                }
                catch
                {
                    continue;
                }
                foreach (var t in types) yield return t;
            }
        }

        static string Obsolete(MemberInfo m)
        {
            var o = m.GetCustomAttribute<ObsoleteAttribute>();
            return o == null ? null : (string.IsNullOrEmpty(o.Message) ? "obsolete" : o.Message);
        }

        static object ApiSearch(Dictionary<string, object> a)
        {
            string q = Str(a, "query");
            if (q.Length < 2) return Err("query 至少两个字符");
            int limit = Math.Min(Int(a, "limit", 40), 200);
            bool members = Bool(a, "members", true);
            var types = new List<object>();
            var mem = new List<object>();
            foreach (var t in ApiTypes(true))
            {
                if (types.Count < limit && t.FullName != null && t.FullName.IndexOf(q, StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    var row = new Dictionary<string, object> { ["type"] = t.FullName, ["assembly"] = t.Assembly.GetName().Name };
                    string ob = Obsolete(t);
                    if (ob != null) row["obsolete"] = ob;
                    types.Add(row);
                }
                if (!members || mem.Count >= limit) continue;
                var seen = new HashSet<string>();           // overloads: one row per name
                foreach (var m in t.GetMembers(BindingFlags.Public | BindingFlags.Instance | BindingFlags.Static | BindingFlags.DeclaredOnly))
                {
                    if (m.Name.IndexOf(q, StringComparison.OrdinalIgnoreCase) < 0 || m.Name.StartsWith("get_") || m.Name.StartsWith("set_")
                        || m.Name.StartsWith("add_") || m.Name.StartsWith("remove_") || !seen.Add(m.Name)) continue;
                    var row = new Dictionary<string, object> { ["member"] = t.FullName + "." + m.Name, ["kind"] = m.MemberType.ToString() };
                    string ob = Obsolete(m);
                    if (ob != null) row["obsolete"] = ob;
                    mem.Add(row);
                    if (mem.Count >= limit) break;
                }
            }
            return Ok(new Dictionary<string, object> { ["types"] = types, ["members"] = mem });
        }

        static string TypeName(Type t)
        {
            if (t == null) return "void";
            if (t.IsGenericType)
                return t.Name.Split('`')[0] + "<" + string.Join(", ", t.GetGenericArguments().Select(TypeName)) + ">";
            if (t.IsArray) return TypeName(t.GetElementType()) + "[]";
            return t.Name;
        }

        static object ApiDescribe(Dictionary<string, object> a)
        {
            string name = Str(a, "type");
            var t = ApiTypes(true).FirstOrDefault(x => x.FullName == name) ?? ApiTypes(true).FirstOrDefault(x => x.Name == name);
            if (t == null) return Err("找不到类型 " + name + "（先用 unity_api_search）");
            string filter = Str(a, "member_filter");
            const BindingFlags flags = BindingFlags.Public | BindingFlags.Instance | BindingFlags.Static | BindingFlags.DeclaredOnly;
            bool Keep(MemberInfo m) => filter.Length == 0 || m.Name.IndexOf(filter, StringComparison.OrdinalIgnoreCase) >= 0;
            object Row(MemberInfo m, string sig)
            {
                string ob = Obsolete(m);
                return ob == null ? (object)sig : new Dictionary<string, object> { ["signature"] = sig, ["obsolete"] = ob };
            }
            var props = t.GetProperties(flags).Where(Keep).Select(p => Row(p, TypeName(p.PropertyType) + " " + p.Name
                + " { " + (p.CanRead ? "get; " : "") + (p.CanWrite && p.GetSetMethod() != null ? "set; " : "") + "}"
                + (p.GetGetMethod()?.IsStatic == true ? " [static]" : ""))).ToList();
            var fields = t.GetFields(flags).Where(Keep).Select(f => Row(f, TypeName(f.FieldType) + " " + f.Name + (f.IsStatic ? " [static]" : ""))).ToList();
            var methods = t.GetMethods(flags).Where(m => !m.IsSpecialName && Keep(m)).Select(m => Row(m, (m.IsStatic ? "static " : "") + TypeName(m.ReturnType)
                + " " + m.Name + "(" + string.Join(", ", m.GetParameters().Select(p => TypeName(p.ParameterType) + " " + p.Name
                + (p.HasDefaultValue ? " = " + (p.DefaultValue ?? "null") : ""))) + ")")).Take(150).ToList();
            var d = new Dictionary<string, object>
            {
                ["type"] = t.FullName, ["base"] = t.BaseType?.FullName, ["assembly"] = t.Assembly.GetName().Name,
                ["properties"] = props, ["fields"] = fields, ["methods"] = methods,
            };
            if (t.IsEnum) d["values"] = Enum.GetNames(t).ToList();
            string ob2 = Obsolete(t);
            if (ob2 != null) d["obsolete"] = ob2;
            return Ok(d);
        }
    }
}
