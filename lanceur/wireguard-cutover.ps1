function Read-VerifiedWireGuardManifest([IO.FileInfo]$Binary) {
    $manifestPath = "$($Binary.FullName).build-manifest.json"
    if (!(Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        throw "Manifeste WireGuard absent pour $($Binary.Name). Utiliser Build-WireGuard.ps1."
    }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if (($manifest.format -isnot [int] -and $manifest.format -isnot [long]) -or
        ($manifest.bytes -isnot [int] -and $manifest.bytes -isnot [long]) -or
        $manifest.artifact -isnot [string] -or $manifest.sha256 -isnot [string] -or
        $manifest.go -isnot [string] -or $manifest.module_sum_sha256 -isnot [string] -or
        $manifest.format -ne 1 -or $manifest.artifact -cne $Binary.Name -or
        $manifest.bytes -ne $Binary.Length -or $manifest.sha256 -notmatch '^[a-f0-9]{64}$' -or
        $manifest.go -cnotmatch '^go1\.\d+\.\d+$' -or $manifest.module_sum_sha256 -notmatch '^[a-f0-9]{64}$' -or
        $manifest.sha256 -ine (Get-FileHash -LiteralPath $Binary.FullName -Algorithm SHA256).Hash) {
        throw "Manifeste ou empreinte WireGuard invalide pour $($Binary.Name)."
    }
    return $manifest
}

function Get-WireGuardCutoverInputs([string]$ProjectRoot, [string]$PendingBinary, [string]$ActiveBinary) {
    $pending = Get-Item -LiteralPath $PendingBinary
    $active = Get-Item -LiteralPath $ActiveBinary
    if ($pending.PSIsContainer -or $active.PSIsContainer -or
        $pending.Name -cne 'wireguard-bridge-pending.exe' -or $active.Name -cne 'wireguard-bridge.exe') {
        throw 'Noms des binaires de bascule WireGuard invalides.'
    }
    $manifest = Read-VerifiedWireGuardManifest $pending
    $client = Join-Path $ProjectRoot 'client-qwen'
    $toolchain = Get-Content -LiteralPath (Join-Path $client 'wireguard-toolchain.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $moduleSum = (Get-FileHash -LiteralPath (Join-Path $client 'wireguard-bridge/go.sum') -Algorithm SHA256).Hash
    if ($toolchain.version -isnot [string] -or $toolchain.version -cnotmatch '^go1\.\d+\.\d+$' -or
        $manifest.go -cne $toolchain.version -or $manifest.module_sum_sha256 -ine $moduleSum) {
        throw 'Version Go ou verrou go.sum WireGuard incompatible avec le binaire en attente.'
    }
    $previous = $null
    if (Test-Path -LiteralPath "$($active.FullName).build-manifest.json") {
        $previous = Read-VerifiedWireGuardManifest $active
    }
    return @{ Pending = $pending; Active = $active; Manifest = $manifest; PreviousManifest = $previous }
}

function Set-WireGuardSidecarBytes([string]$Path, [byte[]]$Bytes) {
    if ($null -eq $Bytes) {
        [IO.File]::Delete($Path)
        return
    }
    $temporary = $Path + '.tmp-' + [Guid]::NewGuid().ToString('N')
    try {
        [IO.File]::WriteAllBytes($temporary, $Bytes)
        if ([IO.File]::Exists($Path)) {
            [IO.File]::Replace($temporary, $Path, [NullString]::Value)
        } else {
            [IO.File]::Move($temporary, $Path)
        }
    } finally {
        [IO.File]::Delete($temporary)
    }
}

function Invoke-WireGuardBridgeCutover([string]$ProjectRoot, [string]$PendingBinary, [string]$ActiveBinary) {
    $lock = [IO.FileStream]::new("$PendingBinary.cutover.lock", [IO.FileMode]::OpenOrCreate,
        [IO.FileAccess]::Write, [IO.FileShare]::None, 4096, [IO.FileOptions]::DeleteOnClose)
    try {
        $inputs = Get-WireGuardCutoverInputs $ProjectRoot $PendingBinary $ActiveBinary
        $backupBinary = "$($inputs.Pending.FullName).previous"
        $activeSidecar = "$($inputs.Active.FullName).build-manifest.json"
        $backupSidecar = "$backupBinary.build-manifest.json"
        $updates = [ordered]@{}
        $utf8 = [Text.UTF8Encoding]::new($false)
        $inputs.Manifest.artifact = $inputs.Active.Name
        $updates[$activeSidecar] = $utf8.GetBytes(($inputs.Manifest | ConvertTo-Json))
        $updates[$backupSidecar] = $null
        if ($null -ne $inputs.PreviousManifest) {
            $inputs.PreviousManifest.artifact = [IO.Path]::GetFileName($backupBinary)
            $updates[$backupSidecar] = $utf8.GetBytes(($inputs.PreviousManifest | ConvertTo-Json))
        }

        $original = @{}
        foreach ($path in $updates.Keys) {
            $original[$path] = if ([IO.File]::Exists($path)) { ,([IO.File]::ReadAllBytes($path)) }
        }
        $written = [Collections.Generic.List[string]]::new()
        try {
            # Keep the executable replacement as the last required write.
            # Restore the sidecars if the swap fails.
            foreach ($path in $updates.Keys) {
                Set-WireGuardSidecarBytes $path $updates[$path]
                $written.Add($path)
            }
            $deadline = (Get-Date).AddSeconds(10)
            while ($true) {
                try {
                    [IO.File]::Replace($inputs.Pending.FullName, $inputs.Active.FullName, $backupBinary)
                    break
                } catch [IO.IOException] {
                    if ((Get-Date) -ge $deadline) { throw }
                    Start-Sleep -Milliseconds 250
                }
            }
        } catch {
            $switchFailure = $_
            $restoreFailures = [Collections.Generic.List[string]]::new()
            for ($index = $written.Count - 1; $index -ge 0; $index--) {
                $path = $written[$index]
                try { Set-WireGuardSidecarBytes $path $original[$path] }
                catch { $restoreFailures.Add("$path - $($_.Exception.Message)") }
            }
            if ($restoreFailures.Count) {
                throw "Bascule WireGuard interrompue. $($switchFailure.Exception.Message) Restauration des manifestes impossible. $($restoreFailures -join ' | ')"
            }
            throw $switchFailure
        }
        Remove-Item -LiteralPath "$($inputs.Pending.FullName).build-manifest.json" -ErrorAction SilentlyContinue
    } finally {
        $lock.Dispose()
    }
}
