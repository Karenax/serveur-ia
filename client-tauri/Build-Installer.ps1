param(
    [Parameter(Mandatory)][string]$Relay,
    [Parameter(Mandatory)][string]$TauriCli,
    [string]$AgentCapture,
    [string]$OpenCode,
    [string]$ToolsRoot = (Join-Path (Split-Path $PSScriptRoot -Parent) 'toolchain'),
    [string]$WorkRoot = (Join-Path (Split-Path $PSScriptRoot -Parent) 'toolchain\tauri-work'),
    [string]$Version,
    [switch]$DesktopPilot,
    [switch]$WithBrowser,
    [string]$InventoryPython = (Join-Path (Split-Path $PSScriptRoot -Parent) 'toolchain\build-python\Scripts\python.exe'),
    [string]$SigningTool,
    [string[]]$SigningArguments = @(),
    [string]$SignerThumbprint,
    [ValidateSet('nsis','msi')][string]$Bundle = 'nsis'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$relayFile = Get-Item -LiteralPath $Relay
$cli = (Get-Item -LiteralPath $TauriCli).FullName
if ($relayFile.Name -ne 'kiara-relay.exe' -or $relayFile.PSIsContainer) {
    throw 'Choisir le fichier kiara-relay.exe produit par Build-Client.ps1.'
}
$signed = [bool]$SigningTool
$distribution = [bool]$Version
if ($DesktopPilot -and !$distribution) { throw 'Indiquer la version du bureau pilote.' }
if ($WithBrowser -and !$distribution) {
    throw "WithBrowser sert à l’installation complète Windows : indiquer Version."
}
if ($distribution -and $Version -cnotmatch '^(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})\.(0|[1-9][0-9]{0,3})$') {
    throw 'La version Windows doit avoir trois composantes numériques.'
}
if ($distribution -and !$AgentCapture) {
    throw 'Fournir AgentCapture pour installer le composant de capture Windows.'
}
if ($signed -or $SigningArguments.Count -or $SignerThumbprint) {
    if (!$signed -or $SignerThumbprint -notmatch '^[a-fA-F0-9]{40}$' -or !$distribution) {
        throw 'Pour une livraison signée, fournir Version, SigningTool, SignerThumbprint et AgentCapture.'
    }
    $tool = Get-Item -LiteralPath $SigningTool
    if ($tool.PSIsContainer -or $tool.Extension -ne '.exe' -or @($SigningArguments -match '%1').Count) {
        throw 'Fournir un outil de signature EXE. Le chemin du binaire est ajouté en dernier argument.'
    }
    $signCommand = @{ cmd = $tool.FullName; args = @($SigningArguments) + '%1' }
}

function Get-VerifiedInput($Binary, [string]$ManifestName) {
    $manifestPath = Join-Path $Binary.DirectoryName $ManifestName
    if (!(Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        throw "Manifeste de compilation absent pour $($Binary.Name) : $manifestPath"
    }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $artifact = $manifest.artifact
    if ($manifest.version -ne 2 -or $manifest.component -cne 'windows' -or
        $artifact.name -cne $Binary.Name -or $artifact.bytes -ne $Binary.Length -or
        $artifact.sha256 -notmatch '^[a-fA-F0-9]{64}$') {
        throw "Manifeste de compilation incohérent pour $($Binary.Name)."
    }
    $hash = (Get-FileHash -LiteralPath $Binary.FullName -Algorithm SHA256).Hash
    if ($hash -ne $artifact.sha256) {
        throw "Empreinte de compilation invalide pour $($Binary.Name)."
    }
    return [ordered]@{
        name = $Binary.Name
        source_sha256 = $hash.ToLowerInvariant()
        manifest = $ManifestName
        manifest_sha256 = (Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256).Hash.ToLowerInvariant()
    }
}

function Copy-VerifiedInput($Binary, [string]$Destination, [string]$ExpectedHash) {
    Copy-Item -LiteralPath $Binary.FullName -Destination $Destination
    if ((Get-FileHash -LiteralPath $Destination -Algorithm SHA256).Hash -ne $ExpectedHash) {
        throw "Empreinte inattendue après copie de $($Binary.Name)."
    }
}

function Assert-Publisher([string]$Path) {
    $signature = Get-AuthenticodeSignature -LiteralPath $Path
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Thumbprint -ne $SignerThumbprint) {
        throw "Signature Authenticode invalide ou éditeur inattendu pour $Path ($($signature.Status))."
    }
}

function Sign-Sidecar([string]$Path) {
    & $tool.FullName @SigningArguments $Path
    if ($LASTEXITCODE -ne 0) { throw "La signature de $Path a échoué." }
    Assert-Publisher $Path
}
function Assert-DesktopSubsystem([string]$Path) {
    $reader = [IO.BinaryReader]::new([IO.File]::OpenRead($Path))
    try {
        $reader.BaseStream.Position = 0x3c
        $optionalHeader = $reader.ReadUInt32() + 24
        $reader.BaseStream.Position = $optionalHeader + 68
        if ($reader.ReadUInt16() -ne 2) {
            throw 'Kiara.exe doit utiliser le sous-système graphique Windows.'
        }
    } finally {
        $reader.Dispose()
    }
}
$relayInput = Get-VerifiedInput $relayFile 'build-manifest.json'
if ($AgentCapture) {
    $captureFile = Get-Item -LiteralPath $AgentCapture
    if ($captureFile.Name -ne 'kiara-agent-capture.exe' -or $captureFile.PSIsContainer) {
        throw 'Choisir le fichier kiara-agent-capture.exe produit par Build-AgentCapture.ps1.'
    }
    $captureInput = Get-VerifiedInput $captureFile 'kiara-agent-capture.build-manifest.json'
}
if ($distribution) {
    & $InventoryPython -B (Join-Path $root 'maintenance\check_relay_bureau.py') --relay $relayFile.FullName
    if ($LASTEXITCODE -ne 0) {
        throw 'Le Bureau partagé desktop-pilot est absent ou incomplet dans le relais fourni.'
    }
}

$requiredCliVersion = '2.13.0'
$requiredCliSha256 = 'bf4fb1860f538c234a844ccbe9694f77f19401236bec1c8c3e663236b0fe0265'
if ((Get-FileHash -LiteralPath $cli -Algorithm SHA256).Hash -ine $requiredCliSha256) {
    throw "Empreinte invalide pour Tauri CLI $requiredCliVersion. Utiliser le binaire Windows x64 officiel."
}
$cliVersion = & $cli tauri --version
if ($LASTEXITCODE -ne 0 -or $cliVersion -ne "tauri-cli $requiredCliVersion") {
    throw "Utiliser Tauri CLI $requiredCliVersion."
}
. (Join-Path $root 'maintenance\tauri-dev-env.ps1') -ToolsRoot $ToolsRoot -WorkRoot $WorkRoot

$stage = Join-Path $PSScriptRoot 'installer-input'
New-Item -ItemType Directory -Path $stage -Force | Out-Null


. (Join-Path $root 'maintenance\prepare_nsis_tools.ps1')
$locks = @()
$nsisEnvironment = @{}
foreach ($name in @('NSIS_PATH', 'NSISDIR', 'NSISCONFDIR')) {
    $nsisEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
try {
    $lockPaths = @(
        (Join-Path $stage '.kiara-installer.lock')
        (Join-Path $env:CARGO_TARGET_DIR '.kiara-installer.lock')
    )
    foreach ($lockPath in $lockPaths) {
        $lockItem = Get-Item -LiteralPath $lockPath -Force -ErrorAction SilentlyContinue
        if ($lockItem -and ($lockItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Verrou de construction indirect : $lockPath"
        }
        try {
            $locks += [IO.File]::Open($lockPath, [IO.FileMode]::OpenOrCreate,
                [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
        } catch [IO.IOException] {
            throw "Verrou de construction inaccessible ($lockPath) : $($_.Exception.Message)"
        }
    }
    if ($Bundle -eq 'nsis') {
        $nsisTools = Initialize-KiaraNsisTools -ToolsRoot $ToolsRoot -TargetRoot $env:CARGO_TARGET_DIR -TauriCliVersion $requiredCliVersion
    }
    $sidecar = Join-Path $stage 'kiara-relay'
    $stagedRelay = "$sidecar-x86_64-pc-windows-msvc.exe"
    Copy-VerifiedInput $relayFile $stagedRelay $relayInput.source_sha256
    $externalBinaries = @('installer-input/kiara-relay')
    if ($AgentCapture) {
        $stagedCapture = Join-Path $stage 'kiara-agent-capture-x86_64-pc-windows-msvc.exe'
        Copy-VerifiedInput $captureFile $stagedCapture $captureInput.source_sha256
        $externalBinaries += 'installer-input/kiara-agent-capture'
    }
    if ($OpenCode) {
        $native = Get-Item -LiteralPath $OpenCode
        $nativeHash = '0cdf1fac4df2697fee155a193063796b4c5fa95ab52afa68599c948c88f3482e'
        Copy-VerifiedInput $native (Join-Path $stage 'opencode-x86_64-pc-windows-msvc.exe') $nativeHash
        $externalBinaries += 'installer-input/opencode'
    }
    $config = @{
        bundle = @{
            active = $true
            targets = @($Bundle)
            useLocalToolsDir = $true
            externalBin = $externalBinaries
            windows = @{ nsis = @{ installMode = 'currentUser'; languages = @('French'); installerHooks = 'installer-hooks.nsh' } }
        }
    }
    if ($Bundle -eq 'msi') {
        $config.bundle.windows = @{ wix = @{ language = 'fr-FR' } }
    }
    if ($OpenCode) {
        $license = Get-Item -LiteralPath (Join-Path $root 'recherche/opencode-local/LICENSE-opencode.txt')
        $licenseHash = '625f0f619133f89bbbb2abe37369613dfa1885eba1e50d02170deb62bb42cb6b'
        Copy-VerifiedInput $license (Join-Path $stage $license.Name) $licenseHash
    }
    $resources = @{}
    if ($OpenCode) { $resources['installer-input/LICENSE-opencode.txt'] = 'LICENSE-opencode.txt' }
    if ($WithBrowser) {
        $browserPackage = Join-Path $stage 'browser'
        & (Join-Path $PSScriptRoot 'Prepare-Browser.ps1') `
            -Destination $browserPackage `
            -ClientQwen (Join-Path $root 'client-qwen') `
            -NodeRoot (Join-Path $root 'toolchain\node')
        $browserInventoryPath = Join-Path $browserPackage 'inventaire-browser.json'
        $browserInventory = Get-Content -LiteralPath $browserInventoryPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($browserInventory.prepared_by -cne 'client-tauri/Prepare-Browser.ps1' -or
            $browserInventory.chromium.executable -cne 'chromium/chrome.exe' -or
            !(Test-Path -LiteralPath (Join-Path $browserPackage 'chromium\chrome.exe') -PathType Leaf) -or
            !(Test-Path -LiteralPath (Join-Path $browserPackage 'node\node.exe') -PathType Leaf) -or
            (Test-Path -LiteralPath (Join-Path $browserPackage 'node.exe') -PathType Leaf) -or
            !(Test-Path -LiteralPath (Join-Path $browserPackage 'kiara_browser.cjs') -PathType Leaf)) {
            throw 'Paquet navigateur incomplet ou incohérent.'
        }
        $resources['installer-input/browser'] = 'browser'
        if ($Bundle -eq 'nsis') { $config.bundle.windows.nsis.compression = 'zlib' }
    }
    if ($resources.Count) { $config.bundle.resources = $resources }
    $buildProfile = @('--debug')
    if ($distribution) {
        $config.productName = if ($DesktopPilot) { 'Kiara Bureau Pilote' } else { 'Kiara' }
        $config.identifier = if ($DesktopPilot) { 'fr.kiara.desktop.pilot' } else { 'fr.kiara.desktop' }
        $config.mainBinaryName = if ($DesktopPilot) { 'KiaraBureauPilote' } else { 'Kiara' }
        $config.version = $Version
        $buildProfile = @()
    }
    if ($signed) {
        Sign-Sidecar $stagedRelay
        Sign-Sidecar $stagedCapture
        $config.bundle.windows.signCommand = $signCommand
    }
    $relayInput['bundled_sha256'] = (Get-FileHash -LiteralPath $stagedRelay -Algorithm SHA256).Hash.ToLowerInvariant()
    $inputs = @($relayInput)
    if ($AgentCapture) {
        $captureInput['bundled_sha256'] = (Get-FileHash -LiteralPath $stagedCapture -Algorithm SHA256).Hash.ToLowerInvariant()
        $inputs += $captureInput
    }
    if ($OpenCode) {
        $inputs += @{ name = 'opencode.exe'; source_sha256 = $nativeHash; bundled_sha256 = $nativeHash }
        $inputs += @{ name = $license.Name; source_sha256 = $licenseHash; bundled_sha256 = $licenseHash }
    }
    if ($WithBrowser) {
        $browserInventoryHash = (Get-FileHash -LiteralPath $browserInventoryPath -Algorithm SHA256).Hash.ToLowerInvariant()
        $inputs += @{ name = 'browser/inventaire-browser.json'; source_sha256 = $browserInventoryHash; bundled_sha256 = $browserInventoryHash }
    }
    $configPath = Join-Path $stage 'installer.json'
    [IO.File]::WriteAllText($configPath, ($config | ConvertTo-Json -Depth 8), [Text.UTF8Encoding]::new($false))

    Push-Location $PSScriptRoot
    try {
        if ($Bundle -eq 'nsis') {
            [Environment]::SetEnvironmentVariable('NSIS_PATH', $nsisTools.CompilerPath, 'Process')
            [Environment]::SetEnvironmentVariable('NSISDIR', $nsisTools.CompilerPath, 'Process')
            [Environment]::SetEnvironmentVariable('NSISCONFDIR', $null, 'Process')
        }
        & $cli tauri build @buildProfile --bundles $Bundle --config $configPath --no-binary-patching -- --locked -j 2
        if ($LASTEXITCODE -ne 0) { throw "La compilation de l’installateur Kiara a échoué." }
        if ($distribution) {
            $release = Join-Path $env:CARGO_TARGET_DIR 'release'
            $builtInstaller = Join-Path $release "bundle\nsis\$($config.productName)_${Version}_x64-setup.exe"
            $installerName = "$($config.productName)_${Version}_x64-setup.exe"
            if ($Bundle -eq 'msi') {
                $builtInstaller = Join-Path $release "bundle\msi\$($config.productName)_${Version}_x64_fr-FR.msi"
                $installerName = "$($config.productName)_${Version}_x64_fr-FR.msi"
            }
            if ($WithBrowser) {
                $installerName = [IO.Path]::GetFileNameWithoutExtension($installerName) + '-complet' + [IO.Path]::GetExtension($installerName)
            }
            $installer = Join-Path ([IO.Path]::GetDirectoryName($builtInstaller)) $installerName
            $desktopBinary = Join-Path $release "$($config.mainBinaryName).exe"
            Assert-DesktopSubsystem $desktopBinary
            if (!(Test-Path -LiteralPath $builtInstaller -PathType Leaf)) {
                throw "Installateur introuvable : $builtInstaller"
            }
            if ($WithBrowser) {
                if (Test-Path -LiteralPath $installer) {
                    throw "Une sortie complète porte déjà ce nom, aucune suppression : $installer"
                }
                Move-Item -LiteralPath $builtInstaller -Destination $installer
            }
            $compact = $false
            if (!$WithBrowser -and $OpenCode -and $Bundle -eq 'nsis' -and (Get-Item -LiteralPath $installer).Length -gt 256MB) {
                $template = Join-Path $release 'nsis/x64/installer.nsi'
                $compiler = Join-Path $nsisTools.CompilerPath 'makensis.exe'
                & $InventoryPython -B (Join-Path $PSScriptRoot 'compact_installer.py') $template $compiler $installer
                if ($LASTEXITCODE) { throw 'Compression du paquet de mise à jour impossible.' }
                if ($signed) { Sign-Sidecar $installer }
                $compact = $true
            }
            if ($signed) {
                Assert-Publisher $desktopBinary
                Assert-Publisher $installer
            }
            $installerHash = Get-FileHash -LiteralPath $installer -Algorithm SHA256
            $evidence = [ordered]@{
                format = 1
                installer = [IO.Path]::GetFileName($installer)
                installer_sha256 = $installerHash.Hash.ToLowerInvariant()
                inputs = $inputs
            }
            if ($Bundle -eq 'nsis') { $evidence.nsis_toolchain = $nsisTools.Evidence }
            else { $evidence.wix = @{ tauri_cli = $requiredCliVersion; language = 'fr-FR' } }
            if ($compact) { $evidence.lzma_dictionary_mib = 128 }
            if ($WithBrowser) {
                $evidence.browser = [ordered]@{
                    package = 'browser'
                    inventory_sha256 = $browserInventoryHash
                    files = @($browserInventory.files).Count
                    chromium = $browserInventory.chromium.version
                    playwright_core = $browserInventory.playwright_core.version
                }
            }
            $inputManifest = "$installer.inputs.json"
            [IO.File]::WriteAllText($inputManifest, ($evidence | ConvertTo-Json -Depth 5), [Text.UTF8Encoding]::new($false))
            & $InventoryPython -B (Join-Path $root 'maintenance/dependency_inventory.py') --scope windows `
                --output "$installer.cdx.json" --artifact $installer --installer-inputs $inputManifest | Out-Host
            if ($LASTEXITCODE -ne 0) { throw 'Inventaire des dépendances du paquet Windows impossible.' }
            $installerHash
        }
    } finally {
        Pop-Location
    }
} finally {
    foreach ($name in $nsisEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($name, $nsisEnvironment[$name], 'Process')
    }
    foreach ($lock in $locks) {
        $lock.Dispose()
    }
}
