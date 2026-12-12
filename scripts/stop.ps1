#requires -Version 7.0
$ErrorActionPreference = 'Stop'
$runtime = Join-Path (Split-Path -Parent $PSScriptRoot) '.lds-runtime'
if (!(Test-Path -LiteralPath $runtime)) { return }
$state = Join-Path $runtime 'processes.json'
$guard = [IO.File]::Open((Join-Path $runtime 'services.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    if (!(Test-Path -LiteralPath $state)) { return }
    foreach ($record in (Get-Content -Raw -LiteralPath $state | ConvertFrom-Json)) {
        $process = Get-Process -Id $record.id -ErrorAction SilentlyContinue
        if ($process -and $process.StartTime.ToUniversalTime().Ticks -eq $record.started) {
            $process.Kill($true)
            if (!$process.WaitForExit(5000)) { throw 'No se pudo detener un proceso de Studio.' }
        }
    }
    [IO.File]::Delete($state)
    Write-Output 'Servicios de Studio detenidos.'
} finally { $guard.Dispose() }
