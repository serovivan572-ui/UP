param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$loginUrl = 'http://127.0.0.1:5000/login'

function Test-App {
    try {
        $response = Invoke-WebRequest -Uri $loginUrl -UseBasicParsing -TimeoutSec 2
        return $response.StatusCode -eq 200
    } catch {
        return $false
    }
}

if (-not (Test-App)) {
    $pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
    $envPath = Join-Path $projectRoot 'private\app.env'
    if (-not (Test-Path -LiteralPath $pythonPath) -or -not (Test-Path -LiteralPath $envPath)) {
        throw 'Окружение не настроено. Следуйте разделу «Запуск на новом компьютере» в README.md.'
    }
    $serverScript = Join-Path $projectRoot 'start_app.ps1'
    $arguments = '-NoExit -NoProfile -ExecutionPolicy Bypass -File "' + $serverScript + '"'
    Start-Process -FilePath 'powershell.exe' -ArgumentList $arguments -WorkingDirectory $projectRoot -WindowStyle Normal
    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        Start-Sleep -Milliseconds 500
        if (Test-App) {
            $ready = $true
            break
        }
    }
    if (-not $ready) {
        throw 'Приложение не запустилось. Проверьте открывшееся окно сервера и работу службы MySQL.'
    }
}

if ($NoBrowser) {
    Write-Output "Приложение доступно: $loginUrl"
} else {
    Start-Process $loginUrl
}
