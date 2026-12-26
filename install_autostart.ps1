# Starts the agent hidden with Windows and at each login, and restarts it if it stops.
$ErrorActionPreference = 'Stop'
$user = "$env:USERDOMAIN\$env:USERNAME"
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('Administrators')
if (-not $admin) {
    Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    return
}
$exe = "$PSScriptRoot\.venv\Scripts\pythonw.exe"
$set = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit 0 -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

# Before login: runs without a password as the same user, with normal rights, and stops when someone logs in.
$act = New-ScheduledTaskAction -Execute $exe -Argument "`"$PSScriptRoot\agent.py`" --boot" -WorkingDirectory $PSScriptRoot
$who = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName 'PC Status Link (boot)' -Action $act -Trigger (New-ScheduledTaskTrigger -AtStartup) -Principal $who -Settings $set -Force | Out-Null

# After login: can also lock the screen.
$act = New-ScheduledTaskAction -Execute $exe -Argument "`"$PSScriptRoot\agent.py`"" -WorkingDirectory $PSScriptRoot
$who = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'PC Status Link' -Action $act -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $user) -Principal $who -Settings $set -Force | Out-Null
Start-ScheduledTask -TaskName 'PC Status Link'
