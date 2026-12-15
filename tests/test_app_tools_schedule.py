# -*- coding: utf-8 -*-
"""schedule_tools：下次运行时间计算、错过运行折叠、到期触发投递、持久化。"""
import json
from datetime import datetime, timedelta

import pytest

from houdini_agent.core.app_tools import schedule_tools as sch


class Ctx:
    def __init__(self, d):
        self.d = d
        self.sent = []

    def app_cache_dir(self):
        return self.d

    def app_enqueue_feedback(self, text, label="", sid=None):
        self.sent.append((text, label))


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    # 测试里不启动后台线程
    monkeypatch.setattr(sch, "start", lambda c: None)
    return Ctx(tmp_path)


def _ts(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M").timestamp()


def test_next_daily_math():
    now = _ts("2026-12-02 10:00")
    assert sch.next_daily(9, 30, now) == _ts("2026-12-03 09:30")
    assert sch.next_daily(10, 30, now) == _ts("2026-12-02 10:30")
    assert sch.next_daily(10, 0, now) == _ts("2026-12-03 10:00")   # 严格晚于 now


def test_every_and_once_math():
    now = _ts("2026-12-02 10:00")
    t = {"kind": "every", "every_minutes": 15}
    assert sch.first_run(t, now) == now + 900
    assert sch.next_after_fire(t, now) == now + 900
    o = {"kind": "once", "once_at": "2026-12-05 08:00"}
    assert sch.first_run(o, now) == _ts("2026-12-05 08:00")
    assert sch.next_after_fire(o, now) is None


def test_validation(ctx):
    assert not sch.handle(ctx, "schedule_task", {"prompt": "x", "every_minutes": 2})["success"]
    assert not sch.handle(ctx, "schedule_task", {"prompt": "x"})["success"]
    assert not sch.handle(ctx, "schedule_task", {"prompt": "x", "every_minutes": 10,
                                                 "daily_at": "09:00"})["success"]
    assert not sch.handle(ctx, "schedule_task", {"prompt": "x", "daily_at": "25:00"})["success"]
    assert not sch.handle(ctx, "schedule_task", {"prompt": "x", "once_at": "2000-01-01 00:00"})["success"]
    assert not sch.handle(ctx, "schedule_task", {"prompt": "", "every_minutes": 10})["success"]


def test_schedule_list_cancel_persist(ctx, tmp_path):
    r = sch.handle(ctx, "schedule_task", {"prompt": "检查渲染进度", "daily_at": "09:00", "label": "晨检"})
    assert r["success"], r
    tid = r["task_id"]
    data = json.loads((tmp_path / "schedules.json").read_text(encoding="utf-8"))
    assert data["tasks"][0]["id"] == tid and data["tasks"][0]["kind"] == "daily"
    lst = sch.handle(ctx, "list_scheduled_tasks", {})
    assert tid in lst["result"] and "每天 09:00" in lst["result"]
    c = sch.handle(ctx, "cancel_scheduled_task", {"task_id": tid})
    assert c["success"]
    assert "没有定时任务" in sch.handle(ctx, "list_scheduled_tasks", {})["result"]
    assert not sch.handle(ctx, "cancel_scheduled_task", {"task_id": tid})["success"]


def test_due_fires_enqueue_and_reschedules(ctx):
    r = sch.handle(ctx, "schedule_task", {"prompt": "保存场景", "every_minutes": 10, "label": "autosave"})
    tasks = sch._load(ctx)
    due = tasks[0]["next_run"]
    assert sch.tick(ctx, now=due - 1) == []
    assert ctx.sent == []
    fired = sch.tick(ctx, now=due + 5)
    assert fired == [r["task_id"]]
    assert ctx.sent == [("【定时任务】autosave\n保存场景", "autosave")]
    t = sch._load(ctx)[0]
    assert t["next_run"] == due + 5 + 600 and t["run_count"] == 1


def test_missed_runs_collapse_to_one(ctx):
    sch.handle(ctx, "schedule_task", {"prompt": "p", "every_minutes": 5, "label": "L"})
    t0 = sch._load(ctx)[0]["next_run"]
    later = t0 + 10 * 3600          # App 关了 10 小时 → 错过 ~120 次
    sch.tick(ctx, now=later)
    assert len(ctx.sent) == 1
    assert sch._load(ctx)[0]["next_run"] == later + 300
    sch.tick(ctx, now=later + 1)
    assert len(ctx.sent) == 1


def test_daily_missed_collapse_and_once_removed(ctx):
    sch.handle(ctx, "schedule_task", {"prompt": "d", "daily_at": "09:00", "label": "D"})
    once_at = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
    sch.handle(ctx, "schedule_task", {"prompt": "o", "once_at": once_at, "label": "O"})
    far = datetime.now() + timedelta(days=5)
    now = far.timestamp()
    sch.tick(ctx, now=now)
    assert sorted(l for _, l in ctx.sent) == ["D", "O"]
    left = sch._load(ctx)
    assert [t["label"] for t in left] == ["D"]                    # once 触发后移除
    assert left[0]["next_run"] == sch.next_daily(9, 0, now)


def test_start_thread_fires_missed_on_startup(tmp_path):
    c = Ctx(tmp_path)
    past = datetime.now() - timedelta(hours=3)
    sch._save(c, [{"id": "abc", "kind": "every", "every_minutes": 5, "prompt": "p",
                   "label": "boot", "next_run": past.timestamp(), "run_count": 0}])
    sch.stop()
    try:
        sch.start(c)
        import time
        for _ in range(50):
            if c.sent:
                break
            time.sleep(0.05)
    finally:
        sch.stop()
        sch._state["ctx"] = None
    assert c.sent == [("【定时任务】boot\np", "boot")]


def test_flags_and_not_mine(ctx):
    assert sch.READONLY == {"list_scheduled_tasks"} and sch.CONFIRM == {"schedule_task"}
    assert sch.handle(ctx, "something_else", {}) is None
