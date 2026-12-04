function Initialize-KiaraNsisTools {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string]$ToolsRoot,
        [Parameter(Mandatory)][string]$TargetRoot,
        [Parameter(Mandatory)][string]$TauriCliVersion
    )

    $ErrorActionPreference = 'Stop'

    function Get-NsisPathItem([string]$Path) {
        try {
            $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
        } catch [System.Management.Automation.ItemNotFoundException] {
            return $null
        }
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Point de réanalyse interdit dans les outils NSIS ($Path)."
        }
        return $item
    }

    function Get-NsisDirectory([string]$Path, [switch]$Create) {
        $item = Get-NsisPathItem $Path
        if (!$item -and $Create) {
            $null = Get-NsisDirectory (Split-Path -Parent $Path)
            $item = [IO.Directory]::CreateDirectory($Path)
        }
        if ($item -isnot [IO.DirectoryInfo]) {
            throw "Répertoire NSIS attendu ($Path)."
        }
        for ($directory = $item; $directory; $directory = $directory.Parent) {
            if ($directory.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw "Point de réanalyse interdit dans les outils NSIS ($($directory.FullName))."
            }
        }
        return $item
    }

    function Get-NsisTree([IO.DirectoryInfo]$Root) {
        $entries = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::OrdinalIgnoreCase)
        $directories = [Collections.Generic.Stack[IO.DirectoryInfo]]::new()
        $directories.Push($Root)
        while ($directories.Count) {
            foreach ($item in $directories.Pop().EnumerateFileSystemInfos()) {
                if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                    throw "Point de réanalyse interdit dans les outils NSIS ($($item.FullName))."
                }
                $relative = $item.FullName.Substring($Root.FullName.Length + 1)
                if ($item -is [IO.DirectoryInfo]) {
                    $entries.Add($relative, 'directory')
                    $directories.Push($item)
                } else {
                    $entries.Add($relative, (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash)
                }
            }
        }
        return ,$entries
    }

    function Expand-VerifiedNsisArchive([string]$Archive, $Pin, [string]$Destination, [string]$ArchiveRoot) {
        $item = Get-NsisPathItem $Archive
        if ($item -isnot [IO.FileInfo]) {
            throw "Archive NSIS attendue ($Archive)."
        }
        $inputStream = [IO.File]::Open($item.FullName, 'Open', 'Read', 'Read')
        try {
            $crypto = [Security.Cryptography.SHA256]::Create()
            try {
                $digest = [BitConverter]::ToString($crypto.ComputeHash($inputStream)).Replace('-', '')
            } finally {
                $crypto.Dispose()
            }
            if ($digest -ine $Pin.sha256) {
                throw "Empreinte SHA-256 invalide pour $($Pin.archive) ($Archive)."
            }
            $inputStream.Position = 0
            $zip = [IO.Compression.ZipArchive]::new($inputStream, [IO.Compression.ZipArchiveMode]::Read, $true)
            try {
                $entries = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
                $prefix = $Destination + [IO.Path]::DirectorySeparatorChar
                $null = [IO.Directory]::CreateDirectory($Destination)
                foreach ($entry in $zip.Entries) {
                    $name = $entry.FullName
                    $isDirectory = $name.EndsWith('/')
                    $parts = $name.TrimEnd('/').Split('/')
                    foreach ($part in $parts) {
                        if (!$part -or $part -match '[\x00-\x1f<>:"\\|?*]|[. ]$|^\s|^(CON(IN\$|OUT\$)?|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)') {
                            throw "Chemin inattendu dans $($Pin.archive) ($name)."
                        }
                    }
                    $fileType = ($entry.ExternalAttributes -shr 16) -band 0xf000
                    if (($entry.ExternalAttributes -band 0x400) -or $fileType -notin @(0, 0x4000, 0x8000)) {
                        throw "Membre indirect ou spécial dans $($Pin.archive) ($name)."
                    }
                    if ($ArchiveRoot) {
                        if ($parts[0] -cne $ArchiveRoot) {
                            throw "Racine inattendue dans $($Pin.archive) ($name)."
                        }
                        if ($parts.Length -eq 1 -and $isDirectory) { continue }
                        $parts = @($parts | Select-Object -Skip 1)
                    }
                    if (!$parts.Count -or !$entries.Add(($parts -join '/'))) {
                        throw "Membre vide ou dupliqué dans $($Pin.archive) ($name)."
                    }
                    $output = [IO.Path]::GetFullPath([IO.Path]::Combine($Destination, ($parts -join [IO.Path]::DirectorySeparatorChar)))
                    if (!$output.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
                        throw "Membre hors répertoire dans $($Pin.archive) ($name)."
                    }
                    if ($isDirectory) {
                        $null = [IO.Directory]::CreateDirectory($output)
                        continue
                    }
                    $null = [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($output))
                    $entryStream = $entry.Open()
                    try {
                        $outputStream = [IO.File]::Open($output, 'CreateNew', 'Write', 'None')
                        try { $entryStream.CopyTo($outputStream) } finally { $outputStream.Dispose() }
                    } finally {
                        $entryStream.Dispose()
                    }
                }
            } finally {
                $zip.Dispose()
            }
        } finally {
            $inputStream.Dispose()
        }
    }

    $policy = Get-Content -LiteralPath (Join-Path $PSScriptRoot '..\dependances\nsis-windows.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($policy.format -ne 1 -or $policy.tauri_cli_version -cne $TauriCliVersion) {
        throw "Outils NSIS sans verrou pour Tauri CLI $TauriCliVersion."
    }
    foreach ($pin in $policy.nsis, $policy.plugin) {
        if ($pin.archive -cnotmatch '^[a-z0-9][a-z0-9.-]+\.zip$' -or
            $pin.version -cnotmatch '^[0-9]+(\.[0-9]+)+$' -or
            $pin.sha256 -cnotmatch '^[a-f0-9]{64}$' -or
            $pin.url -cnotmatch '^https://github\.com/tauri-apps/(binary-releases|nsis-tauri-utils)/releases/download/[a-zA-Z0-9._/-]+\.zip$') {
            throw 'Verrou des archives NSIS invalide.'
        }
    }
    Add-Type -AssemblyName System.IO.Compression
    $tools = Get-NsisDirectory $ToolsRoot
    $target = Get-NsisDirectory $TargetRoot
    $localArchives = Join-Path $tools.FullName 'nsis-archives'
    if (Get-NsisPathItem $localArchives) { $null = Get-NsisDirectory $localArchives }
    $tauri = Get-NsisDirectory (Join-Path $target.FullName '.tauri') -Create
    $pluginParent = Get-NsisDirectory (Join-Path $tauri.FullName 'NSIS-plugins') -Create
    $archiveCache = Join-Path $tauri.FullName 'kiara-nsis-archives'
    if (Get-NsisPathItem $archiveCache) { $null = Get-NsisDirectory $archiveCache }
    $compiler = Join-Path $tauri.FullName "NSIS-$($policy.nsis.version)"
    $plugin = Join-Path $pluginParent.FullName "nsis_tauri_utils-$($policy.plugin.version)"
    $scratchPath = Join-Path $target.FullName ('.kiara-nsis-' + [Guid]::NewGuid().ToString('N'))
    $scratch = Get-NsisDirectory $scratchPath -Create
    try {
        $pending = @(
            @{pin=$policy.nsis; root="nsis-$($policy.nsis.version)"; staged=(Join-Path $scratch.FullName 'compiler'); destination=$compiler},
            @{pin=$policy.plugin; root=''; staged=(Join-Path $scratch.FullName 'plugin'); destination=$plugin}
        )
        foreach ($tool in $pending) {
            $pin = $tool.pin
            $localArchive = Join-Path $localArchives $pin.archive
            $cachedArchive = Join-Path $archiveCache $pin.archive
            $archive = if (Get-NsisPathItem $localArchive) {
                $localArchive
            } elseif (Get-NsisPathItem $cachedArchive) {
                $cachedArchive
            } else {
                if ($env:CARGO_NET_OFFLINE -eq 'true') {
                    throw "Archive $($pin.archive) absente en mode hors ligne. Déposer le ZIP vérifié sous $localArchives."
                }
                $tool.download = Join-Path $scratch.FullName $pin.archive
                $tool.cache = $cachedArchive
                Invoke-WebRequest -UseBasicParsing -Uri $pin.url -OutFile $tool.download -TimeoutSec 60
                $tool.download
            }
            Expand-VerifiedNsisArchive $archive $pin $tool.staged $tool.root
            if (Get-NsisPathItem $tool.destination) {
                $expected = Get-NsisTree (Get-NsisDirectory $tool.staged)
                $found = Get-NsisTree (Get-NsisDirectory $tool.destination)
                if ($found.Count -ne $expected.Count -or @($expected.Keys | Where-Object {
                    !$found.ContainsKey($_) -or $found[$_] -cne $expected[$_]
                }).Count) {
                    throw "Cache NSIS différent de $($pin.archive). Répertoire laissé en place ($($tool.destination))."
                }
            } else {
                $tool.publish = $true
            }
        }
        foreach ($tool in $pending) {
            if ($tool.download) {
                $null = Get-NsisDirectory $archiveCache -Create
                [IO.File]::Move($tool.download, $tool.cache)
            }
            if ($tool.publish) {
                [IO.Directory]::Move($tool.staged, $tool.destination)
            }
        }
        return [pscustomobject]@{
            CompilerPath = (Get-NsisDirectory $compiler).FullName
            Evidence = $policy
        }
    } finally {
        $owned = Get-NsisDirectory $scratchPath
        if ($owned.Parent.FullName -cne $target.FullName -or $owned.Name -cnotmatch '^\.kiara-nsis-[a-f0-9]{32}$') {
            throw 'Répertoire temporaire NSIS inattendu.'
        }
        $null = Get-NsisTree $owned
        [IO.Directory]::Delete($owned.FullName, $true)
    }
}
