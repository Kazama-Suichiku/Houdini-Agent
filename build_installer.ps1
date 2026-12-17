# ============================================================
# Houdini Agent — 构建 Windows 安装程序
#   1) PyInstaller 打包 one-folder 到 dist\Houdini Agent（含桌面版与命令行 hagent.exe）
#   2) Inno Setup 编译成单个 dist_installer\HoudiniAgent-Setup-<版本>.exe
#   3) 命令行独立包：HoudiniAgent-CLI-<版本>-win64.zip，以及（有 WSL 时）-linux-x64.tar.gz
# 前置：pip install pyinstaller，并安装 Inno Setup 6（https://jrsoftware.org/isdl.php）
# 用法：  powershell -ExecutionPolicy Bypass -File build_installer.ps1 [-Clean]
# ============================================================
param([switch]$Clean)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if ($Clean) {
    foreach ($d in @("build", "dist")) {
        $p = Join-Path $Root $d
        if (Test-Path $p) { Remove-Item -Recurse -Force $p }
    }
}

# ---- 代码签名（可选）：配了证书才签，否则跳过，消除 SmartScreen「发布者未知」----
# 用法（任选一种，密钥走环境变量，勿硬编码/提交）：
#   证书在系统证书库（EV / Azure Trusted Signing 等）：  $env:HA_SIGN_THUMBPRINT = '指纹'
#   PFX 文件（OV）：  $env:HA_SIGN_PFX = 'C:\path\cert.pfx'; $env:HA_SIGN_PFX_PASS = '口令'
#   可选时间戳：     $env:HA_SIGN_TS_URL = 'http://timestamp.digicert.com'（默认即此）
function Sign-File([string]$Path) {
    if (-not ($env:HA_SIGN_THUMBPRINT -or $env:HA_SIGN_PFX)) {
        Write-Host "    (未配置代码签名证书，跳过签名：$([IO.Path]::GetFileName($Path)))" -ForegroundColor DarkYellow
        return
    }
    $signtool = $env:HA_SIGNTOOL
    if (-not $signtool) {
        $signtool = (Get-Command signtool.exe -ErrorAction SilentlyContinue).Source
    }
    if (-not $signtool) {
        $cand = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue |
                Sort-Object FullName -Descending | Select-Object -First 1
        if ($cand) { $signtool = $cand.FullName }
    }
    if (-not $signtool) { throw "已配置签名证书但找不到 signtool.exe（设 HA_SIGNTOOL 指向它，或装 Windows SDK）" }
    $ts = if ($env:HA_SIGN_TS_URL) { $env:HA_SIGN_TS_URL } else { "http://timestamp.digicert.com" }
    $args = @("sign", "/fd", "sha256", "/td", "sha256", "/tr", $ts)
    if ($env:HA_SIGN_THUMBPRINT) { $args += @("/sha1", $env:HA_SIGN_THUMBPRINT) }
    else { $args += @("/f", $env:HA_SIGN_PFX); if ($env:HA_SIGN_PFX_PASS) { $args += @("/p", $env:HA_SIGN_PFX_PASS) } }
    $args += $Path
    Write-Host "    签名 $([IO.Path]::GetFileName($Path)) ..." -ForegroundColor Cyan
    & $signtool @args
    if ($LASTEXITCODE -ne 0) { throw "签名失败：$Path (exit $LASTEXITCODE)" }
}

# 可复现构建：同样的源码和依赖要打出逐字节相同的冻结运行时，RUNTIME_HASH 才对得上、增量补丁才用得上。
# PyInstaller 默认把构建时间写进 exe 的 PE 头，base_library.zip 里的模块顺序又随 Python 哈希种子变，
# 两次构建的 RUNTIME_HASH 永远不同。固定这两样（时间戳取常量：取提交时间的话每次发版也都会变）。
$env:SOURCE_DATE_EPOCH = "1704067200"
$env:PYTHONHASHSEED = "0"

$Ver = (Get-Content (Join-Path $Root "VERSION") -Raw).Trim()
$DistInstaller = Join-Path $Root "dist_installer"
if (!(Test-Path $DistInstaller)) { New-Item -ItemType Directory -Path $DistInstaller | Out-Null }
$Clock = [Diagnostics.Stopwatch]::StartNew()
function Step([string]$Text) { Write-Host ("==> [{0:mm\:ss}] {1}" -f $Clock.Elapsed, $Text) -ForegroundColor Cyan }

# 命令行版（PyInstaller）和 Linux 包都不依赖桌面版，与下面的桌面版流水线并行跑；输出各自进日志，最后汇合。
$LogDir = Join-Path $Root "build\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
function Start-Bg([string]$Name, [string]$Exe, [string[]]$ArgList) {
    $p = Start-Process -FilePath $Exe -ArgumentList $ArgList -NoNewWindow -PassThru `
        -RedirectStandardOutput (Join-Path $LogDir "$Name.out.log") -RedirectStandardError (Join-Path $LogDir "$Name.err.log")
    $null = $p.Handle   # 先取句柄，否则进程结束后拿不到 ExitCode
    return $p
}
function Wait-Bg($Proc, [string]$Name) {
    $Proc.WaitForExit()
    if ($Proc.ExitCode -ne 0) {
        Get-Content (Join-Path $LogDir "$Name.out.log"), (Join-Path $LogDir "$Name.err.log") -Tail 40 -ErrorAction SilentlyContinue
        throw "$Name 失败 (exit $($Proc.ExitCode))，日志：$LogDir"
    }
}
$CliProc = $null; $LinuxProc = $null
trap {   # 任何一步失败：连同后台构建一起停掉，不留孤儿进程
    foreach ($bp in @($CliProc, $LinuxProc)) { if ($bp -and -not $bp.HasExited) { & taskkill.exe /T /F /PID $bp.Id | Out-Null } }
    break
}
Step "后台开始：命令行版 PyInstaller、Linux 命令行包"
# 两个 PyInstaller 同时跑时各用各的缓存目录，避免抢写 bincache
$env:PYINSTALLER_CONFIG_DIR = Join-Path $Root "build\pyi-cache-cli"
$CliProc = Start-Bg "cli-pyinstaller" "python" @("-m", "PyInstaller", "--noconfirm", "`"$(Join-Path $Root 'hagent.spec')`"")
Remove-Item Env:PYINSTALLER_CONFIG_DIR
$LinuxProc = $null
if (Get-Command wsl.exe -ErrorAction SilentlyContinue) {
    # Linux 包在 WSL（或任意 x86_64 Linux）里构建：bash tools/build_cli_linux.sh dist_installer
    $wslRoot = (wsl.exe wslpath -a ($Root -replace '\\', '/')).Trim()
    $LinuxProc = Start-Bg "linux-cli" "wsl.exe" @("bash", "$wslRoot/tools/build_cli_linux.sh", "$wslRoot/dist_installer")
} else {
    Write-Host "    (没有 WSL，跳过 Linux 包：在 Linux 上运行 bash tools/build_cli_linux.sh dist_installer)" -ForegroundColor DarkYellow
}

Step "[0/5] 构建网页界面 houdini_agent/ui_web/dist/index.html"
# 单文件网页界面只在构建时生成，不进 git；依赖按 package-lock.json 安装（已装好且没变就跳过）
$WebDir = Join-Path $Root "houdini_agent\ui_web"
Push-Location $WebDir
try {
    $lock = Join-Path $WebDir "package-lock.json"
    $stamp = Join-Path $WebDir "node_modules\.package-lock.json"
    if (-not (Test-Path $stamp) -or (Get-Item $lock).LastWriteTime -gt (Get-Item $stamp).LastWriteTime) {
        npm ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw "npm ci 失败 (exit $LASTEXITCODE)" }
    }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "网页界面构建失败 (exit $LASTEXITCODE)" }
} finally { Pop-Location }

Step "[1/5] 桌面版 PyInstaller 打包"
python -m PyInstaller --noconfirm (Join-Path $Root "HoudiniAgent.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 失败 (exit $LASTEXITCODE)" }

$App = Join-Path $Root "dist\Houdini Agent\Houdini Agent.exe"
if (!(Test-Path $App)) { throw "未找到打包产物：$App" }

# 先给主程序 exe 签名（再计算运行时指纹并打进安装包、全量更新包与增量补丁包）
Sign-File $App

Step "[2/5] 计算冻结运行时指纹并生成增量补丁 HoudiniAgent-Patch-<版本>.zip"
$DistApp = Join-Path $Root "dist\Houdini Agent"
$PatchZip = Join-Path $DistInstaller ("HoudiniAgent-Patch-" + $Ver + ".zip")
python -c "import os, sys, zipfile; from pathlib import Path; from houdini_agent.utils.updater import compute_runtime_hash, PATCH_LAYER_ITEMS; src, patch_dst = Path(sys.argv[1]), Path(sys.argv[2]); rh = compute_runtime_hash(src); (src / '_internal' / 'RUNTIME_HASH').write_text(rh + '\n', encoding='utf-8'); zf = zipfile.ZipFile(patch_dst, 'w', zipfile.ZIP_DEFLATED, compresslevel=6); [zf.write(p, p.relative_to(src).as_posix()) for item in PATCH_LAYER_ITEMS for p in ([src / item] if (src / item).is_file() else (list((src / item).rglob('*')) if (src / item).is_dir() else [])) if p.is_file()]; zf.close(); print('Runtime hash:', rh[:16] + '...', '| Patch zip:', patch_dst, os.path.getsize(patch_dst))" $DistApp $PatchZip
if ($LASTEXITCODE -ne 0) { throw "生成运行时指纹或增量补丁包失败 (exit $LASTEXITCODE)" }

Step "[3/5] 生成全量静默更新包 HoudiniAgent-Full-<版本>.zip"
$FullZip = Join-Path $DistInstaller ("HoudiniAgent-Full-" + $Ver + ".zip")
python -c "import os, sys, zipfile; src, dst = sys.argv[1], sys.argv[2]; zf = zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED, compresslevel=6); [zf.write(os.path.join(dp, f), os.path.relpath(os.path.join(dp, f), src)) for dp, _, fs in os.walk(src) for f in fs]; zf.close(); print('App zip:', dst, os.path.getsize(dst))" $DistApp $FullZip
if ($LASTEXITCODE -ne 0) { throw "生成静默更新包失败 (exit $LASTEXITCODE)" }

Step "[4/5] Inno Setup 编译安装程序"
$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (!(Test-Path $iscc)) { $iscc = "$env:ProgramFiles\Inno Setup 6\ISCC.exe" }
# winget 默认按用户安装到 %LOCALAPPDATA%\Programs
if (!(Test-Path $iscc)) { $iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" }
if (!(Test-Path $iscc)) {
    throw "未找到 Inno Setup（ISCC.exe）。请先安装 Inno Setup 6：https://jrsoftware.org/isdl.php"
}
& $iscc (Join-Path $Root "installer\HoudiniAgent.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup 编译失败 (exit $LASTEXITCODE)" }

$out = Get-ChildItem (Join-Path $Root "dist_installer") -Filter "HoudiniAgent-Setup-*.exe" |
       Sort-Object LastWriteTime -Descending | Select-Object -First 1
# 给最终安装包签名
Sign-File $out.FullName
Step "[5/5] 命令行版 hagent：等后台 PyInstaller，签名、自检、打 zip"
Wait-Bg $CliProc "cli-pyinstaller"
$CliDir = Join-Path $Root "dist\hagent"
Sign-File (Join-Path $CliDir "hagent.exe")
# 自检：导入交互界面、插件等按需加载的模块（lib/ 里的依赖所需的标准库若漏收，这里直接失败）
& (Join-Path $CliDir "hagent.exe") --self-test
if ($LASTEXITCODE -ne 0) { throw "命令行版自检失败 (exit $LASTEXITCODE)" }
& (Join-Path $Root "dist\Houdini Agent\hagent.exe") --self-test
if ($LASTEXITCODE -ne 0) { throw "安装版 hagent.exe 自检失败 (exit $LASTEXITCODE)" }
# 增量更新：运行时指纹写进 _internal/RUNTIME_HASH（要在打 zip 之前），并生成补丁包和说明 json
python (Join-Path $Root "houdini_agent\utils\cli_patch.py") build $CliDir win64 $Ver $DistInstaller
if ($LASTEXITCODE -ne 0) { throw "生成命令行版补丁失败 (exit $LASTEXITCODE)" }
$CliZip = Join-Path $DistInstaller ("HoudiniAgent-CLI-" + $Ver + "-win64.zip")
python -c "import os, sys, zipfile; src, dst = sys.argv[1], sys.argv[2]; zf = zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED, compresslevel=6); [zf.write(os.path.join(dp, f), os.path.join('hagent', os.path.relpath(os.path.join(dp, f), src))) for dp, _, fs in os.walk(src) for f in fs]; zf.close(); print('CLI zip:', dst, os.path.getsize(dst))" $CliDir $CliZip
if ($LASTEXITCODE -ne 0) { throw "打包命令行版 zip 失败 (exit $LASTEXITCODE)" }
if ($LinuxProc) {
    Step "等 Linux 命令行包"
    Wait-Bg $LinuxProc "linux-cli"
    Get-Content (Join-Path $LogDir "linux-cli.out.log") -Tail 3
}
Step "全部完成"

Write-Host ""
Write-Host "安装程序已生成：$($out.FullName)" -ForegroundColor Green
Write-Host "上传到网站：python deploy/upload_installer.py `"$($out.FullName)`""
