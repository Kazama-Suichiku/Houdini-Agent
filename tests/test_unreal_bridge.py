# -*- coding: utf-8 -*-
"""UE Bridge（不需要 UE）：用假的 unreal 模块跑真实的 socket 服务，
验证协议、游戏线程派发、忙 / 停止、截图等文件、App 侧发现与工具映射、按工程挑引擎。"""

import json
import os
import sys
import threading
import time
import types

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
    assert len(ue) == 22 and ue <= app_tools.deferred_names()
    assert "ue_list_actors" in app_tools.readonly_names() and "ue_delete_actors" not in app_tools.readonly_names()
    assert {"ue_delete_actors", "ue_execute_python", "ue_setup"} <= app_tools.confirm_names()
    # UE 侧工具名与 App 侧 ue_* 一一对应
    import ast
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "houdini_agent" / "plugins" / "unreal" / "ue_tools.py").read_text(encoding="utf-8")
    tools_dict = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TOOLS")
    ue_side = {k.value for k in tools_dict.value.keys}
    assert {"ue_" + n for n in ue_side} - {"ue_project_info"} == ue - {"ue_status", "ue_setup", "ue_list_plugins", "ue_set_plugins"}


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
