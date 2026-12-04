. (Join-Path $PSScriptRoot 'Verify-BuildTools.ps1')

function Confirm-FredAndroidNativeTools {
    param(
        [Parameter(Mandatory = $true)][string]$ProjectRoot,
        [Parameter(Mandatory = $true)][string]$AndroidHome,
        [switch]$Voice
    )

    $ErrorActionPreference = 'Stop'
    $lock = Join-Path $PSScriptRoot 'native-toolchain-windows.json'
    $manifest = Get-Content -LiteralPath $lock -Raw | ConvertFrom-Json
    $ndk = Get-Item -LiteralPath (Join-Path $AndroidHome ('ndk\' + $manifest.ndk.version)) -Force
    Assert-FredAndroidToolTree -Root $ndk -Files $manifest.ndk.files -Label 'le NDK Android' -LocalFiles 'package.xml'
    $result = @{
        Ndk = $ndk.FullName
        NdkArchiveSha256 = $manifest.ndk.sha256
    }

    if ($Voice) {
        $cmake = Get-Item -LiteralPath (Join-Path $ProjectRoot ('toolchain\cmake-' + $manifest.cmake.version + '-windows-x86_64')) -Force
        $ninja = Get-Item -LiteralPath (Join-Path $ProjectRoot ('toolchain\ninja-' + $manifest.ninja.version)) -Force
        Assert-FredAndroidToolTree -Root $cmake -Files $manifest.cmake.files -Label 'la distribution CMake'
        Assert-FredAndroidToolTree -Root $ninja -Files $manifest.ninja.files -Label 'la distribution Ninja'
        $result.Cmake = Join-Path $cmake.FullName 'bin\cmake.exe'
        $result.Ninja = Join-Path $ninja.FullName 'ninja.exe'
        $result.LockSha256 = (Get-FileHash -LiteralPath $lock).Hash.ToLowerInvariant()
    }
    return $result
}
