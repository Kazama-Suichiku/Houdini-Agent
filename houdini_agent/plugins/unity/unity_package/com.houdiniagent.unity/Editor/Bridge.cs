// Houdini Agent bridge for the Unity Editor.
//
// Same protocol as the Houdini / Unreal bridges: one JSON request per line {"id","action","payload"},
// one JSON reply per line {"success", "result" | "error", "busy"?}.
//  - ping / stop are answered on the socket thread, so they reply even while the main thread is busy.
//  - execute_tool runs on the main thread (EditorApplication.update), one at a time; when a tool is
//    already running the request is refused as busy instead of queued.
//  - Every editor registers <data_root>/unity_bridges/<pid>.json. Before a domain reload the
//    registration is kept with reloading=true so the app waits instead of treating it as gone.
//  - Nothing starts unless Houdini Agent's data folder exists on this machine, so teammates who pull a
//    project with this package don't get a listening port.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using Debug = UnityEngine.Debug;

namespace HoudiniAgent.Unity
{
    [InitializeOnLoad]
    public static class Bridge
    {
        public const int Rev = 2;
        const int BasePort = 45400;
        const int PortSpan = 20;
        const string PortKey = "HoudiniAgent.BridgePort";

        class Job
        {
            public Func<object> Fn;
            public object Result;
            public readonly ManualResetEventSlim Done = new ManualResetEventSlim(false);
        }

        static TcpListener _listener;
        static Thread _acceptThread;
        static int _port;
        static string _regPath;
        static readonly Queue<Job> Jobs = new Queue<Job>();
        static readonly object JobsLock = new object();
        static int _inflight;
        static volatile string _runningTool = "";
        static long _runningSince;
        static long _lastTick;
        static readonly double StartedAt = (DateTime.UtcNow - new DateTime(1970, 1, 1)).TotalSeconds;

        // Snapshot of main-thread state for ping (read from the socket thread).
        static volatile string _unityVersion = "";
        static volatile string _projectPath = "";
        static volatile string _projectName = "";
        static volatile string _scene = "";
        static volatile bool _compiling;
        static volatile bool _playing;

        public static volatile bool StopRequested;

        static Bridge()
        {
            string root = DataRoot();
            if (!Directory.Exists(root)) return;
            // Asset import worker processes load editor assemblies too; they must not register as this project's editor.
            if (AssetDatabase.IsAssetImportWorkerProcess()) return;
            _unityVersion = Application.unityVersion;
            _projectPath = Path.GetDirectoryName(Application.dataPath);
            _projectName = Path.GetFileName(_projectPath);
            EditorApplication.update += Tick;
            AssemblyReloadEvents.beforeAssemblyReload += () => Shutdown(true);
            EditorApplication.quitting += () => Shutdown(false);
            CSharpRunner.Init();
            ConsoleLog.Install();
            CompileWatch.Install();
            try
            {
                Start();
            }
            catch (Exception e)
            {
                Debug.LogWarning("[Houdini Agent] bridge did not start: " + e.Message);
            }
        }

        public static string DataRoot()
        {
            string over = Environment.GetEnvironmentVariable("HAGENT_STATE_DIR");
            if (!string.IsNullOrEmpty(over)) return over;
            string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            switch (Application.platform)
            {
                case RuntimePlatform.WindowsEditor:
                    string la = Environment.GetEnvironmentVariable("LOCALAPPDATA");
                    return Path.Combine(string.IsNullOrEmpty(la) ? Path.Combine(home, "AppData", "Local") : la, "HoudiniAgent");
                case RuntimePlatform.OSXEditor:
                    return Path.Combine(home, "Library", "Application Support", "HoudiniAgent");
                default:
                    string xdg = Environment.GetEnvironmentVariable("XDG_DATA_HOME");
                    return Path.Combine(string.IsNullOrEmpty(xdg) ? Path.Combine(home, ".local", "share") : xdg, "HoudiniAgent");
            }
        }

        static long Now() => Stopwatch.GetTimestamp();
        static double Seconds(long ticks) => ticks / (double)Stopwatch.Frequency;

        // ─────────────────────────── start / register ───────────────────────────

        static void Start()
        {
            // After a domain reload take the same port again, so the app keeps talking to this editor on it.
            // No exclusive-address mode: on Windows that refuses the port while closed connections sit in TIME_WAIT.
            int previous = SessionState.GetInt(PortKey, 0);
            var ports = new List<int>();
            if (previous >= BasePort && previous < BasePort + PortSpan) ports.Add(previous);
            for (int p = BasePort; p < BasePort + PortSpan; p++)
                if (p != previous) ports.Add(p);
            foreach (int p in ports)
            {
                try
                {
                    var l = new TcpListener(IPAddress.Loopback, p);
                    l.Start();
                    _listener = l;
                    _port = p;
                    break;
                }
                catch (SocketException)
                {
                }
            }
            if (_listener == null) throw new Exception("ports " + BasePort + "-" + (BasePort + PortSpan - 1) + " are all in use");
            SessionState.SetInt(PortKey, _port);
            _lastTick = Now();
            _acceptThread = new Thread(AcceptLoop) { IsBackground = true, Name = "HoudiniAgentUnityBridge" };
            _acceptThread.Start();
            Register(false);
            Console.WriteLine("[Houdini Agent] Unity bridge listening on 127.0.0.1:" + _port);   // editor log only, not the Console window
        }

        static void Register(bool reloading)
        {
            string dir = Path.Combine(DataRoot(), "unity_bridges");
            Directory.CreateDirectory(dir);
            int pid = Process.GetCurrentProcess().Id;
            _regPath = Path.Combine(dir, pid + ".json");
            var data = new Dictionary<string, object>
            {
                ["pid"] = pid, ["port"] = _port, ["started_at"] = StartedAt, ["bridge_rev"] = Rev,
                ["unity"] = _unityVersion, ["project"] = _projectPath, ["project_name"] = _projectName,
                ["reloading"] = reloading,
            };
            File.WriteAllText(_regPath, Json.Write(data), new UTF8Encoding(false));
        }

        static void Shutdown(bool reloading)
        {
            try { _listener?.Stop(); } catch { }
            _listener = null;
            ConsoleLog.Save();
            try
            {
                if (_regPath == null) return;
                if (reloading) Register(true);
                else File.Delete(_regPath);
            }
            catch { }
        }

        // ─────────────────────────── main thread ───────────────────────────

        static void Tick()
        {
            _lastTick = Now();
            _compiling = EditorApplication.isCompiling;
            _playing = EditorApplication.isPlaying;
            _scene = EditorSceneManager.GetActiveScene().path;
            Job job = null;
            lock (JobsLock)
            {
                if (Jobs.Count > 0) job = Jobs.Dequeue();
            }
            if (job == null) return;
            try
            {
                job.Result = job.Fn();
            }
            catch (Exception e)
            {
                job.Result = new Dictionary<string, object>
                {
                    ["success"] = false, ["error"] = e.GetType().Name + ": " + e.Message, ["traceback"] = Trim(e.ToString(), 1500),
                };
            }
            finally
            {
                _lastTick = Now();
                job.Done.Set();
            }
        }

        static string Trim(string s, int n) => s.Length <= n ? s : s.Substring(0, n);

        // ─────────────────────────── socket thread ───────────────────────────

        static void AcceptLoop()
        {
            var l = _listener;
            while (l != null)
            {
                TcpClient c;
                try
                {
                    c = l.AcceptTcpClient();
                }
                catch
                {
                    return;
                }
                ThreadPool.QueueUserWorkItem(_ => Handle(c));
            }
        }

        static void Handle(TcpClient client)
        {
            using (client)
            {
                try
                {
                    var stream = client.GetStream();
                    var reader = new StreamReader(stream, new UTF8Encoding(false));
                    string line = reader.ReadLine();
                    if (string.IsNullOrEmpty(line)) return;
                    Dictionary<string, object> reply;
                    object id = null;
                    try
                    {
                        var req = (Dictionary<string, object>)Json.Parse(line);
                        req.TryGetValue("id", out id);
                        string action = req.TryGetValue("action", out var a) ? a as string : "";
                        var payload = req.TryGetValue("payload", out var p) ? p as Dictionary<string, object> : null;
                        payload = payload ?? new Dictionary<string, object>();
                        if (action == "ping") reply = Ok(id, Ping());
                        else if (action == "stop") reply = Ok(id, Stop());
                        else if (action == "execute_tool") reply = ExecuteTool(id, payload);
                        else throw new Exception("unknown action: " + action);
                    }
                    catch (Exception e)
                    {
                        reply = new Dictionary<string, object> { ["id"] = id, ["success"] = false, ["error"] = e.Message, ["traceback"] = e.ToString() };
                    }
                    byte[] bytes = new UTF8Encoding(false).GetBytes(Json.Write(reply) + "\n");
                    stream.Write(bytes, 0, bytes.Length);
                    stream.Flush();
                }
                catch
                {
                }
            }
        }

        static Dictionary<string, object> Ok(object id, object result) =>
            new Dictionary<string, object> { ["id"] = id, ["success"] = true, ["result"] = result };

        static Dictionary<string, object> Ping()
        {
            var info = new Dictionary<string, object>
            {
                ["status"] = "ok", ["app"] = "unity", ["pid"] = Process.GetCurrentProcess().Id, ["port"] = _port,
                ["bridge_rev"] = Rev, ["unity"] = _unityVersion, ["project"] = _projectPath, ["project_name"] = _projectName,
                ["scene"] = _scene, ["compiling"] = _compiling, ["playing"] = _playing,
                ["main_lag"] = Math.Round(Seconds(Now() - _lastTick), 1),
            };
            string running = _runningTool;
            if (!string.IsNullOrEmpty(running))
            {
                info["running_tool"] = running;
                info["running_for"] = Math.Round(Seconds(Now() - _runningSince), 1);
            }
            return info;
        }

        static Dictionary<string, object> Stop()
        {
            StopRequested = true;
            return new Dictionary<string, object> { ["running_tool"] = _runningTool };
        }

        static Dictionary<string, object> ExecuteTool(object id, Dictionary<string, object> payload)
        {
            string name = payload.TryGetValue("name", out var n) ? n as string : "";
            var args = payload.TryGetValue("args", out var a) ? a as Dictionary<string, object> : null;
            args = args ?? new Dictionary<string, object>();
            if (string.IsNullOrEmpty(name)) throw new Exception("missing tool name");
            if (Interlocked.CompareExchange(ref _inflight, 1, 0) != 0)
                return Busy(id, string.Format("Unity 正忙：上一个工具（{0}，已 {1:0} 秒）还没在主线程完成。等它完成后再继续。",
                    _runningTool, Seconds(Now() - _runningSince)));
            _runningTool = name;
            _runningSince = Now();
            StopRequested = false;
            bool releaseLater = false;
            try
            {
                Func<object> fn;
                double wait = 120;
                if (name == "execute_csharp")
                {
                    // Compile here on the socket thread; only loading and running the result needs the main thread.
                    var compiled = CSharpRunner.Compile(args);
                    if (compiled.Error != null) return Ok(id, compiled.Error);
                    fn = () => { NewUndoStep("execute_csharp"); return CSharpRunner.Run(compiled); };
                    wait = Math.Max(10, Tools.Num(args, "timeout", 60) + 15);
                }
                else
                {
                    fn = () => { NewUndoStep(name); return Tools.Dispatch(name, args); };
                }
                var job = new Job { Fn = fn };
                lock (JobsLock) Jobs.Enqueue(job);
                if (!job.Done.Wait(TimeSpan.FromSeconds(wait)))
                {
                    releaseLater = true;
                    ThreadPool.QueueUserWorkItem(_ =>
                    {
                        job.Done.Wait();
                        _runningTool = "";
                        Interlocked.Exchange(ref _inflight, 0);
                    });
                    return Busy(id, string.Format("Unity 在 {0:0} 秒内没有完成 {1}（主线程可能在导入资产、编译或有弹窗；"
                        + "编辑器在后台时也可能暂停刷新）。调用可能仍在执行，先用只读工具确认结果，不要重复发起。", wait, name));
                }
                return Ok(id, job.Result);
            }
            finally
            {
                if (!releaseLater)
                {
                    _runningTool = "";
                    Interlocked.Exchange(ref _inflight, 0);
                }
            }
        }

        // One tool call = one undo step: without input events between calls Unity would merge consecutive calls.
        static void NewUndoStep(string tool)
        {
            Undo.IncrementCurrentGroup();
            Undo.SetCurrentGroupName("Houdini Agent: " + tool);
        }

        static Dictionary<string, object> Busy(object id, string msg) =>
            new Dictionary<string, object> { ["id"] = id, ["success"] = false, ["busy"] = true, ["error"] = msg };
    }
}
