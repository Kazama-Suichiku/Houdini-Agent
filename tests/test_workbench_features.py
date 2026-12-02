# -*- coding: utf-8 -*-
"""Tests for Claude-Desktop-aligned workbench features in Controller:
- Session fork (parent/child nesting + deep copy + persistence)
- Session rename & pin ordering
- Session history back/forward navigation + pruning on delete
- Direct toggle slots (confirmMode / memoryEnabled)
- Right Inspector aggregated state (inspectorState)
- In-conversation search (findInChat)
"""

import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def ctrl(tmp_path):
    from PySide6.QtWidgets import QApplication
    from houdini_agent.ui.controller import ChatModel, Controller

    app = QApplication.instance() or QApplication([])
    model = ChatModel()
    c = Controller(model)
    c._cache_dir = tmp_path / "sessions"
    c._saved_refs = {}
    return c


def test_session_fork_rename_pin_and_persistence(ctrl):
    ctrl.renameSession(0, "Terrain Setup")
    ctrl.togglePinSession(0)

    ctrl._model.load([
        {"type": "user", "payload": {"text": "build heightfield", "images": []}},
        {"type": "ai", "payload": {"blocks": [{"kind": "prose", "text": "done heightfield"}]}},
    ])
    ctrl.newSession()
    ctrl.renameSession(1, "Meshy Asset")
    ctrl._model.load([
        {"type": "user", "payload": {"text": "generate robot", "images": []}},
    ])

    ctrl.forkSession(1)
    items = ctrl.sessionItems()
    assert len(items) == 3

    # Pinned root comes first
    assert items[0]["title"] == "Terrain Setup"
    assert items[0]["pinned"] is True
    assert items[0]["depth"] == 0

    # Forked session is nested directly under its parent with depth 1
    parent_pos = next(i for i, it in enumerate(items) if it["title"] == "Meshy Asset")
    fork_item = items[parent_pos + 1]
    assert fork_item["title"] == "Meshy Asset (fork)"
    assert fork_item["depth"] == 1
    assert fork_item["active"] is True
    assert len(ctrl._model._items) == 1
    assert ctrl._model._items[0]["payload"]["text"] == "generate robot"

    # Persist and restore into a fresh Controller.
    # _save_all 的会话写盘在后台线程（UI 不卡顿）；这里模拟"写完才关 App"的
    # 真实顺序：flush=True 同步等在途写完成，再由新 Controller restore。
    from houdini_agent.ui.controller import ChatModel, Controller
    ctrl._save_all(flush=True)
    c2 = Controller(ChatModel())
    c2._cache_dir = ctrl._cache_dir
    c2._saved_refs = {}
    c2.restore()
    items2 = c2.sessionItems()
    assert len(items2) == 3
    assert items2[0]["title"] == "Terrain Setup" and items2[0]["pinned"] is True
    assert any(it["title"] == "Meshy Asset (fork)" and it["depth"] == 1 for it in items2)


def test_session_history_back_forward_and_delete_prune(ctrl):
    assert ctrl.canGoBack is False
    assert ctrl.canGoForward is False

    ctrl.newSession()   # idx 1
    ctrl.newSession()   # idx 2
    assert ctrl._active == 2
    assert ctrl.canGoBack is True
    assert ctrl.canGoForward is False

    ctrl.navSessionBack()
    assert ctrl._active == 1
    assert ctrl.canGoBack is True
    assert ctrl.canGoForward is True

    ctrl.navSessionBack()
    assert ctrl._active == 0
    assert ctrl.canGoBack is False
    assert ctrl.canGoForward is True

    ctrl.navSessionForward()
    assert ctrl._active == 1

    # Deleting a session prunes it cleanly from nav history without crashing
    ctrl.deleteSession(2)
    assert len(ctrl._sessions) == 2
    assert ctrl.canGoForward is False


def test_direct_toggles_and_inspector_state(ctrl):
    ctrl.setConfirmMode(True)
    assert ctrl.confirmMode is True
    ctrl.setConfirmMode(False)
    assert ctrl.confirmMode is False

    ctrl.setMemoryEnabled(True)
    assert ctrl.memoryEnabled is True

    ctrl._meshy_bg["op1"] = {
        "op": "op1", "tool": "meshy_text_to_3d", "label": "文生 3D",
        "stage": "生成网格", "progress": 64, "status": "IN_PROGRESS",
        "done": False, "ok": None, "summary": "",
    }
    ctrl._meshy_bg["op2"] = {
        "op": "op2", "tool": "meshy_retexture", "label": "重贴图",
        "stage": "完成", "progress": 100, "status": "SUCCEEDED",
        "done": True, "ok": True, "summary": "ok",
    }
    ctrl._meshy_bg["op3"] = {
        "op": "op3", "tool": "meshy_rig", "label": "绑定",
        "stage": "失败", "progress": 0, "status": "FAILED",
        "done": True, "ok": False, "summary": "err",
    }

    st = ctrl.inspectorState()
    assert len(st["bgRunning"]) == 1
    assert st["bgRunning"][0]["progress"] == 64
    assert st["bgDone"] == 2
    assert st["bgFail"] == 1
    assert 0.0 <= st["ctxPct"] <= 1.0


def test_find_in_chat(ctrl):
    ctrl._model.load([
        {"type": "user", "payload": {"text": "用 volume wrangle 雕刻河道", "images": []}},
        {"type": "ai", "payload": {"blocks": [
            {"kind": "prose", "text": "正在创建节点"},
            {"kind": "code", "code": "@height -= fit(dist, 0, 5, 1, 0);"},
        ]}},
        {"type": "plan", "payload": {"title": "Terrain Plan", "steps": [{"title": "Run wrangle"}]}},
    ])

    hits = ctrl.findInChat("WRANGLE")
    assert [h["row"] for h in hits] == [0, 2]

    hits_code = ctrl.findInChat("@height")
    assert [h["row"] for h in hits_code] == [1]

    assert ctrl.findInChat("") == []
    assert ctrl.findInChat("nonexistent_token_xyz") == []


def test_react_chronological_thinking_and_nodeop_grouping(ctrl):
    from houdini_agent.ui.controller import BlockModel

    ctrl._bm = BlockModel()
    ctrl._model.load([{"type": "ai", "payload": {"bm": ctrl._bm}}])
    ctrl._reset_run_state()
    ctrl._t0 = 0.0

    # Round 1: Think -> Tool -> NodeOps
    ctrl._ui_think("First check height layer and plan river carve.")
    ctrl._ui_tool_call("create_node", "/obj/forest/hf_river")
    ctrl._ui_tool_result("create_node", True, "created")
    ctrl._op_ctx["1"] = {"op": "create", "paths": ["/obj/forest/hf_river"]}
    ctrl._ui_node_op("1")
    ctrl._op_ctx["2"] = {"op": "modify", "paths": ["/obj/forest/hf_river"],
                         "snapshot": {"param_name": "sizex", "old_value": 1000.0, "new_value": 200.0}}
    ctrl._ui_node_op("2")

    # Round 2: Think again -> Tool -> Final Answer
    ctrl._ui_think("River node is ready, now add HeightField Erode.")
    ctrl._ui_tool_call("create_node", "/obj/forest/hf_erode")
    ctrl._ui_tool_result("create_node", True, "created")
    ctrl._ui_content("Done building the HeightField river terrain.")
    ctrl._do_flush()

    kinds = [b["kind"] for b in ctrl._blocks]
    # 2.2+: 思考是 exec 块内的一行（state:"think"），整个 ReAct 轮折叠在
    # 一个 exec 卡里——Claude 桌面版语义，没有独立思考卡。
    assert kinds == ["exec", "nodeop_group", "exec", "prose"], kinds
    eb1 = ctrl._blocks[0]
    rows = eb1["tools"]
    assert rows[0]["state"] == "think" and rows[0]["name"] == "思考"
    assert rows[0]["arg"].startswith("First check height layer")
    assert rows[0]["time"] != "…" and rows[0]["time"] != ""
    assert len(rows) == 2   # 思考行 + create_node 行
    eb2 = ctrl._blocks[2]
    rows2 = eb2["tools"]
    assert rows2[0]["state"] == "think" and rows2[0]["name"] == "思考"
    assert rows2[0]["arg"].startswith("River node is ready")
    assert len(rows2) == 2   # 思考行 + create_node 行
    assert len(ctrl._blocks[1]["ops"]) == 2

    # Legacy stored thinking blocks (old kind:"thinking") get absorbed into
    # an exec block's tool rows on upgrade — no standalone thinking cards.
    legacy_blocks = [
        {"kind": "thinking", "dur": "1.0s", "text": "Legacy reasoning line\nsecond line"},
        {"kind": "nodeop", "badge": "-1", "text": "nodes deleted", "paths": "/obj/a"},
        {"kind": "nodeop", "badge": "-1", "text": "nodes deleted", "paths": "/obj/b"},
        {"kind": "nodeop", "badge": "+1", "text": "nodes created", "paths": "/obj/c"},
        {"kind": "thinking", "dur": "2.0s", "text": "Second round thoughts"},
        {"kind": "prose", "html": "<p>summary</p>"},
    ]
    ctrl._upgrade_stored_blocks(legacy_blocks)
    kinds2 = [b["kind"] for b in legacy_blocks]
    assert "thinking" not in kinds2 and "thinking_group" not in kinds2, kinds2
    assert kinds2 == ["exec", "nodeop_group", "prose"], kinds2
    think_rows = [r for r in legacy_blocks[0]["tools"] if r["state"] == "think"]
    assert len(think_rows) == 2
    assert think_rows[0]["arg"] == "Legacy reasoning line"
    assert len(legacy_blocks[1]["ops"]) == 3


def test_message_actions_checkpoints_and_artifacts(ctrl):
    from houdini_agent.ui.controller import BlockModel

    bm1 = BlockModel([
        {"kind": "prose", "text": "Created box", "html": "<p>Created box</p>"},
        {"kind": "code", "lang": "vex", "code": "@Cd = set(1, 0, 0);"},
    ])
    bm2 = BlockModel([
        {"kind": "prose", "text": "Modified box", "html": "<p>Modified box</p>"},
    ])
    ctrl._model.load([
        {"type": "user", "payload": {"text": "make a box", "images": []}},
        {"type": "ai", "payload": {"bm": bm1}},
        {"type": "user", "payload": {"text": "color it red", "images": []}},
        {"type": "ai", "payload": {"bm": bm2}},
    ])

    # Artifacts collector finds code block
    arts = ctrl.artifactItems()
    assert len(arts) == 1 and arts[0]["lang"] == "vex" and "@Cd" in arts[0]["code"]
    ctrl.openArtifact("Color VEX", "vex", "@Cd = set(0, 1, 0);")
    assert ctrl.activeArtifact()["title"] == "Color VEX"

    # Markdown extraction for copy
    md = ctrl._extract_row_markdown(1)
    assert "Created box" in md and "```vex" in md

    # Fork from row 1 creates truncated child session
    ctrl.forkFromRow(1)
    assert len(ctrl._model._items) == 2
    assert len(ctrl._sessions) == 2

    # Switch back to full session and rewind to row 2
    ctrl.switchSession(0)
    assert len(ctrl._model._items) == 4
    ctrl.rewindToRow(2, False)
    assert len(ctrl._model._items) == 2


def test_granular_permissions_queue_projects_bundle_watch_and_palette(ctrl, tmp_path):
    # 1. Granular 3-way tool permission allowlist
    ctrl.resolveConfirmSession("cid_1", "delete_node")
    assert "delete_node" in ctrl.sessionAllowedTools()
    ctrl.clearSessionAllowedTools()
    assert ctrl.sessionAllowedTools() == []

    # 2. 运行中发消息（Claude 桌面端语义）
    prefilled = []
    ctrl.prefillComposer.connect(prefilled.append)
    ctrl._running = True
    # Enter：等模型下一步读取，不进对话流，也不进排队
    assert ctrl.send("steered mid-run") is True
    assert [m["text"] for m in ctrl.pendingSteers()] == ["steered mid-run"]
    assert not any(b.get("kind") in ("steer", "queued") for b in ctrl._blocks)
    # 收回：放回输入框
    ctrl.recallSteer(ctrl.pendingSteers()[0]["id"])
    assert ctrl.pendingSteers() == [] and prefilled[-1] == "steered mid-run"
    # Ctrl+Enter：排队托盘，可排序 / 编辑 / 移出 / 立即发送
    for t in ("q1", "q2", "q3"):
        ctrl.enqueuePrompt(t)
    ids = {m["text"]: m["id"] for m in ctrl.queuedPrompts()}
    ctrl.moveQueuedPrompt(ids["q3"], 0)
    assert [m["text"] for m in ctrl.queuedPrompts()] == ["q3", "q1", "q2"]
    ctrl.editQueuedPrompt(ids["q1"])
    assert prefilled[-1] == "q1" and [m["text"] for m in ctrl.queuedPrompts()] == ["q3", "q2"]
    ctrl.sendQueuedNow(ids["q2"])          # 运行中 → 转为下一步读取
    assert [m["text"] for m in ctrl.pendingSteers()] == ["q2"]
    # 第一次 Stop 先收回未读消息，不停止
    ctrl.stop()
    assert ctrl.pendingSteers() == [] and prefilled[-1] == "q2" and not ctrl._stopping
    ctrl.removeQueuedPrompt(ids["q3"])
    assert ctrl.queuedPrompts() == []
    ctrl.enqueuePrompt("x")
    ctrl.clearQueuedPrompts()
    assert ctrl.queuedPrompts() == []
    ctrl._running = False

    # 3. Projects / .hip Workspace binding & auto-injection
    ctrl.saveProject("", "Forest Shot", r"D:\Shows\Forest", "Use Karma XPU and meters.")
    prjs = ctrl.projectItems()
    assert len(prjs) == 1 and prjs[0]["active"] is True
    assert "Karma XPU" in ctrl._active_project_instructions()

    # 4. Watch tasks (值班)
    ctrl.addWatchTask("Scene Health", 10, "houdini_health", "")
    wt = ctrl.watchItems()
    assert len(wt) == 1 and wt[0]["enabled"] is True
    ctrl.runWatchTaskNow(wt[0]["id"])
    ctrl.toggleWatchTask(wt[0]["id"], False)
    assert ctrl.watchItems()[0]["enabled"] is False

    # 5. Config Bundle export & secret-free import
    bundle_file = tmp_path / "team_bundle.json"
    assert ctrl.exportConfigBundle(str(bundle_file)) is True
    assert bundle_file.exists()
    ctrl.deleteProject(prjs[0]["id"])
    ctrl.deleteWatchTask(wt[0]["id"])
    assert ctrl.importConfigBundle(str(bundle_file)) is True
    assert len(ctrl.projectItems()) == 1
    assert len(ctrl.watchItems()) == 1 and ctrl.watchItems()[0]["enabled"] is False  # imported disabled for safety

    # 6. Command Palette fuzzy search
    res = ctrl.commandPaletteItems("artifact")
    assert any(it["val"] == "open_artifacts" for it in res)




def test_steer_read_mid_turn_lands_in_place(ctrl):
    """模型在迭代边界读到运行中消息：之前的工具组与正文固定在原位，气泡落在后面，之后的输出另起一段。"""
    ctrl._running = True
    ctrl._think_block = None
    ex = {"kind": "exec", "label": "已运行 1 个工具", "tools": [{"state": "ok", "name": "create_node"}], "shells": []}
    ctrl._blocks = [ex]
    ctrl._exec_block = ex
    ctrl._answer_blocks = []
    ctrl._answer_parse_cache = None
    ctrl._prose_text = "已经建好地形。"
    ctrl._seg_anchor = ex            # 这段正文写在工具组之后（_ui_content 会记下这个锚点）
    ctrl._answer_dirty = True
    ctrl.send("顺便加点雾")
    assert ctrl._take_steer_inject() == "顺便加点雾"     # 同线程下信号直连，_ui_steered 已执行
    kinds = [b["kind"] for b in ctrl._blocks]
    assert kinds == ["exec", "prose", "steer"]
    assert ctrl._exec_block is None and ctrl._prose_text == "" and ctrl.pendingSteers() == []
    ctrl._ui_content("雾已添加。")
    ctrl._recompute_answer()
    assert [b["kind"] for b in ctrl._blocks] == ["exec", "prose", "steer", "prose"]
    assert ctrl._take_steer_inject() == ""
    ctrl._running = False



def test_text_and_tools_stay_in_chronological_order(ctrl):
    """正文与工具按发生顺序排列、原位固定：说一句 → 调工具 → 再说 → 思考 → 调工具 → 收尾。
    以前所有正文被挪到最后，后来的工具又塞回上面的过程组，顺序会跳。"""
    ctrl._running = True
    ctrl._blocks, ctrl._exec_block, ctrl._think_block = [], None, None
    ctrl._answer_blocks, ctrl._seg_anchor, ctrl._answer_parse_cache = [], None, None
    ctrl._prose_text, ctrl._answer_dirty = "", False
    ctrl._streaming, ctrl._streamed_rows, ctrl._nodeop_group = None, [], None

    def kinds():
        if ctrl._answer_dirty:
            ctrl._recompute_answer()
            ctrl._answer_dirty = False
        return [b["kind"] for b in ctrl._blocks]

    ctrl._ui_content("先看一下网络。")
    ctrl._ui_tool_call("get_network_structure", "/obj")          # 文字还没刷新就来了工具
    ctrl._ui_tool_result("get_network_structure", True, "ok")
    assert kinds() == ["prose", "exec"]
    ctrl._ui_content("网络是空的，开始建地形。")
    ctrl._ui_think("要先建 heightfield")
    ctrl._ui_tool_call("create_node", "heightfield")
    assert kinds() == ["prose", "exec", "prose", "exec"]
    first_text = ctrl._blocks[0]["md"]
    ctrl._ui_tool_result("create_node", True, "ok")
    ctrl._ui_content("地形建好了。")
    assert kinds() == ["prose", "exec", "prose", "exec", "prose"]
    assert ctrl._blocks[0]["md"] == first_text == "先看一下网络。"
    assert [r["state"] for r in ctrl._blocks[3]["tools"] if r.get("state") != "think"] == ["ok"]
    ctrl._running = False


def test_message_sent_while_running_takes_its_images(ctrl, monkeypatch):
    """运行中带图发送：图片随消息离开输入框；收回时放回；模型读到时作为多模态内容给它。"""
    monkeypatch.setattr(ctrl, "_current_model_supports_vision", lambda: True)
    monkeypatch.setattr(ctrl, "_externalize_image", lambda src: "file:///img.png")
    ctrl._running = True
    ctrl._pending_images, ctrl._pending_thumbs = [("QUJD", "image/png")], ["data:image/png;base64,T"]
    ctrl.send("看这张图")
    assert ctrl._pending_images == [] and ctrl.pendingImageUris() == []
    assert ctrl.pendingSteers()[0]["thumbs"] == ["data:image/png;base64,T"]
    assert "images" not in ctrl.pendingSteers()[0]              # 原图不发给页面
    ctrl.recallSteer(ctrl.pendingSteers()[0]["id"])
    assert ctrl._pending_images == [("QUJD", "image/png")]      # 收回：图片回到输入框
    ctrl.send("看这张图")
    ctrl._blocks, ctrl._think_block, ctrl._answer_blocks = [], None, []
    content = ctrl._take_steer_inject()
    assert content[0] == {"type": "text", "text": "看这张图"}
    assert content[1]["image_url"]["url"] == "data:image/png;base64,QUJD"
    assert ctrl._blocks[-1] == {"kind": "steer", "text": "看这张图", "images": ["file:///img.png"]}
    # 排队（Ctrl+Enter）同样带走图片
    ctrl._pending_images, ctrl._pending_thumbs = [("REVG", "image/png")], ["t"]
    ctrl.enqueuePrompt("之后再看")
    assert ctrl._pending_images == [] and ctrl.queuedPrompts()[0]["thumbs"] == ["t"]
    ctrl._running = False


def test_steer_message_multimodal():
    from houdini_agent.utils.ai_client import AIClient
    c = AIClient.__new__(AIClient)
    m = c._steer_message([{"type": "text", "text": "x"}, {"type": "image_url", "image_url": {"url": "u"}}])
    assert m["content"][0]["text"].endswith("x") and m["content"][1]["image_url"]["url"] == "u"
    assert c._steer_message("  ") is None
