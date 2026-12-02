---
name: "labs-tops-pipeline"
description: "SideFX Labs TOPs/PDG 流水线工具集：labs::filecache/topfilecache/filecachefilter/filecachepartitioner（分布式文件缓存）、archive_project（工程归档）、concatenate_text、data_diff、cut_geometry_to_partitions、extract_image_metadata、filter_by_value、generate_from_imageplanes、ZibraVDB 压缩体积族。做批量处理图、 wedging、文件缓存分区、工程打包时先加载本 skill。"
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
---

# Labs TOPs / 流水线

## 命名与验证（通用规则）

- createNode 前必核对：读全量版本索引（本 skill 上
  `resource="@labs-nodes/references/NODES_HOUDINI_<ver>.md"`，ver = 22 / 21 / 20-5 / 20）
  或 `search_node_types(keyword="labs::")` 查会话内实际安装；多版本共存用全版本名

## 文件缓存族（TOPs）

- `labs::filecache`（SOP）/ `labs::topfilecache`（TOP 版）— 文件缓存
- `labs::filecachefilter` — 缓存过滤
- `labs::filecachepartitioner` — 缓存分区（大批量切分）

## 工程与批处理

- `labs::archive_project` — 收集归档当前 HIP 依赖
- `labs::concatenate_text` — 文本拼接
- `labs::data_diff` — 数据 diff
- `labs::cut_geometry_to_partitions` — 几何切分区
- `labs::extract_image_metadata` — 抽取图像元数据
- `labs::filter_by_value` — 按值过滤
- `labs::generate_from_imageplanes` — 从图像平面生成

## ZibraVDB 压缩体积

- `labs::zibravdb_filecache` / `zibravdb_decompress`（SOP）/
  `zibravdb_compress`（ROP）/ `labs::rop_zibravdb_compress`（SOP）— .cvdb 压缩体积序列
  （ZibraVDB Import LOP：较新 Labs 构建才有，21.0.440 自带 Labs 未含，先 search_node_types 确认）
  （大体积缓存大幅省盘）

## 协作

- TOPs/PDG 核心（wedge/依赖/调度）：run_skill("tops-pdg")。
- 渲染编排：run_skill("labs-render-materials") 的 karma/ropkarma。
