# Point d'entree durable du Bureau Pilote sous Windows PowerShell 5.1.
# Demarre le serveur de developpement isole du projet puis, sauf -ServeurSeul,
# le programme interactif du Bureau Pilote. Ne touche a aucun autre service,
# ne change aucune variable permanente et ne demande pas d'elevation.
param([switch]$ServeurSeul)

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if (!(Test-Path -LiteralPath (Join-Path $root 'lanceur\app.py') -PathType Leaf)) {
    throw "Racine du projet introuvable depuis $PSScriptRoot."
}

$port = 18764
$gatewayPort = 18766
$url = "http://127.0.0.1:$port"
$devRoot = Join-Path $root '.kiara-dev'
$dataDirectory = Join-Path $devRoot 'lanceur'
$bureauRoot = Join-Path $devRoot 'bureau'
$bureauExe = 'C:\temp\Kiara Bureau Pilote\KiaraBureauPilote.exe'
$python = Join-Path $root 'Strata-src\.venv\Scripts\python.exe'
$app = Join-Path $root 'lanceur\app.py'
$shared = Join-Path $root 'shared'
$tempRoot = 'D:\temp'
$serverLog = Join-Path $tempRoot 'kiara-pilote-serveur.log'

foreach ($required in @($python, $app)) {
    if (!(Test-Path -LiteralPath $required -PathType Leaf)) {
        throw "Element du serveur de developpement introuvable : $required"
    }
}
if (!(Test-Path -LiteralPath $shared -PathType Container)) {
    throw "Dossier partage introuvable : $shared"
}
foreach ($directory in @($tempRoot, $dataDirectory, $bureauRoot)) {
    if (!(Test-Path -LiteralPath $directory -PathType Container)) {
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
    }
}

# Environnement de developpement : temporaires dans D:\temp, aucune donnee de
# production, aucun projet ni agent herite du poste. Portee au processus courant
# et a ses enfants uniquement : rien n'est ecrit en variable permanente.
$env:TEMP = $tempRoot
$env:TMP = $tempRoot
$env:KIARA_CONSOLE_PORT = "$port"
$env:PYTHONPATH = $shared
foreach ($key in 'KIARA_DATA_DIR', 'KIARA_CONSOLE_WEB_DIR', 'KIARA_RUNTIME_PYTHON') {
    Remove-Item -Path "Env:$key" -ErrorAction SilentlyContinue
}
foreach ($entry in @(Get-ChildItem Env:)) {
    if ($entry.Name -like 'KIARA_PROJECT_*' -or $entry.Name -like 'KIARA_AGENT_*') {
        Remove-Item -Path "Env:$($entry.Name)" -ErrorAction SilentlyContinue
    }
}

function Get-DevServerProcess {
    $identityPath = Join-Path $dataDirectory 'interface.pid.json'
    if (!(Test-Path -LiteralPath $identityPath -PathType Leaf)) { return $null }
    try { $identity = Get-Content -LiteralPath $identityPath -Raw | ConvertFrom-Json }
    catch { return $null }
    if (!$identity -or $null -eq $identity.pid -or $null -eq $identity.created) { return $null }
    $process = Get-Process -Id ([int]$identity.pid) -ErrorAction SilentlyContinue
    if (!$process) { return $null }
    try {
        $created = ([DateTimeOffset]$process.StartTime).ToUnixTimeMilliseconds() / 1000
    } catch { return $null }
    if ([math]::Abs($created - [double]$identity.created) -gt 0.05) { return $null }
    $command = (Get-CimInstance Win32_Process -Filter "ProcessId=$($process.Id)" -ErrorAction SilentlyContinue).CommandLine
    if (!$command -or $command -notmatch '[\\/]lanceur[\\/]app\.py' -or $command -notmatch '--port\s+18764(\s|$)') { return $null }
    return $process
}

function Test-PortListening([int]$Port) {
    return (@(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue).Count -gt 0)
}

function Test-ConsoleHealth([int]$TimeoutSec) {
    try {
        $health = Invoke-RestMethod "$url/health" -TimeoutSec $TimeoutSec
        return ($health.service -eq 'qwen-launcher')
    } catch { return $false }
}

function Wait-DevServerReady([int]$TimeoutSec) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        if ((Test-ConsoleHealth 1) -and (Test-PortListening $gatewayPort)) { return $true }
        Start-Sleep -Milliseconds 500
    }
    return ((Test-ConsoleHealth 1) -and (Test-PortListening $gatewayPort))
}

function Get-ServerLogTail([int]$Lines) {
    if (!(Test-Path -LiteralPath $serverLog -PathType Leaf)) { return '' }
    return ((Get-Content -LiteralPath $serverLog -Tail $Lines -ErrorAction SilentlyContinue) -join [Environment]::NewLine)
}

$process = Get-DevServerProcess
if ($process) {
    if (!(Wait-DevServerReady 120)) {
        $tail = Get-ServerLogTail 12
        if ($tail) { throw "Le serveur de developpement (PID $($process.Id)) ne repond pas sur $url.`n$tail" }
        throw "Le serveur de developpement (PID $($process.Id)) ne repond pas sur $url."
    }
    $listeners = @(Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
    if ($listeners.Count -ne 1 -or $listeners[0].OwningProcess -ne $process.Id) {
        throw "Le port $port est utilise par un programme autre que le serveur de developpement identifie. Aucun demarrage n'a ete fait."
    }
    Write-Output "Serveur de developpement deja actif (PID $($process.Id)) : $url."
} else {
    if (Test-PortListening $port) {
        throw "Le port $port est deja utilise par un autre programme. Fermez-le avant d'ouvrir le Bureau Pilote."
    }
    if (Test-PortListening $gatewayPort) {
        throw "Le port $gatewayPort est deja utilise par un autre programme. Fermez-le avant d'ouvrir le Bureau Pilote."
    }
    # cmd /d /s /c ne sert qu'a rediriger la sortie vers le journal : la fenetre
    # reste masquee, le processus n'est pas eleve et l'environnement ci-dessus est transmis.
    $shell = if ($env:ComSpec) { $env:ComSpec } else { Join-Path $env:SystemRoot 'System32\cmd.exe' }
    $commandLine = '/d /s /c ""' + $python + '" -B "' + $app + '" --port ' + $port +
        ' --use-current-python --preserve-model-state > "' + $serverLog + '" 2>&1"'
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $shell
    $start.Arguments = $commandLine
    $start.WorkingDirectory = $root
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.WindowStyle = 'Hidden'
    [void][System.Diagnostics.Process]::Start($start)

    $deadline = (Get-Date).AddSeconds(150)
    $process = $null
    while ((Get-Date) -lt $deadline) {
        $process = Get-DevServerProcess
        if ($process -and (Test-ConsoleHealth 1) -and (Test-PortListening $gatewayPort)) { break }
        Start-Sleep -Milliseconds 500
    }
    if (!$process) {
        $tail = Get-ServerLogTail 12
        if ($tail) { throw "Le serveur de developpement ne demarre pas sur $url.`n$tail" }
        throw "Le serveur de developpement ne demarre pas sur $url."
    }
    $listeners = @(Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
    if ($listeners.Count -ne 1 -or $listeners[0].OwningProcess -ne $process.Id) {
        throw "L'identite du serveur de developpement n'est pas confirmee sur le port $port."
    }
    if (!(Wait-DevServerReady 30)) {
        $tail = Get-ServerLogTail 12
        if ($tail) { throw "Le serveur de developpement repond sans sa passerelle $gatewayPort.`n$tail" }
        throw "Le serveur de developpement repond sans sa passerelle $gatewayPort."
    }
    Write-Output "Serveur de developpement demarre (PID $($process.Id)) : $url, passerelle $gatewayPort."
}

if ($ServeurSeul) { return }

if (!(Test-Path -LiteralPath $bureauExe -PathType Leaf)) {
    throw "Le programme du Bureau Pilote est introuvable : $bureauExe"
}
$localProfile = Join-Path $bureauRoot 'Local'
$roamingProfile = Join-Path $bureauRoot 'Roaming'
$opencodeProfile = Join-Path $bureauRoot 'OpenCode'
foreach ($directory in @($localProfile, $roamingProfile, $opencodeProfile)) {
    if (!(Test-Path -LiteralPath $directory -PathType Container)) {
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
    }
}
$windowsProfile = Join-Path $localProfile 'QwenClient\tauri-profile.dpapi'
if (!(Test-Path -LiteralPath $windowsProfile -PathType Leaf)) {
    throw "Le profil Windows du Bureau Pilote est absent : $windowsProfile. Preparez-le avant l'ouverture ; le profil standard ne doit pas etre utilise."
}

$opened = @(Get-CimInstance Win32_Process -Filter "Name='KiaraBureauPilote.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.ExecutablePath -and $_.ExecutablePath -ieq $bureauExe })
if ($opened.Count) {
    Write-Output "Bureau Pilote deja ouvert (PID $($opened[0].ProcessId))."
    return
}

$start = New-Object System.Diagnostics.ProcessStartInfo
$start.FileName = $bureauExe
$start.WorkingDirectory = Split-Path -Parent $bureauExe
$start.UseShellExecute = $false
foreach ($key in @($start.EnvironmentVariables.Keys)) {
    if ($key -eq 'KIARA_DATA_DIR' -or $key -eq 'KIARA_CONSOLE_WEB_DIR' -or
        $key -like 'KIARA_PROJECT_*' -or $key -like 'KIARA_AGENT_*') {
        [void]$start.EnvironmentVariables.Remove($key)
    }
}
$start.EnvironmentVariables['LOCALAPPDATA'] = $localProfile
$start.EnvironmentVariables['APPDATA'] = $roamingProfile
$start.EnvironmentVariables['KIARA_OPENCODE_PROFILE'] = $opencodeProfile
$bureau = [System.Diagnostics.Process]::Start($start)
if (!$bureau) { throw "Windows n'ouvre pas le Bureau Pilote." }
Write-Output "Bureau Pilote ouvert (PID $($bureau.Id)) avec son profil de developpement."
