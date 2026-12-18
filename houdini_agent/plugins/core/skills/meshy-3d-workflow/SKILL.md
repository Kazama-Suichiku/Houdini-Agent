---
name: meshy-3d-workflow
description: "Meshy AI 3D 生成全链路：文生图/图生图概念 → 图生 3D/文生 3D/多图生 3D → 重拓扑/重贴图 → 自动绑定 → 动作库动画 → 导入 Houdini 场景 / GLB 导出。含两步生成流（preview→refine）、Smart Topology 低模路径、credit 成本决策、视觉挑选策略与失败重试话术。任何生成 3D 资产/角色/道具/贴图/动画类任务先加载本 skill。"
metadata:
  version_houdini: "20+"
---

# Meshy 3D 生成工作流

## 心法（先读这个）

0. **先加载工具**：Meshy 工具默认不在工具列表里（按需加载省 token）。开工前调用
   `tool_search(query="select:meshy_text_to_image,meshy_image_to_3d,meshy_task_status,meshy_balance,import_3d_asset")`；
   用到绑定/动画/重拓扑/重贴图时再加载 `meshy_rig,meshy_search_animations,meshy_animate,import_rigged_character,meshy_remesh,meshy_retexture,meshy_image_to_image,meshy_multi_image_to_3d,export_node_to_glb`。

1. **Agent 全权决策，不问用户挑图**。概念图多张并行生成后**你自己看、自己挑**——
   Never ask the user to pick. 用户要的是结果，不是画廊。
2. **无确认门**：Meshy 工具不弹确认卡，直接执行。每个工具结果都会标注 credit
   消耗——大额支出（如 4K/Ultra/批量×4）前先 `meshy_balance` 确认余额够。
3. **Text→3D 没有直接工具**：走 `meshy_text_to_image`（并行多张）→ 你挑最好的
   → `meshy_image_to_3d(image="<本地路径>")` → `import_3d_asset`。

## 资产库（先复用，再生成）

账号下所有 Meshy 生成结果（3D 模型和图片）都在本地资产库索引里：后台每 30 分钟同步一次，只下载缩略图和
生成的图片；模型用到时才下载。

- **生成前先搜**：`meshy_library_search(query, kind="3d"|"image"|...)`。用户要的东西可能生成过，复用不花 credits。
  "上次那个宝箱""昨天生成的树"类指代也从这里找。
- **看图挑选**：`meshy_library_view(ids=[...])`——详细信息 + 缩略图（最多 8 个），自己看图判断能不能用。
- **拉下来用**：`meshy_library_fetch(id, formats=[...], dest_dir=?)`——下载模型（+PBR 贴图），返回本地路径：
  - Houdini：`import_3d_asset(model_path, texture_dir)`；返回里有 fbx（T3 四边面）就用 fbx，glb 是三角化的
  - UE：`ue_import_files(files=[fbx 或 glb])`（UE 推荐 fbx）
  - Blender / 其它软件 / 交给用户：`dest_dir` 复制到指定目录（含 textures/）
- **复用为输入**：本地路径可直接当 `meshy_retexture` / `meshy_remesh` / `meshy_rig` 的 `model_path`；
  图片资产（view 里有本地路径）可当 `meshy_image_to_3d` 的 `image`。
- **云端只保留 3 天**：标「云端已过期」且本地没有的只能看图——要用就按它的提示词 / 图片重新生成。
  同步时会把 48 小时内就要过期的模型先下载到本地。
- 用户刚在 Meshy 网页上生成、或搜不到刚做的东西：`meshy_library_sync()`。
- id 是完整 UUID，前几位经常相同，引用时用完整 id。

## 主工作流（文生 3D 资产）

```
meshy_text_to_image(prompt, count=2~4)     # 概念图并行生成
  → 结果图以视觉回注给你（非视觉模型则给本地路径列表）
  → 你看图挑最贴合的
meshy_image_to_3d(image="<本地路径>", count=1)
  → meshy_task_status 轮询到 SUCCEEDED（后台任务完成会自动投递，不必死轮询）
import_3d_asset(...)                        # 导入 /obj 下 geo 节点
```

### 几何模型（默认 Meshy T3）

`meshy_image_to_3d` 默认用 **Meshy T3**（`meshy-t3-preview`）：直接出干净的四边面网格，面数 100–15000 个四边面
（默认 7500），便于编辑、细分、绑定。**不要传 `ai_model`**，除非：
- 用户明确点名某个模型 → 用它；
- 用户要高模 / 影视级 / 最大细节 → `ai_model="latest"`（Meshy 7.5），需要时加 `geometry_resolution="2k"|"4k"`
  （只传 `geometry_resolution` 也会自动换成 latest）。

T3 的几条限制：
- 四边面只保存在 fbx 里，glb 会拆成三角面。结果里会同时给 glb 和 fbx，要四边面就导入 fbx。
- 要三角面传 `topology="triangle"`（面数 100–30000）。
- 贴图别用 `meshy-n1`，它贴不了四边面。用默认贴图模型或 `meshy-7` / `meshy-6-lite`。
- T3 的结果不能再拿去 `meshy_remesh`。要改面数就重新生成，并传 `target_polycount`。
- 只吃一张图：多视角照片走 `meshy_multi_image_to_3d`（标准模型）。

### 质量选项（按需上参数）

| 需求 | 参数 |
|------|------|
| 一般资产（默认） | 什么都不传：Meshy T3 四边面 |
| 指定面数预算 | `target_polycount=3000`（T3 四边面上限 15000） |
| 高模 / 影视级细节 | `ai_model="latest"` + `geometry_resolution="4k"`（费 credits） |
| 三角面游戏低模 | `ai_model="meshy-t2.5"` + `target_polycount=8000`（100–30000） |
| 四足/角色绑定预处理 | `pose_mode="a-pose"` |
| 只要白模 | `should_texture=false` |
| PBR 材质 | `enable_pbr=true`（metallic/roughness/normal） |
| 贴图风格指导 | `texture_prompt="手绘低饱和风"` 或 `texture_image_url` |

### 两步流（文生 3D 的 preview→refine）

对形状不确定时用两步：`create preview`（白模，便宜）→ 满意后
`create refine`（上色，`preview_task_id` 传入；可选 `texture_prompt`/
`texture_image_url`/`texture_resolution` 2k/4k/8k、`ai_model="meshy-n1"`
参考图贴图）。省 credits 的做法：先用 preview 验形，再 refine。

### 多视角照片 → 3D（实物/扫描件更准）

用户给同一物体 1–4 个角度的照片时，走 multi-image（几何显著更准）：
`meshy_multi_image_to_3d(image_urls=[...])`。用户只给一张但强调"实物还原"
时，主动要求补拍背面/侧面。

## 变体与改造

- **变体**：`meshy_image_to_3d(count=2~4)` 并行多个 3D 变体，逐个看 thumbnail 挑。
- **改图**：`meshy_image_to_image(prompt, reference_images=[...])`——先改图再转 3D
  （"颜色不对"类反馈的正确路径），改完自己判断，不满意换提示词重试。
- **重贴图**：`meshy_retexture(model_url 或 task, text_style_prompt/image_style_url)`——
  场景已有模型换风格；`enable_original_uv=true` 保留原 UV。
- **重拓扑**：`meshy_remesh(topology="quad", target_polycount=...)`——影视 quad /
  游戏低模。

## 角色动画链

```
meshy_rig(input_task_id=...)      # 人形自动绑定（双足、带贴图、脸朝 +Z、≤30 万面）
  → rig 成功自带 walk/run 基础动画
meshy_search_animations(keyword)  # 本地动作库检索（不走网络，先查再选 action_id）
meshy_animate(rig_task_id, action_id)   # 每次一个动作
import_rigged_character(...)      # 带骨骼导入，建 subnet
```
约束：非人形（四足/机械）rig 会失败——直接告知用户不支持，别重试。

## 后台任务与台账

- 3D 生成是异步的：提交后**不需要死轮询** `meshy_task_status`——后台任务完成会
  自动投递结果。要进度快照时查一次即可。
- 后台任务记录：`cache/meshy/index.json`（本 app 发起过的任务与进度）；找以前的资产用资产库工具。
- 批量任务在 app 后台并行（≤4），结果自动投递；本轮结束前若仍在跑，会转入后台
  并在完成时通知。
- **多个互不依赖的生成在同一轮里一起发**：例如一套家具的椅子、桌子、灯各一张图转 3D，
  在同一条回复里发三个 `meshy_image_to_3d` 调用，它们会同时提交（同轮最多 4 个调用同时跑，
  多出的排队）。有依赖的（绑定要等 3D 完成、套动作要等绑定）才分轮按顺序调。

## 失败与重试

- FAILED + "could not be processed"：**内容审核拒绝**——最常见是提示词含
  受版权保护的角色/品牌/名人名。改用通用描述重试，**不要原样重试**。
- 图片转 3D 形状走样：换更干净的图（纯色背景、单一主体）。
- 余额不足：`meshy_balance` 确认，告知用户充值或降配（standard 而非 4k、
  count=1 而非 4、preview+refine 代替直接 refine）。

## 导入与导出

- `import_3d_asset`：导入生成结果（自动建 geo 节点，可选父节点/命名）。
- `import_rigged_character`：带骨骼角色（建 subnet，动画随骨骼进来）。
- `export_node_to_glb`：场景节点导出 GLB——可用于再喂给 retexture/remesh，
  或交付游戏引擎。
