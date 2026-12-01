# -*- coding: utf-8 -*-
"""长期记忆写入工具：save_memory / forget_memory。

写入的就是 search_memory 与「记忆管理」界面读取的同一个库：
houdini_agent.utils.memory_store.get_memory_store()（全局单例，
cache/memory/agent_memory.db 的 semantic_memory 表）。

- save_memory：先用 find_duplicate_semantic 查重，命中则原地更新（同 id，
  文本以新的为准、置信度取较高值），否则新建；返回记忆 id。
- forget_memory：给 memory_id 精确删除；给 query 只在【完全相同】或
  余弦相似度极高（≥ FORGET_SIM_THRESHOLD）时删除最佳匹配，否则只列候选。
- 尊重全局「长期记忆」开关（ctx._memory_enabled / QSettings memory_enabled）：
  关闭时拒绝写入；forget 仍允许（删除是用户的隐私控制）。
"""

from __future__ import annotations

import re
from typing import Any, Optional

DEDUPE_THRESHOLD = 0.85
FORGET_SIM_THRESHOLD = 0.92
MAX_CONTENT_CHARS = 500

# 与 memory_store.MEMORY_CATEGORIES 保持一致（导入失败时的兜底）
try:
    from houdini_agent.utils.memory_store import MEMORY_CATEGORIES as _CATS
    CATEGORIES = tuple(_CATS)
except Exception:  # pragma: no cover - numpy 等依赖缺失时
    CATEGORIES = ("preference", "command", "debug", "pitfall", "workflow",
                  "knowledge", "user_profile", "general")

# 偏好/画像类属于高层抽象（1），其余默认经验规则层（2）——与 reflection 的分层一致
_LEVEL_BY_CATEGORY = {"preference": 1, "user_profile": 1}

# 明显的密钥/口令形态——命中即拒绝保存
_SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),                 # OpenAI/Anthropic 风格 key
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),                     # AWS access key
    re.compile(r"\bLTAI[0-9A-Za-z]{12,}\b"),                 # 阿里云 AccessKey
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),           # GitHub token
    re.compile(r"\bxox[abpr]-[A-Za-z0-9\-]{10,}"),           # Slack token
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)\b(password|passwd|pwd|secret|api[_\-\s]?key|token|密码|口令|密钥)\s*[:=：]\s*\S{4,}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"),  # JWT
]


TOOLS = [
    {"type": "function", "function": {
        "name": "save_memory",
        "description": (
            "把一条信息写入长期记忆（跨会话保留，之后可被 search_memory 检索、并在相关任务时自动注入）。"
            "只在以下情况调用：用户明确要求你记住某事；或用户陈述了关于自己/项目的【持久】偏好或事实"
            "（如输出语言、命名规范、项目单位制、渲染器、常用路径约定）。"
            "不要保存一次性任务细节、可从场景直接读到的信息、或你自己的推测。"
            "绝对不要保存密码、API Key、Token、私钥等任何机密。"
            "内容写成一句精炼、可独立理解的陈述（≤500 字）。已有高度相似的记忆时会原地更新而非重复写入。"
        ),
        "parameters": {"type": "object", "properties": {
            "content": {"type": "string", "description": "要记住的内容，一句精炼的陈述"},
            "category": {"type": "string", "enum": list(CATEGORIES),
                         "description": "分类：preference 偏好 / command 常用命令 / debug 调试思路 / "
                                        "pitfall 踩坑 / workflow 工作流 / knowledge 技术知识 / "
                                        "user_profile 用户画像 / general 其他。默认 general"},
            "importance": {"type": "number",
                           "description": "重要度/置信度 0~1，默认 0.9（用户明确要求记住的事）"},
        }, "required": ["content"]}}},
    {"type": "function", "function": {
        "name": "forget_memory",
        "description": (
            "删除一条长期记忆。用户要求忘掉/删除某条记忆、或某条记忆已过时错误时使用。"
            "优先给 memory_id（save_memory 返回的 id）精确删除；只给 query 时，"
            "仅当存在内容完全相同或极高相似度的记忆才删除那一条，否则返回候选列表（含 id）供你确认后再按 id 删除。"
        ),
        "parameters": {"type": "object", "properties": {
            "memory_id": {"type": "string", "description": "记忆 id（精确删除）"},
            "query": {"type": "string", "description": "要删除的记忆内容描述（无 id 时使用）"},
        }, "required": []}}},
]

READONLY: set = set()
CONFIRM = {"forget_memory"}
DEFERRED: set = set()

_NAMES = {"save_memory", "forget_memory"}


# ---------------- helpers ----------------

def _get_store():
    """全局 MemoryStore 单例（与 search_memory / 记忆管理 UI 同一实例）。测试可替换。"""
    from houdini_agent.utils.memory_store import get_memory_store
    return get_memory_store()


def _memory_enabled(ctx: Any) -> bool:
    v = getattr(ctx, "_memory_enabled", None)
    if v is not None:
        return bool(v)
    try:
        from houdini_agent.qt_compat import QSettings
        s = QSettings("HoudiniAI", "Assistant")
        val = s.value("memory_enabled", False)
        if isinstance(val, str):
            val = val.lower() == "true"
        return bool(val)
    except Exception:
        return True


def _looks_secret(text: str) -> bool:
    return any(p.search(text) for p in _SECRET_PATTERNS)


def _clamp01(v: Any, default: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, f))


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").strip()).lower()


# ---------------- tools ----------------

def _save(ctx: Any, kw: dict) -> dict:
    if not _memory_enabled(ctx):
        return {"success": False, "error": "长期记忆当前已关闭（用户在设置中禁用）。未保存。"
                                           "如需记住，请让用户先开启「长期记忆」开关。"}
    content = re.sub(r"\s+", " ", str(kw.get("content") or "")).strip()
    if not content:
        return {"success": False, "error": "content 不能为空"}
    if _looks_secret(content):
        return {"success": False, "error": "内容疑似包含密码/API Key/Token 等机密，拒绝写入长期记忆。"
                                           "请不要保存机密信息。"}
    truncated = len(content) > MAX_CONTENT_CHARS
    content = content[:MAX_CONTENT_CHARS]
    category = str(kw.get("category") or "general").strip()
    if category not in CATEGORIES:
        return {"success": False, "error": "category 无效：%r，可选 %s" % (category, ", ".join(CATEGORIES))}
    confidence = _clamp01(kw.get("importance", kw.get("confidence")), 0.9)

    from houdini_agent.utils.memory_store import SemanticRecord
    store = _get_store()
    existing = store.find_duplicate_semantic(content, threshold=DEDUPE_THRESHOLD)
    if existing is not None:
        old_rule = existing.rule
        existing.rule = content
        existing.category = category
        existing.confidence = max(existing.confidence, confidence)
        existing.abstraction_level = min(existing.abstraction_level,
                                         _LEVEL_BY_CATEGORY.get(category, 2))
        existing.embedding = None          # 文本变了，重新编码
        import time as _t
        existing.updated_at = _t.time()
        store.add_semantic(existing)       # INSERT OR REPLACE（同 id）
        msg = "已更新已有的相似记忆（未重复写入）。\nid: %s\n旧内容: %s\n新内容: %s" % (
            existing.id, old_rule, content)
        if truncated:
            msg += "\n（内容超过 %d 字已截断）" % MAX_CONTENT_CHARS
        return {"success": True, "result": msg, "memory_id": existing.id, "action": "updated"}

    rec = SemanticRecord(rule=content, confidence=confidence, category=category,
                         abstraction_level=_LEVEL_BY_CATEGORY.get(category, 2),
                         source_episodes=["user_explicit"])
    mid = store.add_semantic(rec)
    msg = "已保存到长期记忆。\nid: %s\n分类: %s\n内容: %s" % (mid, category, content)
    if truncated:
        msg += "\n（内容超过 %d 字已截断）" % MAX_CONTENT_CHARS
    return {"success": True, "result": msg, "memory_id": mid, "action": "created"}


def _forget(ctx: Any, kw: dict) -> dict:
    store = _get_store()
    mid = str(kw.get("memory_id") or "").strip()
    query = str(kw.get("query") or "").strip()
    if not mid and not query:
        return {"success": False, "error": "需要 memory_id 或 query"}

    if mid:
        rec = store.get_semantic(mid)
        if rec is None:
            return {"success": False, "error": "没有 id 为 %s 的记忆" % mid}
        store.delete_semantic(mid)
        return {"success": True, "result": "已删除记忆 %s：%s" % (mid, rec.rule),
                "deleted": {"id": mid, "content": rec.rule, "category": rec.category}}

    # 按 query：先找完全相同，再算原始余弦相似度（不乘置信度）
    all_recs = store.get_all_semantic()
    if not all_recs:
        return {"success": True, "result": "记忆库为空，没有可删除的记忆。"}
    nq = _norm(query)
    best: Optional[Any] = None
    best_sim = -1.0
    scored = []
    exact = [r for r in all_recs if _norm(r.rule) == nq]
    if exact:
        best, best_sim = exact[0], 1.0
    else:
        emb = store.embedder
        qv = emb.encode(query)
        for r in all_recs:
            if r.embedding is None:
                continue
            sim = float(emb.cosine_similarity(qv, r.embedding))
            scored.append((sim, r))
        scored.sort(key=lambda x: x[0], reverse=True)
        if scored:
            best_sim, best = scored[0]

    if best is not None and best_sim >= FORGET_SIM_THRESHOLD:
        store.delete_semantic(best.id)
        return {"success": True,
                "result": "已删除记忆 %s（相似度 %.3f）：%s" % (best.id, best_sim, best.rule),
                "deleted": {"id": best.id, "content": best.rule, "category": best.category,
                            "similarity": round(best_sim, 3)}}

    cands = [{"id": r.id, "content": r.rule, "category": r.category, "similarity": round(s, 3)}
             for s, r in scored[:5]]
    lines = ["没有足够确定的匹配（需完全相同或相似度 ≥ %.2f），未删除任何记忆。" % FORGET_SIM_THRESHOLD]
    if cands:
        lines.append("最接近的候选（确认后用 forget_memory(memory_id=...) 删除）：")
        lines += ["- %s  [%s] (%.3f) %s" % (c["id"], c["category"], c["similarity"], c["content"])
                  for c in cands]
    return {"success": True, "result": "\n".join(lines), "candidates": cands, "deleted": None}


def handle(ctx: Any, name: str, kw: dict):
    if name not in _NAMES:
        return None
    try:
        if name == "save_memory":
            return _save(ctx, kw or {})
        return _forget(ctx, kw or {})
    except Exception as e:
        return {"success": False, "error": "%s 失败: %s" % (name, e)}
