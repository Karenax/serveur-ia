param(
    [Parameter(Mandatory)][string]$ModelesExistants,
    [Parameter(Mandatory)][string]$Destination,
    [Parameter(Mandatory)][string]$Cache
)
$ErrorActionPreference = 'Stop'
$runtimeSha = '18b422adc6866fcc0778c6505a5ea0bd5d4e10e4916cde6b8687b63ac25ae3c8'
$modelSha = '08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1'
$runtimeUrl = 'https://github.com/NVIDIA/NeMo-Speech.cpp/releases/download/v0.3.1/nemo-speech-0.3.1-windows-x86_64-cpu.zip'
$modelUrl = 'https://huggingface.co/nvidia/Nemotron-3-Diarization/resolve/52a432672732425e4c19765b9fec9b5810e6f4ba/Nemotron-3-Diarization.q8_0.gguf?download=true'

function Get-VerifiedFile($Path, $Url, $ExpectedSha) {
    if (!(Test-Path -LiteralPath $Path -PathType Leaf)) {
        & curl.exe --fail --location --silent --show-error --retry 2 --output "$Path.part" $Url
        if ($LASTEXITCODE -or (Get-FileHash -LiteralPath "$Path.part").Hash -ine $ExpectedSha) {
            throw 'Téléchargement de Nemotron incomplet ou différent de son empreinte publiée.'
        }
        Move-Item -LiteralPath "$Path.part" -Destination $Path
    }
    if ((Get-FileHash -LiteralPath $Path).Hash -ine $ExpectedSha) {
        throw "Empreinte inattendue : $(Split-Path -Leaf $Path)"
    }
}

$models = Get-Content -LiteralPath (Join-Path $ModelesExistants 'models.json') -Raw | ConvertFrom-Json -AsHashtable
foreach ($key in @('segmentation', 'embedding', 'whisper')) {
    if (!$models[$key] -or !(Test-Path -LiteralPath $models[$key])) {
        throw "Le runtime de transcription existant est incomplet."
    }
}
$cachePath = (New-Item -ItemType Directory -Force -Path $Cache).FullName
$archive = Join-Path $cachePath 'nemo.zip'
$model = Join-Path $cachePath 'Nemotron.q8_0.gguf'
Get-VerifiedFile $archive $runtimeUrl $runtimeSha
Get-VerifiedFile $model $modelUrl $modelSha
if (Test-Path -LiteralPath $Destination) { throw 'Le dossier de la version audio existe déjà.' }
$outputPath = (New-Item -ItemType Directory -Path $Destination).FullName
Expand-Archive -LiteralPath $archive -DestinationPath (Join-Path $outputPath 'nemo')
$executables = @(Get-ChildItem -LiteralPath $outputPath -Recurse -Filter 'nemo-speech.exe' -File)
if ($executables.Count -ne 1) { throw 'Le binaire NeMo-Speech est introuvable.' }
Copy-Item -LiteralPath $model -Destination $outputPath
$installedModel = Join-Path $outputPath (Split-Path -Leaf $model)
if ((Get-FileHash -LiteralPath $installedModel).Hash -ine $modelSha) {
    throw 'La copie locale du modèle Nemotron est invalide.'
}
$models['diarization'] = 'nemotron'
$models['nemotron_executable'] = $executables[0].FullName
$models['nemotron_model'] = $installedModel
$models | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath (Join-Path $outputPath 'models.json') -Encoding utf8NoBOM
Write-Output "Nemotron prêt dans $outputPath"
