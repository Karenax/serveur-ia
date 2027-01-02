#requires -Version 7.0
[CmdletBinding(DefaultParameterSetName='Publication')]
param(
    [Parameter(Mandatory)][string]$Lot,
    [Parameter(ParameterSetName='Verification',Mandatory)][switch]$Verifier,
    [Parameter(ParameterSetName='Scellement',Mandatory)][switch]$Sceller,
    [Parameter(ParameterSetName='Scellement',Mandatory)][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version,
    [Parameter(ParameterSetName='Scellement',Mandatory)][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Retour,
    [Parameter(ParameterSetName='Publication',DontShow)][string]$EmpreinteAutorisee,
    [Parameter(ParameterSetName='Publication',DontShow)][ValidatePattern('^[0-9a-f]{32}$')][string]$SessionRecette
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath "$PSScriptRoot/../..").ProviderPath
$stage = (Resolve-Path -LiteralPath $Lot).ProviderPath
if (!(Get-Item -LiteralPath $stage).PSIsContainer) { throw 'Le lot doit être un dossier.' }
$installation = 'D:\Kiara'
if ($stage.TrimEnd('\') -ieq $installation -or
    $stage.StartsWith("$installation\", [StringComparison]::OrdinalIgnoreCase) -or
    ($Sceller -and !$stage.StartsWith("$repo\", [StringComparison]::OrdinalIgnoreCase))) {
    throw 'Préparez le lot de publication dans le dossier du projet.'
}
$record = Join-Path $stage 'lot-production.json'
$console = 'http://127.0.0.1:8765'
$versions = Join-Path $repo 'installation-kiara\versions'
$installedClient = Join-Path $installation 'Kiara\Kiara.exe'
$channel = Join-Path $installation 'donnees-lanceur/installateurs'
$env:TEMP = 'D:\temp'
$env:TMP = $env:TEMP

function Read-Json([string]$Path) {
    Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
}

function Get-Digest([string]$Path) {
    (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-ConsoleSession([string]$BaseUrl) {
    # Session locale fraîche : le cookie HttpOnly est préféré, le jeton de page
    # reste accepté pour les consoles 4.0.70 qui ne posent pas encore de cookie.
    $page = Invoke-WebRequest "$BaseUrl/" -UseBasicParsing -TimeoutSec 5 -SessionVariable web
    if ($web.Cookies.GetCookies("$BaseUrl/api/")['kiara_launcher']) { return @{ WebSession = $web } }
    $token = [regex]::Match($page.Content, '<meta name="launcher-token" content="([^"]+)">')
    if (!$token.Success) { throw 'Session de la console locale indisponible.' }
    @{ Headers = @{ 'X-Launcher-Token' = $token.Groups[1].Value } }
}

function Get-ConsoleRelease([string]$BaseUrl) {
    $session = Get-ConsoleSession $BaseUrl
    if ($session.WebSession) {
        return Invoke-RestMethod "$BaseUrl/api/releases" -WebSession $session.WebSession -TimeoutSec 5
    }
    Invoke-RestMethod "$BaseUrl/api/releases" -Headers $session.Headers -TimeoutSec 5
}

function Get-PortalInventory([string]$Path) {
    if (!(Test-Path -LiteralPath "$Path/index.html" -PathType Leaf)) { throw "Portail absent ($Path)." }
    $resolved = (Resolve-Path -LiteralPath $Path).ProviderPath
    @(Get-ChildItem -LiteralPath $resolved -File -Recurse | ForEach-Object {
        $relative = [IO.Path]::GetRelativePath($resolved, $_.FullName).Replace('\','/')
        "$relative $(Get-Digest $_.FullName)"
    } | Sort-Object -CaseSensitive)
}

function Assert-NavigationProof($Proof, [string]$Target, [string]$Surface, [switch]$Installed) {
    if ($Proof.format_navigation -eq 2) {
        # 4.0.81 retire la vue « jalons » et ne laisse que trois vues directes
        # dans la rubrique Planning ; les versions antérieures gardent leur recette.
        $sansJalons = [version]$Target -ge [version]'4.0.81'
        $views = if ($sansJalons) {
            'pilotage,equipe,taches,planification,ecarts,charge,modeles,historique,documents,livrables,cdc,connaissance,preparation-documents,reunions,notes,mails,reviews,audio,achats,pointage,nomenclature,ventes,finances'
        } else {
            'pilotage,equipe,taches,planification,jalons,ecarts,charge,modeles,historique,documents,livrables,cdc,connaissance,preparation-documents,reunions,notes,mails,reviews,audio,achats,pointage,nomenclature,ventes,finances'
        }
        $planningDirects = if ($sansJalons) { 3 } else { 4 }
        $oldAccess = 'vue-ensemble,pilotage,pilotage/jalons,pilotage/taches,documents,pilotage/cdc,pilotage/atelier,vue-ensemble/equipe,pilotage/ecarts,documents/livrables,documents/notes,reunions,pilotage/achats,pilotage/pointage,pilotage/nomenclature,documents/connaissance'
        $sizes = @($Proof.resolutions | ForEach-Object { "$($_.width)x$($_.height)" } | Sort-Object)
        if ($Proof.version -ne $Target -or $Proof.surface -ne $Surface -or
            $Proof.rubriques_projet -ne 5 -or ($Proof.sous_vues -join ',') -cne $views -or
            ($Proof.acces_historiques -join ',') -cne $oldAccess -or !$Proof.plus_verifie -or
            !$Proof.roue_affichee -or !$Proof.palette_ouverte -or !$Proof.couleur_appliquee -or
            $Proof.selecteurs_couleur -ne 14 -or !$Proof.droits_creation_verifies -or
            !$Proof.sources_popups -or !$Proof.dossier_reseau -or
            ($sizes -join ',') -cne '1280x720,1920x1080,2560x1440' -or
            @($Proof.resolutions | Where-Object {
                $_.rubriques -ne 5 -or $_.planning_directs_cote_a_cote -ne $planningDirects -or
                ($_.plus -join ',') -cne 'charge,modeles,historique' -or $_.active -cne 'modeles' -or !$_.focus_retabli
            }).Count -ne 0) { throw "Recette incomplète ($Surface)." }
        if ($Surface -in 'web','webview2' -and (
            $Proof.reunions.version -ne $Target -or $Proof.reunions.onglets -ne 3 -or
            !$Proof.reunions.transcription_automatique -or !$Proof.reunions.compte_rendu_automatique -or
            !$Proof.reunions.validation_explicite)) { throw "Recette Réunions incomplète ($Surface)." }
        return
    }
    if ([version]$Target -ge [version]'4.0.52' -or $null -ne $Proof.format_navigation) {
        throw "Format de recette inattendu ($Surface)."
    }
    if ($Installed) {
        if ($Proof.version -ne $Target -or $Proof.rubriques_projet -ne 16 -or
            !$Proof.plus_verifie -or !$Proof.roue_affichee) { throw 'Preuve de vérification Windows incomplète.' }
        return
    }
    $sizes = @($Proof.resolutions | ForEach-Object { "$($_.width)x$($_.height)" } | Sort-Object)
    if ($Proof.rubriques_projet -ne 16 -or !$Proof.roue_affichee -or !$Proof.couleur_appliquee -or
        $Proof.selecteurs_couleur -ne 14 -or ($sizes -join ',') -cne '1280x720,1920x1080,2560x1440' -or
        @($Proof.resolutions | Where-Object {
            $_.total -ne 16 -or $_.directs_cote_a_cote -lt 1 -or $_.directs_cote_a_cote -ge 16 -or !$_.active
        }).Count -ne 0) { throw "Recette incomplète ($Surface)." }
}

function Get-ReturnDirectory([string]$Previous) {
    $directory = Join-Path $versions $Previous
    # Le runtime réellement installé en 4.0.80 est celui sans Hermes.
    if ($Previous -eq '4.0.80') {
        $real = Join-Path $versions '4.0.80-sans-hermes'
        if (Test-Path -LiteralPath (Join-Path $real 'Demarrer-Production.ps1') -PathType Leaf) { return $real }
    }
    if (Test-Path -LiteralPath (Join-Path $directory 'Demarrer-Production.ps1') -PathType Leaf) {
        return $directory
    }

    # La production déjà installée peut encore démarrer depuis l’ancien chemin.
    $legacy = Join-Path $installation "versions\$Previous"
    $wrapper = Join-Path $legacy 'Demarrer-Production.ps1'
    $startup = Get-ScheduledTask -TaskName 'Kiara - ouverture de session' -TaskPath '\' -ErrorAction SilentlyContinue
    if ($startup.Actions.Count -eq 1 -and $startup.Actions[0].WorkingDirectory -ieq $legacy -and
        $startup.Actions[0].Arguments -like ('*"' + $wrapper + '"*')) {
        return $legacy
    }
    return $directory
}

function Get-Inputs([string]$Target, [string]$Previous) {
    if ($Target -notmatch '^\d+\.\d+\.\d+$' -or $Previous -notmatch '^\d+\.\d+\.\d+$' -or
        [version]$Target -le [version]$Previous) { throw 'Versions du candidat et du retour invalides.' }

    $returnDirectory = Get-ReturnDirectory $Previous
    $layout = [ordered]@{
        pilote = "$stage/web-navigation.json"
        webview2 = "$stage/webview2-navigation.json"
        paquet_verifie = "$stage/paquet-verifie.json"
        manifeste = "$stage/kiara-$Target.json"
        paquet = "$stage/Kiara_${Target}_x64-setup.exe"
        publication = "$stage/publier-production.ps1"
        activation = "$stage/activer.ps1"
        installation = "$stage/installer-poste.ps1"
        fin_poste = "$stage/terminer-poste.ps1"
        controle_poste = "$stage/verifier-poste.ps1"
        controle_service = "$stage/verifier-production.py"
        controle_interface = "$stage/verifier-interface.cjs"
        demarrage = "$versions/$Target/Demarrer-Production.ps1"
        demarrage_sources = "$versions/$Target/Start-Interface-Qwen.ps1"
        retour = "$returnDirectory/Demarrer-Production.ps1"
        retour_sources = "$returnDirectory/Start-Interface-Qwen.ps1"
        manifeste_retour = "$channel/kiara-$Previous.json"
        paquet_retour = "$channel/Kiara_${Previous}_x64-setup.exe"
    }
    $hashes = [ordered]@{}
    if ([version]$Target -gt [version]'4.0.53') {
        $wrapperHash = Get-Digest (Join-Path $PSScriptRoot 'Demarrer-Production.ps1')
        if ((Get-Digest $layout.demarrage) -cne $wrapperHash -or (Get-Digest $layout.retour) -cne $wrapperHash) {
            throw 'Le candidat et son retour doivent utiliser le démarrage vérifié des données de production.'
        }
        $layout.manifeste_serveur = Join-Path $stage 'build-manifest-serveur.json'
        $layout.verificateur_serveur = Join-Path $repo 'maintenance/verify_server_runtime.py'
        $layout.verificateur_wheel = Join-Path $repo 'maintenance/build_shared_wheel.py'
    }
    foreach ($item in $layout.GetEnumerator()) {
        if (!(Test-Path -LiteralPath $item.Value -PathType Leaf)) { throw "Fichier manquant ($($item.Key)) : $($item.Value)" }
        $hashes[$item.Key] = Get-Digest $item.Value
    }
    foreach ($optional in 'sage-webview2.json','preparer-profil-verification.py') {
        $extra = Join-Path $stage $optional
        if (Test-Path -LiteralPath $extra -PathType Leaf) { $hashes[$optional] = Get-Digest $extra }
    }
    if ([version]$Target -ge [version]'4.0.52') {
        foreach ($name in 'recette-reunions.cjs','recette-citations.cjs','recette-dossier.cjs') {
            $hashes[$name] = Get-Digest (Join-Path $stage $name)
        }
    }
    $desktop = Read-Json $layout.paquet_verifie
    $signed = Read-Json $layout.manifeste
    $fallback = Read-Json $layout.manifeste_retour
    if ($desktop.version -ne $Target -or $signed.version -ne $Target -or $fallback.version -ne $Previous -or
        $desktop.sha256 -cne $hashes.paquet -or $signed.sha256 -cne $hashes.paquet -or
        $fallback.sha256 -cne $hashes.paquet_retour -or $signed.bytes -ne (Get-Item -LiteralPath $layout.paquet).Length -or
        $fallback.bytes -ne (Get-Item -LiteralPath $layout.paquet_retour).Length -or
        (Get-Digest "$channel/kiara-$Target.json") -cne $hashes.manifeste -or
        (Get-Digest "$channel/Kiara_${Target}_x64-setup.exe") -cne $hashes.paquet) {
        throw 'Les installateurs préparés ou les manifestes diffèrent des artefacts qualifiés.'
    }
    $checkSignatures = @'
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from kiara_shared.releases import verify
manifests = [json.loads(Path(path).read_text(encoding='utf-8-sig')) for path in sys.argv[2:]]
for manifest in manifests:
    verify(manifest, manifests[0]['signing_public_key'])
'@
    $checkSignatures | & "$repo/toolchain/build-python/Scripts/python.exe" -B - "$repo/shared" $layout.manifeste_retour $layout.manifeste
    if ($LASTEXITCODE) { throw 'Signature du paquet invalide pour la clé du point de retour.' }

    foreach ($surface in 'pilote','webview2') {
        $proof = Read-Json $layout[$surface]
        $proofSurface = if ($surface -eq 'pilote') { 'web' } else { 'webview2' }
        Assert-NavigationProof $proof $Target $proofSurface
    }
    if ($layout.Contains('manifeste_serveur')) {
        $oldPython = $env:KIARA_PROJECT_PYTHON
        try {
            $projectPython = Join-Path "$versions/$Target" 'toolchain/agent-portable-e47-20261202/python.exe'
            if (Test-Path -LiteralPath $projectPython -PathType Leaf) {
                $env:KIARA_PROJECT_PYTHON = $projectPython
            }
            $receiptText = & "$repo/toolchain/build-python/Scripts/python.exe" -I -B $layout.verificateur_serveur "$versions/$Target" $layout.manifeste_serveur --data "$installation/donnees-lanceur" --proof $layout.pilote --proof $layout.webview2
        } finally { $env:KIARA_PROJECT_PYTHON = $oldPython }
        if ($LASTEXITCODE) { throw 'Le serveur prêt à démarrer diffère du serveur qualifié en recette.' }
        if (($receiptText | ConvertFrom-Json).manifeste_sha256 -cne $hashes.manifeste_serveur) {
            throw 'Le manifeste du serveur a changé pendant le contrôle.'
        }
        foreach ($key in 'pilote','webview2','verificateur_serveur','verificateur_wheel') {
            if ((Get-Digest $layout[$key]) -cne $hashes[$key]) { throw "Entrée du lot modifiée pendant le contrôle ($key)." }
        }
    }
    $inventory = Get-PortalInventory "$stage/dist-web"
    $runtimeInventory = Get-PortalInventory "$versions/$Target/agent/web/dist"
    if (Compare-Object $inventory $runtimeInventory -CaseSensitive) { throw 'Le portail prêt à démarrer diffère du portail qualifié.' }
    [ordered]@{format=1; version=$Target; retour=$Previous; fichiers=$hashes; portail=$inventory}
}

if ($Sceller) {
    if (Test-Path -LiteralPath $record) { throw 'Lot déjà scellé. Conservez son manifeste avec les preuves avant de préparer un autre lot.' }
    $data = Get-Inputs $Version $Retour
    $data | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $record -Encoding utf8
    Write-Output "Lot Kiara $Version scellé. Point de retour $Retour."
    return
}

$recordDigest = Get-Digest $record
if ($EmpreinteAutorisee -and $recordDigest -cne $EmpreinteAutorisee) { throw 'Le lot a changé depuis la demande Windows.' }
$expected = Read-Json $record
if ($expected.format -ne 1) { throw 'Format du lot de publication inconnu.' }
$current = Get-Inputs $expected.version $expected.retour
if (($expected.fichiers | ConvertTo-Json -Compress) -cne ($current.fichiers | ConvertTo-Json -Compress) -or
    (Compare-Object $expected.portail $current.portail -CaseSensitive) -or (Get-Digest $record) -cne $recordDigest) {
    throw 'Le lot a changé depuis son scellement. Vérifiez le candidat et sa recette.'
}

$live = (Get-ConsoleRelease $console).desktop_version
$installed = (Get-Item -LiteralPath $installedClient).VersionInfo.ProductVersion
Write-Output "Lot $($expected.version) vérifié. Serveur $live, poste $installed, retour $($expected.retour)."
if ($Verifier) { return }
$local4054 = $expected.version -eq '4.0.54' -and $expected.retour -eq '4.0.53' -and
    $installed -eq '4.0.54' -and
    (Get-Digest $installedClient) -eq '2e27a151f7318500c669883a3dd8751c82ed8663073fcea57c6b066132f259cb' -and
    (Get-Digest "$installation/Kiara/kiara-relay.exe") -eq '746afe141f8264f04fc07b964fb507c0a7b24f38e53210723eb18ddcb22d0995' -and
    (Get-Digest "$installation/Kiara/kiara-agent-capture.exe") -eq '4d65df0a0d1fc51dc04892bf817c42480bfa7af87c05d3c62fdea5ad8cb8ea1b'
if ($live -ne $expected.retour -or ($installed -ne $expected.retour -and !$local4054)) {
    throw 'Le serveur et le poste doivent être sur la version de retour pour une nouvelle bascule.'
}
if (Get-Process -Name Kiara -ErrorAction SilentlyContinue) { throw 'Fermez la fenêtre Kiara après avoir enregistré votre travail.' }

$shell = (Get-Process -Id $PID).Path
$identity = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
if (!$identity.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $session = [guid]::NewGuid().ToString('N')
    Write-Output 'Validez la demande Windows pour lancer la bascule.'
    $arguments = '-NoProfile -File "{0}" -Lot "{1}" -EmpreinteAutorisee {2} -SessionRecette {3}' -f $PSCommandPath,$stage,$recordDigest,$session
    $child = Start-Process -FilePath $shell -ArgumentList $arguments -Verb RunAs -WindowStyle Hidden -PassThru
    $requestPath = Join-Path $stage "poste-a-verifier-$session.json"
    while (!$child.HasExited -and !(Test-Path -LiteralPath $requestPath)) { Start-Sleep -Seconds 1 }
    if (!$child.HasExited) {
        $checkOk = $false
        try {
            $request = Read-Json $requestPath
            $check = Join-Path $stage 'verifier-poste.ps1'
            if ($request.version -ne $expected.version -or (Get-Digest $check) -ne $expected.fichiers.controle_poste) {
                throw 'Demande de recette Windows différente du lot validé.'
            }
            Write-Output 'Vérification du client installé dans la session Windows normale.'
            & $shell -NoProfile -File $check -HttpsIsole *> (Join-Path $stage 'verification-poste-session.log')
            if ($LASTEXITCODE) { throw 'La vérification Windows a échoué. Voir verification-poste-session.log.' }
            $proof = Read-Json (Join-Path $stage "windows-production-$($expected.version).json")
            Assert-NavigationProof $proof $expected.version 'windows-production' -Installed
            $checkOk = $true
        } catch { Write-Output $_.Exception.Message }
        $answer = Join-Path $stage "poste-verifie-$session.json"
        @{version=$expected.version; ok=$checkOk} | ConvertTo-Json | Set-Content -LiteralPath "$answer.pending" -Encoding utf8
        Move-Item -LiteralPath "$answer.pending" -Destination $answer
    }
    $child.WaitForExit()
    if ($child.ExitCode) { throw "La bascule a échoué. Consultez $stage/publication.log (code $($child.ExitCode))." }
    return
}

$lockPath = Join-Path $env:TEMP 'kiara-publication.lock'
try { $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None') }
catch [IO.IOException] { throw "Verrou de publication indisponible ($lockPath). Vérifiez la bascule en cours." }
try {
    $start = Get-Date
    $finalInputs = Get-Inputs $expected.version $expected.retour
    if (($finalInputs.fichiers | ConvertTo-Json -Compress) -cne ($expected.fichiers | ConvertTo-Json -Compress) -or
        (Compare-Object $expected.portail $finalInputs.portail -CaseSensitive) -or (Get-Digest $record) -cne $recordDigest) {
        throw 'Le candidat a changé avant son activation.'
    }
    if ((Get-ConsoleRelease $console).desktop_version -ne $expected.retour) {
        throw 'La production a changé pendant les contrôles du lot.'
    }
    if ($SessionRecette) { $env:KIARA_PUBLICATION_SESSION_RECETTE = $SessionRecette }
    & $shell -NoProfile -File (Join-Path $stage 'publier-production.ps1')
    if ($LASTEXITCODE) { throw "La bascule a échoué. Consultez $stage/publication.log (code $LASTEXITCODE)." }
    $receipt = Get-Item -LiteralPath (Join-Path $stage 'publication-reussie.json')
    $result = Read-Json $receipt.FullName
    $observed = (Get-ConsoleRelease $console).desktop_version
    $observedWindows = (Get-Item -LiteralPath $installedClient).VersionInfo.ProductVersion
    $startup = Get-ScheduledTask -TaskName 'Kiara - ouverture de session' -TaskPath '\'
    $wrapper = Join-Path (Join-Path $versions $expected.version) 'Demarrer-Production.ps1'
    if ($result.statut -ne 'verifie' -or $result.version -ne $expected.version -or $result.retour -ne $expected.retour -or
        $receipt.LastWriteTime -lt $start -or $observed -ne $expected.version -or $observedWindows -ne $expected.version -or
        $startup.Actions.Count -ne 1 -or $startup.Actions[0].Arguments -notlike ('*"' + $wrapper + '"*')) {
        throw 'Le serveur, le poste, le démarrage automatique ou la preuve de publication finale ne concordent pas.'
    }
    Write-Output "Kiara $observed en production et sur ce poste. Retour disponible : $($expected.retour)."
} finally {
    $lock.Dispose()
}
