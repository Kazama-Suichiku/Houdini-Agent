# -*- coding: utf-8 -*-
"""Unity Timeline（com.unity.timeline 包）：时间线资产 / PlayableDirector / 轨道 / 绑定 / 片段 / 信号，编辑模式预览某一帧。"""

from houdini_agent.plugins.unity.schema import _fn

TOOLS = [
    _fn("unity_timeline_edit", "编辑 Timeline（需要工程装了 com.unity.timeline）：timeline=Assets/…/X.playable，director=带 PlayableDirector 的对象"
        "（只给 director 时用它当前的时间线）；ops 按顺序执行，一个 Undo 组，逐条返回结果 / 错误，结尾附轨道摘要。op 一览："
        "create（时间线不存在就新建；给了 director 时对象不存在会新建、没有 PlayableDirector 会加上并指向这条时间线，play_on_awake 默认 true；"
        "可带 settings 的参数）；settings（duration=固定时长（秒）、duration_mode=based_on_clips|fixed、frame_rate、"
        "wrap_mode=Hold|Loop|None（director 播完后的行为）、play_on_awake、initial_time、update_mode=GameTime|UnscaledGameTime|DSPClock|Manual）；"
        "add_track（type=animation|activation|audio|control|group|signal|playable 或其他包的轨道类型全名，name，group=放进哪个 group 轨道，"
        "bind=场景对象（自动补所需组件：Animator / AudioSource / SignalReceiver），muted、locked、post_playback（activation：Active|Inactive|"
        "Revert|LeaveAsIs）、track_offset（animation：ApplyTransformOffsets|ApplySceneOffsets|Auto）、position / rotation（animation 轨道偏移））；"
        "modify_track（track=名字 / \"Group/名字\" / \"#序号\"，同上字段，可改 name）/ remove_track；bind（track、object，空则解绑）；"
        "add_clip（track；animation：clip=.anim 或 \"模型.fbx:片段名\"；audio：clip=音频资产；activation：不用 clip；control：source=场景对象"
        "（启用并驱动它，子时间线 / 粒子随之播放）或 prefab=预制体路径，active、post_playback、update_director、update_particle；"
        "通用：start、duration（默认片段原长）、speed、clip_in、ease_in、ease_out、name；animation 还有 loop（true / false）、position / rotation 片段偏移）；"
        "modify_clip（track + index（按开始时间排第几个）或 clip_name，同上字段，animation 可换 clip）/ remove_clip；"
        "add_marker（track=信号轨道名，省略或 \"markers\" 为时间线顶部标记轨；time；signal=Assets/…/X.signal，不存在会新建；emit_once、retroactive）/ "
        "remove_marker（track、index 或 time）；describe。改完会结束 unity_timeline_preview 的预览。先 run_skill('unity-timeline')。",
        {"timeline": {"type": "string", "description": "Assets/…/X.playable"},
         "director": {"type": "string", "description": "带 PlayableDirector 的 GameObject（层级路径 / 名字）"},
         "ops": {"type": "array", "items": {"type": "object"}, "description": "[{op: 'add_track', type: 'animation', name: 'Hero', bind: 'Hero'}, ...]"},
         "stop_on_error": {"type": "boolean"}}, ["ops"]),
    _fn("unity_timeline_describe", "查看 Timeline：时长、帧率、每条轨道（类型、绑定对象或缺哪种绑定、静音 / 锁定）、片段（开始 / 结束 / 时长、clip_in、speed、"
        "ease、自动混合时长、用的动画 / 音频资产、control 的源对象）、信号标记；给 director 时附 wrap_mode、play_on_awake、当前时间。",
        {"timeline": {"type": "string"}, "director": {"type": "string"}}),
    _fn("unity_timeline_preview", "编辑模式下把 director 定到某一时刻求值（像 Timeline 窗口拖时间轴那样，不改场景数据），之后 unity_capture_view 截图看那一帧"
        "（source='camera' 可看镜头）。director 必填；time 秒或 frame。action=stop 结束预览恢复场景（保存场景、进 Play、再编辑时间线时也会自动结束）。"
        "看真实运行（脚本、物理、信号回调）用 unity_play。",
        {"action": {"type": "string", "enum": ["evaluate", "stop"]}, "director": {"type": "string"}, "timeline": {"type": "string"},
         "time": {"type": "number"}, "frame": {"type": "number"}}),
]

READONLY = {"unity_timeline_describe", "unity_timeline_preview"}
PARALLEL = {"unity_timeline_describe"}


_MISSING = ("这个 Unity 工程没有装 Timeline 包（com.unity.timeline），Timeline 工具不可用。要用的话先征得用户同意，"
            "再在 Packages/manifest.json 的 dependencies 里加 \"com.unity.timeline\": \"1.7.7\"（Unity 2022.3；Unity 6 用 1.8.x），"
            "然后 unity_compile 等 Unity 解析包并重新编译。")


def _has_timeline(client) -> bool:
    """工程的 manifest / packages-lock 里有没有 com.unity.timeline（读不到时当作没有）。"""
    import json
    import os
    try:
        project = client.call("get_editor_state", {}).get("project") or ""
        for f in ("manifest.json", "packages-lock.json"):
            p = os.path.join(project, "Packages", f)
            if os.path.isfile(p):
                with open(p, encoding="utf-8") as fh:
                    if "com.unity.timeline" in json.load(fh).get("dependencies", {}):
                        return True
    except Exception:
        pass
    return False


def handle(ctx, name, kw, client, stop):
    res = client.call(name[len("unity_"):], kw, should_stop=stop)
    if isinstance(res, dict) and not res.get("success") and str(res.get("error", "")).startswith("unknown tool"):
        if _has_timeline(client):
            return {"success": False, "error": "工程里有 Timeline 包，但 Houdini Agent 的 Timeline 工具没有加载：包可能还在解析 / 编译，"
                                               "或编译出错。先 unity_compile 看错误，再重试。"}
        return {"success": False, "error": _MISSING, "package_missing": "com.unity.timeline"}
    return res
