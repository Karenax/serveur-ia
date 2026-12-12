#requires -Version 7.0
param(
    [Parameter(Mandatory)][string]$Paquet,
    [Parameter(Mandatory)][string]$Version,
    [Parameter(Mandatory)][string]$Bureau
)
$ErrorActionPreference = 'Stop'
$file = Get-Item -LiteralPath $Paquet
if ($file.Name -cne "Kiara_${Version}_x64_fr-FR.msi") { throw 'Nom MSI incorrect.' }
$manifest = Get-Content -LiteralPath "$Paquet.inputs.json" -Raw | ConvertFrom-Json
$digest = (Get-FileHash -LiteralPath $file.FullName).Hash.ToLowerInvariant()
if ($manifest.installer -cne $file.Name -or $manifest.installer_sha256 -cne $digest -or
    !$manifest.wix -or $manifest.inputs.Count -ne 2) { throw 'Manifeste MSI incorrect.' }
$hashes = @{ 'Kiara.exe' = (Get-FileHash -LiteralPath $Bureau).Hash }
foreach ($name in 'kiara-relay.exe','kiara-agent-capture.exe') {
    $item = @($manifest.inputs | Where-Object name -CEQ $name)
    if ($item.Count -ne 1 -or $item[0].bundled_sha256 -cnotmatch '^[a-f0-9]{64}$') {
        throw "Empreinte manquante pour $name."
    }
    $hashes[$name] = $item[0].bundled_sha256
}
$target = Join-Path 'D:\temp' ('kiara-msi-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $target | Out-Null
$arguments = '/a "{0}" /qn /norestart TARGETDIR="{1}" /L*v "{1}\extraction.log"' -f $file.FullName,$target
$process = Start-Process -FilePath "$env:SystemRoot\System32\msiexec.exe" -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
if ($process.ExitCode) { throw "Extraction administrative MSI échouée ($($process.ExitCode)). Voir $target." }
foreach ($name in $hashes.Keys) {
    $found = @(Get-ChildItem -LiteralPath $target -File -Recurse -Filter $name)
    if ($found.Count -ne 1 -or (Get-FileHash -LiteralPath $found[0].FullName).Hash -ine $hashes[$name]) {
        throw "Composant MSI absent, dupliqué ou modifié ($name)."
    }
    if ($name -eq 'Kiara.exe' -and $found[0].VersionInfo.ProductVersion -ne $Version) {
        throw 'Version du Bureau incorrecte.'
    }
}
if ((Get-FileHash -LiteralPath $file.FullName).Hash -ine $digest) { throw 'MSI modifié pendant le contrôle.' }
[pscustomobject]@{Version=$Version; SHA256=$digest; Extraction=$target; Composants=$hashes.Count}
