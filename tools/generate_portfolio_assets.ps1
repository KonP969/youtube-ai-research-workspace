param(
    [string]$ChromePath = "C:\Program Files\Google\Chrome\Application\chrome.exe"
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$tempRoot = Join-Path $repoRoot ".demo-temp"
$assetsRoot = Join-Path $repoRoot "docs\assets"
$screensRoot = Join-Path $assetsRoot "screenshots"
$backendOutLog = Join-Path $tempRoot "backend.out.log"
$backendErrLog = Join-Path $tempRoot "backend.err.log"
$frontendOutLog = Join-Path $tempRoot "frontend.out.log"
$frontendErrLog = Join-Path $tempRoot "frontend.err.log"
$sessionJson = Join-Path $tempRoot "session-ids.json"

New-Item -ItemType Directory -Force -Path $tempRoot | Out-Null
New-Item -ItemType Directory -Force -Path $assetsRoot | Out-Null
New-Item -ItemType Directory -Force -Path $screensRoot | Out-Null

$script:backendProcess = $null
$script:frontendProcess = $null

function Wait-ForUrl {
    param(
        [string]$Url,
        [int]$Attempts = 40
    )

    for ($attempt = 0; $attempt -lt $Attempts; $attempt++) {
        try {
            Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2 | Out-Null
            return
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }

    throw "Timed out waiting for $Url"
}

function Wait-ForFile {
    param(
        [string]$Path,
        [int]$Attempts = 40
    )

    for ($attempt = 0; $attempt -lt $Attempts; $attempt++) {
        if (Test-Path $Path) {
            return
        }

        Start-Sleep -Milliseconds 500
    }

    throw "Timed out waiting for $Path"
}

function Clear-Logs {
    Remove-Item $backendOutLog -Force -ErrorAction SilentlyContinue
    Remove-Item $backendErrLog -Force -ErrorAction SilentlyContinue
    Remove-Item $frontendOutLog -Force -ErrorAction SilentlyContinue
    Remove-Item $frontendErrLog -Force -ErrorAction SilentlyContinue
}

function Stop-ProcessOnPort {
    param(
        [int]$Port
    )

    $listeners = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    foreach ($listener in $listeners) {
        try {
            Stop-Process -Id $listener.OwningProcess -Force -ErrorAction SilentlyContinue
        } catch {
        }
    }
}

function Stop-DemoStack {
    $frontendId = $null
    $backendId = $null

    if ($script:frontendProcess) {
        $frontendId = $script:frontendProcess.Id
    }

    if ($script:backendProcess) {
        $backendId = $script:backendProcess.Id
    }

    if ($script:frontendProcess -and -not $script:frontendProcess.HasExited) {
        Stop-Process -Id $script:frontendProcess.Id -Force
    }

    if ($script:backendProcess -and -not $script:backendProcess.HasExited) {
        Stop-Process -Id $script:backendProcess.Id -Force
    }

    if ($frontendId) {
        Wait-Process -Id $frontendId -Timeout 10 -ErrorAction SilentlyContinue
    }

    if ($backendId) {
        Wait-Process -Id $backendId -Timeout 10 -ErrorAction SilentlyContinue
    }

    $script:frontendProcess = $null
    $script:backendProcess = $null

    Stop-ProcessOnPort -Port 5173
    Stop-ProcessOnPort -Port 5000

    Start-Sleep -Milliseconds 1500
}

function Start-DemoStack {
    if (Test-Path $sessionJson) {
        Remove-Item $sessionJson -Force
    }

    Stop-ProcessOnPort -Port 5173
    Stop-ProcessOnPort -Port 5000

    Clear-Logs

    $script:backendProcess = Start-Process `
        -FilePath (Join-Path $repoRoot "venv\Scripts\python.exe") `
        -ArgumentList @("tools\portfolio_demo_server.py") `
        -WorkingDirectory $repoRoot `
        -RedirectStandardOutput $backendOutLog `
        -RedirectStandardError $backendErrLog `
        -PassThru

    Wait-ForFile -Path $sessionJson

    $script:frontendProcess = Start-Process `
        -FilePath (Join-Path $repoRoot "frontend\node_modules\.bin\vite.cmd") `
        -ArgumentList "--host", "127.0.0.1", "--strictPort" `
        -WorkingDirectory (Join-Path $repoRoot "frontend") `
        -RedirectStandardOutput $frontendOutLog `
        -RedirectStandardError $frontendErrLog `
        -PassThru

    Wait-ForUrl -Url "http://127.0.0.1:5173"
}

function Get-DemoSessions {
    return Get-Content -Raw $sessionJson | ConvertFrom-Json
}

function Capture-Screenshot {
    param(
        [string]$Url,
        [string]$OutputPath,
        [int]$Width,
        [int]$Height
    )

    & $ChromePath `
        "--headless=new" `
        "--disable-gpu" `
        "--hide-scrollbars" `
        "--run-all-compositor-stages-before-draw" `
        "--virtual-time-budget=7000" `
        "--window-size=$Width,$Height" `
        "--screenshot=$OutputPath" `
        "$Url" | Out-Null

    if ($LASTEXITCODE -ne 0) {
        throw "Chrome screenshot capture failed for $Url with exit code $LASTEXITCODE."
    }

    Start-Sleep -Milliseconds 500
}

function Capture-Scenario {
    param(
        [string]$OutputFilename,
        [int]$Width,
        [int]$Height,
        [scriptblock]$UrlBuilder
    )

    Start-DemoStack

    try {
        $sessions = Get-DemoSessions
        $targetUrl = & $UrlBuilder $sessions
        Capture-Screenshot `
            -Url $targetUrl `
            -OutputPath (Join-Path $screensRoot $OutputFilename) `
            -Width $Width `
            -Height $Height
    } finally {
        Stop-DemoStack
    }
}

$scenarios = @(
    @{
        OutputFilename = "01-home.png"
        Width = 1440
        Height = 2200
        UrlBuilder = { param($sessions) "http://127.0.0.1:5173/" }
    },
    @{
        OutputFilename = "02-running-session.png"
        Width = 1440
        Height = 3300
        UrlBuilder = { param($sessions) "http://127.0.0.1:5173/?sessionId=$($sessions.running)" }
    },
    @{
        OutputFilename = "03-results-preview.png"
        Width = 1440
        Height = 4300
        UrlBuilder = {
            param($sessions)
            $preview = [uri]::EscapeDataString($sessions.previewFilename)
            "http://127.0.0.1:5173/?sessionId=$($sessions.results)&preview=$preview"
        }
    },
    @{
        OutputFilename = "04-all-failed-session.png"
        Width = 1440
        Height = 3300
        UrlBuilder = { param($sessions) "http://127.0.0.1:5173/?sessionId=$($sessions.failed)" }
    },
    @{
        OutputFilename = "05-mobile-results.png"
        Width = 430
        Height = 3800
        UrlBuilder = {
            param($sessions)
            $preview = [uri]::EscapeDataString($sessions.previewFilename)
            "http://127.0.0.1:5173/?sessionId=$($sessions.results)&preview=$preview"
        }
    }
)

try {
    foreach ($scenario in $scenarios) {
        Capture-Scenario `
            -OutputFilename $scenario.OutputFilename `
            -Width $scenario.Width `
            -Height $scenario.Height `
            -UrlBuilder $scenario.UrlBuilder
    }

    & (Join-Path $repoRoot "venv\Scripts\python.exe") `
        (Join-Path $repoRoot "tools\build_demo_gif.py") `
        $screensRoot `
        (Join-Path $assetsRoot "demo-walkthrough.gif")
} finally {
    Stop-DemoStack
}
