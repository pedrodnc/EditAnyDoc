#requires -Version 5.1
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('qwen-edit-2511', 'longcat-edit-turbo')]
    [string[]]$Model
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $repo
try {
    $models = & (Join-Path $repo '.venv/Scripts/python.exe') -c 'from studio.config import load_settings; import json; print(json.dumps(str(load_settings().comfy_models)))' | ConvertFrom-Json
    if ($LASTEXITCODE -or !$models) { throw 'No se pudo leer la ruta configurada de modelos.' }
    $manifest = Get-Content -Raw studio/workflows/visual-weights.json | ConvertFrom-Json
    $files = @{}
    foreach ($entry in $manifest.PSObject.Properties.Value) {
        foreach ($file in $entry) {
            if ($file.path) { $files[(Split-Path -Leaf $file.path)] = $file }
        }
    }
    $needed = [ordered]@{}
    foreach ($id in $Model) {
        foreach ($file in $manifest.$id) {
            $name = if ($file.shared) { $file.shared } else { Split-Path -Leaf $file.path }
            $needed[$name] = $files[$name]
        }
    }
    foreach ($name in $needed.Keys) {
        $file = $needed[$name]
        $folder = Join-Path $models $file.folder
        $destination = Join-Path $folder $name
        $partial = "$destination.partial"
        if (!(Test-Path -LiteralPath $destination)) {
            $remaining = 0L
            foreach ($key in $needed.Keys) {
                $artifact = $needed[$key]
                $path = Join-Path (Join-Path $models $artifact.folder) $key
                if (Test-Path -LiteralPath $path) { continue }
                $present = Get-Item -LiteralPath "$path.partial" -ErrorAction SilentlyContinue
                $remaining += $artifact.bytes - [Math]::Min([long]$present.Length, [long]$artifact.bytes)
            }
            $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($models))
            if ($drive.AvailableFreeSpace -lt ($remaining + 25GB)) {
                throw "Espacio insuficiente para las descargas pendientes y un margen de 25 GiB."
            }
            New-Item -ItemType Directory -Force -Path $folder | Out-Null
            if (!(Test-Path -LiteralPath $partial) -or (Get-Item -LiteralPath $partial).Length -ne $file.bytes) {
                Write-Output "Descargando $name ($($file.bytes) bytes)"
                $url = "https://huggingface.co/$($file.repo)/resolve/$($file.revision)/$($file.path)?download=true"
                curl.exe --fail --location --retry 2 --retry-all-errors --connect-timeout 20 --speed-time 45 --speed-limit 1024 --continue-at - --output $partial --silent --show-error $url
                if ($LASTEXITCODE) { throw 'Descarga interrumpida. El parcial permite reanudarla.' }
            }
            if ((Get-Item -LiteralPath $partial).Length -ne $file.bytes -or (Get-FileHash -LiteralPath $partial).Hash -ne $file.sha256) {
                throw "Tamaño o SHA-256 incorrecto: $partial"
            }
            Move-Item -LiteralPath $partial -Destination $destination -ErrorAction Stop
        } elseif ((Get-Item -LiteralPath $destination).Length -ne $file.bytes -or (Get-FileHash -LiteralPath $destination).Hash -ne $file.sha256) {
            throw "Tamaño o SHA-256 incorrecto: $destination"
        }
        Write-Output "Verificado $name"
    }
} finally {
    Pop-Location
}
