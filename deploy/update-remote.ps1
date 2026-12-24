<#
.SYNOPSIS
  NetPivot 远端一键更新：拉取 GitHub 最新代码 → 覆盖远端代码（保留 data）→ 重启托盘与服务

.DESCRIPTION
  在本机（开发机）执行，通过 SSH 操作远端：
  1. 可选：先把本地提交推送到 GitHub（-Push）
  2. 远端 git fetch（可走远端 socks5 代理）+ reset --hard 到指定分支
  3. 结束旧托盘/服务进程，并通过计划任务在交互桌面重新拉起托盘（Watchdog 随之启动服务）
  4. 输出远端 HEAD、监听端口与 /api/health 结果

  说明：远端 data/ 目录（数据库、主密钥、快照、日志）不受影响；不使用 git clone 是为了避免覆盖数据目录。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\deploy\update-remote.ps1
  powershell -ExecutionPolicy Bypass -File .\deploy\update-remote.ps1 -Push
  powershell -ExecutionPolicy Bypass -File .\deploy\update-remote.ps1 -RemoteHost 100.64.0.3 -SshPort 2222 -User tu.work
  powershell -ExecutionPolicy Bypass -File .\deploy\update-remote.ps1 -NoRestart
#>
[CmdletBinding()]
param(
  [string]$RemoteHost = '100.64.0.3',
  [int]$SshPort = 2222,
  [string]$User = 'tu.work',
  [string]$SshKey = '',
  [string]$RepoPath = 'd:\proc\netpivot',
  [string]$Branch = 'main',
  [string]$Proxy = 'socks5h://127.0.0.1:8848',
  [int]$Port = 8800,
  [switch]$Push,
  [string]$LocalProxy = 'http://127.0.0.1:7888',
  [switch]$NoRestart
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Write-Step([string]$msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Write-Ok([string]$msg) { Write-Host "    $msg" -ForegroundColor Green }
function Write-Warn2([string]$msg) { Write-Host "    $msg" -ForegroundColor Yellow }

$sshTarget = "$User@$RemoteHost"
$sshArgs = @('-p', "$SshPort", '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=no',
             '-o', 'ConnectTimeout=15')
if ($SshKey) { $sshArgs += @('-i', $SshKey) }
$sshArgs += $sshTarget

# 说明：Windows PowerShell 5.1 在 ErrorActionPreference=Stop 时，原生命令写到 stderr 的内容
# 会被当成终止错误，因此调用外部的 ssh/git 时临时改为 Continue，用退出码判断成败。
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

function Invoke-Remote([string]$Command, [int]$TimeoutSec = 300) {
  return Invoke-Native (@('ssh') + $sshArgs + @($Command))
}

function Invoke-RemoteScript([string]$Script, [int]$TimeoutSec = 300) {
  $b64 = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($Script))
  return Invoke-Native (@('ssh') + $sshArgs + @("powershell -NoProfile -ExecutionPolicy Bypass -EncodedCommand $b64"))
}

# ---------- 0) 连通性 ----------
Write-Step "连接远端 $sshTarget (端口 $SshPort)"
$probe = Invoke-RemoteScript 'Write-Output ("HOST=" + $env:COMPUTERNAME + " USER=" + $env:USERNAME)'
if ($probe.Code -ne 0) { throw "SSH 连接失败：$($probe.Output)" }
Write-Ok $probe.Output

# ---------- 1) 可选：本地推送 ----------
if ($Push) {
  Write-Step "推送本地提交到 GitHub（$Branch）"
  $pushArgs = @('push')
  if ($LocalProxy) { $pushArgs = @('-c', "http.proxy=$LocalProxy") + $pushArgs }
  $pushArgs += @('origin', $Branch)
  $pushRes = Invoke-Native (@('git') + $pushArgs)
  if ($pushRes.Code -ne 0) { throw "git push 失败：`n$($pushRes.Output)" }
  $pushText = $pushRes.Output
  $pushTail = ($pushText -split "`n" | Select-Object -Last 2) -join ' '
  Write-Ok $pushTail
} else {
  Write-Step '跳过本地推送（如需先推送请加 -Push）'
}

# ---------- 2) 远端更新代码 ----------
Write-Step "远端拉取 $Branch（代理 $Proxy）"
$updateCmd = 'cd /d "' + $RepoPath + '" && ' +
  'git remote set-url origin https://github.com/duran4000/netpivot.git && ' +
  "git -c http.proxy=$Proxy -c http.schannelCheckRevoke=false fetch origin $Branch --prune && " +
  "git reset --hard origin/$Branch && " +
  'git rev-parse --short HEAD && git log --oneline -1 && git status --short'
$update = Invoke-Remote $updateCmd 600
if ($update.Code -ne 0) {
  throw "远端更新失败：`n$($update.Output)`n提示：确认远端 socks5 代理 $Proxy 可用，或改用 -Proxy http://127.0.0.1:端口"
}
$logLine = ($update.Output -split "`r?`n" | Where-Object { $_ -match '^[0-9a-f]{7,}\s+\S' } | Select-Object -Last 1)
if (-not $logLine) { $logLine = ($update.Output -split "`r?`n" | Select-Object -Last 1) }
Write-Ok $logLine.Trim()

if ($NoRestart) {
  Write-Step '已跳过重启（-NoRestart）'
  Write-Host "`n完成：代码已更新，服务将在下次重启/开机后生效。" -ForegroundColor Green
  return
}

# ---------- 3) 重启远端托盘与服务 ----------
Write-Step '重启远端托盘与服务（交互桌面）'
$restartScript = @'
$ErrorActionPreference = 'Continue'
$repo = '__REPO__'
$port = __PORT__
taskkill /f /im pythonw.exe 2>$null | Out-Null
Start-Sleep -Seconds 3

$pythonw = ''
$cands = @()
$cmd = Get-Command pythonw -ErrorAction SilentlyContinue
if ($cmd) { $cands += $cmd.Source }
$py = Get-Command python -ErrorAction SilentlyContinue
if ($py) { $cands += (Join-Path (Split-Path $py.Source -Parent) 'pythonw.exe') }
$cands += @('D:\Python314\pythonw.exe', 'C:\Python314\pythonw.exe')
foreach ($c in $cands) { if ($c -and (Test-Path $c)) { $pythonw = $c; break } }
if (-not $pythonw) { Write-Output 'ERROR=pythonw_not_found'; exit 2 }

$bat = Join-Path $env:TEMP 'np_start_tray.bat'
$content = @(
  '@echo off',
  ('cd /d ' + $repo),
  ('start "" "' + $pythonw + '" "' + (Join-Path $repo 'netpivot_tray.py') + '" --autostart --host 127.0.0.1 --port ' + $port)
)
Set-Content -LiteralPath $bat -Value $content -Encoding ASCII
schtasks /create /tn NetPivotRestartOnce /tr "$bat" /sc onlogon /f 2>$null | Out-Null
schtasks /run /tn NetPivotRestartOnce 2>$null | Out-Null
Start-Sleep -Seconds 14
schtasks /delete /tn NetPivotRestartOnce /f 2>$null | Out-Null
Remove-Item -LiteralPath $bat -Force -ErrorAction SilentlyContinue

$health = 'ERR'
try { $health = (Invoke-WebRequest "http://127.0.0.1:$port/api/health" -UseBasicParsing -TimeoutSec 8).Content } catch { $health = 'ERR:' + $_.Exception.Message }
Write-Output ('HEALTH=' + $health)
$lines = netstat -ano | Select-String (':' + $port + '\s') | Select-String 'LISTENING'
foreach ($l in $lines) { Write-Output ('LISTEN=' + ($l.ToString().Trim() -replace '\s+', ' ')) }
Write-Output 'DONE'
'@
$restartScript = $restartScript.Replace('__REPO__', $RepoPath).Replace('__PORT__', "$Port")
$restart = Invoke-RemoteScript $restartScript 180
Write-Host $restart.Output

# ---------- 4) 汇总 ----------
$healthLine = ($restart.Output -split "`r?`n" | Where-Object { $_ -like 'HEALTH=*' } | Select-Object -First 1)
$headLine = $logLine.Trim()
Write-Host ''
if ($restart.Code -eq 0 -and $healthLine -match '"ok"\s*:\s*true') {
  Write-Host "更新完成：远端 HEAD=$headLine" -ForegroundColor Green
  Write-Host "健康检查：$($healthLine -replace '^HEALTH=','')" -ForegroundColor Green
} else {
  Write-Host "更新已执行，但健康检查未通过，请查看远端 data\logs\tray.log 与 server.log" -ForegroundColor Yellow
  Write-Host "远端输出：`n$($restart.Output)" -ForegroundColor Yellow
}
