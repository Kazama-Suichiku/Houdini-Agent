# -*- coding: utf-8 -*-
"""WebBridge — 把 Controller / ChatModel / WindowBridge 通过 QWebChannel 暴露给 Web 前端。

完全反射式，不为单个功能手写胶水：
- 属性：Controller 上所有 Qt Property 的当前值进 snapshot；任一 notify 信号触发时，
  把用该信号的属性重新读一遍推给前端（event "state"）。
- 方法：前端 call(target, method, argsJson) → 调用 target 上的 Slot（只允许元对象里登记的
  slot / invokable，不能调用任意 Python 属性）。返回值 JSON 化。
- 信号：Controller 上其它公开信号（toast、openXxx…）原样转发（event "signal"）。
- 对话行：ChatModel 每一行序列化为 {type, payload, blocks}（ai 行的 BlockModel 展开成
  blocks 列表）；行插入/变化/重置与 BlockModel 的流式变化，合并到 ~30fps 推送
  （event "rows" 全量 / "row" 单行）。

前端协议见 houdini_agent/ui_web/PROTOCOL.md。
"""

import json
import traceback

try:
    from PySide6.QtCore import QObject, Signal, Slot, QTimer, QMetaMethod
except ImportError:  # Houdini <= 20.5
    from PySide2.QtCore import QObject, Signal, Slot, QTimer, QMetaMethod


def _jsonable(o):
    if isinstance(o, QObject):
        return None
    if isinstance(o, (set, frozenset, tuple)):
        return list(o)
    try:
        return str(o)
    except Exception:
        return None


def _dumps(v):
    return json.dumps(v, ensure_ascii=False, default=_jsonable)


class _Reflected:
    """一个被暴露对象的元信息：属性名、notify 映射、可调用方法、可转发信号。"""

    def __init__(self, obj, skip_signals=()):
        self.obj = obj
        self.props = []
        self.notify = {}          # signal name -> [prop names]
        self.methods = set()
        self.signals = []
        if obj is None:
            return
        mo = obj.metaObject()
        base = QObject.staticMetaObject
        for i in range(base.propertyCount(), mo.propertyCount()):
            p = mo.property(i)
            name = bytes(p.name()).decode() if not isinstance(p.name(), str) else p.name()
            self.props.append(name)
            if p.hasNotifySignal():
                sig = p.notifySignal().name()
                sig = bytes(sig).decode() if not isinstance(sig, str) else sig
                self.notify.setdefault(sig, []).append(name)
        for i in range(base.methodCount(), mo.methodCount()):
            m = mo.method(i)
            name = m.name()
            name = bytes(name).decode() if not isinstance(name, str) else name
            if m.methodType() in (QMetaMethod.Slot, QMetaMethod.Method):
                if not name.startswith("_"):
                    self.methods.add(name)
            elif m.methodType() == QMetaMethod.Signal:
                if (not name.startswith("_") and name not in self.notify
                        and name not in skip_signals and name not in self.signals):
                    self.signals.append(name)

    def read(self, names=None):
        out = {}
        for n in (names or self.props):
            try:
                out[n] = json.loads(_dumps(self.obj.property(n)))
            except Exception:
                out[n] = None
        return out


class WebBridge(QObject):
    """registerObject("hagent", bridge)。"""

    event = Signal(str, str)          # (kind, json)

    def __init__(self, controller, model, window_host=None, parent=None, extra_targets=None):
        super().__init__(parent)
        self._ctl = controller
        self._model = model
        self._targets = {"controller": _Reflected(controller),
                         "window": _Reflected(window_host)}
        for name, obj in (extra_targets or {}).items():
            self._targets[name] = _Reflected(obj)
        self._pending_rows = set()
        self._pending_full = False
        self._connected_bms = {}
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(33)
        self._flush_timer.timeout.connect(self._flush)
        self._wire()

    # ---------------- wiring ----------------

    def _wire(self):
        for tname, ref in self._targets.items():
            if ref.obj is None:
                continue
            for sig, names in ref.notify.items():
                try:
                    getattr(ref.obj, sig).connect(
                        lambda *a, _t=tname, _n=tuple(names): self._push_state(_t, _n))
                except Exception as e:
                    print("[web_bridge] notify connect failed:", sig, e)
            for sig in ref.signals:
                try:
                    getattr(ref.obj, sig).connect(
                        lambda *a, _t=tname, _s=sig: self.event.emit(
                            "signal", _dumps({"target": _t, "name": _s, "args": list(a)})))
                except Exception as e:
                    print("[web_bridge] signal connect failed:", sig, e)
        m = self._model
        m.rowsInserted.connect(lambda parent, a, b: self._mark_rows(range(a, b + 1)))
        m.rowsRemoved.connect(lambda *a: self._mark_full())
        m.modelReset.connect(self._mark_full)
        m.dataChanged.connect(lambda tl, br, roles=None: self._mark_rows(range(tl.row(), br.row() + 1)))

    def _push_state(self, target, names):
        self.event.emit("state", _dumps({"target": target,
                                         "values": self._targets[target].read(names)}))

    # ---------------- rows ----------------

    def _serialize_row(self, idx):
        items = self._model._items
        if not (0 <= idx < len(items)):
            return None
        it = items[idx]
        payload = dict(it.get("payload") or {})
        bm = payload.pop("bm", None)
        row = {"index": idx, "type": it.get("type", "ai"), "payload": payload}
        if bm is not None:
            self._watch_bm(bm)
            row["blocks"] = list(getattr(bm, "_b", []) or [])
        else:
            row["blocks"] = list(payload.pop("blocks", []) or [])
        return row

    def _watch_bm(self, bm):
        key = id(bm)
        if key in self._connected_bms:
            return
        self._connected_bms[key] = bm

        def changed(*_a, _bm=bm):
            for i, it in enumerate(self._model._items):
                if (it.get("payload") or {}).get("bm") is _bm:
                    self._mark_rows([i])
                    break
        for sig in ("dataChanged", "rowsInserted", "rowsRemoved", "modelReset"):
            try:
                getattr(bm, sig).connect(changed)
            except Exception:
                pass

    def _mark_rows(self, idxs):
        self._pending_rows.update(idxs)
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def _mark_full(self, *_a):
        self._pending_full = True
        self._pending_rows.clear()
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def _flush(self):
        try:
            if self._pending_full:
                self._pending_full = False
                self._pending_rows.clear()
                self.event.emit("rows", _dumps(self._all_rows()))
                return
            rows = sorted(self._pending_rows)
            self._pending_rows.clear()
            n = len(self._model._items)
            for i in rows:
                r = self._serialize_row(i)
                if r is not None:
                    self.event.emit("row", _dumps({"row": r, "count": n}))
        except Exception:
            traceback.print_exc()

    def _all_rows(self):
        return [self._serialize_row(i) for i in range(len(self._model._items))]

    # ---------------- API for the page ----------------

    @Slot(result=str)
    def snapshot(self):
        return _dumps({
            "controller": self._targets["controller"].read(),
            "window": self._targets["window"].read() if self._targets["window"].obj else None,
            "methods": {t: sorted(r.methods) for t, r in self._targets.items() if r.obj is not None},
            "rows": self._all_rows(),
        })

    @Slot(str, str, str, result=str)
    def call(self, target, method, args_json):
        ref = self._targets.get(target)
        if ref is None or ref.obj is None:
            return _dumps({"ok": False, "error": "unknown target %s" % target})
        if method not in ref.methods:
            return _dumps({"ok": False, "error": "%s.%s is not a slot" % (target, method)})
        try:
            args = json.loads(args_json) if args_json else []
            if not isinstance(args, list):
                args = [args]
            res = getattr(ref.obj, method)(*args)
            return _dumps({"ok": True, "result": res})
        except Exception as e:
            traceback.print_exc()
            return _dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, e)})

    @Slot(str, result=str)
    def readProps(self, target):
        ref = self._targets.get(target)
        return _dumps(ref.read() if ref and ref.obj else {})
