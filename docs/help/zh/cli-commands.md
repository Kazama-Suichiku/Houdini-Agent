# hagent 斜杠命令一览
<!-- related: cli-interactive, cli-reference, cli-sessions, composer -->

在 hagent 交互模式里输入 `/` 开头的命令管理会话、模式、模型和场景。随时输入 `/help` 在终端里查看这份列表。

## 对话

| 命令 | 作用 |
|------|------|
| `/clear` | 开始新会话（旧的保留在列表里）；别名 `/new` |
| `/sessions` | 列出会话；`/sessions all` 列出全部 |
| `/resume [编号|ID]` | 切换到以前的会话；不带参数时列出最近的会话让你选 |
| `/fork` | 从这里分叉出新会话；别名 `/branch` |
| `/rename <名字>` | 重命名会话 |
| `/delete [编号]` | 删除会话（不带编号删除当前会话），会先请你确认 |
| `/regenerate` | 重新生成最后一条回复；别名 `/retry` |
| `/continue` | 让它接着写 |
| `/rewind [n]` | 回到倒数第 n 条你的消息之前，场景改动一起撤回 |
| `/queue <消息>` | 运行中排队，这轮结束后再发 |
| `/stop` | 停止当前回复（同 `Ctrl+C`） |
| `/find <文字>` | 在当前会话里查找 |
| `/copy [n]` | 复制倒数第 n 条回复 |
| `/export` | 导出对话 |

## 模式与模型

| 命令 | 作用 |
|------|------|
| `/agent` `/ask` `/plan [消息]` | 切换模式，可顺带发一条消息 |
| `/provider [名字]` | 查看 / 切换供应商；可以用列表里的编号 |
| `/model [名字]` | 查看 / 切换模型；可以用列表里的编号 |
| `/effort [强度]` | 推理强度 |
| `/login [codex|claude|antigravity]` | 订阅账号登录（`codex` 即 ChatGPT），终端会显示登录地址和验证码 |
| `/logout` | 退出订阅登录 |
| `/key [供应商]` | 填写 API Key（`/key meshy` 填 Meshy 的 Key）；输入后会从屏幕上擦掉 |

## 场景

| 命令 | 作用 |
|------|------|
| `/houdini` | Houdini 实例列表；`/houdini use <编号>` 切换，`/houdini launch` 启动，`/houdini refresh` 刷新 |
| `/diff [n]` | 完整显示最近 n 处文件 / 节点代码改动（默认 1） |
| `/keep [#id|all]` | 保留节点改动 |
| `/undo [#id|all]` | 撤销节点改动 |
| `/image <路径>` | 给下一条消息附图；别名 `/img` |
| `/paste` | 附剪贴板里的图片 |
| `/images clear` | 清空附图 |
| `/init` | 分析场景，写项目说明 |
| `/recap` | 一句话总结进度 |

## 工具与资料

| 命令 | 作用 |
|------|------|
| `/skills` | 列出 Skill；输入 `/<skill名> [要求]` 直接按 Skill 做 |
| `/memory [on|off]` | 查看长期记忆，或打开 / 关闭 |
| `/permissions [on|off]` | 执行前确认 |
| `/yes [on|off]` | 本次运行自动同意确认（命令行专用） |
| `/tasks` | 后台任务；别名 `/bashes` |
| `/library` | Meshy 资产库；`/library sync` 立即同步 |
| `/meshy` | Meshy 账号与余额 |
| `/watch` | 定时任务 |
| `/context` | 上下文与 Token 用量；别名 `/tokens`、`/usage`、`/cost` |
| `/compact` | 压缩上下文 |

## 其他

| 命令 | 作用 |
|------|------|
| `/status` | 版本、模型、推理强度、模式、Houdini 连接、场景、会话目录等；别名 `/settings`、`/config` |
| `/lang zh|en` | 界面语言 |
| `/verbose` | 显示 / 隐藏思考全文、工具结果和执行的代码 |
| `/release-notes [版本]` | 查看这个版本（或指定版本）的更新日志 |
| `/update` | 下载新版本，下次启动时换上 |
| `/feedback <内容>` | 发送反馈 |
| `/exit` | 退出；别名 `/quit`、`/q` |

> [!NOTE]
> 只有第一个词是已知命令或 Skill 名时才算命令。像 `/obj/geo1 为什么是空的` 这样以 Houdini 路径开头的内容会当作普通消息发出。
