param()
$ErrorActionPreference = 'Stop'
$voiceProject = Split-Path $PSScriptRoot -Parent
$voiceRoot = Split-Path $voiceProject -Parent
. (Join-Path $voiceRoot 'client-qwen\android-outils\Environnement-Android.ps1')
. (Join-Path $PSScriptRoot 'Verify-NativeToolchain.ps1')
$nativeTools = Confirm-FredAndroidNativeTools -ProjectRoot $voiceRoot -AndroidHome $env:ANDROID_HOME -Voice

# The recognizer is a Rust static library; cargo also compiles its build
# scripts for the Windows host, which needs the MSVC toolchain on PATH.
$voiceMsvc = Join-Path $voiceRoot 'toolchain\msvc\setup_x64.bat'
if (!(Test-Path -LiteralPath $voiceMsvc -PathType Leaf)) { throw 'Environnement MSVC absent pour la compilation Rust.' }
foreach ($voiceLine in (& cmd.exe /d /c "`"$voiceMsvc`" >nul 2>&1 && set")) {
    if ($voiceLine -match '^([^=]+)=(.*)$') { Set-Item -Path ('env:' + $matches[1]) -Value $matches[2] -ErrorAction SilentlyContinue }
}

$voiceCmake = $nativeTools.Cmake
$voiceNinja = $nativeTools.Ninja
$voiceNdk = $nativeTools.Ndk
# Pinned sources and the embedded Silero VAD are prepared here; the French
# model is downloaded and verified by the client at runtime, never packaged.
& (Join-Path $voiceRoot 'client-voice\Prepare-TinyASR.ps1')
foreach ($voiceAbi in @('arm64-v8a', 'x86_64')) {
    $voiceBuild = Join-Path $voiceRoot ('toolchain\voice-build-android-' + $voiceAbi + '\' + $nativeTools.LockSha256.Substring(0, 16))
    & $voiceCmake -S (Join-Path $voiceRoot 'client-voice') -B $voiceBuild -G Ninja "-DCMAKE_MAKE_PROGRAM=$voiceNinja" "-DCMAKE_TOOLCHAIN_FILE=$voiceNdk\build\cmake\android.toolchain.cmake" "-DANDROID_ABI=$voiceAbi" '-DANDROID_PLATFORM=android-26' '-DANDROID_STL=c++_static' '-DCMAKE_BUILD_TYPE=Release'
    if ($LASTEXITCODE -ne 0) { throw ('Configuration voix impossible : ' + $voiceAbi) }
    & $voiceCmake --build $voiceBuild --parallel 4
    if ($LASTEXITCODE -ne 0) { throw ('Compilation voix impossible : ' + $voiceAbi) }
    $voiceTarget = Join-Path $voiceProject ('app\src\main\jniLibs\' + $voiceAbi)
    New-Item -ItemType Directory -Force -Path $voiceTarget | Out-Null
    Copy-Item -LiteralPath (Join-Path $voiceBuild 'libfredvoice.so') -Destination (Join-Path $voiceTarget 'libfredvoice.so') -Force
    $voiceStrip = Join-Path $voiceNdk 'toolchains\llvm\prebuilt\windows-x86_64\bin\llvm-strip.exe'
    Get-ChildItem -LiteralPath $voiceTarget -File -Filter '*.so' | Where-Object { $_.Name -ne 'libfredwireguard.so' } | ForEach-Object {
        & $voiceStrip --strip-debug $_.FullName
        if ($LASTEXITCODE -ne 0) { throw 'Nettoyage des symboles vocaux impossible.' }
    }
}
$voiceAssets = Join-Path $voiceProject 'app\src\main\assets\voice'
New-Item -ItemType Directory -Force -Path $voiceAssets | Out-Null
Copy-Item -LiteralPath (Join-Path $voiceRoot 'client-voice\model.json') -Destination (Join-Path $voiceAssets 'model.json') -Force
