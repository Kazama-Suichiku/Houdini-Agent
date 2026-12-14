# Agent 能在 Blender 里做什么
<!-- related: blender, blender-safety, skills -->

连上 Blender 后，你可以用自然语言让 Agent 搭场景、建模、搭 Geometry Nodes 和材质节点、展 UV 和烘焙贴图、做动画和绑定、渲染，以及在 Blender 和其它软件之间导入导出模型。

## 能做的事

| 类别 | 例子 |
|------|------|
| 查看场景 | 列出和查看场景、物体和各类数据块；读取材质、世界和节点组的完整节点图 |
| 创建物体 | 基本体（立方体、平面、网格、圆、UV 球、棱角球、柱体、锥体、圆环、猴头）、空物体、灯光、相机、曲线、文字 |
| 修改物体 | 移动、旋转、缩放、设父级、隐藏、移到别的集合；指定材质；加删修改器，包括 Geometry Nodes 修改器并设置它的输入 |
| 节点与建模 | 按 Skill 里的做法用 Python 搭 Geometry Nodes 和着色器节点树、建模 |
| UV 与烘焙 | 展 UV，把程序化材质烘焙成贴图 |
| 动画与绑定 | 关键帧动画、骨架、形态键 |
| 相机与灯光 | 布置和调整相机、灯光 |
| 导入导出 | 导入 .glb、.gltf、.fbx、.obj、.usd、.usda、.usdc、.usdz、.abc、.stl、.ply，并能导出成同样的格式；可以只导出选中的物体或导出整个场景，并设置导出选项 |
| 文件 | 打开、新建和保存 .blend |
| 看效果 | 截取 3D 视图或某个相机的画面，可以先让视图对准指定物体，用实体、材质预览或渲染着色方式；可以在图上画标注（见下文） |
| 渲染 | 用 Cycles、EEVEE 或 Workbench 渲染一帧，预览时用低采样快速出图 |
| Python | 在 Blender 里执行 Python；查当前安装的 Blender 版本里准确的 Python API |

## 用编号指代物体

截图时可以让 Agent 加上标注：每个物体旁有一个黄色编号，地面（Z=0）上画米制网格，红线是 X 轴，绿线是 Y 轴。之后可以直接说「把 3 号挪到 x=5 米处」「把 2 号和 7 号换成同一个材质」。

## 怎么提要求

| 想做的事 | 可以这样说 |
|---------|-----------|
| 散布 | 「用 Geometry Nodes 在这个平面上随机散布石头，截图看看」 |
| 烘焙 | 「把这个程序化材质烘焙成贴图，给 Unreal 用」 |
| Meshy 模型 | 「导入这个 Meshy 生成的 GLB，做一个转台渲染」 |
| 导出 | 「把选中的物体导出成 FBX，给 Unity 用」 |
| 检查 | 「这个场景里有哪些物体用了这个材质？」 |
| 渲染 | 「用 EEVEE 低采样渲一张预览」 |

## 附带的 Skill

Agent 做 Blender 任务前会先读插件自带的 Skill，按其中验证过的做法操作：

| Skill | 内容 |
|-------|------|
| `blender-editor-core` | 编辑器基础 |
| `blender-modeling` | 建模 |
| `blender-geometry-nodes` | Geometry Nodes |
| `blender-materials` | 材质 |
| `blender-uv-bake` | UV 与烘焙 |
| `blender-animation-rigging` | 动画与绑定 |
| `blender-render` | 渲染 |
| `blender-pipeline` | 导入导出流程：和 Houdini、Unreal、Unity、Meshy 之间交换模型 |

## 把 Houdini 的结果带到 Blender

1. 在 Houdini 里导出文件，例如让 Agent「把这个节点导出成 USD」。
2. 再让 Agent 把导出的文件导入 Blender。反过来从 Blender 导出给 Houdini、Unreal 或 Unity 也一样。

> [!NOTE]
> 不同软件的坐标轴和单位不一样，导入导出时的轴向和缩放可以直接交给 Agent 处理。

## 下一步

动手之前先了解怎么撤销、哪些操作会写文件，见 [Blender 中的撤销与安全限制](help:blender-safety)。
