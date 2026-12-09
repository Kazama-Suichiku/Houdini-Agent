# -*- coding: utf-8 -*-
"""本机加密保存的小块机密（插件的 API key、MCP 服务器的 OAuth token）。

Windows 上用 DPAPI（CryptProtectData，绑定当前 Windows 用户），别的用户和别的机器解不开；
其它系统退化为只有当前用户可读的文件（0600）。整个存储是一个 JSON：{命名空间: {键: 值}}。
"""

from __future__ import annotations

import base64
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from houdini_agent.utils.app_dirs import data_path

_lock = threading.Lock()
_ENTROPY = b"HoudiniAgent.secrets.v1"


def store_file() -> Path:
    return data_path("secrets.bin")


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def _blob(b: bytes) -> _Blob:
        buf = ctypes.create_string_buffer(b, len(b))
        return _Blob(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))

    def _crypt(fn, data: bytes) -> bytes:
        out = _Blob()
        ent = _blob(_ENTROPY)
        if not fn(ctypes.byref(_blob(data)), None, ctypes.byref(ent), None, None, 0x1, ctypes.byref(out)):
            raise OSError("DPAPI 调用失败（%d）" % ctypes.GetLastError())
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(out.pbData)

    def _protect(data: bytes) -> bytes:
        return _crypt(ctypes.windll.crypt32.CryptProtectData, data)

    def _unprotect(data: bytes) -> bytes:
        return _crypt(ctypes.windll.crypt32.CryptUnprotectData, data)
else:
    def _protect(data: bytes) -> bytes:
        return base64.b64encode(data)

    def _unprotect(data: bytes) -> bytes:
        return base64.b64decode(data)


def _load() -> Dict[str, Dict[str, Any]]:
    f = store_file()
    try:
        raw = _unprotect(f.read_bytes())
        d = json.loads(raw.decode("utf-8"))
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        print("[secrets] 读取失败，按空处理:", e)
        return {}


def _save(d: Dict[str, Dict[str, Any]]) -> None:
    f = store_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".part")
    tmp.write_bytes(_protect(json.dumps(d, ensure_ascii=False).encode("utf-8")))
    if sys.platform != "win32":
        os.chmod(tmp, 0o600)
    tmp.replace(f)


def namespaces(prefix: str = "") -> list:
    with _lock:
        return sorted(k for k in _load() if k.startswith(prefix))


def get_all(ns: str) -> Dict[str, Any]:
    with _lock:
        return dict(_load().get(ns) or {})


def get(ns: str, key: str, default: Optional[Any] = None) -> Any:
    return get_all(ns).get(key, default)


def put(ns: str, key: str, value: Any) -> None:
    with _lock:
        d = _load()
        d.setdefault(ns, {})[key] = value
        _save(d)


def update(ns: str, values: Dict[str, Any]) -> None:
    """合并写入；值为 None 的键删除。"""
    with _lock:
        d = _load()
        cur = d.setdefault(ns, {})
        for k, v in values.items():
            if v is None:
                cur.pop(k, None)
            else:
                cur[k] = v
        if not cur:
            d.pop(ns, None)
        _save(d)


def drop(ns: str, key: Optional[str] = None) -> None:
    with _lock:
        d = _load()
        if key is None:
            d.pop(ns, None)
        elif ns in d:
            d[ns].pop(key, None)
            if not d[ns]:
                d.pop(ns)
        _save(d)
