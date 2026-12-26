[CmdletBinding()]
param(
    [ValidateSet('assistant', 'agent', 'hermes')]
    [string]$Mode = 'assistant',
    [switch]$Verifier
)
$ErrorActionPreference = 'Stop'
$package = $PSScriptRoot
$files = 'Kiara.exe', 'kiara-relay.exe', 'kiara-agent-capture.exe', 'opencode.exe',
         'LICENSE-opencode.txt', 'Demarrer-Recette.ps1', 'Ouvrir Kiara.cmd'
$manifest = Get-Content -LiteralPath (Join-Path $package 'empreintes.json') -Raw | ConvertFrom-Json
foreach ($file in $files) {
    $stream = [IO.File]::OpenRead((Join-Path $package $file))
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $digest = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') }
    finally { $sha.Dispose(); $stream.Dispose() }
    if ($digest -ne $manifest.$file) { throw "Empreinte incorrecte pour $file." }
}
if ($Verifier) {
    Write-Output 'Empreintes du candidat Windows verifiees.'
    return
}
$local = Join-Path $env:LOCALAPPDATA 'Kiara-Recette-OpenCode'
$identity = & (Join-Path $package 'kiara-relay.exe') --prepare-opencode-recipe
if ($LASTEXITCODE -ne 0 -or $identity -cnotmatch '^[a-f0-9]{20}$') {
    throw 'Fermez la fenetre de recette ouverte et verifiez votre profil Kiara Fred.'
}
$start = New-Object System.Diagnostics.ProcessStartInfo
$start.FileName = Join-Path $package 'Kiara.exe'
$start.WorkingDirectory = $package
$start.UseShellExecute = $false
$start.EnvironmentVariables['LOCALAPPDATA'] = Join-Path $local 'Local'
$roaming = Join-Path $local 'Roaming'
[void][System.IO.Directory]::CreateDirectory($roaming)
$start.EnvironmentVariables['APPDATA'] = $roaming
$start.EnvironmentVariables['KIARA_DESKTOP_RECIPE'] = '1'
foreach ($key in 'KIARA_OPENCODE_EXE','KIARA_OPENCODE_PROFILE','KIARA_OPENCODE_MODE',
                 'KIARA_TEST_WINDOW_PID','KIARA_TEST_WINDOW_HANDLE') {
    $start.EnvironmentVariables.Remove($key)
}
if ($Mode -ne 'hermes') {
    $start.EnvironmentVariables['KIARA_OPENCODE_EXE'] = Join-Path $package 'opencode.exe'
    $start.EnvironmentVariables['KIARA_OPENCODE_PROFILE'] = $identity
    $start.EnvironmentVariables['KIARA_OPENCODE_MODE'] = $Mode
}
[void][System.Diagnostics.Process]::Start($start)
