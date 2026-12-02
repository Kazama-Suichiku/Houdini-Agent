# -*- coding: utf-8 -*-
"""capture_viewport(camera=...)：从指定相机视角截图，截完把视口恢复原状（原来看相机 / 原来是自由视角两种）。"""

import types

import pytest

from houdini_agent.utils.mcp import client as mcp_client


class ObjNode:
    def __init__(self, path):
        self._p = path

    def path(self):
        return self._p


class View:
    def __init__(self, tag):
        self.tag = tag

    def stash(self):
        return View(self.tag)


class Viewport:
    def __init__(self, cam=None):
        self.cam = cam
        self.view = View("user-free-view")
        self.log = []
        self.seen_by_flipbook = None

    def camera(self):
        return self.cam

    def defaultCamera(self):
        return self.view

    def setCamera(self, node):
        self.log.append(("setCamera", node.path()))
        self.cam = node
        self.view = View("through:" + node.path())

    def useDefaultCamera(self):
        self.log.append(("useDefaultCamera",))
        self.cam = None

    def setDefaultCamera(self, v):
        self.log.append(("setDefaultCamera", v.tag))
        self.view = v

    def name(self):
        return "persp1"


class Settings:
    def stash(self):
        return self

    def output(self, p):
        self.path = p

    def frameRange(self, r):
        pass

    def resolution(self, r):
        pass

    def outputToMPlay(self, b):
        pass


def _fake_hou(vp, nodes):
    class Viewer:
        def flipbookSettings(self):
            return Settings()

        def curViewport(self):
            return vp

        def flipbook(self, viewport, s):
            viewport.seen_by_flipbook = viewport.cam.path() if viewport.cam else viewport.view.tag
            with open(s.path, "wb") as f:
                f.write(b"\xff\xd8jpg")

    viewer = Viewer()
    return types.SimpleNamespace(
        ObjNode=ObjNode,
        node=lambda p: nodes.get(p),
        frame=lambda: 1,
        paneTabType=types.SimpleNamespace(SceneViewer="SceneViewer"),
        ui=types.SimpleNamespace(curDesktop=lambda: types.SimpleNamespace(paneTabOfType=lambda t: viewer)),
    )


def _capture(monkeypatch, vp, nodes, **kw):
    monkeypatch.setattr(mcp_client, "hou", _fake_hou(vp, nodes))
    m = mcp_client.HoudiniMCP.__new__(mcp_client.HoudiniMCP)
    return m._tool_capture_viewport(kw)


def test_free_view_is_restored(monkeypatch):
    cam = ObjNode("/obj/CAM_OVERVIEW")
    vp = Viewport(cam=None)
    r = _capture(monkeypatch, vp, {cam.path(): cam}, camera=cam.path())
    assert r["success"] and vp.seen_by_flipbook == "/obj/CAM_OVERVIEW"
    assert vp.cam is None and vp.view.tag == "user-free-view"
    assert "已恢复原视口" in r["result"]


def test_previous_look_through_camera_is_restored(monkeypatch):
    cam, mine = ObjNode("/obj/CAM_OVERVIEW"), ObjNode("/obj/cam_user")
    vp = Viewport(cam=mine)
    r = _capture(monkeypatch, vp, {cam.path(): cam, mine.path(): mine}, camera=cam.path())
    assert r["success"] and vp.seen_by_flipbook == "/obj/CAM_OVERVIEW"
    assert vp.cam is mine


def test_missing_camera_is_reported_without_touching_viewport(monkeypatch):
    vp = Viewport(cam=None)
    r = _capture(monkeypatch, vp, {}, camera="/obj/nope")
    assert not r["success"] and "/obj/nope" in r["error"]
    assert vp.log == []


def test_without_camera_viewport_is_untouched(monkeypatch):
    vp = Viewport(cam=None)
    r = _capture(monkeypatch, vp, {})
    assert r["success"] and vp.log == [] and vp.seen_by_flipbook == "user-free-view"
