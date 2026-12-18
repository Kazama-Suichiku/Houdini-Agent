# -*- coding: utf-8 -*-
"""Meshy 资产库工具：meshy_library_search / meshy_library_view / meshy_library_fetch / meshy_library_sync。

资产库是账号下全部 Meshy 生成结果的本地索引（houdini_agent/meshy/library）：后台定期同步元数据和图片，
模型用到时才下载。Agent 先搜、看缩略图，再按需拉模型（可复制到任意目录），交给 Houdini / UE / 其它软件，
或作为 retexture / remesh / rig / image_to_3d 的输入复用。
ctx 额外可选成员：ctx.app_library_changed()（界面刷新资产库）。
"""

from __future__ import annotations

import base64
import os
import time
from typing import Any, Dict, Optional

try:
    from houdini_agent.meshy import library as lib
    from houdini_agent.meshy import config as mcfg
except Exception:          # Meshy 包不可用时整个模块不提供工具
    lib = None
    mcfg = None


def _fn(name, desc, props=None, required=None):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props or {}, "required": required or []}}}


TOOLS = [] if lib is None else [
    _fn("meshy_library_search",
        "搜索用户 Meshy 账号里已生成过的资产（3D 模型和图片，本地索引，免费、瞬时）。"
        "用户要的东西可能已经生成过：生成新资产前先搜一下，能复用就不花 credits。"
        "返回每条的 id、类型、日期、提示词、模型是否已下载 / 云端可用格式。想看长什么样用 meshy_library_view。"
        "Meshy 云端文件只保留 3 天：标着「云端已过期」且本地没有的只能看图，要用就按它的提示词 / 图片重新生成。",
        {"query": {"type": "string", "description": "关键词（匹配提示词 / 风格 / id），空格分隔多个词须同时命中；留空列出最新的"},
         "kind": {"type": "string", "description": "3d | image | text-to-3d | image-to-3d | multi-image-to-3d | retexture | remesh | text-to-image | image-to-image"},
         "limit": {"type": "integer", "description": "默认 20，最多 60"},
         "offset": {"type": "integer"},
         "available_only": {"type": "boolean", "description": "只列现在能直接用的（模型已在本地或云端还没过期）"},
         "include_failed": {"type": "boolean", "description": "也列出失败 / 进行中的任务"}}),
    _fn("meshy_library_view",
        "查看资产库里的资产：详细信息 + 缩略图（图片资产给结果图），图片附在结果后面供你直接看。一次最多 8 个。",
        {"ids": {"type": "array", "items": {"type": "string"}, "description": "资产完整 id"}}, ["ids"]),
    _fn("meshy_library_fetch",
        "把资产库里的 3D 模型下载到本地（只在需要时下载；已下载的直接复用），可同时复制到任意目录。"
        "返回本地文件路径，之后：导入 Houdini 用 import_3d_asset(model_path, texture_dir)（返回里有 fbx 就用 fbx）；"
        "导入 UE 用 ue_import_files(files=[fbx 或 glb])；导入 Blender 直接用 blender_transfer(direction='meshy_to_blender', meshy_id=…)；其它软件 / 交给用户就给 dest_dir 复制出去。"
        "这些路径也能直接作为 meshy_retexture / meshy_remesh / meshy_rig 的 model_path 复用。"
        "图片资产不需要下载（同步时已在本地），用 meshy_library_view 拿路径，可作 meshy_image_to_3d 的 image。",
        {"id": {"type": "string", "description": "资产 id"},
         "formats": {"type": "array", "items": {"type": "string", "enum": list(lib.MODEL_FORMATS)},
                     "description": "要的格式；默认导入 Houdini 用的那个（本地已有四边面 fbx 用 fbx，否则 glb）。UE 推荐 fbx，USD 流程用 usdz"},
         "dest_dir": {"type": "string", "description": "可选：复制到这个目录（会建 <名字>_<id> 子目录，含 textures/）"},
         "textures": {"type": "boolean", "description": "同时下载 PBR 贴图，默认 true"}}, ["id"]),
    _fn("meshy_library_sync",
        "立即同步资产库（后台每 30 分钟会自动同步一次；用户说刚在 Meshy 网页上生成了东西、或搜不到刚生成的资产时用）。",
        {"full": {"type": "boolean", "description": "全量重扫（默认增量，只拉新任务）"}}),
]
READONLY = {"meshy_library_search", "meshy_library_view", "meshy_library_sync"}
CONFIRM: set = set()
DEFERRED: set = set()


def _ok(text, **extra):
    return {"success": True, "result": text, "error": "", **extra}


def _err(text):
    return {"success": False, "result": "", "error": str(text)}


def _date(ts):
    return time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else "?"


def _model_state(r):
    if r["kind"] in lib.KINDS_IMAGE:
        n = len([p for p in r.get("images") or [] if os.path.isfile(p)])
        return "图片 %d 张（本地）" % n
    local = [f for f in lib.MODEL_FORMATS if f in (r.get("files") or {})]
    cloud = [] if lib.cloud_expired(r) else [f for f in r.get("formats") or [] if f not in local]
    parts = []
    if local:
        parts.append("已下载 " + "/".join(local))
    if cloud:
        parts.append("云端 " + "/".join(cloud))
    if r.get("textures"):
        parts.append("PBR " + "/".join(r["textures"]))
    if r.get("expired"):
        parts.append("云端已过期，需重新生成")
    elif cloud and r.get("expires_at"):
        parts.append("云端保留到 %s" % time.strftime("%m-%d %H:%M", time.localtime(r["expires_at"])))
    return "；".join(parts) or "无模型文件"


def _line(r):
    prompt = (r.get("prompt") or "").replace("\n", " ")
    if len(prompt) > 90:
        prompt = prompt[:90] + "…"
    st = "" if r["status"] == "SUCCEEDED" else " [%s]" % r["status"]
    return "- %s | %s | %s%s | %s | %s" % (r["id"], lib.KIND_LABELS.get(r["kind"], r["kind"]), _date(r.get("created_at")),
                                         st, prompt or "（无提示词）", _model_state(r))


def _notify(ctx):
    fn = getattr(ctx, "app_library_changed", None)
    if fn:
        try:
            fn()
        except Exception:
            pass


def _sync(ctx, full=False):
    stop = getattr(ctx, "app_stop_requested", None)
    prog = getattr(ctx, "app_tool_progress", None)
    res = lib.sync(full=full, should_stop=stop,
                   on_progress=(lambda t: prog("meshy_library_sync", "同步 " + t)) if prog else None)
    _notify(ctx)
    return res


def _search(ctx, kw):
    if not mcfg.has_api_key() and not lib.status()["count"]:
        return _err("未配置 Meshy API Key，资产库为空")
    st = lib.status()
    if not st["synced_at"] and mcfg.has_api_key():
        try:
            _sync(ctx)
        except Exception as e:
            return _err("资产库首次同步失败：%s" % e)
        st = lib.status()
    recs = lib.items(kind=kw.get("kind") or None, query=kw.get("query") or "", include_failed=bool(kw.get("include_failed")))
    if kw.get("available_only"):
        recs = [r for r in recs if not r.get("expired")]
    limit = max(1, min(60, int(kw.get("limit") or 20)))
    off = max(0, int(kw.get("offset") or 0))
    page = recs[off:off + limit]
    head = "资产库共 %d 条（上次同步 %s）；匹配 %d 条，显示 %d–%d：" % (
        st["count"], time.strftime("%m-%d %H:%M", time.localtime(st["synced_at"])) if st["synced_at"] else "从未",
        len(recs), off + 1 if page else 0, off + len(page))
    if not page:
        return _ok(head + "\n（没有匹配的资产。可换关键词、kind 或 meshy_library_sync 后再搜）")
    more = "\n还有 %d 条，用 offset=%d 继续。" % (len(recs) - off - len(page), off + len(page)) if len(recs) > off + len(page) else ""
    return _ok(head + "\n" + "\n".join(_line(r) for r in page) + more)


def _sniff(raw):
    if raw[:8] == bytes.fromhex("89504e470d0a1a0a"):
        return "image/png"
    if raw[:3] == bytes.fromhex("ffd8ff"):
        return "image/jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return ""


def _view(ctx, kw):
    ids = [str(x) for x in (kw.get("ids") or []) if str(x).strip()][:8]
    if not ids:
        return _err("需要 ids")
    lines, imgs, order, missing = [], [], [], []
    media = ""
    for aid in ids:
        r = lib.get(aid)
        if r is None:
            missing.append(aid)
            continue
        lines.append(_line(r))
        if r.get("art_style"):
            lines.append("  风格：%s" % r["art_style"])
        if r.get("prompt") and len(r["prompt"]) > 90:
            lines.append("  完整提示词：%s" % r["prompt"])
        if r.get("source_task"):
            lines.append("  来源任务：%s" % r["source_task"])
        if r.get("error"):
            lines.append("  失败原因：%s" % r["error"])
        for f, p in (r.get("files") or {}).items():
            lines.append("  本地 %s：%s" % (f, p))
        if r["kind"] in lib.KINDS_IMAGE:
            for p in r.get("images") or []:
                lines.append("  图片：%s" % p)
        pics = (r.get("images") or [])[:2] if r["kind"] in lib.KINDS_IMAGE else [r.get("thumb")]
        for p in pics:
            if p and os.path.isfile(p) and os.path.getsize(p) < 8 * 1024 * 1024:
                with open(p, "rb") as f:
                    raw = f.read()
                mt = _sniff(raw)
                media = media or mt
                if mt and mt == media:          # 一次只能声明一种图片类型
                    imgs.append(base64.b64encode(raw).decode("ascii"))
                    order.append(r["id"])
    if missing:
        lines.append("找不到：%s（先 meshy_library_search 确认 id，或 meshy_library_sync）" % ", ".join(missing))
    res = _ok("\n".join(lines) + ("\n附图顺序：%s" % ", ".join(order) if order else "\n（没有本地缩略图）"))
    if imgs:
        res["_viewport_images"] = imgs
        res["_image_media_type"] = media
        res["_image_note"] = "[资产库缩略图，顺序：%s] 据此判断哪个可以复用。" % ", ".join(order)
    return res


def _fetch(ctx, kw):
    aid = str(kw.get("id") or "").strip()
    if not aid:
        return _err("需要 id")
    fmts = [str(f).lower() for f in (kw.get("formats") or [lib.houdini_format(aid)])]
    tex = kw.get("textures") is not False
    stop = getattr(ctx, "app_stop_requested", None)
    prog = getattr(ctx, "app_tool_progress", None)
    if prog:
        prog("meshy_library_fetch", "下载 %s …" % aid)
    try:
        if kw.get("dest_dir"):
            out = lib.export(aid, kw["dest_dir"], formats=fmts, textures=tex, should_stop=stop)
            files = out["files"]
            lines = ["已复制到 %s：" % out["dir"]]
        else:
            files, tdir = {}, ""
            for i, f in enumerate(fmts):
                got = lib.ensure_model(aid, f, textures=tex and i == 0, should_stop=stop)
                files[f] = got["model"]
                tdir = tdir or got["texture_dir"]
            if tdir:
                files["textures"] = tdir
            lines = ["已在本地（缓存）："]
    except Exception as e:
        return _err(str(e))
    finally:
        if prog:
            prog("meshy_library_fetch", "")
    _notify(ctx)
    for k, v in files.items():
        if isinstance(v, dict):
            for kk, vv in v.items():
                lines.append("  贴图 %s：%s" % (kk, vv))
        elif isinstance(v, list):
            lines.extend("  %s：%s" % (k, x) for x in v)
        else:
            lines.append("  %s：%s" % (k, v))
    tdir = files.get("textures")
    tdir = os.path.dirname(next(iter(tdir.values()))) if isinstance(tdir, dict) and tdir else tdir
    hints = []
    hm = files.get("fbx") if lib.houdini_format(aid) == "fbx" else (files.get("glb") or files.get("fbx"))
    if hm:
        hints.append("Houdini：import_3d_asset(model_path=%r%s)" % (hm, ", texture_dir=%r" % tdir if tdir else ""))
    ue = files.get("fbx") or files.get("glb")
    if ue:
        hints.append("UE：ue_import_files(files=[%r])" % ue)
    if hints:
        lines.append("下一步可用：" + "；".join(hints))
    return _ok("\n".join(lines), data={"files": files})


def _sync_tool(ctx, kw):
    if not mcfg.has_api_key():
        return _err("未配置 Meshy API Key")
    try:
        r = _sync(ctx, full=bool(kw.get("full")))
    except Exception as e:
        return _err(e)
    st = lib.status()
    text = "同步完成：资产库共 %d 条，新增 %d，状态更新 %d，下载图片 %d 张，快过期先下载的模型 %d 个。" % (
        st["count"], r["added"], r["updated"], r["images"], r["prefetched"])
    if r["errors"]:
        text += "\n部分能力同步失败：" + "; ".join(r["errors"])[:300]
    return _ok(text)


_HANDLERS = {"meshy_library_search": _search, "meshy_library_view": _view,
             "meshy_library_fetch": _fetch, "meshy_library_sync": _sync_tool}


def handle(ctx, name: str, kw: dict) -> Optional[Dict[str, Any]]:
    fn = _HANDLERS.get(name) if lib is not None else None
    return fn(ctx, kw or {}) if fn else None
