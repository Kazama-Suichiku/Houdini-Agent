# Agent 能在 Unreal 里做什么
<!-- related: unreal, unreal-safety, skills -->

连上 Unreal 编辑器后，你可以用自然语言让 Agent 摆放和修改 actor、导入资产、编辑材质和蓝图节点图、处理地形和 PCG，甚至新建并编译 C++ 类。

## 能做的事

| 类别 | 例子 |
|------|------|
| 场景与资产 | 列出、查看、生成、修改、选中和删除 actor；查看资产；打开和保存关卡 |
| 导入 | 导入 FBX、OBJ、glTF 和贴图 |
| 看效果 | 截取视口画面让 Agent 看到结果；截图在后台离屏渲染，不改动你的视口 |
| 材质 | 查看和编辑材质、材质函数节点图，改完自动重新编译并报告着色器错误 |
| 蓝图 | 查看和编辑蓝图节点图（变量、事件、函数调用、分支、连线等），改完自动编译并报告错误 |
| 游戏界面（UMG） | 新建和编辑控件蓝图：HUD、主菜单、暂停菜单、血条等；加控件、摆位置（锚点、边距、对齐）、改文字颜色字体图片、给按钮绑定点击逻辑，改完渲染一张界面截图确认效果 |
| 关卡与世界 | 地形和绘制层、PCG、World Partition、Level Instance、Sequencer、Niagara |
| C++ | 新建 C++ 类并编译；只改了 `.cpp` 时用 Live Coding 热补丁，编辑器不用重启 |
| UE 插件 | 启用或禁用 UE 插件，并重开编辑器 |
| Python | 在编辑器里执行 Python |

## 怎么提要求

- 「在关卡里沿着这条样条摆一排路灯」
- 「把选中的这几个 actor 做成 Level Instance」
- 「这个材质为什么看起来发黑？截图看看」
- 「给这个蓝图加一个按 E 键开门的逻辑」
- 「做一个主菜单：标题、开始游戏和退出两个按钮，点开始进入 L_Game 关卡」
- 「新建一个会旋转的 Actor C++ 类」

Agent 写 UE 代码前会先读插件自带的 Unreal Skill（地形、PCG、World Partition、Geometry Script、灯光、Sequencer、蓝图、游戏界面、C++、动画、Niagara 等），按其中验证过的做法操作。

## 把 Houdini 的结果带到 UE

1. 在 Houdini 里导出文件，例如让 Agent「把这个节点导出成 FBX」。
2. 再让 Agent 把导出的文件导入 UE。

> [!NOTE]
> UE 的单位是厘米，Z 轴朝上；Houdini 默认是米、Y 轴朝上。导入时需要注意缩放和朝向，可以直接让 Agent 处理。

## 下一步

Agent 在 UE 里的改动不进入 UE 的撤销栈。动手之前先了解怎么回滚，见 [Unreal 中的撤销、检查点与安全限制](help:unreal-safety)。
