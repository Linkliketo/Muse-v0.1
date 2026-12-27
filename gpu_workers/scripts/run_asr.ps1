# One-command launcher for the M1 consent ASR service (127.0.0.1:18091 by default).
# Reads root .env (MINICPMO_MODEL_DIR etc. are ignored here; CONSENT_ASR_MODEL / MODEL_BRIDGE_BASE_URL are used).
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_asr.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_asr.ps1 --port 18091
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv-asr\Scripts\python.exe'
if (-not (Test-Path $python)) {
    throw "ASR venv not found: $python. Run scripts\setup_asr_venv.ps1 first."
}

$env:PYTHONUTF8 = '1'
Push-Location $root
try {
    & $python -m services.asr.main @ExtraArgs
} finally {
    Pop-Location
}
