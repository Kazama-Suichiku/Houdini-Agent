# 命令行版 hagent 的发布渠道

所有清单由 `tools/update_channels.py` 按 `VERSION` 和 `dist_installer/` 里的产物生成（版本号 + SHA-256），`release.ps1` 构建后会自动运行它，不要手改。`python tools/update_channels.py --check` 只核对版本号，测试里也会跑。

| 渠道 | 用户命令 | 文件 | 什么时候生效 |
|------|----------|------|--------------|
| 一行脚本 | `curl -fsSL https://houdini-agent.com/install.sh \| sh`、`irm https://houdini-agent.com/install.ps1 \| iex` | `website/install.sh`、`website/install.ps1` | 部署官网后 |
| npm / Bun / pnpm | `npm install -g houdini-agent`、`bun add -g houdini-agent` | `packaging/npm/` | `release.ps1 -PublishNpm` 之后 |
| Scoop | `scoop install https://houdini-agent.com/scoop/hagent.json` | `website/scoop/hagent.json` | 部署官网后 |
| AUR | `paru -S hagent-bin` | `packaging/aur/hagent-bin/` | 推送到 AUR 后 |
| winget | `winget install HoudiniAgent.HoudiniAgent` | `packaging/winget/manifests/` | microsoft/winget-pkgs 合并 PR 后（通常几天） |

npm 包只含启动器 `bin/hagent.js`，二进制按版本从 `https://houdini-agent.com/download/HoudiniAgent-CLI-<版本>-…` 下载并用同名 `.sha256` 校验。所以**先上传产物，再发布各渠道**。Homebrew 没做：没有 macOS 版，Linux 用户用上面几种方式即可。

## 每次发版的顺序

1. `release.ps1`（构建 + 上传安装包、命令行包和 `.sha256`；同时更新上面所有清单），提交清单改动。
2. npm：第一次先 `npm login`（npm 账号），之后 `release.ps1 -UploadOnly -PublishNpm`，或在 `packaging/npm` 里 `npm publish --access public`。
3. 部署官网（`deploy/remote_deploy.py`），install 脚本、Scoop 清单和下载页一起上线。
4. AUR、winget 按下面的步骤提交。

## AUR（hagent-bin）

需要 AUR 账号，并在账号设置里添加 SSH 公钥（https://aur.archlinux.org）。

```bash
# 第一次：克隆空仓库（包名第一次推送时自动创建）
git clone ssh://aur@aur.archlinux.org/hagent-bin.git
# 每次发版：复制两个文件后提交
cp <本仓库>/packaging/aur/hagent-bin/PKGBUILD <本仓库>/packaging/aur/hagent-bin/.SRCINFO hagent-bin/
cd hagent-bin && git add PKGBUILD .SRCINFO && git commit -m "hagent-bin <版本>" && git push
```

有 Arch 环境时可以先 `makepkg -si` 试装。上架后再把 `paru -S hagent-bin` 加到下载页和帮助文章（`website/downloads/index.html` 的 `.inst` 块、`docs/help/*/cli-install.md`）。

## winget（HoudiniAgent.HoudiniAgent，桌面版安装包，含 hagent）

```powershell
winget validate --manifest packaging\winget\manifests\h\HoudiniAgent\HoudiniAgent\<版本>
```

然后把 `packaging/winget/manifests/h/HoudiniAgent/HoudiniAgent/<版本>/` 整个目录提交到 https://github.com/microsoft/winget-pkgs 的同一路径，开 PR（可用 `wingetcreate submit <目录>`）。PR 会经过自动校验和人工审核。安装包未做代码签名，可能被要求补充说明。合并后再把 `winget install HoudiniAgent.HoudiniAgent` 加到下载页和帮助文章。
