param([int]$Port = 5000)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$envFile = Join-Path $projectRoot 'private\app.env'
if (-not (Test-Path -LiteralPath $envFile)) {
    throw "Файл настроек не найден: $envFile. Выполните prepare_private_setup.py."
}
foreach ($line in Get-Content -LiteralPath $envFile -Encoding UTF8) {
    if ($line -match '^([A-Z_]+)=(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
    }
}
$env:REPAIR_PORT = [string]$Port
& (Join-Path $projectRoot '.venv\Scripts\python.exe') -m repair_app.app
