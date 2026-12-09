param([switch]$SkipBuild)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path -Parent $PSScriptRoot
$taskNodeDir = Join-Path $taskRoot '.artifacts/node-v24.22.2-win-x64'
if (-not (Test-Path -LiteralPath (Join-Path $taskNodeDir 'node.exe'))) {
    $taskNodeDir = Split-Path -Parent (Get-Command node -ErrorAction Stop).Source
}
$taskPreviousPath = $env:PATH
$taskPreviousApi = $env:NEXT_PUBLIC_API_URL
try {
    $env:PATH = $taskNodeDir + ';' + $env:PATH
    $taskNodeVersion = [version](& node -p 'process.versions.node')
    if ($LASTEXITCODE -ne 0 -or $taskNodeVersion -lt [version]'24.22.0') {
        throw 'Node 24.22+ is required.'
    }
    $env:NEXT_PUBLIC_API_URL = 'https://candeliat-deneme.hf.space'
    Push-Location -LiteralPath (Join-Path $taskRoot 'dashboard')
    try {
        if ($SkipBuild) { & npm.cmd run deploy:vinext -- --skip-build }
        else { & npm.cmd run deploy:vinext }
        if ($LASTEXITCODE -ne 0) { throw 'Cloudflare deployment did not finish successfully.' }
    } finally { Pop-Location }
} finally {
    $env:PATH = $taskPreviousPath
    $env:NEXT_PUBLIC_API_URL = $taskPreviousApi
}
