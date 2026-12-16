# Installs the CPU engine and only the three inference models used by the app.
param([string]$Uv = 'uv')
$ErrorActionPreference = 'Stop'
$runtime = Join-Path $env:USERPROFILE 'AI\tools\local-document-studio-ocr'
$modelRoot = Join-Path $env:USERPROFILE 'AI\models\local-document-studio-ocr'
$python = Join-Path $runtime 'Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) {
    & $Uv venv --python 3.12.16 $runtime
    if ($LASTEXITCODE) { throw 'No se pudo crear el entorno OCR.' }
}
$requirements = Join-Path $PSScriptRoot 'ocr-requirements.txt'
& $Uv pip sync --default-index https://pypi.org/simple --python $python $requirements
if ($LASTEXITCODE) { throw 'No se pudieron instalar las dependencias OCR.' }
& $Uv pip check --python $python
if ($LASTEXITCODE) { throw 'Las dependencias OCR son incompatibles.' }

$source = 'https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0'
New-Item -ItemType Directory -Force $modelRoot | Out-Null
foreach ($model in 'PP-OCRv5_mobile_det', 'latin_PP-OCRv5_mobile_rec', 'en_PP-OCRv5_mobile_rec') {
    $directory = Join-Path $modelRoot "${model}_infer"
    if (Test-Path -LiteralPath $directory -PathType Container) {
        foreach ($name in 'inference.json', 'inference.yml', 'inference.pdiparams') {
            if (!(Test-Path -LiteralPath (Join-Path $directory $name) -PathType Leaf)) {
                throw "Modelo incompleto en $directory."
            }
        }
        continue
    }
    $archive = Join-Path $modelRoot "$([guid]::NewGuid()).tar"
    try {
        Invoke-WebRequest -Uri "$source/${model}_infer.tar" -OutFile $archive
        & $python -c 'import pathlib, sys, tarfile, tempfile; archive, root, name = sys.argv[1:]; stage = tempfile.TemporaryDirectory(dir=root); tf = tarfile.open(archive); tf.extractall(stage.name, filter="data"); tf.close(); model = pathlib.Path(stage.name) / name; assert all((model / n).is_file() for n in ("inference.json", "inference.yml", "inference.pdiparams")); model.rename(pathlib.Path(root) / name); stage.cleanup()' $archive $modelRoot "${model}_infer"
        if ($LASTEXITCODE) { throw "No se pudo extraer $model." }
    } finally { Remove-Item -LiteralPath $archive -ErrorAction SilentlyContinue }
}
