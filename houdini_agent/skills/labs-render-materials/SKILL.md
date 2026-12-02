---
name: "labs-render-materials"
description: "SideFX Labs 渲染与材质工具集：quickmaterial（快速 PBR 材质）、labs_shader/labs_pbr（视口 PBR）、karma 渲染 LOP（缓存/wedge/TOPs）、ropkarma、rendergeo、flowmap SOP/VOP 族、motionvector_shader、karma_aovs_for_prman_denoiser、sketchfab/marmoset/goz 导出。做材质预设、视口着色、Karma 渲染缓存、流程图/运动矢量着色时先加载本 skill。"
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
---

# Labs 渲染与材质

## 命名与验证（通用规则）

- createNode 前必核对：读全量版本索引（本 skill 上
  `resource="@labs-nodes/references/NODES_HOUDINI_<ver>.md"`，ver = 22 / 21 / 20-5 / 20）
  或 `search_node_types(keyword="labs::")` 查会话内实际安装；多版本共存用全版本名

## 材质 / 着色器

- `labs::quickmaterial` — 快速 PBR 材质搭建（贴图 → Principled 一键）
- `labs::labs_shader` / `labs_pbr` — Labs 视口 PBR 着色器
- `labs::motionvector_shader` — 运动矢量着色
- `labs::flowmap_shader` + flowmap SOP 族（`flowmap` / `flowmap_guide` /
  `flowmap_obstacle` / `flowmap_visualize` / `flowmap_to_color` /
  `flowmap_distort` VOP）— 流场图工作流（水面/风场引导）
- `labs::material_to_override` — 材质转 override
- Karma AOV：`labs::karma_aovs_for_prman_denoiser`

## 渲染

- `labs::karma`（LOP）— Karma 渲染 + 缓存/wedge/TOPs 编排
- `labs::ropkarma`（TOP）— TOPs 版 Karma ROP
- `labs::rendergeo`（OBJ）— 缓存/合并几何的渲染辅助
- `labs::pyro_preview` — pyro 预览的 Mantra wrapper

## 互操作导出

- `labs::sketchfab` / `sketchfab_output` — 上传 Sketchfab
- `labs::marmoset_export` — Marmoset Toolbag mview
- `labs::goz_import` / `goz_export` — ZBrush 往返
- `labs::fbx_archive_import` — FBX 作为 archive 导入（类似 Alembic Archive）
- `labs::pcg_export` — 点云 → Unreal PCG CSV

## ML / CV 合成数据族

`labs::ml_cv_*`：directory import/variants、dome camera、keypoint/label
metadata、COCO promotion、ROP synthetic data、texture mask、vector data、
keypoint visualize——合成数据集生成任务时检索 `ml_cv` 前缀。

## 协作

- Karma/USD 核心：run_skill("solaris-usd")。烘焙贴图：run_skill("labs-uv-texturing")。
- 游戏引擎导出（FBX/GLB/VAT）：run_skill("game-engine-export")、run_skill("labs-geometry-fx")。
