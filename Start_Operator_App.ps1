$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = "C:\Users\Joshua\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$logDir = Join-Path $root "logs"
$log = Join-Path $logDir "launcher-powershell.log"
$baseUrl = "http://127.0.0.1:8765"

function Write-LauncherLog([string]$line) {
    try {
        $line | Add-Content -Path $log -Encoding utf8
    } catch {
        # Keep launcher behavior stable even if another process is writing the same log file.
    }
}

if (!(Test-Path $logDir)) {
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
}

Write-LauncherLog "[$(Get-Date)] PowerShell launcher started"
Set-Location $root

Write-Host "ITDA Hangzhou Operator App"
Write-Host ""

function Test-OperatorServer {
    try {
        $res = Invoke-WebRequest -UseBasicParsing -Uri "$baseUrl/api/display" -TimeoutSec 2
        return $res.StatusCode -eq 200
    } catch {
        return $false
    }
}

if (Test-OperatorServer) {
    Write-Host "Operator app is already running."
    Write-Host "Opening control and kiosk screens..."
    Write-LauncherLog "[$(Get-Date)] Existing server detected. Opening browser tabs."
    Start-Process "$baseUrl/"
    Start-Sleep -Milliseconds 500
    Start-Process "$baseUrl/display"
    exit 0
}

if (!(Test-Path $python)) {
    Write-Host "Python runtime was not found:"
    Write-Host $python
    Write-LauncherLog "[$(Get-Date)] Python runtime was not found: $python"
    Read-Host "Press Enter to close"
    exit 1
}

Write-Host "Starting operator app..."
Write-Host "URL: $baseUrl"

& $python app.py *>> $log
$exitCode = $LASTEXITCODE

Write-Host ""
Write-Host "The app stopped or failed to start."
Write-Host "Exit code: $exitCode"
Write-Host "Log file: $log"
Write-LauncherLog "[$(Get-Date)] App stopped with exit code $exitCode"
Read-Host "Press Enter to close"
