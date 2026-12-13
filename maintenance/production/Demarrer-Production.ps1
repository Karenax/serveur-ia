param([switch]$SansNavigateur,[switch]$PreserverEtatModele,[switch]$Redemarrer,[switch]$VerifierBascule,[switch]$SansActiverLivraisons)
$ErrorActionPreference = 'Stop'
$env:KIARA_DATA_DIR = 'D:\Kiara\donnees-lanceur'
$env:KIARA_CONSOLE_PORT = '8765'
$env:KIARA_PROJECT_XPROJI_EXPORT_ROOT = 'H:\XPL\XPL'
$receipt = Join-Path $env:KIARA_DATA_DIR 'migration-lanceur.json'
if (!(Test-Path -LiteralPath $receipt -PathType Leaf) -or
    (Get-Content -Raw -LiteralPath $receipt | ConvertFrom-Json).format -ne 1 -or
    !(Test-Path -LiteralPath (Join-Path $env:KIARA_DATA_DIR 'espaces-prives/espaces.sqlite3') -PathType Leaf)) {
    throw 'La copie vérifiée des données de production est requise avant ce démarrage.'
}
$env:KIARA_PROJECT_MEETING_SPEECH_MODELS_DIR = Join-Path $PSScriptRoot 'audio-reunions'
$env:KIARA_CONSOLE_WEB_DIR = Join-Path $PSScriptRoot 'lanceur/web'
& (Join-Path $PSScriptRoot 'Start-Interface-Qwen.ps1') @PSBoundParameters
