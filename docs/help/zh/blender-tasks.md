# Agent 能在 Blender 里做什么
<!-- related: blender, blender-safety, skills -->

连上 Blender 后，你可以用自然语言让 Agent 搭场景、建模、搭 Geometry Nodes 和材质节点、展 UV 和烘焙贴图、做动画和绑定、渲染，以及在 Blender 和其它软件之间导入导出模型。

## 能做的事

| 类别 | 例子 |
|------|------|
| 查看场景 | 列出和查看场景、物体和各类数据块 |
| 创建物体 | 基本体（立方体、平面、网格、圆、UV 球、棱角球、柱体、锥体、圆环、猴头）、空物体、灯光、相机、曲线、文字 |
| 修改物体 | 移动、旋转、缩放、设父级、隐藏、移到别的集合；指定材质；加删修改器，包括 Geometry Nodes 修改器并设置它的输入 |
| 节点图 | 查看和修改材质、世界、Geometry Nodes 和合成器的节点图：加删节点、改设置和输入值、连线断线、给节点组加删输入输出、自动排版。一次修改里的多个步骤要么全部生效，要么出错时一步都不改，并告诉你是哪一步出错 |
| 建模 | 按 Skill 里的做法用 Python 建模 |
| UV 与烘焙 | 展 UV；用 Cycles 把材质烘焙成贴图：基础色、金属度、粗糙度、法线、自发光、透明度、AO、完整光照等，也能从高模烘到低模。贴图保存成文件，并另建一个用这些贴图的材质。大贴图可以放到后台烘焙，烘焙期间 Blender 照常可用 |
| 动画与绑定 | 给物体、骨骼、灯光和相机参数、形态键、材质参数打关键帧，删关键帧，设插值和循环，设帧范围和帧率；读出已有动画的曲线和关键帧。骨架、约束和形态键用 Python 处理 |
| 相机与灯光 | 布置和调整相机、灯光 |
| 导入导出 | 导入 .glb、.gltf、.fbx、.obj、.usd、.usda、.usdc、.usdz、.abc、.stl、.ply，并能导出成同样的格式；可以只导出选中的物体或导出整个场景，并设置导出选项 |
| 文件 | 打开、新建和保存 .blend |
| 和 Houdini 互传 | Houdini 也连着时，一句话把 Houdini 节点的模型搬进 Blender，或把 Blender 物体搬进 Houdini，坐标轴和单位自动换算 |
| 检查几何节点结果 | 读修改器和几何节点算完之后的结果：点面数、属性、实例数，以及某个属性的取值范围；几何节点报的错误和警告会直接告诉 Agent |
| 看效果 | 截取 3D 视图或某个相机的画面，可以先让视图对准指定物体，用实体、材质预览或渲染着色方式；可以在图上画标注（见下文） |
| 渲染 | 用 Cycles、EEVEE 或 Workbench 渲染一帧，预览时用低采样快速出图。成品、动画序列和多个机位可以放到后台渲染，见下文 |
| 检查点 | 每轮对话第一次改场景前自动存一份整个场景，改坏了可以回到之前的状态，见 [Blender 中的撤销与安全限制](help:blender-safety) |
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
| 后台渲染 | 「在后台用 Cycles 把 1 到 120 帧渲成序列，两个相机各一套」 |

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

## 在 Houdini 和 Blender 之间搬模型

Houdini 和 Blender 都连着时，直接说要搬什么，例如「把 Houdini 里 /obj/rock 的结果放进 Blender」或「把 Blender 里选中的石头送到 Houdini」。Agent 会在一边导出、在另一边导入，不用你手动找文件。

| 方向 | 格式 | 适合 |
|------|------|------|
| Houdini → Blender | GLB（默认） | 静态模型，带 UV、法线、材质和贴图 |
| | FBX | 带骨骼和蒙皮的角色 |
| | Alembic | 动画缓存，可以指定帧范围 |
| | USD | Solaris（LOP）里的舞台 |
| Blender → Houdini | GLB（默认）、Alembic、USD | 在 Houdini 的 /obj 下新建一个几何节点读进来，是可以直接编辑的多边形 |

Houdini 是 Y 轴朝上，Blender 是 Z 轴朝上，两边单位都是米，搬过去后位置和大小都会自动换算对。中间文件保存在 Houdini Agent 的缓存文件夹里，也可以让 Agent 存到你指定的文件夹。

## 送到 Unreal、Unity，取 Meshy 模型

Unreal 或 Unity 也连着时，可以说「把这把椅子送到 UE 的 /Game/Props」或「把选中的物体导进 Unity」。Agent 会用验证过的 FBX 设置从 Blender 导出，再在引擎里导入，轴向、单位和缩放都会换算好：

- Unreal：Z 轴朝上，单位厘米，位置和大小和 Blender 里一致。
- Unity：Y 轴朝上，单位米，缩放为 1，没有多余的旋转。带骨架的模型，骨架根节点在 Unity 里会有 X 轴 -90° 的旋转，这是 Unity 的常见情况，不影响显示和动画。

在 Unity 和 Unreal 里导入同样需要你确认（开着「执行前确认」时）。你 Meshy 资产库里的模型也可以直接放进 Blender，例如「把我 Meshy 里那个木箱放进 Blender」。

## 下一步

动手之前先了解怎么撤销、哪些操作会写文件，见 [Blender 中的撤销与安全限制](help:blender-safety)。

## 后台渲染和烘焙

成品渲染、动画序列、多个机位和大贴图烘焙可以放到后台：Agent 先把当前场景存一份副本，交给另一个在后台运行的 Blender 处理，你开着的 Blender 照常可用，之后的改动不影响这次任务。

- 完成后 Agent 会收到通知，告诉你输出文件在哪。烘焙完成时，会在你开着的 Blender 里建好用这些贴图的材质。
- 渲染默认输出到 .blend 旁的 `renders` 文件夹，烘焙贴图默认输出到 `textures` 文件夹；序列按「相机名_帧号」命名。
- 想中途停下，直接告诉 Agent。
- 后台 Blender 会使用你的 Blender 偏好设置（例如 GPU 渲染设备），但不会加载你 `scripts/startup` 里的启动脚本。
