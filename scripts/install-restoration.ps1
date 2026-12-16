#requires -Version 7.0
param(
    [string]$Uv = 'uv',
    [string]$Environment = (Join-Path $env:USERPROFILE 'AI/tools/pytorch'),
    [string]$ModelDirectory = (Join-Path $env:USERPROFILE 'AI/models/local-document-studio-swinir')
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true

$python = Join-Path $Environment 'Scripts/python.exe'
if (!(Test-Path -LiteralPath $python)) {
    & $Uv venv --python 3.12.16 $Environment
}
$constraints = Join-Path $PSScriptRoot 'restoration-constraints.txt'
& $Uv pip install --python $python --constraint $constraints --index 'https://download.pytorch.org/whl/cu132' 'torch==2.12.0+cu132'
& $Uv pip install --python $python --constraint $constraints 'opencv-python-headless==4.13.0.92' 'numpy==2.5.5' 'psutil==7.2.2'
& $Uv pip check --python $python

New-Item -ItemType Directory -Force $ModelDirectory | Out-Null
$commit = '6545850fbf8df298df73d81f3e8cba638787c8bd'
$source = "https://raw.githubusercontent.com/JingyunLiang/SwinIR/$commit"
$release = 'https://github.com/JingyunLiang/SwinIR/releases/download/v0.0'
$assets = @(
    @{ Name = 'network_swinir.py'; Url = "$source/models/network_swinir.py"; Sha = '9e143898679ebeebc5d2fc94ad1b89c38aa4a4d43da4e0fcba0f93e476994913' },
    @{ Name = 'LICENSE'; Url = "$source/LICENSE"; Sha = 'd66ccc11682c7458b19b376e1335e8665cbe412ff71f554bfec25f1791cddfa0' },
    @{ Name = 'swinir-color-jpeg30.pth'; Url = "$release/006_colorCAR_DFWB_s126w7_SwinIR-M_jpeg30.pth"; Sha = '3b906265f869a90793e91f4532f7b3aa4de8146195acd156464bbe9b473a482d' }
)
foreach ($asset in $assets) {
    $target = Join-Path $ModelDirectory $asset.Name
    if ((Test-Path -LiteralPath $target -PathType Leaf) -and (Get-FileHash -LiteralPath $target).Hash -eq $asset.Sha) {
        continue
    }
    $temporary = "$target.$([guid]::NewGuid().ToString('N')).partial"
    try {
        Invoke-WebRequest -Uri $asset.Url -OutFile $temporary -TimeoutSec 120
        if ((Get-FileHash -LiteralPath $temporary).Hash -ne $asset.Sha) {
            throw "SHA-256 inesperado para $($asset.Name)."
        }
        Move-Item -LiteralPath $temporary -Destination $target -Force
    } finally {
        if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary }
    }
}

& $python -I (Join-Path $PSScriptRoot 'check-gpu.py')
