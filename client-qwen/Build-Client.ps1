param([string]$DistributionDirectory, [switch]$SkipManifest, [string]$WireGuardBinary, [switch]$Relay, [switch]$UsePreparedVoice, [switch]$DesktopPilot)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
if (!$DistributionDirectory) { $DistributionDirectory = Join-Path $PSScriptRoot 'dist' }
$DistributionDirectory = [System.IO.Path]::GetFullPath($DistributionDirectory)
if ($Relay -and !$SkipManifest) { throw 'Le relais Tauri nécessite -SkipManifest.' }
if ($DesktopPilot -and !$Relay) { throw 'Le bureau pilote nécessite le relais Tauri.' }
$binaryName = if ($Relay) { 'kiara-relay' } else { 'Accès serveur Fred' }
$consoleMode = if ($Relay) { '--console' } else { '--windowed' }
$python = Join-Path $root 'toolchain\build-python\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Préparer le constructeur isolé avec maintenance/prepare_build_environment.py.' }
& $python (Join-Path $root 'maintenance/2026-10-25-assistant-integration/prepare_wakeword.py')
if ($LASTEXITCODE -ne 0) { throw 'Préparer les ressources vocales avec prepare_wakeword.py --download.' }
$wheelhouse = Join-Path $root 'toolchain\build-python\local-wheels'
& $python -I -B (Join-Path $root 'maintenance/build_shared_wheel.py') --check-installed --require-current-source --output $wheelhouse
if ($LASTEXITCODE -ne 0) { throw 'Réinstaller la wheel vérifiée avec maintenance/prepare_build_environment.py.' }
if (!$WireGuardBinary) { $WireGuardBinary = Join-Path $PSScriptRoot 'wireguard-bridge.exe' }
if ([System.IO.Path]::GetFileName($WireGuardBinary) -ne 'wireguard-bridge.exe') { throw 'Le moteur embarqué doit se nommer wireguard-bridge.exe.' }
if (!(Test-Path -LiteralPath $WireGuardBinary -PathType Leaf)) { throw 'Compiler le moteur WireGuard avec Build-WireGuard.ps1.' }
$WireGuardBinary = (Get-Item -LiteralPath $WireGuardBinary).FullName
$bridgeManifest = "$WireGuardBinary.build-manifest.json"
if (!(Test-Path -LiteralPath $bridgeManifest -PathType Leaf)) { throw 'Manifeste WireGuard absent. Utiliser Build-WireGuard.ps1.' }
$bridge = Get-Content -LiteralPath $bridgeManifest -Raw -Encoding UTF8 | ConvertFrom-Json
$moduleSum = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot 'wireguard-bridge/go.sum') -Algorithm SHA256).Hash
if ($bridge.format -ne 1 -or $bridge.artifact -cne 'wireguard-bridge.exe' -or
    $bridge.bytes -ne (Get-Item -LiteralPath $WireGuardBinary).Length -or
    $bridge.module_sum_sha256 -ne $moduleSum -or
    $bridge.sha256 -ne (Get-FileHash -LiteralPath $WireGuardBinary -Algorithm SHA256).Hash) {
    throw 'Empreinte ou verrou de dépendances WireGuard incompatible avec le binaire fourni.'
}
& $python (Join-Path $PSScriptRoot 'generate_version.py')
if ($LASTEXITCODE -ne 0) { throw 'Metadata du produit invalide.' }
& $python (Join-Path $PSScriptRoot 'generate_icon.py')
if ($LASTEXITCODE -ne 0) { throw 'Icone du produit invalide.' }
if (!$Relay -and !$UsePreparedVoice) {
    & (Join-Path $root 'client-voice\Build-Voice.cmd')
    if ($LASTEXITCODE -ne 0) { throw 'Compilation du moteur vocal impossible.' }
    & (Join-Path $root 'client-voice\Prepare-Windows.ps1')
    & (Join-Path $root 'client-voice\Build-Conversation.ps1')
    & (Join-Path $root 'client-voice\Prepare-Windows.ps1')
} elseif (!(Test-Path -LiteralPath (Join-Path $PSScriptRoot 'voice\native-manifest.json'))) {
    throw 'Préparer les ressources vocales Windows avant de compiler Kiara.'
}
$voiceDirectory = Join-Path $PSScriptRoot 'voice'
& $python -I -B (Join-Path $root 'maintenance/verify_voice_assets.py') $voiceDirectory
if ($LASTEXITCODE -ne 0) { throw 'Les ressources vocales diffèrent du manifeste de construction.' }
$voiceData = $voiceDirectory + ';voice'
$voiceJsData = (Join-Path $PSScriptRoot 'voice.js') + ';.'
$conversationJsData = (Join-Path $PSScriptRoot 'conversation.js') + ';.'
$workspaceData = (Join-Path $PSScriptRoot 'workspace.html') + ';.'
$uiCssData = (Join-Path $PSScriptRoot 'ui.css') + ';.'
$uiJsData = (Join-Path $PSScriptRoot 'ui.js') + ';.'
$projectConversationData = (Join-Path $PSScriptRoot 'project-followup.js') + ';.'
$projectCompanionData = (Join-Path $PSScriptRoot 'project-companion.js') + ';.'
$projectReplyJsData = (Join-Path $root 'shared/web/project-reply.js') + ';.'
$projectReplyCssData = (Join-Path $PSScriptRoot 'project-reply.css') + ';.'
$attachmentsData = (Join-Path $PSScriptRoot 'attachments.js') + ';.'
$selectionData = (Join-Path $PSScriptRoot 'selection.js') + ';.'
$thinkingData = (Join-Path $PSScriptRoot 'thinking.js') + ';.'
$markdownData = (Join-Path $PSScriptRoot 'markdown.js') + ';.'
$correctorData = (Join-Path $PSScriptRoot 'corrector.js') + ';.'
$markdownVendor = (Join-Path $PSScriptRoot 'vendor') + ';vendor'
$tlsData = @()
$rejectedCas = & $python -c "import pathlib, ssl; print(pathlib.Path(ssl.__file__).with_name('codex-rejected-cas.pem'))"
if ($LASTEXITCODE -ne 0) { throw 'Vérification du module TLS Python impossible.' }
if (Test-Path -LiteralPath $rejectedCas -PathType Leaf) { $tlsData = @('--add-data', "$rejectedCas;.") }
if ($Relay) {
    $previousBridge = $env:KIARA_BUILD_WIREGUARD
    $previousGantt = $env:KIARA_BUILD_GANTT_LOCAL
    $previousPilot = $env:KIARA_BUILD_DESKTOP_PILOT
    try {
        $web = Join-Path $root 'agent\web'
        $node = Join-Path $root 'toolchain\node\node.exe'
        $vite = Join-Path $web 'node_modules\vite\bin\vite.js'
        if (!(Test-Path -LiteralPath $node) -or !(Test-Path -LiteralPath $vite)) {
            throw 'Préparer Node et les dépendances du portail avant de compiler le relais.'
        }
        $env:KIARA_BUILD_GANTT_LOCAL = Join-Path $DistributionDirectory 'gantt-local'
        Push-Location $web
        try {
            & $node $vite build --config vite.gantt-local.config.ts --outDir $env:KIARA_BUILD_GANTT_LOCAL --emptyOutDir
            if ($LASTEXITCODE -ne 0) { throw 'La compilation du Gantt hors ligne a échoué.' }
            # Bureau partagé embarqué pour tout build -Relay ; -DesktopPilot reste accepté pour compatibilité.
            $env:KIARA_BUILD_DESKTOP_PILOT = Join-Path $DistributionDirectory 'desktop-pilot'
            & $node $vite build --base '/bureau-pilote/' --outDir $env:KIARA_BUILD_DESKTOP_PILOT --emptyOutDir
            if ($LASTEXITCODE -ne 0) { throw 'La compilation du bureau pilote a échoué.' }
        } finally { Pop-Location }
        $env:KIARA_BUILD_WIREGUARD = (Get-Item -LiteralPath $WireGuardBinary).FullName
        & $python -I -m PyInstaller --noconfirm --distpath $DistributionDirectory --workpath (Join-Path $DistributionDirectory 'build') (Join-Path $PSScriptRoot 'kiara-relay.spec')
    } finally {
        $env:KIARA_BUILD_WIREGUARD = $previousBridge
        $env:KIARA_BUILD_GANTT_LOCAL = $previousGantt
        $env:KIARA_BUILD_DESKTOP_PILOT = $previousPilot
    }
} else {
    $planningData = @('--paths', (Join-Path $root 'agent/backend'))
    foreach ($asset in @('planning_local.html', 'planning_local.js', 'planning_local.css')) {
        $planningData += @('--add-data', ((Join-Path $PSScriptRoot $asset) + ';.'))
    }
    & $python -I -m PyInstaller --noconfirm --onefile $consoleMode @planningData --collect-all kiara_shared --collect-all webview --collect-all pythonnet --collect-all clr_loader --name $binaryName --icon (Join-Path $PSScriptRoot "fred.ico") --version-file (Join-Path $PSScriptRoot "product-version.txt") --add-data $voiceData --add-data $voiceJsData --add-data $conversationJsData --add-data $workspaceData --add-data $uiCssData --add-data $uiJsData --add-data $projectConversationData --add-data $projectCompanionData --add-data $projectReplyJsData --add-data $projectReplyCssData --add-data $attachmentsData --add-data $selectionData --add-data $thinkingData --add-data $markdownData --add-data $correctorData --add-data $markdownVendor --add-data ((Join-Path $PSScriptRoot 'chat.html') + ';.') --add-data ((Join-Path $PSScriptRoot 'LICENSE.txt') + ';.') --add-data ((Join-Path $PSScriptRoot 'THIRD-PARTY.txt') + ';.') --add-binary ($WireGuardBinary + ';.') @tlsData --distpath $DistributionDirectory --workpath (Join-Path $DistributionDirectory 'build') --specpath (Join-Path $DistributionDirectory 'spec') (Join-Path $PSScriptRoot 'client.py')
}
if ($LASTEXITCODE -ne 0) { throw 'La compilation du client a echoue.' }
& $python (Join-Path $root 'maintenance/check_windows_artifact.py') --artifact (Join-Path $DistributionDirectory ("$binaryName.exe")) --result (Join-Path $DistributionDirectory 'self-test.txt')
if ($LASTEXITCODE -ne 0) { throw 'Le client construit ne passe pas sa vérification native.' }
& $python (Join-Path $root 'maintenance\build_manifest.py') --component windows --artifact (Join-Path $DistributionDirectory ("$binaryName.exe")) --output (Join-Path $DistributionDirectory 'build-manifest.json')
if ($LASTEXITCODE -ne 0) { throw 'Inventaire de compilation Windows impossible.' }
if (!$SkipManifest) {
    if ($DistributionDirectory -ne [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'dist'))) { throw 'La signature du manifeste nécessite le dossier de distribution par défaut ; utiliser -SkipManifest pour une compilation isolée.' }
    & $python (Join-Path $root 'lanceur\releases.py')
    if ($LASTEXITCODE -ne 0) { throw 'La creation du manifeste de version a echoue.' }
}
