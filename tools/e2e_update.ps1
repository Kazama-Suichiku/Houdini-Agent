# ============================================================
# Houdini Agent — 自动更新端到端测试（真实构建产物 → 真实更新流程，全程本机，不访问官网）
#
# 做什么：
#   1) 用当前源码构建两个版本（临时把 VERSION 写成 -OldVersion / -NewVersion，结束后必定还原），
#      每个版本跑一次 build_installer.ps1，留下 Setup / Full / Patch 三个产物和 RUNTIME_HASH；
#   2) 每个场景：把旧版的 HoudiniAgent-Full-<旧版>.zip 解压到临时目录当作"已安装的旧版"
#      （不运行任何安装 / 卸载程序：安装包和正式版共用 AppId，会改掉本机正式安装的快捷方式和卸载项）→
#      本机 python -m http.server 提供新版产物和生成的 latest.json → 设 HA_UPDATE_MANIFEST_URL 指向它 →
#      用临时安装目录里的 hagent.exe update 走真实的 检查 → 下载 → 暂存 → 退出后由替换脚本应用 →
#      断言 _internal\VERSION、Houdini Agent.exe、qwindows.dll、update_apply.log，
#      再以 --smoke-test 启动桌面版（不启动 Houdini 协调器），确认存活 ~10 秒且新版健康检查通过；
#   3) 场景：
#      patch      清单带 patch_zip（runtime_hash 与旧版一致）→ 增量补丁
#      swap       清单只有 installer + full_zip → 全量替换
#      installer  清单只有 installer → 断言暂存为 installer 模式、文件与 sha256 正确、
#                 静默安装命令行正确；安装包本身不运行（见上），这一步用源码里的同一份 updater 驱动
#      locked     另一个进程占着安装目录里的文件 → 替换失败、安装原样保留；释放后再更新成功
#   每个场景的状态目录独立（LOCALAPPDATA / APPDATA 指向临时目录），不碰真实的 %LOCALAPPDATA%\HoudiniAgent、
#   用户设置和本机正式安装；只结束可执行文件在临时目录里的进程。结束时删除临时安装。
#
# 用法（仓库根目录）：
#   powershell -ExecutionPolicy Bypass -File tools\e2e_update.ps1
#   powershell -ExecutionPolicy Bypass -File tools\e2e_update.ps1 -KeepArtifacts
#   powershell -ExecutionPolicy Bypass -File tools\e2e_update.ps1 -SkipBuild -ArtifactsDir D:\ha_e2e\artifacts -Scenarios swap,locked
# 参数：
#   -WorkDir        临时目录（默认 D:\ha_e2e，没有 D: 盘则用 %TEMP%\ha_e2e）；结束时删除，日志在 <WorkDir>\logs
#   -ArtifactsDir   产物目录（默认 <WorkDir>\artifacts），<版本>\ 下放 Setup / Full / Patch / RUNTIME_HASH
#   -SkipBuild      不构建，直接用 -ArtifactsDir 里已有的产物
#   -KeepArtifacts  结束时保留产物目录，下次可 -SkipBuild 复用
# 前置：与 build_installer.ps1 相同（python + PyInstaller、Inno Setup 6）。退出码 0 = 全部通过。
# ============================================================
param(
    [string]$WorkDir = "",
    [string]$ArtifactsDir = "",
    [switch]$SkipBuild,
    [switch]$KeepArtifacts,
    [string]$OldVersion = "9.9.0",
    [string]$NewVersion = "9.9.1",
    [ValidateSet("patch", "swap", "installer", "locked")]
    [string[]]$Scenarios = @("patch", "swap", "installer", "locked")
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (-not $WorkDir) {
    $WorkDir = if (Test-Path "D:\") { "D:\ha_e2e" } else { Join-Path $env:TEMP "ha_e2e" }
}
if (-not $ArtifactsDir) { $ArtifactsDir = Join-Path $WorkDir "artifacts" }
$RunDir = Join-Path $WorkDir "run"
$WwwDir = Join-Path $WorkDir "www"
$LogDir = Join-Path $WorkDir "logs"
New-Item -ItemType Directory -Force -Path $WorkDir, $ArtifactsDir, $LogDir | Out-Null
Add-Type -AssemblyName System.IO.Compression.FileSystem

$Clock = [Diagnostics.Stopwatch]::StartNew()
function Step([string]$Text) { Write-Host ("==> [{0:mm\:ss}] {1}" -f $Clock.Elapsed, $Text) -ForegroundColor Cyan }
function Note([string]$Text) { Write-Host ("    " + $Text) }
function Assert([bool]$Cond, [string]$What) {
    if (-not $Cond) { throw "断言失败：$What" }
    Write-Host ("    ok  " + $What) -ForegroundColor Green
}
# 跑外部程序：输出进日志、只等它本身退出（不用 *> 重定向：PS 5.1 下原生程序的 stderr 会被当成错误抛出）
function Run-Exe([string]$Exe, [string[]]$ArgList, [string]$Log) {
    $p = Start-Process -FilePath $Exe -ArgumentList $ArgList -NoNewWindow -PassThru `
        -RedirectStandardOutput $Log -RedirectStandardError "$Log.err"
    $null = $p.Handle   # 先取句柄，否则进程结束后拿不到 ExitCode
    $p.WaitForExit()
    return $p.ExitCode
}
function Wait-Until([scriptblock]$Cond, [int]$Seconds, [string]$What) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (& $Cond) { return }
        Start-Sleep -Milliseconds 500
    }
    throw "等待超时（${Seconds}s）：$What"
}

# ---------------------------------------------------------------- 构建
function Build-Version([string]$Ver) {
    $out = Join-Path $ArtifactsDir $Ver
    if (Test-Path $out) { Remove-Item -Recurse -Force $out }
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    [IO.File]::WriteAllText((Join-Path $Root "VERSION"), "$Ver`r`n")
    $log = Join-Path $LogDir "build-$Ver.log"
    Step "构建 $Ver（build_installer.ps1，日志 $log）"
    $code = Run-Exe "powershell.exe" @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$(Join-Path $Root 'build_installer.ps1')`"") $log
    if ($code -ne 0) {
        Get-Content $log, "$log.err" -Tail 30 -ErrorAction SilentlyContinue
        throw "build_installer.ps1 失败 (exit $code)"
    }
    $di = Join-Path $Root "dist_installer"
    foreach ($f in "HoudiniAgent-Setup-$Ver.exe", "HoudiniAgent-Full-$Ver.zip", "HoudiniAgent-Patch-$Ver.zip") {
        Move-Item (Join-Path $di $f) $out
    }
    Copy-Item (Join-Path $Root "dist\Houdini Agent\_internal\RUNTIME_HASH") $out
    # 本次构建在 dist_installer 里留下的其它测试版本产物（命令行版 zip / Linux 包）不留
    Get-ChildItem $di -Filter "*-$Ver*" | Remove-Item -Force
}

# ---------------------------------------------------------------- 临时安装 / 进程
function Stop-ProcsUnder([string]$Dir) {
    # 只结束可执行文件在这个临时目录下的进程
    $prefix = [IO.Path]::GetFullPath($Dir).TrimEnd('\') + '\'
    Get-CimInstance Win32_Process | Where-Object {
        $_.ExecutablePath -and $_.ExecutablePath.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)
    } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

function Get-Ver([string]$Inst) {
    $f = Join-Path $Inst "_internal\VERSION"
    if (Test-Path $f) { return (Get-Content $f -Raw).Trim() }
    return ""
}

function Get-Tree([string]$Inst) {
    $base = [IO.Path]::GetFullPath($Inst).TrimEnd('\').Length + 1
    @(Get-ChildItem $Inst -Recurse -Force | ForEach-Object { $_.FullName.Substring($base) } |
      Where-Object { $_ -notmatch '^(config|cache|trainData)(\\|$)' -and $_ -notmatch '__pycache__' } | Sort-Object)
}

# ---------------------------------------------------------------- 本机更新源
function Get-FreePort {
    $l = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback, 0)
    $l.Start(); $port = $l.LocalEndpoint.Port; $l.Stop()
    return $port
}

function Get-Entry([string]$Name) {
    $f = Join-Path $WwwDir $Name
    [ordered]@{ url = "http://127.0.0.1:$Port/$Name"; size = (Get-Item $f).Length
                sha256 = (Get-FileHash $f -Algorithm SHA256).Hash.ToLower() }
}

function Write-Manifest([string]$Kind) {
    # Kind: patch = 安装包 + 全量包 + 补丁包；swap = 安装包 + 全量包；installer = 只有安装包
    $m = [ordered]@{
        version   = $NewVersion
        name      = "v$NewVersion"
        notes     = "e2e $Kind"
        published = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
        installer = Get-Entry "HoudiniAgent-Setup-$NewVersion.exe"
    }
    if ($Kind -ne "installer") {
        # 由 hagent.exe 真正执行更新的场景里，安装包地址指向不存在的文件：补丁 / 全量包没用上时
        # 客户端会退回安装包模式并直接运行它，那样会动到本机正式安装；改成下载失败、场景报错
        $m.installer.url = "http://127.0.0.1:$Port/not-served/HoudiniAgent-Setup-$NewVersion.exe"
        $m.full_zip = Get-Entry "HoudiniAgent-Full-$NewVersion.zip"
    }
    if ($Kind -eq "patch") {
        $pz = Get-Entry "HoudiniAgent-Patch-$NewVersion.zip"
        $pz.runtime_hash = (Get-Content (Join-Path $ArtifactsDir "$NewVersion\RUNTIME_HASH") -Raw).Trim()
        $m.patch_zip = $pz
    }
    [IO.File]::WriteAllText((Join-Path $WwwDir "latest.json"), ($m | ConvertTo-Json -Depth 5))
}

# ---------------------------------------------------------------- 场景
$Results = [ordered]@{}

function Invoke-HagentUpdate([string]$Inst, [string]$Tag) {
    $log = Join-Path $LogDir "hagent-update-$Tag.log"
    $code = Run-Exe (Join-Path $Inst "hagent.exe") @("update") $log
    Get-Content $log, "$log.err" -Encoding UTF8 | ForEach-Object { Note ("hagent> " + $_) }
    Assert ($code -eq 0) "hagent update 退出码 0（实际 $code）"
}

function Get-LogLines([string]$State) {
    $f = Join-Path $State "update_apply.log"
    if (Test-Path $f) { return @(Get-Content $f -Encoding UTF8).Count }
    return 0
}

function Wait-Helper([string]$State, [int]$FromLine) {
    # 后台替换脚本结束 = applying.lock 已删且日志里出现结论行
    $applyLog = Join-Path $State "update_apply.log"
    Wait-Until {
        (Test-Path $applyLog) -and -not (Test-Path (Join-Path $State "updates\applying.lock")) -and
        ((Get-Content $applyLog -Encoding UTF8 | Select-Object -Skip $FromLine) -match 'succeeded|update failed')
    } 240 "替换脚本完成"
    Start-Sleep -Seconds 1
    $lines = @(Get-Content $applyLog -Encoding UTF8 | Select-Object -Skip $FromLine)
    $lines | ForEach-Object { Note ("log> " + $_) }
    return $lines
}

function Assert-Installed([string]$Inst, [string]$State, [string]$Mode) {
    Assert ((Get-Ver $Inst) -eq $NewVersion) "_internal\VERSION = $NewVersion"
    Assert (Test-Path (Join-Path $Inst "Houdini Agent.exe")) "Houdini Agent.exe 存在"
    Assert (Test-Path (Join-Path $Inst "_internal\PySide6\plugins\platforms\qwindows.dll")) "qwindows.dll 存在"
    $code = Run-Exe (Join-Path $Inst "hagent.exe") @("--self-test") (Join-Path $LogDir "selftest-$Mode.log")
    Assert ($code -eq 0) "hagent.exe --self-test 通过"
    $verify = Join-Path $State "updates\pending_verify.json"
    Assert (Test-Path $verify) "pending_verify.json 已写（等新版首次健康启动）"

    # 桌面版冒烟：--smoke-test 照常起窗口，只是不启动 Houdini 协调器（不写 Houdini 集成包、不弹选择框）
    $p = Start-Process -FilePath (Join-Path $Inst "Houdini Agent.exe") -ArgumentList "--smoke-test" -PassThru
    Start-Sleep -Seconds 10
    $alive = -not $p.HasExited
    Stop-ProcsUnder $Inst
    Assert $alive "桌面版启动后 10 秒仍在运行"
    Assert (-not (Test-Path (Join-Path $State "launcher.log"))) "没有启动失败记录（launcher.log）"
    Assert (-not (Test-Path $verify)) "新版健康检查通过（pending_verify.json 已清除）"
    Assert (-not (Test-Path (Join-Path $Inst "_update_bak"))) "_update_bak 已清理"
}

function Invoke-InstallerScenario([string]$State) {
    # 安装包和正式版共用 AppId，运行它会改掉本机正式安装的快捷方式和卸载项，所以不运行：
    # 用源码里同一份 updater 做 检查 → 下载暂存，再把 apply_staged_update 的 subprocess.Popen 换成记录器，
    # 断言它会用什么命令行拉起安装包。
    $py = Join-Path $WorkDir "installer_check.py"
    [IO.File]::WriteAllText($py, @'
import json, subprocess, sys
sys.path.insert(0, sys.argv[1])
from houdini_agent.utils import updater
r = updater.check_update(timeout=10.0)
st = updater.stage_update() or {}
s = st.get("staged") or {}
argv = []
class _Rec:
    pid = 0
    def __init__(self, a, **kw):
        if not argv:            # 第一次是安装程序，后面是等它结束的后台脚本
            argv.extend(a[:5])
subprocess.Popen = _Rec
res = updater.apply_staged_update(s, relaunch=False) if s else {}
print(json.dumps({"check": r, "stage_error": st.get("error"), "staged": s, "started": res.get("started"),
                  "file_sha256": updater._file_sha256(s["path"]) if s.get("path") else "",
                  "argv": argv}, ensure_ascii=False))
'@)
    $log = Join-Path $LogDir "installer-check.log"
    $code = Run-Exe "python" @("`"$py`"", "`"$Root`"") $log
    Get-Content "$log.err" -ErrorAction SilentlyContinue | ForEach-Object { Note ("py> " + $_) }
    Assert ($code -eq 0) "updater 驱动脚本退出码 0"
    $o = Get-Content $log -Raw -Encoding UTF8 | ConvertFrom-Json
    $want = Get-Entry "HoudiniAgent-Setup-$NewVersion.exe"
    $path = Join-Path $State "updates\staged\HoudiniAgent-Setup-$NewVersion.exe"
    Assert ($o.check.has_update -and $o.check.source -eq "manifest" -and $o.check.remote_version -eq $NewVersion) "检查到 $NewVersion（来源 manifest）"
    Assert ($o.staged.mode -eq "installer") "暂存模式 installer（实际 $($o.staged.mode)；$($o.stage_error)）"
    Assert ($o.staged.path -eq $path) "暂存文件 $path"
    Assert ($o.staged.sha256 -eq $want.sha256 -and $o.file_sha256 -eq $want.sha256) "暂存安装包 sha256 = 清单 = 服务端文件（$($want.sha256.Substring(0,12))…）"
    Assert ((Get-Item $path).Length -eq $want.size) "暂存安装包大小 $($want.size)"
    $argv = @($o.argv) -join " "
    $expect = "$path /VERYSILENT /NORESTART /SUPPRESSMSGBOXES /NORELAUNCH=1"
    Assert ($o.started -and $argv -eq $expect) "静默安装命令行：$argv"
    return @("staged mode=installer sha256=$($want.sha256.Substring(0,12))…", "argv=$argv")
}

function Invoke-Scenario([string]$Name) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $base = Join-Path $RunDir $Name
    $inst = Join-Path $base "Houdini Agent"
    $local = Join-Path $base "LocalAppData"
    $state = Join-Path $local "HoudiniAgent"
    New-Item -ItemType Directory -Force -Path $local, (Join-Path $base "Roaming") | Out-Null
    $env:LOCALAPPDATA = $local
    $env:APPDATA = Join-Path $base "Roaming"
    $kind = if ($Name -eq "locked") { "swap" } else { $Name }
    Write-Manifest $kind

    if ($Name -eq "installer") {
        Step "[$Name] 检查 + 暂存（清单只有安装包）"
        $evidence = Invoke-InstallerScenario $state
        $Results[$Name] = [pscustomobject]@{ Result = "PASS"; Seconds = [int]$sw.Elapsed.TotalSeconds
                                             Versions = "staged $NewVersion"; Evidence = ($evidence -join " | ") }
        return
    }

    Step "[$Name] 旧版 $OldVersion 解压到 $inst"
    [IO.Compression.ZipFile]::ExtractToDirectory((Join-Path $ArtifactsDir "$OldVersion\HoudiniAgent-Full-$OldVersion.zip"), $inst)
    $verBefore = Get-Ver $inst
    Assert ($verBefore -eq $OldVersion) "已安装 $OldVersion"
    $evidence = @()

    if ($Name -eq "locked") {
        $held = Join-Path $inst "_internal\PySide6\plugins\platforms\qwindows.dll"
        $ready = Join-Path $base "holder.ready"
        # 占用进程本身不在安装目录里（像 Houdini 加载了目录里的文件）：替换脚本不会等它，只能在搬动时失败
        $holder = Start-Process powershell.exe -WindowStyle Hidden -PassThru -ArgumentList @(
            "-NoProfile", "-Command",
            "`$f = [IO.File]::Open('$held', 'Open', 'Read', 'Read'); Set-Content -LiteralPath '$ready' 1; Start-Sleep 600")
        try {
            Wait-Until { Test-Path $ready } 30 "占用进程打开文件"
            Step "[$Name] 另一个进程占着 qwindows.dll 时更新"
            $before = Get-Tree $inst
            $n0 = Get-LogLines $state
            Invoke-HagentUpdate $inst "$Name-1"
            $lines = Wait-Helper $state $n0
            Assert (($lines -match 'update failed').Count -gt 0) "替换失败（update failed）"
            Assert (($lines -match 'installed version left as it was').Count -gt 0) "日志：installed version left as it was"
            Assert ((Get-Ver $inst) -eq $OldVersion) "安装仍是 $OldVersion"
            $missing = @($before | Where-Object { -not (Test-Path -LiteralPath (Join-Path $inst $_)) })
            Assert ($missing.Count -eq 0) "更新前的 $($before.Count) 个文件 / 目录都还在原处"
            Assert (-not (Test-Path (Join-Path $inst "_update_bak")) -and -not (Test-Path (Join-Path $inst "_update_new"))) "没有残留 _update_bak / _update_new"
            Assert (Test-Path (Join-Path $state "updates\staged.json")) "暂存更新保留，下次再试"
            $evidence += ($lines -match 'update failed|left as it was')
        } finally {
            Stop-Process -Id $holder.Id -Force -ErrorAction SilentlyContinue
        }
        Wait-Until { -not (Get-Process -Id $holder.Id -ErrorAction SilentlyContinue) } 30 "占用进程退出"
        Step "[$Name] 释放文件后再次更新"
    } else {
        Step "[$Name] hagent update（清单：$kind）"
    }

    $n0 = Get-LogLines $state
    Invoke-HagentUpdate $inst $Name
    $lines = Wait-Helper $state $n0
    $mode = if ($Name -eq "patch") { "patch" } else { "swap" }
    Assert (($lines -match "start mode=$mode ").Count -gt 0) "替换脚本模式 $mode"
    Assert (($lines -match "$mode succeeded").Count -gt 0) "日志：$mode succeeded"
    Assert (($lines -match 'update failed|rollback error').Count -eq 0) "日志无失败 / 回滚错误"
    Assert (($lines -match 'updated HKCU').Count -eq 0) "没改任何卸载项（临时安装不是注册的那份）"
    Assert (-not (Test-Path (Join-Path $state "updates\staged.json"))) "staged.json 已清除"
    $evidence += ($lines -match 'start mode|succeeded|registry entry')
    $verAfter = Get-Ver $inst
    Assert-Installed $inst $state $kind
    Stop-ProcsUnder $base
    Remove-Item -Recurse -Force $base -ErrorAction SilentlyContinue
    $Results[$Name] = [pscustomobject]@{ Result = "PASS"; Seconds = [int]$sw.Elapsed.TotalSeconds
                                         Versions = "$verBefore -> $verAfter"; Evidence = ($evidence -join " | ") }
}

# ---------------------------------------------------------------- 主流程
$VersionFile = Join-Path $Root "VERSION"
$VersionBytes = [IO.File]::ReadAllBytes($VersionFile)
$RealKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{B7E4B9C2-3A6D-4F18-9C2E-1D5A7F0E9C44}_is1"
function Get-RealEntry { if (Test-Path $RealKey) { $e = Get-ItemProperty $RealKey; "$($e.DisplayVersion) @ $($e.InstallLocation)" } else { "(无)" } }
$RealBefore = Get-RealEntry
$SavedEnv = @{}
foreach ($k in "LOCALAPPDATA", "APPDATA", "HA_UPDATE_MANIFEST_URL", "HAGENT_TELEMETRY_OFF", "NO_PROXY", "PYTHONIOENCODING") {
    $SavedEnv[$k] = [Environment]::GetEnvironmentVariable($k, "Process")
}
$Server = $null
$Failed = $false
try {
    if (-not $SkipBuild) {
        try {
            Build-Version $OldVersion
            Build-Version $NewVersion
        } finally {
            [IO.File]::WriteAllBytes($VersionFile, $VersionBytes)
            Note "VERSION 已还原：$([Text.Encoding]::UTF8.GetString($VersionBytes).Trim())"
        }
    }
    foreach ($v in $OldVersion, $NewVersion) {
        foreach ($f in "HoudiniAgent-Setup-$v.exe", "HoudiniAgent-Full-$v.zip", "HoudiniAgent-Patch-$v.zip", "RUNTIME_HASH") {
            if (-not (Test-Path (Join-Path $ArtifactsDir "$v\$f"))) { throw "缺少产物 $ArtifactsDir\$v\$f（去掉 -SkipBuild 重新构建）" }
        }
    }
    $rtOld = (Get-Content (Join-Path $ArtifactsDir "$OldVersion\RUNTIME_HASH") -Raw).Trim()
    $rtNew = (Get-Content (Join-Path $ArtifactsDir "$NewVersion\RUNTIME_HASH") -Raw).Trim()
    Note "RUNTIME_HASH $OldVersion=$($rtOld.Substring(0,16))… $NewVersion=$($rtNew.Substring(0,16))…"

    Get-ChildItem $RunDir -Directory -ErrorAction SilentlyContinue | ForEach-Object { Stop-ProcsUnder $_.FullName }
    Remove-Item -Recurse -Force $RunDir, $WwwDir -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force -Path $RunDir, $WwwDir | Out-Null
    foreach ($f in "HoudiniAgent-Setup-$NewVersion.exe", "HoudiniAgent-Full-$NewVersion.zip", "HoudiniAgent-Patch-$NewVersion.zip") {
        New-Item -ItemType HardLink -Path (Join-Path $WwwDir $f) -Target (Join-Path $ArtifactsDir "$NewVersion\$f") | Out-Null
    }
    $Port = Get-FreePort
    Step "本机更新源 http://127.0.0.1:$Port/（$WwwDir）"
    $Server = Start-Process python -PassThru -WindowStyle Hidden -ArgumentList @(
        "-m", "http.server", "$Port", "--bind", "127.0.0.1", "--directory", "`"$WwwDir`"") `
        -RedirectStandardError (Join-Path $LogDir "http.err.log") -RedirectStandardOutput (Join-Path $LogDir "http.out.log")
    Write-Manifest "installer"
    Wait-Until { try { (Invoke-WebRequest "http://127.0.0.1:$Port/latest.json" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch { $false } } 20 "HTTP 服务就绪"

    $env:HA_UPDATE_MANIFEST_URL = "http://127.0.0.1:$Port/latest.json"
    $env:HAGENT_TELEMETRY_OFF = "1"
    $env:NO_PROXY = "127.0.0.1,localhost"
    $env:PYTHONIOENCODING = "utf-8"
    [Console]::OutputEncoding = [Text.Encoding]::UTF8

    foreach ($s in $Scenarios) {
        try {
            if ($s -eq "patch" -and $rtOld -ne $rtNew) { throw "两次构建的运行时指纹不同，增量补丁不适用（冻结运行时不可复现）" }
            Invoke-Scenario $s
        } catch {
            $Failed = $true
            Write-Host ("[$s] FAIL: " + $_) -ForegroundColor Red
            $Results[$s] = [pscustomobject]@{ Result = "FAIL"; Seconds = 0; Versions = ""; Evidence = "$_" }
            Stop-ProcsUnder (Join-Path $RunDir $s)
        }
    }
} catch {
    $Failed = $true
    Write-Host ("FAIL: " + $_) -ForegroundColor Red
} finally {
    foreach ($k in $SavedEnv.Keys) { [Environment]::SetEnvironmentVariable($k, $SavedEnv[$k], "Process") }
    if ($Server -and -not $Server.HasExited) { Stop-Process -Id $Server.Id -Force -ErrorAction SilentlyContinue }
    Get-ChildItem $RunDir -Directory -ErrorAction SilentlyContinue | ForEach-Object { Stop-ProcsUnder $_.FullName }
    Remove-Item -Recurse -Force $RunDir, $WwwDir, (Join-Path $WorkDir "installer_check.py") -ErrorAction SilentlyContinue
    if (-not $KeepArtifacts) { Remove-Item -Recurse -Force $ArtifactsDir -ErrorAction SilentlyContinue }
}

$RealAfter = Get-RealEntry
if ($RealAfter -ne $RealBefore) { $Failed = $true; Write-Host "本机正式安装的卸载项被改动：$RealBefore -> $RealAfter" -ForegroundColor Red }
else { Note "本机正式安装的卸载项未改动：$RealAfter" }
Step "结果（总耗时 $([int][Math]::Floor($Clock.Elapsed.TotalMinutes)) 分 $($Clock.Elapsed.Seconds) 秒，日志 $LogDir）"
$Results.GetEnumerator() | ForEach-Object {
    $r = $_.Value
    $color = if ($r.Result -eq "PASS") { "Green" } else { "Red" }
    Write-Host ("  {0,-10} {1}  {2,4}s  {3}" -f $_.Key, $r.Result, $r.Seconds, $r.Versions) -ForegroundColor $color
    Write-Host ("             " + $r.Evidence)
}
if ($Failed -or $Results.Count -ne $Scenarios.Count) { exit 1 }
exit 0
