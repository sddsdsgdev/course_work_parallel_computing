$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $projectRoot
$serverExe = Join-Path $projectRoot 'build\search_server.exe'
if (!(Test-Path -LiteralPath $serverExe)) { throw 'Build not found. Read README.md.' }
$ollamaExe = Join-Path $projectRoot '.tools\ollama\ollama.exe'
$env:OLLAMA_MODELS = Join-Path $projectRoot '.tools\models'
$env:OLLAMA_HOST = '127.0.0.1:11434'
try {
    Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 2 | Out-Null
} catch {
    if (Test-Path -LiteralPath $ollamaExe) {
        Start-Process -FilePath $ollamaExe -ArgumentList 'serve' -WorkingDirectory $projectRoot -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $projectRoot '.tools\ollama-out.log') `
            -RedirectStandardError (Join-Path $projectRoot '.tools\ollama-error.log') | Out-Null
        Write-Host 'Started local Ollama. Its models are in .tools/models.'
    } else {
        Write-Host 'Ollama not found. Keyword search works; LLM expansion will show a warning.'
    }
}
if (Test-Path -LiteralPath 'data\generated\manifest.json') {
    $env:DATA_DIR = Join-Path $projectRoot 'data\generated'
} else {
    $env:DATA_DIR = Join-Path $projectRoot 'data\sample'
}
$env:WEB_DIR = Join-Path $projectRoot 'web'
try {
    $health = Invoke-RestMethod 'http://127.0.0.1:8080/api/health' -TimeoutSec 2
    if ($health.status -eq 'ok') {
        Write-Host 'Search server is already running: http://127.0.0.1:8080'
        exit 0
    }
} catch { }
Write-Host 'Open http://127.0.0.1:8080 in your browser.'
Write-Host 'Keep this window open. Press Ctrl+C to stop the search server.'
& $serverExe
exit $LASTEXITCODE
