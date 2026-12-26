[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Relais,
    [Parameter(Mandatory)][string]$OpenCode
)
$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath "$PSScriptRoot/../..").FullName
$base = Join-Path $root 'installation-kiara/lots/4.0.75/extrait'
$target = Join-Path $root 'installation-kiara/versions/4.0.75-opencode-recette'
$sources = [ordered]@{
    'Kiara.exe' = Join-Path $base 'Kiara.exe'
    'kiara-agent-capture.exe' = Join-Path $base 'kiara-agent-capture.exe'
    'kiara-relay.exe' = $Relais
    'opencode.exe' = $OpenCode
    'LICENSE-opencode.txt' = Join-Path $PSScriptRoot 'LICENSE-opencode.txt'
    'Demarrer-Recette.ps1' = Join-Path $PSScriptRoot 'Demarrer-Recette.ps1'
    'Ouvrir Kiara.cmd' = Join-Path $PSScriptRoot 'Ouvrir Kiara.cmd'
}
$pinned = @{
    'Kiara.exe' = '2ebfc6506a61aaf51c720361c2c1967623651059438154c822f7c0a5503f1847'
    'kiara-agent-capture.exe' = 'f459ff20fb112e26b50fa24dfe19fbbb199c7005ed5258df55951191f36637b2'
    'opencode.exe' = '0cdf1fac4df2697fee155a193063796b4c5fa95ab52afa68599c948c88f3482e'
    'LICENSE-opencode.txt' = '625f0f619133f89bbbb2abe37369613dfa1885eba1e50d02170deb62bb42cb6b'
}
$hashes = [ordered]@{}
foreach ($file in $sources.Keys) {
    $hashes[$file] = (Get-FileHash -LiteralPath $sources[$file] -Algorithm SHA256).Hash
    if ($pinned.ContainsKey($file) -and $pinned[$file] -ne $hashes[$file]) {
        throw "Source inattendue pour $file."
    }
}
[void][System.IO.Directory]::CreateDirectory($target)
foreach ($file in $sources.Keys) {
    $destination = Join-Path $target $file
    if (!(Test-Path -LiteralPath $destination) -or
        (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash -ne $hashes[$file]) {
        Copy-Item -LiteralPath $sources[$file] -Destination $destination -Force
    }
}
$hashes | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $target 'empreintes.json') -Encoding Ascii
& (Join-Path $target 'Demarrer-Recette.ps1') -Verifier
