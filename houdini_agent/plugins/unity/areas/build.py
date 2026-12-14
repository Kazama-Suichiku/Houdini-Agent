# -*- coding: utf-8 -*-
"""构建功能区：unity_build_info（只读）和 unity_build（场景列表、Player Settings、切平台、构建）。

切平台和构建会占住 Unity 主线程几分钟到几小时，比 Bridge 等一个工具的时间长：Unity 侧把它们排到下一帧执行、立即返回，
这里盯着编辑器（ping 里的 main_lag）直到主线程空下来，再读结果。
"""

import time

from houdini_agent.plugins.unity.schema import _fn

TOOLS = [
    _fn("unity_build_info", "只读：当前构建平台（及 Standalone 的 Player / Server 子目标）、这个 Unity 装了哪些平台模块、构建场景列表"
        "（是否启用、文件是否存在）、默认输出路径、Player Settings 要点（公司、产品名、版本、包名、脚本后端 Mono / IL2CPP、API 兼容级别、"
        "裁剪级别、脚本宏、色彩空间、默认分辨率 / 全屏模式、默认图标）和上次构建的结果摘要。last_build=true 返回上次构建的完整报告"
        "（错误 / 警告、最大的文件和资产、耗时最长的步骤）。先 run_skill('unity-build')。",
        {"last_build": {"type": "boolean"}}),
    _fn("unity_build", "构建相关的修改（都要用户确认）。action=set_scenes：scenes 为 [\"Assets/Scenes/Main.unity\" 或 {path, enabled}]，"
        "mode=replace（默认）/ add / remove，或 add_open_scenes=true 加入当前打开的场景；第一个启用的场景是启动场景。"
        "action=set_player_settings：settings 可设 company_name、product_name、version、bundle_id、scripting_backend（mono / il2cpp）、"
        "api_compatibility（net_standard / net_framework）、managed_stripping、il2cpp_configuration、scripting_defines、color_space"
        "（linear / gamma，会重导贴图）、default_screen_width / height、fullscreen_mode、resizable_window、run_in_background、development、"
        "default_icon（贴图路径）；target 指定平台（默认当前平台）。action=switch_target：target（windows / mac / linux / android / ios / "
        "webgl），subtarget（player / server）；会重新导入资产，等它完成才返回；平台模块没装时报错，要用户在 Unity Hub 里装。"
        "action=build：构建播放器，output（默认 <工程>/Builds/<平台>/<产品名>[.exe]）、development、compression（lz4 默认 / lz4hc / none）、"
        "clean、scenes（默认构建列表里启用的场景）、options（其它 BuildOptions 名）；等构建完成（timeout 秒，默认 7200），返回结果、耗时、"
        "磁盘大小、最大的文件和资产、错误 / 警告。构建只用磁盘上的场景：先 unity_save。",
        {"action": {"type": "string", "enum": ["set_scenes", "set_player_settings", "switch_target", "build"]},
         "scenes": {"type": "array", "items": {}}, "mode": {"type": "string", "enum": ["replace", "add", "remove"]},
         "add_open_scenes": {"type": "boolean"}, "settings": {"type": "object"},
         "target": {"type": "string"}, "subtarget": {"type": "string", "enum": ["player", "server"]},
         "output": {"type": "string"}, "development": {"type": "boolean"},
         "compression": {"type": "string", "enum": ["lz4", "lz4hc", "none"]}, "clean": {"type": "boolean"},
         "options": {"type": "array", "items": {"type": "string"}},
         "timeout": {"type": "integer", "description": "等构建 / 切平台的最长秒数，默认 7200"}}, ["action"]),
]

READONLY = {"unity_build_info"}
PARALLEL = {"unity_build_info"}



def _instance(client, pid):
    return next((x for x in client.discover() if int(x.get("pid") or 0) == pid), None)


def _busy(inst):
    return bool(inst.get("reloading") or inst.get("compiling") or float(inst.get("main_lag") or 0) > 1.5)


def _wait(ctx, client, stop, pid, timeout, label, check):
    """等 Unity 主线程空下来再调 check()；check 返回结果（dict）表示完成，返回 None 继续等。"""
    prog = getattr(ctx, "app_tool_progress", None)
    t0 = time.time()
    last = 0.0
    while time.time() - t0 < timeout:
        if stop is not None and stop():
            return {"success": False, "error": "已停止等待；%s仍在 Unity 里进行，完成后用 unity_build_info 查看" % label}
        time.sleep(2.0)
        inst = _instance(client, pid)
        if inst is None:
            return {"success": False, "error": "Unity 编辑器进程没了（%s期间崩溃或被关闭），看 unity_status 的 editor_log" % label}
        if _busy(inst):
            if prog and time.time() - last > 10:
                prog("unity_build", "%s中…已 %d 秒" % (label, time.time() - t0))
                last = time.time()
            continue
        try:
            res = check()
        except client.BridgeBusyError:
            continue
        if res is not None:
            return res
    return {"success": False, "error": "%s超过 %d 秒还没完成；稍后用 unity_build_info 查看" % (label, timeout)}


def handle(ctx, name, kw, client, stop):
    if name == "unity_build_info":
        return client.call("build", {"action": "status" if kw.get("last_build") else "describe"}, should_stop=stop)
    action = kw.get("action")
    if action not in ("switch_target", "build"):
        return None
    inst = client.active()
    if inst is None:
        raise LookupError("no Unity")
    pid = int(inst.get("pid") or 0)
    timeout = int(kw.get("timeout") or 7200)
    res = client.call("build", kw, should_stop=stop)
    if not (isinstance(res, dict) and res.get("success") and res.get("started")):
        return res
    t0 = time.time()

    if action == "switch_target":
        want = res.get("to")
        idle = {"since": None}

        def check_switch():
            d = client.call("build", {"action": "describe"})
            if d.get("active_target") == want:
                return {"success": True, "active_target": want, "switched_from": res.get("from"),
                        "seconds": round(time.time() - t0, 1), "installed_targets": d.get("installed_targets")}
            idle["since"] = idle["since"] or time.time()
            if time.time() - idle["since"] > 30:
                return {"success": False, "error": "Unity 空闲了 30 秒，平台仍是 %s（没切到 %s）；unity_read_console(level='error') 看原因"
                                                   % (d.get("active_target"), want)}
            return None
        return _wait(ctx, client, stop, pid, timeout, "切换平台", check_switch)

    stamp = res.get("requested_at")
    pending = {"since": None}

    def check_build():
        st = client.call("build", {"action": "status"})
        if st.get("requested_at") != stamp:
            return None
        if st.get("state") == "pending":            # scheduled for the next editor update; editor idle and still not started → lost
            pending["since"] = pending["since"] or time.time()
            if time.time() - pending["since"] > 60:
                return {"success": False, "error": "构建排上了但 60 秒内没有开始（脚本重载丢掉了它？），重新调用 unity_build(action='build')"}
            return None
        if st.get("state") in ("done", "failed"):
            st["success"] = st.get("result") == "Succeeded"
            if not st["success"] and "error" not in st:
                errs = (st.get("messages") or {}).get("errors") or []
                st["error"] = "构建失败（%s）：%s" % (st.get("result"), errs[0] if errs else "看 messages / unity_read_console")
            if res.get("notes"):
                st["notes"] = res["notes"]
            return st
        return None
    return _wait(ctx, client, stop, pid, timeout, "构建", check_build)
