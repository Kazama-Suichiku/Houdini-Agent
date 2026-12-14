# -*- coding: utf-8 -*-
"""UI 功能区：uGUI（unity_ui_edit）、UI Toolkit（unity_ui_toolkit）、两者的查看与校验（unity_ui_inspect）。"""

from houdini_agent.plugins.unity.schema import _fn

_RECT = {"type": "object", "description":
         "RectTransform：anchor 预设（top-left / top / top-right / left / center / right / bottom-left / bottom / bottom-right / "
         "top-stretch / middle-stretch / bottom-stretch / left-stretch / center-stretch / right-stretch / stretch，"
         "不给 pivot 时 pivot 跟着预设走），或 anchor_min / anchor_max [x,y]；pivot [x,y]；size [w,h]（只作用于没拉伸的轴）；"
         "position [x,y]（anchoredPosition，相对锚点，Y 向上）；margins [left, top, right, bottom]（拉伸时离父边的距离）；"
         "offset_min / offset_max / size_delta 原始值；rotation（Z 度）；scale [x,y]"}

_OP = {"type": "object", "description":
       "一个操作。op=create_canvas：name、render_mode（overlay 默认 / camera / world）、camera、plane_distance、sort_order、"
       "reference_resolution [w,h]（默认 1920x1080，ScaleWithScreenSize）、match（0 按宽 1 按高）、scale_mode、pixel_perfect；"
       "world 时 size [w,h]、world_scale（默认 0.002）、position、rotation；默认顺带建 EventSystem（event_system=false 不建）。"
       "op=event_system：确保有且只有一个 EventSystem，输入模块按工程的 Active Input Handling（新 Input System → InputSystemUIInputModule，"
       "否则 StandaloneInputModule），不匹配的会换掉。"
       "op=add：type（panel / text / image / raw_image / button / toggle / slider / scrollbar / dropdown / input_field / scroll_view / empty）、"
       "parent（省略 = 场景里第一个 Canvas，没有就新建；父级是 ScrollView 时放进它的 Content）、name、text_mode（auto 默认：TMP 可用就用 "
       "TextMeshPro，否则旧版 Text；tmp / legacy），再加下面的通用属性。scroll_view 的 Content 自动带 Vertical Layout + ContentSizeFitter"
       "（content_layout=horizontal / none）。"
       "op=modify：objects（或 object），通用属性 + Canvas 的设置。"
       "通用属性：rect、active、color（自身 Graphic）、raycast_target、sprite（资产路径或 builtin:UISprite / Background / Knob / Checkmark / "
       "InputFieldBackground / DropdownArrow / UIMask，带边框的自动 Sliced）、image_type（simple / sliced / tiled / filled）、preserve_aspect、"
       "fill_amount、texture（RawImage）、text（自身或子物体的文字，输入框是内容）、font_size、text_color、alignment（top-left … center … "
       "bottom-right）、font_style（normal / bold / italic / bold_italic）、font（字体资产）、auto_size、wrap、rich_text、interactable、is_on、"
       "min / max / value / whole_numbers / direction（Slider）、options / value（Dropdown）、placeholder / content_type / line_type / "
       "character_limit（输入框）、horizontal / vertical / movement_type（ScrollView）、layout {type: vertical / horizontal / grid / none, "
       "spacing（grid 为 [x,y]）, padding [l,r,t,b] 或数字, child_alignment, control_child_size [w,h], child_force_expand [w,h], "
       "use_child_scale, reverse, cell_size, constraint（flexible / fixed_columns / fixed_rows）, constraint_count, start_axis}、"
       "fitter {horizontal, vertical: unconstrained / min / preferred；type=none 移除}、layout_element {min_width, min_height, "
       "preferred_width, preferred_height, flexible_width, flexible_height, ignore_layout}、properties（同 unity_modify_objects）。"
       "op=wire：target（控件）、event（省略按控件：Button onClick、Toggle / Slider / Dropdown / ScrollRect onValueChanged、输入框 onEndEdit）、"
       "object + component（类型名，GameObject 表示对象本身）+ method（public void 方法）、argument（固定参数 int / float / string / bool / "
       "资产路径）；不给 argument 且方法参数类型和事件一致时把事件的值传过去（dynamic），否则调无参重载；clear=true 先清空已有的持久监听。"
       "op=import_tmp_essentials：导入 TextMeshPro 的 Essential Resources（不弹窗）。"
       "parent / objects / target / object 可写 $N 引用这一批里第 N 个（从 0 数）操作创建或改动的对象。"}

TOOLS = [
    _fn("unity_ui_edit", "编辑 uGUI（Canvas 界面）：一次传多个操作（ops 按顺序执行，整批是一步撤销；单个失败不影响其它，看 results 里的 error）。"
        "建 Canvas / EventSystem，用 Unity 菜单同款的默认控件加按钮、文字、图片、开关、滑条、下拉框、输入框、滚动视图，摆 RectTransform，"
        "加布局组 / ContentSizeFitter / LayoutElement，改文字、颜色、精灵、数值，把按钮等的 UnityEvent 连到组件的 public 方法（持久监听，"
        "保存在场景里）。做 UI 前先 run_skill('unity-ui')；改完用 unity_ui_inspect 看结构和实际矩形，unity_capture_view(source='camera') 看画面。"
        "要求工程装了 com.unity.ugui；TextMeshPro 没装或没导入 Essential Resources 时自动用旧版 Text 并在 notes 里说明。",
        {"ops": {"type": "array", "items": _OP, "description": "按顺序执行的操作列表"}}, ["ops"]),
    _fn("unity_ui_toolkit", "UI Toolkit（运行时 UIDocument）。action=create_document：在场景里建带 UIDocument 的对象，uxml 是 Assets/…/X.uxml"
        "（文件不存在会写一个最小模板；UXML / USS 内容自己用文件工具写），panel_settings 是 PanelSettings 资产路径（省略时用工程里第一个，"
        "没有就建 Assets/UI/PanelSettings.asset 并配默认运行时主题 .tss），可设 sort_order、parent、name，以及 scale_mode / "
        "reference_resolution / match / scale 等面板设置。action=panel_settings：改（或新建）PanelSettings。"
        "写完 UXML / USS 后用 unity_ui_inspect(action='validate') 查导入错误，(action='describe') 看实际布局。先 run_skill('unity-ui')。",
        {"action": {"type": "string", "enum": ["create_document", "panel_settings"]},
         "name": {"type": "string"}, "uxml": {"type": "string"}, "panel_settings": {"type": "string"},
         "parent": {"type": "string"}, "sort_order": {"type": "number", "description": "UIDocument 在同一面板里的顺序"},
         "scale_mode": {"type": "string", "enum": ["constant_pixel_size", "constant_physical_size", "scale_with_screen_size"]},
         "reference_resolution": {"type": "array", "items": {"type": "integer"}}, "match": {"type": "number"},
         "scale": {"type": "number"}, "panel_sort_order": {"type": "number"}, "theme": {"type": "string", "description": ".tss 主题资产路径"}},
        ["action"]),
    _fn("unity_ui_inspect", "只读查看 UI。action=describe：Canvas 的 uGUI 树（种类、文字、颜色、交互、事件监听、锚点 / pivot / 位置，"
        "以及解析后的矩形 rect=[x,y,w,h]，单位是根 Canvas 的参考像素、左上角原点）和 UIDocument 的可视树（类型、name、class、文字、"
        "绑定路径、worldBound 矩形），object 给 Canvas / UI 元素 / UIDocument 对象只看它，省略看场景里全部；compact=true（默认）"
        "不展开按钮、滑条等控件内部的子物体。另外检查缺 EventSystem、TMP 资源没导入等问题（warnings）。"
        "action=validate：paths 给 .uxml / .uss / .tss 文件或文件夹，强制重新导入并返回导入错误 / 警告、UXML 里的元素数和带名字的元素、"
        "引用的样式表和模板。",
        {"action": {"type": "string", "enum": ["describe", "validate"]}, "object": {"type": "string"},
         "depth": {"type": "integer", "description": "展开层数，默认 uGUI 8 / UI Toolkit 12"},
         "max_nodes": {"type": "integer", "description": "默认 300"}, "compact": {"type": "boolean"},
         "paths": {"type": "array", "items": {"type": "string"}}}),
]

READONLY = {"unity_ui_inspect"}
PARALLEL = {"unity_ui_inspect"}

