param([switch]$Force, [string]$Python, [string]$AndroidHome)
$ErrorActionPreference = 'Stop'
$projetAndroid = Split-Path $PSScriptRoot -Parent
$projetRacine = Split-Path $projetAndroid -Parent
. (Join-Path $projetRacine 'client-qwen\android-outils\Environnement-Android.ps1')
. (Join-Path $PSScriptRoot 'Verify-NativeToolchain.ps1')
$sdkRoot = if ($AndroidHome) { $AndroidHome } else { $env:ANDROID_HOME }
$nativeTools = Confirm-FredAndroidNativeTools -ProjectRoot $projetRacine -AndroidHome $sdkRoot
. (Join-Path $projetRacine 'maintenance\Verify-Go.ps1')
$versionGo = Get-Content -LiteralPath (Join-Path $projetRacine 'client-qwen/wireguard-toolchain.json') -Raw | ConvertFrom-Json
$goAndroid = Join-Path $projetRacine ('client-qwen/wireguard-tools/versions/' + $versionGo.version + '/go/bin/go.exe')
Confirm-KiaraWindowsGo -ProjectRoot $projetRacine -Python $Python
$sourcesBridge = Join-Path $projetRacine 'client-qwen\wireguard-bridge'
$travailBridge = Join-Path $projetRacine 'toolchain\android-wireguard-build'
New-Item -ItemType Directory -Force -Path $travailBridge | Out-Null
$fichiersBridge = @(Get-ChildItem -LiteralPath $sourcesBridge -File |
    Where-Object { $_.Extension -eq '.go' -or $_.Name -in @('go.mod', 'go.sum') } |
    Sort-Object Name)
$clangAndroid = Join-Path $nativeTools.Ndk 'toolchains\llvm\prebuilt\windows-x86_64\bin\clang.exe'
# Use the GNU build ID derived from the Android binary instead of Go's build action ID.
$linkFlags = '-s -w -buildid= -extldflags=-Wl,--build-id=sha1'
$empreinteSources = (($fichiersBridge | ForEach-Object { (Get-FileHash -LiteralPath $_.FullName).Hash }) -join '-') + '-go' + $versionGo.version + '-ndk-' + $nativeTools.NdkArchiveSha256 + '-api26-pie-16k-' + $linkFlags
$variablesGoAvant = @{}
foreach ($nomGo in @('GOOS','GOARCH','CGO_ENABLED','CC','GOPATH','GOCACHE','GOMAXPROCS','CGO_LDFLAGS','GOTOOLCHAIN','GOROOT')) { $variablesGoAvant[$nomGo] = [Environment]::GetEnvironmentVariable($nomGo,'Process') }
Push-Location $sourcesBridge
try {
    $env:GOROOT = Split-Path (Split-Path $goAndroid -Parent) -Parent
    $env:GOTOOLCHAIN = 'local'
    $versionGoReelle = (& $goAndroid version)
    if ($LASTEXITCODE -ne 0 -or $versionGoReelle -notmatch [regex]::Escape($versionGo.version)) { throw 'Version Go Android inattendue.' }
    $env:GOOS = 'android'
    $env:CGO_ENABLED = '1'
    $env:GOMAXPROCS = '2'
    $env:GOPATH = Join-Path $projetRacine 'client-qwen\wireguard-tools\workspace'
    $env:GOCACHE = Join-Path $projetRacine ('toolchain\android-go-cache\' + $nativeTools.NdkArchiveSha256)
    $env:CGO_LDFLAGS = '-Wl,-z,max-page-size=16384'
    & $goAndroid mod verify
    if ($LASTEXITCODE -ne 0) { throw 'Dependencies WireGuard invalides.' }
    foreach ($cibleGo in @(
        @{Abi='arm64-v8a'; Arch='arm64'; Target='aarch64-linux-android26'},
        @{Abi='x86_64'; Arch='amd64'; Target='x86_64-linux-android26'}
    )) {
        $env:GOARCH = $cibleGo.Arch
        $env:CC = '"' + $clangAndroid + '" --target=' + $cibleGo.Target
        $repertoireAbi = Join-Path $projetAndroid ('app\src\main\jniLibs\' + $cibleGo.Abi)
        New-Item -ItemType Directory -Force -Path $repertoireAbi | Out-Null
        $binaireBridge = Join-Path $repertoireAbi 'libfredwireguard.so'
        $marqueurBridge = Join-Path $travailBridge ($cibleGo.Abi + '.sources.sha256')
        if (!$Force -and (Test-Path -LiteralPath $binaireBridge) -and (Test-Path -LiteralPath $marqueurBridge)) {
            $empreinteBinaire = (Get-FileHash -LiteralPath $binaireBridge).Hash
            if ((Get-Content -LiteralPath $marqueurBridge -Raw).Trim() -eq "$empreinteSources#$empreinteBinaire") { continue }
        }
        Write-Host ('Compilation WireGuard Android : ' + $cibleGo.Abi)
        & $goAndroid build -p 2 -trimpath -buildmode=pie -ldflags $linkFlags -o $binaireBridge .
        if ($LASTEXITCODE -ne 0) { throw ('Compilation WireGuard Android echouee : ' + $cibleGo.Abi) }
        $empreinteBinaire = (Get-FileHash -LiteralPath $binaireBridge).Hash
        "$empreinteSources#$empreinteBinaire" | Set-Content -LiteralPath $marqueurBridge -Encoding ascii
    }
} finally {
    Pop-Location
    foreach ($nomGo in $variablesGoAvant.Keys) { [Environment]::SetEnvironmentVariable($nomGo,$variablesGoAvant[$nomGo],'Process') }
}
