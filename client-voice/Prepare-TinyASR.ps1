param([string]$CacheDir = '', [switch]$Force, [switch]$FrenchModel)
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# TinyASR is pinned to one upstream commit, and the library sources (src/,
# Cargo.toml, LICENSE, include/) plus the model files the voice engine needs are
# locked by SHA-256 in tinyasr/sources.json, next to this script.
#
# Every build verifies the cached tree offline against that lock: a file that
# matches is used as is, and nothing leaves the machine. Only a file that is
# missing or does not match is fetched from raw.githubusercontent at the pinned
# commit, into a .part file, and it replaces the cached copy only once its size
# and digest match the lock. The GitHub API is never queried, so preparation
# works offline as long as the cache is valid.
#
# The upstream repository also stores every language model (~1.4 GB). Only the
# Silero VAD is mandatory: the native build embeds it. The French model is
# fetched only when asked for with -FrenchModel, which deployments do
# explicitly.
$tinyLockPath = Join-Path $PSScriptRoot 'tinyasr\sources.json'
if (!(Test-Path -LiteralPath $tinyLockPath -PathType Leaf)) { throw "TinyASR : verrou absent ($tinyLockPath)." }
$tinyLock = Get-Content -LiteralPath $tinyLockPath -Raw | ConvertFrom-Json

$tinyCommit = [string]$tinyLock.commit
if ($tinyCommit -notmatch '^[0-9a-f]{40}$') { throw "TinyASR : commit invalide dans $tinyLockPath." }
$tinyRaw = [string]$tinyLock.raw
if (!$tinyRaw.EndsWith('/')) { $tinyRaw += '/' }

# Keep the declared order so pin.json and messages stay stable.
$tinySourceOrder = @()
$tinySourceLocks = @{}
foreach ($tinyItem in $tinyLock.sources.PSObject.Properties) {
    $tinySourceOrder += $tinyItem.Name
    $tinySourceLocks[$tinyItem.Name] = $tinyItem.Value
}
$tinyModelOrder = @()
$tinyModelLocks = @{}
foreach ($tinyItem in $tinyLock.models.PSObject.Properties) {
    $tinyModelOrder += $tinyItem.Name
    $tinyModelLocks[$tinyItem.Name] = $tinyItem.Value
}
if ($tinySourceOrder.Count -eq 0) { throw "TinyASR : aucune source verrouillée dans $tinyLockPath." }

$voiceRoot = Split-Path $PSScriptRoot -Parent
$tinyCache = if ($CacheDir) { $CacheDir } else { Join-Path $voiceRoot 'toolchain\tinyasr' }
$tinySource = Join-Path $tinyCache $tinyCommit.Substring(0, 7)
$tinyModels = Join-Path $tinyCache 'models'

function Get-Sha256([string]$Path) {
    # .NET rather than Get-FileHash: the utility module is not always loaded.
    $tinyStream = [System.IO.File]::OpenRead($Path)
    try {
        $tinyHasher = [System.Security.Cryptography.SHA256]::Create()
        try { return ([System.BitConverter]::ToString($tinyHasher.ComputeHash($tinyStream)) -replace '-', '').ToLowerInvariant() }
        finally { $tinyHasher.Dispose() }
    }
    finally { $tinyStream.Dispose() }
}

function Test-TinyLocked([string]$Path, $Lock) {
    if (!(Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    if ((Get-Item -LiteralPath $Path).Length -ne [long]$Lock.bytes) { return $false }
    return ((Get-Sha256 $Path) -eq ([string]$Lock.sha256).ToLowerInvariant())
}

function Get-TinyLocked([string]$Url, [string]$Destination, $Lock) {
    # A short or altered transfer never replaces the cached copy: the download
    # is verified in a .part file and only then moved into place.
    $tinyPart = $Destination + '.part'
    if (Test-Path -LiteralPath $tinyPart) { Remove-Item -LiteralPath $tinyPart -Force }
    try {
        Invoke-WebRequest -Uri $Url -OutFile $tinyPart -UseBasicParsing
        if (!(Test-TinyLocked $tinyPart $Lock)) { throw "TinyASR : $Url ne correspond pas au verrou (taille ou SHA-256)." }
        Move-Item -LiteralPath $tinyPart -Destination $Destination -Force
    }
    finally {
        if (Test-Path -LiteralPath $tinyPart) { Remove-Item -LiteralPath $tinyPart -Force }
    }
}

New-Item -ItemType Directory -Force -Path $tinySource | Out-Null
New-Item -ItemType Directory -Force -Path $tinyModels | Out-Null

$tinyLocal = 0
$tinyFetched = 0
foreach ($tinyPath in $tinySourceOrder) {
    $tinyLocked = $tinySourceLocks[$tinyPath]
    $tinyTarget = Join-Path $tinySource $tinyPath.Replace('/', '\')
    if ((-not $Force) -and (Test-TinyLocked $tinyTarget $tinyLocked)) { $tinyLocal++; continue }
    Write-Host ('TinyASR : récupération de ' + $tinyPath)
    New-Item -ItemType Directory -Force -Path (Split-Path $tinyTarget -Parent) | Out-Null
    Get-TinyLocked ($tinyRaw + $tinyPath) $tinyTarget $tinyLocked
    $tinyFetched++
}

# Model files: the VAD is always required, the French model only on request.
# Without -FrenchModel an already valid copy is accepted and reused.
$tinyModelPin = [ordered]@{}
foreach ($tinyName in $tinyModelOrder) {
    $tinyLocked = $tinyModelLocks[$tinyName]
    $tinyTarget = Join-Path $tinyModels $tinyName
    $tinyRequired = [bool]$tinyLocked.required
    $tinyValid = Test-TinyLocked $tinyTarget $tinyLocked
    if ($tinyValid -and (-not $Force)) {
        Write-Host "TinyASR : $tinyName déjà en cache."
    }
    elseif ((-not $tinyRequired) -and (-not $FrenchModel)) {
        if ($tinyValid) { Write-Host "TinyASR : $tinyName non demandé (-FrenchModel pour le remplacer)." }
        elseif (Test-Path -LiteralPath $tinyTarget) { Write-Warning "TinyASR : $tinyName en cache ne correspond pas au verrou ; non remplacé (ajoutez -FrenchModel pour le récupérer)." }
        else { Write-Host "TinyASR : $tinyName non demandé (-FrenchModel pour l'ajouter)." }
        if ($tinyValid) { $tinyModelPin[$tinyName] = [ordered]@{ bytes = [long]$tinyLocked.bytes; sha256 = ([string]$tinyLocked.sha256).ToLowerInvariant() } }
        continue
    }
    else {
        Write-Host ('TinyASR : téléchargement de ' + $tinyName)
        Get-TinyLocked ($tinyRaw + 'models/' + $tinyName) $tinyTarget $tinyLocked
        $tinyFetched++
    }
    $tinyModelPin[$tinyName] = [ordered]@{ bytes = [long]$tinyLocked.bytes; sha256 = ([string]$tinyLocked.sha256).ToLowerInvariant() }
}

foreach ($tinyName in $tinyModelOrder) {
    if ([bool]$tinyModelLocks[$tinyName].required -and !(Test-TinyLocked (Join-Path $tinyModels $tinyName) $tinyModelLocks[$tinyName])) {
        throw "TinyASR : $tinyName obligatoire absent ou invalide après préparation."
    }
}

# Provenance of the cached tree, kept next to it for rebuilds and audits.
$tinySourcePin = [ordered]@{}
foreach ($tinyPath in $tinySourceOrder) {
    $tinySourcePin[$tinyPath] = [ordered]@{
        bytes  = [long]$tinySourceLocks[$tinyPath].bytes
        sha256 = ([string]$tinySourceLocks[$tinyPath].sha256).ToLowerInvariant()
    }
}
$tinyPin = [ordered]@{
    engine  = 'tinyasr'
    commit  = $tinyCommit
    source  = [string]$tinyLock.source
    lock    = 'client-voice/tinyasr/sources.json'
    api     = $tinyLock.api
    files   = $tinySourceOrder
    sources = $tinySourcePin
    models  = $tinyModelPin
}
$tinyPinJson = $tinyPin | ConvertTo-Json -Depth 8
[System.IO.File]::WriteAllText((Join-Path $tinyCache 'pin.json'), $tinyPinJson.Replace("`r`n", "`n") + "`n", [System.Text.UTF8Encoding]::new($false))

$tinyLicenses = Join-Path $PSScriptRoot 'licenses'
New-Item -ItemType Directory -Force -Path $tinyLicenses | Out-Null
Copy-Item -LiteralPath (Join-Path $tinySource 'LICENSE') -Destination (Join-Path $tinyLicenses 'TinyASR-LICENSE.txt') -Force
$tinyModelText = if ($tinyModelPin.Count -eq 0) { 'aucun' } else { @($tinyModelPin.Keys) -join ', ' }
Write-Host "TinyASR : $($tinySourceOrder.Count) sources ($tinyLocal locales, $tinyFetched récupérées) et modèles ($tinyModelText) prêts dans $tinyCache."
