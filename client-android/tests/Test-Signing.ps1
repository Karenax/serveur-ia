param([string]$Apk, [string]$Python)
$ErrorActionPreference = 'Stop'
$androidRoot = Split-Path $PSScriptRoot -Parent
$projectRoot = Split-Path $androidRoot -Parent
. (Join-Path $projectRoot 'client-qwen\android-outils\Environnement-Android.ps1')
. (Join-Path $androidRoot 'scripts\Resolve-Python.ps1')
. (Join-Path $androidRoot 'scripts\Sign-Android.ps1')
. (Join-Path $androidRoot 'scripts\Verify-BuildTools.ps1')
$buildTools = Confirm-FredAndroidBuildTools -AndroidHome $env:ANDROID_HOME
$pythonExecutable = Resolve-FredPython -Requested $Python -ProjectRoot $projectRoot
$temporaryRoot = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
$probeDirectory = Join-Path $temporaryRoot ('FredAndroidSigningTest-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $probeDirectory | Out-Null
try {
    if (!$Apk) {
        $aapt2 = Join-Path $buildTools 'aapt2.exe'
        $androidJar = Join-Path $env:ANDROID_HOME 'platforms\android-36\android.jar'
        foreach ($file in @($aapt2, $androidJar)) {
            if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Fichier du SDK Android absent : $file" }
        }
        $manifest = Join-Path $probeDirectory 'AndroidManifest.xml'
        $manifestContent = @"
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="fr.kiara.signing.fixture">
    <application android:hasCode="false"/>
</manifest>
"@
        [IO.File]::WriteAllText($manifest, $manifestContent, [Text.UTF8Encoding]::new($false))
        $Apk = Join-Path $probeDirectory 'fixture-unsigned.apk'
        & $aapt2 link -I $androidJar --manifest $manifest --min-sdk-version 26 --target-sdk-version 36 -o $Apk
        if ($LASTEXITCODE -ne 0) { throw 'Creation de l APK de recette impossible.' }
    }
    $signingDirectory = Join-Path $probeDirectory 'private-keys'
    $aligned = Join-Path $probeDirectory 'aligned.apk'
    $signed = Join-Path $probeDirectory 'signed.apk'
    $beforeEnvironment = [Environment]::GetEnvironmentVariable('FRED_ANDROID_SIGN_PASSWORD', 'Process')
    Invoke-FredAndroidSigning -ProjectRoot $projectRoot -PythonExecutable $pythonExecutable -UnsignedApk $Apk -AlignedApk $aligned -SignedApk $signed -SigningDirectory $signingDirectory
    $keyHash = (Get-FileHash -LiteralPath (Join-Path $signingDirectory 'fred-client.p12') -Algorithm SHA256).Hash
    $passwordHash = (Get-FileHash -LiteralPath (Join-Path $signingDirectory 'password.dpapi') -Algorithm SHA256).Hash
    $aclBefore = (Get-Acl -LiteralPath $signingDirectory).Sddl
    Invoke-FredAndroidSigning -ProjectRoot $projectRoot -PythonExecutable $pythonExecutable -UnsignedApk $Apk -AlignedApk $aligned -SignedApk $signed -SigningDirectory $signingDirectory -ReuseOnly
    if ((Get-Acl -LiteralPath $signingDirectory).Sddl -cne $aclBefore) { throw 'Les ACL de signature ont ete modifiees.' }
    $missingSigningDirectory = Join-Path $probeDirectory 'missing-keys'
    $refused = $false
    try {
        Invoke-FredAndroidSigning -ProjectRoot $projectRoot -PythonExecutable $pythonExecutable -UnsignedApk $Apk -AlignedApk $aligned -SignedApk $signed -SigningDirectory $missingSigningDirectory -ReuseOnly
    } catch {
        if ($_.Exception.Message -cne 'Mode reutilisation Android : cle et secret DPAPI existants requis.') { throw }
        $refused = $true
    }
    if (!$refused -or (Test-Path -LiteralPath $missingSigningDirectory)) { throw 'Mode reutilisation Android : des cles ont ete creees.' }
    if ((Get-FileHash -LiteralPath (Join-Path $signingDirectory 'fred-client.p12') -Algorithm SHA256).Hash -ne $keyHash) { throw 'La cle de signature a ete remplacee.' }
    if ((Get-FileHash -LiteralPath (Join-Path $signingDirectory 'password.dpapi') -Algorithm SHA256).Hash -ne $passwordHash) { throw 'Le secret DPAPI a ete remplace.' }
    if ([Environment]::GetEnvironmentVariable('FRED_ANDROID_SIGN_PASSWORD', 'Process') -ne $beforeEnvironment) { throw 'Le secret est reste dans l environnement.' }
    Write-Host 'Signature locale, verification, ACL et reutilisation de la cle : OK.'
} finally {
    # Delete only the exact isolated test directory created above.
    $resolvedProbe = (Resolve-Path -LiteralPath $probeDirectory).Path
    $expectedProbe = [System.IO.Path]::GetFullPath($probeDirectory)
    if ($resolvedProbe -ne $expectedProbe -or !$resolvedProbe.StartsWith($temporaryRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Chemin de nettoyage du test invalide.'
    }
    Remove-Item -LiteralPath $resolvedProbe -Recurse -Force
}
