# Create the isolated FlashHead Lite worker environment (Python 3.10 + PyTorch 2.7.1 + CUDA 12.8).
# Never install these packages into backend/ or the system Python.
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_flashhead_venv.ps1
param(
    [string]$VenvDir = '',
    [string]$PythonExe = '',
    [string]$TorchIndexUrl = 'https://download.pytorch.org/whl/cu128'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $VenvDir) { $VenvDir = Join-Path $root '.venv-flashhead' }
$req = Join-Path $root 'requirements\flashhead-worker.txt'

if (-not (Test-Path $VenvDir)) {
    if (-not $PythonExe) {
        $py310 = Get-Command py -ErrorAction SilentlyContinue
        if ($py310) {
            $list = & py -0p 2>&1 | Out-String
            if ($list -match '3\.10') {
                & py -3.10 -m venv $VenvDir
            }
        }
        if (-not (Test-Path $VenvDir)) {
            $conda = Get-Command conda -ErrorAction SilentlyContinue
            if (-not $conda) { throw 'Python 3.10 or conda is required to create the FlashHead venv.' }
            & conda create -y -p $VenvDir python=3.10
        }
    } else {
        & $PythonExe -m venv $VenvDir
    }
}

$python = Join-Path $VenvDir 'Scripts\python.exe'
if (-not (Test-Path $python)) { throw "venv python not found: $python" }

Write-Host 'Upgrading pip...'
& $python -m pip install --upgrade pip wheel setuptools

Write-Host 'Installing torch 2.7.1 + torchvision 0.22.1 (cu128)...'
& $python -m pip install torch==2.7.1 torchvision==0.22.1 --index-url $TorchIndexUrl

Write-Host 'Installing worker requirements...'
& $python -m pip install -r $req

Write-Host 'Done. Python:'
& $python --version
& $python -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available(), 'cuda_version', torch.version.cuda)"
