#requires -Version 5.1
param([switch]$Production)
$root = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $root
try {
    $mode = @(if (!$Production) { '--dev' })
    & (Join-Path $root '.venv/Scripts/python.exe') -m studio.services start studio @mode
    if ($LASTEXITCODE) { throw 'No se pudo iniciar Studio.' }
} finally { Pop-Location }
