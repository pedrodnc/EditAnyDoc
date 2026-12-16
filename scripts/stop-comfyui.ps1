#requires -Version 5.1
$root = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $root
try {
    & (Join-Path $root '.venv/Scripts/python.exe') -m studio.services stop comfyui
    if ($LASTEXITCODE) { throw 'No se pudo detener ComfyUI.' }
} finally { Pop-Location }
