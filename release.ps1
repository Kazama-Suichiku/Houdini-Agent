# ============================================================
# Houdini Agent — 一键发版：构建安装程序 + 上传到网站下载目录
#   powershell -ExecutionPolicy Bypass -File release.ps1            # 构建并上传
#   powershell -ExecutionPolicy Bypass -File release.ps1 -Clean     # 先清理再构建
#   powershell -ExecutionPolicy Bypass -File release.ps1 -UploadOnly # 跳过构建，只传最新产物
# 密码运行时安全输入（不写文件、不进命令历史）。
# 前置：Inno Setup 6 + pip install pyinstaller paramiko
# ============================================================
param(
    [switch]$Clean,
    [switch]$UploadOnly
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# 0) 更新日志必须写好：软件里的「新功能」对话框和官网 /help/release-notes/ 都读 docs/release_notes.json
$ver = (Get-Content (Join-Path $Root "VERSION") -Raw).Trim()
$notes = Get-Content (Join-Path $Root "docs\release_notes.json") -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not ($notes.releases | Where-Object { $_.version -eq $ver })) {
    throw "docs\release_notes.json 里还没有 $ver 的更新日志，先写好再发版"
}

# 1) 构建（除非 -UploadOnly）
if (-not $UploadOnly) {
    Write-Host "==> 构建安装程序..." -ForegroundColor Cyan
    & (Join-Path $Root "build_installer.ps1") -Clean:$Clean
    if ($LASTEXITCODE -ne 0) { throw "构建失败" }
}

# 2) 找到最新的 setup.exe
$exe = Get-ChildItem (Join-Path $Root "dist_installer") -Filter "HoudiniAgent-Setup-*.exe" -ErrorAction SilentlyContinue |
       Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $exe) { throw "dist_installer 下没有找到 HoudiniAgent-Setup-*.exe，请先构建" }
Write-Host "==> 待上传：$($exe.Name)" -ForegroundColor Cyan

# 3) 安全输入密码
$secure = Read-Host "服务器 SSH 密码 (ubuntu@houdini-agent.com)" -AsSecureString
$bstr   = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
$plain  = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
[Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)

# 4) 上传
try {
    $env:HA_SSH_PASS = $plain
    $up = Join-Path $Root "deploy\upload_installer.py"
    python $up $exe.FullName $exe.Name "HoudiniAgent-Setup.exe"
    if ($LASTEXITCODE -ne 0) { throw "上传失败" }
    # 命令行独立包：带版本号的一份 + 固定链接的一份
    foreach ($cli in @(@("-win64.zip", "HoudiniAgent-CLI-win64.zip"), @("-linux-x64.tar.gz", "HoudiniAgent-CLI-linux-x64.tar.gz"))) {
        $f = Join-Path $Root ("dist_installer\HoudiniAgent-CLI-" + $ver + $cli[0])
        if (Test-Path $f) {
            python $up $f ([IO.Path]::GetFileName($f)) $cli[1]
            if ($LASTEXITCODE -ne 0) { throw "上传命令行包失败：$f" }
            # 一行安装脚本（install.sh / install.ps1）下载后用它校验
            $sum = "$f.sha256"
            $hash = (Get-FileHash -Algorithm SHA256 $f).Hash.ToLower()
            [IO.File]::WriteAllText($sum, "$hash  $($cli[1])`n", [Text.Encoding]::ASCII)
            python $up $sum ([IO.Path]::GetFileName($f) + ".sha256") ($cli[1] + ".sha256")
            if ($LASTEXITCODE -ne 0) { throw "上传校验文件失败：$sum" }
        } else {
            Write-Host "    (没有 $([IO.Path]::GetFileName($f))，跳过)" -ForegroundColor DarkYellow
        }
    }
}
finally {
    Remove-Item Env:HA_SSH_PASS -ErrorAction SilentlyContinue
    $plain = $null
}

Write-Host ""
Write-Host "发版完成。下载链接：https://houdini-agent.com/download/HoudiniAgent-Setup.exe" -ForegroundColor Green
Write-Host "命令行版：https://houdini-agent.com/download/HoudiniAgent-CLI-win64.zip · https://houdini-agent.com/download/HoudiniAgent-CLI-linux-x64.tar.gz" -ForegroundColor Green
