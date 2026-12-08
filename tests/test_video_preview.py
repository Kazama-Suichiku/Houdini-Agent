# -*- coding: utf-8 -*-
"""对话里的视频预览：从工具结果找新生成的视频 / 帧序列、转成界面能播的 WebM、卡片更新、show_video 工具。"""

import json
import os
import subprocess
import threading
import time

import pytest

from houdini_agent.core import video_preview as vp


def _touch(p, size=2048, mtime=None):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\0" * size)
    if mtime is not None:
        os.utime(p, (mtime, mtime))
    return p


def _frames(folder, n, name="shot.%04d.png", start=1, mtime=None):
    for i in range(start, start + n):
        _touch(folder / (name % i), 64, mtime)


def test_finds_new_video_and_sequence_in_result_text(tmp_path):
    clip = _touch(tmp_path / "out dir" / "turntable.mp4")
    _frames(tmp_path / "frames", 12)
    text = "导出完成：%s，帧在 %s 里" % (clip, tmp_path / "frames" / "shot.$F4.png")
    items = vp.find_outputs({}, {"success": True, "result": text}, time.time() - 60)
    assert [(i["kind"], os.path.basename(i["path"])) for i in items] == [
        ("video", "turntable.mp4"), ("sequence", "shot.####.png")]
    seq = items[1]["seq"]
    assert seq["first"] == 1 and seq["count"] == 12 and seq["pattern"] == "shot.%04d.png"


def test_old_files_short_sequences_and_cache_are_ignored(tmp_path):
    old = time.time() - 3600
    clip = _touch(tmp_path / "old.mp4", mtime=old)
    _frames(tmp_path / "few", 3)
    cache = _touch(tmp_path / "cache" / "x.webm")
    text = "%s %s %s" % (clip, tmp_path / "few" / "shot.0001.png", cache)
    assert vp.find_outputs({}, {"result": text}, time.time() - 60, exclude_dirs=[str(tmp_path / "cache")]) == []


def test_output_folder_only(tmp_path):
    _frames(tmp_path / "MovieRenders", 20, name="Seq_Intro.%04d.jpg")
    res = {"result": "MRQ 渲染完成，输出在 %s 下面" % (tmp_path / "MovieRenders")}
    items = vp.find_outputs({}, res, time.time() - 60)
    assert len(items) == 1 and items[0]["kind"] == "sequence" and items[0]["seq"]["count"] == 20


def test_two_paths_on_one_line_split_at_the_drive(tmp_path):
    a = tmp_path / "notes.txt"
    b = _touch(tmp_path / "b.mov")
    paths = vp.candidate_paths({}, {"result": "wrote %s, then %s" % (a, b)})
    assert str(b) in paths


def test_sequence_stops_at_the_first_gap(tmp_path):
    _frames(tmp_path, 10)
    _frames(tmp_path, 5, start=20)
    seq = vp._seq_of(tmp_path / "shot.0003.png")
    assert seq["first"] == 1 and seq["count"] == 10 and seq["total"] == 15


def test_item_for_path_errors(tmp_path):
    _touch(tmp_path / "one.png")
    with pytest.raises(ValueError, match="单张图片"):
        vp.item_for_path(str(tmp_path / "one.png"))
    with pytest.raises(ValueError, match="不存在"):
        vp.item_for_path(str(tmp_path / "nope.mp4"))
    _frames(tmp_path / "f", 4)
    it = vp.item_for_path(str(tmp_path / "f"), 30)
    assert it["kind"] == "sequence" and it["fps"] == 30


def test_without_ffmpeg_only_webm_plays(tmp_path, monkeypatch):
    monkeypatch.setattr(vp, "find_ffmpeg", lambda: None)
    mp4 = vp.item_for_path(str(_touch(tmp_path / "a.mp4")))
    res = vp.prepare(mp4, tmp_path / "cache")
    assert not res["ok"] and res["need_ffmpeg"] and "FFmpeg" in res["error"]
    webm = vp.item_for_path(str(_touch(tmp_path / "a.webm")))
    assert vp.prepare(webm, tmp_path / "cache")["play"].endswith("a.webm")


def _ffmpeg_or_skip():
    ff = vp.find_ffmpeg()
    if not ff:
        pytest.skip("没有 FFmpeg")
    return ff["ffmpeg"]


def test_transcodes_h264_and_sequence_to_webm(tmp_path):
    ff = _ffmpeg_or_skip()
    clip = tmp_path / "clip.mp4"
    r = subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=1",
                        "-pix_fmt", "yuv420p", "-c:v", "libx264", str(clip)], capture_output=True)
    if r.returncode != 0:
        pytest.skip("这个 FFmpeg 不能编 H.264")
    meta = vp.prepare(vp.item_for_path(str(clip)), tmp_path / "cache")
    assert meta["ok"] and meta["play"].endswith(".webm") and (meta["width"], meta["height"]) == (320, 240)
    assert meta["fps"] == 25 and not meta.get("direct")
    again = vp.prepare(vp.item_for_path(str(clip)), tmp_path / "cache")      # 第二次走缓存
    assert again["play"] == meta["play"]
    (tmp_path / "seq").mkdir()
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=24:duration=0.5",
                    str(tmp_path / "seq" / "f.%04d.png")], check=True, capture_output=True)
    seq = vp.prepare(vp.item_for_path(str(tmp_path / "seq" / "f.0001.png"), 12), tmp_path / "cache")
    assert seq["ok"] and seq["frames"] == 12 and seq["fps"] == 12 and seq["duration"] == 1.0
    direct = vp.prepare(vp.item_for_path(seq["play"]), tmp_path / "cache2")   # 本来就是 VP9：直接放
    assert direct["ok"] and direct["direct"] and direct["play"] == seq["play"]


class _Sig:
    def __init__(self, fn=None):
        self.fn, self.calls = fn, []

    def emit(self, *a):
        self.calls.append(a)
        if self.fn:
            self.fn(*a)


def _ctl(tmp_path, preview=True):
    from houdini_agent.ui.mixins.video_mixin import ControllerVideoMixin as M

    class BM:
        def __init__(self):
            self._b, self.synced = [], 0

        def sync(self, blocks):
            self.synced += 1

    o = type("Ctl", (M,), {})()
    o.VIDEO_PREVIEW = preview
    o._blocks, o._bm = [], BM()
    o._bm._b = o._blocks
    o._view_model = type("VM", (), {"_items": []})()
    o.app_cache_dir = lambda: tmp_path / "cache"
    o._flush = lambda: None
    o._sigVideo = _Sig(o._ui_video)
    o._video_turn_start()
    return o


def test_scan_adds_card_then_updates_it(tmp_path, monkeypatch):
    done = threading.Event()

    def fake_prepare(item, cache, stop=None):
        done.set()
        return {"ok": True, "play": str(tmp_path / "p.webm"), "width": 64, "height": 32, "fps": 24.0, "duration": 2.0}
    monkeypatch.setattr(vp, "prepare", fake_prepare)
    o = _ctl(tmp_path)
    clip = _touch(tmp_path / "render.mov")
    res = {"success": True, "result": "saved %s" % clip}
    o._video_scan("execute_python", {}, res)
    o._video_scan("execute_python", {}, res)              # 同一轮同一个文件只放一张卡
    assert done.wait(5)
    for _ in range(50):
        if o._blocks and o._blocks[0]["state"] == "ready":
            break
        time.sleep(0.02)
    assert len(o._blocks) == 1
    b = o._blocks[0]
    assert b["kind"] == "video" and b["state"] == "ready" and b["width"] == 64 and b["name"] == "render.mov"
    assert o._bm.synced >= 1
    o._video_scan("read_file", {}, {"result": str(clip)})  # 读文件不算「生成了视频」
    assert len(o._blocks) == 1


def test_show_video_tool_reports_to_the_model(tmp_path, monkeypatch):
    monkeypatch.setattr(vp, "prepare", lambda item, cache, stop=None: {"ok": False, "error": vp.NO_FFMPEG})
    o = _ctl(tmp_path)
    from houdini_agent.core.app_tools import media_tools
    res = media_tools.handle(o, "show_video", {"path": str(_touch(tmp_path / "a.mp4"))})
    assert not res["success"] and "FFmpeg" in res["error"] and o._blocks[0]["state"] == "error"
    assert media_tools.handle(o, "show_video", {"path": str(tmp_path / "missing.mp4")})["error"].startswith("文件不存在")
    assert media_tools.handle(object(), "show_video", {"path": "x.mp4"})["success"] is False
    from houdini_agent.core import app_tools
    assert "show_video" in {t["function"]["name"] for t in app_tools.all_schemas()}
    assert "show_video" in app_tools.readonly_names()


def test_terminal_lists_files_without_transcoding(tmp_path, monkeypatch):
    monkeypatch.setattr(vp, "prepare", lambda *a, **k: pytest.fail("终端里不该转码"))
    o = _ctl(tmp_path, preview=False)
    o._video_scan("run_rop", {}, {"result": str(_touch(tmp_path / "a.mp4"))})
    assert o._blocks[0]["state"] == "listed"
    res = o.app_show_video(str(tmp_path / "a.mp4"))
    assert res["success"] and "终端" in res["result"]


def test_retry_rereads_the_sequence(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(vp, "prepare", lambda item, cache, stop=None: seen.append(item) or {"ok": True, "play": "x"})
    o = _ctl(tmp_path)
    _frames(tmp_path / "f", 10)
    o._blocks.append({"kind": "video", "vid": "v1", "state": "error"})
    from houdini_agent.ui.mixins import video_mixin
    video_mixin.CARDS["v1"] = {"block": o._blocks[0], "bm": o._bm}
    o.retryVideoPreview(json.dumps({"vid": "v1", "src": str(tmp_path / "f" / "shot.####.png"), "fps": 30}))
    for _ in range(100):
        if o._blocks[0]["state"] == "ready":
            break
        time.sleep(0.02)
    assert o._blocks[0]["state"] == "ready" and seen[0]["seq"]["count"] == 10 and seen[0]["fps"] == 30
