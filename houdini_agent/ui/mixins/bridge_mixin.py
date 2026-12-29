# -*- coding: utf-8 -*-
"""ControllerBridgeMixin — extracted from controller.py."""

import json
import os
import time
import threading
import uuid
from PySide6.QtCore import Slot

from .. import session_runtime as _srt
from ..controller_shared import _BRIDGE_LOST_MSG
from ...bridge.client import BridgeBusyError


class ControllerBridgeMixin:
    # 只读 Houdini 工具白名单：其余所有经 Bridge 派发的工具默认视为可能修改场景，
    # 必须通过本轮目标实例/场景锁（_turn_bridge_target）校验后才允许执行。
    _BRIDGE_READONLY_TOOLS = frozenset({
        "get_network_structure", "get_node_parameters", "list_children",
        "read_selection", "search_node_types",
        "find_nodes_by_param", "check_errors", "get_node_inputs",
        "get_node_positions", "list_network_boxes",
        "search_local_doc", "get_houdini_node_doc",
        "search_memory", "capture_viewport", "verify_and_summarize",
        "perf_start_profile", "perf_stop_and_report",
    })
    def _is_bridge_mode(self):
        return getattr(self._session, "bridge", None) is not None

    def _active_houdini_instance(self):
        for inst in self._houdini_instances:
            if inst.get("active"):
                return inst
        return self._houdini_instances[0] if self._houdini_instances else None

    # ---- 已连接的软件（Houdini + 插件：UE…），core/hosts.py ----
    def _set_connected_apps(self, apps):
        from ...core import hosts as _hosts
        ui = [{"id": a["id"], "name": a["name"],
               "label": (str(self._get_active_instance_label() or "") if a["id"] == "houdini" else "")
               or _hosts.short_label(a)} for a in apps]
        if ui != self._connected_apps:
            self._connected_apps = ui
            self.appsChanged.emit()

    def _poll_apps(self):
        """定时（主线程触发，后台线程探测）：插件软件的连接状态可能要几百毫秒的本机探测。"""
        if self._apps_polling:
            return
        self._apps_polling = True

        def work():
            try:
                from ...core import hosts as _hosts
                self._set_connected_apps(_hosts.connected_apps(self))
            except Exception as e:
                print("[apps] poll failed:", e)
            finally:
                self._apps_polling = False

        threading.Thread(target=work, name="HAgentAppsPoll", daemon=True).start()

    def _apps_turn_start(self):
        """每轮开始（worker 线程）：连接提醒交给会话，连上的插件软件的常用工具直接可用。"""
        try:
            from ...core import hosts as _hosts
            self._set_connected_apps(_hosts.turn_start(self))
        except Exception as e:
            print("[apps] turn start failed:", e)

    def update_houdini_instances(self, instances):
        """UI 线程：更新多实例列表（由协调器心跳或扫描线程回传）。"""
        clean = [dict(x) for x in (instances or []) if isinstance(x, dict)]
        if clean != self._houdini_instances:
            self._houdini_instances = clean
            self.houdiniInstancesChanged.emit()
            self._poll_apps()
        active = self._active_houdini_instance()
        if active:
            new_path = active.get("path") or self._scene_path
            new_sel = active.get("selection") or self._scene_sel
            if new_path != self._scene_path or new_sel != self._scene_sel:
                self._scene_path = new_path
                self._scene_sel = new_sel
                self.sceneChanged.emit()

    @Slot(str)
    def _on_instances_scanned(self, js):
        self._scanning_instances = False
        try:
            items = json.loads(js) if js else []
        except Exception:
            items = []
        if isinstance(items, list):
            self.update_houdini_instances(items)

    @Slot()
    def scanHoudiniInstances(self):
        """后台异步扫描本机全部在线 Houdini 实例。"""
        if not self._is_bridge_mode() or self._scanning_instances:
            return
        self._scanning_instances = True

        def work():
            try:
                from houdini_agent.bridge import doctor
                items = doctor.discover_all_bridges(include_context=True)
            except Exception:
                items = []
            try:
                self._sigInstances.emit(json.dumps(items, ensure_ascii=False, default=str))
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    @Slot(result="QVariantList")
    def houdiniInstanceItems(self):
        """ContextBar 实例切换下拉菜单项。"""
        items = []
        for inst in self._houdini_instances:
            lbl = inst.get("label") or ("Houdini :%s" % inst.get("port", ""))
            # 同名 .hip（如两个 untitled.hip）时附加端口号以便一眼区分
            same_label = sum(1 for x in self._houdini_instances if x.get("label") == lbl) > 1
            if same_label:
                lbl = "%s  (:%s)" % (lbl, inst.get("port", ""))
            items.append({
                "label": lbl,
                "val": str(inst.get("port", "")),
                "checked": bool(inst.get("active")),
            })
        if not items:
            items.append({"label": self.tr("没有已连接的 Houdini 实例"), "val": "__refresh__", "checked": False})
        items.append({"sep": True})
        items.append({"label": self.tr("刷新实例列表"), "val": "__refresh__", "checked": False})
        items.append({"label": self.tr("启动另一个 Houdini…"), "val": "__launch__", "checked": False})
        return items

    @Slot(str)
    def selectHoudiniInstance(self, val):
        v = str(val or "").strip()
        if v == "__refresh__":
            self.scanHoudiniInstances()
            self.refreshContext()
            return
        if v == "__launch__":
            self.requestLaunchAnotherHoudini.emit()
            return
        if not v.isdigit():
            return
        port = int(v)
        try:
            from houdini_agent.bridge import doctor
            doctor.adopt_port(port)
        except Exception:
            return
        chosen_lbl = ":%d" % port
        for inst in self._houdini_instances:
            inst["active"] = (int(inst.get("port") or 0) == port)
            if inst["active"]:
                chosen_lbl = inst.get("label") or chosen_lbl
        self.houdiniInstancesChanged.emit()
        self.toast.emit(self.tr("已切换到 ") + chosen_lbl)
        self.refreshContext()

    @staticmethod
    def _same_hip(a, b):
        na = os.path.normcase(os.path.normpath(str(a or "").strip())) if a else ""
        nb = os.path.normcase(os.path.normpath(str(b or "").strip())) if b else ""
        return na == nb

    @Slot(str, str)
    def focusNode(self, path, hip=""):
        """在 Houdini 里定位节点。hip 是这个路径所属的场景（产生它的那条回复当时的 .hip）：
        与当前场景不同时，先切到已打开它的 Houdini 实例；都没打开就问用户要不要在当前 Houdini 里打开它。"""
        p = str(path or "").strip()
        # web links are not node paths — open them in the browser
        if p.startswith(("http://", "https://", "www.")):
            url = p if "://" in p else ("https://" + p)
            self._open_browser(url)
            return
        want = str(hip or "").strip()
        if want and not self._same_hip(want, self.app_active_hip()):
            inst = next((i for i in self._houdini_instances if self._same_hip(want, i.get("hip_path"))), None)
            if inst is not None:
                self.selectHoudiniInstance(str(inst.get("port", "")))
            else:
                self._offer_open_hip_for_node(p, want)
                return
        self._focus_node_now(p)

    def _offer_open_hip_for_node(self, path, hip):
        cur = os.path.basename(self.app_active_hip()) or self.tr("（未连接 Houdini）")
        name = os.path.basename(hip)
        if not os.path.isfile(hip):
            self.toast.emit(self.tr("%s 属于场景 %s，这个文件已不存在（可能从未保存过），当前打开的是 %s")
                            % (path, name, cur))
            return

        def do_open():
            if self._running:
                self.toast.emit(self.tr("Agent 正在运行，等这一轮结束再切换场景"))
                return

            def work():
                from houdini_agent.core.app_tools.checkpoints import _open_hip
                res = _open_hip(self, {"file_path": hip})
                if not (isinstance(res, dict) and res.get("success")):
                    self.toast.emit(self.tr("打开 %s 失败：%s") % (name, (res or {}).get("error") or ""))
                    return
                # 心跳要过一会儿才会报新场景：先把当前实例记成新 .hip，后续点击不再重复询问
                for inst in self._houdini_instances:
                    if inst.get("active"):
                        inst["hip_path"] = hip
                        inst["hip_name"] = name
                self.houdiniInstancesChanged.emit()
                self._focus_node_now(path)
            threading.Thread(target=work, daemon=True).start()

        self._request_confirm(
            "节点在另一个场景里",
            self.tr("%s 是在 %s 里的节点，当前 Houdini 打开的是 %s。\n\n"
                    "要在当前 Houdini 里打开 %s 并定位到这个节点吗？当前场景有未保存的修改时，会先自动存一份检查点。")
            % (path, name, cur, name),
            do_open)

    def _focus_node_now(self, p):
        # 在 Houdini 里选中节点并让网络编辑器跳过去（经 Bridge，后台线程执行，不卡界面）
        code = (
            "_n = hou.node(%r)\n"
            "if _n is None:\n"
            "    _result = False\n"
            "else:\n"
            "    _n.setCurrent(True, clear_all_selected=True)\n"
            "    _ed = hou.ui.curDesktop().paneTabOfType(hou.paneTabType.NetworkEditor)\n"
            "    if _ed is not None and _n.parent() is not None:\n"
            "        _ed.cd(_n.parent().path())\n"
            "        _ed.homeToSelection()\n"
            "    _result = True\n" % p)

        def work():
            res = self.app_houdini_python(code, timeout=10)
            if not (isinstance(res, dict) and res.get("success")):
                self.toast.emit("定位节点失败：%s" % ((res or {}).get("error") or "Houdini 未连接"))
            elif res.get("value") is False:
                self.toast.emit("找不到节点：" + p)
        threading.Thread(target=work, daemon=True).start()

    @Slot()
    def refreshContext(self):
        ctx = None
        try:
            bridge = getattr(getattr(self._session, "bridge", None), "scene_context", None)
            ctx = bridge() if bridge else None
        except Exception:
            ctx = None
        if isinstance(ctx, dict):
            self._scene_path = ctx.get("path") or "/obj"
            self._scene_sel = ctx.get("selection") or "未选择节点"
        else:
            self._scene_sel = "Houdini 未连接"
            self.scanHoudiniInstances()
        self.sceneChanged.emit()

    def _heal_bridge(self):
        """ping 失败后的静默自愈：扫描候选端口找活着的 Bridge 并固化端口。
        运行在工具执行线程（localhost 扫描 <1 秒），成功后刷新上下文条。"""
        try:
            from houdini_agent.bridge import doctor
            port, _info = doctor.ensure_connected()
        except Exception:
            return False
        if port:
            self._sigCtxRefresh.emit()
            return True
        return False

    def _probe_current_bridge_target(self):
        """读取当前活跃 Bridge 的会话与场景指纹（port / pid / hip_path / hip_name / houdini）。"""
        bridge = getattr(self._session, "bridge", None)
        if bridge is None:
            return None
        # 只用 ping：它在 socket 线程回答、带缓存的 .hip 信息；scene_context 要排主线程，
        # 主线程一忙（cook / 存盘 / 弹窗）就超时，会被误判成断连。
        info = None
        try:
            ping = bridge.ping()
            if isinstance(ping, dict) and ping.get("status") == "ok":
                info = ping
        except Exception:
            info = None
        if not isinstance(info, dict):
            return None
        if info.get("unresponsive"):
            locked = getattr(self, "_turn_bridge_target", None)
            same = isinstance(locked, dict) and (
                (info.get("pid") and locked.get("pid") == info.get("pid"))
                or (not info.get("pid") and locked.get("port") == info.get("port")))
            if same:
                return dict(locked)
            return {"port": int(info.get("port") or 0), "pid": info.get("pid") or None,
                    "hip_path": "", "hip_name": "", "houdini": str(info.get("houdini") or "")}
        self._check_bridge_rev(info)
        hip_path = str(info.get("hip_path") or "").strip()
        hip_name = str(info.get("hip_name") or "").strip() or (os.path.basename(hip_path) if hip_path else "")
        # 记录版本供 skills 版本过滤（labs-nodes-houdini-XX 等按版本注册）
        global_version = str(info.get("houdini") or "").strip()
        if global_version:
            try:
                import houdini_agent.ui.controller_shared as _cs
                _cs._KNOWN_HOU_VERSION = global_version
            except Exception:
                pass
        # Houdini 侧插件代码过期检测：bridge_payload 的 CODE_VERSION 与 app 版本
        # 不一致 = Houdini 进程跑的是旧打包代码（本轮所有"工具不行"的元因）。
        payload_ver = str(info.get("agent_code_version") or "").strip()
        if payload_ver:
            try:
                from ...utils.updater import get_local_version
                local_ver = get_local_version()
                if payload_ver != local_ver:
                    stale = getattr(self, "_stale_payload_warned", False)
                    if not stale:
                        self._stale_payload_warned = True
                        self._log_external(
                            "Houdini-side plugin code is v%s but app is v%s "
                            "(bridge_payload outdated)" % (payload_ver, local_ver))
                        self.toast.emit(
                            "⚠ Houdini 侧插件代码（v%s）与 App（v%s）不一致——工具修复在 "
                            "Houdini 侧未生效。请更新 Bridge 集成或重新打包安装。"
                            % (payload_ver, local_ver))
            except Exception:
                pass
        return {
            "port": int(getattr(bridge, "port", 0) or 0),
            "pid": int(info.get("pid") or 0) or None,
            "hip_path": hip_path,
            "hip_name": hip_name,
            "houdini": str(info.get("houdini") or "").strip(),
        }

    def _check_bridge_rev(self, info):
        """Houdini 里跑的 Bridge 比 App 旧（Houdini 启动后才更新的代码不会热加载）：提示重启一次 Houdini。"""
        from houdini_agent.bridge.client import BRIDGE_REV
        try:
            rev = int(info.get("bridge_rev") or 1)
        except (TypeError, ValueError):
            rev = 1
        if rev >= BRIDGE_REV:
            return
        key = (info.get("pid"), rev)
        if getattr(self, "_stale_bridge_warned", None) == key:
            return
        self._stale_bridge_warned = key
        try:
            self._log_external("Houdini pid=%s runs bridge rev %s, app expects %s" % (info.get("pid"), rev, BRIDGE_REV))
        except Exception:
            pass
        self.toast.emit("这个 Houdini 里运行的是旧版 Bridge（在 App 更新前启动的）：长时间 cook 时可能被误判为断开。"
                        "方便时保存场景并重启一次 Houdini。")

    @staticmethod
    def _norm_hip_path(path):
        p = str(path or "").strip()
        if not p:
            return ""
        try:
            return os.path.normcase(os.path.normpath(p))
        except Exception:
            return p.lower()

    @classmethod
    def _bridge_targets_match(cls, locked, current):
        """判断当前连到的 Houdini 实例与本轮锁定的目标是否为同一个会话与场景文件。"""
        if not isinstance(locked, dict) or not isinstance(current, dict):
            return False
        l_pid, c_pid = locked.get("pid"), current.get("pid")
        if l_pid and c_pid:
            if int(l_pid) != int(c_pid):
                return False
        else:
            l_port, c_port = locked.get("port"), current.get("port")
            if l_port and c_port and int(l_port) != int(c_port):
                return False

        l_hip = cls._norm_hip_path(locked.get("hip_path"))
        c_hip = cls._norm_hip_path(current.get("hip_path"))
        if l_hip and c_hip:
            if l_hip != c_hip:
                return False
        else:
            l_name = str(locked.get("hip_name") or "").strip().lower()
            c_name = str(current.get("hip_name") or "").strip().lower()
            if l_name and c_name and l_name != c_name:
                return False
        return True

    @staticmethod
    def _format_bridge_target(target):
        if not isinstance(target, dict):
            return "未知 Houdini 实例"
        ver = target.get("houdini") or "Houdini"
        hip = target.get("hip_name") or (os.path.basename(target.get("hip_path") or "") if target.get("hip_path") else "untitled")
        parts = []
        if target.get("port"):
            parts.append(":%s" % target["port"])
        if target.get("pid"):
            parts.append("pid=%s" % target["pid"])
        suffix = (" (%s)" % ", ".join(parts)) if parts else ""
        return "%s · %s%s" % (ver, hip, suffix)

    MAIN_BUSY_LAG = 3.0        # 主线程超过这么多秒没转一圈，就算「忙」
    MAIN_BUSY_WAIT = 120.0     # 派发前最多等主线程空出来这么久
    STALL_LAG = 60.0           # 主线程这么久没处理 Python 回调……
    STALL_CPU = 0.1            # ……而 Houdini 几乎不占 CPU（用了不到这么多个核）：不是在 cook，是卡住了

    def _is_stalled(self, ping):
        """Houdini 空闲却不处理 Python 回调（或有弹窗挡着）：等不出结果，要用户处理。旧 Bridge 不报 cpu_load，不判。"""
        if not isinstance(ping, dict) or ping.get("unresponsive"):
            return False
        lag, cpu = ping.get("main_lag"), ping.get("cpu_load")
        return lag is not None and cpu is not None and float(lag) >= self.STALL_LAG and float(cpu) < self.STALL_CPU

    def _stalled_result(self, ping):
        mins = max(1, int(round(float(ping.get("main_lag") or 0) / 60.0)))
        key = (ping.get("pid"), ping.get("port"))
        if getattr(self, "_stall_notified", None) != key:
            self._stall_notified = key
            try:
                self.toast.emit("Houdini 已 %d 分钟没有处理 Agent 的请求：有弹窗先关掉，没有的话请保存后重启 Houdini" % mins)
            except Exception:
                pass
        return {"success": False, "busy": True, "stalled": True, "error": (
            "Houdini 已 %d 分钟没有处理 Agent 的请求，而它自己是空闲的（没有在计算）。"
            "可能有弹窗挡着；没有弹窗的话，就是 Houdini 不再执行 Python 回调，只有重启能恢复。"
            "停止调用 Houdini 工具，告诉用户：先看 Houdini 里有没有弹窗；没有就在 Houdini 里保存场景后重启，"
            "Agent 会自动重连。不要重复发起修改。" % mins)}

    @staticmethod
    def _busy_text(ping, waited=None):
        lag = ping.get("main_lag") if isinstance(ping, dict) else None
        tool = ping.get("running_tool") if isinstance(ping, dict) else None
        parts = []
        if isinstance(ping, dict) and ping.get("unresponsive"):
            parts.append("Houdini 进程在，但暂时没有回应")
        elif tool:
            parts.append("正在执行 %s，已 %.0f 秒" % (tool, float(ping.get("running_for") or 0)))
        elif lag:
            parts.append("主线程已 %.0f 秒没有响应" % float(lag))
        if waited:
            parts.append("已等待 %.0f 秒" % waited)
        return ("Houdini 正忙（%s）：可能在 cook、存盘，或有弹窗挡住。连接是好的，不是断开；"
                "等它空下来再继续，不要重复发起同样的修改。" % "，".join(parts or ["主线程占用中"]))

    def _wait_main_thread(self, bridge):
        """派发前等 Houdini 主线程空下来（最多 MAIN_BUSY_WAIT 秒，可被停止打断）。
        返回 (状态, ping)：ok / busy / stalled / lost / stopped。旧版 Bridge 没有 main_lag，视为空闲。"""
        t0 = time.monotonic()
        while True:
            p = bridge.ping()
            if not (isinstance(p, dict) and p.get("status") == "ok"):
                return "lost", None
            lag = p.get("main_lag")
            if not p.get("unresponsive") and (lag is None or float(lag) < self.MAIN_BUSY_LAG):
                return "ok", p
            if self._is_stalled(p):
                return "stalled", p          # 等不出结果：立刻告诉模型和用户
            stop = getattr(self, "app_stop_requested", None)
            if stop is not None and stop():
                return "stopped", p
            if time.monotonic() - t0 >= self.MAIN_BUSY_WAIT:
                return "busy", p
            time.sleep(1.0)

    def _check_bridge_write_target(self, tool_name):
        """Bridge 工具派发门禁：保留断连自动重连，但锁定写操作到原 Houdini 会话与场景。

        场景：Agent 正在修改 A.hip 时用户关闭了 A 窗口，自动重连落到了 B.hip（或用户中途切了窗口/换了 .hip）。
        - 读工具：允许继续检查；
        - 写工具：直接暂停并拦截，绝不把 A.hip 的写操作误发给 B.hip！
        """
        current = self._probe_current_bridge_target()
        if current is None:
            if not self._heal_bridge():
                return False, {"success": False, "error": _BRIDGE_LOST_MSG}
            current = self._probe_current_bridge_target()
            if current is None:
                return False, {"success": False, "error": _BRIDGE_LOST_MSG}
        # 连接在、但主线程忙（上一步引发的重算、存盘、弹窗）：等它空下来再发，不当断连处理
        t_wait = time.monotonic()
        state, p = self._wait_main_thread(self._session.bridge)
        if state == "lost":
            return False, {"success": False, "error": _BRIDGE_LOST_MSG}
        if state == "stopped":
            return False, {"success": False, "error": "用户已停止"}
        if state == "stalled":
            return False, self._stalled_result(p)
        if state == "busy":
            return False, {"success": False, "busy": True,
                           "error": self._busy_text(p, time.monotonic() - t_wait)}

        locked = getattr(self, "_turn_bridge_target", None)
        if locked is None:
            self._turn_bridge_target = current
            return True, None

        if self._bridge_targets_match(locked, current):
            # 同一实例/场景：补全可能此前缺失的 hip_path 元数据
            if not locked.get("hip_path") and current.get("hip_path"):
                self._turn_bridge_target = current
            return True, None

        # 目标实例或打开的 .hip 场景已变化！
        if tool_name in self._BRIDGE_READONLY_TOOLS:
            return True, None

        old_desc = self._format_bridge_target(locked)
        new_desc = self._format_bridge_target(current)
        try:
            self.toast.emit("已拦截写操作 %s：目标已变为 %s（原锁定 %s）" % (tool_name, new_desc, old_desc))
        except Exception:
            pass
        return False, {
            "success": False,
            "error": (
                f"[写入保护已暂停] 原先正在操作的 Houdini 实例/场景为 {old_desc}，"
                f"但当前连接已变为 {new_desc}。为避免把旧场景的修改误写到错误文件中，"
                f"系统已拦截本次写操作 `{tool_name}`。\n"
                f"请立即暂停后续写入，向用户说明原窗口/文件已断开或切换；"
                f"若用户确认要在 {new_desc} 上继续，请先显式调用 switch_houdini_instance 再执行。"
            ),
        }

    def _run_connection_tool(self, tool_name, kwargs):
        """连接诊断/修复及多 Houdini 实例协作工具：app 侧执行。"""
        if getattr(self._session, "bridge", None) is None:
            return {"success": False, "error": "Agent 后端还在初始化，稍后再试。"}
        try:
            from houdini_agent.bridge import doctor
            if tool_name == "check_houdini_connection":
                res = doctor.diagnose()
            elif tool_name == "repair_houdini_connection":
                res = doctor.repair(kwargs.get("action") or "",
                                    version=kwargs.get("version"),
                                    wait_seconds=kwargs.get("wait_seconds"))
            elif tool_name == "list_houdini_instances":
                res = doctor.list_instances_result()
            elif tool_name == "switch_houdini_instance":
                res = doctor.switch_instance(kwargs.get("instance") or "")
            elif tool_name == "run_in_houdini_instance":
                res = doctor.run_in_instance(
                    kwargs.get("instance") or "",
                    kwargs.get("tool_name") or "",
                    arguments=kwargs.get("arguments") or {},
                    read_only=(self._mode in ("Ask", "Plan")))
            elif tool_name == "close_houdini_instance":
                if self._mode in ("Ask", "Plan"):
                    return {"success": False,
                            "error": "当前处于只读模式（Ask/Plan），不能关闭 Houdini。请切换到 Agent 模式。"}
                res = doctor.close_instance(
                    kwargs.get("instance") or "",
                    save=kwargs.get("save") or "auto",
                    save_path=kwargs.get("save_path"),
                    wait_seconds=kwargs.get("wait_seconds"))
                # 被关的是本轮写锁目标 → 锁失效（下次派发会重新探测并重锁）
                if isinstance(res, dict) and res.get("success"):
                    try:
                        self._turn_bridge_target = None
                    except Exception:
                        pass
            elif tool_name == "transfer_nodes_between_instances":
                if self._mode in ("Ask", "Plan"):
                    return {"success": False,
                            "error": "当前处于只读模式（Ask/Plan），禁止跨实例写入节点。请切换到 Agent 模式。"}
                res = doctor.transfer_nodes(
                    kwargs.get("source_instance") or "",
                    kwargs.get("target_instance") or "",
                    kwargs.get("node_paths") or [],
                    target_parent=kwargs.get("target_parent") or "/obj",
                    create_parent=bool(kwargs.get("create_parent", True)))
            else:
                return {"success": False, "error": "未知连接/多实例工具: %s" % tool_name}
        except Exception as e:
            return {"success": False, "error": "连接/多实例工具执行失败: %s" % e}
        if isinstance(res, dict):
            if isinstance(res.get("instances"), list):
                try:
                    self._sigInstances.emit(json.dumps(res["instances"], ensure_ascii=False, default=str))
                except Exception:
                    pass
            if res.get("reconnected") or res.get("switched"):
                self._sigCtxRefresh.emit()
            # 只有 Agent 显式调用 switch_houdini_instance 成功时，才主动更新本轮写操作目标锁
            if tool_name == "switch_houdini_instance" and res.get("success"):
                self._turn_bridge_target = self._probe_current_bridge_target()
        return res

    # UE 改动的说明文字（中 / 英）
    _UE_OP_TEXT = {
        "spawned": ("新建了 {n} 个 actor", "Spawned {n} actor(s)", "+{n}"),
        "modified": ("修改了 {n} 个 actor", "Modified {n} actor(s)", "~"),
        "deleted": ("删除了 {n} 个 actor", "Deleted {n} actor(s)", "-{n}"),
        "imported": ("导入了 {n} 个资产", "Imported {n} asset(s)", "+{n}"),
        "asset": ("改了{kind}", "Edited {kind_en}", "~"),
    }
    _UE_ASSET_KIND = {"material": ("材质", "material"), "blueprint": ("蓝图", "Blueprint"), "widget": ("控件蓝图", "Widget Blueprint")}

    def _ue_ops(self, name, r, args):
        """UE 工具的改动 → 待确认的改动（可逐条或全部撤销）。"""
        ops = [{"app": "unreal", "op": "ue_" + str(ch.get("op")), "change": ch, "paths": list(ch.get("labels") or [])}
               for ch in (r.get("_ue_changes") or []) if isinstance(ch, dict) and ch.get("op")]
        if name in ("ue_material_edit", "ue_blueprint_edit", "ue_widget_edit") and r.get("success"):
            res = r.get("result") if isinstance(r.get("result"), dict) else {}
            cid = res.get("checkpoint")
            asset = str((args or {}).get("asset") or "")
            if cid and asset:   # 每轮第一次改这个资产时才有检查点：撤销就是回到这轮改之前
                kind = name[3:].split("_")[0]
                ops.append({"app": "unreal", "op": "ue_asset", "paths": [asset],
                            "change": {"op": "asset", "kind": kind, "asset": asset, "checkpoint": cid}})
        return ops

    def _emit_node_ops(self, name, r, args=None):
        ops = []
        if str(name).startswith("ue_"):
            ops = self._ue_ops(name, r, args)
        nc = r.get("_node_changes")
        if isinstance(nc, dict):
            cre = [x.get("path") for x in nc.get("created", []) if x.get("path")]
            dele = [x.get("path") for x in nc.get("deleted", []) if x.get("path")]
            if cre:
                ops.append({"op": "create", "paths": cre})
            if dele:
                op = {"op": "delete", "paths": dele}
                # 删除撤销走快照重建（server 端），绝不碰全局 undo 栈
                if name == "delete_node":
                    snap = r.get("_undo_snapshot")
                    if isinstance(snap, dict) and snap.get("node_type"):
                        op["snapshot"] = snap
                ops.append(op)
        if name == "set_node_parameter":
            snap = r.get("_undo_snapshot")
            if isinstance(snap, dict) and snap.get("node_path"):
                ops.append({"op": "modify", "paths": [snap["node_path"]], "snapshot": snap})
        for op in ops:
            # 卡片随对话存盘，编号要跨重启唯一
            oid = uuid.uuid4().hex[:8]
            op["sid"] = _srt.current_sid()
            self._op_ctx[oid] = op
            self._sigNodeOp.emit(oid)

    @Slot(str)
    def _ui_node_op(self, oid):
        ctx = self._op_ctx.get(oid)
        if not ctx:
            return
        op = ctx.get("op")
        paths = ctx.get("paths", []) or []
        if ctx.get("app") == "unreal":
            from ...utils.lang import get_language
            ch = ctx.get("change") or {}
            zh, en, badge = self._UE_OP_TEXT.get(str(ch.get("op")), ("改动", "Change", "~"))
            kind = self._UE_ASSET_KIND.get(str(ch.get("kind")), ("资产", "asset"))
            fmt = dict(n=len(paths), kind=kind[0], kind_en=kind[1])
            block = {"kind": "nodeop", "opId": oid, "app": "unreal", "badge": badge.format(**fmt),
                     "text": (en if get_language() == "en" else zh).format(**fmt), "paths": " · ".join(paths)}
        elif op == "create":
            block = {"kind": "nodeop", "opId": oid, "badge": "+%d" % len(paths),
                     "text": "nodes created", "paths": " · ".join(paths)}
        elif op == "delete":
            block = {"kind": "nodeop", "opId": oid, "badge": "-%d" % len(paths),
                     "text": "nodes deleted", "paths": " · ".join(paths)}
        elif op == "modify":
            snap = ctx.get("snapshot") or {}
            block = {"kind": "nodeop", "opId": oid, "badge": "~",
                     "text": snap.get("param_name", ""),
                     "old": self._short_val(snap.get("old_value"), 60),
                     "new": self._short_val(snap.get("new_value"), 60),
                     "paths": " · ".join(paths)}
        else:
            return
        # Group consecutive node operations into ONE collapsible Claude-Code-style card
        if self._nodeop_group is None:
            self._nodeop_group = {"kind": "nodeop_group", "ops": [block]}
            self._blocks.append(self._nodeop_group)
        else:
            self._nodeop_group["ops"] = list(self._nodeop_group.get("ops") or []) + [block]
        self.pendingOpsChanged.emit()
        self._flush()

    def _exec_houdini_tool(self, name, kwargs):
        """从后台线程经 Bridge 执行一个 Houdini 侧工具。
        与 _tool_executor 的 Houdini 分支同路径，但跳过确认门/停止门（用户已显式触发）。"""
        sess = self._session
        if sess is None:
            return {"success": False, "error": "无会话"}
        if getattr(sess, "bridge", None) is not None:
            p = sess.bridge.ping()
            if p is None:
                return {"success": False, "error": _BRIDGE_LOST_MSG}
            if p.get("unresponsive"):
                return {"success": False, "busy": True, "error": self._busy_text(p)}
            if self._is_stalled(p):
                return self._stalled_result(p)
            try:
                return sess.mcp.execute_tool(name, kwargs)
            except BridgeBusyError as e:
                # 主线程忙被 server 互斥拒绝：连接好的，不当断连处理
                return {"success": False, "error": str(e), "busy": True}
            except Exception as e:
                return self._after_bridge_error(e)
        return {"success": False, "error": _BRIDGE_LOST_MSG}

    def _after_bridge_error(self, exc):
        """调用出错（多为等待超时）后区分「忙」和「断」：ping 不通才算断开；
        ping 通但主线程忙，说明调用还在 Houdini 里排队或执行，如实告诉模型。"""
        bridge = getattr(self._session, "bridge", None)
        p = bridge.ping() if bridge is not None else None
        if not (isinstance(p, dict) and p.get("status") == "ok"):
            if self._heal_bridge():
                return {"success": False, "error": str(exc)}
            return {"success": False, "error": _BRIDGE_LOST_MSG}
        if self._is_stalled(p):
            return self._stalled_result(p)
        lag = p.get("main_lag")
        if p.get("unresponsive") or p.get("running_tool") or (lag is not None and float(lag) >= self.MAIN_BUSY_LAG):
            return {"success": False, "busy": True,
                    "error": "等待 Houdini 返回超时。" + self._busy_text(p)
                             + "本次调用可能仍在执行，完成后改动会生效；先用读取类工具确认结果，再决定下一步。"}
        return {"success": False, "error": str(exc)}

    def _session_ops(self, sid=None):
        """某个会话（默认当前会话）里还没处理的改动编号，按发生顺序。"""
        sid = sid or self._cur_rt().sid
        return [oid for oid, ctx in list(self._op_ctx.items()) if ctx.get("sid") == sid]

    def _resolve_ops(self, oids, state):
        """这些改动已保留 / 已撤销：移出待处理，并把结果记进对话里的卡片（切走再回来、重启后仍显示）。"""
        done = {o for o in oids if self._op_ctx.pop(o, None) is not None}
        for it in self._model._items if done else ():
            bm = (it.get("payload") or {}).get("bm")
            if bm is None:
                continue
            hit = [op for b in bm._b for op in (b.get("ops") or [b] if b.get("kind") in ("nodeop", "nodeop_group") else ())
                   if op.get("opId") in done]
            for op in hit:
                op["resolved"] = state
            if hit:
                bm.sync(bm._b)
        self.pendingOpsChanged.emit()

    @Slot()
    def undoAll(self):
        sid = self._cur_rt().sid
        if not self._session_ops(sid):
            return
        self._request_confirm("全部撤销", "确定要撤销本轮所有待确认的节点操作吗？", lambda: self._undo_all_now(sid))

    def _undo_all_now(self, sid):
        oids = self._session_ops(sid)
        undone = [oid for oid in reversed(oids) if self._do_undo(self._op_ctx.get(oid))]
        self._resolve_ops(undone, "reverted")
        if len(undone) < len(oids):
            self.toast.emit("部分操作撤销失败，仍保留待处理")
        elif sid == self._cur_rt().sid:
            self.batchResolved.emit("reverted")
        self.refreshContext()

    @Slot()
    def keepAll(self):
        self._resolve_ops(self._session_ops(), "kept")
        self.batchResolved.emit("kept")

    def _do_undo(self, ctx):
        if not ctx:
            return False
        if ctx.get("app") == "unreal":
            return self._undo_ue(ctx)
        bridge = getattr(getattr(self._session, "bridge", None), "undo_node_op", None)
        if bridge is not None:
            try:
                res = bridge(ctx)
                ok = bool(res.get("success")) if isinstance(res, dict) else bool(res)
                if not ok:
                    err = res.get("error") if isinstance(res, dict) else "unknown bridge undo failure"
                    self._log_external("Bridge undo failed: %s ctx=%s" % (err, ctx))
                    self.toast.emit("撤销失败：%s" % err)
                return ok
            except Exception as e:
                self._log_external("Bridge undo exception: %s ctx=%s" % (e, ctx))
                self.toast.emit("撤销失败：%s" % e)
                return False
        self.toast.emit("撤销失败：Houdini 未连接")
        return False

    def _undo_ue(self, ctx):
        from ...plugins.unreal import client as ue_client
        try:
            res = ue_client.call("undo_change", ctx.get("change") or {})
        except LookupError:
            self.toast.emit("撤销失败：UE 编辑器没有连接")
            return False
        except Exception as e:
            self.toast.emit("撤销失败：%s" % e)
            return False
        if isinstance(res, dict) and res.get("success"):
            return True
        err = res.get("error") if isinstance(res, dict) else res
        self._log_external("UE undo failed: %s ctx=%s" % (err, ctx.get("change")))
        self.toast.emit("撤销失败：%s" % err)
        return False

    @Slot(str, result=bool)
    def keepNodeOp(self, oid):
        if oid not in self._op_ctx:
            return False
        self._resolve_ops([oid], "kept")
        return True

    @Slot(str, result=bool)
    def undoNodeOp(self, oid):
        ctx = self._op_ctx.get(oid)
        if not ctx:
            self.toast.emit("该操作已不可撤销或已处理")
            return False
        if not self._do_undo(ctx):
            return False
        self._resolve_ops([oid], "reverted")
        self.refreshContext()
        return True

