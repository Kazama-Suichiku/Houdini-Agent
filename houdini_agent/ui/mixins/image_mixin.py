# -*- coding: utf-8 -*-
"""图片查看器的后端动作：复制图片、另存为、用默认程序打开、在文件夹中显示、图片信息。

图片来源是页面里 <img> 的 src：file:///路径（对话里的截图、生成图）或 data:image/...;base64（用户附件）。
"""
import base64
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote

from PySide6.QtCore import Slot

_MIME_EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp",
             "image/bmp": ".bmp", "image/svg+xml": ".svg", "image/tiff": ".tif"}
# 另存为时允许转换的格式（Qt 能写的）
_SAVE_FILTERS = "PNG (*.png);;JPEG (*.jpg *.jpeg);;WebP (*.webp);;BMP (*.bmp);;All files (*)"


def image_source(src):
    """解析 <img> 的 src。返回 (path, data, mime)：本地文件给 path，data URL 给 data（bytes）。"""
    s = str(src or "").strip()
    m = re.match(r"data:(image/[\w.+-]+)((?:;[\w.=-]+)*),(.*)", s, re.S)
    if m:
        payload = m.group(3)
        data = base64.b64decode(payload) if ";base64" in m.group(2) else unquote(payload).encode("utf-8")
        return None, data, m.group(1)
    if s.lower().startswith("file:"):
        s = unquote(re.sub(r"^file:/*", "", s, flags=re.I))
        if os.name != "nt":
            s = "/" + s
    if not s:
        return None, None, ""
    return Path(s), None, ""


class ControllerImageMixin:

    def _image_or_toast(self, src):
        path, data, mime = image_source(src)
        if path is not None and not path.is_file():
            self.toast.emit(self.tr("图片文件不存在：") + str(path))
            return None, None, ""
        if path is None and data is None:
            self.toast.emit(self.tr("无法识别的图片"))
            return None, None, ""
        return path, data, mime

    @Slot(str, result="QVariantMap")
    def imageInfo(self, src):
        """查看器标题栏：文件名、本地路径（附件没有）、字节数。"""
        path, data, mime = image_source(src)
        if data is not None:
            return {"name": self.tr("附件图片") + _MIME_EXT.get(mime, ""), "path": "", "bytes": len(data), "exists": True}
        if path is None:
            return {"name": "", "path": "", "bytes": 0, "exists": False}
        ok = path.is_file()
        return {"name": path.name, "path": str(path), "bytes": path.stat().st_size if ok else 0, "exists": ok}

    @Slot(str, result=bool)
    def copyImage(self, src):
        """把图片本身放进剪贴板（可直接粘贴到 Photoshop、聊天软件、Houdini 等）。"""
        path, data, _mime = self._image_or_toast(src)
        if path is None and data is None:
            return False
        from PySide6.QtGui import QGuiApplication, QImage
        img = QImage()
        loaded = img.loadFromData(data) if data is not None else img.load(str(path))
        if not loaded or img.isNull():
            self.toast.emit(self.tr("复制失败：无法读取这张图片"))
            return False
        QGuiApplication.clipboard().setImage(img)
        self.toast.emit(self.tr("已复制图片"))
        return True

    @Slot(str, result=str)
    def saveImageAs(self, src):
        """另存为：选了别的扩展名就转换格式；返回保存的路径（取消返回空串）。"""
        path, data, mime = self._image_or_toast(src)
        if path is None and data is None:
            return ""
        from PySide6.QtWidgets import QFileDialog
        src_ext = path.suffix.lower() if path is not None else _MIME_EXT.get(mime, ".png")
        name = path.name if path is not None else "image_%s%s" % (time.strftime("%Y%m%d_%H%M%S"), src_ext)
        from PySide6.QtCore import QSettings
        start_dir = str(QSettings("HoudiniAI", "Assistant").value("image_save_dir", "") or "") or str(Path.home() / "Pictures")
        target, _ = QFileDialog.getSaveFileName(None, self.tr("图片另存为"), os.path.join(start_dir, name), _SAVE_FILTERS)
        if not target:
            return ""
        dst = Path(target)
        if not dst.suffix:
            dst = dst.with_suffix(src_ext)
        try:
            same_format = dst.suffix.lower() == src_ext or {dst.suffix.lower(), src_ext} <= {".jpg", ".jpeg"}
            if same_format:
                if path is not None:
                    if path.resolve() != dst.resolve():
                        shutil.copyfile(path, dst)
                else:
                    dst.write_bytes(data)
            else:
                from PySide6.QtGui import QImage
                img = QImage()
                loaded = img.loadFromData(data) if data is not None else img.load(str(path))
                if not loaded or not img.save(str(dst)):
                    raise OSError(self.tr("无法转换为 %s 格式") % dst.suffix)
        except Exception as e:
            self.toast.emit(self.tr("保存失败：") + str(e))
            return ""
        self._set_pref("image_save_dir", str(dst.parent))
        self.toast.emit(self.tr("已保存到 ") + str(dst))
        return str(dst)

    def _image_file_for_shell(self, path, data, mime):
        """附件图片没有本地文件：写进临时目录再交给系统程序。"""
        if path is not None:
            return path
        d = Path(tempfile.gettempdir()) / "HoudiniAgent" / "images"
        d.mkdir(parents=True, exist_ok=True)
        p = d / ("image_%s%s" % (time.strftime("%Y%m%d_%H%M%S"), _MIME_EXT.get(mime, ".png")))
        p.write_bytes(data)
        return p

    @Slot(str)
    def openImageExternal(self, src):
        """用系统默认的看图 / 编辑程序打开。"""
        path, data, mime = self._image_or_toast(src)
        if path is None and data is None:
            return
        try:
            self._open_path(str(self._image_file_for_shell(path, data, mime)))
        except Exception as e:
            self.toast.emit(self.tr("打开失败：") + str(e))

    @Slot(str)
    def revealImage(self, src):
        """在资源管理器 / 访达里显示并选中这个文件。"""
        path, data, mime = self._image_or_toast(src)
        if path is None and data is None:
            return
        try:
            p = self._image_file_for_shell(path, data, mime)
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", str(p)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(p)])
            else:
                self._open_path(str(p.parent))
        except Exception as e:
            self.toast.emit(self.tr("打开文件夹失败：") + str(e))
