# -*- coding: utf-8 -*-
"""Houdini-side localhost bridge server."""

import atexit
import json
import os
import socket
import sys
import socketserver
import threading
import time
import traceback
from pathlib import Path

from .client import BRIDGE_REV, DEFAULT_HOST, DEFAULT_PORT, bridges_dir, port_file

_SERVER = None
_THREAD = None
_MCP = None
_BOUND_PORT = None
_REG_FILE = None
_CACHED_META = {}


def _code_version():
    """Houdini 侧加载的代码版本（包根 VERSION，打包时随 bridge_payload 冻结）。
    app 侧用它对比自己的版本，检测"Houdini 侧插件代码过期"：同一份打包两者
    相等；用户只更新了 app 没更新集成时 payload 的 VERSION 停在旧值 → 触发警告。
    （CODE_VERSION 为旧设计的兜底名。dev 源码模式 repo 根的 VERSION 与 app
    一致，天然不误报。）"""
    v = _CACHED_META.get("agent_code_version")
    if v:
        return v
    try:
        root = Path(__file__).resolve().parents[2]
        for name in ("VERSION", "CODE_VERSION"):
            f = root / name
            if f.is_file():
                v = f.read_text(encoding="utf-8").strip()
                if v:
                    break
    except Exception:
        v = ""
    _CACHED_META["agent_code_version"] = v or ""
    return v


def _log(msg):
    try:
        import time
        p = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "HoudiniAgent" / "bridge.log"
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + str(msg).rstrip() + "\n")
    except Exception:
        pass


def _ensure_package_path():
    root = Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    try:
        import houdini_agent
        pkg_dir = str(root / "houdini_agent")
        paths = getattr(houdini_agent, "__path__", None)
        if paths is not None and pkg_dir not in list(paths):
            paths.append(pkg_dir)
    except Exception:
        pass


def _json_default(obj):
    try:
        return str(obj)
    except Exception:
        return repr(obj)


def _main_thread(fn):
    try:
        import hdefereval
        return hdefereval.executeInMainThreadWithResult(fn)
    except Exception:
        return fn()


# 主线程门：所有要进主线程的请求（工具、app_exec、scene_context、撤销、导入导出）共用。
# 上一个请求还没被主线程执行完，新请求直接返回 busy，不再排进 hdefereval 队列——
# 否则主线程长时间不处理回调时，队列里会积下一串过期的写操作，恢复后被逐个补执行。
_MAIN_GATE = threading.Semaphore(1)
_INFLIGHT_INFO = {}          # {"name", "since", "started"}：占着主线程门的请求（started=主线程已开始执行它）
# 停止标记：App 按「停止」或 execute_python 到时间时置位；execute_python 每行 Python 前检查它
_STOP = threading.Event()


def _cancel_pdg_cooks():
    """取消所有正在 cook 的 TOP/PDG 图。pdg 的 GraphContext 可在任意线程调用（不经 HOM / 主线程）。"""
    try:
        import pdg
    except Exception:
        return []
    out = []
    for name in pdg.GraphContext.names():
        try:
            ctx = pdg.GraphContext.byName(name)
            if ctx is not None and ctx.cooking:
                out.append((name, ctx))
        except Exception as exc:
            _log("PDG context %s: %s" % (name, exc))

    def cancel():
        # cancelCook 会等正在跑的 work item 收尾才返回，放到单独线程里，stop 请求立刻回答
        for name, ctx in out:
            try:
                ctx.cancelCook()
            except Exception as exc:
                _log("cancel PDG cook %s failed: %s" % (name, exc))
    if out:
        threading.Thread(target=cancel, name="HAgentCancelPDG", daemon=True).start()
    return [name for name, _ctx in out]


def _stop_running(reason="用户已停止"):
    """socket 线程直接处理：置停止标记 + 取消 TOP cook。返回当时在执行的工具与取消了哪些 TOP 图。"""
    _STOP.set()
    cur = dict(_INFLIGHT_INFO)
    cancelled = _cancel_pdg_cooks()
    _log("stop (%s): running=%s cancelled_pdg=%s" % (reason, cur.get("name"), cancelled))
    return {"running_tool": cur.get("name") or "", "cancelled_pdg": cancelled}

# 主线程心跳：Houdini 事件循环每转一圈记一次时间。ping 在 socket 线程直接回答，
# 用它判断主线程是否被 cook / 弹窗 / 存盘占住——「主线程忙」和「连接断了」必须分开。
_MAIN_TICK = {"t": None, "meta_t": 0.0}


def _on_main_tick():
    now = time.time()
    _MAIN_TICK["t"] = now
    if now - _MAIN_TICK["meta_t"] >= 2.0:        # 顺便低频刷新 .hip 信息缓存（ping 不再进主线程读它）
        _MAIN_TICK["meta_t"] = now
        try:
            hip_path, hip_name = _hip_info()
            _CACHED_META.update({"hip_path": hip_path, "hip_name": hip_name})
        except Exception:
            pass


class _Busy(Exception):
    """主线程门被占：直接回答 busy，不排队。"""


def _busy_message():
    cur = dict(_INFLIGHT_INFO)
    if not cur.get("name"):
        return "Houdini 正忙：上一个请求还没在主线程完成。"
    waited = time.time() - cur.get("since", time.time())
    if cur.get("started"):
        doing = "正在执行 %s，已 %.0f 秒" % (cur["name"], waited)
    else:
        doing = "%s 已排队 %.0f 秒，主线程一直没有接手" % (cur["name"], waited)
    return ("Houdini 正忙（%s）：可能在 cook、有弹窗挡住，或者 Houdini 不再处理 Python 回调。"
            "等它完成后再继续，不要重复发起同样的修改。" % doing)


def _gated(name, fn, on_acquire=None):
    """经主线程门执行 fn：门被占 → 抛 _Busy；门在 fn 真正执行完后才放开（排队中的请求一直占着门）。"""
    if not _MAIN_GATE.acquire(blocking=False):
        raise _Busy(_busy_message())
    _INFLIGHT_INFO.clear()
    _INFLIGHT_INFO.update({"name": name, "since": time.time(), "started": False})
    finish = None
    try:
        finish = on_acquire() if on_acquire else None
    except BaseException:
        _INFLIGHT_INFO.clear()
        _MAIN_GATE.release()
        raise

    def run():
        _INFLIGHT_INFO["started"] = True
        try:
            return fn()
        finally:
            if finish:
                try:
                    finish()
                except Exception:
                    pass
            _INFLIGHT_INFO.clear()
            _MAIN_GATE.release()
    return _main_thread(run)


# 进程 CPU 负载（用了几个核）：主线程长时间不处理回调时，用它区分「在 cook」和「空闲却不处理回调」
_CPU = {"load": None}


def _cpu_sampler():
    prev_w, prev_c = time.monotonic(), time.process_time()
    while True:
        time.sleep(2.0)
        w, c = time.monotonic(), time.process_time()
        if w > prev_w:
            load = max(0.0, (c - prev_c) / (w - prev_w))
            old = _CPU["load"]
            _CPU["load"] = load if old is None else 0.5 * old + 0.5 * load
        prev_w, prev_c = w, c


def _install_main_tick():
    try:
        import hou
        _CACHED_META["houdini"] = hou.applicationVersionString()
        hip_path, hip_name = _hip_info()
        _CACHED_META.update({"hip_path": hip_path, "hip_name": hip_name})
        hou.ui.addEventLoopCallback(_on_main_tick)
        _MAIN_TICK["t"] = time.time()
        threading.Thread(target=_cpu_sampler, name="HAgentCpuSampler", daemon=True).start()
    except Exception as exc:          # hython 等无界面环境：没有事件循环，不报主线程延迟
        _log("main tick unavailable: %s" % exc)


def _ping_info():
    """socket 线程直接回答，不碰 HOM、不排主线程队列。"""
    now = time.time()
    t = _MAIN_TICK.get("t")
    info = {
        "status": "ok",
        "houdini": _CACHED_META.get("houdini", ""),
        "pid": os.getpid(),
        "port": _BOUND_PORT,
        "hip_path": _CACHED_META.get("hip_path", ""),
        "hip_name": _CACHED_META.get("hip_name", ""),
        "agent_code_version": _code_version(),
        "bridge_rev": BRIDGE_REV,
        "main_lag": round(now - t, 1) if t else None,
        "cpu_load": round(_CPU["load"], 2) if _CPU["load"] is not None else None,
    }
    cur = dict(_INFLIGHT_INFO)
    if cur.get("name"):
        info["running_tool"] = cur["name"]
        info["running_for"] = round(now - cur.get("since", now), 1)
        info["running_started"] = bool(cur.get("started"))
    return info


def _mcp():
    global _MCP
    if _MCP is None:
        _ensure_package_path()
        try:
            from houdini_agent.utils.mcp import HoudiniMCP
        except Exception as exc:
            try:
                import houdini_agent
                pkg = "houdini_agent file=%s path=%s" % (
                    getattr(houdini_agent, "__file__", None),
                    list(getattr(houdini_agent, "__path__", [])),
                )
            except Exception:
                pkg = "houdini_agent unavailable"
            _log("MCP import failed: %s\n%s\nsys.path=%s\n%s" % (
                exc, pkg, sys.path, traceback.format_exc()
            ))
            raise
        _MCP = HoudiniMCP()
        _MCP.set_stop_event(_STOP)
    return _MCP


def _hip_info():
    """读取当前打开的 .hip 文件路径与文件名（失败时安全回退）。"""
    try:
        import hou
        hp = str(hou.hipFile.path() or "")
        hn = str(hou.hipFile.basename() or "")
        if not hn and hp:
            hn = os.path.basename(hp)
        return hp, hn or "untitled.hip"
    except Exception:
        return _CACHED_META.get("hip_path", ""), _CACHED_META.get("hip_name", "")


def _scene_context():
    import hou
    net = None
    try:
        net = hou.ui.paneTabOfType(hou.paneTabType.NetworkEditor).pwd()
    except Exception:
        pass
    sel = []
    try:
        sel = hou.selectedNodes()
    except Exception:
        pass
    hip_path, hip_name = _hip_info()
    ver = hou.applicationVersionString()
    info = {
        "status": "ok",
        "path": net.path() if net else "/obj",
        "selection": "%d node%s selected" % (len(sel), "" if len(sel) == 1 else "s") if sel else "no selection",
        "houdini": ver,
        "pid": os.getpid(),
        "port": _BOUND_PORT,
        "hip_path": hip_path,
        "hip_name": hip_name,
        "agent_code_version": _code_version(),
    }
    _CACHED_META.update({
        "houdini": ver,
        "hip_path": hip_path,
        "hip_name": hip_name,
    })
    return info


def _export_items(payload):
    """用 Houdini 原生 saveItemsToFile 导出节点/子网到临时 .cpio 文件，供跨实例复制。"""
    payload = payload or {}
    node_paths = [str(p).strip() for p in (payload.get("node_paths") or []) if str(p or "").strip()]
    file_path = str(payload.get("file_path") or "").strip()
    if not node_paths:
        return {"success": False, "error": "node_paths 不能为空"}
    if not file_path:
        return {"success": False, "error": "file_path 不能为空"}

    def run():
        import hou
        nodes = []
        missing = []
        for p in node_paths:
            n = hou.node(p)
            if n is None:
                missing.append(p)
            else:
                nodes.append(n)
        if missing:
            return {"success": False, "error": "源实例中找不到节点: %s" % ", ".join(missing)}
        parents = {n.parent().path() for n in nodes if n.parent() is not None}
        if len(parents) != 1:
            return {"success": False,
                    "error": "一次跨文件传输的节点必须位于同一父网络下（当前跨越了: %s），请按父网络分批传输。"
                             % ", ".join(sorted(parents))}
        parent = nodes[0].parent()
        out_dir = os.path.dirname(file_path)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        parent.saveItemsToFile(nodes, file_path)
        return {
            "success": True,
            "file_path": file_path,
            "parent": parent.path(),
            "parent_type": parent.type().name(),
            "parent_category": parent.childTypeCategory().name(),
            "count": len(nodes),
            "names": [n.name() for n in nodes],
            "paths": [n.path() for n in nodes],
        }

    return _gated("export_items", run)


def _shutdown_houdini(payload):
    """graceful 关闭 Houdini（主线程）：可选先保存 .hip，再 hou.exit()。
    - save="auto"（默认）：未保存的 .hip 先 save（含自动命名 fallback），
      已保存过的不重复写盘；save=False 直接退出（丢未保存改动，需用户明确授权）。
    - save="save_as" + save_path：另存后退出。
    返回退出前的快照信息；hou.exit 异步生效，客户端随后应轮询确认进程消失。"""
    payload = payload or {}
    mode = str(payload.get("save") or "auto").lower()
    save_path = str(payload.get("save_path") or "").strip()
    info = {}
    try:
        import hou
        ver = hou.applicationVersionString()
        hip = hou.hipFile
        has_unsaved = bool(hip.hasUnsavedChanges())
        info = {"houdini": ver, "pid": os.getpid(),
                "hip_name": os.path.basename(hip.path() or ""),
                "has_unsaved_changes": has_unsaved}
        try:
            if mode == "save_as" and save_path:
                hip.save(save_path)
                info["saved_to"] = save_path
            elif mode == "auto" and has_unsaved:
                p = hip.path() or ""
                if p and os.path.basename(p).lower() != "untitled.hip":
                    hip.save(p)
                    info["saved_to"] = p
                else:
                    info["note"] = ("未保存且是未命名场景，不会自动落盘；"
                                    "如需保留请改用 save='save_as' 指定路径。")
        except Exception as e:
            info["save_error"] = str(e)
            info["note"] = "保存失败，已中止退出（避免丢用户数据）。请让用户手动处理。"
            return {"success": False, "error": "关闭中止：保存失败（%s）" % e, "info": info}
        try:
            hou.exit(exit_code=0)
            info["exit_requested"] = True
        except Exception as e:
            return {"success": False, "error": "hou.exit 失败: %s" % e, "info": info}
        return {"success": True,
                "result": "Houdini 已请求退出（%s）。" % info.get("houdini", ""),
                "info": info}
    except ImportError:
        return {"success": False, "error": "未检测到 Houdini API"}


def _import_items(payload):
    """用 Houdini 原生 loadItemsFromFile 从 .cpio 导入节点到指定父网络（支持撤销分组）。"""
    payload = payload or {}
    parent_path = str(payload.get("parent_path") or "/obj").strip() or "/obj"
    file_path = str(payload.get("file_path") or "").strip()
    create_parent = bool(payload.get("create_parent", True))
    if not file_path or not os.path.isfile(file_path):
        return {"success": False, "error": "导入文件不存在: %s" % file_path}

    def run():
        import hou
        parent = hou.node(parent_path)
        created_container = None
        if parent is None and create_parent and parent_path.startswith("/obj/"):
            parts = [p for p in parent_path.split("/") if p]
            if len(parts) == 2 and parts[0] == "obj":
                obj = hou.node("/obj")
                if obj is not None:
                    parent = obj.createNode("geo", parts[1])
                    created_container = parent.path()
        if parent is None:
            return {"success": False, "error": "目标实例中找不到父网络: %s" % parent_path}
        before = _snapshot_children(parent)
        try:
            with undo_group(hou, "Houdini Agent: transfer_nodes"):
                parent.loadItemsFromFile(file_path)
            after = _snapshot_children(parent)
            changes = _diff_children(before, after)
            created = [c["path"] for c in (changes or {}).get("created", [])]
            res = {
                "success": True,
                "parent": parent.path(),
                "created": created,
                "count": len(created),
            }
            if created_container:
                res["created_container"] = created_container
            if changes:
                res["_node_changes"] = changes
            return res
        except Exception as exc:
            _log("import_items failed: %s\n%s" % (exc, traceback.format_exc()))
            return {"success": False, "error": str(exc)}

    return _gated("import_items", run)


_MUTATING = {
    "create_node", "create_nodes_batch", "create_wrangle_node", "delete_node",
    "set_node_parameter", "batch_set_parameters", "connect_nodes", "copy_node",
    "set_display_flag", "execute_python",
    "import_3d_asset",  # Meshy 导入会建节点
    # 布局/分组类同样会改场景状态：漏掉它们意味着无 undo 分组、无 Keep/Undo 卡，
    # 用户没法一键撤销 agent 的重排/分框/撤销操作。
    "layout_nodes", "collapse_into_subnet", "undo_redo",
    "delete_selected", "save_hip",
}


_EXEC_SEQ = 0


def undo_group(hou, label):
    from .app_exec import undo_group as _ug
    return _ug(hou, label)


def _rollback_failed_exec(hou, label, mode0):
    """execute_python 中途抛错：撤销本次调用已做的全部场景改动（含 HDA 解锁等），
    并恢复被代码改掉的 cook 更新模式，避免场景停在「改了一半」的状态。返回给模型的说明。"""
    notes = []
    if label:
        try:
            if label in (hou.undos.undoLabels() or ()):
                hou.undos.performUndo()
                notes.append("本次调用在出错前已做的场景改动已全部撤销，场景回到调用前的状态。")
        except Exception as exc:
            notes.append("尝试撤销本次改动失败（%s），场景里可能留有部分改动，请先检查。" % exc)
    if mode0 is not None:
        try:
            if hou.updateModeSetting() != mode0:
                hou.setUpdateMode(mode0)
                notes.append("cook 更新模式已恢复为调用前的设置。")
        except Exception:
            pass
    return "\n".join(notes)


def _target_network(kwargs):
    import hou
    p = kwargs.get("parent_path") or kwargs.get("parent")
    if p:
        return hou.node(p)
    np = kwargs.get("node_path") or kwargs.get("path")
    if np:
        n = hou.node(np)
        if n and n.parent():
            return n.parent()
    try:
        ed = hou.ui.curDesktop().paneTabOfType(hou.paneTabType.NetworkEditor)
        if ed:
            return ed.pwd()
    except Exception:
        pass
    return hou.node("/obj/geo1") or hou.node("/obj")


def _snapshot_children(network):
    if network is None:
        return {}
    try:
        return {n.path(): {"name": n.name(), "type": n.type().name(), "path": n.path()}
                for n in network.children()}
    except Exception:
        return {}


def _diff_children(before, after):
    bp, ap = set(before), set(after)
    created = [after[p] for p in sorted(ap - bp)]
    deleted = [before[p] for p in sorted(bp - ap)]
    if not created and not deleted:
        return None
    return {"created": created, "deleted": deleted}


def _execute_tool(payload):
    name = str((payload or {}).get("name") or "")
    args = (payload or {}).get("args") or {}
    if not name:
        return {"success": False, "error": "missing tool name"}

    # busy 拒绝：主线程忙（模态对话框/长 cook）时 executeInMainThreadWithResult
    # 只是把工作【排队】——请求方早已超时报错，稍后队列里的工具还会执行，
    # 模型重试后造成同一写操作双写（zombie writes）。主线程门明确返回 busy。
    def on_acquire():
        _STOP.clear()
        # execute_python 到时间：Python 代码由逐行检查中断；它发起的 TOP cook 由这里取消
        if name != "execute_python":
            return None
        try:
            limit = min(max(float(args.get("timeout") or 120), 5.0), 600.0)   # 与 execute_python 的取值一致
        except (TypeError, ValueError):
            limit = 120.0
        watchdog = threading.Timer(limit + 1.0, _stop_running, kwargs={"reason": "execute_python 超时"})
        watchdog.daemon = True
        watchdog.start()
        return watchdog.cancel

    def run():
        import hou
        global _EXEC_SEQ
        use_group = name in _MUTATING
        should_snap = name in _MUTATING and name not in ("save_hip", "set_node_parameter")
        target = _target_network(args) if should_snap else None
        before = _snapshot_children(target) if should_snap else {}
        label = "Houdini Agent: %s" % name
        mode0 = None
        if name == "execute_python":
            # 每次调用独立的撤销组名：失败回滚时能确认栈顶就是本次调用，绝不误撤用户自己的操作
            _EXEC_SEQ += 1
            label += " #%d" % _EXEC_SEQ
            try:
                mode0 = hou.updateModeSetting()
            except Exception:
                mode0 = None
        try:
            with undo_group(hou, label if use_group else ""):
                res = _mcp().execute_tool(name, args)
            result = res if isinstance(res, dict) else {"success": False, "error": "tool returned non-dict"}
            if should_snap and result.get("success"):
                try:
                    changes = _diff_children(before, _snapshot_children(target))
                    if changes:
                        result["_node_changes"] = changes
                except Exception:
                    pass
        except Exception as exc:
            _log("Tool failed %s: %s\n%s" % (name, exc, traceback.format_exc()))
            result = {"success": False, "error": str(exc)}
        if name == "execute_python" and not result.get("success"):
            note = _rollback_failed_exec(hou, label, mode0)
            if note:
                result["error"] = "%s\n\n%s" % (result.get("error") or "执行失败", note)
        return result

    try:
        return _gated(name, run, on_acquire)
    except _Busy as exc:
        return {"success": False, "error": str(exc), "busy": True}


def _restore_from_snapshot(hou, snap, parent_override=None, _depth=0):
    """从 _snapshot_node 快照递归重建节点（delete 撤销的安全实现）。
    替代旧的 hou.undos.performUndo()——那会回滚 undo 栈顶的用户手动编辑。"""
    if not snap or _depth > 20:
        return None
    parent = parent_override or hou.node(snap.get("parent_path", ""))
    if parent is None:
        return None
    node_type = snap.get("node_type", "")
    if not node_type:
        return None
    has_children = bool(snap.get("children"))
    try:
        if has_children:
            new_node = parent.createNode(node_type, snap.get("node_name", ""),
                                         run_init_scripts=False, load_contents=False)
        else:
            new_node = parent.createNode(node_type, snap.get("node_name", ""))
    except Exception:
        return None
    try:
        pos = snap.get("position")
        if pos and len(pos) == 2:
            new_node.setPosition(hou.Vector2(pos[0], pos[1]))
    except Exception:
        pass
    for pn, val in (snap.get("params") or {}).items():
        try:
            parm = new_node.parm(pn)
            if parm is None:
                continue
            if isinstance(val, dict) and "expr" in val:
                lang = (hou.exprLanguage.Python
                        if "python" in str(val.get("lang", "")).lower()
                        else hou.exprLanguage.Hscript)
                parm.setExpression(val["expr"], lang)
            else:
                parm.set(val)
        except Exception:
            continue
    try:
        if snap.get("display_flag") and hasattr(new_node, "setDisplayFlag"):
            new_node.setDisplayFlag(True)
        if snap.get("render_flag") and hasattr(new_node, "setRenderFlag"):
            new_node.setRenderFlag(True)
    except Exception:
        pass
    for ch in snap.get("children") or []:
        try:
            _restore_from_snapshot(hou, ch, parent_override=new_node, _depth=_depth + 1)
        except Exception:
            continue
    return new_node


def _undo_node_op(ctx):
    ctx = ctx or {}
    def run():
        import hou
        op = ctx.get("op")
        try:
            if op == "create":
                for p in ctx.get("paths", []) or []:
                    n = hou.node(p)
                    if n is not None:
                        n.destroy()
            elif op == "modify":
                snap = ctx.get("snapshot") or {}
                n = hou.node(snap.get("node_path", ""))
                if n is not None:
                    pn = snap.get("param_name", "")
                    old = snap.get("old_value")
                    if snap.get("is_tuple"):
                        pt = n.parmTuple(pn)
                        if pt is not None:
                            pt.set(old)
                    else:
                        pm = n.parm(pn)
                        if pm is not None:
                            if isinstance(old, dict) and "expr" in old:
                                lang = (hou.exprLanguage.Python
                                        if "python" in str(old.get("lang", "")).lower()
                                        else hou.exprLanguage.Hscript)
                                pm.setExpression(old["expr"], lang)
                            else:
                                pm.set(old)
            elif op == "delete":
                paths = ctx.get("paths", []) or []
                snap = ctx.get("snapshot") or {}
                restored = []
                if snap and snap.get("node_type"):
                    # 快照重建（安全）：绝不碰全局 undo 栈——performUndo 会把
                    # 用户在 agent 操作之后做的手动编辑一并回滚。
                    n = _restore_from_snapshot(hou, snap)
                    if n is not None:
                        restored.append(n.path())
                if restored:
                    return {"success": True, "result": "restored: %s" % ", ".join(restored)}
                if paths:
                    # 无快照兜底：只提示用户手动恢复，不做危险的全局 undo
                    return {"success": False, "error":
                            "删除发生在快照机制之前，无法自动恢复；请用 Houdini 撤销(Ctrl+Z)手动恢复，"
                            "或让 agent 重新创建等价节点。"}
                return {"success": False, "error": "no snapshot to restore"}
            else:
                return {"success": False, "error": "unknown undo op: %s" % op}
            return {"success": True, "result": "undone"}
        except Exception as exc:
            _log("Undo failed %s: %s\n%s" % (op, exc, traceback.format_exc()))
            return {"success": False, "error": str(exc)}

    return _gated("undo_node_op", run)


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        line = self.rfile.readline(16 * 1024 * 1024)
        if not line:
            return
        try:
            req = json.loads(line.decode("utf-8", "replace"))
            action = req.get("action")
            payload = req.get("payload") or {}
            if action == "ping":
                # 存活探测在 socket 线程直接回答（缓存的元信息 + 主线程延迟），不排主线程队列：
                # 主线程在 cook / 存盘 / 弹窗时 ping 照样秒回，客户端据此区分「忙」和「断」。
                result = _ping_info()
            elif action == "stop":
                result = _stop_running()      # 同样在 socket 线程处理，主线程忙也立刻生效
            elif action == "scene_context":
                result = _gated("scene_context", _scene_context)
            elif action == "execute_tool":
                result = _execute_tool(payload)
            elif action == "undo_node_op":
                result = _undo_node_op(payload)
            elif action == "export_items":
                result = _export_items(payload)
            elif action == "import_items":
                result = _import_items(payload)
            elif action == "app_exec":
                # App 内部受信模板代码（检查点/ROP/窗口截图/HDA）。必须主线程。
                _code = str(payload.get("code") or "")
                _label = str(payload.get("undo_label") or "")
                def _app_exec():
                    try:
                        from houdini_agent.bridge import app_exec as _ae
                    except Exception:
                        _ensure_package_path()
                        from houdini_agent.bridge import app_exec as _ae
                    return _ae.run(_code, _label)
                result = _gated("app_exec", _app_exec)
            elif action == "shutdown_houdini":
                # 关闭 Houdini（Agent 生命周期管理）：先可选保存当前 .hip 再退出。
                # 必须在主线程执行（hou.hipFile.save / hou.exit 都是主线程 HOM）。
                # hou.exit 是异步标记退出，不会立刻杀死进程——响应能先发回客户端。
                _payload = payload
                result = _main_thread(lambda: _shutdown_houdini(_payload))
            else:
                raise RuntimeError("unknown action: %s" % action)
            out = {"id": req.get("id"), "success": True, "result": result}
        except _Busy as exc:
            out = {"id": req.get("id"), "success": False, "busy": True, "error": str(exc)}
        except Exception as exc:
            out = {
                "success": False,
                "error": str(exc),
                "traceback": traceback.format_exc(),
            }
        self.wfile.write((json.dumps(out, ensure_ascii=False, default=_json_default) + "\n").encode("utf-8"))


class _Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    # Windows 上 SO_REUSEADDR 允许两个不同进程同时绑定同一端口，会导致多开 Houdini 抢占 45172 而不顺延！
    # Windows 必须关闭 allow_reuse_address 并启用 SO_EXCLUSIVEADDRUSE，让第二个实例稳定顺延到 45173/45174...
    allow_reuse_address = (os.name != "nt")
    daemon_threads = True

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            try:
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            except OSError:
                pass
        super().server_bind()


def _port_in_use(host, port):
    """兜底探测：即使旧版 Houdini 实例仍用旧 SO_REUSEADDR 占着端口，新实例也能感知并顺延。"""
    try:
        with socket.create_connection((host, int(port)), timeout=0.15):
            return True
    except OSError:
        return False


def _write_port_file(port):
    """把实际监听端口写到发现文件，同时在 bridges/<pid>.json 登记本实例（多实例互不覆盖）。"""
    global _BOUND_PORT, _REG_FILE
    _BOUND_PORT = int(port)
    try:
        p = port_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(port), encoding="utf-8")
    except Exception as e:
        _log("write port file failed: %s" % e)
    try:
        d = bridges_dir()
        d.mkdir(parents=True, exist_ok=True)
        ver = ""
        try:
            import hou
            ver = hou.applicationVersionString()
        except Exception:
            pass
        reg = d / ("%d.json" % os.getpid())
        reg.write_text(json.dumps({
            "pid": os.getpid(),
            "port": int(port),
            "houdini": ver,
            "started_at": time.time(),
        }, ensure_ascii=False), encoding="utf-8")
        _REG_FILE = reg
        atexit.register(_cleanup_reg_file)
    except Exception as e:
        _log("write instance reg failed: %s" % e)


def _cleanup_reg_file():
    try:
        if _REG_FILE is not None and _REG_FILE.is_file():
            _REG_FILE.unlink()
    except Exception:
        pass


def start_bridge(host=DEFAULT_HOST, port=None):
    """Start the Houdini bridge once and return the server object.

    端口被占用（如其它程序占了默认端口，Windows 上表现为 WinError 10013/10048）时，
    自动顺延到下一个可用端口，并把实际端口写入发现文件供客户端连接；
    全部尝试失败则打印清晰提示而非直接抛错。"""
    global _SERVER, _THREAD
    if _SERVER is not None:
        return _SERVER
    base = int(port or os.environ.get("HAGENT_BRIDGE_PORT", DEFAULT_PORT))
    candidates = [base] + [base + i for i in range(1, 21)]
    last_err = None
    bound = None
    for p in candidates:
        if _port_in_use(host, p):
            continue
        try:
            _SERVER = _Server((host, p), _Handler)
            bound = p
            break
        except OSError as e:
            last_err = e
            _SERVER = None
            continue
    if _SERVER is None:
        msg = ("[Houdini Agent] 无法启动 Bridge：端口 %s 起连续 %d 个端口都被占用或被系统禁止 (%s)。"
               "可设置环境变量 HAGENT_BRIDGE_PORT 指定一个空闲端口后重启 Houdini。"
               % (base, len(candidates), last_err))
        _log(msg)
        print(msg)
        return None
    _write_port_file(bound)
    _install_main_tick()
    _THREAD = threading.Thread(target=_SERVER.serve_forever, name="HoudiniAgentBridge", daemon=True)
    _THREAD.start()
    _log("Bridge listening on %s:%s root=%s" % (host, bound, Path(__file__).resolve().parents[2]))
    print("[Houdini Agent] Bridge listening on %s:%s" % (host, bound))
    if bound != base:
        print("[Houdini Agent] （默认端口 %s 被占用，已自动改用 %s）" % (base, bound))
    return _SERVER
