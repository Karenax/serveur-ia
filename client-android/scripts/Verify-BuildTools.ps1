function Assert-FredAndroidToolTree {
    param([IO.DirectoryInfo]$Root, $Files, [string]$Label, [string[]]$LocalFiles = @())

    $ErrorActionPreference = 'Stop'
    if (!$root.PSIsContainer -or ($root.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Dossier absent ou redirige pour $Label."
    }

    $remaining = [Collections.Generic.Dictionary[string, object]]::new([StringComparer]::Ordinal)
    foreach ($entry in $Files.PSObject.Properties) {
        $remaining.Add($entry.Name, $entry.Value)
    }
    $directories = [Collections.Generic.Stack[IO.DirectoryInfo]]::new()
    $directories.Push($root)
    $start = $root.FullName.Length + 1
    while ($directories.Count) {
        $directory = $directories.Pop()
        foreach ($item in Get-ChildItem -LiteralPath $directory.FullName -Force) {
            $relative = $item.FullName.Substring($start).Replace('\', '/')
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw "Lien inattendu dans $Label : $relative"
            }
            if ($item.PSIsContainer) {
                $directories.Push($item)
                continue
            }
            if ($LocalFiles -ccontains $relative) { continue }
            if (!$remaining.ContainsKey($relative)) {
                throw "Fichier inattendu dans $Label : $relative"
            }
            $expected = $remaining[$relative]
            if ($item.Length -ne $expected.bytes -or (Get-FileHash -LiteralPath $item.FullName).Hash -ine $expected.sha256) {
                throw "Empreinte invalide dans $Label : $relative"
            }
            [void]$remaining.Remove($relative)
        }
    }
    if ($remaining.Count) {
        if ($Label -ceq 'les Build Tools Android') {
            throw "Fichiers absents des Build Tools Android : $($remaining.Keys -join ', ')"
        }
        throw "Fichiers absents dans $Label : $($remaining.Keys -join ', ')"
    }
}

function Confirm-FredAndroidBuildTools {
    param([Parameter(Mandatory = $true)][string]$AndroidHome)

    $ErrorActionPreference = 'Stop'
    $manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'build-tools-36.0.0-windows.json') -Raw | ConvertFrom-Json
    $root = Get-Item -LiteralPath (Join-Path $AndroidHome (Join-Path 'build-tools' $manifest.version)) -Force
    # Android SDK Manager generates package.xml for the local installation.
    Assert-FredAndroidToolTree -Root $root -Files $manifest.files -Label 'les Build Tools Android' -LocalFiles 'package.xml'
    return $root.FullName
}
