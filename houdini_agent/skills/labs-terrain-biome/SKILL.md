---
name: "labs-terrain-biome"
description: "SideFX Labs 地形与 Biome 生态工具集：Biome 工具链（biome_define/plant_scatter 环境驱动植被散布）、road_generator（曲线/OSM 生成道路）、map_tiles（真实高程+卫星图转地形）、osm_import、pathfinding_global（代价场寻路）、settlement_connections、dirtskirt（引擎接地裙边）。做道路、植被生态分布、真实世界地形、POI 连线时先加载本 skill——与 heightfield 核心（run_skill('terrain-heightfield')）配合使用。"
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
---

# Labs 地形与 Biome 生态

## 命名与验证（通用规则）

- createNode 前必核对：读全量版本索引（本 skill 上
  `resource="@labs-nodes/references/NODES_HOUDINI_<ver>.md"`，ver = 22 / 21 / 20-5 / 20）
  或 `search_node_types(keyword="labs::")` 查会话内实际安装；多版本共存用全版本名

## Biome 工具链（HF 环境驱动植被散布）

工作流：`biome_define`（定义生态区）→ `biome_region_assign`（划定区域）→
`biome_plant_define`（定义植物属性）→ `biome_plant_scatter`（按环境条件
往 HF 上散布植物点）→ `biome_attributes_evolve`（演化更真实）→
`biome_attributes_to_terrain`（属性落回地形）。

- `labs::biome_define` / `biome_configure` / `biome_configure_multibiomes`
- `labs::biome_region_assign` / `biome_curve_label`（曲线打区域标签）
- `labs::biome_plant_define` / `biome_plant_scatter` / `biome_plant_scatter_import`（SOP→LOP）
- `labs::biome_definitions_file` / `biome_plant_definitions_file`（磁盘读写定义）

## 道路 / 基础设施

- `labs::road_generator` — 从曲线或 OpenStreetMap 数据生成道路
- `labs::osm_import` / `osm_filter` — OpenStreetMap 数据摄取与过滤
- `labs::settlement_connections` — 按 angle/distance 连接兴趣点
- `labs::pathfinding_global` — 代价/避让属性驱动的跨地形寻路

## 真实世界地形

- `labs::map_tiles` — 真实高程 + 卫星影像 → terrain（做真实地点首选）
- `labs::hf_combine_masks` / `hf_insert_mask` — HF mask 辅助
- `labs::calculate_slope` — 坡度计算
- `labs::dirtskirt` — 地面裙边（引擎导入时融合地面）

## 与 heightfield 核心的协作

HF 基础操作（heightfield_convert/erode/maskbyocclusion 等）见
run_skill("terrain-heightfield")；本 skill 是 Labs 的生态增强层。
引擎导出（含 dirtskirt 的 HF → game）见 run_skill("game-engine-export")。
