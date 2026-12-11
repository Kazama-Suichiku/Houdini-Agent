# Agent 能在 Unity 里做什么
<!-- related: unity, unity-safety, skills -->

连上 Unity 编辑器后，你可以用自然语言让 Agent 搭场景、加组件、导入模型、调灯光和后处理、用 Houdini 高度场建地形、做粒子和界面，甚至写 C# 脚本、进 Play 试玩和出包。

## 能做的事

| 类别 | 例子 |
|------|------|
| 场景与组件 | 列出、查看、创建（空物体、基本体、预制体实例）、修改和删除 GameObject；加删组件、改任意序列化属性；打开、新建和保存场景 |
| 导入 | 把 FBX、OBJ、贴图、音频等复制进工程并设置导入参数（缩放、轴向、提取材质、碰撞体、动画类型）；glTF、USD 需要工程装了对应的包 |
| 材质与着色器 | 查看材质的着色器和全部属性，新建和修改材质，按 Built-in / URP / HDRP 选对着色器；查着色器的属性、关键字和编译错误，查出物体为什么显示成粉色 |
| 灯光与烘焙 | 天空盒、环境光、雾、反射；LightingSettings；设置静态标记并烘焙光照贴图（显示进度）；反射探针和光照探针 |
| 后处理 | 在 URP / HDRP 里新建 Volume，加和改 Bloom、色调映射、调色、景深、暗角等覆盖 |
| 地形 | 新建地形，导入 Houdini 导出的高度图（RAW、R32、PNG），用遮罩图铺地形层，种树和草 |
| 粒子与特效 | 用预设（火、烟、火花、雨、雪、爆炸等）新建粒子系统，按模块改任意参数，模拟到某一时刻再截图；VFX Graph：从模板或现成 .vfx 建特效，改暴露属性、发事件 |
| 动画 | 搭 Animator 状态机（层、参数、状态、混合树、过渡）；设置模型的动画导入和片段切分；在编辑模式下用片段摆姿势预览 |
| Timeline | 新建和编辑 Timeline 的轨道、片段和绑定，定到某一时刻预览 |
| 界面 | uGUI：Canvas、按钮、文字、图片、滑条、输入框等控件，布局和锚点，按钮点击绑定到脚本方法；UI Toolkit：建 UIDocument 和 PanelSettings |
| 脚本与试玩 | 写 C# 脚本、编译并修好每个报错；进出 Play 模式，读控制台日志，截取游戏画面；查这个 Unity 版本里某个类或方法是否存在、是否过时；在编辑器里执行一段 C# |
| 构建 | 设置构建场景列表和 Player Settings，切换目标平台，构建播放器并报告耗时、大小和错误 |
| 看效果 | 截取场景视图或相机画面（可以把界面一起画进去）；可以在图上画米制网格、给物体标编号，方便说清「把 3 号挪到 x=5 米处」 |

## 怎么提要求

- 「在场景里摆一圈 12 根柱子，半径 8 米，截图看看」
- 「把这个 FBX 导进来，提取材质，生成碰撞体」
- 「这个物体为什么是粉色的？」
- 「烘焙一下光照，用预览质量」
- 「给角色做个 Animator：Idle、Walk、Run，按 Speed 参数切换」
- 「做一个主菜单：标题、开始游戏和退出两个按钮」
- 「写一个按 WASD 移动的脚本挂到 Player 上，进 Play 看看有没有报错」
- 「打一个 Windows 开发版的包」

## 附带的 Skill

Agent 做 Unity 任务前会先读插件自带的 Skill，按其中验证过的做法操作：

| Skill | 内容 |
|-------|------|
| `unity-editor-core` | 编辑器基础：选哪个工具、坐标系和单位、Houdini → Unity 轴向换算、撤销 |
| `unity-import` | 导入模型和贴图，包括 Houdini 导出的文件 |
| `unity-materials` | 按渲染管线写材质 |
| `unity-shaders` | 写和排查着色器、Shader Graph |
| `unity-lighting` | 灯光、烘焙、后处理 |
| `unity-terrain` | 用 Houdini 高度场建地形 |
| `unity-vfx` | 粒子系统和 VFX Graph |
| `unity-animation` | Animator 和动画片段 |
| `unity-timeline` | Timeline |
| `unity-ui` | uGUI 和 UI Toolkit |
| `unity-scripting` | C# 脚本 |
| `unity-build` | 构建播放器 |
| `unity-debug` | 报错、安全模式、许可证和崩溃排查 |

## 把 Houdini 的结果带到 Unity

1. 在 Houdini 里导出文件，例如让 Agent「把这个节点导出成 FBX」，或把高度场导出成 RAW 高度图和遮罩图。
2. 再让 Agent 把导出的文件导入 Unity，或用高度图建地形。

> [!NOTE]
> Unity 是左手坐标系、Y 轴朝上、单位米；Houdini 是右手坐标系、Y 轴朝上。导入时的轴向和缩放可以直接让 Agent 处理。

## 做不到的事

- **Shader Graph 和 VFX Graph 的节点图不能由 Agent 编辑**：Unity 没有公开的接口。Agent 可以读 Shader Graph 的属性、改 VFX Graph 的暴露属性、复制模板再改，节点结构需要你在 Graph 窗口里改。
- **依赖包的功能**：Timeline、uGUI、URP / HDRP 的 Volume 后处理、VFX Graph 需要工程装了对应的包。没装时工具会说明缺哪个包，Agent 只在你同意后才添加。内置渲染管线的 Post Processing Stack v2 不支持。
- VFX Graph 需要 URP 或 HDRP，在内置管线下用粒子系统代替。

## 下一步

动手之前先了解怎么撤销、Agent 会往工程里写什么，见 [Unity 中的撤销与安全限制](help:unity-safety)。
