---
name: "labs-geometry-fx"
description: "SideFX Labs 几何处理与 FX 工具集：boxcutter/polyslice 硬表面切割、fast_remesh/quadrangulate/repair 网格修复重建、connectivity_and_segmentation 分段、edge_damage 做旧、align_and_distribute 排布、rbd_edge_strip/destruction_cleanup 破坏收尾、simple_rope_wrap/sine_wave/path_deform 变形、make_loop 循环动画、procedural_smoke 免模拟烟雾、vertex_animation_textures/Niagara 点缓存。硬表面建模、网格清理、程序化损伤、变形 FX、引擎点缓存任务先加载本 skill。"
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
---

# Labs 几何处理与 FX

## 命名与验证（通用规则）

- createNode 前必核对：读全量版本索引（本 skill 上
  `resource="@labs-nodes/references/NODES_HOUDINI_<ver>.md"`，ver = 22 / 21 / 20-5 / 20）
  或 `search_node_types(keyword="labs::")` 查会话内实际安装；多版本共存用全版本名
  （`labs::boxcutter::1.0`）。

## 硬表面建模 / 切割

- `labs::boxcutter` — 视口交互式布尔开洞（硬表面首选）
- `labs::polyslice` / `labs::box_clip` — 切片/盒裁剪（Cut Hole 开洞为 Houdini 22 Labs 节点）
- PolyScalpel（次级输入切新边/点到主输入）— 较新 Labs 构建才有，21.0.440 自带 Labs 未含，先 search_node_types 确认
- `labs::mesh_tiler` — 平面几何做成可平铺
- `labs::scifi_panels` — 科幻面板程序化生成

## 网格修复 / 拓扑

- `labs::fast_remesh` — 分区并行 remesh（快）
- `labs::quadrangulate` — 三角→四边主导
- `labs::repair` — 快速网格修复
- `labs::delete_small_parts` — 按尺寸删小碎片
- `labs::connectivity_and_segmentation` — 连通性/UV 岛/近邻聚类分段（compile 友好）
- `labs::cluster_refine` — cluster 影响传播
- `labs::calculate_thickness` — 内向射线测厚
- `labs::multi_bounding_box` / `fast_gaussian_curvature` / `measure_curvature` /
  `physical_ambient_occlusion`（AO+脏迹+峰谷）— 几何分析族
- `labs::dissolve_flat_edges` / `edge_smooth` / `mesh_sharpen`（Radial Sort 为较新 Labs 构建节点，21.0.440 自带 Labs 未含，先 search_node_types 确认）

## 程序化做旧 / 选择

- `labs::edge_damage` — 边缘程序化磨损/战损
- `labs::random_selection` / `group_by_attribute` / `group_by_measure` /
  `min_max_average`（一次多指标分析）

## 排布 / 生成器

- `labs::align_and_distribute` — 按 bbox/名字/连通性线性/网格排布
- 生成器族：`cylinder_generator`（带 UV 管）、`disc_generator`、`capsule`、
  `quad_sphere_generator`、`hexagon_grid`、`simple_shapes`、
  `chaotic_shapes`、`mandelbulb_generator`、`lot_subdivision`、
  `building_generator`(+`_utility`/`building_from_patterns`)、`osm_buildings`、
  `lightning`、`quick_basic_tree`、`curve_branches`（可链递归生长）

## FX / 变形 / 动画

- `labs::simple_retime` — ramp 驱动 retime
- `labs::simple_rope_wrap` — 橡皮筋绳套
- `labs::path_deform` / `sine_wave` / `polydeform`（source→target 扭曲）/
  `decal_projector` / `post_anim_deform`（对变形几何做建模修改）
- `labs::make_loop` / `loop_volume` — 无缝循环（网格/体积）
- `labs::2d_wavefunctioncollapse`（solver）— pattern-learning 布局生成
- `labs::procedural_smoke` — 免模拟动画烟雾体积
- `labs::physics_painter` / `pick_and_place` — 交互放置
- `labs::destruction_cleanup` — RBD 结果→可导出
- `labs::rbd_edge_strip` — 断裂缝 polystrips（引擎用）
- `labs::rbd_to_fbx` — RBD 模拟→骨骼 FBX
- `labs::cook_with_timeout` — 限时 cook 护栏

## 游戏引擎互交（点缓存/ VAT）

- `labs::vertex_animation_textures` — VAT 导出
- `labs::niagara` — Unreal Niagara 点缓存
- `labs::skinning_converter` — 变形序列→骨骼蒙皮
- `labs::instance_attributes` / `name_from_capture_weight`

## 协作

- UV/烘焙：run_skill("labs-uv-texturing")。地形类：run_skill("labs-terrain-biome")。
- 摄影测量：run_skill("labs-photogrammetry")。渲染材质：run_skill("labs-render-materials")。
- TOPs 文件缓存：run_skill("labs-tops-pipeline")。
