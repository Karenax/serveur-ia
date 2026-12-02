param(
    [Parameter(Mandatory=$true)][ValidateSet('Activer','Couper')][string]$Action,
    [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{32}$')][string]$RequestId
)
$ErrorActionPreference = 'Stop'
$taskResult = Join-Path $PSScriptRoot 'qwen-lan-action.json'
$taskAddress = '192.168.1.41'
$taskPort = 8080
$taskRule = 'Qwen-API-LAN-TCP-8080'
$taskRegistry = 'HKLM:\SYSTEM\CurrentControlSet\Services\PortProxy\v4tov4\tcp'
$taskMapping = "$taskAddress/$taskPort"
$taskTarget = "127.0.0.1/$taskPort"
function Save-Result($State,$Message) {
    $taskPrevious = Get-Content -LiteralPath $taskResult -Raw | ConvertFrom-Json
    if ($taskPrevious.request_id -ne $RequestId) { throw 'Une autre demande a remplacé cette opération.' }
    $taskPrevious.state = $State
    $taskPrevious | Add-Member -NotePropertyName message -NotePropertyValue $Message -Force
    $taskTemporary = $taskResult + '.' + $RequestId + '.tmp'
    $taskPrevious | ConvertTo-Json | Set-Content -LiteralPath $taskTemporary -Encoding UTF8
    Move-Item -LiteralPath $taskTemporary -Destination $taskResult -Force
}
try {
    if ($Action -eq 'Activer') { throw 'Pour connecter un autre appareil, créez un accès Kiara dans Accès distant.' }
    $taskIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if (!([Security.Principal.WindowsPrincipal]::new($taskIdentity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        $taskArgs = @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',('"'+$PSCommandPath+'"'),'-Action',$Action,'-RequestId',$RequestId)
        $taskProcess = Start-Process powershell.exe -Verb RunAs -WindowStyle Hidden -ArgumentList $taskArgs -Wait -PassThru
        exit $taskProcess.ExitCode
    }
    $taskPrevious = Get-Content -LiteralPath $taskResult -Raw | ConvertFrom-Json
    if ($taskPrevious.request_id -ne $RequestId -or $taskPrevious.state -ne 'waiting' -or $taskPrevious.target_enabled -isnot [bool] -or $taskPrevious.target_enabled -or ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - $taskPrevious.started) -gt 300) { throw 'La demande a expiré ou a changé. Réessayez.' }
    $taskExisting = Get-ItemPropertyValue -LiteralPath $taskRegistry -Name $taskMapping -ErrorAction SilentlyContinue
    if ($taskExisting -and $taskExisting -ne $taskTarget) { throw 'Une autre redirection utilise ce port. Elle a été conservée.' }
    # Close new connections first, then remove only the legacy Kiara rule.
    if ($taskExisting -eq $taskTarget) {
        & netsh interface portproxy delete v4tov4 "listenaddress=$taskAddress" "listenport=$taskPort" protocol=tcp | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Impossible de couper la redirection locale. Réessayez.' }
    }
    Get-NetFirewallRule -Name $taskRule -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    Save-Result 'done' 'Accès local coupé.'
} catch {
    $taskMessage = 'La modification a échoué : ' + $_.Exception.Message
    if ($_.Exception.NativeErrorCode -eq 1223 -or $_.Exception.Message -match '(?i)annul|cancel') { $taskMessage = 'Validation Windows annulée. Réessayez pour modifier l''accès local.' }
    try { Save-Result 'failed' $taskMessage } catch {}
    exit 1
}
