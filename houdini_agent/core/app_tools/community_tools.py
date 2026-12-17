# -*- coding: utf-8 -*-
"""社区工具：community_create_draft / community_prepare_publish / community_prepare_update / community_my_posts
（发布作品）和 community_draft_thread（起草帖子）。

发布是公开的，必须由用户确认：prepare 工具只校验草稿、自动填写来源信息并在聊天里显示发布卡，
不上传任何东西；用户在卡片上登录并点「发布」后才打包上传，结果作为本工具的结果返回
（用户迟迟不点、或 Agent 被停止时，结果之后作为新消息发给 Agent）。
发帖同理：community_draft_thread 只在本地校验草稿并显示发帖确认卡，用户在卡片上（可改内容）点「发帖」后
才上传图片 / 附件并发出。
ctx 额外成员：ctx.app_community_card(prep) -> {"state", "text"}（桌面 App 的发布卡；命令行版没有）；
ctx.app_community_thread_card(draft) -> {"state", "text", "data"?}（发帖确认卡）。
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, Optional

from houdini_agent.community import bundle, client, forum, publish

TEMPLATE = Path(__file__).resolve().parents[2] / "plugins" / "core" / "skills" / "community-publish" / "template.html"


def _fn(name, desc, props=None, required=None):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props or {}, "required": required or []}}}


_META_PROPS = {
    "title": {"type": "string", "description": "作品标题，≤80 字，说清楚是什么工具（如「程序化石墙生成器」）"},
    "summary": {"type": "string", "description": "一句话介绍，≤140 字：它做什么、给谁用"},
    "tags": {"type": "array", "items": {"type": "string"},
             "description": "≤6 个标签，小写英文 / 数字 / -（如 terrain, hda, procedural）"},
    "app": {"type": "string", "enum": list(bundle.APPS), "description": "作品属于哪个软件，默认 houdini"},
    "files": {"type": "array", "items": {"type": "string"},
              "description": "额外要附带下载的工程文件（绝对路径；.hda/.hip/.uasset/.zip/.fbx/.usd…）。"
                             "草稿 files/ 目录里的文件会自动附带，不用再列。≤10 个，单个 ≤200 MB"},
}

TOOLS = [
    _fn("community_create_draft",
        "建一个社区作品草稿目录（<用户数据>/community/drafts/<slug>/）：site/index.html 用 community-publish skill 的"
        "模板起步，files/ 放要附带下载的工程文件。返回各路径。写介绍页前先 run_skill('community-publish')。",
        {"slug": {"type": "string", "description": "草稿名：小写字母 / 数字 / - / _，如 stone-wall-generator"},
         "overwrite": {"type": "boolean", "description": "已存在的 index.html 也用模板覆盖（默认不覆盖）"}},
        ["slug"]),
    _fn("community_prepare_publish",
        "把用户用 Agent 做的工具发布到 Houdini Agent 社区（houdini-agent.com/community）的第一步：校验草稿"
        "（介绍页 + 附带文件，本地检查大小 / 数量 / 本机路径 / 密钥）、自动填写来源信息，并在聊天里显示发布确认卡"
        "（预览、文件、大小、登录）。不会上传任何东西：用户在卡片上点「发布」后才上传，发布结果作为本工具的结果返回。"
        "只在用户明确想发布 / 分享到社区时调用；先按 community-publish skill 准备好草稿。",
        dict({"draft": {"type": "string", "description": "草稿名（community_create_draft 的 slug）或草稿目录路径"}},
             **_META_PROPS),
        ["draft", "title", "summary"]),
    _fn("community_prepare_update",
        "更新用户自己已发布的社区作品（同样显示确认卡，用户点「更新」后才上传）。作品包会整体替换（下载计数按文件名保留）；"
        "meta_only=true 时只改标题 / 介绍 / 标签，不重新上传页面和文件。post_id 用 community_my_posts 查。",
        dict({"post_id": {"type": "string", "description": "作品 id（8 位）"},
              "draft": {"type": "string", "description": "草稿名或目录（meta_only 时可省）"},
              "meta_only": {"type": "boolean", "description": "只改元数据，不传作品包"}},
             **_META_PROPS),
        ["post_id", "title", "summary"]),
    _fn("community_draft_thread",
        "起草一篇 Houdini Agent 社区帖子（houdini-agent.com/community 讨论区）并在聊天里显示发帖确认卡："
        "用户可以在卡片上修改分区、标题、正文、标签，去掉图片或附件，点「发帖」后才上传并公开发出；"
        "本工具自己不发任何东西。只在用户明确要你把问题发到社区求助、或把经验 / 作品分享到社区时调用，"
        "先按 community-thread skill 写好草稿；不要自己决定发帖。",
        {"category": {"type": "string", "enum": list(forum.CATEGORIES),
                      "description": "分区：question 提问求助 / share 分享与教程 / works 作品讨论 / feedback 建议与反馈"},
         "title": {"type": "string", "description": "标题，5–120 字，具体说清问题或主题（如「Vellum 布料在碰撞体边缘抖动」）"},
         "body": {"type": "string",
                  "description": "正文 Markdown（≤20000 字，不能写 HTML）。求助帖写清：想做什么、做了什么、实际结果 / 报错原文、"
                                 "软件版本。要放图片就写 ![说明](<images 里那张图的本机路径>)，发帖时自动换成上传后的地址；"
                                 "没写进正文的图片会放在末尾。不要写密钥、本机用户名之类的隐私信息"},
         "tags": {"type": "array", "items": {"type": "string"},
                  "description": "≤5 个标签，小写英文 / 数字 / -（如 vellum, pyro, vex）"},
         "images": {"type": "array", "items": {"type": "string"},
                    "description": "要附上的图片（本机绝对路径，PNG / JPG / GIF / WebP，单张 ≤5 MB，≤9 张），"
                                   "如刚截的视口截图"},
         "attachments": {"type": "array", "items": {"type": "string"},
                         "description": "要附带下载的文件（本机绝对路径，.hip / .hda / .zip 等，≤5 个）。只在用户同意分享时附上"}},
        ["category", "title", "body"]),
    _fn("community_my_posts",
        "列出用户自己在 Houdini Agent 社区发布的作品：id、标题、状态、点赞、下载、反馈、链接。"
        "需要用户已登录社区账号（设置 → 社区账号）。"),
]
READONLY = {"community_my_posts"}
CONFIRM: set = set()
DEFERRED = {"community_create_draft", "community_prepare_publish", "community_prepare_update", "community_my_posts",
            "community_draft_thread"}


def _ok(text, **extra):
    return {"success": True, "result": text, "error": "", **extra}


def _err(text):
    return {"success": False, "result": "", "error": str(text)}


def _create_draft(ctx, kw):
    if not TEMPLATE.is_file():
        return _err("找不到介绍页模板：%s" % TEMPLATE)
    try:
        d = bundle.create_draft(kw.get("slug"), TEMPLATE, overwrite=bool(kw.get("overwrite")))
    except bundle.BundleError as e:
        return _err(e)
    head = "已建草稿" if d["created"] else "草稿已存在（index.html 保留不动）"
    return _ok("%s：%s\n- 介绍页：%s（%s）\n- 图片 / 视频等放进：%s（用相对路径引用，例如 media/hero.jpg）\n"
               "- 要附带下载的工程文件放进：%s\n写好后调用 community_prepare_publish(draft=%r, …)。"
               % (head, d["draft"], d["index"], "已从模板复制" if d["created"] else "已有内容",
                  d["site"], d["files"], Path(d["draft"]).name),
               data=d)


def _prepare(ctx, kw, mode):
    try:
        prep = publish.prepare(ctx, kw, mode=mode)
    except bundle.BundleError as e:
        return _err(e)
    show = getattr(ctx, "app_community_card", None)
    if show is None:
        return _err("发布需要在 Houdini Agent 桌面 App 里由用户确认（命令行版不支持）。草稿已通过校验：%s"
                    % (prep["draft"] or "仅元数据"))
    res = show(prep) or {}
    state = res.get("state")
    text = res.get("text") or ""
    if state == "done":
        return _ok(text, data=res.get("data") or {})
    if state == "cancelled":
        return _ok(text)
    if state == "failed":
        return _err(text)
    # 还在等用户：卡片保留，结果之后作为新消息发来
    return _ok("发布确认卡已显示在聊天里，正在等用户登录并点「%s」。%s"
               "用户操作后结果会作为新消息发给你：不要重复调用，也不要轮询；现在直接结束本轮，"
               "告诉用户在卡片上确认即可。" % ("更新" if mode == "update" else "发布", text and (text + " ") or ""))


def _draft_thread(ctx, kw):
    try:
        draft = forum.prepare(kw)
    except forum.DraftError as e:
        return _err(e)
    show = getattr(ctx, "app_community_thread_card", None)
    if show is None:
        return _err("发帖需要在 Houdini Agent 桌面 App 里由用户确认（命令行版不支持）。草稿已通过校验：「%s」"
                    % draft["title"])
    res = show(draft) or {}
    state = res.get("state")
    text = res.get("text") or ""
    if state == "done":
        return _ok(text, data=res.get("data") or {})
    if state == "cancelled":
        return _ok(text)
    if state == "failed":
        return _err(text)
    return _ok("发帖确认卡已显示在聊天里，正在等用户确认（用户可以先在卡片上修改内容）。%s"
               "用户操作后结果会作为新消息发给你：不要重复调用，也不要轮询；现在直接结束本轮，"
               "告诉用户在卡片上检查并点「发帖」即可。" % (text and (text + " ") or ""))


_STATUS = {"published": "已公开", "removed": "已下架"}


def _my_posts(ctx, kw):
    if not client.is_logged_in():
        return _err("用户还没有登录社区账号：请让用户在 设置 → 社区账号 登录（或在发布卡上登录）")
    try:
        d = client.my_posts()
    except client.CommunityError as e:
        return _err(e)
    items = d.get("items") or []
    if not items:
        return _ok("用户还没有发布过作品。")
    lines = ["用户的社区作品（共 %d 个）：" % int(d.get("total") or len(items))]
    for p in items:
        lines.append("- %s | %s | %s | 赞 %s · 下载 %s · 能用 %s / 不能用 %s | %s" % (
            p.get("id"), p.get("title"), _STATUS.get(p.get("status"), p.get("status")),
            p.get("likes", 0), p.get("downloads", 0), p.get("works", 0), p.get("not_works", 0),
            client.post_url(p.get("id", ""))))
        if p.get("updated_at"):
            lines[-1] += " | 更新于 %s" % time.strftime("%Y-%m-%d", time.localtime(int(p["updated_at"])))
    return _ok("\n".join(lines), data={"items": items})


_HANDLERS = {
    "community_create_draft": _create_draft,
    "community_prepare_publish": lambda ctx, kw: _prepare(ctx, kw, "publish"),
    "community_prepare_update": lambda ctx, kw: _prepare(ctx, kw, "update"),
    "community_my_posts": _my_posts,
    "community_draft_thread": _draft_thread,
}


def handle(ctx, name: str, kw: dict) -> Optional[Dict[str, Any]]:
    fn = _HANDLERS.get(name)
    return fn(ctx, kw or {}) if fn else None
