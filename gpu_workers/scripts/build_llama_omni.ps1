# Build OpenBMB/llama.cpp-omni (server + cli) on native Windows with CUDA.
# Requires: NVIDIA driver + CUDA Toolkit (12.4 or 13.3 per official CI), Visual Studio 2022 C++ toolset,
#           CMake (3.29+), Ninja, Git. Run from an x64 Native Tools / any shell (vswhere locates VS).
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_llama_omni.ps1 `
#       -SrcRoot D:\Sentiluna\code\llama.cpp-omni
#
param(
    [string]$SrcRoot = 'D:\Sentiluna\code\llama.cpp-omni',
    [string]$BuildDir = '',
    [switch]$SkipClone
)

# Pinned official commit (OpenBMB/llama.cpp-omni main, tag main-b281-a64932e):
$PinnedCommit = 'a64932ec615e1463158129feaf2f0752d0c07a2e'
$RepoUrl = 'https://github.com/OpenBMB/llama.cpp-omni.git'
$ErrorActionPreference = 'Stop'

if (-not $SkipClone) {
    if (-not (Test-Path (Join-Path $SrcRoot '.git'))) {
        git clone $RepoUrl $SrcRoot
    }
    Push-Location $SrcRoot
    git fetch --all --tags
    git checkout $PinnedCommit
    Pop-Location
}

if (-not (Test-Path (Join-Path $SrcRoot 'CMakeLists.txt'))) {
    throw "llama.cpp-omni source not found at $SrcRoot"
}

if (-not $BuildDir) {
    $BuildDir = Join-Path $SrcRoot 'build'
}

# Locate vcvars64.bat so CMake finds the MSVC toolchain even outside a Developer Prompt.
$vswhere = 'C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe'
$vcvars = $null
if (Test-Path $vswhere) {
    $vsPath = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if ($vsPath) {
        $candidate = Join-Path $vsPath 'VC\Auxiliary\Build\vcvars64.bat'
        if (Test-Path $candidate) { $vcvars = $candidate }
    }
}

$cmake = (Get-Command cmake -ErrorAction SilentlyContinue)
if (-not $cmake) { throw 'cmake not found on PATH. Install CMake and add it to PATH.' }
$ninja = (Get-Command ninja -ErrorAction SilentlyContinue)

$cmdLines = New-Object System.Collections.Generic.List[string]
if ($vcvars) {
    $cmdLines.Add('call "' + $vcvars + '"')
}
if ($ninja) {
    $cmdLines.Add('cmake -S "' + $SrcRoot + '" -B "' + $BuildDir + '" -G "Ninja Multi-Config" -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_BORINGSSL=ON -DGGML_NATIVE=OFF -DGGML_CUDA=ON -DGGML_RPC=ON')
    $cmdLines.Add('cmake --build "' + $BuildDir + '" --config Release --target llama-omni-server --target llama-omni-cli -j')
} else {
    $cmdLines.Add('cmake -S "' + $SrcRoot + '" -B "' + $BuildDir + '" -A x64 -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_BORINGSSL=ON -DGGML_NATIVE=OFF -DGGML_CUDA=ON -DGGML_RPC=ON')
    $cmdLines.Add('cmake --build "' + $BuildDir + '" --config Release --target llama-omni-server --target llama-omni-cli -j')
}

$bat = Join-Path $BuildDir '_build_llama_omni.bat'
New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null
# ASCII content only; written as UTF-8 without BOM for cmd.exe compatibility.
[System.IO.File]::WriteAllLines($bat, $cmdLines, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Running: $bat"
& cmd.exe /c "`"$bat`""
if ($LASTEXITCODE -ne 0) { throw "llama.cpp-omni build failed with exit code $LASTEXITCODE" }

Write-Host 'Build finished. Expected binaries:'
Write-Host ('  ' + (Join-Path $BuildDir 'bin\Release\llama-omni-server.exe'))
Write-Host ('  ' + (Join-Path $BuildDir 'bin\Release\llama-omni-cli.exe'))
