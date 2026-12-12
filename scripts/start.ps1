#requires -Version 7.0
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $root '.lds-runtime'
New-Item -ItemType Directory -Force $runtime | Out-Null
$state = Join-Path $runtime 'processes.json'
$guard = [IO.File]::Open((Join-Path $runtime 'services.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    if (Test-Path -LiteralPath $state) { throw 'Ejecuta scripts/stop.ps1 antes de arrancar de nuevo.' }
    foreach ($port in 8000, 5173) {
        if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
            throw "El puerto $port ya está ocupado."
        }
    }
    $python = Join-Path $root '.venv/Scripts/python.exe'
    $frontend = Join-Path $root 'frontend'
    $vite = Join-Path $frontend 'node_modules/vite/bin/vite.js'
    if (!(Test-Path -LiteralPath $python) -or !(Test-Path -LiteralPath $vite)) {
        throw 'Instala las dependencias con uv sync --locked y npm.cmd --prefix frontend ci.'
    }
    $node = (Get-Command node.exe).Source
    $apiArgs = '-m uvicorn studio.app:app --host 127.0.0.1 --port 8000 --no-access-log'
    if (Test-Path -LiteralPath (Join-Path $root '.env')) { $apiArgs += ' --env-file .env' }
    $processes = @()
    try {
        $api = Start-Process -FilePath $python -ArgumentList $apiArgs -WorkingDirectory $root -WindowStyle Hidden -PassThru
        $processes += @{ id = $api.Id; started = $api.StartTime.ToUniversalTime().Ticks }
        $ui = Start-Process -FilePath $node -ArgumentList 'node_modules/vite/bin/vite.js' -WorkingDirectory $frontend -WindowStyle Hidden -PassThru
        $processes += @{ id = $ui.Id; started = $ui.StartTime.ToUniversalTime().Ticks }
    } finally {
        if ($processes.Count) { ConvertTo-Json -InputObject $processes | Set-Content -LiteralPath $state }
    }
    $ready = $false
    for ($i = 0; $i -lt 24; $i++) {
        $api.Refresh()
        $ui.Refresh()
        if ($api.HasExited -or $ui.HasExited) { break }
        try {
            $health = Invoke-RestMethod 'http://127.0.0.1:5173/api/health' -TimeoutSec 1
            if ($health.status -eq 'ok') { $ready = $true; break }
        } catch { Start-Sleep -Milliseconds 250 }
    }
    if (!$ready) { throw 'Los servicios no respondieron. Ejecuta scripts/stop.ps1 y revisa el arranque en terminal.' }
    Write-Output 'Studio disponible en http://127.0.0.1:5173'
} finally { $guard.Dispose() }
