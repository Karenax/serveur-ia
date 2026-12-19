[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Archive,
    [Parameter(Mandatory = $true)][string]$DossierRecette
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Invoke-StrataRecette {
    param([string]$Programme, [string]$Argument, [int]$Gpu = -1)

    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = Join-Path $moteur $Programme
    $start.Arguments = $Argument
    $start.WorkingDirectory = $moteur
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    foreach ($name in @($start.EnvironmentVariables.Keys)) {
        if ($name -match '^(HIP_VISIBLE_DEVICES|ROCR_VISIBLE_DEVICES|CUDA_VISIBLE_DEVICES|GPU_DEVICE_ORDINAL|HIP_PATH|ROCM_PATH|HSA_OVERRIDE_GFX_VERSION.*)$') {
            $start.EnvironmentVariables.Remove($name)
        }
    }
    $start.EnvironmentVariables['PATH'] = @($moteur, (Join-Path $moteur 'rocm\bin'), (Join-Path $env:SystemRoot 'System32'), $env:SystemRoot) -join ';'
    if ($Gpu -ge 0) {
        $start.EnvironmentVariables['HIP_VISIBLE_DEVICES'] = [string]$Gpu
    }

    $process = [System.Diagnostics.Process]::Start($start)
    try {
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit(60000)) {
            $process.Kill()
            $process.WaitForExit()
            throw "Délai dépassé pour $Programme $Argument."
        }
        [ordered]@{
            exe = $Programme
            argument = $Argument
            gpu = if ($Gpu -ge 0) { $Gpu } else { $null }
            code = $process.ExitCode
            stdout = $stdout.GetAwaiter().GetResult()
            stderr = $stderr.GetAwaiter().GetResult()
        }
    } finally {
        $process.Dispose()
    }
}

$attendu = '0186a994def6dcdbbadcacd2d2b914704d585d29d234fe472a1fda9a30366fe9'
$archivePath = (Resolve-Path -LiteralPath $Archive).ProviderPath
$destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($DossierRecette)
if (Test-Path -LiteralPath $destination) {
    throw "Choisir un nouveau dossier de recette. Le dossier existe déjà : $destination"
}
$moteur = Join-Path $destination 'moteur'
$rapport = [ordered]@{
    date_utc = [DateTimeOffset]::UtcNow.ToString('o')
    archive = $archivePath
    archive_sha256 = $null
    fichiers = $null
    copie_rocm_verifiee = $false
    windows = [Environment]::OSVersion.Version.ToString()
    carte_selectionnee = $null
    resultat = 'echec'
    erreur = $null
    commandes = [ordered]@{}
}
$code = 1
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$stream = [System.IO.File]::Open($archivePath, 'Open', 'Read', 'Read')
try {
    $rapport.archive_sha256 = (Get-FileHash -InputStream $stream).Hash.ToLowerInvariant()
    if ($rapport.archive_sha256 -cne $attendu) {
        throw "Empreinte du paquet HIP différente de la référence. SHA-256 obtenu : $($rapport.archive_sha256)"
    }
    $stream.Position = 0
    $zip = [System.IO.Compression.ZipArchive]::new($stream, 'Read', $true)
    try {
        if ($zip.Entries.Count -ne 428) {
            throw 'Nombre de fichiers du paquet HIP incorrect.'
        }
        [void][IO.Directory]::CreateDirectory($destination)
        [System.IO.Compression.ZipFileExtensions]::ExtractToDirectory($zip, $moteur)
        $rapport.fichiers = $zip.Entries.Count
    } finally {
        $zip.Dispose()
    }

    $manifest = Get-Content -LiteralPath (Join-Path $moteur 'BUILD.json') -Raw | ConvertFrom-Json
    $runtimePath = Join-Path $moteur 'amdhip64_7.dll'
    $runtimeCopy = Join-Path $moteur 'rocm\bin\amdhip64_7.dll'
    if ($manifest.backend -cne 'hip' -or ($manifest.archs -join ',') -cne 'gfx1201' -or
        (Get-FileHash -LiteralPath $runtimePath).Hash -cne (Get-FileHash -LiteralPath $runtimeCopy).Hash) {
        throw 'Architecture du paquet HIP ou copie adjacente du runtime incohérente.'
    }
    $rapport.copie_rocm_verifiee = $true

    $help = Invoke-StrataRecette 'strata.exe' '--help'
    $rapport.commandes['aide'] = $help
    if ($help.code -ne 0 -or ($help.stdout + $help.stderr) -notmatch 'strata generate') {
        throw 'Le moteur Strata ne démarre pas.'
    }
    $liste = Invoke-StrataRecette 'strata-device.exe' '--list-devices'
    $rapport.commandes['liste'] = $liste
    if ($liste.code -ne 0) {
        throw 'Le moteur HIP ne peut pas énumérer les cartes.'
    }
    $cartes = [regex]::Matches($liste.stdout, '(?m)^device (?<id>\d+): (?<nom>[^\r\n]+)\r?\n(?<details>(?:[ \t][^\r\n]*\r?\n?)*)')
    $cible = $cartes | Where-Object {
        $_.Groups['details'].Value -match '(?m)^[ \t]+arch gfx1201,' -and
        $_.Groups['details'].Value -notmatch '(?m)^[ \t]+cannot run:'
    } | Select-Object -First 1

    if ($null -eq $cible) {
        if ($cartes.Count -eq 0 -and $liste.stdout.Trim() -ne '(no GPU device)') {
            throw "Sortie inattendue de l'énumération HIP."
        }
        if ($cartes.Count -eq 0) {
            $sansCarte = Invoke-StrataRecette 'strata-device.exe' '--selftest'
            $rapport.commandes['autotest_sans_carte'] = $sansCarte
            if ($sansCarte.code -ne 1 -or $sansCarte.stderr -notmatch 'no ROCm-capable device|no HIP device') {
                throw 'Le contrôle sans GPU a renvoyé un résultat inattendu.'
            }
        }
        $rapport.resultat = 'gfx1201_indisponible'
        $code = 2
    } else {
        $gpu = [int]$cible.Groups['id'].Value
        $rapport.carte_selectionnee = [ordered]@{ index = $gpu; nom = $cible.Groups['nom'].Value; architecture = 'gfx1201' }
        $test = Invoke-StrataRecette 'strata-device.exe' '--selftest' -Gpu $gpu
        $rapport.commandes['autotest'] = $test
        $runtime = [regex]::Match($test.stdout, '(?m)^[ \t]+HIP runtime[ \t]+(?<chemin>[^\r\n]+)')
        if ($test.code -ne 0 -or $test.stdout -notmatch '(?m)^[ \t]+HIP arch[ \t]+gfx1201\b' -or
            $test.stdout -notmatch 'selftest: over-allocation refused as required' -or
            $test.stdout -notmatch 'strata-device selftest OK' -or
            $runtime.Groups['chemin'].Value.Trim() -ine $runtimePath) {
            throw "L'autotest gfx1201 ou le contrôle de la DLL chargée a échoué."
        }
        $rapport.resultat = 'autotest_gfx1201_valide'
        $code = 0
    }
} catch {
    $rapport.erreur = $_.Exception.Message
    [Console]::Error.WriteLine($rapport.erreur)
} finally {
    $stream.Dispose()
    if (Test-Path -LiteralPath $destination -PathType Container) {
        $rapportPath = Join-Path $destination 'resultat.json'
        $rapport | ConvertTo-Json -Depth 7 | Set-Content -LiteralPath $rapportPath -Encoding UTF8
        Write-Output $rapportPath
    }
}
exit $code
