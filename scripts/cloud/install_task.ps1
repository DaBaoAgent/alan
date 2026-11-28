# 注册/卸载 Alan 云主机调度器（开机自启、无控制台）
#
#   .\install_task.ps1            # 安装并立即启动
#   .\install_task.ps1 -Remove    # 停止并卸载
#   .\install_task.ps1 -Restart   # 重启一次（改完 config 后用）

param(
    [switch]$Remove,
    [switch]$Restart
)

$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$vbs = Join-Path $here 'start_sched.vbs'
$taskName = 'AlanCloudScheduler'

if (-not (Test-Path -LiteralPath $vbs)) {
    throw "找不到 $vbs"
}

function Get-SchedProcess {
    Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
        Where-Object { $_.CommandLine -like '*sched.py*watch*' }
}

if ($Remove) {
    schtasks /Delete /TN $taskName /F 2>$null | Out-Null
    Get-SchedProcess | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
    Write-Output "已卸载任务 $taskName 并结束调度进程"
    return
}

if ($Restart) {
    Get-SchedProcess | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
    Start-Sleep -Seconds 2
    Start-Process -FilePath 'wscript.exe' -ArgumentList "`"$vbs`""
    Write-Output "已重启调度进程"
    return
}

# 已存在就先删，保证参数更新生效
schtasks /Delete /TN $taskName /F 2>$null | Out-Null
$tr = "wscript.exe `"$vbs`""
schtasks /Create /TN $taskName /TR $tr /SC ONLOGON /RL LIMITED /F | Out-Null
schtasks /Query /TN $taskName | Out-Null

if (-not (Get-SchedProcess)) {
    Start-Process -FilePath 'wscript.exe' -ArgumentList "`"$vbs`""
    Start-Sleep -Seconds 2
}

Write-Output "已注册计划任务 $taskName（登录时自启），并已拉起调度进程"
Write-Output "查看：Get-Content '$here\logs\sched-$(Get-Date -Format yyyyMMdd).log' -Tail 20"
