param()
$ErrorActionPreference = 'Stop'
$voiceRoot = Split-Path $PSScriptRoot -Parent
$voiceBuild = Join-Path $voiceRoot 'toolchain\voice-build-windows'
$voiceTarget = Join-Path $voiceRoot 'client-qwen\voice'

function Get-Sha256([string]$Path) {
    # .NET rather than Get-FileHash: the utility module is not always loaded.
    $voiceStream = [System.IO.File]::OpenRead($Path)
    try {
        $voiceHasher = [System.Security.Cryptography.SHA256]::Create()
        try { return ([System.BitConverter]::ToString($voiceHasher.ComputeHash($voiceStream)) -replace '-', '').ToLowerInvariant() }
        finally { $voiceHasher.Dispose() }
    }
    finally { $voiceStream.Dispose() }
}

New-Item -ItemType Directory -Force -Path $voiceTarget | Out-Null
foreach ($voiceLicense in @('whisper.cpp-LICENSE.txt','ggml-LICENSE.txt','whisper-model-LICENSE.txt','llamafile-LICENSE.txt','TinyASR-LICENSE.txt','TinyASR-Silero-LICENSE.txt')) {
    if (!(Test-Path -LiteralPath (Join-Path $PSScriptRoot ('licenses\' + $voiceLicense)) -PathType Leaf)) { throw 'Licence vocale absente.' }
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'model.json') -Destination $voiceTarget -Force
Copy-Item -LiteralPath (Join-Path $voiceBuild 'fredvoice.dll') -Destination $voiceTarget -Force
Copy-Item -LiteralPath (Join-Path $voiceBuild 'fredaec.dll') -Destination $voiceTarget -Force
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'conversation-models.json') -Destination $voiceTarget -Force
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'licenses') -Destination $voiceTarget -Recurse -Force
$voiceSources = @{}
foreach ($voiceSource in @('model.json','conversation-models.json','CMakeLists.txt','fred_voice.cpp','fred_voice.h','fred_voice_jni.cpp','fred_aec.cpp','tinyasr\Cargo.toml','tinyasr\Cargo.lock','tinyasr\build.rs','tinyasr\src\lib.rs','tinyasr\fred_asr.h','tinyasr\fred_asr_exports.cpp','tinyasr\sources.json','Prepare-TinyASR.ps1','conversation_worker.py','recognition.py','max_recognition.py','turn_features.py','aec_capture.py')) {
    $voiceSources[($voiceSource -replace '\\','/')] = (Get-Sha256 (Join-Path $PSScriptRoot $voiceSource))
}
$voiceBuildInfo = @{engine='tinyasr';version='0.1.0';commit='c2e03f26442ab2e4b9e14c3919a85eede2f86d84';asr='TinyASR fr-de';model='fr-de.tzf.gz';sources=$voiceSources;cpu_only=$true} | ConvertTo-Json -Depth 5
[System.IO.File]::WriteAllText((Join-Path $voiceTarget 'build-info.json'), $voiceBuildInfo.Replace("`r`n","`n")+"`n", [System.Text.UTF8Encoding]::new($false))
$voiceIndex = @{}
Get-ChildItem -LiteralPath $voiceTarget -File -Recurse | Where-Object { $_.Name -ne 'native-manifest.json' } | ForEach-Object { $voiceRelative = $_.FullName.Substring($voiceTarget.Length + 1).Replace('\','/'); $voiceIndex[$voiceRelative] = @{bytes=$_.Length;sha256=(Get-Sha256 $_.FullName)} }
$voiceIndexJson = $voiceIndex | ConvertTo-Json -Depth 5
[System.IO.File]::WriteAllText((Join-Path $voiceTarget 'native-manifest.json'), $voiceIndexJson.Replace("`r`n","`n")+"`n", [System.Text.UTF8Encoding]::new($false))
