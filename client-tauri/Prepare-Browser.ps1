param(
    [Parameter(Mandatory)][string]$Destination,
    [string]$ClientQwen,
    [string]$NodeRoot,
    [string]$ChromiumLicense
)

# Prépare le dossier browser/ livré avec l'installation complète Windows.
# Sources locales uniquement : script du navigateur, Node, playwright-core et le
# Chromium officiel déjà installé par Playwright. Aucun téléchargement, aucune
# suppression de fichier non vérifiée.

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
if (!$ClientQwen) { $ClientQwen = Join-Path $root 'client-qwen' }
if (!$NodeRoot) { $NodeRoot = Join-Path $root 'toolchain\node' }
$requiredPlaywrightVersion = '1.66.1'
$inventoryName = 'inventaire-browser.json'

function Get-Sha256([string]$Path) {
    $stream = [IO.File]::OpenRead($Path)
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $hash = $sha.ComputeHash($stream)
    } finally {
        $stream.Dispose()
        $sha.Dispose()
    }
    return ($hash | ForEach-Object { $_.ToString('x2') }) -join ''
}

function Get-RelativePath([string]$Base, [string]$Path) {
    $baseFull = [IO.Path]::GetFullPath($Base).TrimEnd('\', '/')
    $pathFull = [IO.Path]::GetFullPath($Path)
    if (!$pathFull.StartsWith($baseFull + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "Chemin hors du dossier attendu : $Path"
    }
    return $pathFull.Substring($baseFull.Length + 1).Replace('\', '/')
}

function Assert-SourceFile([string]$Path, [string]$Label) {
    $item = Get-Item -LiteralPath $Path -ErrorAction SilentlyContinue
    if (!$item -or $item.PSIsContainer) { throw "Fichier source absent : $Label ($Path)" }
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw "Fichier source indirect refusé : $Label ($Path)"
    }
    return $item
}

function Test-IdenticalFile([string]$Left, [string]$Right) {
    if ((Get-Item -LiteralPath $Left).Length -ne (Get-Item -LiteralPath $Right).Length) { return $false }
    return (Get-Sha256 $Left) -ceq (Get-Sha256 $Right)
}

function Copy-FileWithHash([string]$Source, [string]$DestinationPath) {
    $parent = Split-Path -Path $DestinationPath -Parent
    if (!(Test-Path -LiteralPath $parent -PathType Container)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $sha = [Security.Cryptography.SHA256]::Create()
    $input = [IO.File]::OpenRead($Source)
    $output = [IO.File]::Create($DestinationPath)
    $buffer = [byte[]]::new(1MB)
    try {
        while (($count = $input.Read($buffer, 0, $buffer.Length)) -gt 0) {
            $output.Write($buffer, 0, $count)
            [void]$sha.TransformBlock($buffer, 0, $count, $null, 0)
        }
        [void]$sha.TransformFinalBlock([byte[]]::new(0), 0, 0)
        $hash = ($sha.Hash | ForEach-Object { $_.ToString('x2') }) -join ''
        return $hash
    } finally {
        $input.Dispose()
        $output.Dispose()
        $sha.Dispose()
    }
}

$clientQwenRoot = (Get-Item -LiteralPath $ClientQwen).FullName
$nodeRootFull = (Get-Item -LiteralPath $NodeRoot).FullName
$destinationRoot = [IO.Path]::GetFullPath($Destination).TrimEnd('\', '/')
if ($destinationRoot -eq [IO.Path]::GetPathRoot($destinationRoot).TrimEnd('\', '/')) {
    throw 'Choisir un sous-dossier pour le paquet navigateur, pas une racine de disque.'
}

$browserScript = Assert-SourceFile (Join-Path $clientQwenRoot 'kiara_browser.cjs') 'kiara_browser.cjs'
$nodeExe = Assert-SourceFile (Join-Path $nodeRootFull 'node.exe') 'node.exe'
$nodeLicense = Assert-SourceFile (Join-Path $nodeRootFull 'LICENSE') 'LICENCE Node'
$playwrightRoot = (Get-Item -LiteralPath (Join-Path $clientQwenRoot 'node_modules\playwright-core')).FullName
if ($playwrightRoot -notlike '*\node_modules\playwright-core') {
    throw 'playwright-core doit provenir de client-qwen\node_modules\playwright-core.'
}
$playwrightLicense = Assert-SourceFile (Join-Path $playwrightRoot 'LICENSE') 'LICENCE playwright-core'
$playwrightNotice = Assert-SourceFile (Join-Path $playwrightRoot 'NOTICE') 'NOTICE playwright-core'
$lockPath = Assert-SourceFile (Join-Path $clientQwenRoot 'package-lock.json') 'package-lock.json'

$playwrightPackage = Get-Content -LiteralPath (Join-Path $playwrightRoot 'package.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$lockScript = "const p=require('./package-lock.json').packages['node_modules/playwright-core'];if(!p){process.exit(3)};process.stdout.write(JSON.stringify(p))"
Push-Location $clientQwenRoot
try {
    $lockedJson = & $nodeExe.FullName -e $lockScript
    $lockExit = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($lockExit -eq 3) { throw 'playwright-core est absent de client-qwen\package-lock.json.' }
if ($lockExit -ne 0 -or !$lockedJson) { throw 'Lecture impossible de client-qwen\package-lock.json.' }
$lockedPlaywright = $lockedJson | ConvertFrom-Json
if ($playwrightPackage.version -cne $requiredPlaywrightVersion -or
    "$($lockedPlaywright.version)" -cne $requiredPlaywrightVersion) {
    throw "playwright-core doit être $requiredPlaywrightVersion dans client-qwen et son package-lock.json."
}
if ($playwrightPackage.license -cne 'Apache-2.0' -or "$($lockedPlaywright.license)" -cne 'Apache-2.0') {
    throw 'Licence inattendue pour playwright-core : Apache-2.0 attendue.'
}
if ("$($lockedPlaywright.integrity)" -notmatch '^sha512-') {
    throw 'Empreinte npm absente pour playwright-core dans package-lock.json.'
}

$executableScript = "process.stdout.write(require('playwright-core').chromium.executablePath())"
Push-Location $clientQwenRoot
try {
    $executablePath = & $nodeExe.FullName -e $executableScript
    $nodeExit = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($nodeExit -ne 0) { throw 'Impossible de résoudre le Chromium officiel avec playwright-core.' }
$executablePath = @($executablePath | Where-Object { "$_".Trim() })[-1]
if ($executablePath) { $executablePath = "$executablePath".Trim() }
if (!$executablePath) { throw 'playwright-core ne renvoie aucun chemin Chromium.' }
$chrome = Get-Item -LiteralPath "$executablePath" -ErrorAction SilentlyContinue
if (!$chrome -or $chrome.PSIsContainer -or $chrome.Name -cne 'chrome.exe') {
    throw "Chromium officiel introuvable à l’adresse renvoyée par playwright-core : $executablePath"
}
$chromiumDir = $chrome.DirectoryName
if ($chrome.Attributes -band [IO.FileAttributes]::ReparsePoint) {
    throw 'Le Chromium officiel ne doit pas passer par un lien indirect.'
}

$browsers = Get-Content -LiteralPath (Join-Path $playwrightRoot 'browsers.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$chromiumEntry = @($browsers.browsers | Where-Object { $_.name -ceq 'chromium' })[0]
if (!$chromiumEntry) { throw 'Entrée chromium absente de playwright-core\browsers.json.' }
$revisionRoot = $chromiumDir
$expectedRevisionFolder = "chromium-$($chromiumEntry.revision)"
while ($revisionRoot -and (Split-Path -Path $revisionRoot -Leaf) -cne $expectedRevisionFolder) {
    $revisionRoot = Split-Path -Path $revisionRoot -Parent
}
if (!$revisionRoot) {
    throw "Le Chromium ne provient pas du dossier $expectedRevisionFolder de browsers.json."
}
if (!(Test-Path -LiteralPath (Join-Path $revisionRoot 'INSTALLATION_COMPLETE') -PathType Leaf)) {
    throw "Le Chromium source ne provient pas d’une installation complète du cache officiel Playwright."
}
$chromiumVersion = "$($chrome.VersionInfo.ProductVersion)"
if ($chromiumVersion -cne "$($chromiumEntry.browserVersion)") {
    throw "Version Chromium inattendue : $chromiumVersion au lieu de $($chromiumEntry.browserVersion)."
}
$manifest = Get-ChildItem -LiteralPath $chromiumDir -Filter '*.manifest' -File |
    Where-Object { $_.BaseName -eq $chromiumVersion } | Select-Object -First 1
if (!$manifest) {
    throw "Manifeste de version Chromium absent pour $chromiumVersion."
}
$chromiumFiles = @(Get-ChildItem -LiteralPath $chromiumDir -Recurse -File -Force)
if ($chromiumFiles.Count -lt 50 -or $chrome.Length -lt 1MB) {
    throw 'Installation Chromium incomplète dans le cache officiel.'
}

$chromiumLicenseFile = $null
foreach ($candidate in @(
    $ChromiumLicense
    (Join-Path $chromiumDir 'LICENSE')
    (Join-Path $revisionRoot 'LICENSE')
    (Join-Path $root 'recherche\chromium\LICENSE')
)) {
    if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
        $chromiumLicenseFile = Get-Item -LiteralPath $candidate
        break
    }
}
if (!$chromiumLicenseFile) {
    Write-Warning 'Licence Chromium absente du cache officiel : fournir -ChromiumLicense avant livraison.'
}

$plan = [System.Collections.Generic.List[object]]::new()
$plannedPaths = @{}
function Add-Plan([string]$Source, [string]$Relative) {
    $item = Get-Item -LiteralPath $Source
    if ($item.PSIsContainer) { throw "Fichier attendu : $Source" }
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw "Lien indirect refusé dans les sources : $Source"
    }
    $relativePath = $Relative.Replace('\', '/')
    if ($plannedPaths.ContainsKey($relativePath)) {
        throw "Deux sources produisent le même fichier livré : $relativePath"
    }
    $plannedPaths[$relativePath] = $true
    $plan.Add([pscustomobject]@{ Source = $item.FullName; Relative = $relativePath })
}
Add-Plan $browserScript.FullName 'kiara_browser.cjs'
Add-Plan $nodeExe.FullName 'node/node.exe'
Add-Plan $nodeLicense.FullName 'node/LICENSE'
foreach ($file in Get-ChildItem -LiteralPath $playwrightRoot -Recurse -File -Force) {
    Add-Plan $file.FullName ('node_modules/playwright-core/' + (Get-RelativePath $playwrightRoot $file.FullName))
}
foreach ($file in $chromiumFiles) {
    Add-Plan $file.FullName ('chromium/' + (Get-RelativePath $chromiumDir $file.FullName))
}
if ($chromiumLicenseFile) {
    Add-Plan $chromiumLicenseFile.FullName 'chromium-LICENSE.txt'
}

$totalBytes = ($plan | ForEach-Object { (Get-Item -LiteralPath $_.Source).Length } | Measure-Object -Sum).Sum
$drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($destinationRoot))
if ($drive.AvailableFreeSpace -lt ($totalBytes + 128MB)) {
    throw ("Espace insuffisant sur {0} : {1:N0} Mio requis." -f $drive.Name, (($totalBytes + 128MB) / 1MB))
}

$previous = $null
if (Test-Path -LiteralPath $destinationRoot) {
    if (!(Test-Path -LiteralPath $destinationRoot -PathType Container)) {
        throw "La destination existe et n’est pas un dossier : $destinationRoot"
    }
    if (Get-ChildItem -LiteralPath $destinationRoot -Force) {
        $previousInventoryPath = Join-Path $destinationRoot $inventoryName
        if (!(Test-Path -LiteralPath $previousInventoryPath -PathType Leaf)) {
            throw "Destination non vide et non préparée par Prepare-Browser.ps1 : choisir un répertoire neuf ($destinationRoot)."
        }
        $previous = Get-Content -LiteralPath $previousInventoryPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($previous.format -ne 1 -or $previous.prepared_by -cne 'client-tauri/Prepare-Browser.ps1') {
            throw 'Inventaire existant incohérent : suppression refusée dans la destination.'
        }
        $known = @{}
        foreach ($entry in $previous.files) { $known["$($entry.path)"] = "$($entry.sha256)" }
        foreach ($file in Get-ChildItem -LiteralPath $destinationRoot -Recurse -File -Force) {
            $relative = Get-RelativePath $destinationRoot $file.FullName
            if ($relative -ceq $inventoryName) { continue }
            if (!$known.ContainsKey($relative)) {
                throw "Fichier étranger dans la destination, suppression refusée : $relative"
            }
            if ((Get-Sha256 $file.FullName) -cne $known[$relative]) {
                throw "Empreinte modifiée dans la destination, suppression refusée : $relative"
            }
        }
    }
}

if (!(Test-Path -LiteralPath $destinationRoot -PathType Container)) {
    New-Item -ItemType Directory -Path $destinationRoot -Force | Out-Null
}

$hashes = @{}
$copied = 0
$reused = 0
foreach ($entry in $plan) {
    $target = Join-Path $destinationRoot $entry.Relative.Replace('/', '\')
    $existing = Get-Item -LiteralPath $target -ErrorAction SilentlyContinue
    if ($existing -and $existing.PSIsContainer) {
        throw "Un dossier occupe la place du fichier livré : $($entry.Relative)"
    }
    if ($existing -and !($existing.Attributes -band [IO.FileAttributes]::ReparsePoint) -and
        (Test-IdenticalFile $entry.Source $target)) {
        $hashes[$entry.Relative] = Get-Sha256 $target
        $reused++
        continue
    }
    $hashes[$entry.Relative] = Copy-FileWithHash $entry.Source $target
    $copied++
}

if ($previous) {
    $current = $hashes.Keys | ForEach-Object { $_ }
    foreach ($entry in $previous.files) {
        if ($current -contains "$($entry.path)") { continue }
        $stale = Join-Path $destinationRoot "$($entry.path)".Replace('/', '\')
        if (!(Test-Path -LiteralPath $stale -PathType Leaf)) { continue }
        if ((Get-Sha256 $stale) -cne "$($entry.sha256)") {
            throw "Fichier périmé non conforme, suppression refusée : $($entry.path)"
        }
        Remove-Item -LiteralPath $stale -Force
    }
    Get-ChildItem -LiteralPath $destinationRoot -Recurse -Directory -Force |
        Sort-Object { $_.FullName.Length } -Descending |
        Where-Object { !(Get-ChildItem -LiteralPath $_.FullName -Force) } |
        ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force }
}

$files = @()
foreach ($entry in $plan) {
    $files += [ordered]@{
        path = $entry.Relative
        bytes = (Get-Item -LiteralPath (Join-Path $destinationRoot $entry.Relative.Replace('/', '\'))).Length
        sha256 = $hashes[$entry.Relative]
    }
}
$files = @($files | Sort-Object { $_.path })

$chromiumLicenseHash = $null
if ($chromiumLicenseFile) { $chromiumLicenseHash = $hashes['chromium-LICENSE.txt'] }

$inventory = [ordered]@{
    format = 1
    prepared_by = 'client-tauri/Prepare-Browser.ps1'
    package = 'browser'
    node = [ordered]@{
        version = "$($nodeExe.VersionInfo.ProductVersion)"
        license_sha256 = $hashes['node/LICENSE']
    }
    playwright_core = [ordered]@{
        version = $requiredPlaywrightVersion
        license = 'Apache-2.0'
        integrity = "$($lockedPlaywright.integrity)"
        license_sha256 = $hashes['node_modules/playwright-core/LICENSE']
        notice_sha256 = $hashes['node_modules/playwright-core/NOTICE']
    }
    chromium = [ordered]@{
        revision = "$($chromiumEntry.revision)"
        version = $chromiumVersion
        executable = 'chromium/chrome.exe'
        license_sha256 = $chromiumLicenseHash
    }
    browser_script = [ordered]@{
        name = 'kiara_browser.cjs'
        sha256 = $hashes['kiara_browser.cjs']
    }
    files = $files
}
$inventoryPath = Join-Path $destinationRoot $inventoryName
[IO.File]::WriteAllText($inventoryPath, ($inventory | ConvertTo-Json -Depth 8), [Text.UTF8Encoding]::new($false))
if ((Get-Sha256 $inventoryPath) -notmatch '^[0-9a-f]{64}$') {
    throw 'Inventaire du paquet navigateur illisible après écriture.'
}

Write-Host ("Paquet navigateur préparé : {0} fichiers, {1:N0} Mio ({2} copiés, {3} réutilisés)." -f
    $files.Count, (($files | ForEach-Object { $_.bytes } | Measure-Object -Sum).Sum / 1MB), $copied, $reused)
Write-Host "Chromium $chromiumVersion (révision $($chromiumEntry.revision)), playwright-core $requiredPlaywrightVersion, Node $($nodeExe.VersionInfo.ProductVersion)."
Write-Host "Inventaire SHA-256 : $inventoryPath"
