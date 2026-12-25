# Copy run_job.py and notify.py to %LOCALAPPDATA%\AIOS\jobs before running this: the tasks run them from there.
$ErrorActionPreference = 'Stop'
$py = 'C:\AIOS\.venv\Scripts\pythonw.exe'
$dir = "$env:LOCALAPPDATA\AIOS\jobs"
$days = 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 15)

function Register-AiosJob($name, $script, $trigger) {
    $action = New-ScheduledTaskAction -Execute $py -Argument "`"$dir\run_job.py`" $script" -WorkingDirectory $dir
    Register-ScheduledTask -TaskPath '\AIOS\' -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
}

$tick = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days -At '08:00'
$tick.Repetition = (New-ScheduledTaskTrigger -Once -At '08:00' -RepetitionInterval (New-TimeSpan -Minutes 5) `
    -RepetitionDuration (New-TimeSpan -Hours 7 -Minutes 56)).Repetition

Register-AiosJob 'idx-tick' 'aios_idx_tick.py' $tick
Register-AiosJob 'v2-rank-idx' 'aios_v2_rank_idx.py' (New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days -At '08:30')
Register-AiosJob 'v2-rank-us' 'aios_v2_rank_us.py' (New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days -At '20:45')

Get-ScheduledTask -TaskPath '\AIOS\' | ForEach-Object {
    $i = $_ | Get-ScheduledTaskInfo
    "{0}  {1}  next={2}" -f $_.TaskName, $_.State, $i.NextRunTime
}
