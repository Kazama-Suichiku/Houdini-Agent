# -*- coding: utf-8 -*-
"""输入框附件：图片附件（缩放 / 缩略图 / 粘贴）与 @ 场景节点补全列表。"""

import base64
import os
import re
import threading
import time
from PySide6.QtCore import Slot


class ControllerAttachmentsMixin:
    # 信号与属性声明在 Controller 上（Qt 要求在 QObject 类里）

    # ---- images (multimodal) ----
    # 附图在进入输入框时就缩到长边 1568（Claude 也会把更大的图缩到这个尺寸，模型看到的没有区别），
    # 编码与传输量都小得多；输入框只拿 ~160px 的缩略图，不再把整张图在页面和 Python 之间来回传。
    IMAGE_MAX_EDGE = 1568

    THUMB_EDGE = 160

    def _add_image(self, data: bytes, media_type: str = ""):
        """解码 → 必要时缩小 → 重新编码，加入待发图片并生成缩略图。返回错误文本或空串。"""
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
        from PySide6.QtGui import QImage
        img = QImage.fromData(data)
        if img.isNull():
            return "无法识别的图片"
        if max(img.width(), img.height()) > self.IMAGE_MAX_EDGE:
            img = img.scaled(self.IMAGE_MAX_EDGE, self.IMAGE_MAX_EDGE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            data = b""

        def enc(im, fmt, q=-1):
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.WriteOnly)
            im.save(buf, fmt, q)
            return bytes(ba)

        if data and media_type in ("image/png", "image/jpeg", "image/gif", "image/webp"):
            mt = media_type            # 原图够小且是模型支持的格式：原样保留，不重新编码
        elif media_type == "image/jpeg" or not img.hasAlphaChannel() and media_type not in ("image/png", ""):
            data, mt = enc(img, "JPG", 90), "image/jpeg"
        else:
            data, mt = enc(img, "PNG"), "image/png"
        thumb = img.scaled(self.THUMB_EDGE, self.THUMB_EDGE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        tfmt, tmt = ("PNG", "image/png") if thumb.hasAlphaChannel() else ("JPG", "image/jpeg")
        self._pending_images.append((base64.b64encode(data).decode("ascii"), mt))
        self._pending_thumbs.append("data:%s;base64,%s" % (tmt, base64.b64encode(enc(thumb, tfmt, 85)).decode("ascii")))
        self.imagesChanged.emit()
        return ""

    def _clear_pending_images(self):
        self._pending_images = []
        self._pending_thumbs = []

    def _take_attachments(self):
        """取走输入框里的图片（发送时）：((b64, mt) 列表, 缩略图列表)。"""
        att = (list(self._pending_images), list(self._pending_thumbs))
        if att[0]:
            self._clear_pending_images()
            self.imagesChanged.emit()
        return att

    def _restore_attachments(self, msg):
        """收回一条消息时，把它带的图片放回输入框。"""
        imgs = msg.get("images") or []
        if imgs:
            self._pending_images += list(imgs)
            self._pending_thumbs += list(msg.get("thumbs") or [])
            self.imagesChanged.emit()

    @Slot(str)
    def attachImage(self, url):
        """附加一张图片：data:image/...;base64,...（页面读出的文件）或 file:// / 本地路径。"""
        if not self._current_model_supports_vision():
            self.toast.emit("当前模型不支持图片输入，已忽略图片")
            return
        try:
            m = re.match(r"data:(image/[\w.+-]+);base64,(.+)", url or "", re.S)
            if m:
                err = self._add_image(base64.b64decode(m.group(2)), m.group(1))
            else:
                path = url
                if path.startswith("file:///"):
                    path = path[8:] if os.name == "nt" else path[7:]
                elif path.startswith("file://"):
                    path = path[7:]
                ext = os.path.splitext(path)[1].lower().lstrip(".")
                mt = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                      "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp"}.get(ext)
                if mt is None:
                    self.toast.emit("不支持的图片格式：.%s" % ext)
                    return
                with open(path, "rb") as f:
                    err = self._add_image(f.read(), mt)
            if err:
                self.toast.emit("添加图片失败：%s" % err)
        except Exception as e:
            print("[controller] attachImage failed:", e)
            self.toast.emit("添加图片失败：%s" % e)

    @Slot()
    def clearImages(self):
        self._clear_pending_images()
        self.imagesChanged.emit()

    @Slot(result="QVariantList")
    def pendingImageUris(self):
        """输入框里显示的缩略图（不是原图）。"""
        return list(self._pending_thumbs)

    @Slot(int)
    def removeImage(self, idx):
        if 0 <= idx < len(self._pending_images):
            del self._pending_images[idx]
            del self._pending_thumbs[idx]
            self.imagesChanged.emit()

    @Slot()
    def pasteImage(self):
        if not self._current_model_supports_vision():
            self.toast.emit("当前模型不支持图片输入，已忽略图片")
            return
        try:
            from PySide6.QtCore import QBuffer, QByteArray, QIODevice
            from PySide6.QtGui import QGuiApplication
            img = QGuiApplication.clipboard().image()
            if img.isNull():
                self.toast.emit("剪贴板中没有图片")
                return
            if max(img.width(), img.height()) > self.IMAGE_MAX_EDGE:
                from PySide6.QtCore import Qt
                img = img.scaled(self.IMAGE_MAX_EDGE, self.IMAGE_MAX_EDGE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.WriteOnly)
            img.save(buf, "PNG")
            err = self._add_image(bytes(ba), "image/png")
            if err:
                self.toast.emit("粘贴图片失败：%s" % err)
        except Exception as e:
            print("[controller] pasteImage failed:", e)
            self.toast.emit("粘贴图片失败：%s" % e)

    # ---- input completers ----
    # 场景节点路径：按层级逐层取，最多 2000 个（allSubChildren 在大场景里要先建完整列表）
    _NODE_PATHS_CODE = """
_result = []
_todo = [hou.node(_r) for _r in ('/obj', '/out', '/mat', '/stage', '/ch')]
_todo = [_n for _n in _todo if _n is not None]
while _todo and len(_result) < 2000:
    _n = _todo.pop(0)
    for _c in _n.children():
        _result.append(_c.path())
        _todo.append(_c)
"""

    @Slot(result="QVariantList")
    def nodePaths(self):
        """@ 补全数据源：对话里出现过的节点在前，再是场景里的节点。立即返回缓存，不在界面线程上等 Houdini；
        缓存超过 5 秒且 Houdini 在线时后台刷新，刷新完发 nodePathsChanged。"""
        seen = list(dict.fromkeys(self._node_name_map.values()))
        known = set(seen)
        scene = [p for p in getattr(self, "_nodepaths_cache", []) if p not in known]
        stale = time.monotonic() - getattr(self, "_nodepaths_t", 0) >= 5.0
        if self._houdini_instances and stale and not getattr(self, "_nodepaths_busy", False):
            self._nodepaths_busy = True
            threading.Thread(target=self._refresh_node_paths, daemon=True).start()
        return seen + scene

    def _refresh_node_paths(self):
        try:
            res = self.app_houdini_python(
                self._NODE_PATHS_CODE,
                timeout=5)
            out = res.get("value") if isinstance(res, dict) and res.get("success") else None
            if isinstance(out, list):
                self._nodepaths_cache = [str(p) for p in out]
                self.nodePathsChanged.emit()
        except Exception as e:
            print("[controller] node paths failed:", e)
        finally:
            self._nodepaths_t = time.monotonic()
            self._nodepaths_busy = False
