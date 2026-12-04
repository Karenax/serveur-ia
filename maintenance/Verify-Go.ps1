. (Join-Path $PSScriptRoot 'Resolve-Python.ps1')

function Confirm-KiaraWindowsGo {
    param([string]$ProjectRoot, [string]$Python)
    $runtime = Resolve-FredPython -Requested $Python -ProjectRoot $ProjectRoot
    & $runtime -I -B (Join-Path $ProjectRoot 'maintenance\prepare_go.py') --verify-only | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'La copie locale de Go diffère de son archive vérifiée. Consulter maintenance/prepare_go.py.' }
}
