<#
.SYNOPSIS
  Validates the client-to-server network path (read-only; no admin rights, no configuration changes).
.DESCRIPTION
  Collects: negotiated link speed/duplex of the NIC routing to the server, MTU, DF-ping MTU probe,
  ping loss/latency, TCP 445 reachability, SMB dialect of an existing connection, NIC error/discard counters,
  and (optional) an iperf3 TCP test if -IperfServer is given and iperf3 is already installed and
  listening on the server (iperf3 -s is started by the infrastructure owner; this script never starts it remotely).
.PARAMETER ServerAddress  Server IP or hostname (required).
.PARAMETER OutDir         Output directory for network_validation.json.
.PARAMETER IperfServer    Run iperf3 against ServerAddress (needs iperf3 on PATH and a server listening).
.PARAMETER IperfSeconds   iperf3 duration (default 15).
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File network_validation.ps1 -ServerAddress 192.168.1.50 -OutDir .\evidence\run1\discovery
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][string]$ServerAddress,
  [Parameter(Mandatory = $true)][string]$OutDir,
  [switch]$IperfServer,
  [int]$IperfSeconds = 15
)
$ErrorActionPreference = 'Stop'
$NV = 'NOT VERIFIED'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$r = [ordered]@{ collected_local = (Get-Date).ToString('o'); server = $ServerAddress }

# Route / NIC
try {
  $route = Find-NetRoute -RemoteIPAddress $ServerAddress | Select-Object -First 1
  $nic = Get-NetAdapter -InterfaceIndex $route.InterfaceIndex
  $r.nic = [ordered]@{
    name = $nic.Name; description = $nic.InterfaceDescription; link_speed = $nic.LinkSpeed
    link_speed_mbps = [int]([int64]$nic.Speed / 1e6); full_duplex = $nic.FullDuplex
    mtu = (Get-NetIPInterface -InterfaceIndex $nic.ifIndex -AddressFamily IPv4).NlMtu
    local_ip = $route.IPAddress
  }
  $st0 = Get-NetAdapterStatistics -Name $nic.Name
  $r.nic_errors_before = [ordered]@{ rx_errors = $st0.ReceivedPacketErrors; rx_discards = $st0.ReceivedDiscardedPackets; tx_errors = $st0.OutboundPacketErrors; tx_discards = $st0.OutboundDiscardedPackets }
} catch { $r.nic = $NV; $r.nic_error = $_.Exception.Message }

# TCP 445
try { $t = Test-NetConnection -ComputerName $ServerAddress -Port 445 -WarningAction SilentlyContinue; $r.tcp445_open = [bool]$t.TcpTestSucceeded } catch { $r.tcp445_open = $NV }

# Ping latency and loss (50 probes)
try {
  $p = Test-Connection -ComputerName $ServerAddress -Count 50 -ErrorAction SilentlyContinue
  $lat = @($p | ForEach-Object { if ($_.PSObject.Properties['ResponseTime']) { $_.ResponseTime } else { $_.Latency } })
  $r.ping = [ordered]@{ sent = 50; received = $lat.Count; loss_pct = [math]::Round(100 * (50 - $lat.Count) / 50, 1)
    avg_ms = if ($lat.Count) { [math]::Round(($lat | Measure-Object -Average).Average, 3) } else { $NV }
    max_ms = if ($lat.Count) { ($lat | Measure-Object -Maximum).Maximum } else { $NV } }
} catch { $r.ping = $NV }

# Path MTU probe with DF bit: largest payload that passes (1472 => MTU 1500, 8972 => MTU 9000)
try {
  $best = 0
  foreach ($size in 1472, 1400, 1200, 8972) {
    $out = & ping.exe -n 1 -f -l $size -w 1500 $ServerAddress 2>&1 | Out-String
    if ($out -match 'TTL=' -and $out -notmatch 'needs to be fragmented') { if ($size -gt $best) { $best = $size } }
  }
  $r.path_mtu_probe = [ordered]@{ largest_df_payload_bytes = $best; implied_mtu = if ($best) { $best + 28 } else { $NV } }
} catch { $r.path_mtu_probe = $NV }

# SMB dialect (needs an existing connection, i.e. the share must already be mapped/accessed)
try {
  $c = @(Get-SmbConnection | Where-Object { $_.ServerName -like "*$ServerAddress*" })
  $r.smb_connections = if ($c.Count) { @($c | Select-Object ServerName, ShareName, Dialect, Encrypted, Signed) } else { "$NV (no active SMB connection; map or open the share first)" }
} catch { $r.smb_connections = $NV }

# Optional iperf3 (client sends to server, then reverse)
if ($IperfServer) {
  if (-not (Get-Command iperf3 -ErrorAction SilentlyContinue)) { $r.iperf3 = "$NV (iperf3 not on PATH)" }
  else {
    try {
      $fwd = & iperf3 -c $ServerAddress -t $IperfSeconds -J | Out-String | ConvertFrom-Json
      $rev = & iperf3 -c $ServerAddress -t $IperfSeconds -R -J | Out-String | ConvertFrom-Json
      $r.iperf3 = [ordered]@{
        client_to_server_mbps = [math]::Round($fwd.end.sum_sent.bits_per_second / 1e6, 1)
        server_to_client_mbps = [math]::Round($rev.end.sum_received.bits_per_second / 1e6, 1)
        retransmits_c2s = $fwd.end.sum_sent.retransmits }
    } catch { $r.iperf3 = "$NV ($($_.Exception.Message))" }
  }
} else { $r.iperf3 = "$NV (not requested; pass -IperfServer with iperf3 listening on the server)" }

try {
  $st1 = Get-NetAdapterStatistics -Name $nic.Name
  $r.nic_errors_after = [ordered]@{ rx_errors = $st1.ReceivedPacketErrors; rx_discards = $st1.ReceivedDiscardedPackets; tx_errors = $st1.OutboundPacketErrors; tx_discards = $st1.OutboundDiscardedPackets }
} catch {}

$path = Join-Path $OutDir 'network_validation.json'
$r | ConvertTo-Json -Depth 6 | Set-Content -Path $path -Encoding UTF8
Write-Host "Wrote $path"
