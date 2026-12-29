# -*- coding: utf-8 -*-
"""Bridge 探测时的 Houdini 侧代码版本检查（bridge_mixin._probe_current_bridge_target）。

bridge_mixin 在 houdini_agent/ui/mixins/ 下，updater 在 houdini_agent/utils/ 下，
所以相对导入要写 `...utils.updater`。原来写成 `..utils.updater`，解析成
houdini_agent.ui.utils.updater，ImportError 被 except 吞掉，版本不一致时从不提示。
"""
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from houdini_agent.ui.mixins import bridge_mixin
from houdini_agent.ui.mixins.bridge_mixin import ControllerBridgeMixin
from houdini_agent.utils import updater


class _Host(ControllerBridgeMixin):
    def __init__(self, payload_version):
        info = {"status": "ok", "port": 45172, "pid": 1001, "agent_code_version": payload_version}
        self._session = SimpleNamespace(bridge=SimpleNamespace(ping=lambda: dict(info)))
        self.logs = []
        self.toasts = []
        self.toast = SimpleNamespace(emit=self.toasts.append)

    def _check_bridge_rev(self, info):
        pass

    def _log_external(self, message):
        self.logs.append(message)


@pytest.fixture
def local_version(monkeypatch):
    monkeypatch.setattr(updater, "get_local_version", lambda: "3.1.23")
    return "3.1.23"


def test_relative_import_points_at_package_utils():
    assert bridge_mixin.__package__ == "houdini_agent.ui.mixins"
    assert updater.__name__ == "houdini_agent.utils.updater"


def test_outdated_bridge_payload_warns_once(local_version):
    host = _Host("3.1.20")
    result = host._probe_current_bridge_target()
    assert result is not None and result["pid"] == 1001
    assert len(host.logs) == 1 and "3.1.20" in host.logs[0] and "3.1.23" in host.logs[0]
    assert len(host.toasts) == 1
    host._probe_current_bridge_target()
    assert len(host.logs) == 1 and len(host.toasts) == 1


def test_matching_bridge_payload_does_not_warn(local_version):
    host = _Host(local_version)
    assert host._probe_current_bridge_target() is not None
    assert host.logs == [] and host.toasts == []


def test_missing_payload_version_does_not_warn(local_version):
    host = _Host("")
    assert host._probe_current_bridge_target() is not None
    assert host.logs == [] and host.toasts == []
