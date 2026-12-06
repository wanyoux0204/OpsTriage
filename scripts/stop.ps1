# =====================================================================
#  OpsTriage 停止脚本：关掉 8001 / 8002 / 8080 三个服务进程
# =====================================================================
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
$ports = @(8001, 8002, 8080)

Write-Host ''
Write-Host '正在停止 OpsTriage 相关服务……' -ForegroundColor Cyan

$stopped = 0
foreach ($port in $ports) {
    $conns = @()
    try {
        $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    } catch { }

    if (-not $conns) { Write-Host "    - 端口 $port 无监听，跳过" -ForegroundColor DarkGray; continue }

    foreach ($c in $conns) {
        $proc = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
        if (-not $proc) { continue }
        # 只停本项目的 python / java，避免误杀别的程序
        if ($proc.ProcessName -notin @('python', 'java', 'pythonw')) {
            Write-Host "    ! 端口 $port 被 $($proc.ProcessName)(PID $($proc.Id)) 占用，不是本项目服务，跳过" -ForegroundColor Yellow
            continue
        }
        Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        Write-Host "    [OK] 已停止 $($proc.ProcessName)（端口 $port，PID $($proc.Id)）" -ForegroundColor Green
        $stopped++
    }
}

if ($stopped -eq 0) { Write-Host '没有需要停止的服务。' -ForegroundColor Gray }

Write-Host ''
Write-Host '说明：MySQL 服务不会被关闭，如需关闭请在「服务」里手动停 MySQL90。' -ForegroundColor DarkGray
Write-Host ''
Read-Host '按回车键退出'

