<#
.SYNOPSIS
  在干净的 Windows Sandbox 中验证 Chat Journal EXE，并把脱敏报告回传。

.DESCRIPTION
  用法（两种模式）：

  1) 在宿主机生成沙箱配置（会把当前目录映射到沙箱 C:\Smoke，只读）：
       powershell -ExecutionPolicy Bypass -File packaging\sandbox_smoke.ps1 -WriteConfig

     然后双击生成的 ChatJournalSandbox.wsb，启动 Windows Sandbox。

  2) 在沙箱内运行本脚本（Windows Sandbox 默认自带 PowerShell 5.1）：
       powershell -ExecutionPolicy Bypass -File C:\Smoke\packaging\sandbox_smoke.ps1 `
         -Exe C:\Smoke\dist\ChatJournal-<版本>-windows-x64.exe `
         -Out C:\Smoke\sandbox-report.json

  脚本做两件事：EXE --diagnose --no-open（校验 JSON 与版本、无 jieba 警告），
  EXE --demo --no-open --port 0（读取服务地址并轮询 /api/health），
  最后把结果写入 -Out 指定的 JSON（沙箱映射目录可回传宿主机）。
  报告只含版本、字段、布尔结果与启动输出尾部，不含密钥或消息正文。
#>
param(
    [string]$Exe = "",
    [string]$Out = "",
    [switch]$WriteConfig
)

$ErrorActionPreference = "Stop"

function Get-DefaultExe {
    $dist = Join-Path (Split-Path -Parent $PSScriptRoot) "dist"
    $file = Get-ChildItem -Path $dist -Filter "ChatJournal-*-windows-x64.exe" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($null -eq $file) { throw "dist 下没有找到 ChatJournal-*-windows-x64.exe" }
    return $file.FullName
}

function Stop-Tree([int]$ProcessId) {
    try { taskkill /F /T /PID $ProcessId | Out-Null } catch { }
}

if ($WriteConfig) {
    $source = Resolve-Path (Join-Path (Split-Path -Parent $PSScriptRoot) ".")
    $config = Join-Path (Get-Location) "ChatJournalSandbox.wsb"
    $text = @"
<WindowsSandbox>
  <MappedFolders>
    <MappedFolder>
      <HostFolder>$source</HostFolder>
      <SandboxFolder>C:\Smoke</SandboxFolder>
      <ReadOnly>false</ReadOnly>
    </MappedFolder>
  </MappedFolders>
  <LogonCommand>
    <Command>powershell -ExecutionPolicy Bypass -File C:\Smoke\packaging\sandbox_smoke.ps1 -Out C:\Smoke\sandbox-report.json</Command>
  </LogonCommand>
</WindowsSandbox>
"@
    Set-Content -Path $config -Value $text -Encoding UTF8
    Write-Host "已生成 $config（映射 $source → C:\Smoke，启动沙箱会自动运行验证）"
    exit 0
}

if ([string]::IsNullOrWhiteSpace($Exe)) { $Exe = Get-DefaultExe }
if (-not (Test-Path $Exe)) { throw "EXE 不存在：$Exe" }
if ([string]::IsNullOrWhiteSpace($Out)) {
    $Out = Join-Path (Split-Path -Parent $Exe) "sandbox-report.json"
}

$started = Get-Date
$report = [ordered]@{
    format     = "chat-journal-sandbox-smoke-v1"
    generated  = (Get-Date).ToString("s") + "Z"
    executable = $Exe
    checks     = @()
}

# --- 1. --diagnose -----------------------------------------------------------
$diagOut = Join-Path $env:TEMP "chat-journal-diagnose.json"
$diagErr = Join-Path $env:TEMP "chat-journal-diagnose.err"
$version = $null
$diagOk = $false
$problems = @()
try {
    $proc = Start-Process -FilePath $Exe -ArgumentList "--diagnose", "--no-open" `
        -RedirectStandardOutput $diagOut -RedirectStandardError $diagErr `
        -PassThru -Wait -NoNewWindow
    $body = Get-Content -Path $diagOut -Raw -Encoding UTF8
    $json = $body | ConvertFrom-Json
    $version = $json.app.version
    if ($proc.ExitCode -ne 0) { $problems += "退出码 $($proc.ExitCode)" }
    if ($json.format -ne "chat-journal-diagnostics-v1") { $problems += "format 字段不正确" }
    if ($null -eq $json.discovery.wechat) { $problems += "discovery 缺少 wechat" }
    $stderrText = ""
    if (Test-Path $diagErr) { $stderrText = Get-Content -Path $diagErr -Raw -Encoding UTF8 }
    if ($stderrText -match "SyntaxWarning" -or $stderrText -match "jieba") {
        $problems += "stderr 出现 jieba / SyntaxWarning 警告"
    }
    $diagOk = ($problems.Count -eq 0)
} catch {
    $problems += "无法解析 --diagnose 输出：$($_.Exception.Message)"
}

$report.checks += [ordered]@{
    name     = "diagnose"
    ok       = $diagOk
    version  = $version
    problems = $problems
}

# --- 2. --demo 健康检查 ------------------------------------------------------
$demoOut = Join-Path $env:TEMP "chat-journal-demo.out"
$demoErr = Join-Path $env:TEMP "chat-journal-demo.err"
$demoOk = $false
$url = $null
$health = $null
$proc = $null
try {
    $proc = Start-Process -FilePath $Exe -ArgumentList "--demo", "--no-open", "--port", "0" `
        -RedirectStandardOutput $demoOut -RedirectStandardError $demoErr `
        -PassThru -NoNewWindow
    $deadline = (Get-Date).AddSeconds(180)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 500
        if (Test-Path $demoOut) {
            $match = Select-String -Path $demoOut -Pattern "http://[^\s]+" -Encoding UTF8 |
                Select-Object -First 1
            if ($match) { $url = $match.Matches[0].Value; break }
        }
        if ($proc.HasExited) { break }
    }
    if ($url) {
        $health = Invoke-RestMethod -Uri ($url.TrimEnd("/") + "/api/health") -TimeoutSec 30
        $demoOk = [bool]$health.ok
    }
} catch {
    $health = @{ error = $_.Exception.Message }
} finally {
    if ($null -ne $proc) { Stop-Tree $proc.Id }
}

$report.checks += [ordered]@{
    name   = "demo_health"
    ok     = $demoOk
    url    = $url
    health = $health
}

$report.passed = ($diagOk -and $demoOk)
$report.duration_s = [Math]::Round(((Get-Date) - $started).TotalSeconds, 1)
$report | ConvertTo-Json -Depth 8 | Set-Content -Path $Out -Encoding UTF8
Write-Host ("沙箱验证" + $(if ($report.passed) { "通过" } else { "未通过" }) + "：" + $Out)
if ($report.passed) { exit 0 } else { exit 1 }
