$ErrorActionPreference = 'Stop'
$scriptPath = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'backup_database.ps1'
if (-not (Test-Path -LiteralPath $scriptPath)) { throw 'Скрипт копирования не найден.' }
$taskName = 'Technoservice MySQL Backup Hourly'
$command = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$scriptPath`""
& schtasks.exe /Create /SC HOURLY /MO 1 /TN $taskName /TR $command /F
if ($LASTEXITCODE -ne 0) { throw "Не удалось зарегистрировать задачу, код $LASTEXITCODE" }
Write-Output "Задача создана: $taskName"
