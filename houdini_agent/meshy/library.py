# -*- coding: utf-8 -*-
"""Meshy 资产库（本地索引）：定期同步账号下的云端任务，只拉元数据和图片；模型按需下载。

  - 索引：cache/meshy/library.json（id → 记录），同步时增量合并（已知且已结束的任务遇到即停）。
  - 图片：3D 任务的缩略图、生图任务的全部结果图，同步时下载到 cache/meshy/<id>/。
  - 模型：ensure_model() 用到时才下载（预签名 URL 会过期，下载前按任务号重新取一次）。
  - 云端文件只保留约 3 天（expires_at）：同步时把 PREFETCH_BEFORE_EXPIRY 内就要过期、还没下载的
    3D 模型先下到本地，免得用户没来得及用就永久丢失；已过期的不再尝试下载。
  - export() 把模型和贴图复制到任意目录，交给 Houdini / UE / Blender 或直接给用户。
线程安全：索引读写都在 _lock 内；网络下载在锁外。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import config
from .client import MeshyClient, MeshyError

# 同步哪些能力的任务（端点见 config.ENDPOINTS）
KINDS_3D = ("text-to-3d", "image-to-3d", "multi-image-to-3d", "retexture", "remesh")
KINDS_IMAGE = ("text-to-image", "image-to-image")
KINDS = KINDS_3D + KINDS_IMAGE
KIND_LABELS = {
    "text-to-3d": "文生3D", "image-to-3d": "图生3D", "multi-image-to-3d": "多图生3D",
    "retexture": "重打材质", "remesh": "重拓扑", "text-to-image": "文生图", "image-to-image": "图生图",
}
MODEL_FORMATS = ("glb", "fbx", "obj", "usdz", "stl", "blend")
TEX_KEYS = ("base_color", "normal", "roughness", "metallic", "emission")
_TERMINAL = ("SUCCEEDED", "FAILED", "CANCELED", "EXPIRED")
_PAGE = 50
SYNC_INTERVAL = 30 * 60          # 后台定期同步间隔（秒）
PREFETCH_BEFORE_EXPIRY = 48 * 3600   # 云端过期前多久把模型先下载到本地

SCHEMA = 2                       # 记录字段变了就加 1：旧索引会自动全量重同步一次
_lock = threading.RLock()
_index = None                    # dict | None（首次用到时从磁盘读）
_meta = {"synced_at": 0.0, "last_error": "", "schema": 0}


# ─────────────────────────── 索引读写 ───────────────────────────

def _root():
    return os.path.dirname(config.assets_dir("_"))       # cache/meshy


def _index_path():
    return os.path.join(_root(), "library.json")


def _load():
    global _index
    if _index is not None:
        return _index
    _index = {}
    try:
        with open(_index_path(), encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            _index = d.get("items") or {}
            _meta.update(d.get("meta") or {})
    except Exception:
        pass
    return _index


def _save():
    p = _index_path()
    tmp = p + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"meta": _meta, "items": _index}, f, ensure_ascii=False)
    os.replace(tmp, p)


def reset():
    """退出账号时清空内存索引（磁盘上的图片 / 模型缓存保留）。"""
    global _index
    with _lock:
        _index = {}
        _meta.update(synced_at=0.0, last_error="", schema=SCHEMA)
        try:
            os.remove(_index_path())
        except OSError:
            pass


def status():
    with _lock:
        idx = _load()
        return {"count": len(idx), "synced_at": _meta.get("synced_at") or 0, "last_error": _meta.get("last_error") or ""}


# ─────────────────────────── 记录 ───────────────────────────

def _ts(v):
    try:
        v = float(v or 0)
    except (TypeError, ValueError):
        return 0.0
    return v / 1000.0 if v > 1e12 else v


def _record(kind, task, old):
    tid = str(task.get("id") or task.get("task_id") or "")
    model_urls = task.get("model_urls") or {}
    tex = (task.get("texture_urls") or [{}])[0] or {}
    images = [u for u in (task.get("image_urls") or []) if isinstance(u, str)]
    src_image = task.get("image_url") or ""
    rec = {
        "id": tid,
        "kind": kind,
        "status": str(task.get("status") or "").upper(),
        "prompt": str(task.get("prompt") or task.get("texture_prompt") or task.get("text_style_prompt")
                      or task.get("name") or ""),
        "art_style": str(task.get("art_style") or ""),
        "created_at": _ts(task.get("created_at")),
        "credits": task.get("consumed_credits"),
        "formats": sorted(k for k, v in model_urls.items() if v and k in MODEL_FORMATS),
        "textures": sorted(k for k, v in tex.items() if v and k in TEX_KEYS),
        "texture_sets": len(task.get("texture_urls") or []),
        "source_task": str(task.get("input_task_id") or task.get("preview_task_id") or ""),
        # data URI 不存（很大）；http 地址会过期，只作参考
        "source_image": src_image if isinstance(src_image, str) and src_image.startswith("http") else "",
        "error": str((task.get("task_error") or {}).get("message") or "") if isinstance(task.get("task_error"), dict) else "",
        "expires_at": _ts(task.get("expires_at")),
        "thumb_url": str(task.get("thumbnail_url") or (images[0] if images else "")),
        "image_urls": images,
        # 本地文件（同步 / 下载后填）
        "thumb": (old or {}).get("thumb", ""),
        "gone": (old or {}).get("gone", False),       # 图片已被 Meshy 删除（403/404），不再尝试
        "images": (old or {}).get("images", []),
        "files": (old or {}).get("files", {}),
    }
    return rec


def cloud_expired(r, now=None):
    if r.get("gone"):
        return True
    e = r.get("expires_at") or 0
    return bool(e) and e < (now or time.time())


def _local_files(tid):
    """磁盘上已有的模型文件（兼容旧缓存 model.glb / textures/）。"""
    files = {}
    for fmt in MODEL_FORMATS:
        p = config.asset_path(tid, "model." + fmt)
        if os.path.isfile(p):
            files[fmt] = p
    tdir = config.asset_path(tid, "textures")
    if os.path.isdir(tdir) and os.listdir(tdir):
        files["textures"] = tdir
    return files


# ─────────────────────────── 同步 ───────────────────────────

def sync(full=False, should_stop=None, on_progress=None):
    """同步云端任务到本地索引并下载图片。full=False 时每个能力翻到"整页都是已知且已结束"就停。
    返回 {"added", "updated", "images", "errors"}。"""
    client = MeshyClient()
    with _lock:
        idx = _load()
        if (_meta.get("schema") or 0) < SCHEMA:
            full = True                                  # 旧版索引缺字段：整表重扫一次
        known = {k: v.get("status") for k, v in idx.items()}
    added = updated = 0
    errors = []
    fetched = []
    for kind in KINDS:
        if kind not in config.ENDPOINTS:
            continue
        page = 1
        while True:
            if should_stop and should_stop():
                break
            try:
                tasks = client.list_tasks(kind, page_num=page, page_size=_PAGE)
            except Exception as e:
                errors.append("%s: %s" % (kind, e))
                break
            fresh = 0
            for t in tasks:
                tid = str(t.get("id") or "")
                if not tid:
                    continue
                st = str(t.get("status") or "").upper()
                if known.get(tid) != st or st not in _TERMINAL:
                    fresh += 1
                fetched.append((kind, t))
            if on_progress:
                on_progress("%s 第 %d 页" % (KIND_LABELS.get(kind, kind), page))
            if len(tasks) < _PAGE or (not full and fresh == 0):
                break
            page += 1
    with _lock:
        idx = _load()
        for kind, t in fetched:
            tid = str(t.get("id"))
            old = idx.get(tid)
            rec = _record(kind, t, old)
            rec["files"] = {**rec["files"], **_local_files(tid)}
            if old is None:
                added += 1
            elif old.get("status") != rec["status"]:
                updated += 1
            idx[tid] = rec
        now = time.time()
        todo = [r for r in idx.values() if r["status"] == "SUCCEEDED" and not cloud_expired(r, now) and _needs_images(r)]
        soon = [r["id"] for r in idx.values() if r["status"] == "SUCCEEDED" and r["kind"] in KINDS_3D
                and not cloud_expired(r, now) and (r.get("expires_at") or 0) - now < PREFETCH_BEFORE_EXPIRY
                and "glb" in (r.get("formats") or []) and "glb" not in _local_files(r["id"])]
    n_img = _download_images(client, todo, should_stop)
    for tid in soon:
        if should_stop and should_stop():
            break
        try:
            ensure_model(tid, "glb", should_stop=should_stop)
        except Exception as e:
            print("[meshy library] prefetch %s failed: %s" % (tid, e))
    with _lock:
        _meta["synced_at"] = time.time()
        if not errors:
            _meta["schema"] = SCHEMA
        _meta["last_error"] = "; ".join(errors)[:300]
        _save()
    if errors and not fetched:
        raise MeshyError("资产库同步失败：" + "; ".join(errors)[:300])
    return {"added": added, "updated": updated, "images": n_img, "prefetched": len(soon), "errors": errors}


def _needs_images(r):
    if r.get("gone"):
        return False
    if r["kind"] in KINDS_IMAGE:
        return len([p for p in r.get("images") or [] if os.path.isfile(p)]) < len(r.get("image_urls") or [])
    return bool(r.get("thumb_url")) and not (r.get("thumb") and os.path.isfile(r["thumb"]))


def _download_images(client, recs, should_stop):
    failed = []

    def one(r):
        if should_stop and should_stop():
            return 0
        tid = r["id"]
        n = 0
        try:
            if r["kind"] in KINDS_IMAGE:
                for i, u in enumerate(r.get("image_urls") or []):
                    ext = os.path.splitext(u.split("?")[0])[1] or ".png"
                    p = config.asset_path(tid, "image_%d%s" % (i, ext))
                    if not os.path.isfile(p):
                        client.download(u, p)
                        n += 1
                    with _lock:                           # 逐张记下：后面的失败不影响已下好的
                        r["images"] = sorted(set(r.get("images") or []) | {p})
                        r["thumb"] = r["images"][0]
            else:
                p = config.asset_path(tid, "thumb.png")
                if not os.path.isfile(p):
                    client.download(r["thumb_url"], p)
                    n += 1
                with _lock:
                    r["thumb"] = p
        except Exception as e:
            msg = str(e)
            if " 403" in msg or " 404" in msg:           # 文件已被删除：记下，以后不再下载
                with _lock:
                    r["gone"] = True
            failed.append(tid)
        return n

    if not recs:
        return 0
    with ThreadPoolExecutor(max_workers=6) as ex:
        n = sum(ex.map(one, recs))
    if failed:
        print("[meshy library] %d 个资产的图片已不可下载（云端已删除），以后跳过" % len(failed))
    return n


# ─────────────────────────── 查询 ───────────────────────────

def items(kind=None, query="", include_failed=False):
    """按时间倒序的记录列表（拷贝）。kind 可为 "3d" / "image" / 具体能力。"""
    q = [w for w in str(query or "").lower().split() if w]
    with _lock:
        recs = [dict(r) for r in _load().values()]
    out = []
    for r in recs:
        if not include_failed and r["status"] != "SUCCEEDED":
            continue
        if kind == "3d" and r["kind"] not in KINDS_3D or kind == "image" and r["kind"] not in KINDS_IMAGE:
            continue
        if kind and kind not in ("3d", "image") and r["kind"] != kind:
            continue
        hay = (r["prompt"] + " " + r["art_style"] + " " + r["id"] + " " + KIND_LABELS.get(r["kind"], "")).lower()
        if q and not all(w in hay for w in q):
            continue
        _flags(r)
        out.append(r)
    out.sort(key=lambda r: r.get("created_at") or 0, reverse=True)
    return out


def get(asset_id):
    aid = str(asset_id or "").strip()
    with _lock:
        idx = _load()
        r = idx.get(aid) if aid else None
        if r is None and len(aid) >= 6:
            hits = [v for k, v in idx.items() if k.startswith(aid)]
            r = hits[0] if len(hits) == 1 else None      # id 按时间排序，前缀常重复：只接受唯一前缀
        if r is None:
            return None
        r = dict(r)
    _flags(r)
    return r


def _flags(r):
    """补上本地文件与可用性：local = 模型已在本地；expired = 云端已过期且本地没有。"""
    r["files"] = {**(r.get("files") or {}), **_local_files(r["id"])}
    if r["kind"] in KINDS_IMAGE:
        r["local"] = any(os.path.isfile(p) for p in r.get("images") or [])
    else:
        r["local"] = any(f in r["files"] for f in MODEL_FORMATS)
    r["expired"] = cloud_expired(r) and not r["local"]
    return r


# ─────────────────────────── 按需下载 / 导出 ───────────────────────────

def houdini_format(asset_id):
    """导入 Houdini 用的格式：生成时已下载 fbx（Meshy T3 四边面）就用 fbx，否则 glb（三角化）。"""
    r = get(asset_id)
    tid = r["id"] if r else str(asset_id)
    return "fbx" if os.path.isfile(config.asset_path(tid, "model.fbx")) else "glb"


def ensure_model(asset_id, fmt="glb", textures=True, should_stop=None):
    """确保模型（+第一套 PBR 贴图）在本地，返回 {"model", "texture_dir", "textures", "format"}。"""
    r = get(asset_id)
    if r is None:
        raise MeshyError("资产库里没有 %s（先同步资产库）" % asset_id)
    if r["kind"] in KINDS_IMAGE:
        raise MeshyError("%s 是图片资产，没有模型；图片在 %s" % (r["id"], ", ".join(r.get("images") or []) or "（未下载）"))
    fmt = (fmt or "glb").lower()
    tid = r["id"]
    model = config.asset_path(tid, "model." + fmt)
    tdir = config.asset_path(tid, "textures")
    need_tex = textures and r.get("textures") and not (os.path.isdir(tdir) and os.listdir(tdir))
    if not os.path.isfile(model) and cloud_expired(r):
        have = [f for f in MODEL_FORMATS if f in _local_files(tid)]
        raise MeshyError("%s 的云端文件已过期（Meshy 只保留 3 天）%s" % (
            tid, "，本地只有 %s" % "/".join(have) if have else "，本地也没有，只能重新生成"))
    if cloud_expired(r):
        need_tex = False
    if not os.path.isfile(model) or need_tex:
        client = MeshyClient()
        task = client.get_task(r["kind"], tid)          # 重新取，拿到未过期的下载地址
        urls = task.get("model_urls") or {}
        if not os.path.isfile(model):
            url = urls.get(fmt)
            if not url:
                have = sorted(k for k, v in urls.items() if v)
                raise MeshyError("%s 没有 %s 格式（可用：%s）" % (tid, fmt, ", ".join(have) or "无"))
            client.download(url, model)
        if need_tex:
            tex = (task.get("texture_urls") or [{}])[0] or {}
            for key in TEX_KEYS:
                if should_stop and should_stop():
                    break
                url = tex.get(key)
                if url:
                    ext = os.path.splitext(url.split("?")[0])[1] or ".png"
                    try:
                        client.download(url, os.path.join(tdir, key + ext))
                    except Exception as e:
                        print("[meshy library] texture %s/%s failed: %s" % (tid, key, e))
    texs = {}
    if os.path.isdir(tdir):
        for fn in os.listdir(tdir):
            k = os.path.splitext(fn)[0]
            if k in TEX_KEYS:
                texs[k] = os.path.join(tdir, fn)
    with _lock:
        rec = _load().get(tid)
        if rec is not None:
            rec["files"] = _local_files(tid)
            _save()
    return {"model": model, "format": fmt, "texture_dir": tdir if texs else "", "textures": texs}


def _slug(r):
    base = re.sub(r"[^\w\-]+", "_", (r.get("prompt") or r["kind"]).strip())[:40].strip("_") or "asset"
    return "%s_%s" % (base, r["id"][:8])


def export(asset_id, dest_dir, formats=("glb",), textures=True, should_stop=None):
    """把模型（各格式）+ 贴图（或图片资产的图片）复制到 dest_dir/<名字>_<id>/，返回复制后的路径。"""
    r = get(asset_id)
    if r is None:
        raise MeshyError("资产库里没有 %s" % asset_id)
    dest = os.path.join(os.path.abspath(os.path.expanduser(str(dest_dir))), _slug(r))
    os.makedirs(dest, exist_ok=True)
    out = {"dir": dest, "files": {}}
    if r["kind"] in KINDS_IMAGE:
        for p in r.get("images") or []:
            if os.path.isfile(p):
                q = os.path.join(dest, os.path.basename(p))
                shutil.copy2(p, q)
                out["files"].setdefault("images", []).append(q)
        return out
    tex_done = False
    for fmt in formats or ("glb",):
        got = ensure_model(r["id"], fmt, textures=textures and not tex_done, should_stop=should_stop)
        q = os.path.join(dest, _slug(r) + "." + fmt)
        shutil.copy2(got["model"], q)
        out["files"][fmt] = q
        if textures and got["textures"] and not tex_done:
            tdest = os.path.join(dest, "textures")
            os.makedirs(tdest, exist_ok=True)
            out["files"]["textures"] = {k: shutil.copy2(p, os.path.join(tdest, os.path.basename(p))) for k, p in got["textures"].items()}
            tex_done = True
    return out
