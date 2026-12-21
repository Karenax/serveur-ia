#Requires -Version 5.1
<#
.SYNOPSIS
    Démarre le prototype graphique ouvert et indépendant du compagnon de mémoire.

.DESCRIPTION
    Une seule commande lance les deux services llama.cpp locaux (embeddings et
    modèle de langage) puis le bureau sur http://127.0.0.1:29367, dans le banc
    isolé D:/temp/kiara-compagnon-lab.

    Le script ne touche ni à la production, ni au Bureau Pilote, ni aux données
    réelles : il n'utilise que le banc de recherche et ses propres dépendances.
    Variables d'environnement modifiées pour ce seul processus, restaurées à la
    sortie, TEMP et TMP compris (dirigés vers le banc). Les journaux sont uniques,
    dans un sous-dossier du banc : supprimés après un succès, conservés en cas
    d'échec.

    Mode -ModeleCharge : n'utilise aucun service de langage lancé ici, mais le
    moteur de génération déjà chargé sur http://127.0.0.1:8080/v1. Le script
    vérifie en lecture seule, par GET /v1/models, que ce moteur n'expose qu'un
    seul modèle, Mistral-5-Nano-Uncensored-Basalt, puis transmet au prototype
    KIARA_COMPAGNON_LLM_MODEL (identifiant exact exposé) et
    KIARA_COMPAGNON_LLM_URL (http://127.0.0.1:8080/v1/chat/completions). Dans ce
    mode, le modèle chargé n'est ni configuré, ni arrêté, ni relancé ; le fichier
    Qwen et le port 29362 ne sont ni vérifiés ni utilisés. Seuls les embeddings
    du banc (port 29361) sont démarrés.

    Arrêt : la touche Entrée demande au bureau de s'arrêter par une commande
    HTTP POST /arret. Le secret aléatoire est transmis au bureau par la
    variable KIARA_LAB_STOP et rappelé dans l'en-tête X-Kiara-Stop ; le bureau
    refuse /arret si l'en-tête ne correspond pas au secret. Passé un délai
    d'attente, le script arrête le PID qu'il a lancé et son enfant direct.
    Dans tous les cas, seuls les processus créés par ce script sont arrêtés.

    Sous Windows, le python.exe du venv délègue au python enfant qui écoute le
    port : le script accepte donc, pour le bureau uniquement, le PID lancé ou
    son enfant direct, vérifié par Get-CimInstance Win32_Process et
    ParentProcessId. Toute autre attribution du port reste une erreur, jamais
    ignorée.

    Les journaux de l'exécution sont supprimés après un succès ; ils sont
    conservés dans le banc en cas d'échec, pour diagnostic.

.PARAMETER SansNavigateur
    N'ouvre pas le navigateur par défaut sur le bureau. Sans effet avec -Recette.

.PARAMETER Recette
    Exécute recette_ouverte.py en console, sans bureau, sans navigateur et sans
    attente d'une touche. Son code de sortie est renvoyé ; le port du bureau
    n'est pas réservé et -Dossier n'est pas utilisé.

.PARAMETER ModeleCharge
    Option explicite : réutilise le modèle de langage déjà chargé sur
    http://127.0.0.1:8080/v1 au lieu de démarrer le service Qwen du banc. Le
    modèle doit exposer un unique modèle, Mistral-5-Nano-Uncensored-Basalt ;
    sinon le script s'arrête avant tout démarrage. Aucun test du fichier Qwen ni
    du port 29362 n'est fait, et le modèle chargé n'est jamais arrêté.

.PARAMETER Semaines
    Exige -ModeleCharge : exécute semaines.py en console, sans bureau, sans
    navigateur et sans attente d'une touche. Son code de sortie est renvoyé ; le
    port du bureau n'est pas réservé et -Dossier n'est pas utilisé.

.PARAMETER Relation
    Exige -ModeleCharge : exécute simulation_relation.py en console, sans bureau,
    sans navigateur et sans attente d'une touche. Son code de sortie est renvoyé ;
    le port du bureau n'est pas réservé et -Dossier n'est pas utilisé.

.PARAMETER Dossier
    Sous-dossier du banc pour les données du prototype bureau. Défaut : ouverte-v2.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File recherche/memoire-compagnon/Demarrer-compagnon.ps1

.EXAMPLE
    pwsh -File recherche/memoire-compagnon/Demarrer-compagnon.ps1 -SansNavigateur -Dossier essai-01

.EXAMPLE
    pwsh -File recherche/memoire-compagnon/Demarrer-compagnon.ps1 -ModeleCharge -Semaines

.EXAMPLE
    pwsh -File recherche/memoire-compagnon/Demarrer-compagnon.ps1 -ModeleCharge -Relation
#>
[CmdletBinding()]
param(
    [switch]$SansNavigateur,
    [switch]$Recette,
    [switch]$ModeleCharge,
    [switch]$Semaines,
    [switch]$Relation,
    [string]$Dossier = 'ouverte-v2'
)

$ErrorActionPreference = 'Stop'

# --------------------------------------------------------------------- chemins

$Source = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
$Lab = 'D:/temp/kiara-compagnon-lab'
$Python = 'D:/OpenViking/venv/Scripts/python.exe'
$Llama = 'D:/OpenViking/llama-cpu-b12977/llama-server.exe'
$ModeleEmbed = 'D:/OpenViking/models/embeddinggemma-300m-qat-Q4_0.gguf'
$ModeleQwen = 'E:/Test3D/spellcast3d/models/qwen-image/Qwen3-VL-8B-Instruct-UD-Q4_K_XL.gguf'

$Hote = '127.0.0.1'
$PortEmbed = 29361
$PortQwen = 29362
$PortBureau = 29367

# Moteur de génération déjà chargé, réutilisé seulement avec -ModeleCharge.
$UrlModelesCharges = 'http://127.0.0.1:8080/v1/models'
$UrlCompletionChargee = 'http://127.0.0.1:8080/v1/chat/completions'
$ModeleAttendu = 'Mistral-5-Nano-Uncensored-Basalt'

$Interface = 'http://{0}:{1}/' -f $Hote, $PortBureau
$SansBureau = $Recette -or $Semaines -or $Relation
$ScriptBureau = if ($Relation) { 'simulation_relation.py' }
    elseif ($Semaines) { 'semaines.py' }
    elseif ($Recette) { 'recette_ouverte.py' }
    else { 'bureau.py' }

# ---------------------------------------------------------------- vérifications

if ($Semaines -and -not $ModeleCharge) {
    throw "-Semaines exige -ModeleCharge : il réutilise le modèle déjà chargé."
}
if ($Relation -and -not $ModeleCharge) {
    throw "-Relation exige -ModeleCharge : il réutilise le modèle déjà chargé."
}
if ($Semaines -and $Recette) {
    throw "-Semaines et -Recette sont deux exécutions en console distinctes : n'en choisir qu'une."
}
if ($Relation -and ($Semaines -or $Recette)) {
    throw "-Relation, -Semaines et -Recette sont des exécutions en console distinctes : n'en choisir qu'une."
}
if ($Dossier -notmatch '^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$') {
    throw "Nom de dossier invalide : lettres, chiffres, tirets ou soulignés attendus."
}
$Necessaires = @($Python, $Llama, $ModeleEmbed)
if (-not $ModeleCharge) { $Necessaires += $ModeleQwen }
foreach ($fichier in $Necessaires) {
    if (-not (Test-Path -LiteralPath $fichier)) { throw "Fichier introuvable : $fichier" }
}
$CheminScript = Join-Path $Source $ScriptBureau
if (-not (Test-Path -LiteralPath $CheminScript)) { throw "Fichier introuvable : $CheminScript" }

if (-not (Test-Path -LiteralPath $Lab)) {
    New-Item -ItemType Directory -Path $Lab | Out-Null
}
$Horodatage = Get-Date -Format 'yyyyMMdd-HHmmss'
$Suite = [guid]::NewGuid().ToString('N').Substring(0, 6)
$Journaux = Join-Path $Lab ('journaux-{0}-{1}' -f $Horodatage, $Suite)
New-Item -ItemType Directory -Path $Journaux | Out-Null

# Dépendances du banc : réutilisation, sinon installation ciblée (jamais dans
# l'environnement Python partagé).
$Deps = Join-Path $Lab 'deps'
if (-not (Test-Path -LiteralPath (Join-Path $Deps 'psutil'))) {
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        throw "uv introuvable : installer psutil dans $Deps selon le README."
    }
    Write-Host 'Installation de psutil dans les dépendances du banc...'
    & uv pip install --target $Deps --python $Python 'psutil==7.2.2'
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $Deps 'psutil'))) {
        throw "Installation de psutil incomplète dans $Deps."
    }
}

# Variables isolées au processus du script (et donc à ses enfants uniquement).
# TEMP et TMP pointent vers le banc pendant l'exécution ; tout est restauré.
$NomsEnv = 'PYTHONPATH', 'PYTHONUTF8', 'PYTHONDONTWRITEBYTECODE', 'KIARA_LAB_STOP',
    'KIARA_COMPAGNON_LLM_MODEL', 'KIARA_COMPAGNON_LLM_URL', 'TEMP', 'TMP'
$EnvAvant = @{}
foreach ($nom in $NomsEnv) {
    $EnvAvant[$nom] = [Environment]::GetEnvironmentVariable($nom, 'Process')
}

# --------------------------------------------------------------------- fonctions

function Test-PortLibre {
    param([int]$Port)
    $ecoute = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($ecoute) { throw "Port $Port déjà occupé (PID $(($ecoute | Select-Object -First 1).OwningProcess)) : arrêt du démarrage." }
}

function Get-EnfantDirect {
    param([int]$Parent)
    Get-CimInstance Win32_Process -Filter ("ParentProcessId = {0}" -f $Parent) -ErrorAction Stop |
        Select-Object -ExpandProperty ProcessId
}

function Confirm-PID {
    param($Processus, [int]$Port, [switch]$EnfantAutorise)
    $Processus.Refresh()
    if ($Processus.HasExited) { throw "Le processus $($Processus.Id) s'est arrêté (port $Port)." }
    $ecoute = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if (-not $ecoute) { throw "Aucune écoute sur le port $Port." }
    $Proprietaire = [int]$ecoute.OwningProcess
    if ($Proprietaire -eq $Processus.Id) { return }
    if ($EnfantAutorise) {
        $Enfants = @(Get-EnfantDirect -Parent $Processus.Id)
        if ($Enfants -contains $Proprietaire) { return }
    }
    throw "Le port $Port appartient au PID $Proprietaire, ni au processus lancé ($($Processus.Id)) ni à son enfant direct autorisé."
}

function Wait-Health {
    param($Processus, [int]$Port, [string]$Nom, [int]$Essais = 150)
    for ($i = 1; $i -le $Essais; $i++) {
        $Processus.Refresh()
        if ($Processus.HasExited) {
            throw "$Nom s'est arrêté au démarrage (code $($Processus.ExitCode)) : voir $Journaux."
        }
        try {
            $reponse = Invoke-WebRequest -Uri ('http://{0}:{1}/health' -f $Hote, $Port) -UseBasicParsing -TimeoutSec 3
            if ($reponse.StatusCode -eq 200) {
                Confirm-PID -Processus $Processus -Port $Port
                return
            }
        } catch {
            # service encore en cours de chargement
        }
        Start-Sleep -Seconds 2
    }
    throw "Santé indisponible sur le port $Port ($Nom) après $Essais essais : voir $Journaux."
}

function Wait-Etat {
    param($Processus, [int]$Essais = 120)
    for ($i = 1; $i -le $Essais; $i++) {
        $Processus.Refresh()
        if ($Processus.HasExited) {
            throw "Le bureau s'est arrêté au démarrage (code $($Processus.ExitCode)) : voir $Journaux."
        }
        try {
            $reponse = Invoke-WebRequest -Uri ($Interface + 'etat') -UseBasicParsing -TimeoutSec 5
            if ($reponse.StatusCode -eq 200) {
                Confirm-PID -Processus $Processus -Port $PortBureau -EnfantAutorise
                return
            }
        } catch {
            # serveur pas encore prêt
        }
        Start-Sleep -Seconds 2
    }
    throw "État indisponible sur le port $PortBureau après $Essais essais : voir $Journaux."
}

function Confirm-ModeleCharge {
    # Lecture seule : le moteur déjà chargé ne doit exposer qu'un modèle, connu.
    try {
        $reponse = Invoke-WebRequest -Uri $UrlModelesCharges -UseBasicParsing -TimeoutSec 15
    } catch {
        throw "Moteur de génération injoignable sur $UrlModelesCharges ($($_.Exception.Message)) : -ModeleCharge exige un modèle déjà chargé."
    }
    if ($reponse.StatusCode -ne 200) {
        throw "Réponse inattendue de $UrlModelesCharges (HTTP $($reponse.StatusCode))."
    }
    try {
        $charge = $reponse.Content | ConvertFrom-Json
    } catch {
        throw "Réponse illisible de $UrlModelesCharges : JSON attendu."
    }
    $liste = @()
    foreach ($cle in 'data', 'models') {
        if ($charge.PSObject.Properties.Name -contains $cle -and $charge.$cle) {
            $liste = @($charge.$cle)
            break
        }
    }
    $identifiants = @($liste | ForEach-Object { [string]$_.id } | Where-Object { $_ })
    if ($identifiants.Count -ne 1) {
        $vus = 'aucun'
        if ($identifiants.Count -gt 0) { $vus = $identifiants -join ', ' }
        throw "-ModeleCharge exige un unique modèle chargé ; exposés : $vus."
    }
    $identifiant = $identifiants[0]
    $nom = [System.IO.Path]::GetFileName($identifiant)
    if ($nom -like '*.gguf') { $nom = $nom.Substring(0, $nom.Length - 5) }
    if ($nom -ne $ModeleAttendu) {
        throw "-ModeleCharge attend $ModeleAttendu ; le moteur expose « $identifiant »."
    }
    return $identifiant
}

function Stop-Bureau {
    param($Processus, [string]$Secret)
    if (-not $Processus) { return }
    $Processus.Refresh()
    if ($Processus.HasExited) { return }
    try {
        Invoke-WebRequest -Uri ($Interface + 'arret') -Method Post -UseBasicParsing -TimeoutSec 10 `
            -Headers @{ 'X-Kiara-Stop' = $Secret } -ContentType 'application/json' -Body '{}' | Out-Null
        Write-Host 'Arrêt demandé au bureau.'
    } catch {
        Write-Host "Arrêt HTTP indisponible ($($_.Exception.Message)) ; secours par PID."
    }
    for ($i = 0; $i -lt 40; $i++) {
        $Processus.Refresh()
        if ($Processus.HasExited) { return }
        Start-Sleep -Milliseconds 250
    }
    Write-Host 'Le bureau ne s''est pas arrêté seul ; arrêt du PID ciblé et de son enfant direct.'
    try {
        foreach ($Enfant in @(Get-EnfantDirect -Parent $Processus.Id)) {
            Stop-Process -Id $Enfant -Force -ErrorAction SilentlyContinue
        }
    } catch {
        Write-Host "Enfants du bureau illisibles ($($_.Exception.Message))."
    }
    Stop-Process -Id $Processus.Id -Force -ErrorAction SilentlyContinue
}

function Stop-Serveur {
    param($Processus, [string]$Nom)
    if (-not $Processus) { return }
    $Processus.Refresh()
    if ($Processus.HasExited) { return }
    Stop-Process -Id $Processus.Id -Force -ErrorAction SilentlyContinue
    Write-Host "$Nom arrêté (PID $($Processus.Id))."
}

function Remove-Journaux {
    param([string]$Dossier)
    $Connus = 'embed-sortie.log', 'embed-erreur.log', 'qwen-sortie.log', 'qwen-erreur.log',
        'bureau-sortie.log', 'bureau-erreur.log'
    foreach ($Nom in $Connus) {
        $Chemin = Join-Path $Dossier $Nom
        if (Test-Path -LiteralPath $Chemin) {
            Remove-Item -LiteralPath $Chemin -Force -ErrorAction SilentlyContinue
        }
    }
    if ((Test-Path -LiteralPath $Dossier) -and
        -not (Get-ChildItem -LiteralPath $Dossier -Force | Select-Object -First 1)) {
        Remove-Item -LiteralPath $Dossier -Force -ErrorAction SilentlyContinue
    }
}

# ----------------------------------------------------------------------- corps

$Embed = $null
$Qwen = $null
$Bureau = $null
$Secret = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$Succes = $false

try {
    Write-Host "Banc : $Lab"
    $Ports = @($PortEmbed)
    if (-not $ModeleCharge) { $Ports += $PortQwen }
    if (-not $SansBureau) { $Ports += $PortBureau }
    foreach ($port in $Ports) { Test-PortLibre -Port $port }

    $env:PYTHONPATH = $Deps
    $env:PYTHONUTF8 = '1'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:KIARA_LAB_STOP = $Secret
    $env:TEMP = $Lab
    $env:TMP = $Lab

    if ($ModeleCharge) {
        Write-Host "Vérification du modèle déjà chargé sur $UrlModelesCharges..."
        $Modele = Confirm-ModeleCharge
        $env:KIARA_COMPAGNON_LLM_MODEL = $Modele
        $env:KIARA_COMPAGNON_LLM_URL = $UrlCompletionChargee
        Write-Host "Modèle réutilisé : $Modele (ni configuré, ni arrêté, ni relancé)."
    }

    Write-Host 'Démarrage des services llama.cpp locaux...'
    $Embed = Start-Process -FilePath $Llama -WorkingDirectory $Lab -WindowStyle Hidden -PassThru `
        -ArgumentList '--host 127.0.0.1 --port 29361 -m D:/OpenViking/models/embeddinggemma-300m-qat-Q4_0.gguf --alias eg --embedding --embd-normalize 2 --device none -ngl 0 -t 4 -c 2048 -b 2048 -ub 2048' `
        -RedirectStandardOutput (Join-Path $Journaux 'embed-sortie.log') `
        -RedirectStandardError (Join-Path $Journaux 'embed-erreur.log')
    if (-not $ModeleCharge) {
        $Qwen = Start-Process -FilePath $Llama -WorkingDirectory $Lab -WindowStyle Hidden -PassThru `
            -ArgumentList '--host 127.0.0.1 --port 29362 -m E:/Test3D/spellcast3d/models/qwen-image/Qwen3-VL-8B-Instruct-UD-Q4_K_XL.gguf --alias qwen --device none -ngl 0 -t 6 -c 8192 -np 1' `
            -RedirectStandardOutput (Join-Path $Journaux 'qwen-sortie.log') `
            -RedirectStandardError (Join-Path $Journaux 'qwen-erreur.log')
    }

    Wait-Health -Processus $Embed -Port $PortEmbed -Nom 'Embeddings' -Essais 90
    Write-Host "Embeddings prêts (PID $($Embed.Id))."
    if ($Qwen) {
        Wait-Health -Processus $Qwen -Port $PortQwen -Nom 'Modèle qwen' -Essais 300
        Write-Host "Modèle qwen prêt (PID $($Qwen.Id))."
    }

    if ($SansBureau) {
        if ($Relation) {
            Write-Host 'Exécution de simulation_relation.py en console (modèle déjà chargé, sans bureau)...'
        } elseif ($Semaines) {
            Write-Host 'Exécution de semaines.py en console (modèle déjà chargé, sans bureau)...'
        } else {
            Write-Host 'Exécution de la recette ouverte en console...'
        }
        & $Python (Join-Path $Source $ScriptBureau)
        $Code = $LASTEXITCODE
        if ($Code -ne 0) {
            throw "Exécution de $ScriptBureau en échec (code $Code) : voir la sortie console."
        }
        $Succes = $true
    }
    else {
        Write-Host "Lancement du bureau (dossier $Dossier)..."
        $Bureau = Start-Process -FilePath $Python -WorkingDirectory $Source -WindowStyle Hidden -PassThru `
            -ArgumentList @($ScriptBureau, '--dossier', $Dossier) `
            -RedirectStandardOutput (Join-Path $Journaux 'bureau-sortie.log') `
            -RedirectStandardError (Join-Path $Journaux 'bureau-erreur.log')

        Wait-Etat -Processus $Bureau
        Write-Host "Bureau prêt : $Interface (PID $($Bureau.Id))"

        if (-not $SansNavigateur) {
            Start-Process $Interface
        }

        Write-Host ''
        Write-Host 'Appuyez sur Entrée pour arrêter le prototype. Seuls les processus lancés ici seront arrêtés.'
        [void](Read-Host)
        $Succes = $true
    }
}
finally {
    Stop-Bureau -Processus $Bureau -Secret $Secret
    Stop-Serveur -Processus $Qwen -Nom 'Modèle qwen'
    Stop-Serveur -Processus $Embed -Nom 'Embeddings'
    if ($Succes) {
        Remove-Journaux -Dossier $Journaux
        Write-Host 'Journaux de cette exécution supprimés.'
    } elseif (Test-Path -LiteralPath $Journaux) {
        Write-Host "Journaux conservés pour diagnostic : $Journaux"
    }
    foreach ($nom in $NomsEnv) {
        [Environment]::SetEnvironmentVariable($nom, $EnvAvant[$nom], 'Process')
    }
    Write-Host 'Prototype arrêté. Les données du banc restent dans le dossier du prototype.'
}
