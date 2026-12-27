# Muse-v0.1 dev SSH tunnel to the user's Aliyun server (<YOUR_SERVER_IP>).
# Forwards local 127.0.0.1 ports -> server loopback services:
#   13306 -> 3306  (MySQL 5.7 / muse database)
#   16380 -> 6380  (Redis-Q)
#   16381 -> 6381  (Redis-C)
# Keeps public ports closed; passwords live only in root .env.
# Usage:  powershell -ExecutionPolicy Bypass -File infra\start_tunnel.ps1
# Restart if the tunnel dies (check with: Test-NetConnection 127.0.0.1 -Port 13306).

$ErrorActionPreference = "Stop"
$portCheck = Test-NetConnection -ComputerName 127.0.0.1 -Port 13306 -WarningAction SilentlyContinue
if ($portCheck.TcpTestSucceeded) {
    Write-Host "Tunnel already up (127.0.0.1:13306 reachable)."
    exit 0
}

$key = Join-Path $env:USERPROFILE ".ssh\id_rsa"
$args = @(
    "-f", "-N",
    "-o", "ServerAliveInterval=30",
    "-o", "ServerAliveCountMax=3",
    "-o", "ExitOnForwardFailure=yes",
    "-i", $key,
    "-L", "127.0.0.1:13306:127.0.0.1:3306",
    "-L", "127.0.0.1:16380:127.0.0.1:6380",
    "-L", "127.0.0.1:16381:127.0.0.1:6381",
    "root@<YOUR_SERVER_IP>"
)
Start-Process -FilePath "ssh" -ArgumentList $args -NoNewWindow -Wait
Start-Sleep -Seconds 2
$ok = Test-NetConnection -ComputerName 127.0.0.1 -Port 13306 -WarningAction SilentlyContinue
if ($ok.TcpTestSucceeded) { Write-Host "Tunnel up: 13306/16380/16381" } else { Write-Host "Tunnel FAILED"; exit 1 }
