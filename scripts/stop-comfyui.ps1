#requires -Version 7.0
$ErrorActionPreference = 'Stop'
$runtime = Join-Path $env:USERPROFILE 'AI/work/local-document-studio-comfyui'
if (!(Test-Path -LiteralPath $runtime)) { return }
$state = Join-Path $runtime 'process.json'
$guard = [IO.File]::Open((Join-Path $runtime 'service.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    if (!(Test-Path -LiteralPath $state)) { return }
    $record = Get-Content -Raw -LiteralPath $state | ConvertFrom-Json
    $process = Get-Process -Id $record.id -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.ToUniversalTime().Ticks -eq $record.started) {
        $process.Kill($true)
        if (!$process.WaitForExit(5000)) { throw 'No se pudo detener ComfyUI.' }
    }
    [IO.File]::Delete($state)
    Write-Output 'ComfyUI detenido.'
} finally { $guard.Dispose() }
