param(
    [Parameter(Mandatory)][ValidateSet('qwen4','flash-next')][string]$Modele,
    [string]$RuntimeHttp
)

$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if (!$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Ouvrez PowerShell en tant qu'administrateur pour redémarrer le lanceur de production."
}
$data = 'D:\Kiara\donnees-lanceur'
$console = 'http://127.0.0.1:8765'
$profile = Join-Path (Join-Path $data 'profils-strata') $Modele
$base = Get-Content -LiteralPath (Join-Path $profile 'base-strata.json') -Raw | ConvertFrom-Json
$settings = Get-Content -LiteralPath (Join-Path $profile 'reglages.json') -Raw | ConvertFrom-Json
$task = Get-ScheduledTask -TaskPath '\' -TaskName 'Kiara - ouverture de session'
$startup = [regex]::Match($task.Actions[0].Arguments, '-File "(D:\\Kiara\\versions\\[0-9.]+\\Demarrer-Production\.ps1)"')
if (!$startup.Success) { throw 'Chemin de démarrage de la production Kiara introuvable.' }
$launcher = $startup.Groups[1].Value

function Invoke-Console($Route, $Body) {
    if ($null -eq $Body) {
        return Invoke-RestMethod "$console/api/$Route" -TimeoutSec 10
    }
    $page = Invoke-WebRequest "$console/" -UseBasicParsing -TimeoutSec 5
    $match = [regex]::Match($page.Content, '<meta name="launcher-token" content="([^"]+)">')
    if (!$match.Success) { throw 'Session de la console Kiara indisponible.' }
    Invoke-RestMethod "$console/api/$Route" -Method Post -ContentType 'application/json' `
        -Headers @{ 'X-Launcher-Token' = $match.Groups[1].Value } `
        -Body (ConvertTo-Json -InputObject $Body -Depth 20 -Compress) -TimeoutSec 50
}

function Write-Config($Path, $Content) {
    $temporary = "$Path.$([guid]::NewGuid().ToString('N')).tmp"
    try {
        [IO.File]::WriteAllText($temporary, $Content, [Text.UTF8Encoding]::new($false))
        [IO.File]::Replace($temporary, $Path, [NullString]::Value)
    } finally { [IO.File]::Delete($temporary) }
}

function Assert-Idle {
    $status = Invoke-Console 'state'
    $remote = Invoke-Console 'remote'
    if ($status.queue.active -or $status.queue.waiting -or $remote.active -or $remote.agent_active) {
        throw 'Des demandes Kiara sont en cours. Laissez-les se terminer avant de changer de modèle.'
    }
    return $status
}

function Start-Profile($Settings) {
    $response = Invoke-Console 'start' $Settings
    if ($response.status -ne 'chargement') { throw "La console n'a pas confirmé le chargement." }
    $deadline = (Get-Date).AddMinutes(12)
    do {
        Start-Sleep -Seconds 4
        $status = Invoke-Console 'state'
        if ($status.status -eq 'erreur') { throw $status.error }
        if ($status.status -eq 'pret') {
            $model = Invoke-RestMethod "http://127.0.0.1:$($Settings.port)/v1/models" -TimeoutSec 5
            if ($model.data[0].id -ne $Settings.model_name -or $model.data[0].context_length -ne $Settings.context) {
                throw 'Le modèle ou le contexte retourné par Strata diffère du profil.'
            }
            return
        }
    } while ((Get-Date) -lt $deadline)
    throw "Le modèle n'a pas été déclaré prêt dans les douze minutes."
}

function Read-ConsoleIdentity {
    $health = Invoke-RestMethod "$console/health" -TimeoutSec 5
    if ($health.service -ne 'qwen-launcher') { throw 'Lanceur Kiara indisponible.' }
    Get-Content -LiteralPath (Join-Path $data 'interface.pid.json') -Raw | ConvertFrom-Json
}

if (!(Test-Path -LiteralPath $settings.exe -PathType Leaf) -or
    !(Test-Path -LiteralPath $base.vision.exe -PathType Leaf)) {
    throw "Moteur Strata ou lecteur d'images introuvable."
}

$leasePath = Join-Path $data 'profils-strata\bascule.lock'
$lease = [IO.File]::Open($leasePath, 'OpenOrCreate', 'ReadWrite', 'None')
try {
    $null = & $launcher -VerifierBascule -SansNavigateur -SansActiverLivraisons
    $before = Assert-Idle
    $identity = Read-ConsoleIdentity
    if ($before.status -eq 'chargement') { throw 'Un modèle est déjà en cours de chargement.' }
    $current = Invoke-Console 'settings'
    foreach ($name in 'host','port','api_key','cors_origins','trusted_origins') {
        $base.$name = $current.$name
        $settings.$name = $current.$name
    }
    $files = @{
        'base-strata.json' = ConvertTo-Json $base -Depth 20
        'reglages.json' = ConvertTo-Json $settings -Depth 20
        'reglages-par-defaut.json' = ConvertTo-Json $settings -Depth 20
    }
    if ($RuntimeHttp) {
        $files['strata-http-runtime.json'] = Get-Content -LiteralPath $RuntimeHttp -Raw
    }
    $previous = @{}
    foreach ($name in $files.Keys) {
        $previous[$name] = [IO.File]::ReadAllText((Join-Path $data $name))
    }
    $previous['derniers-reglages-valides.json'] = [IO.File]::ReadAllText((Join-Path $data 'derniers-reglages-valides.json'))
    if ($before.running) {
        $stopped = Invoke-Console 'stop' @{}
        if ($stopped.status -ne 'arrete') { throw "La console n'a pas confirmé l'arrêt." }
    }
    try {
        foreach ($name in $files.Keys) { Write-Config (Join-Path $data $name) $files[$name] }
        & $launcher -Redemarrer -SansNavigateur -SansActiverLivraisons
        Start-Profile $settings
        Write-Output "$($settings.model_name) prêt, contexte $($settings.context)."
    } catch {
        $failure = $_
        try {
            $currentIdentity = $null
            try { $currentIdentity = Read-ConsoleIdentity } catch {}
            try {
                if ($currentIdentity -and (Invoke-Console 'state').running) { $null = Invoke-Console 'stop' @{} }
            } finally {
                foreach ($name in $previous.Keys) { Write-Config (Join-Path $data $name) $previous[$name] }
            }
            if ($currentIdentity.pid -ne $identity.pid -or $currentIdentity.created -ne $identity.created) {
                & $launcher -Redemarrer -SansNavigateur -SansActiverLivraisons
            }
            if ($before.running) { Start-Profile $current }
        } catch {
            throw "Bascule échouée ($($failure.Exception.Message)). Échec du retour au modèle précédent ($($_.Exception.Message))."
        }
        throw $failure
    }
} finally { $lease.Dispose() }
