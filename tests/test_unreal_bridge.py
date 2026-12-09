# -*- coding: utf-8 -*-
"""UE Bridge（不需要 UE）：用假的 unreal 模块跑真实的 socket 服务，
验证协议、游戏线程派发、忙 / 停止、截图等文件、App 侧发现与工具映射、按工程挑引擎。"""

import json
import os
import sys
import threading
import time
import types
from pathlib import Path

import pytest


@pytest.fixture
def ue_server(tmp_path, monkeypatch):
    fake = types.ModuleType("unreal")
    fake.SystemLibrary = types.SimpleNamespace(get_engine_version=lambda: "5.7.1-test",
                                               get_game_name=lambda: "UETest")
    fake.Paths = types.SimpleNamespace(get_project_file_path=lambda: "proj/UETest.uproject",
                                       convert_relative_path_to_full=lambda p: "D:/" + p)
    fake.log = fake.log_warning = lambda *a: None
    monkeypatch.setitem(sys.modules, "unreal", fake)
    monkeypatch.setenv("HAGENT_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("HAGENT_UE_BRIDGE_PORT", "45370")
    from houdini_agent.plugins.unreal import server, ue_tools
    calls = []

    def fake_dispatch(name, args, stop):
        calls.append(name)
        if name == "sleep":
            end = time.time() + args.get("seconds", 1)
            while time.time() < end:
                if stop.is_set():
                    return {"success": False, "error": "用户已停止执行"}
                time.sleep(0.02)
            return {"success": True, "result": "slept"}
        if name == "shot":
            p = tmp_path / "shot.png"
            threading.Timer(0.3, lambda: p.write_bytes(b"\x89PNGdata")).start()
            return {"success": True, "result": "shot", "_await_file": str(p)}
        return {"success": True, "result": {"echo": args}}

    monkeypatch.setattr(ue_tools, "dispatch", fake_dispatch)
    port = server.start(tick=False)
    alive = [True]

    def pump():                       # 代替 Slate tick：游戏线程每 10ms 转一圈
        while alive[0]:
            server._on_tick()
            time.sleep(0.01)
    th = threading.Thread(target=pump, daemon=True)
    th.start()
    yield server, port, calls, tmp_path
    alive[0] = False
    server.shutdown()


def test_ping_tool_busy_stop_and_registration(ue_server):
    from houdini_agent.bridge.client import BridgeClient, BridgeBusyError
    server, port, calls, tmp = ue_server
    c = BridgeClient(port=port)
    p = c.ping()
    assert p["app"] == "unreal" and p["project"] == "D:/proj/UETest.uproject" and p["main_lag"] is not None
    reg = json.loads(next((tmp / "ue_bridges").glob("*.json")).read_text(encoding="utf-8"))
    assert reg["port"] == port and reg["engine"] == "5.7.1-test"
    assert c.request("execute_tool", {"name": "echo", "args": {"a": 1}})["result"] == {"echo": {"a": 1}}

    # 执行中：ping 照样秒回并报告正在跑的工具；再发工具 → busy；stop → 中断
    out = {}
    th = threading.Thread(target=lambda: out.update(r=c.request("execute_tool", {"name": "sleep", "args": {"seconds": 5}})))
    th.start()
    time.sleep(0.3)
    assert c.ping()["running_tool"] == "sleep"
    with pytest.raises(BridgeBusyError):
        c.request("execute_tool", {"name": "echo", "args": {}})
    assert c.request("stop")["running_tool"] == "sleep"
    th.join(5)
    assert out["r"]["error"] == "用户已停止执行"
    assert c.request("execute_tool", {"name": "echo", "args": {}})["success"]     # 互斥已放开


def test_screenshot_file_is_awaited_off_game_thread(ue_server):
    from houdini_agent.bridge.client import BridgeClient
    server, port, calls, tmp = ue_server
    r = BridgeClient(port=port).request("execute_tool", {"name": "shot", "args": {"timeout": 5}})
    assert r["_image_media_type"] == "image/png" and r["_viewport_image"] and "_await_file" not in r


def test_capture_with_camera_or_frame_needs_new_bridge(monkeypatch):
    from houdini_agent.plugins.unreal import agent_tools, client
    sent = []
    monkeypatch.setattr(client, "active_port", lambda: 45370)
    monkeypatch.setattr(client, "call", lambda name, args=None, timeout=None: sent.append(name) or {"success": True})

    class Old:
        def __init__(self, port):
            pass

        def ping(self, timeout=2.0):
            return {"status": "ok", "bridge_rev": 1}
    monkeypatch.setattr(client, "BridgeClient", Old)
    r = agent_tools.handle(None, "ue_capture_viewport", {"camera": "ShotCam"})
    assert not r["success"] and "重启 UE" in r["error"] and sent == []
    assert agent_tools.handle(None, "ue_capture_viewport", {})["success"] and sent == ["capture_viewport"]


def test_app_side_discovery_and_tool_mapping(ue_server, monkeypatch):
    from houdini_agent.plugins.unreal import agent_tools as u
    from houdini_agent.plugins.unreal import client
    server, port, calls, tmp = ue_server
    # 一个已经不在的实例：登记会被清掉
    (tmp / "ue_bridges" / "99999.json").write_text(json.dumps({"port": 45399, "pid": 99999, "started_at": 1}),
                                                   encoding="utf-8")
    found = client.discover()
    assert [x["port"] for x in found] == [port] and found[0]["active"]
    assert not (tmp / "ue_bridges" / "99999.json").exists()
    r = u.handle(None, "ue_list_actors", {"class_filter": "Light"})
    assert r["result"] == {"echo": {"class_filter": "Light"}} and calls[-1] == "list_actors"
    assert u.handle(None, "ue_setup", {"action": "select", "port": 45399})["success"] is False
    assert u.handle(None, "not_a_ue_tool", {}) is None


def test_not_connected_message(tmp_path, monkeypatch):
    monkeypatch.setenv("HAGENT_STATE_DIR", str(tmp_path))
    from houdini_agent.plugins.unreal import agent_tools as u
    r = u.handle(None, "ue_get_editor_state", {})
    assert not r["success"] and "ue_status" in r["error"] and "ue_setup" in r["error"]


def test_tool_registration_split():
    from houdini_agent.core import app_tools
    names = {t["function"]["name"] for t in app_tools.all_schemas(include_deferred=True)}
    ue = {n for n in names if n.startswith("ue_")}
    assert len(ue) == 44 and ue <= app_tools.deferred_names()
    assert "ue_list_actors" in app_tools.readonly_names() and "ue_delete_actors" not in app_tools.readonly_names()
    assert {"ue_delete_actors", "ue_execute_python", "ue_setup"} <= app_tools.confirm_names()
    # UE 侧工具名与 App 侧 ue_* 一一对应
    import ast
    from pathlib import Path
    ue_side = set()
    for mod in ("ue_tools.py", "ue_material.py", "ue_code.py", "ue_blueprint.py", "ue_widget.py"):
        src = (Path(__file__).resolve().parents[1] / "houdini_agent" / "plugins" / "unreal" / mod).read_text(encoding="utf-8")
        tools_dict = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TOOLS")
        ue_side |= {k.value for k in tools_dict.value.keys if k is not None}
    # App 侧自己处理的：状态 / 启动 / 插件开关 / C++（UE 侧只给它们提供 project_info、code_* 这些内部调用）
    app_only = {"ue_status", "ue_setup", "ue_list_plugins", "ue_set_plugins", "ue_cpp_info", "ue_cpp_new_class",
                "ue_cpp_build", "ue_cpp_restore", "ue_read_log",
                "ue_list_panels", "ue_get_panel", "ue_save_panel", "ue_delete_panel"}   # 场景面板：App 侧存工程文件，UE 侧只读写值
    internal = {"ue_project_info", "ue_code_class_info", "ue_code_live_status", "ue_code_live_compile",
                "ue_trim_memory",   # 内存保护用，不给模型
                "ue_undo_change",   # 改动列表的撤销，不给模型
                "ue_flush_log"}     # 读日志前把缓冲写进文件
    assert {"ue_" + n for n in ue_side} - internal == ue - app_only


def test_launch_paths_let_ue_import_houdini_agent(tmp_path, monkeypatch):
    """launch 给 UE 的 HAGENT_REPO 必须是含 houdini_agent 包的目录；没有 HAGENT_REPO 时启动脚本自己往上找也要找对。"""
    import subprocess
    from houdini_agent.plugins.unreal import setup
    root = setup._python_root()
    assert (root / "houdini_agent" / "__init__.py").is_file()
    assert (setup.boot_dir() / "init_unreal.py").is_file()
    seen = {}
    monkeypatch.setattr(setup, "find_engines", lambda: [{"version": "5.7", "path": str(tmp_path), "editor": str(tmp_path / "UnrealEditor.exe"),
                                                        "source": "launcher", "key": "5.7"}])
    monkeypatch.setattr(subprocess, "Popen", lambda args, cwd=None, env=None: seen.update(env=env))
    setup.launch()
    assert (Path(seen["env"]["HAGENT_REPO"]) / "houdini_agent" / "__init__.py").is_file()
    boot = (setup.boot_dir() / "init_unreal.py").read_text(encoding="utf-8")
    ups = boot.split('os.path.join(os.path.dirname(here)', 1)[1].split(")", 1)[0].count('".."')
    assert (setup.boot_dir().joinpath(*[".."] * ups).resolve() / "houdini_agent").is_dir()


def test_engine_for_project(tmp_path):
    from houdini_agent.plugins.unreal import setup
    engines = [{"version": "5.7", "key": "5.7", "editor": "a"}, {"version": "5.6", "key": "5.6", "editor": "b"},
               {"version": "5.7", "key": "{72C19F61-4F0D-EED1-EE1A-03BC562855FF}", "editor": "src"}]
    p = tmp_path / "X.uproject"
    p.write_text(json.dumps({"EngineAssociation": "5.6"}), encoding="utf-8")
    assert setup.engine_for_project(str(p), engines)["editor"] == "b"
    p.write_text(json.dumps({"EngineAssociation": "{72C19F61-4F0D-EED1-EE1A-03BC562855FF}"}), encoding="utf-8")
    assert setup.engine_for_project(str(p), engines)["editor"] == "src"
    p.write_text(json.dumps({"EngineAssociation": "4.27"}), encoding="utf-8")
    assert setup.engine_for_project(str(p), engines) is None
    assert setup._contains("C:/a;" + str(tmp_path), tmp_path) and not setup._contains("C:/a", tmp_path)


def _log_file(tmp_path, *lines):
    proj = tmp_path / "Proj" / "Proj.uproject"
    proj.parent.mkdir(parents=True, exist_ok=True)
    proj.write_text("{}", encoding="utf-8")
    log = tmp_path / "Proj" / "Saved" / "Logs" / "Proj.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return str(proj), log


def test_startup_log_stages_and_failures(tmp_path):
    from houdini_agent.plugins.unreal import setup
    proj, log = _log_file(tmp_path, "LogInit: old run")
    os.utime(log, (time.time() - 3600, time.time() - 3600))         # 上次运行留下的日志：不算
    s = setup.StartupLog(proj, time.time())
    s.poll()
    assert not s.started and "等待它写出日志" in s.stage()
    _log_file(tmp_path, "LogInit: Display: loading modules")
    s.poll()
    assert "初始化引擎" in s.stage()
    _log_file(tmp_path, "LogShaderCompilers: Display: Jobs were issued")
    s.poll()
    assert "编译着色器" in s.stage()
    _log_file(tmp_path, "LogUnrealEdMisc: Total Editor Startup Time, took 10.5")
    s.poll()
    assert "等待 Houdini Agent Bridge" in s.stage() and not s.failure
    _log_file(tmp_path, "LogPython: Warning: [Houdini Agent] UE bridge failed to start: ModuleNotFoundError(\"No module named 'houdini_agent'\")")
    s.poll()
    assert "Bridge 启动失败" in s.failure and "houdini_agent" in s.failure
    proj2, _ = _log_file(tmp_path / "b", "LogWindows: Error: === Critical error: ===")
    c = setup.StartupLog(proj2, time.time() - 5)
    c.poll()
    assert c.failure == "UE 崩溃了"


def test_wait_for_bridge_fails_fast_stops_and_reports(tmp_path, monkeypatch):
    from houdini_agent.plugins.unreal import client, setup
    monkeypatch.setattr(client, "discover", lambda: [])
    monkeypatch.setattr(time, "sleep", lambda s: None)
    proj, log = _log_file(tmp_path, "LogPython: Warning: [Houdini Agent] UE bridge failed to start: boom")
    state, info = setup.wait_for_bridge(proj, timeout=30)
    assert state == "failed" and "boom" in info and str(log) in info

    class Dead:
        returncode = 3

        def poll(self):
            return 3
    state, info = setup.wait_for_bridge("", timeout=30, proc=Dead())
    assert state == "failed" and "退出码 3" in info
    seen = []
    state, _ = setup.wait_for_bridge("", timeout=30, progress=seen.append, should_stop=lambda: len(seen) > 0)
    assert state == "stopped" and seen == ["UE 进程已启动，等待它写出日志"]
    assert setup.wait_for_bridge("", timeout=-1)[0] == "timeout"


def test_launch_tool_reports_failure_instead_of_waiting(monkeypatch):
    from houdini_agent.plugins.unreal import agent_tools, client, setup
    monkeypatch.setattr(client, "discover", lambda: [])
    monkeypatch.setattr(setup, "launch", lambda project, engine: ({"version": "5.7"}, None))
    monkeypatch.setattr(setup, "wait_for_bridge", lambda *a, **k: ("failed", "UE 里的 Houdini Agent Bridge 启动失败：X"))
    r = agent_tools.handle(None, "ue_setup", {"action": "launch"})
    assert not r["success"] and "启动失败" in r["error"]
    monkeypatch.setattr(setup, "wait_for_bridge", lambda *a, **k: ("connected", {"port": 45300}))
    assert "45300" in agent_tools.handle(None, "ue_setup", {"action": "launch"})["result"]


def test_dangerous_console_commands_refused(monkeypatch):
    from houdini_agent.plugins.unreal import agent_tools, client
    sent = []
    monkeypatch.setattr(client, "call", lambda name, args=None, timeout=None: sent.append(args) or {"success": True})
    for cmd in ("FreezeRendering", "debug crash", "stat fps; freezerendering", "QUIT_EDITOR", "gpucrash"):
        r = agent_tools.handle(None, "ue_run_console_command", {"command": cmd})
        assert not r["success"] and "已拒绝" in r["error"], cmd
    assert sent == []
    assert agent_tools.handle(None, "ue_run_console_command", {"command": "stat fps"})["success"] and len(sent) == 1


def test_ue_loads_helper_plugin_from_a_copy_outside_the_install(tmp_path, monkeypatch):
    """UE 运行时锁着插件 DLL；从安装目录直接加载会让应用更新替换不了它，所以 launch 用用户目录里的副本。"""
    from houdini_agent.plugins.unreal import setup
    import houdini_agent.utils.app_dirs as app_dirs
    src = tmp_path / "bundle" / "HoudiniAgentUE"
    (src / "Binaries" / "Win64").mkdir(parents=True)
    (src / "HoudiniAgentUE.uplugin").write_text('{"VersionName": "1"}')
    (src / "Binaries" / "Win64" / "x.dll").write_bytes(b"v1")
    monkeypatch.setattr(setup, "helper_plugin", lambda engine: src / "HoudiniAgentUE.uplugin")
    monkeypatch.setattr(app_dirs, "data_root", lambda: tmp_path / "data")
    eng = {"version": "5.7.1"}
    p1 = setup.runtime_helper_plugin(eng)
    assert p1.is_file() and (tmp_path / "data" / "ue_plugin") in p1.parents
    assert (p1.parent / "Binaries" / "Win64" / "x.dll").read_bytes() == b"v1"
    assert setup.runtime_helper_plugin(eng) == p1                     # 内容没变：复用同一份
    (src / "Binaries" / "Win64" / "x.dll").write_bytes(b"v2")
    p2 = setup.runtime_helper_plugin(eng)
    assert p2 != p1 and (p2.parent / "Binaries" / "Win64" / "x.dll").read_bytes() == b"v2"
    assert not p1.parent.parent.exists()                              # 没被占用的旧副本清掉
