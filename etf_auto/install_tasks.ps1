# 관리자 권한 PowerShell: 예약 작업 등록 (평일 8:50 점검, 9:05 주문, 15:40 판단, 15:50 기록, 로그인 시 버튼 프로그램)
$dir = "C:\MoneyPrinter\etf_auto"
$py = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $py) { $py = (Get-Command python.exe).Source }
$days = "Monday","Tuesday","Wednesday","Thursday","Friday"
$set = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 8) -MultipleInstances IgnoreNew
$jobs = @(@("ETF_check","check","08:50"),@("ETF_order","order","09:05"),@("ETF_decide","decide","15:40"),@("ETF_record","record","15:50"))
foreach ($j in $jobs) {
  $a = New-ScheduledTaskAction -Execute $py -Argument "`"$dir\main.py`" $($j[1])" -WorkingDirectory $dir
  $t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days -At $j[2]
  Register-ScheduledTask -TaskName $j[0] -Action $a -Trigger $t -Settings $set -Force | Out-Null
}
$set2 = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
$a = New-ScheduledTaskAction -Execute $py -Argument "`"$dir\main.py`" bot" -WorkingDirectory $dir
Register-ScheduledTask -TaskName "ETF_bot" -Action $a -Trigger (New-ScheduledTaskTrigger -AtLogOn) -Settings $set2 -Force | Out-Null
Start-ScheduledTask -TaskName "ETF_bot"
Get-ScheduledTask -TaskName "ETF_*" | Select-Object TaskName, State
