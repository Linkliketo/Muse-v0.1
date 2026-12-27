# Generate Chinese speech WAV samples with Windows SAPI (Microsoft Huihui Desktop) for M1 ASR smoke tests.
# Text is embedded as base64 UTF-8 so this script stays ASCII-only for Windows PowerShell 5.1.
# Writes to gpu_workers/tmp/m1_samples (gitignored).
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$outDir = Join-Path $root 'tmp\m1_samples'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voices = $synth.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }
$zhVoice = $voices | Where-Object { $_ -match 'Huihui|Yaoyao|Kangkang' } | Select-Object -First 1
if ($zhVoice) {
    $synth.SelectVoice($zhVoice)
} else {
    Write-Warning 'No Chinese SAPI voice found; falling back to default voice (smoke test may fail).'
}
$synth.Rate = 0

function Decode-B64Utf8([string]$b64) {
    return [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($b64))
}

$cases = @(
    @{ name = 'consent_ok.wav'; b64 = '5oiR5ZCM5oSP5L2/55So5oiR55qE5aOw6Z+z6L+b6KGM56eR56CU6aKE6KeI77yM5o6I5p2D57yW5Y+35pivIDQgOCAyIDcg44CC' },
    @{ name = 'consent_wrong_digits.wav'; b64 = '5oiR5ZCM5oSP5L2/55So5oiR55qE5aOw6Z+z6L+b6KGM56eR56CU6aKE6KeI77yM5o6I5p2D57yW5Y+35pivIDkgMSA1IDMg44CC' },
    @{ name = 'consent_no_digits.wav'; b64 = '5oiR5ZCM5oSP5L2/55So5oiR55qE5aOw6Z+z6L+b6KGM56eR56CU6aKE6KeI44CC' }
)
foreach ($c in $cases) {
    $path = Join-Path $outDir $c.name
    $text = Decode-B64Utf8 $c.b64
    $synth.SetOutputToWaveFile($path)
    $synth.Speak($text)
    Write-Host ("generated: " + $path)
}
$synth.Dispose()
