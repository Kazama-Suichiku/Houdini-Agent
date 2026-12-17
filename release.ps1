# ============================================================
# Houdini Agent — 一条命令发版
#   powershell -ExecutionPolicy Bypass -File release.ps1              # 构建 → 生成版本文件并提交 → 上传 → 更新清单 → 官网 → GitHub Release → npm → 核对
#   ... -Clean        先清理再构建
#   ... -SkipBuild    不构建，用 dist_installer 里现有的产物（构建过、上传中途失败时重跑用）
#   ... -SkipNpm      不发 npm
#   ... -VerifyOnly   只核对线上状态（tools/verify_release.py）
# 每一步都可以重复执行：上传覆盖同名文件，GitHub Release 已存在时覆盖附件，npm 已有这个版本就跳过。
#
# 发版前：VERSION 改成新版本，docs/release_notes.json 最前面加这一版（date、added/improved/fixed、badge、summary），
# 提交这些改动（工作区必须干净，保证发出去的就是提交里的代码）。
#
# 登录服务器优先用部署密钥 ~/.ssh/ha_deploy_ed25519（见 deploy\ssh_conn.py），没有时运行时安全输入密码。
# 一次性装密钥（会提示输入一次服务器密码）：
#   ssh-keygen -t ed25519 -N '""' -f $HOME\.ssh\ha_deploy_ed25519
#   Get-Content $HOME\.ssh\ha_deploy_ed25519.pub | ssh -o PubkeyAuthentication=no ubuntu@43.160.222.28 "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
# 前置：Inno Setup 6、Node.js、pip install pyinstaller paramiko、gh auth login、npm（发 npm 时浏览器里确认）
# AUR / winget 需要各自的账号，最后会提示步骤（packaging\README.md）。
# ============================================================
param(
    [switch]$Clean,
    [switch]$SkipBuild,
    [switch]$SkipNpm,
    [switch]$VerifyOnly
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$ver = (Get-Content (Join-Path $Root "VERSION") -Raw).Trim()
$Clock = [Diagnostics.Stopwatch]::StartNew()
function Step([string]$Text) { Write-Host ("==> [{0:mm\:ss}] {1}" -f $Clock.Elapsed, $Text) -ForegroundColor Cyan }
function Check([string]$What) { if ($LASTEXITCODE -ne 0) { throw "$What 失败 (exit $LASTEXITCODE)" } }
# 只看退出码的探测命令（gh / npm 往 stderr 写字，在 Stop 模式下重定向会被当成异常）
function Test-Cmd([scriptblock]$Cmd) { $ErrorActionPreference = "Continue"; & $Cmd *> $null; return ($LASTEXITCODE -eq 0) }

if ($VerifyOnly) {
    python (Join-Path $Root "tools\verify_release.py")
    exit $LASTEXITCODE
}

# 0) 前置检查：都在动手之前，缺什么一次说清楚
Step "检查发版条件：$ver"
$problems = @()
$notes = Get-Content (Join-Path $Root "docs\release_notes.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$rel = $notes.releases | Where-Object { $_.version -eq $ver } | Select-Object -First 1
if (-not $rel) { $problems += "docs\release_notes.json 里还没有 $ver 的更新日志" }
elseif (-not ($rel.badge -and $rel.summary.zh -and $rel.summary.en)) { $problems += "docs\release_notes.json 里 $ver 缺 badge 或 summary（zh / en）" }
$dirty = git status --porcelain
if ($dirty) { $problems += "工作区有未提交的改动（先提交，发出去的才是提交里的代码）：`n$($dirty -join "`n")" }
if (-not (Test-Cmd { gh auth status })) { $problems += "GitHub CLI 未登录：gh auth login" }
if ($problems) { throw ("不能发版：`n- " + ($problems -join "`n- ")) }

# 1) 构建
if (-not $SkipBuild) {
    Step "构建（build_installer.ps1）"
    & (Join-Path $Root "build_installer.ps1") -Clean:$Clean
    Check "构建"
}

# 2) 生成跟版本有关的文件（下载页、首页版本号、渠道清单、帮助站、GitHub Release 正文），提交并推送
Step "生成版本文件"
python (Join-Path $Root "tools\release_prep.py")
Check "生成版本文件"
git add -A website packaging docs houdini_agent/ui_web/src/dev/fixture.ts
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    git commit -q -m "Release $ver"
    Check "提交版本文件"
}
git push -q origin HEAD
Check "推送"
$commit = (git rev-parse HEAD).Trim()

# 3) 上传 + 更新清单 + 官网（同一次登录）
$plain = $null
$key = if ($env:HA_SSH_KEY) { $env:HA_SSH_KEY } else { Join-Path $HOME ".ssh\ha_deploy_ed25519" }
if (-not (Test-Path $key)) {
    $secure = Read-Host "服务器 SSH 密码 (ubuntu@houdini-agent.com)" -AsSecureString
    $bstr   = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    $plain  = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}
try {
    if ($plain) { $env:HA_SSH_PASS = $plain }
    $up = Join-Path $Root "deploy\upload_installer.py"
    $exe = Join-Path $Root "dist_installer\HoudiniAgent-Setup-$ver.exe"
    Step "上传安装程序"
    python $up $exe "HoudiniAgent-Setup-$ver.exe" "HoudiniAgent-Setup.exe"
    Check "上传安装程序"
    # 命令行独立包：带版本号的一份 + 固定链接的一份，以及一行安装脚本下载后用来校验的 .sha256
    foreach ($cli in @(@("-win64.zip", "HoudiniAgent-CLI-win64.zip"), @("-linux-x64.tar.gz", "HoudiniAgent-CLI-linux-x64.tar.gz"))) {
        $f = Join-Path $Root ("dist_installer\HoudiniAgent-CLI-" + $ver + $cli[0])
        if (-not (Test-Path $f)) { throw "dist_installer 下没有 $([IO.Path]::GetFileName($f))" }
        Step "上传 $([IO.Path]::GetFileName($f))"
        python $up $f ([IO.Path]::GetFileName($f)) $cli[1]
        Check "上传命令行包"
        $sum = "$f.sha256"
        $hash = (Get-FileHash -Algorithm SHA256 $f).Hash.ToLower()
        [IO.File]::WriteAllText($sum, "$hash  $($cli[1])`n", [Text.Encoding]::ASCII)
        python $up $sum ([IO.Path]::GetFileName($f) + ".sha256") ($cli[1] + ".sha256")
        Check "上传校验文件"
    }
    # 命令行版增量更新：补丁包和说明 json（hagent update 和 npm 启动器按版本号取）
    foreach ($plat in @("win64", "linux-x64")) {
        $ext = if ($plat -eq "win64") { "zip" } else { "tar.gz" }
        foreach ($n in @("HoudiniAgent-CLI-Patch-$ver-$plat.$ext", "HoudiniAgent-CLI-$ver-$plat.json")) {
            $f = Join-Path $Root "dist_installer\$n"
            if (-not (Test-Path $f)) { throw "dist_installer 下没有 $n" }
            Step "上传 $n"
            python $up $f $n
            Check "上传 $n"
        }
    }
    # 应用内更新：全量包 + 增量补丁，传完再写 latest.json（清单会核对线上文件大小，所以必须最后写）
    foreach ($z in @("HoudiniAgent-Full-$ver.zip", "HoudiniAgent-Patch-$ver.zip")) {
        $f = Join-Path $Root "dist_installer\$z"
        if (-not (Test-Path $f)) { throw "dist_installer 下没有 $z" }
        Step "上传 $z"
        python $up $f $z
        Check "上传 $z"
    }
    Step "写更新清单 latest.json"
    $headline = @($rel.added + $rel.improved + $rel.fixed)[0].zh
    python (Join-Path $Root "deploy\publish_manifest.py") $exe --notes $headline --name "v$ver"
    Check "写更新清单"
    Step "部署官网（网页内容）"
    $env:HA_DEPLOY_MODE = "content"
    python (Join-Path $Root "deploy\remote_deploy.py")
    Check "部署官网"
}
finally {
    Remove-Item Env:HA_SSH_PASS, Env:HA_DEPLOY_MODE -ErrorAction SilentlyContinue
    $plain = $null
}

# 4) GitHub Release：已存在就覆盖附件和正文（重跑不报错）
Step "GitHub Release v$ver"
$files = @("HoudiniAgent-Setup-$ver.exe", "HoudiniAgent-Full-$ver.zip", "HoudiniAgent-Patch-$ver.zip",
           "HoudiniAgent-CLI-$ver-win64.zip", "HoudiniAgent-CLI-$ver-linux-x64.tar.gz",
           "HoudiniAgent-CLI-Patch-$ver-win64.zip", "HoudiniAgent-CLI-Patch-$ver-linux-x64.tar.gz") |
         ForEach-Object { Join-Path $Root "dist_installer\$_" }
$notesFile = Join-Path $Root "dist_installer\release-notes-$ver.md"
if (Test-Cmd { gh release view "v$ver" }) {
    gh release upload "v$ver" @files --clobber
    Check "上传 GitHub Release 附件"
    gh release edit "v$ver" --notes-file $notesFile --title "Houdini Agent $ver" --latest
    Check "更新 GitHub Release"
} else {
    gh release create "v$ver" @files --target $commit --title "Houdini Agent $ver" --notes-file $notesFile --latest
    Check "创建 GitHub Release"
}

# 5) npm：只含启动器，二进制在首次运行时按版本从上面刚上传的地址下载
$npmNote = ""
if (-not $SkipNpm) {
    # 没有这个版本时 npm view 什么都不输出（退出码不一定非 0），所以看输出
    $published = & { $ErrorActionPreference = "Continue"; npm view "houdini-agent@$ver" version 2>$null }
    if ("$published".Trim() -eq $ver) {
        Write-Host "    npm 上已经有 houdini-agent@$ver，跳过" -ForegroundColor DarkYellow
    } else {
        Step "npm publish houdini-agent@$ver（浏览器里确认）"
        Push-Location (Join-Path $Root "packaging\npm")
        try { npm publish --access public --auth-type=web } finally { Pop-Location }
        if ($LASTEXITCODE -ne 0) {
            $npmNote = "npm 发布失败：cd packaging\npm; npm publish --auth-type=web"
        }
    }
}

# 6) 核对线上状态
Step "核对线上状态"
python (Join-Path $Root "tools\verify_release.py")
$verifyCode = $LASTEXITCODE

Write-Host ""
if ($npmNote) { Write-Host $npmNote -ForegroundColor Red }
Write-Host "AUR / winget 需要各自的账号，提交步骤见 packaging\README.md（清单已生成在 packaging\ 下）" -ForegroundColor Green
if ($verifyCode -ne 0 -or $npmNote) { exit 1 }
Write-Host ("发版完成：$ver，用时 {0:mm\:ss}" -f $Clock.Elapsed) -ForegroundColor Green
