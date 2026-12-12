#requires -Version 7.0
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:USERPROFILE 'AI'
$manifest = Get-Content -Raw (Join-Path $PSScriptRoot '../studio/workflows/comfy-install.json') | ConvertFrom-Json
$stage = Join-Path $root "tools/comfyui-v$($manifest.portable.version)-download"
$location = Join-Path $root 'tools/ComfyUI'
New-Item -ItemType Directory -Force $stage | Out-Null

function Receive-Verified($url, $destination, $artifact) {
    if (Test-Path -LiteralPath $destination) {
        if ((Get-FileHash -LiteralPath $destination).Hash -ne $artifact.sha256) {
            throw "El SHA-256 del archivo existente no coincide: $destination"
        }
        return
    }
    $partial = "$destination.partial"
    if (!(Test-Path -LiteralPath $partial) -or (Get-Item -LiteralPath $partial).Length -ne $artifact.bytes) {
        curl.exe --fail --location --retry 4 --retry-all-errors --speed-time 45 --speed-limit 1024 `
            --continue-at - --output $partial $url
        if ($LASTEXITCODE) { throw 'Descarga interrumpida. El archivo temporal permite reanudarla.' }
    }
    if ((Get-FileHash -LiteralPath $partial).Hash -ne $artifact.sha256) {
        throw "El SHA-256 de la descarga no coincide: $partial"
    }
    Move-Item -LiteralPath $partial -Destination $destination
}

if (!(Test-Path -LiteralPath $location)) {
    $archive = Join-Path $stage 'comfy.7z'
    Receive-Verified $manifest.portable.url $archive $manifest.portable
    $extract = Join-Path $stage ([Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory $extract | Out-Null
    tar.exe -xf $archive -C $extract
    if ($LASTEXITCODE) { throw 'No se pudo descomprimir el paquete oficial.' }
    Move-Item -LiteralPath (Join-Path $extract 'ComfyUI_windows_portable') -Destination $location
    Remove-Item -LiteralPath $extract, $archive
}
$versionFile = Join-Path $location 'ComfyUI/comfyui_version.py'
$expectedVersion = '__version__ = "{0}"' -f $manifest.portable.version
if (!(Test-Path -LiteralPath $versionFile) -or
    !(Select-String -Quiet -SimpleMatch -Pattern $expectedVersion -LiteralPath $versionFile)) {
    throw "La instalación en $location no coincide con la versión fijada."
}
foreach ($model in $manifest.models) {
    $folder = Join-Path $root "models/$($model.folder)"
    New-Item -ItemType Directory -Force $folder | Out-Null
    $url = "https://huggingface.co/$($model.repo)/resolve/$($model.revision)/$($model.path)?download=true"
    Receive-Verified $url (Join-Path $folder (Split-Path -Leaf $model.path)) $model
}
Write-Output 'Instalación verificada. Arranca mediante scripts/start-comfyui.ps1.'
