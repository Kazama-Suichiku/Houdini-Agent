---
name: "labs-uv-texturing"
description: "SideFX Labs UV 展开与贴图烘焙工具集：autouv 自动 UV、remove_uv_distortion、simple_baker/maps_baker（曲率/AO/位置烘焙）、impostor_texture、export_uv_wireframe、normal_map 系列（COP2）。做 UV 展开、UV 失真修复、贴图烘焙（AO/曲率/法线/位置）、为外部 DCC 出 UV 线框图时先加载本 skill——Labs 很可能已有现成节点。"
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
---

# Labs UV 与贴图烘焙

## 命名与验证（通用规则，先做这个）

- Labs 内部名形态：`labs::<name>::<major.minor>`。**createNode 前必须核对**：
  1. 读全量版本索引（本 skill 上 `resource="@labs-nodes/references/NODES_HOUDINI_<ver>.md"`，
     ver = 用户 Houdini 版本：22 / 21 / 20-5 / 20）
  2. 或 `search_node_types(keyword="labs::")` 查会话内实际安装
- 多版本共存时用**全版本名**（`labs::autouv::1.0` 而非裸 `labs::autouv`）。

## UV 展开 / 失真处理

- `labs::autouv` — 多算法自动 UV（首选起点）
- `labs::remove_uv_distortion` — 插缝降失真
- `labs::calculate_uv_distortion` — 量化 UV 失真（验收用）
- `labs::merge_small_islands` — 小 UV 岛并入邻岛（提升贴图利用率）
- `labs::export_uv_wireframe` — UV 线框图导出（外部 DCC 绘制贴图用）
- `labs::inside_face_uvs` — Voronoi 破碎内面 UV
- `labs::automatic_trim_texture` — trim sheet 贴图自动化
- `labs::polywire_uv` — polywire 的 UV

## 贴图烘焙

- `labs::simple_baker` / `labs::maps_baker` — SOP 烘焙（curvature/AO/position，
  hi→lo 近交互式； AO/曲率遮罩做旧先想到这两个）
- `labs::impostor_texture`（ROP）+ `labs::impostor_camera_rig`（OBJ）— impostor 贴图集（远景代理）
- `labs::attribute_import` — 几何属性经 UV 转图片（属性→贴图通道）
- `labs::color_blend` — 网格间颜色属性混合

## 法线贴图族（COP2）

`labs::normal_map`（灰度→法线）、`normal_combine`、`normal_invert`、
`normal_rotate`、`normal_levels`、`normal_normalize`——在 /img 上下文用
（COP2 命名历史：新版叫 Copernicus，见 run_skill("copernicus")）。

## 协作

- 光照去除（摄影测量贴图）：`labs::delight` 在 run_skill("labs-photogrammetry")。
- 材质着色器（quickmaterial/labs_shader）：run_skill("labs-render-materials")。
