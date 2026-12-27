# Create the isolated M1 consent ASR environment (Python 3.12, CPU only).
# Never install faster-whisper/ctranslate2 into backend/.venv or system Python.
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_asr_venv.ps1
param(
    [string]$VenvDir = '',
    [string]$PythonExe = ''
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $VenvDir) { $VenvDir = Join-Path $root '.venv-asr' }
$req = Join-Path $root 'requirements\asr-worker.txt'
$reqDev = Join-Path $root 'requirements\asr-dev.txt'

if (-not (Test-Path (Join-Path $VenvDir 'Scripts\python.exe'))) {
    if (-not $PythonExe) {
        $candidates = @(
            'C:\Users\lings\AppData\Local\Programs\Python\Python312\python.exe'
        )
        foreach ($c in $candidates) {
            if (Test-Path $c) { $PythonExe = $c; break }
        }
    }
    if (-not $PythonExe) {
        $py = Get-Command py -ErrorAction SilentlyContinue
        if ($py) {
            $exe = & py -3.12 -c "import sys; print(sys.executable)" 2>$null
            if ($exe) { $PythonExe = $exe.Trim() }
        }
    }
    if (-not $PythonExe) { throw 'Python 3.12 not found. Pass -PythonExe <path to python.exe>.' }
    & $PythonExe -m venv $VenvDir
}

$python = Join-Path $VenvDir 'Scripts\python.exe'
Write-Host 'Upgrading pip...'
& $python -m pip install --upgrade pip wheel setuptools

Write-Host 'Installing ASR service requirements (CPU)...'
& $python -m pip install -r $req
& $python -m pip install -r $reqDev

Write-Host 'Done. Python:'
& $python --version
& $python -c "import faster_whisper, fastapi; print('faster-whisper', faster_whisper.__version__, '| fastapi', fastapi.__version__)"
