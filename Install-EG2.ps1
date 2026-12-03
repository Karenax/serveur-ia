param(
    [string]$Python,
    [string]$Destination,
    [string]$RouePartagee,
    [string]$SourceRoues,
    [switch]$HorsLigne,
    [switch]$SansModele
)

$ErrorActionPreference = 'Stop'
$eg2Root = $PSScriptRoot
. (Join-Path $eg2Root 'maintenance\Resolve-Python.ps1')
if (!$Python) {
    $base = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
    if (Test-Path -LiteralPath $base -PathType Leaf) { $Python = $base }
}
$builder = Resolve-FredPython -Requested $Python -ProjectRoot $eg2Root
if (!$Destination) { $Destination = Join-Path $eg2Root 'toolchain\eg2-python' }
$Destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
$arguments = @('--profile', 'eg2', '--destination', $Destination)
if ($RouePartagee) {
    $arguments += @('--shared-wheel', (Resolve-Path -LiteralPath $RouePartagee).Path)
}
if ($SourceRoues) {
    $arguments += @('--find-links', (Resolve-Path -LiteralPath $SourceRoues).Path)
}
if ($HorsLigne) {
    $arguments += '--offline'
    $SansModele = $true
}
& $builder -B -X utf8 (Join-Path $eg2Root 'maintenance\prepare_eg2_gpu.py') @arguments
if ($LASTEXITCODE -ne 0) { throw 'Préparation du runtime EG2 impossible.' }

if ($SansModele) { return }
$eg2Python = Join-Path $Destination 'Scripts\python.exe'
$previousTelemetry = $env:HF_HUB_DISABLE_TELEMETRY
try {
    $env:HF_HUB_DISABLE_TELEMETRY = '1'
    & $eg2Python -B (Join-Path $eg2Root 'lanceur\install_eg2.py')
    if ($LASTEXITCODE -ne 0) { throw 'Téléchargement du modèle EG2 impossible.' }
} finally {
    $env:HF_HUB_DISABLE_TELEMETRY = $previousTelemetry
}
Write-Output 'Installation terminée. Activer EG2 dans la console, rubrique Mémoire et connaissances.'
