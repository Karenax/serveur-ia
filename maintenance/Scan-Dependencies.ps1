param(
    [string]$OutputRoot,
    [string]$Python
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot 'Verify-Go.ps1')
if (!$OutputRoot) { $OutputRoot = Join-Path ([IO.Path]::GetPathRoot($root)) 'KRecette/veille-dependances-kiara' }
if (!$Python) { $Python = Join-Path $root 'toolchain/build-python/Scripts/python.exe' }
$OutputRoot = [IO.Path]::GetFullPath($OutputRoot)
$output = Join-Path $OutputRoot (Get-Date -Format 'yyyyMMdd-HHmmss')
New-Item -ItemType Directory -Force -Path $output | Out-Null
$previousOutputEncoding = [Console]::OutputEncoding
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    & $Python -X utf8 -B (Join-Path $PSScriptRoot 'dependency_inventory.py') --scope all --output (Join-Path $output 'dependencies.cdx.json') --scan-report (Join-Path $output 'locked-security.json') *> (Join-Path $output 'osv.log')
    $osv = $LASTEXITCODE
} finally {
    [Console]::OutputEncoding = $previousOutputEncoding
}
$cargoGraphStatus = 1
if (Test-Path -LiteralPath (Join-Path $output 'locked-security.json') -PathType Leaf) {
    & $Python -X utf8 -B (Join-Path $PSScriptRoot 'summarize_cargo_security.py') `
        --report (Join-Path $output 'locked-security.json') --output (Join-Path $output 'cargo-security-graphs.json') *> (Join-Path $output 'cargo-security-graphs.log')
    $cargoGraphStatus = $LASTEXITCODE
}

& $Python -X utf8 -B (Join-Path $PSScriptRoot 'verrous_runtime.py') check > (Join-Path $output 'runtime-locks.json') 2> (Join-Path $output 'runtime-locks-errors.log')
$runtimeCheck = $LASTEXITCODE

$goSpec = Get-Content -Raw -LiteralPath (Join-Path $root 'client-qwen/wireguard-toolchain.json') | ConvertFrom-Json
$go = Join-Path $root ('client-qwen/wireguard-tools/versions/' + $goSpec.version + '/go/bin/go.exe')
$env:GOTOOLCHAIN = 'local'
$env:GOPATH = Join-Path $OutputRoot 'go-work'
$env:GOCACHE = Join-Path $OutputRoot 'go-cache'
$env:GOMAXPROCS = '2'
$previousGoRoot = [Environment]::GetEnvironmentVariable('GOROOT','Process')
Push-Location (Join-Path $root 'client-qwen/wireguard-bridge')
try {
    Confirm-KiaraWindowsGo -ProjectRoot $root -Python $Python
    $env:GOROOT = Split-Path (Split-Path $go -Parent) -Parent
    & $go run 'golang.org/x/vuln/cmd/govulncheck@v1.9.0' -json . > (Join-Path $output 'go-scan.json') 2> (Join-Path $output 'go-scan-errors.log')
    $goStatus = $LASTEXITCODE
} catch {
    $_.Exception.Message | Set-Content -LiteralPath (Join-Path $output 'go-scan-errors.log') -Encoding UTF8
    $goStatus = 1
} finally {
    Pop-Location
    [Environment]::SetEnvironmentVariable('GOROOT',$previousGoRoot,'Process')
}
if ($goStatus -eq 0) {
    & $Python -B (Join-Path $PSScriptRoot 'summarize_go_security.py') (Join-Path $output 'go-scan.json') --output (Join-Path $output 'go-summary.json')
    $goStatus = $LASTEXITCODE
}

[ordered]@{ completed = (Get-Date -Format o); osv = $osv; cargo_graph = $cargoGraphStatus; go = $goStatus; runtime = $runtimeCheck } |
    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $output 'status.json') -Encoding UTF8
Write-Output $output
if ($osv -ne 0 -or $cargoGraphStatus -ne 0 -or $goStatus -ne 0 -or $runtimeCheck -ne 0) { exit 1 }
