---
name: "labs-photogrammetry"
description: "SideFX Labs 摄影测量/现实捕捉工具集：av_photogrammetry 一键 Alicevision 全流程、av_initialize/structure_from_motion/analyze_images/depth_map/meshing/texturing 分步执行、delight（去光照/去阴影）。从照片序列重建 3D 模型、处理扫描贴图去光照时先加载本 skill。"
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
---

# Labs 摄影测量（Alicevision）

## 命名与验证（通用规则）

- createNode 前必核对：读全量版本索引（本 skill 上
  `resource="@labs-nodes/references/NODES_HOUDINI_<ver>.md"`，ver = 22 / 21 / 20-5 / 20）
  或 `search_node_types(keyword="labs::")` 查会话内实际安装；多版本共存用全版本名
  （av 族常是 `labs::av_meshing::7.0` 这种带大版本号的形态）。

## 一键全流程

- `labs::av_photogrammetry` — 完整 Alicevision 管线 wrapper（照片序列进、
  带贴图模型出）。快速出结果先用它；需要中间产物/调参再拆分步节点。

## 分步节点（需要中间检查/并行/调参时）

管线顺序：
1. `labs::av_initialize` — 配置要处理的图像集
2. `labs::av_structure_from_motion` — 特征点检测 + 相机标定（SfM）
3. `labs::av_analyze_images` — 候选图像对的全部特征匹配
4. `labs::av_depth_map` — 从相机取每像素深度
5. `labs::av_meshing` — 生成稠密几何表面
6. `labs::av_texturing` — 对生成网格贴图

## 去光照 / 贴图清洗

- `labs::delight` — 去除摄影测量贴图里烘焙进去的光照/阴影（PBR 化前的关键步）
- Delight GSplats（Gaussian Splats 版去光照）为 Houdini 22 Labs 节点，H21 无

## 实务提示

- 照片要求：同一物体多角度、重叠度高、光照均匀（最好阴天/散射光）、
  避免反光/透明/运动模糊。
- 重建后的 UV/贴图处理 → run_skill("labs-uv-texturing")；去光照后重打 PBR → 
  `meshy_retexture` 或 quickmaterial（run_skill("labs-render-materials")）。
