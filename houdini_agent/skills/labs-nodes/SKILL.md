---
name: labs-nodes
description: "SideFX Labs 全量节点索引库（按 Houdini 版本）：references/ 存有 20/20.5/21/22 各版本的完整官方节点清单（内部全名+Label+描述）。当你需要确认某个 labs 节点的精确内部名/版本号、或按关键词全量搜索 Labs 是否有某功能时，读本 skill 的对应版本索引。功能领域的具体用法见各功能 skill（labs-uv-texturing / labs-geometry-fx / labs-terrain-biome / labs-photogrammetry / labs-render-materials / labs-tops-pipeline）。"
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.1"
compatibility: Labs ships with Houdini installs / Houdini Launcher / GitHub (sidefx-labs repo). Version-specific full node catalogs in references/ (NODES_HOUDINI_20.md, NODES_HOUDINI_20-5.md, NODES_HOUDINI_21.md, NODES_HOUDINI_22.md) — read the one matching the user's Houdini version.
---

# Labs 全量节点索引库

## 何时读本 skill

- 需要**精确内部名/版本号**做 createNode（功能 skill 的精选目录给了方向，
  这里的全量索引给最终确认）
- **按关键词全量搜索**：不确定 Labs 是否有某功能时，读对应版本索引按
  Ctrl+F 逻辑扫（或 `search_node_types(keyword="labs::")` 查会话内实际安装）
- 功能 skill 的目录没有覆盖到的长尾节点

## 版本索引表

| File | Target |
|---|---|
| `references/NODES_HOUDINI_22.md` | Houdini 22.0 |
| `references/NODES_HOUDINI_21.md` | Houdini 21.0 / 21.5（21.5 无独立 Labs 文档，21.0 适用） |
| `references/NODES_HOUDINI_20-5.md` | Houdini 20.5 |
| `references/NODES_HOUDINI_20.md` | Houdini 20.0 |

读取方式：在本 skill 或任何 labs 功能 skill 上
`resource="references/NODES_HOUDINI_<ver>.md"`。每行格式：
`| labs::内部名（带版本） | Label | 官方一句话描述 |`。

## 命名与版本规则（createNode 前必读）

- 内部名形态 `labs::<name>::<major.minor>`；URL 形态
  `nodes/sop/labs--<name>-<major.minor>.html`。
- 裸名 `labs::<name>` 可能按定义规则解析成功，但多版本共存时**必须用全版本名**。
- `search_node_types("labs::")` 列出会话内实际安装的——**先查再建，不凭记忆猜**。
- 同类型多定义冲突：`definition.setIsPreferred(True)` 强制（见 run_skill("hda-authoring")）。

## 功能 skill 地图（按任务意图选）

| 任务领域 | Skill |
|---|---|
| UV 展开 / 贴图烘焙 / 法线图 | `run_skill("labs-uv-texturing")` |
| 硬表面切割 / 网格修复 / 程序化做旧 / 变形 FX / 引擎点缓存 | `run_skill("labs-geometry-fx")` |
| Biome 植被 / 道路 / 真实地形 / OSM / 寻路 | `run_skill("labs-terrain-biome")` |
| 照片重建 3D / 去光照 | `run_skill("labs-photogrammetry")` |
| 材质 / Karma 渲染 / flowmap / 合成数据 | `run_skill("labs-render-materials")` |
| TOPs 文件缓存 / 工程归档 / ZibraVDB | `run_skill("labs-tops-pipeline")` |

## 安装 / 更新

- Houdini Launcher（按版本安装）最简单；GitHub `sidefx-labs` 仓库
  Stable/Development 日更；工作室 package 部署见仓库文档。
- 会话内验证安装：`search_node_types(keyword="labs::")`。
