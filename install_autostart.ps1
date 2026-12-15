# Starts the lock with Windows for this user and right now. Needs no admin rights.
$root = $PSScriptRoot
# Prefer the project's own environment: the Python on the PATH may lack pystray and Pillow.
$pythonw = Join-Path $root '.venv\Scripts\pythonw.exe'
if (-not (Test-Path $pythonw)) { $pythonw = Join-Path (Split-Path (Get-Command python).Source) 'pythonw.exe' }
$main = Join-Path $root 'main.py'

$shortcutPath = Join-Path ([Environment]::GetFolderPath('Startup')) 'Productivity Lock.lnk'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcutPath)
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = "`"$main`""
$shortcut.WorkingDirectory = $root
$shortcut.Save()

# Start through Explorer so the lock does not belong to this shell and survives it closing.
# A second instance could not bind the port and would exit by itself.
Start-Process -FilePath explorer.exe -ArgumentList "`"$shortcutPath`""
Write-Output "Autostart eingerichtet: $shortcutPath"

# Watchdog: every 5 minutes, starts the lock again if it is not running (watchdog.py).
$watchdog = Join-Path $root 'watchdog.py'
$action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$watchdog`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName 'Productivity Lock Waechter' -Action $action -Trigger $trigger -Settings $settings `
    -Force | Out-Null
Write-Output 'Waechter eingerichtet: prueft alle 5 Minuten, ob die Sperre laeuft.'
