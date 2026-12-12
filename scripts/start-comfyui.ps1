#requires -Version 7.0
$ErrorActionPreference = 'Stop'
$install = Join-Path $env:USERPROFILE 'AI/tools/ComfyUI'
$models = Join-Path $env:USERPROFILE 'AI/models'
$runtime = Join-Path $env:USERPROFILE 'AI/work/local-document-studio-comfyui'
$python = Join-Path $install 'python_embeded/python.exe'
if (!(Test-Path -LiteralPath $python)) { throw "No se encontró ComfyUI Portable en $install." }

New-Item -ItemType Directory -Force $runtime | Out-Null
$state = Join-Path $runtime 'process.json'
$guard = [IO.File]::Open((Join-Path $runtime 'service.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    if (Test-Path -LiteralPath $state) { throw 'Ejecuta scripts/stop-comfyui.ps1 antes de arrancar de nuevo.' }
    if (Get-NetTCPConnection -LocalPort 8188 -State Listen -ErrorAction SilentlyContinue) {
        throw 'El puerto 8188 ya está ocupado.'
    }
    foreach ($directory in 'input', 'temp', 'output', 'user') {
        New-Item -ItemType Directory -Force (Join-Path $runtime $directory) | Out-Null
    }
    $config = Join-Path $runtime 'extra_model_paths.yaml'
    $base = $models.Replace('\', '/').Replace("'", "''")
    @"
studio:
  base_path: '$base'
  diffusion_models: diffusion_models
  text_encoders: text_encoders
  vae: vae
"@ | Set-Content -Encoding utf8 -LiteralPath $config

    $arguments = @(
        '-s ComfyUI/main.py --listen 127.0.0.1 --port 8188'
        '--offline --disable-all-custom-nodes --disable-auto-launch --disable-assets'
        '--disable-metadata --disable-product-tips --preview-method none'
        "--extra-model-paths-config `"$config`""
        '--input-directory "{0}"' -f (Join-Path $runtime 'input')
        '--temp-directory "{0}"' -f (Join-Path $runtime 'temp')
        '--output-directory "{0}"' -f (Join-Path $runtime 'output')
        '--user-directory "{0}"' -f (Join-Path $runtime 'user')
    ) -join ' '
    $log = Join-Path $runtime 'stderr.log'
    $process = Start-Process -FilePath $python -ArgumentList $arguments -WorkingDirectory $install `
        -RedirectStandardOutput (Join-Path $runtime 'stdout.log') -RedirectStandardError $log `
        -WindowStyle Hidden -PassThru
    @{ id = $process.Id; started = $process.StartTime.ToUniversalTime().Ticks } |
        ConvertTo-Json | Set-Content -LiteralPath $state
    $until = [DateTime]::UtcNow.AddSeconds(600)
    while ([DateTime]::UtcNow -lt $until -and !$process.HasExited) {
        try {
            $stats = Invoke-RestMethod 'http://127.0.0.1:8188/system_stats' -TimeoutSec 1
            if ($stats.system.comfyui_version) {
                Write-Output "ComfyUI $($stats.system.comfyui_version) disponible en http://127.0.0.1:8188"
                return
            }
        } catch { Start-Sleep -Milliseconds 400 }
    }
    throw "ComfyUI no respondió. Consulta $log y ejecuta scripts/stop-comfyui.ps1."
} finally { $guard.Dispose() }
