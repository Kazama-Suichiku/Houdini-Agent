# 安装 Houdini Agent
<!-- related: connect-houdini, api-keys, first-chat, cli-install -->

下载安装包、装好 Houdini Agent，第一次启动时它会自动找到你电脑上的 Houdini 并装好连接组件。

## 系统要求

| 项目 | 要求 |
|------|------|
| 操作系统 | Windows 10 / 11，64 位 |
| Houdini | 19.5 或更高版本 |
| Unreal Engine（可选） | 5.5 或更高版本，使用 Unreal 插件时需要 |
| 网络 | 能访问你所用模型供应商的接口 |

Houdini Agent 是一个独立的桌面程序，自带运行所需的 Python 和界面组件。Houdini 里只会加载一个很小的连接组件（Bridge），不会改动你的场景，也不会改动 Houdini 的安装目录。

## 下载并安装

1. 在 houdini-agent.com 点「下载」，或到 GitHub Releases 下载 `HoudiniAgent-Setup-<版本>.exe`。
2. 双击运行。默认按当前用户安装到 `%LOCALAPPDATA%\Programs\Houdini Agent`，一般不需要管理员权限。
3. 按向导完成安装，可以选择是否创建桌面快捷方式。

> [!TIP]
> 安装包里同时带有命令行版 `hagent.exe`。向导里的「Add the hagent command-line tool to PATH」默认勾选，装好后在终端里直接输入 `hagent` 即可，见 [安装和启动命令行版 hagent](help:cli-install)。

## 第一次启动

1. 打开 Houdini Agent。程序会查找本机装好的 Houdini 版本，并在每个版本的用户偏好目录里写入 `packages/HoudiniAgent.json`，让 Houdini 启动时加载 Bridge。
2. 如果 Houdini 还没打开，会弹出「选择要连接的 Houdini」窗口，列出找到的 19.5 及以上版本。选一个后点「打开 Houdini」，程序会启动它并自动连接；点「稍后再说」可以先跳过。
3. 如果 Houdini 在装好 Bridge 之前就已经开着，程序会提示你从这里重新打开或重启 Houdini，这样 Bridge 才会加载。

连接成功后，顶栏右侧的 Houdini 按钮会显示实例名称。详细说明见 [如何连接 Houdini](help:connect-houdini)。

## 不开 Houdini 也能用

聊天、配置模型和 Meshy 生成都不依赖 Houdini。没有连接时，只有读取和修改场景的操作不可用；之后打开 Houdini，程序会自动连上。

## 下一步

1. 配置一个模型：[如何配置模型 API Key](help:api-keys)，或 [用 ChatGPT、Claude 或 Google 账号登录](help:subscription)。
2. 开始第一段对话：[开始第一次对话](help:first-chat)。
