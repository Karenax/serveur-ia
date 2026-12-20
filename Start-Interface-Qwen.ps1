param([switch]$SansNavigateur,[switch]$PreserverEtatModele,[switch]$Redemarrer,[switch]$VerifierBascule,[switch]$SansActiverLivraisons,
      [Parameter(DontShow)][switch]$PublicationEnCours)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$port = if ($env:KIARA_CONSOLE_PORT) { [int]$env:KIARA_CONSOLE_PORT } elseif ($env:KIARA_DATA_DIR) { 8765 } else { 18765 }
if ($port -lt 1 -or $port -gt 65535) { throw 'Port de console Kiara invalide.' }
$url = "http://127.0.0.1:$port"
$dataDirectory = if ($env:KIARA_DATA_DIR) {
    [IO.Path]::GetFullPath($env:KIARA_DATA_DIR)
} else { Join-Path $root '.kiara-dev/lanceur' }
$isDevelopment = $dataDirectory -ieq [IO.Path]::GetFullPath((Join-Path $root '.kiara-dev/lanceur'))
if ($isDevelopment) { $SansActiverLivraisons = $true }

function Resolve-KiaraLauncherPython([string]$ProjectRoot, [string]$DataDirectory) {
    if ($env:KIARA_RUNTIME_PYTHON) {
        return [IO.Path]::GetFullPath($env:KIARA_RUNTIME_PYTHON)
    }
    $runtimeFile = Join-Path $DataDirectory 'launcher-runtime.json'
    if (!(Test-Path -LiteralPath $runtimeFile)) {
        return Join-Path $ProjectRoot 'Strata-src\.venv\Scripts\python.exe'
    }
    $runtime = Get-Content -LiteralPath $runtimeFile -Raw | ConvertFrom-Json
    if ($runtime.format -ne 1 -or $runtime.python -isnot [string] -or !$runtime.python -or
        [IO.Path]::IsPathRooted($runtime.python) -or $runtime.python -match '[:*?]' -or
        $runtime.sha256 -isnot [string] -or $runtime.sha256 -notmatch '\A[0-9a-f]{64}\z') {
        throw 'Configuration du Python du lanceur invalide.'
    }
    $toolchain = (Join-Path $ProjectRoot 'toolchain') + [IO.Path]::DirectorySeparatorChar
    $candidate = [IO.Path]::GetFullPath((Join-Path $ProjectRoot $runtime.python))
    if (!$candidate.StartsWith($toolchain, [StringComparison]::OrdinalIgnoreCase) -or
        [IO.Path]::GetFileName($candidate) -ine 'python.exe' -or
        !(Test-Path -LiteralPath $candidate -PathType Leaf)) {
        throw 'Python du lanceur introuvable dans toolchain.'
    }
    if ((Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash -ine $runtime.sha256) {
        throw 'Empreinte du Python du lanceur inattendue.'
    }
    return $candidate
}
$python = Resolve-KiaraLauncherPython $root $dataDirectory
$app = Join-Path $root 'lanceur\app.py'
$pendingRelease = Join-Path $root 'client-qwen\dist\release-pending.json'
$pendingBridge = Join-Path $root 'client-qwen\dist\wireguard-bridge-pending.exe'
$agentConfig = Join-Path $dataDirectory 'project-service.json'
if (!(Test-Path -LiteralPath $agentConfig)) {
    $agentConfig = Join-Path $dataDirectory 'agent-service.json'
}
$expectedAgentProjects = $null
$expectedAgentRuntime = $null

function Get-ConsoleSession([string]$BaseUrl) {
    # Session locale fraîche : cookie HttpOnly préféré, jeton de page en repli
    # pour les consoles 4.0.70 qui ne posent pas encore de cookie.
    $page = Invoke-WebRequest "$BaseUrl/" -UseBasicParsing -TimeoutSec 3 -SessionVariable web
    if ($web.Cookies.GetCookies("$BaseUrl/api/")['kiara_launcher']) { return @{ WebSession = $web } }
    $token = [regex]::Match($page.Content, '<meta name="launcher-token" content="([^"]+)">')
    if (!$token.Success) { throw 'Jeton de la console locale absent.' }
    @{ Headers = @{ 'X-Launcher-Token' = $token.Groups[1].Value } }
}

function Invoke-ConsoleGet([string]$BaseUrl, [string]$Route, [int]$TimeoutSec) {
    $session = Get-ConsoleSession $BaseUrl
    if ($session.WebSession) {
        return Invoke-RestMethod "$BaseUrl/api/$Route" -WebSession $session.WebSession -TimeoutSec $TimeoutSec
    }
    Invoke-RestMethod "$BaseUrl/api/$Route" -Headers $session.Headers -TimeoutSec $TimeoutSec
}

function Invoke-ProjectService([string]$BaseUrl, [hashtable]$Headers, [int]$TimeoutSec, [switch]$Catalogue) {
    $suffix = if ($Catalogue) { '/catalogue' } else { '' }
    try {
        return Invoke-RestMethod "$BaseUrl/api/project-service$suffix" -Headers $Headers -TimeoutSec $TimeoutSec
    } catch {
        if ([int]$_.Exception.Response.StatusCode -ne 404) { throw }
        return Invoke-RestMethod "$BaseUrl/api/agent-service$suffix" -Headers $Headers -TimeoutSec $TimeoutSec
    }
}

$existing = $null
try { $existing = Invoke-RestMethod ($url + '/health') -TimeoutSec 2 } catch {}
if ($Redemarrer -and !$VerifierBascule -and !$PublicationEnCours -and $existing.service -eq 'qwen-launcher') {
    $live = Invoke-ConsoleGet $url 'remote' 3
    if ($null -ne $live.publication) {
        if ($live.maintenance) { throw 'Kiara est en maintenance.' }
        $marker = Join-Path $dataDirectory 'publication-window.json'
        $lockPath = Join-Path $dataDirectory 'publication-window.lock'
        $lease = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
        $pending = $marker + '.' + [guid]::NewGuid().ToString('N') + '.pending'
        $opened = $false
        try {
            @{expires = [DateTimeOffset]::UtcNow.AddMinutes(5).ToUnixTimeSeconds()} |
                ConvertTo-Json -Compress | Set-Content -LiteralPath $pending -Encoding UTF8
            if (Test-Path -LiteralPath $marker) { [IO.File]::Replace($pending, $marker, [NullString]::Value) }
            else { [IO.File]::Move($pending, $marker) }
            $opened = $true
            Write-Output 'Les nouvelles demandes Kiara sont mises en attente.'
            & $PSCommandPath @PSBoundParameters -PublicationEnCours
            return
        } finally {
            try {
                if ($opened) { [IO.File]::Delete($marker) }
                [IO.File]::Delete($pending)
            } finally { $lease.Dispose() }
        }
    }
}
$wireGuardCutover = !$SansActiverLivraisons -and
    ($Redemarrer -or $VerifierBascule -or $existing.service -ne 'qwen-launcher') -and
    (Test-Path -LiteralPath $pendingRelease -PathType Leaf) -and (Test-Path -LiteralPath $pendingBridge)
if ($wireGuardCutover) {
    . (Join-Path $root 'lanceur\wireguard-cutover.ps1')
    $activeBridge = Join-Path $root 'client-qwen\wireguard-bridge.exe'
}
if ($VerifierBascule -and ($existing.service -ne 'qwen-launcher' -or !(Test-Path -LiteralPath $agentConfig -PathType Leaf))) {
    throw 'Le controle de bascule exige un lanceur actif et une configuration du service Projets.'
}
if (($Redemarrer -or $VerifierBascule) -and $existing.service -eq 'qwen-launcher') {
    if (!(Test-Path -LiteralPath $python -PathType Leaf) -or !(Test-Path -LiteralPath $app -PathType Leaf)) {
        throw 'Le code ou le runtime du lanceur est introuvable.'
    }
    $agentBeforeRestart = $null
    if (Test-Path -LiteralPath $agentConfig -PathType Leaf) {
        $page = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 3
        $session = [regex]::Match($page.Content, '<meta name="launcher-token" content="([^"]+)">')
        if (!$session.Success) { throw 'Jeton de la console locale absent.' }
        $headers = @{ 'X-Launcher-Token' = $session.Groups[1].Value }
        $agentBeforeRestart = Invoke-ProjectService $url $headers 5
        $preflight = @'
from contextlib import closing
from html.parser import HTMLParser
import json
import sqlite3
import sys
from pathlib import Path
from urllib.parse import urlsplit

root, data = map(Path, sys.argv[1:3])
sys.path.insert(0, str(root / 'lanceur'))
if not (root / 'dependances/kiara-shared/kiara-shared.build-manifest.json').is_file():
    sys.path.insert(1, str(root / 'shared'))
from agent_service import AgentService, service_configuration, web_configuration

class FrontendAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.modules = []
        self.styles = []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == 'script' and attrs.get('type') == 'module':
            self.modules.append(attrs.get('src') or '')
        if tag == 'link' and attrs.get('rel') == 'stylesheet':
            self.styles.append(attrs.get('href') or '')

try:
    service = AgentService(None, **service_configuration(data))
    service.preflight()
    web = web_configuration(data)
    dist = root / 'agent/web/dist'
    assets = FrontendAssets()
    assets.feed((dist / 'index.html').read_text(encoding='utf-8'))
    if not assets.modules or not assets.styles:
        raise ValueError('Portail Kiara incomplet. Recompiler agent/web.')
    for reference in assets.modules + assets.styles:
        url = urlsplit(reference)
        file = (dist / url.path.lstrip('/')).resolve()
        if (url.scheme or url.netloc or not url.path.startswith('/assets/')
                or not file.is_relative_to((dist / 'assets').resolve())
                or not file.is_file() or not file.stat().st_size):
            raise ValueError('Ressource du portail Kiara manquante ou invalide. Recompiler agent/web.')
    erp = service.data / 'erp' / 'minipilot.db'
    with closing(sqlite3.connect(erp.as_uri() + '?mode=ro', uri=True, timeout=3)) as db:
        catalogue = [dict(id=identity, code=code, title=title, status=status)
                     for identity, code, title, status in db.execute('SELECT id, code, title, status FROM projects')]
    grants = None
    if sys.argv[3] == 'initial':
        legacy = data.resolve() / 'espaces-prives' / 'espaces.sqlite3'
        grants = 0
        if legacy.is_file():
            with closing(sqlite3.connect(legacy.as_uri() + '?mode=ro', uri=True, timeout=3)) as db:
                counts = [db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
                          for table in ('projects', 'documents')]
                grants = db.execute("SELECT count(*) FROM settings WHERE key GLOB 'agent-access:*'").fetchone()[0]
            if any(counts):
                raise ValueError(f'Le catalogue Kiara historique contient encore {counts[0]} projets et {counts[1]} documents.')
    runtime = {'worker_groups': service.worker_groups if service.start_workers else (),
               'document_project_root': service.document_project_root,
               'web': web}
    print(json.dumps({'catalogue': catalogue, 'agent_grants': grants, 'runtime': runtime}, ensure_ascii=True))
except (OSError, ValueError, sqlite3.Error) as error:
    sys.exit(str(error))
'@
        $phase = if ($agentBeforeRestart.configured) { 'restart' } else { 'initial' }
        $checked = $preflight | & $python -B - $root $dataDirectory $phase
        if ($LASTEXITCODE -ne 0) { throw 'La configuration du service Projets doit etre corrigee avant le redemarrage.' }
        Write-Output 'Portail Kiara : ressources principales presentes.'
        $cutover = ConvertFrom-Json -InputObject $checked
        $expectedAgentRuntime = $cutover.runtime
        $expectedAgentProjects = @($cutover.catalogue)
        Write-Output "Projets attendus : $($expectedAgentProjects.Count)."
        if ($phase -eq 'initial') {
            Write-Output 'Catalogue Kiara historique : 0 projet, 0 document.'
            if ($cutover.agent_grants -eq 0) {
                Write-Output 'Aucun droit sur les projets enregistre. Attribuez les droits dans Clients & acces apres activation.'
            }
        }
    }
    $identity = Get-Content -LiteralPath (Join-Path $dataDirectory 'interface.pid.json') -Raw | ConvertFrom-Json
    $listeners = @(Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $port -State Listen)
    if ($listeners.Count -ne 1 -or $listeners[0].OwningProcess -ne $identity.pid) {
        throw 'Identite du lanceur non confirmee.'
    }
    $running = Get-Process -Id $identity.pid
    $created = ([DateTimeOffset]$running.StartTime).ToUnixTimeMilliseconds() / 1000
    if ([math]::Abs($created - $identity.created) -gt 0.05) { throw 'Identite du lanceur modifiee.' }
    $deadline = (Get-Date).AddSeconds(60)
    $waiting = $false
    do {
        $remote = Invoke-ConsoleGet $url 'remote' 3
        if ($remote.maintenance) { throw 'Kiara est en maintenance.' }
        if ($PublicationEnCours -and !$remote.publication.pending) { throw 'Mise en attente des demandes non confirmée.' }
        $backup = Invoke-ConsoleGet $url 'backups' 3
        $busy = $remote.active -ne 0 -or $remote.agent_active -gt 0 -or $remote.publication.active -gt 0 -or
            $backup.busy -or $backup.job.state -eq 'running'
        if ($VerifierBascule -and $null -ne $remote.publication) { break }
        if (!$busy -or $VerifierBascule -or (Get-Date) -ge $deadline) { break }
        if (!$waiting) {
            Write-Output 'Attente de la fin des requetes Kiara ou de la sauvegarde.'
            $waiting = $true
        }
        Start-Sleep -Milliseconds 500
    } while ($true)
    if ($busy -and !($VerifierBascule -and $null -ne $remote.publication)) {
        throw 'Kiara traite une requete ou effectue une maintenance.'
    }
    if ($wireGuardCutover) {
        [void](Get-WireGuardCutoverInputs $root $pendingBridge $activeBridge)
    }
    if ($VerifierBascule) {
        Write-Output 'Controle de bascule reussi.'
        return
    }
    $listeners = @(Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $port -State Listen)
    if ($running.HasExited -or $listeners.Count -ne 1 -or $listeners[0].OwningProcess -ne $running.Id) {
        throw 'Le processus du lanceur a change pendant le controle.'
    }
    $remote = Invoke-ConsoleGet $url 'remote' 3
    $backup = Invoke-ConsoleGet $url 'backups' 3
    if ($PublicationEnCours -and !$remote.publication.pending) { throw 'Mise en attente des demandes non confirmée.' }
    if ($remote.active -ne 0 -or $remote.agent_active -gt 0 -or $remote.publication.active -gt 0 -or
            $remote.maintenance -or $backup.busy -or $backup.job.state -eq 'running') {
        throw 'Une nouvelle requete ou maintenance a demarre.'
    }
    try { Stop-Process -Id $running.Id -ErrorAction Stop }
    catch [System.ComponentModel.Win32Exception] {
        if ($_.Exception.NativeErrorCode -ne 5) { throw }
        throw "Ouvrez PowerShell en tant qu'administrateur pour redemarrer ce lanceur."
    }
    if (!$running.WaitForExit(5000)) { throw 'Le lanceur est toujours actif.' }
    $existing = $null
    $PreserverEtatModele = $true
}
if ($existing.service -ne 'qwen-launcher') {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        throw "Le port $port est occupé par une autre application."
    }
    if ($wireGuardCutover) {
        Invoke-WireGuardBridgeCutover $root $pendingBridge $activeBridge
    }
    # Win32_Process.Create ne transmet pas les variables définies par ce script.
    $directoryArgument = $dataDirectory -replace '(\\+)$', '$1$1'
    $command = '"' + $python + '" "' + $app + '" --port ' + $port + ' --use-current-python --data-dir "' + $directoryArgument + '"'
    if ($PreserverEtatModele) { $command += ' --preserve-model-state' }
    $startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow=[uint16]0}
    $result = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=$command;CurrentDirectory=$root;ProcessStartupInformation=$startup}
    if ($result.ReturnValue -ne 0) { throw "Windows ne lance pas l'interface (code $($result.ReturnValue))." }
    $ready = $false
    $startupDeadline = (Get-Date).AddSeconds(75)
    while ((Get-Date) -lt $startupDeadline) {
        try {
            $response = Invoke-RestMethod ($url + '/health') -TimeoutSec 1
            if ($response.service -eq 'qwen-launcher') { $ready = $true; break }
        } catch {}
        Start-Sleep -Milliseconds 500
    }
    if (!$ready) { throw "L'interface ne répond pas sur le port $port." }
}
if ($Redemarrer) {
    if (Test-Path -LiteralPath $agentConfig -PathType Leaf) {
        $page = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 3
        $session = [regex]::Match($page.Content, '<meta name="launcher-token" content="([^"]+)">')
        if (!$session.Success) { throw 'Jeton de la console locale absent.' }
        $headers = @{ 'X-Launcher-Token' = $session.Groups[1].Value }
        $deadline = (Get-Date).AddSeconds(75)
        do {
            try {
                $agent = Invoke-ProjectService $url $headers 3
            } catch {
                if ($_.Exception.Response) { throw }
                $agent = $null
                Start-Sleep -Milliseconds 500
                continue
            }
            if ($agent.configuration_error) { throw $agent.configuration_error }
            if ($agent.startup_error) { throw $agent.startup_error }
            if (!$agent.configured) { throw "Le lanceur n'a pas charge la configuration du service Projets." }
            if (!$agent.running) { Start-Sleep -Milliseconds 500 }
        } while (!$agent.running -and (Get-Date) -lt $deadline)
        if (!$agent.running) { throw 'Le service Projets ne repond pas apres le redemarrage du lanceur.' }
        if ($null -ne $expectedAgentRuntime) {
            if ($agent.document_project_root -cne $expectedAgentRuntime.document_project_root -or
                (($null -eq $agent.worker_groups) -ne ($null -eq $expectedAgentRuntime.worker_groups)) -or
                (($agent.worker_groups -join ',') -cne ($expectedAgentRuntime.worker_groups -join ','))) {
                throw 'Les groupes de traitements ou le dossier client charges par le service Projets different de la configuration.'
            }
            if ($null -ne $expectedAgentRuntime.web) {
                $sharedAgentWeb = $expectedAgentRuntime.web[1] -eq 0
                $expectedWebPort = if (!$sharedAgentWeb) { $expectedAgentRuntime.web[1] } elseif ($isDevelopment) { 18766 } else { 8766 }
                if ($agent.web_error -or $agent.web_origin -cne $expectedAgentRuntime.web[0] -or
                    $agent.web_port -ne $expectedWebPort) {
                    throw 'Le portail prive Kiara ne correspond pas a la configuration.'
                }
                $webPath = if ($sharedAgentWeb) { '/kiara/' } else { '/' }
                $listener = 'http://127.0.0.1:' + $agent.web_port + $webPath
                $webHost = $agent.web_origin.Substring('https://'.Length)
                try {
                    $probe = Invoke-WebRequest -UseBasicParsing -Uri $listener -Method Head -Headers @{Host=$webHost} -TimeoutSec 5
                    if ($probe.StatusCode -ne 200 -or $probe.Headers['Cache-Control'] -notcontains 'no-store') {
                        throw 'Le listener local du portail prive Kiara ne repond pas comme attendu.'
                    }
                } catch {
                    $response = $_.Exception.Response
                    if (!$PublicationEnCours -or !$response -or ([int]$response.StatusCode -ne 503) -or
                        (@($response.Headers.GetValues('X-Kiara-Publication')) -cnotcontains 'waiting')) {
                        throw
                    }
                    Write-Output 'Passerelle du portail active et demandes en attente.'
                }
            }
        }
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            try {
                $catalogue = Invoke-ProjectService $url $headers 25 -Catalogue
                break
            } catch {
                $status = [int]$_.Exception.Response.StatusCode
                if ($attempt -eq 3 -or $status -notin @(0, 503)) { throw }
                Write-Output "Catalogue des projets indisponible au redemarrage (essai $attempt/3). Nouvelle tentative."
                Start-Sleep -Seconds 2
            }
        }
        if ($null -ne $expectedAgentProjects) {
            $expected = [System.Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
            foreach ($project in $expectedAgentProjects) { $expected.Add([string]$project.id, $project) }
            foreach ($project in $catalogue.projects) {
                $identity = [string]$project.id
                $saved = $null
                if (!$expected.TryGetValue($identity, [ref]$saved) -or
                    $saved.code -cne $project.code -or $saved.title -cne $project.title -or
                    $saved.status -cne $project.status) {
                    throw 'Le catalogue des projets ne correspond pas aux projets ERP releves avant la bascule.'
                }
                [void]$expected.Remove($identity)
            }
            if ($expected.Count) { throw 'Certains projets ERP manquent dans le catalogue des projets.' }
        }
        Write-Output "Service Projets actif. Projets dans le catalogue : $(@($catalogue.projects).Count)."
    }
    $remote = Invoke-ConsoleGet $url 'remote' 5
    if (!$remote.gateway_available -or ($remote.enabled -and !$remote.connection.running)) {
        throw 'La passerelle Kiara ou son tunnel WireGuard doit etre verifie apres le redemarrage.'
    }
    if (!$SansActiverLivraisons -and (Test-Path -LiteralPath $pendingRelease -PathType Leaf)) {
        $releaseStatus = Invoke-ConsoleGet $url 'releases' 10
        $publishRelease = @'
import sys
from pathlib import Path

root, data = map(Path, sys.argv[1:3])
sys.path.insert(0, str(root / 'lanceur'))
if not (root / 'dependances/kiara-shared/kiara-shared.build-manifest.json').is_file():
    sys.path.insert(1, str(root / 'shared'))
from releases import VERSION, publish_pending
if VERSION != sys.argv[3]:
    raise SystemExit('Le lanceur actif ne correspond pas a la mise a jour en attente.')
number = publish_pending(data)
if number:
    print(f'Mise a jour Kiara classique {number} publiee.')
'@
        $publishRelease | & $python - $root $dataDirectory $releaseStatus.server_version
        if ($LASTEXITCODE -ne 0) { throw 'Publication de la mise a jour Kiara en attente.' }
    }
}
if (!$SansNavigateur) { Start-Process $url }
Write-Output "Interface disponible : $url. Le serveur LLM conserve son etat."
