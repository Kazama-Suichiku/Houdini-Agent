# -*- coding: utf-8 -*-
"""对话里的视频预览卡：工具刚导出的视频 / 渲染帧序列自动显示，show_video 工具手动显示。

流程：worker 线程里从工具参数和结果找到新文件 → 发 add（卡片先显示「正在生成预览」）→
后台线程转码（core.video_preview.prepare）→ 发 update。卡片按 vid 找：本轮的块 + 当前显示的行。
"""

import json
import os
import subprocess
import sys
import threading
import time
import uuid

from PySide6.QtCore import Slot

from houdini_agent.core import video_preview as vp

# 卡片登记：vid -> {"block": dict, "bm": BlockModel}（会话切走后行会重建，更新时再按 vid 在当前行里找一遍）
CARDS = {}

# 这些工具的结果里出现的路径不是「刚生成的东西」
_SKIP_TOOLS = {"show_video", "read_image", "read_file", "grep_files", "glob_files", "web_search", "fetch_webpage",
               "search_memory", "save_memory", "list_skills", "run_skill", "write_file", "edit_file"}


class ControllerVideoMixin:
    # 命令行版设为 False：终端放不了视频，只列出文件，不转码
    VIDEO_PREVIEW = True

    def _video_cache_dir(self):
        return self.app_cache_dir() / "video_preview"

    def _video_turn_start(self):
        self._video_turn = {"since": time.time(), "seen": set()}

    # ---- worker 线程 ----

    def _video_scan(self, name, args, result):
        """工具结果里提到的、本轮新写出的视频 / 帧序列 → 显示预览卡。"""
        if name in _SKIP_TOOLS or not isinstance(result, dict):
            return
        turn = getattr(self, "_video_turn", None)
        if not turn:
            return
        try:
            items = vp.find_outputs(args, result, turn["since"] - 2, exclude_dirs=[str(self._video_cache_dir())])
        except Exception as e:
            print("[video] scan failed:", e)
            return
        for it in items:
            if it["key"] in turn["seen"]:
                continue
            turn["seen"].add(it["key"])
            vid = self._video_add(it)
            if not self.VIDEO_PREVIEW:
                continue
            threading.Thread(target=self._video_prepare, args=(vid, it), daemon=True,
                             name="video-preview").start()

    def app_show_video(self, path, fps=0):
        """show_video 工具：显示卡片并等预览生成好，把结果告诉模型。"""
        try:
            it = vp.item_for_path(str(path or ""), float(fps or 0))
        except ValueError as e:
            return {"success": False, "error": str(e)}
        turn = getattr(self, "_video_turn", None)
        if turn is not None:
            turn["seen"].add(it["key"])
        vid = self._video_add(it)
        if not self.VIDEO_PREVIEW:
            return {"success": True, "result": "终端里不能播放视频，已列出文件：%s" % it["path"]}
        meta = self._video_prepare(vid, it)
        if not meta.get("ok"):
            return {"success": False, "error": "已在对话里放了卡片，但预览没生成出来：" + meta.get("error", "")}
        return {"success": True, "result": "已在对话里显示 %s，用户可以直接播放、逐帧查看。" % vp.describe(it, meta)}

    def _video_add(self, it):
        vid = uuid.uuid4().hex[:12]
        block = {"kind": "video", "vid": vid, "src": it["path"], "name": os.path.basename(it["path"]),
                 "seq": it["kind"] == "sequence", "state": "preparing" if self.VIDEO_PREVIEW else "listed"}
        if it["kind"] == "sequence":
            block.update(first=it["seq"]["first_file"], frames=it["seq"]["count"])
        if it.get("fps"):
            block["reqFps"] = it["fps"]
        self._sigVideo.emit(json.dumps({"op": "add", "block": block}, ensure_ascii=False))
        return vid

    def _video_prepare(self, vid, it):
        try:
            meta = vp.prepare(it, self._video_cache_dir())
        except Exception as e:
            meta = {"ok": False, "error": "生成预览出错：%s" % e}
        if meta.get("ok"):
            fields = {k: meta[k] for k in ("play", "width", "height", "fps", "duration", "audio", "frames") if k in meta}
            fields.update(state="ready", error="")
        else:
            fields = {"state": "error", "error": meta.get("error", "")}
        self._sigVideo.emit(json.dumps({"op": "update", "vid": vid, "fields": fields}, ensure_ascii=False))
        return meta

    # ---- 主线程 ----

    def _ui_video(self, js):
        try:
            d = json.loads(js)
        except Exception:
            return
        if d.get("op") == "add":
            block = d["block"]
            self._blocks.append(block)
            CARDS[block["vid"]] = {"block": block, "bm": getattr(self, "_bm", None)}
            self._flush()
        elif d.get("op") == "update":
            self._video_update(d.get("vid", ""), d.get("fields") or {})

    def _video_update(self, vid, fields):
        entry = CARDS.get(vid)
        touched = []
        if entry is not None:
            entry["block"].update(fields)
            if entry.get("bm") is not None:
                touched.append(entry["bm"])
        try:
            for row in self._view_model._items:
                bm = (row.get("payload") or {}).get("bm")
                for b in (getattr(bm, "_b", None) or []):
                    if b.get("kind") == "video" and b.get("vid") == vid:
                        if b is not (entry or {}).get("block"):
                            b.update(fields)
                        if bm not in touched:
                            touched.append(bm)
        except Exception:
            pass
        for bm in touched:
            try:
                bm.sync(list(bm._b))
            except Exception:
                pass

    @Slot(str)
    def retryVideoPreview(self, js):
        """卡片上的「重试」：重新找文件（序列可能多渲染了几帧）、重新转码。"""
        try:
            d = json.loads(js)
            vid = str(d["vid"])
            it = vp.item_for_path(str(d.get("src") or ""), float(d.get("fps") or 0))
        except ValueError as e:
            self._video_update(str(json.loads(js).get("vid", "")), {"state": "error", "error": str(e)})
            return
        except Exception:
            return
        self._video_update(vid, {"state": "preparing", "error": ""})
        threading.Thread(target=self._video_prepare, args=(vid, it), daemon=True, name="video-preview").start()

    @Slot(str)
    def openMediaExternal(self, path):
        if not os.path.isfile(path):
            self.toast.emit(self.tr("文件不存在：") + path)
            return
        try:
            self._open_path(path)
        except Exception as e:
            self.toast.emit(self.tr("打开失败：") + str(e))

    @Slot(str)
    def revealMedia(self, path):
        target = path if os.path.exists(path) else os.path.dirname(path)
        if not os.path.exists(target):
            self.toast.emit(self.tr("文件不存在：") + path)
            return
        try:
            if sys.platform == "win32":
                if os.path.isfile(target):
                    subprocess.Popen(["explorer", "/select,", os.path.normpath(target)])
                else:
                    os.startfile(target)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", target])
            else:
                self._open_path(os.path.dirname(target) if os.path.isfile(target) else target)
        except Exception as e:
            self.toast.emit(self.tr("打开文件夹失败：") + str(e))
