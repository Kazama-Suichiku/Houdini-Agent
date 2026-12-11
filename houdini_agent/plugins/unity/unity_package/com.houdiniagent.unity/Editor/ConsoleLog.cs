// Console messages for unity_read_console, kept across domain reloads (SessionState) and numbered so the
// agent can read only what is new. CompileWatch keeps the last script compilation's errors / warnings.
using System;
using System.Collections.Generic;
using System.Linq;
using UnityEditor;
using UnityEditor.Compilation;
using UnityEngine;

namespace HoudiniAgent.Unity
{
    public static class ConsoleLog
    {
        const string Key = "HoudiniAgent.ConsoleLog";
        const int Max = 1000;
        static readonly object Lock = new object();
        static List<Dictionary<string, object>> _entries = new List<Dictionary<string, object>>();
        static long _seq;
        static bool _installed;

        // Collects Debug.Log output while a C# snippet runs (set by CSharpRunner on the main thread).
        public static List<string> Capture;

        public static void Install()
        {
            if (_installed) return;
            _installed = true;
            Load();
            Application.logMessageReceivedThreaded += OnLog;
        }

        static void OnLog(string message, string stack, LogType type)
        {
            string level = type == LogType.Log ? "log" : type == LogType.Warning ? "warning" : "error";
            lock (Lock)
            {
                var e = new Dictionary<string, object>
                {
                    ["seq"] = ++_seq, ["level"] = level, ["type"] = type.ToString(), ["message"] = Clip(message, 4000),
                    ["time"] = DateTime.Now.ToString("HH:mm:ss"),
                };
                if (level != "log" && !string.IsNullOrEmpty(stack)) e["stack"] = Clip(stack, 1500);
                _entries.Add(e);
                if (_entries.Count > Max) _entries.RemoveRange(0, _entries.Count - Max);
                Capture?.Add("[" + level + "] " + message);
            }
        }

        static string Clip(string s, int n) => s == null || s.Length <= n ? s : s.Substring(0, n) + "…";

        public static void Save()
        {
            lock (Lock) SessionState.SetString(Key, Json.Write(new Dictionary<string, object> { ["seq"] = _seq, ["entries"] = _entries }));
        }

        static void Load()
        {
            string raw = SessionState.GetString(Key, "");
            if (string.IsNullOrEmpty(raw)) return;
            try
            {
                var d = (Dictionary<string, object>)Json.Parse(raw);
                _seq = Convert.ToInt64(d["seq"]);
                _entries = ((List<object>)d["entries"]).Cast<Dictionary<string, object>>().ToList();
            }
            catch
            {
                _entries = new List<Dictionary<string, object>>();
            }
        }

        public static long LastSeq
        {
            get { lock (Lock) return _seq; }
        }

        public static List<Dictionary<string, object>> Read(long after, string level, string filter, int limit)
        {
            lock (Lock)
            {
                IEnumerable<Dictionary<string, object>> q = _entries.Where(e => Convert.ToInt64(e["seq"]) > after);
                if (level == "error") q = q.Where(e => (string)e["level"] == "error");
                else if (level == "warning") q = q.Where(e => (string)e["level"] != "log");
                if (!string.IsNullOrEmpty(filter))
                    q = q.Where(e => ((string)e["message"]).IndexOf(filter, StringComparison.OrdinalIgnoreCase) >= 0);
                var list = q.ToList();
                return list.Skip(Math.Max(0, list.Count - limit)).ToList();
            }
        }
    }

    public static class CompileWatch
    {
        const string Key = "HoudiniAgent.LastCompile";
        static bool _installed;
        static List<Dictionary<string, object>> _messages = new List<Dictionary<string, object>>();
        static string _started = "";

        public static void Install()
        {
            if (_installed) return;
            _installed = true;
            CompilationPipeline.compilationStarted += _ =>
            {
                _messages = new List<Dictionary<string, object>>();
                _started = DateTime.Now.ToString("HH:mm:ss");
                Persist(false);
            };
            CompilationPipeline.assemblyCompilationFinished += (asm, msgs) =>
            {
                foreach (var m in msgs)
                {
                    if (m.type != CompilerMessageType.Error && m.type != CompilerMessageType.Warning) continue;
                    if (_messages.Count >= 200) break;
                    _messages.Add(new Dictionary<string, object>
                    {
                        ["type"] = m.type == CompilerMessageType.Error ? "error" : "warning", ["assembly"] = System.IO.Path.GetFileName(asm),
                        ["file"] = m.file, ["line"] = m.line, ["column"] = m.column, ["message"] = m.message,
                    });
                }
            };
            CompilationPipeline.compilationFinished += _ => Persist(true);
        }

        static void Persist(bool finished)
        {
            SessionState.SetString(Key, Json.Write(new Dictionary<string, object>
            {
                ["started"] = _started, ["finished"] = finished ? DateTime.Now.ToString("HH:mm:ss") : "", ["messages"] = _messages,
            }));
        }

        public static Dictionary<string, object> Last()
        {
            string raw = SessionState.GetString(Key, "");
            if (string.IsNullOrEmpty(raw)) return new Dictionary<string, object> { ["started"] = "", ["messages"] = new List<object>() };
            return (Dictionary<string, object>)Json.Parse(raw);
        }
    }
}
