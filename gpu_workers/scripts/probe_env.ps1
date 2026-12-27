# Muse-v0.1 environment probe (Windows PowerShell 5.1+ / PowerShell 7+)
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts\probe_env.ps1
# Writes a UTF-8 report to reports/env-probe.txt and prints it to stdout.
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$root = Split-Path -Parent $PSScriptRoot
$outFile = Join-Path $root 'reports\env-probe.txt'
$lines = New-Object System.Collections.Generic.List[string]

function Add-Line([string]$text) {
    $lines.Add($text)
}

Add-Line ('probe_time=' + (Get-Date).ToString('yyyy-MM-dd HH:mm:ss zzz'))

$os = Get-CimInstance Win32_OperatingSystem
Add-Line ('os=' + $os.Caption + ' | version=' + $os.Version + ' | build=' + $os.BuildNumber)
Add-Line ('ram_total_gb=' + [math]::Round($os.TotalVisibleMemorySize / 1MB, 1))
Add-Line ('ram_free_gb=' + [math]::Round($os.FreePhysicalMemory / 1MB, 1))

Get-CimInstance Win32_Processor | ForEach-Object {
    Add-Line ('cpu=' + $_.Name + ' | cores=' + $_.NumberOfCores + ' | threads=' + $_.NumberOfLogicalProcessors)
}

$gpus = @(Get-CimInstance Win32_VideoController)
if ($gpus.Count -eq 0) {
    Add-Line 'gpu=none'
} else {
    foreach ($g in $gpus) {
        Add-Line ('gpu=' + $g.Name + ' | driver=' + $g.DriverVersion + ' | adapter_ram_gb=' + [math]::Round($g.AdapterRAM / 1GB, 1))
    }
}

$nv = @(Get-PnpDevice -Class Display | Where-Object { $_.FriendlyName -match 'NVIDIA|GeForce|RTX' })
if ($nv.Count -eq 0) {
    Add-Line 'nvidia_pnp_device=none'
} else {
    $nv | ForEach-Object { Add-Line ('nvidia_pnp_device=' + $_.FriendlyName + ' | status=' + $_.Status) }
}

$nvidiaSmi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($nvidiaSmi) {
    Add-Line ('nvidia_smi_path=' + $nvidiaSmi.Source)
    $smi = & $nvidiaSmi.Source 2>&1 | Out-String
    Add-Line ('nvidia_smi_begin=')
    $smi -split "`r?`n" | ForEach-Object { Add-Line ('  ' + $_) }
    Add-Line 'nvidia_smi_end='
} else {
    Add-Line 'nvidia_smi=NOT_FOUND'
}

foreach ($exe in @('python', 'py', 'conda', 'cmake', 'ninja', 'nvcc', 'ffmpeg', 'git', 'curl')) {
    $cmd = Get-Command $exe -ErrorAction SilentlyContinue
    if ($cmd) {
        Add-Line ('tool.' + $exe + '=' + $cmd.Source)
    } else {
        Add-Line ('tool.' + $exe + '=NOT_FOUND')
    }
}

foreach ($p in @(
    'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA',
    'C:\Program Files\Microsoft Visual Studio\2022',
    'C:\Program Files\Microsoft Visual Studio\18',
    'C:\Program Files (x86)\Microsoft Visual Studio\2022'
)) {
    if (Test-Path $p) { Add-Line ('exists=' + $p) } else { Add-Line ('missing=' + $p) }
}

$wsl = Get-Command wsl -ErrorAction SilentlyContinue
if ($wsl) {
    $wslList = (& wsl -l -v 2>&1 | Out-String)
    Add-Line 'wsl_begin='
    $wslList -split "`r?`n" | ForEach-Object { Add-Line ('  ' + ($_ -replace "`0", '')) }
    Add-Line 'wsl_end='
} else {
    Add-Line 'wsl=NOT_FOUND'
}

$drives = @('D:', 'C:')
foreach ($d in $drives) {
    $info = Get-PSDrive -Name $d.TrimEnd(':') -ErrorAction SilentlyContinue
    if ($info) {
        Add-Line ('disk.' + $d + '_free_gb=' + [math]::Round($info.Free / 1GB, 1) + ' | used_gb=' + [math]::Round($info.Used / 1GB, 1))
    }
}

New-Item -ItemType Directory -Force -Path (Split-Path -Parent $outFile) | Out-Null
[System.IO.File]::WriteAllLines($outFile, $lines, (New-Object System.Text.UTF8Encoding($false)))
$lines | ForEach-Object { Write-Output $_ }
