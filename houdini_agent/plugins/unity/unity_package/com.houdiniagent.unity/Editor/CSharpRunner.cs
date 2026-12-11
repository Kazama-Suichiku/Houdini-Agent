// unity_execute_csharp: compile a C# snippet with the Roslyn compiler that ships with the editor
// (Data/DotNetSdkRoslyn/csc.dll run by Data/NetCoreRuntime/dotnet), referencing every assembly loaded in
// the editor, then load it from bytes and run it on the main thread. Compiling happens off the main thread.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using UnityEditor;

namespace HoudiniAgent.Unity
{
    public static class CSharpRunner
    {
        public class Compiled
        {
            public byte[] Bytes;
            public string TypeName;
            public bool FullFile;
            public Dictionary<string, object> Error;
        }

        static readonly string ContentsPath;
        static int _counter;

        const string DefaultUsings =
            "using System;\nusing System.Collections.Generic;\nusing System.IO;\nusing System.Linq;\nusing UnityEngine;\nusing UnityEditor;\n"
            + "using UnityEditor.SceneManagement;\nusing UnityEngine.SceneManagement;\nusing Object = UnityEngine.Object;\n";

        static CSharpRunner()
        {
            ContentsPath = EditorApplication.applicationContentsPath;    // first touched from Bridge's static ctor (main thread)
        }

        public static void Init()
        {
        }

        static string Tool(params string[] parts) => Path.Combine(new[] { ContentsPath }.Concat(parts).ToArray());

        public static Compiled Compile(Dictionary<string, object> args)
        {
            string code = Tools.Str(args, "code");
            bool full = Tools.Bool(args, "full_file", false);
            if (string.IsNullOrWhiteSpace(code)) return Fail("code is empty");
            string dotnet = Tool("NetCoreRuntime", Environment.OSVersion.Platform == PlatformID.Win32NT ? "dotnet.exe" : "dotnet");
            string csc = Tool("DotNetSdkRoslyn", "csc.dll");
            if (!File.Exists(dotnet) || !File.Exists(csc)) return Fail("找不到编辑器自带的 C# 编译器：" + csc);

            int n = Interlocked.Increment(ref _counter);
            string typeName = "HoudiniAgentScripts.Script" + n;
            string source;
            int prefixLines = 0;
            if (full)
            {
                source = code;
            }
            else
            {
                // Lines starting with "using X;" at the top of the snippet go before the class.
                var lines = code.Replace("\r\n", "\n").Split('\n').ToList();
                var usings = new List<string>();
                while (lines.Count > 0 && (lines[0].TrimStart().StartsWith("using ") && lines[0].TrimEnd().EndsWith(";") || lines[0].Trim().Length == 0))
                {
                    if (lines[0].Trim().Length > 0) usings.Add(lines[0].Trim());
                    lines.RemoveAt(0);
                    prefixLines++;
                }
                string head = DefaultUsings + string.Join("\n", usings) + "\nnamespace HoudiniAgentScripts {\npublic static class Script" + n
                              + " {\npublic static object Run() {\n";
                prefixLines = head.Split('\n').Length - 1 - prefixLines;
                source = head + string.Join("\n", lines) + "\n;return null;\n}\n}\n}\n";
            }

            string dir = Path.Combine(Path.GetTempPath(), "HoudiniAgentCSharp");
            Directory.CreateDirectory(dir);
            string stem = Path.Combine(dir, "HAScript_" + Process.GetCurrentProcess().Id + "_" + n);
            File.WriteAllText(stem + ".cs", source, new UTF8Encoding(false));

            var rsp = new StringBuilder();
            rsp.AppendLine("/nologo /nostdlib+ /target:library /langversion:latest /optimize- /debug- /utf8output");
            rsp.AppendLine("/nowarn:CS0162,CS1701,CS1702,CS0618");
            rsp.AppendLine("/out:\"" + stem + ".dll\"");
            foreach (string r in References()) rsp.AppendLine("/reference:\"" + r + "\"");
            rsp.AppendLine("\"" + stem + ".cs\"");
            File.WriteAllText(stem + ".rsp", rsp.ToString(), new UTF8Encoding(false));

            var psi = new ProcessStartInfo(dotnet, "\"" + csc + "\" /noconfig \"@" + stem + ".rsp\"")
            {
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
            };
            string output;
            int exit;
            using (var p = Process.Start(psi))
            {
                var errTask = p.StandardError.ReadToEndAsync();
                output = p.StandardOutput.ReadToEnd();
                if (!p.WaitForExit(120000))
                {
                    try { p.Kill(); } catch { }
                    return Fail("C# 编译超过 120 秒");
                }
                output += errTask.Result;
                exit = p.ExitCode;
            }
            try
            {
                var errors = Diagnostics(output, stem + ".cs", prefixLines);
                if (exit != 0 || !File.Exists(stem + ".dll"))
                {
                    var e = Fail("C# 编译失败");
                    e.Error["compile_errors"] = errors.Count > 0 ? (object)errors : output.Trim();
                    return e;
                }
                return new Compiled { Bytes = File.ReadAllBytes(stem + ".dll"), TypeName = typeName, FullFile = full };
            }
            finally
            {
                foreach (string ext in new[] { ".cs", ".rsp", ".dll" })
                    try { File.Delete(stem + ext); } catch { }
            }
        }

        static Compiled Fail(string msg) =>
            new Compiled { Error = new Dictionary<string, object> { ["success"] = false, ["error"] = msg } };

        static IEnumerable<string> References()
        {
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var a in AppDomain.CurrentDomain.GetAssemblies())
            {
                string loc;
                try
                {
                    if (a.IsDynamic) continue;
                    loc = a.Location;
                }
                catch
                {
                    continue;
                }
                if (string.IsNullOrEmpty(loc) || !File.Exists(loc)) continue;
                if (!seen.Add(a.GetName().Name)) continue;
                yield return loc;
            }
        }

        static readonly Regex DiagRe = new Regex(@"\((\d+),(\d+)\):\s*(error|warning)\s+(CS\d+):\s*(.*)$");

        static List<object> Diagnostics(string output, string file, int prefixLines)
        {
            var list = new List<object>();
            foreach (string raw in output.Split('\n'))
            {
                string line = raw.Trim();
                if (line.IndexOf(" error CS", StringComparison.Ordinal) < 0) continue;
                var m = DiagRe.Match(line);
                if (!m.Success)
                {
                    list.Add(line);
                    continue;
                }
                int ln = int.Parse(m.Groups[1].Value) - prefixLines;
                list.Add(string.Format("line {0}, col {1}: {2} {3}", ln, m.Groups[2].Value, m.Groups[4].Value, m.Groups[5].Value));
                if (list.Count >= 30) break;
            }
            return list;
        }

        public static object Run(Compiled c)
        {
            var asm = Assembly.Load(c.Bytes);
            MethodInfo run;
            if (c.FullFile)
            {
                run = asm.GetTypes().Select(t => t.GetMethod("Run", BindingFlags.Public | BindingFlags.Static, null, Type.EmptyTypes, null))
                    .FirstOrDefault(m => m != null);
                if (run == null)
                    return new Dictionary<string, object> { ["success"] = false, ["error"] = "full_file 模式下要有一个 public static Run() 方法" };
            }
            else
            {
                run = asm.GetType(c.TypeName).GetMethod("Run");
            }
            var logs = new List<string>();
            ConsoleLog.Capture = logs;
            var sw = Stopwatch.StartNew();
            try
            {
                object value = run.Invoke(null, null);
                return new Dictionary<string, object>
                {
                    ["success"] = true, ["result"] = Tools.Value(value, 3), ["logs"] = logs, ["seconds"] = Math.Round(sw.Elapsed.TotalSeconds, 2),
                };
            }
            catch (TargetInvocationException e)
            {
                var inner = e.InnerException ?? e;
                return new Dictionary<string, object>
                {
                    ["success"] = false, ["error"] = inner.GetType().Name + ": " + inner.Message, ["traceback"] = Clip(inner.StackTrace, 1500),
                    ["logs"] = logs,
                };
            }
            finally
            {
                ConsoleLog.Capture = null;
            }
        }

        static string Clip(string s, int n) => s == null || s.Length <= n ? s : s.Substring(0, n);
    }
}
