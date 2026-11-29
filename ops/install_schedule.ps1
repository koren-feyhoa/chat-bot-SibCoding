param(
    [Parameter(Mandatory=$true)][string]$Config,
    [string]$Python = (Get-Command python.exe).Source
)
$ErrorActionPreference = 'Stop'
$script = (Resolve-Path (Join-Path $PSScriptRoot 'backup.py')).Path
$configFile = (Resolve-Path -LiteralPath $Config).Path
$rules = @{
    full = @('Sunday')
    diff = @('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday')
}
foreach ($mode in $rules.Keys) {
    $action = New-ScheduledTaskAction -Execute $Python -Argument ('"{0}" {1} --config "{2}"' -f $script,$mode,$configFile)
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $rules[$mode] -At '02:00'
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName "SibCoding-Module5-$mode" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Select-Object TaskName, State
}
