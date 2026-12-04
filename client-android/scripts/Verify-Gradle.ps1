. (Join-Path $PSScriptRoot 'Verify-BuildTools.ps1')

function Test-FredAndroidGradleDistribution {
    param(
        [Parameter(Mandatory = $true)][string]$AndroidProject,
        [Parameter(Mandatory = $true)][string]$GradleHome
    )

    $ErrorActionPreference = 'Stop'
    $manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'gradle-8.13-distribution.json') -Raw | ConvertFrom-Json
    foreach ($entry in $manifest.wrapper.PSObject.Properties) {
        $file = Get-Item -LiteralPath (Join-Path $AndroidProject $entry.Name) -Force
        if ($file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Fichier du wrapper Gradle absent ou redirige : $($entry.Name)"
        }
        if ($entry.Name.EndsWith('.jar')) {
            $digest = (Get-FileHash -LiteralPath $file.FullName).Hash
        } else {
            # Git can check out the wrapper text files with CRLF on Windows.
            $content = [IO.File]::ReadAllText($file.FullName).Replace("`r`n", "`n")
            $hasher = [Security.Cryptography.SHA256]::Create()
            try {
                $digest = [BitConverter]::ToString($hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($content))).Replace('-', '')
            } finally { $hasher.Dispose() }
        }
        if ($digest -ine $entry.Value) {
            throw "Empreinte invalide du wrapper Gradle : $($entry.Name)"
        }
    }

    $cache = [IO.Path]::GetFullPath($GradleHome)
    foreach ($part in @('wrapper', 'dists', $manifest.distribution, $manifest.cache_key)) {
        if (!(Test-Path -LiteralPath $cache)) { return $false }
        $item = Get-Item -LiteralPath $cache -Force
        if (!$item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Dossier du cache Gradle invalide : $cache"
        }
        $cache = Join-Path $cache $part
    }
    if (!(Test-Path -LiteralPath $cache)) { return $false }
    $directory = Get-Item -LiteralPath $cache -Force
    if (!$directory.PSIsContainer -or ($directory.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Dossier du cache Gradle invalide : $cache"
    }

    $zipName = $manifest.distribution + '.zip'
    foreach ($item in Get-ChildItem -LiteralPath $cache -Force) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Lien inattendu dans le cache Gradle : $($item.Name)"
        }
        if ($item.PSIsContainer -and $item.Name -cne $manifest.directory) {
            throw "Dossier inattendu dans le cache Gradle : $($item.Name)"
        }
        if (!$item.PSIsContainer -and $item.Name -ceq $zipName -and
            (Get-FileHash -LiteralPath $item.FullName).Hash -ine $manifest.archive_sha256) {
            throw 'Empreinte invalide de l archive Gradle en cache.'
        }
    }
    if (!(Test-Path -LiteralPath (Join-Path $cache ($zipName + '.ok')) -PathType Leaf)) { return $false }
    $distribution = Get-Item -LiteralPath (Join-Path $cache $manifest.directory) -Force
    Assert-FredAndroidToolTree -Root $distribution -Files $manifest.files -Label 'la distribution Gradle'
    return $true
}
