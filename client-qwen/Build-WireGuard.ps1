param([string]$OutputBinary, [string]$Python)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
. (Join-Path $root 'maintenance\Verify-Go.ps1')
$env:GOMAXPROCS='2'
$env:GOPATH=Join-Path $PSScriptRoot 'wireguard-tools\workspace'
$env:GOCACHE=Join-Path $PSScriptRoot 'wireguard-tools\cache'
$spec=Get-Content -LiteralPath (Join-Path $PSScriptRoot 'wireguard-toolchain.json') -Raw | ConvertFrom-Json
if ($spec.version -notmatch '^go1\.\d+\.\d+$') { throw 'Version Go épinglée invalide.' }
$go=Join-Path $PSScriptRoot ('wireguard-tools\versions\'+$spec.version+'\go\bin\go.exe')
Confirm-KiaraWindowsGo -ProjectRoot $root -Python $Python
if (!$OutputBinary) { $OutputBinary=Join-Path $PSScriptRoot 'wireguard-bridge.exe' }
$OutputBinary=[IO.Path]::GetFullPath($OutputBinary)
$env:GOTOOLCHAIN='local'
$previousGoRoot=[Environment]::GetEnvironmentVariable('GOROOT','Process')
Push-Location (Join-Path $PSScriptRoot 'wireguard-bridge')
try {
    $env:GOROOT=Split-Path (Split-Path $go -Parent) -Parent
    & $go mod verify
    if ($LASTEXITCODE -ne 0) { throw 'Vérification des dépendances WireGuard échouée.' }
    & $go build -p 2 -trimpath -ldflags '-s -w' -o $OutputBinary .
    if ($LASTEXITCODE -ne 0) { throw 'Compilation WireGuard échouée.' }
} finally {
    Pop-Location
    [Environment]::SetEnvironmentVariable('GOROOT',$previousGoRoot,'Process')
}
$binary=Get-Item -LiteralPath $OutputBinary
$manifest=[ordered]@{
    format=1
    artifact=$binary.Name
    bytes=$binary.Length
    sha256=(Get-FileHash -LiteralPath $binary.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    go=$spec.version
    module_sum_sha256=(Get-FileHash -LiteralPath (Join-Path $PSScriptRoot 'wireguard-bridge/go.sum') -Algorithm SHA256).Hash.ToLowerInvariant()
}
[IO.File]::WriteAllText("$OutputBinary.build-manifest.json", ($manifest | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
