# 在命令行和桌面版之间接续会话
<!-- related: sessions, cli-interactive, cli-print, cli-commands -->

`hagent` 和桌面版共用同一份会话记录：在终端里开始的对话可以在桌面版里接着聊，反过来也一样。

## 接着上一次的会话

```powershell
hagent -c
```

`-c`（`--continue`）打开最近更新过的那个会话，并把之前的对话显示出来，然后接着聊。

## 打开指定的会话

1. 查看会话 ID：在 hagent 里输入 `/sessions`，列出最近 20 个会话（`/sessions all` 列出全部），每行包含编号、会话 ID、标题和时间。正在运行的会话标着「运行中」。
2. 用 ID 打开：

```powershell
hagent -r 3f9c2a
```

`-r`（`--resume`）只需要会话 ID 的开头几位，能唯一区分即可。

在交互模式里也可以切换：

- `/resume`：列出最近的会话，输入编号切换。
- `/resume 3` 或 `/resume 3f9c2a`：按 `/sessions` 里的编号或 ID 直接切换。

> [!NOTE]
> 不加 `-c` 或 `-r` 时，hagent 每次启动都会开一个新会话。

## 在两边之间切换

- 桌面版里新建的会话，在 hagent 里运行 `/sessions` 或 `/resume` 时会重新读取，能立刻看到。
- hagent 里的会话退出时自动保存，桌面版侧栏里同样能找到。
- 两边是同一份记录，场景改动卡片、检查点、上下文都会一起延续。

## 管理会话

| 命令 | 作用 |
|------|------|
| `/clear`（`/new`） | 开始新会话，旧的保留在列表里 |
| `/rename <名字>` | 重命名当前会话 |
| `/fork`（`/branch`） | 从当前位置分叉出新会话 |
| `/delete [编号]` | 删除会话（不带编号删除当前会话），会先请你确认，删除后不能恢复 |
| `/export` | 导出当前对话 |
| `/copy [n]` | 复制倒数第 n 条回复 |
| `/find <文字>` | 在当前会话里查找 |

## 在脚本里接着同一个会话

`-p` 的 JSON 输出里带有 `session_id`。把它传给下一次调用的 `-r`，多次脚本调用就会落在同一个会话里：

```powershell
$r = hagent -p "列出 /obj 下的几何节点" --output json | ConvertFrom-Json
hagent -r $r.session_id -p "把第一个节点的显示标记打开"
```

见 [用 -p 非交互运行与输出 JSON](help:cli-print)。
