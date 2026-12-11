# -*- coding: utf-8 -*-
"""Unity 特效工具：Particle System（预设、按模块名改任意属性、描述、模拟预览）和 VFX Graph（VisualEffect 组件与资产）。"""

from houdini_agent.plugins.unity.schema import _OBJS, _ROT, _VEC, _fn

TOOLS = [
    _fn("unity_particles_edit",
        "Unity 粒子系统（Shuriken / ParticleSystem）。action：create 新建（preset=empty / fire / smoke / sparks / rain / snow / dust / magic / explosion，"
        "用管线默认粒子材质，可给 material；modules 覆盖预设；simulate=秒数 立即模拟到该时刻）；set 改一个或多个粒子系统：modules={模块: {属性: 值}}，"
        "模块名 main、emission、shape、velocityOverLifetime、limitVelocityOverLifetime、inheritVelocity、forceOverLifetime、colorOverLifetime、colorBySpeed、"
        "sizeOverLifetime、sizeBySpeed、rotationOverLifetime、rotationBySpeed、externalForces、noise、collision、trigger、subEmitters、"
        "textureSheetAnimation、lights、trails、customData、renderer（ParticleSystemRenderer：renderMode、material、trailMaterial、sortingFudge、"
        "velocityScale、lengthScale、alignment…），属性用 C# 名（startLifetime、rateOverTime、shapeType、enabled…）；"
        "MinMaxCurve 写数字 / [min,max] / {curve: [[t,v]…], multiplier} / {min_curve, max_curve}；MinMaxGradient 写颜色 / [颜色1,颜色2] / "
        "{gradient: {colors: [[t,颜色]…], alphas: [[t,a]…]}} / {random_color: …}；枚举写名字；角度类（startRotation、rotationOverLifetime）是弧度；"
        "emission.bursts=[{time, count, cycles, interval, probability}]；subEmitters.emitters=[{system, type: Birth/Collision/Death/Trigger/Manual, inherit}]；"
        "velocityOverLifetime 的 x/y/z 要同一种写法。describe 列出启用的模块和关键值（不给 objects 只列概要）；"
        "simulate（time 秒，restart）/ play / pause / stop / clear 预览——截图前用 simulate，编辑模式下 play 只在选中时播放。走 Unity 撤销。"
        "先 run_skill('unity-vfx')。",
        {"action": {"type": "string", "enum": ["create", "set", "describe", "simulate", "play", "pause", "stop", "clear", "presets"]},
         "preset": {"type": "string", "enum": ["empty", "fire", "smoke", "sparks", "rain", "snow", "dust", "magic", "explosion"]},
         "name": {"type": "string"}, "parent": {"type": "string"}, "position": _VEC, "rotation": _ROT,
         "scale": {"description": "统一缩放或 [x,y,z]"},
         "material": {"type": "string", "description": "粒子材质路径（default = 管线默认粒子材质）"},
         "modules": {"type": "object", "description": "{\"main\": {\"startLifetime\": [1, 2], \"startColor\": \"#FF8800\"}, \"emission\": {\"rateOverTime\": 30}, "
                                                     "\"shape\": {\"shapeType\": \"Sphere\", \"radius\": 0.5}, \"renderer\": {\"renderMode\": \"Stretch\"}}"},
         "objects": _OBJS,
         "simulate": {"type": "number", "description": "create / set 后立即模拟到这个时刻（秒）"},
         "time": {"type": "number", "description": "simulate：模拟时长（秒，默认 1）"},
         "restart": {"type": "boolean"}, "with_children": {"type": "boolean"}, "clear": {"type": "boolean", "description": "stop：同时清掉粒子（默认 true）"},
         "all_modules": {"type": "boolean", "description": "describe：也列出未启用的模块"},
         "module_filter": {"type": "array", "items": {"type": "string"}}}),
    _fn("unity_vfx_graph",
        "Unity VFX Graph（VisualEffect）。需要 URP / HDRP + com.unity.visualeffectgraph 包和支持 compute shader 的显卡；内置管线不渲染，用 unity_particles_edit。"
        "action：list 工程里的 .vfx 资产、包自带模板、场景里的 VisualEffect；describe 资产或组件的暴露属性（名字、类型、当前值、是否被覆盖）和事件；"
        "create 用 .vfx 资产（asset）或复制包自带模板（template，如 SimpleParticleSystem / SimpleHeadsAndSparks，复制到 asset_path）建带 VisualEffect 的对象，"
        "可同时 properties；set_properties 覆盖暴露属性（写进序列化属性表，随场景保存，走撤销；值为 null 取消覆盖；颜色 [r,g,b,a]，曲线 [[t,v]…]，"
        "渐变 [[t,颜色]…]，贴图 / 网格写资产路径）；clear_overrides；send_event（event 名，如 OnPlay / OnStop）；play / stop / pause / resume / reinit / "
        "simulate（time 秒、step）预览。不能新建或编辑图本身的节点（VFX Graph 没有公开的图编辑 API）：改结构请用户在 VFX Graph 窗口里做，"
        "或复制模板 / 现成 .vfx 再改暴露属性。",
        {"action": {"type": "string", "enum": ["list", "describe", "create", "set_properties", "clear_overrides", "send_event", "play", "stop",
                                               "pause", "resume", "reinit", "simulate"]},
         "asset": {"type": "string", "description": ".vfx 资产路径"},
         "template": {"type": "string", "description": "create：VFX Graph 包里的模板名（list 返回 templates）"},
         "asset_path": {"type": "string", "description": "create：模板复制到哪里，默认 Assets/VFX/<模板名>.vfx"},
         "no_object": {"type": "boolean", "description": "create：只复制资产，不建对象"},
         "object": {"type": "string"}, "objects": _OBJS, "name": {"type": "string"}, "parent": {"type": "string"},
         "position": _VEC, "rotation": _ROT,
         "properties": {"type": "object", "description": "{暴露属性名: 值}"},
         "names": {"type": "array", "items": {"type": "string"}, "description": "clear_overrides：只清这些（默认全部）"},
         "event": {"type": "string"}, "time": {"type": "number"}, "step": {"type": "number", "description": "simulate 每步秒数（默认 1/60）"},
         "restart": {"type": "boolean"}, "folder": {"type": "string"}, "limit": {"type": "integer"}},
        ["action"]),
]

READONLY = set()
