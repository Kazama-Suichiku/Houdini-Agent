# -*- coding: utf-8 -*-
"""发布流程（与界面无关的部分）：准备发布卡的数据、自动填写来源信息、确认后打包上传。

prepare() 只做校验和汇总，不联网、不上传；真正的上传只在用户点了卡片上的「发布」后由
run_upload() 执行。
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import bundle, client

# 不算「做这个作品用到的工具」的：读文件、找工具、写待办这类与作品内容无关的
_META_TOOLS = {
    "tool_search", "run_skill", "list_skills", "read_file", "read_image", "list_directory", "glob_files",
    "grep_files", "write_file", "edit_file", "add_todo", "update_todo", "web_search", "fetch_webpage",
    "run_subagent", "save_memory", "forget_memory", "ask_question", "get_background_job",
    "stop_background_job", "create_plan", "update_plan_step",
}
_COMMUNITY_PREFIX = "community_"
MAX_TOOLS_USED = 40


def agent_version() -> str:
    try:
        from houdini_agent.utils.updater import get_local_version
        return get_local_version()
    except Exception:
        return "0.0.0"


def tools_used(history: Any) -> List[str]:
    """本次对话里调用过的工具名（按首次出现顺序，去掉读写文件 / 找工具这类元操作）。"""
    out: List[str] = []
    for m in history or []:
        if not isinstance(m, dict):
            continue
        for tc in m.get("tool_calls") or []:
            fn = (tc or {}).get("function") or {}
            n = str(fn.get("name") or (tc or {}).get("name") or "").strip()
            if n and n not in _META_TOOLS and not n.startswith(_COMMUNITY_PREFIX) and n not in out:
                out.append(n)
        # Anthropic 风格的 content 块
        content = m.get("content")
        if isinstance(content, list):
            for blk in content:
                if isinstance(blk, dict) and blk.get("type") == "tool_use":
                    n = str(blk.get("name") or "").strip()
                    if n and n not in _META_TOOLS and not n.startswith(_COMMUNITY_PREFIX) and n not in out:
                        out.append(n)
    return out[:MAX_TOOLS_USED]


def _scene_name(path: str) -> str:
    p = str(path or "").strip().replace("\\", "/").rstrip("/")
    return p.rsplit("/", 1)[-1] if p else ""


def host_info(ctx: Any, app: str) -> Dict[str, str]:
    """{host, app_version, scene}：从已连接软件（core/hosts.connected_apps）里取。"""
    try:
        from houdini_agent.core import hosts
        apps = hosts.connected_apps(ctx)
    except Exception:
        apps = []
    want = "houdini" if app == "houdini" else ("unreal" if app == "unreal" else "")
    pick = next((a for a in apps if a.get("id") == want), None) if want else None
    if pick is None and app == "other" and apps:
        pick = apps[0]
    if pick is None:
        return {"host": "", "app_version": "", "scene": ""}
    if pick.get("id") == "houdini":
        inst = {}
        try:
            inst = ctx.app_active_instance() or {}
        except Exception:
            pass
        if not inst:
            insts = list(getattr(ctx, "_houdini_instances", None) or [])
            inst = next((i for i in insts if i.get("active")), insts[0] if insts else {})
        ver = str(inst.get("houdini") or "").strip()
        scene = str(inst.get("hip_path") or inst.get("path") or inst.get("hip_name") or "")
        return {"host": ("Houdini %s" % ver).strip(), "app_version": ver, "scene": _scene_name(scene)}
    line = (pick.get("lines") or [""])[0]
    head, _, rest = line.partition(" — ")
    scene = ""
    if rest:
        scene = rest.split(" (")[0]
        for pre in ("project ", "scene ", "level "):
            if scene.startswith(pre):
                scene = scene[len(pre):]
        scene = _scene_name(scene)
    ver = ""
    for tok in head.split():
        if tok[:1].isdigit():
            ver = tok
            break
    return {"host": head.strip(), "app_version": ver, "scene": scene}


def build_provenance(ctx: Any, app: str) -> Dict[str, Any]:
    h = host_info(ctx, app)
    sess = getattr(ctx, "app_session", None)
    hist = getattr(sess, "history", None) if sess is not None else None
    return {
        "app_version": h["app_version"],
        "agent_version": agent_version(),
        "provenance": {
            "generated_by_agent": True,
            "host": h["host"],
            "scene": h["scene"],
            "tools_used": tools_used(hist),
            "published_from": "app",
        },
    }


def prepare(ctx: Any, kw: Dict[str, Any], mode: str = "publish") -> Dict[str, Any]:
    """校验草稿和元数据，返回发布卡数据（不联网）。不合规抛 bundle.BundleError。"""
    post_id = str(kw.get("post_id") or "").strip()
    if mode == "update" and not post_id:
        raise bundle.BundleError("更新作品需要 post_id（用 community_my_posts 查）")
    meta_only = bool(kw.get("meta_only")) and mode == "update"
    meta = bundle.check_meta(kw.get("title"), kw.get("summary"), kw.get("tags"), kw.get("app"))
    scan: Dict[str, Any] = {}
    if not meta_only:
        d = bundle.draft_dir(kw.get("draft"))
        if not d.is_dir():
            raise bundle.BundleError("草稿不存在：%s（先用 community_create_draft 建草稿）" % d)
        scan = bundle.scan_draft(d, kw.get("files") or [])
    prov = build_provenance(ctx, meta["app"])
    meta.update(app_version=prov["app_version"], agent_version=prov["agent_version"],
                provenance=prov["provenance"])
    return {
        "mode": mode, "post_id": post_id, "meta_only": meta_only, "meta": meta,
        "draft": scan.get("draft", ""), "index": scan.get("index", ""), "cover": scan.get("cover", ""),
        "site_files": scan.get("site_files", 0), "site_bytes": scan.get("site_bytes", 0),
        "files": [{"name": f["name"], "size": f["size"], "path": f["path"]} for f in scan.get("files", [])],
        "files_bytes": scan.get("files_bytes", 0), "warnings": scan.get("warnings", []),
        "files_arg": list(kw.get("files") or []),
    }


def file_url(path: str) -> str:
    if not path:
        return ""
    return Path(path).resolve().as_uri()


def card_block(cid: str, prep: Dict[str, Any]) -> Dict[str, Any]:
    """聊天里的发布卡（kind=community_publish）。"""
    m = prep["meta"]
    return {
        "kind": "community_publish", "cid": cid, "mode": prep["mode"], "post_id": prep["post_id"],
        "meta_only": prep["meta_only"], "title": m["title"], "summary": m["summary"], "tags": m["tags"],
        "app": m["app"], "app_version": m.get("app_version", ""), "agent_version": m.get("agent_version", ""),
        "provenance": m.get("provenance", {}),
        "files": [{"name": f["name"], "size": f["size"]} for f in prep["files"]],
        "site_files": prep["site_files"], "site_bytes": prep["site_bytes"],
        "total_bytes": prep["site_bytes"] + prep["files_bytes"],
        "preview": file_url(prep["index"]), "cover": file_url(prep["cover"]), "draft": prep["draft"],
        "warnings": prep["warnings"], "state": "pending", "progress": 0, "stage": "", "error": "",
        "post_url": "", "post_status": "",
    }


def run_upload(prep: Dict[str, Any], on_progress: Optional[Callable[[str, int], None]] = None,
               should_stop: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """用户确认后：重新校验 → 打包 → 上传。返回 {"post", "url"}；失败抛 BundleError / CommunityError。"""
    if not client.is_logged_in():
        raise client.CommunityError("还没有登录社区账号", "unauthorized", 401)
    prog = on_progress or (lambda stage, pct: None)
    meta = dict(prep["meta"])
    zip_path = None
    try:
        if not prep.get("meta_only"):
            prog("检查草稿", 0)
            scan = bundle.scan_draft(Path(prep["draft"]), prep.get("files_arg") or [])
            prog("打包", 0)
            zip_path = bundle.work_dir() / ("bundle_%d_%d.zip" % (os.getpid(), int(time.time() * 1000)))
            bundle.build_bundle(scan, zip_path)

        def up(sent, total):
            prog("上传", int(sent * 100 / max(1, total)))

        prog("上传", 0)
        if prep["mode"] == "update":
            post = client.update(prep["post_id"], meta, str(zip_path) if zip_path else "",
                                 on_progress=up, should_stop=should_stop)
        else:
            post = client.publish(meta, str(zip_path), on_progress=up, should_stop=should_stop)
    finally:
        if zip_path is not None:
            try:
                os.remove(zip_path)
            except OSError:
                pass
    return {"post": post, "url": client.post_url(post["id"])}


def outcome_text(prep: Dict[str, Any], res: Optional[Dict[str, Any]] = None, error: str = "",
                 cancelled: bool = False) -> str:
    """交给 Agent 的结果说明。"""
    title = prep["meta"]["title"]
    verb = "更新" if prep["mode"] == "update" else "发布"
    if cancelled:
        return "用户取消了%s「%s」，没有上传任何内容。" % (verb, title)
    if error:
        return "%s「%s」失败：%s" % (verb, title, error)
    post = (res or {}).get("post") or {}
    status = post.get("status") or ""
    st = {"pending": "等待管理员审核（作者第一次发布需要审核，通过后公开）",
          "published": "已公开", "rejected": "被驳回", "removed": "已下架"}.get(status, status or "未知")
    return "已%s「%s」到 Houdini Agent 社区：%s\n状态：%s\n作品 id：%s" % (
        verb, title, (res or {}).get("url", ""), st, post.get("id", ""))
