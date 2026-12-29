# -*- coding: utf-8 -*-
"""定时任务（App 打开期间生效）：schedule_task / list_scheduled_tasks / cancel_scheduled_task。

- 持久化：ctx.app_cache_dir()/schedules.json（原子写 + 进程内锁）。
- 调度：单个守护线程，每 30s 检查一次；到期时
  ctx.app_enqueue_feedback("【定时任务】<label>\\n<prompt>", label)
  （Agent 空闲时作为新一轮消息投递），然后计算下一次运行时间。
- 错过的运行（App 关闭期间）：启动后只补发【一次】，下一次从“现在”起算，
  不会补发 N 次。
- 控制器启动时调用 start(ctx) 即可让调度在 App 启动时就生效；
  未接线时，第一次任何 app_tools 分派（handle）也会懒启动。
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from houdini_agent.utils.app_dirs import data_root
from typing import Any, Dict, List, Optional

TICK_SECONDS = 30
MIN_EVERY_MINUTES = 5
MAX_EVERY_MINUTES = 7 * 24 * 60
MAX_TASKS = 50
MAX_PROMPT_CHARS = 4000
FILE_NAME = "schedules.json"


TOOLS = [
    {"type": "function", "function": {
        "name": "schedule_task",
        "description": (
            "创建一个定时任务：到点时把 prompt 作为一条新消息自动发给你（Agent）执行。"
            "只在 App 打开期间生效；App 关闭期间错过的运行会在下次启动时补发一次（不会补发多次）。"
            "三选一：every_minutes（每 N 分钟，≥5）、daily_at（每天本地时间 \"HH:MM\"）、"
            "once_at（一次性，本地时间 \"YYYY-MM-DD HH:MM\"）。"
            "prompt 要写成到点后你能独立执行的完整指令（包含路径/节点等上下文）。"
        ),
        "parameters": {"type": "object", "properties": {
            "prompt": {"type": "string", "description": "到点时发给 Agent 的完整指令"},
            "every_minutes": {"type": "integer", "description": "每隔 N 分钟运行一次（≥5）"},
            "daily_at": {"type": "string", "description": "每天的本地时间 \"HH:MM\"（24 小时制）"},
            "once_at": {"type": "string", "description": "一次性运行的本地时间 \"YYYY-MM-DD HH:MM\""},
            "label": {"type": "string", "description": "简短标签（显示用）"},
        }, "required": ["prompt"]}}},
    {"type": "function", "function": {
        "name": "list_scheduled_tasks",
        "description": "列出所有定时任务（id、标签、周期、下次运行时间、已运行次数）。",
        "parameters": {"type": "object", "properties": {}, "required": []}}},
    {"type": "function", "function": {
        "name": "cancel_scheduled_task",
        "description": "取消（删除）一个定时任务。",
        "parameters": {"type": "object", "properties": {
            "task_id": {"type": "string", "description": "list_scheduled_tasks 返回的任务 id"},
        }, "required": ["task_id"]}}},
]

READONLY = {"list_scheduled_tasks"}
CONFIRM = {"schedule_task"}
DEFERRED: set = set()

_NAMES = {"schedule_task", "list_scheduled_tasks", "cancel_scheduled_task"}

_lock = threading.RLock()
_state: Dict[str, Any] = {"ctx": None, "thread": None, "stop": None}


# ---------------- 时间计算（纯函数，便于测试） ----------------

def parse_hhmm(s: str):
    s = str(s or "").strip().replace("：", ":")
    try:
        hh, mm = s.split(":")
        h, m = int(hh), int(mm)
    except Exception:
        raise ValueError("daily_at 格式应为 \"HH:MM\"，收到 %r" % s)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError("daily_at 时间越界: %r" % s)
    return h, m


def parse_once(s: str) -> float:
    s = str(s or "").strip().replace("T", " ").replace("：", ":")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try:
            return datetime.strptime(s, fmt).timestamp()
        except ValueError:
            continue
    raise ValueError("once_at 格式应为 \"YYYY-MM-DD HH:MM\"（本地时间），收到 %r" % s)


def next_daily(h: int, m: int, now: float) -> float:
    """严格晚于 now 的下一个本地 HH:MM。"""
    dt_now = datetime.fromtimestamp(now)
    cand = dt_now.replace(hour=h, minute=m, second=0, microsecond=0)
    if cand.timestamp() <= now:
        cand = cand + timedelta(days=1)
        # 夏令时等边界：重新按日期取 HH:MM
        cand = cand.replace(hour=h, minute=m)
    return cand.timestamp()


def first_run(task: dict, now: float) -> Optional[float]:
    kind = task["kind"]
    if kind == "every":
        return now + int(task["every_minutes"]) * 60
    if kind == "daily":
        h, m = parse_hhmm(task["daily_at"])
        return next_daily(h, m, now)
    if kind == "once":
        return parse_once(task["once_at"])
    return None


def next_after_fire(task: dict, now: float) -> Optional[float]:
    """任务在 now 触发后的下一次运行时间；None = 不再运行（once）。
    一律从 now 起算——错过的多次运行折叠成一次。"""
    kind = task["kind"]
    if kind == "every":
        return now + int(task["every_minutes"]) * 60
    if kind == "daily":
        h, m = parse_hhmm(task["daily_at"])
        return next_daily(h, m, now)
    return None


def _fmt(ts: Optional[float]) -> str:
    if not ts:
        return "-"
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def _spec(task: dict) -> str:
    k = task.get("kind")
    if k == "every":
        return "每 %s 分钟" % task.get("every_minutes")
    if k == "daily":
        return "每天 %s" % task.get("daily_at")
    if k == "once":
        return "一次性 %s" % task.get("once_at")
    return "?"


# ---------------- 存储 ----------------

def _path(ctx: Any) -> Path:
    fn = getattr(ctx, "app_cache_dir", None)
    base = Path(fn()) if fn else data_root()
    base.mkdir(parents=True, exist_ok=True)
    return base / FILE_NAME


def _load(ctx: Any) -> List[dict]:
    p = _path(ctx)
    with _lock:
        if not p.is_file():
            return []
        try:
            data = json.loads(p.read_text(encoding="utf-8") or "{}")
        except Exception as e:
            print("[schedule] %s 解析失败，忽略: %s" % (p, e))
            return []
        tasks = data.get("tasks") if isinstance(data, dict) else data
        return [t for t in (tasks or []) if isinstance(t, dict) and t.get("id")]


def _save(ctx: Any, tasks: List[dict]) -> None:
    p = _path(ctx)
    with _lock:
        tmp = p.with_name(p.name + ".tmp%d_%d" % (os.getpid(), threading.get_ident()))
        tmp.write_text(json.dumps({"version": 1, "tasks": tasks}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, p)


# ---------------- 调度 ----------------

def tick(ctx: Any, now: Optional[float] = None) -> List[str]:
    """检查并触发到期任务；返回本次触发的任务 id 列表。"""
    now = time.time() if now is None else now
    fired: List[dict] = []
    with _lock:
        tasks = _load(ctx)
        if not tasks:
            return []
        keep: List[dict] = []
        changed = False
        for t in tasks:
            nr = t.get("next_run")
            if nr is None or float(nr) > now:
                keep.append(t)
                continue
            fired.append(dict(t))
            changed = True
            t["last_run"] = now
            t["run_count"] = int(t.get("run_count") or 0) + 1
            try:
                nxt = next_after_fire(t, now)
            except Exception:
                nxt = None
            if nxt is None:
                continue          # once：触发后移除
            t["next_run"] = nxt
            keep.append(t)
        if changed:
            _save(ctx, keep)
    enqueue = getattr(ctx, "app_enqueue_feedback", None)
    for t in fired:
        label = t.get("label") or t.get("prompt", "")[:30]
        text = "【定时任务】%s\n%s" % (label, t.get("prompt", ""))
        if enqueue is not None:
            try:
                enqueue(text, label, sid=None)   # 调度线程不属于任何会话：投前台
            except Exception as e:
                print("[schedule] 投递失败 %s: %s" % (t.get("id"), e))
    return [t["id"] for t in fired]


def _loop(stop: threading.Event) -> None:
    while not stop.is_set():
        ctx = _state.get("ctx")
        if ctx is not None:
            try:
                tick(ctx)
            except Exception as e:
                print("[schedule] tick 异常: %s" % e)
        stop.wait(TICK_SECONDS)


def start(ctx: Any) -> None:
    """启动（或更新 ctx 给）调度守护线程。幂等；启动时立即 tick 一次以补发错过的运行。
    ctx.RUNS_SCHEDULES 为 False（hagent tool / mcp）：没有对话可投，不启动，免得把到点的任务取走。"""
    if not getattr(ctx, "RUNS_SCHEDULES", True):
        return
    with _lock:
        _state["ctx"] = ctx
        th = _state.get("thread")
        if th is not None and th.is_alive():
            return
        stop = threading.Event()
        th = threading.Thread(target=_loop, args=(stop,), name="app-scheduler", daemon=True)
        _state["thread"], _state["stop"] = th, stop
        th.start()


def stop() -> None:
    """停止调度线程（测试/退出用）。"""
    with _lock:
        ev = _state.get("stop")
        th = _state.get("thread")
        _state["thread"] = None
        _state["stop"] = None
    if ev is not None:
        ev.set()
    if th is not None and th.is_alive():
        th.join(timeout=2)


# ---------------- tools ----------------

def _schedule(ctx: Any, kw: dict) -> dict:
    prompt = str(kw.get("prompt") or "").strip()
    if not prompt:
        return {"success": False, "error": "prompt 不能为空"}
    if len(prompt) > MAX_PROMPT_CHARS:
        return {"success": False, "error": "prompt 超过 %d 字符" % MAX_PROMPT_CHARS}
    given = [k for k in ("every_minutes", "daily_at", "once_at")
             if kw.get(k) not in (None, "", 0)]
    if len(given) != 1:
        return {"success": False, "error": "every_minutes / daily_at / once_at 必须且只能给一个"}
    now = time.time()
    task: Dict[str, Any] = {"id": uuid.uuid4().hex[:8], "prompt": prompt,
                            "label": str(kw.get("label") or "").strip()[:60] or prompt[:30],
                            "created": now, "last_run": None, "run_count": 0}
    try:
        if given[0] == "every_minutes":
            n = int(kw["every_minutes"])
            if n < MIN_EVERY_MINUTES or n > MAX_EVERY_MINUTES:
                return {"success": False, "error": "every_minutes 必须在 %d~%d 之间"
                                                   % (MIN_EVERY_MINUTES, MAX_EVERY_MINUTES)}
            task.update(kind="every", every_minutes=n)
        elif given[0] == "daily_at":
            h, m = parse_hhmm(kw["daily_at"])
            task.update(kind="daily", daily_at="%02d:%02d" % (h, m))
        else:
            ts = parse_once(kw["once_at"])
            if ts <= now:
                return {"success": False, "error": "once_at 已经过去：%s" % _fmt(ts)}
            task.update(kind="once", once_at=_fmt(ts))
        task["next_run"] = first_run(task, now)
    except (ValueError, TypeError) as e:
        return {"success": False, "error": str(e)}
    with _lock:
        tasks = _load(ctx)
        if len(tasks) >= MAX_TASKS:
            return {"success": False, "error": "定时任务已达上限 %d 个，请先取消一些" % MAX_TASKS}
        tasks.append(task)
        _save(ctx, tasks)
    start(ctx)
    return {"success": True, "task_id": task["id"],
            "result": "已创建定时任务 %s「%s」：%s，下次运行 %s。\n"
                      "（仅在 App 打开期间运行；可用 cancel_scheduled_task(task_id=\"%s\") 取消）"
                      % (task["id"], task["label"], _spec(task), _fmt(task["next_run"]), task["id"])}


def _list(ctx: Any) -> dict:
    tasks = _load(ctx)
    if not tasks:
        return {"success": True, "result": "没有定时任务。", "tasks": []}
    lines = []
    for t in sorted(tasks, key=lambda x: x.get("next_run") or 0):
        lines.append("%s  %-16s 下次 %s  已运行 %d 次  「%s」 %s" % (
            t["id"], _spec(t), _fmt(t.get("next_run")), int(t.get("run_count") or 0),
            t.get("label", ""), (t.get("prompt") or "")[:80].replace("\n", " ")))
    return {"success": True, "result": "\n".join(lines), "tasks": tasks}


def _cancel(ctx: Any, kw: dict) -> dict:
    tid = str(kw.get("task_id") or "").strip()
    if not tid:
        return {"success": False, "error": "task_id 不能为空"}
    with _lock:
        tasks = _load(ctx)
        hit = [t for t in tasks if t.get("id") == tid]
        if not hit:
            return {"success": False, "error": "没有 id 为 %s 的定时任务" % tid}
        _save(ctx, [t for t in tasks if t.get("id") != tid])
    return {"success": True, "result": "已取消定时任务 %s「%s」（%s）" % (tid, hit[0].get("label", ""), _spec(hit[0]))}


def handle(ctx: Any, name: str, kw: dict):
    # 懒启动：控制器未显式 start(ctx) 时，首次分派即启动调度线程
    if _state.get("thread") is None and getattr(ctx, "app_enqueue_feedback", None) is not None \
            and getattr(ctx, "app_cache_dir", None) is not None:
        try:
            start(ctx)
        except Exception as e:
            print("[schedule] 启动失败: %s" % e)
    if name not in _NAMES:
        return None
    if name == "schedule_task":
        return _schedule(ctx, kw or {})
    if name == "list_scheduled_tasks":
        return _list(ctx)
    return _cancel(ctx, kw or {})
