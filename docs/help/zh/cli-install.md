# 安装和启动命令行版 hagent
<!-- related: cli-interactive, cli-print, cli-reference, install-launch -->

`hagent` 是 Houdini Agent 的命令行版。它和桌面版使用同一套模型与登录、同样的 Agent / Ask / Plan 模式、执行前确认、检查点与撤销、Skill、Meshy、Unreal 插件、长期记忆和会话记录，只是在终端里运行，不开窗口。

## 一行命令安装（推荐）

不装桌面版、只要命令行时，在终端里运行一行命令即可。脚本会下载最新的命令行包、核对 SHA-256、装到用户目录并加入 PATH，不需要管理员权限。以后再运行一次同样的命令就是升级。

Linux（x86_64）：

```bash
curl -fsSL https://houdini-agent.com/install.sh | sh
```

装到 `~/.local/share/HoudiniAgent-CLI`，并把 `hagent` 链接到 `~/.local/bin`。`~/.local/bin` 不在 PATH 里时，脚本最后会提示要加的那一行。

Windows（在 PowerShell 里运行）：

```powershell
irm https://houdini-agent.com/install.ps1 | iex
```

装到 `%LOCALAPPDATA%\Programs\hagent`，并加入用户 PATH；新开的终端里就能直接输入 `hagent`。

想先看脚本内容，可以直接打开 [install.sh](https://houdini-agent.com/install.sh) 或 [install.ps1](https://houdini-agent.com/install.ps1)。

## 更新

```
hagent update
```

hagent 会认出自己是怎么装的，用同一种方式升级到最新版。新版本只改了程序、没换运行环境时，只下载几 MB 的增量补丁，不用重下完整包。

- 一行命令装的：补丁直接换上；运行环境变了时重新安装到原来的位置（Windows 上会开一个新窗口，等 hagent 退出后开始）。
- npm 装的：新版本下载到 npm 启动器的缓存里，下次运行 hagent 时启动，不用等 npm 上发布新版本。较早的启动器只能装 npm 上已有的最新版本，装过一次之后就和上面一样了。
- Scoop 装的：运行 `scoop update hagent`。
- 桌面版自带的 `hagent.exe`：和桌面版一起更新（桌面版开着时请在桌面版里更新）。

也可以写成 `hagent --update`。在交互模式里输入 `/update` 也会下载新版本，下次启动时换上。

交互模式启动时会在后台查一次新版本，有就在欢迎面板下面提示。

## 用包管理器安装

已经在用 Node.js、Bun 或 Scoop 的话，也可以用它们安装和升级（Windows x64、Linux x64）：

| 包管理器 | 安装 | 升级 |
|----------|------|------|
| npm | `npm install -g houdini-agent` | `npm update -g houdini-agent` |
| Bun | `bun add -g houdini-agent` | `bun add -g houdini-agent@latest` |
| pnpm | `pnpm add -g houdini-agent` | `pnpm update -g houdini-agent` |
| Scoop（Windows） | `scoop install https://houdini-agent.com/scoop/hagent.json` | `scoop update hagent` |

npm 包本身只是一个很小的启动器：安装时（或安装脚本被禁用时，在第一次运行时）从官网下载对应版本的 hagent，核对 SHA-256 后缓存到 `%LOCALAPPDATA%\hagent\npm` 或 `~/.cache/hagent/npm`，之后直接启动，不再下载。Node.js 需要 18 或更高版本。

## 其他获取方式

| 平台 | 获取方式 |
|------|----------|
| Windows（装桌面版） | 安装包自带 `hagent.exe`。安装向导里的「Add the hagent command-line tool to PATH」默认勾选，装好后在任意终端都能直接输入 `hagent` |
| Windows（只要命令行） | 下载 [HoudiniAgent-CLI-win64.zip](https://houdini-agent.com/download/HoudiniAgent-CLI-win64.zip)，解压到任意文件夹 |
| Linux | 下载 [HoudiniAgent-CLI-linux-x64.tar.gz](https://houdini-agent.com/download/HoudiniAgent-CLI-linux-x64.tar.gz) |
| 从源码运行 | 在仓库根目录运行 `python hagent.py`，参数与 `hagent` 完全相同 |

上面是始终指向最新版的固定链接；带版本号的包（例如 `HoudiniAgent-CLI-2.1.8-win64.zip`）在官网的历史版本页。

### 在 Linux 上安装

Linux 包自带 Python 运行环境，要求 glibc 2.28 或更高（Rocky / RHEL 8+、Ubuntu 20.04+）。

1. 解压：

```bash
tar xzf HoudiniAgent-CLI-linux-x64.tar.gz
```

2. 解压后得到 `HoudiniAgent-CLI/` 目录，里面有 `hagent` 启动脚本。运行 `install.sh` 把 `hagent` 链接到 `~/.local/bin`：

```bash
cd HoudiniAgent-CLI
./install.sh
```

3. 确认 `~/.local/bin` 在你的 PATH 里，然后就能直接输入 `hagent`。

> [!NOTE]
> 没有图形界面的服务器上，hagent 会自动使用离屏模式运行。Linux 上的数据保存在 `~/.local/share/HoudiniAgent`。

## 确认可以运行

```bash
hagent --version
```

输出 `Houdini Agent CLI <版本号>` 就说明装好了。`hagent --help` 列出全部参数。

> [!TIP]
> Windows 上提示找不到 `hagent` 时，说明安装时没勾选加入 PATH 或终端是在安装前打开的。重新打开终端，或直接用 `hagent.exe` 的完整路径（随桌面版安装时在 `%LOCALAPPDATA%\Programs\Houdini Agent`，用一行命令安装时在 `%LOCALAPPDATA%\Programs\hagent`）。

## 第一次使用

1. **配置模型**：在同一台电脑上，hagent 直接使用桌面版里配置好的供应商、API Key 和订阅登录。还没配置的话，在 hagent 里用 `/key` 填 API Key，或用 `/login` 登录订阅账号。
2. **连接 Houdini**：打开 Houdini 后，hagent 会和桌面版一样自动发现并连接它；也可以在 hagent 里输入 `/houdini launch` 启动一个。输入 `/houdini` 查看连接。
3. **开始对话**：运行 `hagent` 进入交互模式，输入你的要求，按 `Enter` 发送。

启动后第一行显示版本，第二行显示当前供应商、模型、模式和会话 ID。输入 `/help` 查看全部命令。

## 三种用法

| 用法 | 命令 | 详见 |
|------|------|------|
| 交互对话 | `hagent` | [在交互模式中使用 hagent](help:cli-interactive) |
| 发一条消息后退出（脚本） | `hagent -p "检查 /obj 下的报错"` | [用 -p 非交互运行与输出 JSON](help:cli-print) |
| 不经过 AI 直接调用 Houdini | `hagent tool …`、`hagent py "…"` | [不经 AI 直接调用 Houdini 工具](help:cli-direct) |

终端不支持彩色输出，或要把输出写进日志时，加 `--no-color`。
