# -*- coding: utf-8 -*-
"""Agent 起草社区帖子（community_draft_thread）：本地校验草稿 → 聊天里的确认卡 → 用户点「发帖」后才上传。

草稿里的图片 / 附件是本机路径。正文里可以直接写 ![说明](<本机图片路径>)：发帖时图片先上传（POST /media），
路径换成 /api/community/media/<id>；列在 images 里但正文没引用的图片接在正文末尾。附件上传后放进 attachments。
用户可以在卡片上改分区、标题、正文和标签，去掉不想发的图片或附件。
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from houdini_agent.community import client

CATEGORIES = {"question": "提问求助", "share": "分享与教程", "works": "作品讨论", "feedback": "建议与反馈"}
MAX_TAGS = 5
MAX_IMAGES = 9
MAX_ATTACHMENTS = 5
TAG_RE = re.compile(r"^[a-z0-9-]{1,32}$")
# 服务器允许的附件扩展名（houdini-agent-community threads.FILE_EXTS）
FILE_EXTS = {
    ".hip", ".hipnc", ".hiplc", ".hda", ".hdanc", ".hdalc", ".otl", ".otlnc", ".otllc",
    ".bgeo", ".sc", ".geo", ".obj", ".fbx", ".abc", ".usd", ".usda", ".usdc", ".usdz", ".vdb", ".gltf", ".glb",
    ".blend", ".ma", ".mb", ".uasset", ".umap", ".unitypackage",
    ".py", ".vfl", ".vex", ".json", ".txt", ".md", ".csv", ".xml", ".yaml", ".yml",
    ".zip", ".7z", ".rar", ".tar", ".gz",
    ".png", ".jpg", ".jpeg", ".exr", ".hdr", ".tif", ".tiff", ".pdf", ".mp4", ".mov", ".webm",
}


class DraftError(ValueError):
    pass


def _fields(kw: Dict[str, Any]) -> Dict[str, Any]:
    """分区 / 标题 / 正文 / 标签的校验（起草时和用户在卡片上改过之后都用）。"""
    cat = str(kw.get("category") or "").strip()
    if cat not in CATEGORIES:
        raise DraftError("分区只能是 question（提问求助）、share（分享与教程）、works（作品讨论）、feedback（建议与反馈）")
    title = str(kw.get("title") or "").strip()
    if not (client.THREAD_TITLE[0] <= len(title) <= client.THREAD_TITLE[1]):
        raise DraftError("标题需要 %d–%d 个字（现在 %d 个）" % (client.THREAD_TITLE + (len(title),)))
    body = str(kw.get("body") or "").strip()
    if not body:
        raise DraftError("正文不能为空")
    if len(body) > client.THREAD_BODY_MAX:
        raise DraftError("正文不能超过 %d 字（现在 %d 字）" % (client.THREAD_BODY_MAX, len(body)))
    tags: List[str] = []
    for t in kw.get("tags") or []:
        t = str(t).strip().lower()
        if not t:
            continue
        if not TAG_RE.match(t):
            raise DraftError("标签只能用小写字母、数字和 -（每个不超过 32 个字符）：%r" % t)
        if t not in tags:
            tags.append(t)
    if len(tags) > MAX_TAGS:
        raise DraftError("标签最多 %d 个" % MAX_TAGS)
    return {"category": cat, "title": title, "body": body, "tags": tags}


def _media_list(paths: Any, kind: str, limit: int) -> List[Dict[str, Any]]:
    out = []
    for p in paths or []:
        p = str(p or "").strip()
        if p.lower().startswith("file:"):
            from urllib.parse import unquote, urlparse
            p = unquote(urlparse(p).path).lstrip("/") if os.name == "nt" else unquote(urlparse(p).path)
        try:
            info = client.check_media(p, kind)
        except client.CommunityError as e:
            raise DraftError(str(e))
        if kind == "file":
            ext = os.path.splitext(info["name"])[1].lower()
            if ext not in FILE_EXTS:
                raise DraftError("社区不接受这种附件（%s）。Houdini 工程、模型、贴图、脚本和压缩包可以上传；"
                                 "其它文件请先打成 .zip" % info["name"])
        path = str(Path(p).resolve())
        if any(x["path"] == path for x in out):
            continue
        out.append({"path": path, "name": info["name"], "size": info["size"]})
    if len(out) > limit:
        raise DraftError("%s最多 %d 个（现在 %d 个）" % ("图片" if kind == "image" else "附件", limit, len(out)))
    return out


def prepare(kw: Dict[str, Any]) -> Dict[str, Any]:
    """校验 Agent 给的草稿（不联网）。失败抛 DraftError，信息直接给 Agent 看。"""
    d = _fields(kw)
    d["images"] = _media_list(kw.get("images"), "image", MAX_IMAGES)
    d["attachments"] = _media_list(kw.get("attachments"), "file", MAX_ATTACHMENTS)
    return d


def card_block(cid: str, draft: Dict[str, Any]) -> Dict[str, Any]:
    """聊天里的发帖确认卡（kind=community_thread）。"""
    return {
        "kind": "community_thread", "cid": cid, "category": draft["category"], "title": draft["title"],
        "body": draft["body"], "tags": list(draft["tags"]),
        "images": [{"name": m["name"], "size": m["size"], "url": Path(m["path"]).as_uri()} for m in draft["images"]],
        "attachments": [{"name": m["name"], "size": m["size"]} for m in draft["attachments"]],
        "state": "pending", "progress": 0, "stage": "", "error": "", "thread_url": "", "thread_id": 0,
    }


def apply_edits(draft: Dict[str, Any], edits: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """用户在卡片上的修改：分区 / 标题 / 正文 / 标签，以及保留哪些图片和附件（下标列表）。"""
    e = edits or {}
    merged = {k: e.get(k, draft[k]) for k in ("category", "title", "body", "tags")}
    out = _fields(merged)

    def keep(key):
        items = draft[key]
        if not isinstance(e.get(key), list):
            return list(items)
        idx = {int(i) for i in e[key] if str(i).lstrip("-").isdigit()}
        return [m for i, m in enumerate(items) if i in idx]

    out["images"] = keep("images")
    out["attachments"] = keep("attachments")
    return out


def _path_forms(path: str) -> List[str]:
    p = Path(path)
    forms = {str(p), str(p).replace("\\", "/"), p.as_uri()}
    return sorted(forms, key=len, reverse=True)


def link_images(body: str, uploaded: List[Dict[str, Any]]) -> str:
    """把正文里引用本机图片路径的地方换成上传后的地址；没被引用的图片接在末尾。
    uploaded: [{"path", "name", "media"}]。正文里引用了但没上传（用户去掉了）的图片整段删掉。"""
    out = body
    tail = []
    for u in uploaded:
        url = "/api/community/media/%s" % u["media"]["id"]
        hit = False
        for f in _path_forms(u["path"]):
            for target in (f, "<%s>" % f):
                pat = re.compile(r"(!\[[^\]]*\]\()" + re.escape(target) + r"(\))")
                out, n = pat.subn(lambda m: m.group(1) + url + m.group(2), out)
                hit = hit or n > 0
        if not hit:
            tail.append(client.media_markdown(u["media"]))
    # 还指向本机的图片（用户在卡片上去掉了，或路径写错）不能发出去：删掉
    out = re.sub(r"!\[[^\]]*\]\((?!/api/community/media/)(?:file:|[A-Za-z]:[\\/]|/)[^)]*\)\n?", "", out)
    if tail:
        out = out.rstrip() + "\n\n" + "\n\n".join(tail)
    return out.strip()


def run_post(draft: Dict[str, Any], edits: Optional[Dict[str, Any]] = None,
             on_progress: Optional[Callable[[str, int], None]] = None,
             should_stop: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """用户确认后：上传图片和附件 → 发帖。返回 {"thread", "url"}；失败抛 DraftError / CommunityError。"""
    if not client.is_logged_in():
        raise client.CommunityError("还没有登录社区账号", "unauthorized", 401)
    d = apply_edits(draft, edits)
    prog = on_progress or (lambda stage, pct: None)
    items = [("image", m) for m in d["images"]] + [("file", m) for m in d["attachments"]]
    total = sum(m["size"] for _, m in items) or 1
    done = 0
    images, files = [], []
    for kind, m in items:
        if should_stop and should_stop():
            raise client.CommunityError("已取消上传", "cancelled")
        label = "上传图片 %s" % m["name"] if kind == "image" else "上传附件 %s" % m["name"]
        prog(label, int(done * 100 / total))

        def up(sent, n, _base=done):
            prog(label, int(min(total, _base + sent * m["size"] / max(1, n)) * 100 / total))

        res = client.upload_media(m["path"], kind, on_progress=up, should_stop=should_stop)
        done += m["size"]
        (images if kind == "image" else files).append(dict(m, media=res["media"]))
    prog("发帖", 100)
    body = link_images(d["body"], images)
    thread = client.create_thread({"category": d["category"], "title": d["title"], "body": body, "tags": d["tags"],
                                   "attachments": [f["media"]["id"] for f in files]})
    return {"thread": thread, "url": client.thread_url(thread.get("id"))}


def outcome_text(draft: Dict[str, Any], res: Optional[Dict[str, Any]] = None, cancelled: bool = False) -> str:
    if cancelled:
        return "用户取消了发帖「%s」，没有发出任何内容。" % draft["title"]
    t = (res or {}).get("thread") or {}
    return "帖子「%s」已发到社区（%s），所有人都能看到：%s" % (
        t.get("title") or draft["title"], CATEGORIES.get(t.get("category") or draft["category"], ""), (res or {}).get("url", ""))
