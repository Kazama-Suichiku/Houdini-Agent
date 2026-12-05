# Houdini Agent 社区 — 接口与数据约定

社区让用户把自己用 Agent 做的工具发布成一个网页作品：Agent 写的 HTML 介绍页（可带脚本、图片、视频）+
可下载的工程文件。官网浏览、点赞、评论、"能用 / 不能用"反馈；下载需要登录，按账号每月额度计。

三部分按这份约定各自实现：

| 部分 | 位置 |
|------|------|
| 后端（FastAPI + SQLite，监听 127.0.0.1:8001） | `deploy/community_server/` |
| 官网社区页面（纯静态 + JS 调接口） | `website/community/` |
| App 侧（登录、发布工具、发布技能与模板、聊天里的发布确认卡） | `houdini_agent/community/`、`houdini_agent/skills/community-publish/` 等 |

## 地址

| 地址 | 内容 |
|------|------|
| `https://houdini-agent.com/community/` | 作品列表页（静态） |
| `https://houdini-agent.com/community/post.html?id=<id>` | 作品详情页（静态，iframe 嵌作品 HTML） |
| `https://houdini-agent.com/community/login.html` | 网页登录（邮箱验证码 / GitHub） |
| `https://houdini-agent.com/community/admin.html` | 管理后台（管理员登录后可用） |
| `https://houdini-agent.com/api/community/...` | 后端接口（Nginx 反代到 127.0.0.1:8001） |
| `https://houdini-agent.com/c/<id>/<path>` | 作品内容（index.html 及其资源），后端直接返回文件 |
| `https://houdini-agent.com/api/community/dl/<取件码>` | 工程文件下载（取件码由下载接口发放，1 小时内有效） |

### 作品 HTML 的隔离

作品 HTML 是用户 / Agent 写的任意代码，和官网同域名，所以 `/c/<id>/...` 的每个响应都带：

```
Content-Security-Policy: sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox allow-forms allow-modals; default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob: https:; 
X-Content-Type-Options: nosniff
```

`sandbox`（不含 `allow-same-origin`）让作品页即使被直接打开也是不透明源：脚本照常运行，但读不到
官网的 localStorage / Cookie、调不了带登录的接口。详情页用
`<iframe sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox allow-forms allow-modals" src="/c/<id>/index.html">` 嵌入。

## 账号

- 登录方式：邮箱验证码、GitHub OAuth。同一邮箱的两种登录合并为一个账号（GitHub 取已验证的主邮箱）。
- 登录成功得到 `token`（随机 32 字节 urlsafe）。请求带 `Authorization: Bearer <token>`。服务器只存 token 的 sha256。
  token 30 天有效，每次使用顺延。
- 网页登录后把 token 存 `localStorage["ha_community_token"]`。App 存在用户数据目录的配置里。
- 没有单独的注册：第一次用某个邮箱或 GitHub 登录就建好账号，登录接口返回 `created: true`，页面据此显示"账号已创建"并引导改昵称。
- 用户：`{id, name, avatar, github, created_at, is_admin, banned}`；本人（`/me`、登录返回）另有 `email`、`avatar_custom`。`name` 默认取邮箱 @ 前部分或 GitHub 登录名，可改。
- 头像存在本站：`avatar` 是 `/api/community/avatars/<uid>?v=<内容哈希>`（相对地址，App 里补上站点地址），没有头像时为空串（显示昵称首字）。
  用 GitHub 登录 / 绑定 GitHub 时，没自己传过头像就拷一份 GitHub 头像（GitHub 的头像地址在国内经常打不开）；自己传的头像优先。

### 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/community/auth/email/start` | `{email}` → 发 6 位验证码（10 分钟有效，同邮箱 60 秒内只发一次，每 IP 每小时 10 次）。`{ok:true}` |
| POST | `/api/community/auth/email/verify` | `{email, code}` → `{token, user, created}`；错 5 次作废该码；没有账号就新建（`created: true`） |
| GET | `/api/community/auth/github/start?state=<s>&return=<url>` | 302 到 GitHub 授权。`state` 由调用方生成（App 用来轮询）；`return` 只允许本站 `/community/` 下的地址，登录后带 `#token=` 跳回 |
| GET | `/api/community/auth/github/callback` | GitHub 回调：建 / 合并账号；网页流程跳回 `return#token=...`（新账号再带 `&created=1`），App 流程（没有 return）显示"登录成功，可以回到 Houdini Agent 了"。绑定流程跳回 `return#linked=github`；该 GitHub 已属于别的账号时 `#error=github_taken` |
| GET | `/api/community/auth/poll?state=<s>` | App 轮询 GitHub 登录结果：`{pending:true}` 或 `{token, user, created}`（取一次后作废；10 分钟过期） |
| POST | `/api/community/auth/github/link` | 已登录用户绑定 GitHub：`{return?}` → `{url}`（一次性地址 `/api/community/auth/github/go?state=…`，打开后去 GitHub 授权；登录 token 不进地址栏） |
| GET | `/api/community/me` | 当前用户（直接返回用户对象，含 `email`） |
| POST | `/api/community/me` | `{name}` 改昵称（2–32 字符） |
| POST | `/api/community/auth/logout` | 作废当前 token |
| POST | `/api/community/auth/logout_all` | 作废这个账号的所有 token（退出所有设备） |
| POST | `/api/community/me/avatar` | 上传头像：multipart 字段 `file`，PNG / JPG / GIF / WebP，≤ 1 MB → 用户对象 |
| DELETE | `/api/community/me/avatar` | 去掉自己传的头像（绑定了 GitHub 就换回 GitHub 头像）→ 用户对象 |
| POST | `/api/community/me/unlink_github` | 解绑 GitHub（账号没有邮箱时拒绝，否则就登录不了了）→ 用户对象 |
| POST | `/api/community/me/delete` | 注销账号：`{confirm: 当前昵称}`。作品下架并删除文件、评论显示"已删除"、点赞 / 反馈 / 举报 / 登录清空，邮箱和 GitHub 解除关联（以后同一邮箱登录是新账号）|
| GET | `/api/community/avatars/<uid>` | 头像图片（长缓存，地址带内容哈希） |

邮件：环境变量 `HA_SMTP_HOST / HA_SMTP_PORT / HA_SMTP_USER / HA_SMTP_PASS / HA_SMTP_FROM`（SSL 465 或 STARTTLS 587）。
没配置 SMTP 时验证码写进服务日志（开发 / 测试用），接口照常返回 `{ok:true, dev:true}`。
GitHub：`HA_GITHUB_CLIENT_ID / HA_GITHUB_CLIENT_SECRET`；没配置时 `/auth/github/start` 返回 503 `{error:"github_not_configured"}`，页面隐藏 GitHub 按钮
（`GET /api/community/config` → `{github: bool, max_bundle_mb, max_file_mb}`）。

## 作品

```json
{
  "id": "k3x9a2",                 // 8 位小写字母数字
  "title": "程序化石墙生成器",
  "summary": "一句话介绍（≤140 字）",
  "tags": ["terrain", "hda"],     // ≤6 个，小写，[a-z0-9-]
  "app": "houdini",               // houdini | unreal | other
  "app_version": "21.0.440",
  "agent_version": "3.0.5",       // 发布时的 Houdini Agent 版本
  "provenance": {                 // App 自动填写，作者不能改
    "generated_by_agent": true,
    "host": "Houdini 21.0.440",
    "scene": "stone_wall.hip",
    "tools_used": ["create_nodes_batch", "save_as_hda"],
    "published_from": "app"       // app | web
  },
  "cover": "/c/k3x9a2/cover.png", // 作品包里的封面（可选）
  "files": [{"name": "stone_wall.hda", "size": 182344, "downloads": 12}],
  "author": {"id": 3, "name": "kazama", "avatar": "..."},
  "status": "published",          // published | removed
  "likes": 41, "liked": false,    // liked：当前登录用户是否点过
  "comments": 7,
  "works": 9, "not_works": 1,     // "能用 / 不能用"反馈数
  "my_feedback": null,            // true | false | null
  "downloads": 120,               // 所有文件下载次数之和
  "created_at": 1765000000, "updated_at": 1765000000
}
```

### 作品包

上传一个 zip（`multipart/form-data`：字段 `meta` = 上面结构里可由作者填的部分的 JSON，字段 `bundle` = zip）：

```
site/index.html          必须：作品介绍页（Agent 写的完整 HTML）
site/**                  页面用到的图片、视频、css、js（index.html 用相对路径引用）
site/cover.png|jpg|webp  可选：列表卡片封面（没有就用列表默认图）
files/*                  可选：可下载的工程文件（.hip/.hiplc/.hda/.otl/.uasset/.zip/.fbx/.usd...），不进 site
```

- 限制：zip ≤ 300 MB；`site/` 解压后 ≤ 150 MB、≤ 500 个文件；`files/` 每个 ≤ 200 MB，≤ 10 个；文件名只取 basename，拒绝 `..`、绝对路径、链接。
- `meta` 字段：`title`（必填，≤80）、`summary`、`tags`、`app`、`app_version`、`agent_version`、`provenance`。
- 服务器存储：`/var/lib/ha-community/posts/<id>/site/...`、`.../files/...`。

### 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/community/posts?app=&tag=&q=&sort=new\|top\|works&page=1&per=24&author=<uid>` | 列表（只返回 published；`author=me` 查自己的作品）→ `{items:[作品], total, page, per}` |
| GET | `/api/community/posts/<id>` | 详情（非 published 只有作者和管理员能看） |
| POST | `/api/community/posts` | 发布（需登录，被封禁的用户 403）→ `{post}`，发布后直接公开（`status=published`），不需要审核 |
| PUT | `/api/community/posts/<id>` | 作者更新：同样的 multipart，`bundle` 可省（只改 meta）；更新内容时作品包整体替换，下载计数按文件名保留 |
| DELETE | `/api/community/posts/<id>` | 作者或管理员删除（状态改 removed，文件删除） |
| POST | `/api/community/posts/<id>/like` | 切换点赞 → `{liked, likes}` |
| POST | `/api/community/posts/<id>/feedback` | `{works: true\|false\|null}`（null 撤销）→ `{works, not_works, my_feedback}` |
| POST | `/api/community/posts/<id>/files/<name>/download` | 下载（需登录，被封禁的用户 403）：计入当月下载额度后返回 `{url: "/api/community/dl/<取件码>", quota}`；额度不够 402 `quota_download`。下载次数同一用户同一文件 1 小时内只计 1 次 |
| GET | `/api/community/dl/<取件码>` | 返回文件（`Content-Disposition: attachment`，支持断点续传）；取件码 1 小时内有效，过期 410 `expired` |
| POST | `/api/community/posts/<id>/report` | `{reason}`（需登录，每人每作品 1 次）→ `{ok}` |
| GET | `/c/<id>/<path>` | 作品内容文件（只提供 published 的作品，其余 404） |

### 评论

`{id, post_id, parent_id, author, body, created_at, deleted}`；只有一层回复（回复的回复挂到同一个顶层评论下）。正文纯文本 ≤2000 字，前端按文本渲染。

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/community/posts/<id>/comments` | `{items:[评论]}`，按时间正序，回复带 parent_id；已删除的 `body` 为空、`author` 为 null |
| POST | `/api/community/posts/<id>/comments` | `{body, parent_id?}` → `{comment}`（需登录；每人每分钟 5 条）|
| DELETE | `/api/community/comments/<cid>` | 作者 / 作品作者 / 管理员删除（显示"已删除"）|
| POST | `/api/community/comments/<cid>/report` | `{reason}` |

## 管理

管理员 = `is_admin` 的用户（环境变量 `HA_COMMUNITY_ADMINS=邮箱1,邮箱2`，登录时自动设为管理员）。

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/community/admin/queue` | 未处理举报 → `{reports:[{id, kind:"post"\|"comment", target, reason, reporter, created_at}]}` |
| POST | `/api/community/admin/posts/<id>/remove` | 下架已发布作品 |
| POST | `/api/community/admin/comments/<cid>/remove` | 删除评论 |
| POST | `/api/community/admin/reports/<rid>/dismiss` | 忽略举报 |
| GET | `/api/community/admin/users/<uid>` | 用户详情（含邮箱、作品数）+ `quota` |
| POST | `/api/community/admin/users/<uid>/plan` | `{plan: "member"\|"free", days: 会员天数（0 = 不过期）, extra_storage_mb: 永久加购空间（设为该值）, add_credit_mb: 往下载流量包加（可为负，余额不低于 0）}`，字段都可省 → `{user, quota}` |
| POST | `/api/community/admin/users/<uid>/ban` | `{banned: true\|false}`；封禁后不能发布 / 评论 / 点赞，已有作品下架 |

## 配额

| | 免费账号 | 会员 |
|---|---|---|
| 作品空间（已公开作品解压后的总大小） | 2 GB | 20 GB |
| 每月下载（北京时间自然月） | 2 GB | 50 GB |

- 环境变量：`HA_COMMUNITY_FREE_STORAGE_MB` / `_MEMBER_STORAGE_MB` / `_FREE_DOWNLOAD_MB` / `_MEMBER_DOWNLOAD_MB`。
- 加购：`extra_storage` 永久加在空间上限上；`dl_credit` 是下载流量包余额，当月额度用完后扣，不随月份清零。
  会员、加购目前由管理员在管理页（或 `/admin/users/<uid>/plan`）开通。管理员账号不受限。
- 发布 / 更新：解压后总大小超过剩余空间时 402 `quota_storage`（`Content-Length` 已经超过剩余空间时上传前就拒绝）；更新作品时旧版本不计。
- 下载：每月第一次下载某个文件按文件大小计入；同月重复下载、作者下载自己的作品不计。
- `GET /me` 返回 `quota`：`{plan, plan_until, unlimited, storage: {used, limit, extra}, download: {used, limit, credit, resets_at}}`。

## 限流

验证码：同邮箱 60 秒 1 次、每 IP 每小时发 10 次 / 校验 60 次；GitHub 登录发起每 IP 每小时 30 次；发布或更新每人每小时 20 次；评论每人每分钟 5 条；举报同一目标每人 1 次（重复举报静默成功）。超出返回 429 `rate_limited`。

## 错误

非 2xx 返回 `{"error": "<code>", "message": "<给用户看的中文说明>"}`。常用 code：`unauthorized`、`forbidden`、`banned`、
`not_found`、`invalid`、`too_large`、`rate_limited`、`github_not_configured`、`mail_failed`、`quota_storage`、`quota_download`、`expired`。GitHub 回调跳回页面时用 `#error=<code>`：
`denied`、`github_failed`、`github_taken`、`account_deleted`。
