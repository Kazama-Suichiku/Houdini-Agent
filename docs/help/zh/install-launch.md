# 安装与启动

下载安装包、装好 Houdini Agent，并在第一次启动时让它找到你的 Houdini。

## 系统要求

| 项目 | 要求 |
|------|------|
| 操作系统 | Windows 10 / 11，64 位 |
| Houdini | 19.5 或更高版本 |
| 网络 | 能访问你所用模型供应商的接口 |

Houdini Agent 是一个独立的桌面程序，自带运行所需的 Python 和界面组件。Houdini 里只会加载一个很小的连接插件（Bridge），不会改动你的场景或 Houdini 安装目录。

## 安装

1. 从 houdini-agent.com 或 GitHub Releases 下载 `HoudiniAgent-Setup-<版本>.exe`。
2. 双击运行。安装按当前用户进行，一般不需要管理员权限。
3. 按向导完成安装，可以选择是否创建桌面快捷方式。

## 第一次启动

1. 打开 Houdini Agent。程序会自动查找本机装好的 Houdini 版本，并在每个版本的用户偏好目录里写入 `packages/HoudiniAgent.json`，让 Houdini 启动时加载 Bridge。
2. 如果 Houdini 还没打开，会弹出「选择要连接的 Houdini」窗口，列出找到的 19.5 及以上版本。选一个后点「打开 Houdini」，程序会启动它并自动连接；点「稍后再说」可以先不连。
3. 如果 Houdini 在安装 Bridge 之前就已经开着，程序会提示你从这里重新打开或重启 Houdini，这样 Bridge 才会加载。

连接成功后，顶栏右侧的 Houdini 按钮会显示实例名称。详细说明见 [连接 Houdini](help:connect-houdini)。

## 没连 Houdini 也能用

聊天、配置模型和 Meshy 生成都不依赖 Houdini。没有连接时，读取和修改场景的操作不可用，其余功能照常工作；之后打开 Houdini，程序会自动连上。

## 下一步

- 在设置里配置模型：[配置 API Key](help:api-keys)
- 用订阅账号登录而不是 API Key：[订阅账号](help:subscription)
- 开始第一段对话：[第一次对话](help:first-chat)
