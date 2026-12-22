param([string]$BackupDirectory)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$script = Join-Path $projectRoot 'backup_database.py'
if (-not (Test-Path -LiteralPath $python)) { throw 'Python окружение не найдено.' }
if ($BackupDirectory) {
    & $python $script $BackupDirectory
} else {
    & $python $script
}
if ($LASTEXITCODE -ne 0) { throw "Резервирование завершилось с кодом $LASTEXITCODE" }
