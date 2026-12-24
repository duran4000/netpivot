<#
.SYNOPSIS
  NetPivot 本机一键更新（在运行服务的机器上执行）：拉取 GitHub 最新代码 → 覆盖代码（保留 data）→ 重启托盘与服务

.DESCRIPTION
  与 deploy/update-remote.ps1 的区别：本脚本直接在 NetPivot 所在主机上运行，无需另一台机器 SSH。
  适用于远端主机（如 10.29.219.207）本地双击/命令行执行，或通过 SSH 执行。

  1. git fetch（可经本机 socks5 代理）+ reset --hard 到指定分支
  2. 结束旧托盘/服务进程，并通过计划任务在交互桌面重新拉起托盘（Watchdog 随之启动服务）
  3. 轮询等待服务就绪，输出远端 HEAD、监听地址与 /api/health 结果

  说明：data/ 目录（数据库、主密钥、快照、日志）不受影响。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\deploy\update-local.ps1
  powershell -ExecutionPolicy Bypass -File .\deploy\update-local.ps1 -NoRestart
  powershell -ExecutionPolicy Bypass -File .\deploy\update-local.ps1 -Proxy http://127.0.0.1:7890
  powershell -ExecutionPolicy Bypass -File .\deploy\update-local.ps1 -Port 8800 -Branch main
#>
[CmdletBinding()]
param(
  [string]$RepoPath = '',
  [string]$Branch = 'main',
  [string]$Proxy = 'socks5h://127.0.0.1:8848',
  [int]$Port = 8800,
  [switch]$NoRestart
)

$ErrorActionPreference = 'Stop'
if (-not $RepoPath) { $RepoPath = Split-Path -Parent $PSScriptRoot }
Set-Location $RepoPath

function Write-Step([string]$msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Write-Ok([string]$msg) { Write-Host "    $msg" -ForegroundColor Green }
function Write-Warn2([string]$msg) { Write-Host "    $msg" -ForegroundColor Yellow }

# Windows PowerShell 5.1 在 ErrorActionPreference=Stop 时，原生命令写到 stderr 的内容会被当成终止错误，
# 因此调用 git 等外部命令时临时改为 Continue，用退出码判断成败。
function Invoke-Native([string[]]$CmdArgs) {
  $prev = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  $exe = $CmdArgs[0]
  $rest = @($CmdArgs | Select-Object -Skip 1)
  try {
    $out = @(& $exe @rest 2>&1 | ForEach-Object { $_.ToString() })
    $code = $LASTEXITCODE
  } finally {
    $ErrorActionPreference = $prev
  }
  return [pscustomobject]@{ Code = $code; Output = (($out | Out-String).Trim()) }
}

# ---------- 1) 拉取最新代码 ----------
Write-Step "拉取 $Branch（目录 $RepoPath，代理 $Proxy）"
$fix = Invoke-Native @('git', 'remote', 'set-url', 'origin', 'https://github.com/duran4000/netpivot.git')
if ($fix.Code -ne 0) { Write-Warn2 "修正 origin 失败（忽略）：$($fix.Output)" }

# schannelCheckRevoke=false：Git for Windows 默认联网校验证书吊销（CRL/OCSP），
# 主机不能直连公网（需走代理）时会报 CRYPT_E_REVOCATION_OFFLINE 或卡住，故关闭吊销检查
$fetchArgs = @('-c', 'http.schannelCheckRevoke=false', 'fetch', 'origin', $Branch, '--prune')
if ($Proxy) { $fetchArgs = @('-c', "http.proxy=$Proxy") + $fetchArgs }
$fetch = Invoke-Native (@('git') + $fetchArgs)
if ($fetch.Code -ne 0) {
  throw "git fetch 失败：`n$($fetch.Output)`n提示：确认本机代理 $Proxy 可用，或改用 -Proxy http://127.0.0.1:端口"
}

$reset = Invoke-Native @('git', 'reset', '--hard', "origin/$Branch")
if ($reset.Code -ne 0) { throw "git reset 失败：`n$($reset.Output)" }

$rev = Invoke-Native @('git', 'log', '--oneline', '-1')
if ($rev.Code -ne 0) { throw "读取版本失败：`n$($rev.Output)" }
$logLine = ($rev.Output -split "`r?`n" | Where-Object { $_ -match '^[0-9a-f]{7,}\s+\S' } | Select-Object -Last 1)
if (-not $logLine) { $logLine = ($rev.Output -split "`r?`n" | Select-Object -Last 1) }
$logLine = $logLine.Trim()
Write-Ok $logLine

$st = Invoke-Native @('git', 'status', '--short')
if ($st.Output) { Write-Warn2 "工作区存在未提交改动：`n$($st.Output)" }

if ($NoRestart) {
  Write-Step '已跳过重启（-NoRestart）'
  Write-Host "`n完成：代码已更新，服务将在下次重启/开机后生效。" -ForegroundColor Green
  return
}

# ---------- 2) 重启托盘与服务 ----------
Write-Step '重启托盘与服务（交互桌面）'
& taskkill /f /im pythonw.exe 2>$null | Out-Null
Start-Sleep -Seconds 3

$pythonw = ''
$cands = @()
$cmd = Get-Command pythonw -ErrorAction SilentlyContinue
if ($cmd) { $cands += $cmd.Source }
$py = Get-Command python -ErrorAction SilentlyContinue
if ($py) { $cands += (Join-Path (Split-Path $py.Source -Parent) 'pythonw.exe') }
$cands += @('D:\Python314\pythonw.exe', 'C:\Python314\pythonw.exe')
foreach ($c in $cands) { if ($c -and (Test-Path $c)) { $pythonw = $c; break } }
if (-not $pythonw) { throw '未找到 pythonw.exe，请检查 Python 安装' }
Write-Ok "pythonw：$pythonw"

$bat = Join-Path $env:TEMP 'np_start_tray.bat'
$content = @(
  '@echo off',
  ('cd /d "' + $RepoPath + '"'),
  ('start "" "' + $pythonw + '" "' + (Join-Path $RepoPath 'netpivot_tray.py') + '" --autostart --host 127.0.0.1 --port ' + $Port)
)
Set-Content -LiteralPath $bat -Value $content -Encoding ASCII

# 通过临时计划任务在交互桌面拉起托盘（SSH 等非交互会话下也能显示托盘并正常启动服务）
$task = 'NetPivotRestartOnce'
$prevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
schtasks /create /tn $task /tr "`"$bat`"" /sc onlogon /f 2>$null | Out-Null
$taskOk = ($LASTEXITCODE -eq 0)
if ($taskOk) {
  schtasks /run /tn $task 2>$null | Out-Null
} else {
  Start-Process -FilePath $bat -WindowStyle Hidden
}
$ErrorActionPreference = $prevEap

$healthy = $false
$healthBody = ''
$deadline = (Get-Date).AddSeconds(45)
while ((Get-Date) -lt $deadline) {
  try {
    $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 3
    if ($resp.StatusCode -eq 200) {
      $healthBody = $resp.Content
      if ($healthBody -match '"ok"\s*:\s*true') { $healthy = $true; break }
    }
  } catch { }
  Start-Sleep -Seconds 2
}

$prevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
if ($taskOk) { schtasks /delete /tn $task /f 2>$null | Out-Null }
$ErrorActionPreference = $prevEap
Remove-Item -LiteralPath $bat -Force -ErrorAction SilentlyContinue

# ---------- 3) 汇总 ----------
Write-Host ''
if ($healthy) {
  Write-Host "更新完成：本机 HEAD=$logLine" -ForegroundColor Green
  Write-Host "健康检查：$healthBody" -ForegroundColor Green
} else {
  Write-Warn2 "更新已执行，但健康检查未通过，请查看 data\logs\tray.log 与 server.log"
  if ($healthBody) { Write-Warn2 "最后一次响应：$healthBody" }
}

$prevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$listen = netstat -ano 2>$null | Select-String (':' + $Port + '\s') | Select-String 'LISTENING'
$ErrorActionPreference = $prevEap
if ($listen) {
  foreach ($l in $listen) { Write-Host ('    ' + ($l.ToString().Trim() -replace '\s+', ' ')) -ForegroundColor DarkGray }
} else {
  Write-Warn2 "端口 $Port 未在监听"
}
