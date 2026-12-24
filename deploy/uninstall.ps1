<#
.SYNOPSIS
  NetPivot 卸载辅助：移除开机自启动并停止托盘与后台服务（默认保留 data 数据目录）

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\deploy\uninstall.ps1
  powershell -ExecutionPolicy Bypass -File .\deploy\uninstall.ps1 -PurgeData
#>
[CmdletBinding()]
param(
  [switch]$PurgeData
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Write-Step([string]$msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

Write-Step '移除开机自启动'
$pyExe = $null
$pyArgs = @()
$cmd = Get-Command python -ErrorAction SilentlyContinue
if ($cmd) {
  $pyExe = $cmd.Source
} else {
  $launcher = Get-Command py -ErrorAction SilentlyContinue
  if ($launcher) { $pyExe = $launcher.Source; $pyArgs = @('-3') }
}
if ($pyExe) {
  try { & $pyExe @pyArgs -m netpivot.tray --uninstall-autostart } catch { Write-Host "    移除自启动失败：$_" -ForegroundColor Yellow }
} else {
  Write-Host '    未找到 Python，尝试直接删除注册表项' -ForegroundColor Yellow
  try {
    Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'NetPivot' -ErrorAction Stop
  } catch { Write-Host '    注册表项不存在或已移除' }
}

Write-Step '停止托盘与后台服务'
$procs = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -and ($_.CommandLine -like '*netpivot_tray.py*' -or $_.CommandLine -like '*-m netpivot*' -or $_.CommandLine -like '*netpivot.tray*') }
if ($procs) {
  foreach ($p in $procs) {
    try {
      Write-Host "    结束进程 PID $($p.ProcessId)"
      Stop-Process -Id $p.ProcessId -Force
    } catch { Write-Host "    结束失败：$_" -ForegroundColor Yellow }
  }
} else {
  Write-Host '    没有正在运行的 NetPivot 进程'
}

if ($PurgeData) {
  Write-Step '删除数据目录（不可恢复）'
  $dataDir = Join-Path $Root 'data'
  $answer = Read-Host "确认删除 $dataDir 及其全部内容？输入 YES 确认"
  if ($answer -eq 'YES') {
    Remove-Item -LiteralPath $dataDir -Recurse -Force
    Write-Host '    数据目录已删除' -ForegroundColor Green
  } else {
    Write-Host '    已取消，数据目录保留'
  }
}

Write-Host "`n完成。程序目录仍保留在 $Root，可随时重新执行 deploy\install.ps1 恢复运行。" -ForegroundColor Green
