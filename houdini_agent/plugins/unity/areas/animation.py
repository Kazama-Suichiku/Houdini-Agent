# -*- coding: utf-8 -*-
"""Unity 动画：AnimatorController 编辑 / 查看、动画片段（列出、模型导入切分、关键帧 .anim、事件）、编辑模式下按片段采样摆姿势。"""

from houdini_agent.plugins.unity.schema import _fn

_CLIP = ("动画片段：.anim 资产路径，或模型里的片段 \"Assets/…/X.fbx:片段名\"（模型只有一个片段时可省略 :片段名）")

TOOLS = [
    _fn("unity_animator_edit", "编辑 AnimatorController（UnityEditor.Animations）：controller 为 Assets/…/X.controller，ops 按顺序执行，"
        "整批一个 Undo 组，逐条返回结果 / 错误（默认出错后继续，stop_on_error=true 遇错停）；结尾附层 / 参数摘要。op 一览："
        "create（不存在就新建；已存在返回 existed）；"
        "add_layer / modify_layer（name、weight、blending=override|additive、mask=AvatarMask 路径（空串清掉）、ik_pass、synced_layer、sync_timing；"
        "modify 用 layer 指定，可改 name）/ remove_layer；"
        "add_parameter（name、type=float|int|bool|trigger、default；已存在则改类型 / 默认值）/ remove_parameter；"
        "add_state / modify_state（name；layer=层名或序号，默认 0；machine=子状态机路径 \"Locomotion/Air\"；motion=片段；"
        "blend_tree={type=1d|simple_directional_2d|freeform_directional_2d|freeform_cartesian_2d|direct, parameter, parameter_y, "
        "children=[{motion | blend_tree(嵌套), threshold(1D) | position[x,y](2D) | direct_parameter, time_scale, mirror, cycle_offset}]}，"
        "用到的参数不存在会自动建 float；speed、speed_parameter、mirror、mirror_parameter、cycle_offset、time_parameter、write_defaults、"
        "foot_ik、tag、position[x,y]（图上位置）、default=true 设为默认状态；modify 可 new_name）/ remove_state；"
        "add_state_machine / remove_state_machine（name、machine、position）；"
        "add_transition（from=状态名 / \"Sub/状态\" / AnyState / Entry，to=状态 / Exit / 子状态机名；conditions=[[参数, mode, 阈值], ...]，"
        "mode=if|if_not|greater|less|equals|not_equal，bool/trigger 可只写 [参数] 或 [参数, false]；has_exit_time（默认：没条件时 true）、"
        "exit_time（归一化）、duration、fixed_duration、offset、interruption=none|source|destination|source_then_destination|"
        "destination_then_source、ordered_interruption、can_transition_to_self、solo、mute）；modify_transition / remove_transition"
        "（from、to、index=第几条匹配，remove 可 all=true；modify 给 conditions 时整体替换）；"
        "set_default_state（state）；assign（objects；没有 Animator 会加上；avatar=模型路径取其 Avatar、apply_root_motion、"
        "culling_mode=AlwaysAnimate|CullUpdateTransforms|CullCompletely、update_mode=Normal|AnimatePhysics|UnscaledTime）；"
        "create_avatar_mask（path=Assets/…/X.mask、humanoid={Head: false, LeftArm: true…}、default=未列部位的开关（默认 true）、"
        "transforms_from=模型或场景对象 + active_transforms=启用的骨骼路径前缀）；describe。"
        "做动画前先 run_skill('unity-animation')。",
        {"controller": {"type": "string", "description": "Assets/…/X.controller"},
         "ops": {"type": "array", "items": {"type": "object"}, "description": "[{op: 'add_state', name: 'Idle', motion: '…'}, ...]"},
         "stop_on_error": {"type": "boolean"}}, ["controller", "ops"]),
    _fn("unity_animator_describe", "查看 AnimatorController：参数（类型、默认值）、每层（权重、混合、遮罩）的状态（片段 / 混合树及阈值、速度、"
        "write_defaults、tag）、过渡（条件、exit time、时长、打断）、AnyState / Entry 过渡、子状态机。给 object 时读它的 Animator"
        "（avatar、是否 Humanoid、root motion），Play 模式下还返回每层当前状态、归一化时间和参数实时值。",
        {"controller": {"type": "string"}, "object": {"type": "string", "description": "带 Animator 的 GameObject"},
         "include_positions": {"type": "boolean", "description": "附带状态在图上的位置"}}),
    _fn("unity_animation_clips", "列出 / 查看动画片段：path 为模型（FBX）、.anim、\"模型:片段名\" 或文件夹。每个片段返回长度、帧率、帧数、"
        "loop_time / loop_pose、是否 Humanoid、根运动（平均速度）、事件、曲线绑定数；模型还返回 animation_type、avatar、takes（源动画帧范围）"
        "和每个片段的导入设置（take、first/last_frame、root_rotation / root_y / root_xz 的 bake_into_pose 与 based_upon）。"
        "details=true 列出曲线绑定（路径 | 组件 | 属性）。",
        {"path": {"type": "string"}, "name_filter": {"type": "string"}, "details": {"type": "boolean"},
         "limit": {"type": "integer", "description": "最多片段数，默认 100"}}, ["path"]),
    _fn("unity_animation_clip_edit", "改动画片段。action=import_settings：模型（path）的动画导入设置并重新导入——animation_type"
        "（None / Legacy / Generic / Human）、import_animation、avatar_from（另一个模型路径=复用它的 Avatar；空串=从本模型生成）、"
        "root_motion_node（Generic 的根运动骨骼路径）、compression（Off / KeyframeReduction / Optimal）、"
        "clips=[{name（已有则修改，没有则新建）、new_name、take、first_frame、last_frame、loop_time、loop_pose、cycle_offset、mirror、"
        "root_rotation / root_y / root_xz={bake_into_pose, based_upon=original|body_orientation|center_of_mass|feet, offset}、"
        "events=[{time 秒 | frame | normalized_time, function, string, float, int}]}]、replace_clips=true（clips 即完整列表）、"
        "remove_clips=[名字]；返回重新导入后的片段。action=create：新建关键帧 .anim（path；已存在要 overwrite=true，保留 GUID）——"
        "curves=[{path（相对动画根的子物体路径，根为空串）、type（Transform / GameObject / Light / MeshRenderer…，默认 Transform）、"
        "property（Transform 可写 localPosition / rotation / localScale 配 [x,y,z] 值，或单分量 localPosition.y、rotation.y；"
        "GameObject 写 active（0/1，阶跃）；其他写序列化属性 m_Intensity、material._Color.r）、keys=[[秒, 值], ...] 或 "
        "[{time, value, in_tangent, out_tangent}]、interpolation=smooth|linear|constant}]、frame_rate（默认 60）、loop、legacy"
        "（给旧 Animation 组件用，默认 false）、events。action=set_events：替换 .anim 的事件（events）。",
        {"action": {"type": "string", "enum": ["import_settings", "create", "set_events"]},
         "path": {"type": "string"}, "animation_type": {"type": "string"}, "import_animation": {"type": "boolean"},
         "avatar_from": {"type": "string"}, "root_motion_node": {"type": "string"}, "compression": {"type": "string"},
         "resample_curves": {"type": "boolean"},
         "clips": {"type": "array", "items": {"type": "object"}}, "replace_clips": {"type": "boolean"},
         "remove_clips": {"type": "array", "items": {"type": "string"}},
         "curves": {"type": "array", "items": {"type": "object"}}, "frame_rate": {"type": "number"}, "loop": {"type": "boolean"},
         "legacy": {"type": "boolean"}, "overwrite": {"type": "boolean"},
         "events": {"type": "array", "items": {"type": "object"}}}, ["action", "path"]),
    _fn("unity_animation_sample", "编辑模式下用片段给对象摆姿势预览（AnimationMode，不改场景数据），之后用 unity_capture_view 截图看那一帧。"
        "object=带骨骼的对象（Humanoid 片段要对象有 Humanoid Avatar 的 Animator）；clip；time 秒 / frame / normalized_time（0~1）。"
        "action=stop 结束预览恢复原姿势（保存场景、进 Play 时也会自动结束）。",
        {"action": {"type": "string", "enum": ["sample", "stop"]}, "object": {"type": "string"},
         "clip": {"type": "string", "description": _CLIP}, "time": {"type": "number"}, "frame": {"type": "number"},
         "normalized_time": {"type": "number"}}),
]

READONLY = {"unity_animator_describe", "unity_animation_clips", "unity_animation_sample"}
PARALLEL = {"unity_animator_describe", "unity_animation_clips"}

