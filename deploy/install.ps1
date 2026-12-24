<#
.SYNOPSIS
  NetPivot 一键部署：安装依赖 → 初始化数据目录 → 注册开机自启动 → 启动托盘（服务常驻 + Watchdog 守护）

.DESCRIPTION
  部署后的运行形态与当前机器一致：
  - 托盘图标常驻系统托盘（打开界面 / 采集快照 / 重启服务 / 打开数据与日志目录 / 开机自启动开关 / 退出）
  - Watchdog 自动拉起并守护 FastAPI 服务，进程退出或健康检查连续失败时自动重启
  - 开机自启动通过当前用户注册表 Run 项（HKCU）实现，登录后自动拉起托盘

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\deploy\install.ps1
  powershell -ExecutionPolicy Bypass -File .\deploy\install.ps1 -Port 8800 -SkipDeps
  powershell -ExecutionPolicy Bypass -File .\deploy\install.ps1 -NoAutostart -NoStart
#>
[CmdletBinding()]
param(
  [int]$Port = 8800,
  [string]$BindHost = '127.0.0.1',
  [string[]]$ExtraHost = @(),
  [switch]$SkipDeps,
  [switch]$NoAutostart,
  [switch]$NoStart
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Write-Step([string]$msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Write-Ok([string]$msg) { Write-Host "    $msg" -ForegroundColor Green }

# ---------- 1) Python 环境 ----------
Write-Step '检查 Python 环境'
$pyExe = $null
$pyArgs = @()
$cmd = Get-Command python -ErrorAction SilentlyContinue
if ($cmd) {
  $pyExe = $cmd.Source
} else {
  $launcher = Get-Command py -ErrorAction SilentlyContinue
  if ($launcher) { $pyExe = $launcher.Source; $pyArgs = @('-3') }
}
if (-not $pyExe) { throw '未找到 Python，请先安装 Python 3.10+ 并加入 PATH（https://www.python.org/downloads/）' }
$ver = & $pyExe @pyArgs -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$ver -lt [version]'3.10') { throw "Python 版本过低（$ver），需要 3.10 及以上" }
Write-Ok "Python $ver -> $pyExe"

# ---------- 2) 依赖 ----------
if (-not $SkipDeps) {
  Write-Step '安装依赖（requirements.txt）'
  & $pyExe @pyArgs -m pip install --disable-pip-version-check -r (Join-Path $Root 'requirements.txt')
  if ($LASTEXITCODE -ne 0) { throw '依赖安装失败' }
  Write-Ok '依赖已就绪'
} else {
  Write-Step '已跳过依赖安装（-SkipDeps）'
}

# ---------- 3) 初始化数据目录 ----------
Write-Step '初始化数据目录与数据库结构'
& $pyExe @pyArgs -c "from netpivot import db; db.init_db(); print('data 目录已就绪')"
if ($LASTEXITCODE -ne 0) { throw '初始化失败' }

# ---------- 4) 开机自启动 ----------
if (-not $NoAutostart) {
  Write-Step '注册开机自启动（当前用户登录时自动拉起托盘）'
  $extraArgs = @()
  foreach ($h in $ExtraHost) { if ($h) { $extraArgs += @('--extra-host', $h) } }
  & $pyExe @pyArgs -m netpivot.tray --install-autostart --host $BindHost --port $Port @extraArgs
  if ($LASTEXITCODE -ne 0) { throw '注册开机自启动失败' }
  Write-Ok '已写入 HKCU\Software\Microsoft\Windows\CurrentVersion\Run\NetPivot'
} else {
  Write-Step '已跳过开机自启动（-NoAutostart）'
}

# ---------- 5) 启动托盘（服务常驻） ----------
if (-not $NoStart) {
  Write-Step '启动托盘与后台服务'
  $pythonw = Join-Path (Split-Path $pyExe -Parent) 'pythonw.exe'
  if (-not (Test-Path $pythonw)) { $pythonw = $pyExe }
  $trayArgs = @((Join-Path $Root 'netpivot_tray.py'), '--autostart', '--host', $BindHost, '--port', "$Port")
  foreach ($h in $ExtraHost) { if ($h) { $trayArgs += @('--extra-host', $h) } }
  Start-Process -FilePath $pythonw -WorkingDirectory $Root -ArgumentList $trayArgs
  $deadline = (Get-Date).AddSeconds(60)
  $healthy = $false
  while ((Get-Date) -lt $deadline) {
    try {
      $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 3
      if ($resp.StatusCode -eq 200) { $healthy = $true; break }
    } catch { Start-Sleep -Seconds 2 }
  }
  if ($healthy) {
    Write-Ok "服务已启动：http://127.0.0.1:$Port"
  } else {
    Write-Host "    服务尚未就绪，请查看 data\logs\tray.log 与 data\logs\server.log" -ForegroundColor Yellow
  }
} else {
  Write-Step '已跳过启动（-NoStart），可稍后手动执行：pythonw netpivot_tray.py --autostart'
}

Write-Host "`n部署完成。" -ForegroundColor Green
Write-Host "  访问地址：http://127.0.0.1:$Port"
Write-Host "  托盘菜单：打开界面 / 采集快照 / 重启服务 / 打开数据与日志目录 / 开机自启动 / 退出"
Write-Host "  换机迁移：登录后进入「系统维护 → 备份与恢复 → 整机迁移」导出/导入迁移包"
Write-Host "  卸载自启动：powershell -ExecutionPolicy Bypass -File .\deploy\uninstall.ps1"
