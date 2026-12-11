# -*- coding: utf-8 -*-
"""Unity 光照工具：环境（天空盒 / 环境光 / 雾 / 反射）、LightingSettings、光照贴图烘焙（带进度等待）、GI 静态、反射探针、光照探针；
URP / HDRP 的 Volume 后处理（unity_post_processing，工程装了 SRP Core 才有）。"""

import time

from houdini_agent.plugins.unity.schema import _OBJS, _VEC, _fn

TOOLS = [
    _fn("unity_lighting",
        "Unity 光照与烘焙。action：describe 渲染管线、环境（天空盒、环境光模式 / 颜色 / 强度、雾、太阳、反射）、灯光列表（类型、Realtime/Mixed/Baked、强度）、"
        "LightingSettings（Baked/Realtime GI、lightmapper、分辨率、反弹、方向模式、混合光照模式…）、烘焙状态与光照贴图数、探针、ContributeGI 静态物体数"
        "（含缺第二套 UV 的数量）；set_environment 设 skybox（材质路径 / default / none / procedural 新建程序天空）、skybox_properties、ambient_*、fog_*、sun、"
        "reflection_*；settings 建或指定场景的 LightingSettings 资产（create / asset），preset=preview|production，values={属性: 值}；"
        "bake 异步烘焙光照贴图（场景要先保存），默认等到烘焙完成并报告进度（wait=false 立即返回），用户停止时取消烘焙；bake_status、cancel、"
        "clear（清除烘焙数据）；set_static 给对象（默认含子物体）设 ContributeGI 等静态标记，可设 receive_gi、scale_in_lightmap、"
        "generate_lightmap_uvs（改模型导入设置）；add_reflection_probe（bounds_of 包住对象或 position+size，Baked / Realtime）；"
        "add_light_probes（在 bounds_of / center+size 上铺网格，spacing 或 counts）；bake_reflection_probes。改动走 Unity 撤销。"
        "做光照前 run_skill('unity-lighting')。",
        {"action": {"type": "string", "enum": ["describe", "set_environment", "settings", "bake", "bake_status", "cancel", "clear", "set_static",
                                               "add_reflection_probe", "add_light_probes", "bake_reflection_probes"]},
         "skybox": {"type": "string", "description": "set_environment：材质路径，或 default / none / procedural / panoramic / cubemap / 6sided（后几种新建材质到 skybox_path）"},
         "skybox_path": {"type": "string"},
         "skybox_properties": {"type": "object", "description": "天空盒材质属性，如 {_SunSize: 0.04, _AtmosphereThickness: 1.2, _SkyTint: [0.5,0.5,0.5,1], _Exposure: 1.3}"},
         "ambient_mode": {"type": "string", "enum": ["Skybox", "Trilight", "Flat"]},
         "ambient_color": {"description": "Flat 模式颜色"}, "ambient_sky": {}, "ambient_equator": {}, "ambient_ground": {},
         "ambient_intensity": {"type": "number"},
         "fog": {"type": "boolean"}, "fog_mode": {"type": "string", "enum": ["Linear", "Exponential", "ExponentialSquared"]},
         "fog_color": {}, "fog_density": {"type": "number"}, "fog_start": {"type": "number"}, "fog_end": {"type": "number"},
         "sun": {"type": "string", "description": "作太阳的方向光（空串清除）"},
         "reflection_mode": {"type": "string", "enum": ["Skybox", "Custom"]}, "custom_reflection": {"type": "string"},
         "reflection_intensity": {"type": "number"}, "reflection_bounces": {"type": "integer"}, "reflection_resolution": {"type": "integer"},
         "create": {"description": "settings：新建 LightingSettings（true 用默认路径，或给 .lighting 路径）"},
         "asset": {"type": "string", "description": "settings：指定已有 .lighting 资产给当前场景"},
         "preset": {"type": "string", "enum": ["preview", "production"], "description": "settings：快速预览 / 成品质量的一组参数（GPU lightmapper）"},
         "values": {"type": "object", "description": "settings：LightingSettings 属性，如 {bakedGI: true, realtimeGI: false, lightmapper: 'ProgressiveGPU', "
                                                     "lightmapResolution: 20, maxBounces: 2, directionalityMode: 'CombinedDirectional', mixedBakeMode: 'Shadowmask', "
                                                     "lightmapMaxSize: 1024, directSampleCount, indirectSampleCount, environmentSampleCount, ao, filteringMode}"},
         "wait": {"type": "boolean", "description": "bake：等烘焙完成（默认 true）"},
         "timeout": {"type": "integer", "description": "bake 等待的秒数上限（默认 1800，超时不取消，之后用 bake_status）"},
         "clear_first": {"type": "boolean"}, "clear_disk_cache": {"type": "boolean"},
         "objects": _OBJS,
         "flags": {"type": "array", "items": {"type": "string"},
                   "description": "set_static：StaticEditorFlags 名（默认 ContributeGI + ReflectionProbeStatic；还有 OccluderStatic、OccludeeStatic、BatchingStatic…，Everything 全部）"},
         "value": {"type": "boolean", "description": "set_static：true 加上（默认）/ false 去掉"},
         "children": {"type": "boolean", "description": "set_static：含子物体（默认 true）"},
         "receive_gi": {"type": "string", "enum": ["Lightmaps", "LightProbes"]}, "scale_in_lightmap": {"type": "number"},
         "generate_lightmap_uvs": {"type": "boolean"},
         "name": {"type": "string"}, "parent": {"type": "string"},
         "bounds_of": {"type": "array", "items": {"type": "string"}, "description": "探针：用这些对象（含子物体、地形）的包围盒"},
         "center": _VEC, "size": _VEC, "position": _VEC, "padding": {"type": "number"},
         "mode": {"type": "string", "enum": ["Baked", "Realtime", "Custom"]}, "resolution": {"type": "integer"},
         "box_projection": {"type": "boolean"}, "importance": {"type": "integer"}, "intensity": {"type": "number"},
         "blend_distance": {"type": "number"}, "refresh_mode": {"type": "string", "enum": ["OnAwake", "EveryFrame", "ViaScripting"]},
         "spacing": {"type": "number", "description": "add_light_probes：探针间距（米，默认按 max_probes 自动）"},
         "counts": {"type": "array", "items": {"type": "integer"}, "description": "add_light_probes：每轴探针数 [x, y, z]"},
         "layers": {"type": "integer", "description": "add_light_probes：竖直层数"}, "height": {"type": "number"},
         "height_offset": {"type": "number"}, "inset": {"type": "number"}, "max_probes": {"type": "integer"},
         "limit": {"type": "integer"}},
        ["action"]),
    _fn("unity_post_processing",
        "URP / HDRP 的 Volume 后处理（工程装了 com.unity.render-pipelines.core 才可用；内置管线用 Post Processing Stack v2，本工具不支持）。"
        "action：describe 场景里的 Volume（全局 / 局部、优先级、权重、profile）及每个覆盖的已改参数，list_types 列出可用的覆盖类型；"
        "create_volume 新建 Volume（global 默认 true；局部给 bounds_of 或 size 生成触发盒，blend_distance），profile 用已有资产或新建到 profile_path；"
        "set_overrides 往 volume 或 profile 加 / 改覆盖：overrides={类型名: {参数: 值}}（Bloom、Tonemapping、ColorAdjustments、Vignette、DepthOfField、"
        "WhiteBalance、ChromaticAberration、FilmGrain、MotionBlur、LiftGammaGain、HDRP 的 Exposure / Fog / HDRISky…），值按参数类型转换"
        "（数字、布尔、颜色 [r,g,b,a]、枚举名、贴图路径），设了的参数自动勾 override，值为 null 取消勾选；active=false 停用整个覆盖；remove 删除覆盖。"
        "URP 会给主相机打开 Post Processing。改动走 Unity 撤销。",
        {"action": {"type": "string", "enum": ["describe", "list_types", "create_volume", "set_overrides"]},
         "volume": {"type": "string", "description": "Volume 所在 GameObject"},
         "profile": {"type": "string", "description": "VolumeProfile 资产路径（create_volume 用已有的；set_overrides 直接改资产）"},
         "profile_path": {"type": "string", "description": "create_volume：新建 profile 的路径，默认 Assets/Settings/<name>_Profile.asset"},
         "name": {"type": "string"}, "global": {"type": "boolean"}, "priority": {"type": "number"}, "weight": {"type": "number"},
         "blend_distance": {"type": "number"}, "bounds_of": {"type": "array", "items": {"type": "string"}}, "position": _VEC, "size": _VEC,
         "overrides": {"type": "object", "description": "{\"Bloom\": {\"intensity\": 1.5, \"threshold\": 0.9, \"tint\": [1,0.9,0.8,1]}, "
                                                        "\"Tonemapping\": {\"mode\": \"ACES\"}, \"Vignette\": {\"intensity\": 0.3, \"active\": true}}"},
         "remove": {"type": "array", "items": {"type": "string"}},
         "camera_post_processing": {"type": "boolean", "description": "URP：给 Camera.main 打开 renderPostProcessing（默认 true）"}},
        ["action"]),
]

READONLY = set()


def handle(ctx, name, kw, client, stop):
    if name != "unity_lighting" or kw.get("action") != "bake" or kw.get("wait") is False:
        return None
    args = {k: v for k, v in kw.items() if k not in ("wait", "timeout")}
    res = client.call("lighting", args, should_stop=stop)
    if not (isinstance(res, dict) and res.get("success")):
        return res
    prog = getattr(ctx, "app_tool_progress", None)
    limit = float(kw.get("timeout") or 1800)
    t0 = time.time()
    last = None
    st = {}
    while time.time() - t0 < limit:
        time.sleep(2.0)
        if stop is not None and stop():
            client.call("lighting", {"action": "cancel"})
            res["cancelled"] = True
            res["note"] = "用户停止：已取消烘焙"
            return res
        st = client.call("lighting", {"action": "bake_status"}, should_stop=stop)
        if not st.get("success"):
            continue
        if st.get("running"):
            pct = int(float(st.get("progress") or 0) * 100)
            if prog and pct != last:
                prog(name, "正在烘焙光照 %d%%（%ds）" % (pct, int(time.time() - t0)))
                last = pct
            continue
        if st.get("completed") or st.get("cancelled") or time.time() - t0 > 10:
            break
    else:
        res["note"] = "等了 %d 秒仍在烘焙（没有取消）：稍后 action=bake_status 查看" % int(limit)
        res["status"] = st
        return res
    res.pop("note", None)
    res["status"] = st
    res["finished"] = bool(st.get("completed"))
    if not st.get("completed"):
        res["note"] = "烘焙结束但没有收到完成事件（可能被取消或出错）：unity_read_console(level='error') 看原因"
    return res
