<#
.SYNOPSIS
  READ-ONLY discovery of the Windows benchmark client. Changes nothing; no admin rights required.
.PARAMETER OutDir
  Directory for windows_discovery.json (created if missing).
.PARAMETER ServerAddress
  Optional ZFS/SMB server IP or name; used to pick the NIC that routes to it and to read the SMB connection.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File windows_discovery.ps1 -OutDir .\evidence\run1\discovery -ServerAddress 192.168.1.50
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][string]$OutDir,
  [string]$ServerAddress = ""
)
$ErrorActionPreference = 'Stop'
$NC = 'NOT COLLECTED'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

function Try-Get([scriptblock]$Block, $Label) {
  try { & $Block } catch { Write-Warning "$Label : $($_.Exception.Message)"; [pscustomobject]@{ status = $NC; reason = $_.Exception.Message } }
}

$cs   = Try-Get { Get-CimInstance Win32_ComputerSystem } 'ComputerSystem'
$os   = Try-Get { Get-CimInstance Win32_OperatingSystem } 'OperatingSystem'
$bios = Try-Get { Get-CimInstance Win32_BIOS } 'BIOS'
$cpu  = Try-Get { @(Get-CimInstance Win32_Processor) } 'Processor'

$sys = [ordered]@{
  hostname      = $env:COMPUTERNAME
  manufacturer  = $cs.Manufacturer
  model         = $cs.Model
  bios_version  = ($bios.SMBIOSBIOSVersion)
  os_caption    = $os.Caption
  os_version    = $os.Version
  os_build      = $os.BuildNumber
  ram_gib       = if ($cs.TotalPhysicalMemory) { [math]::Round($cs.TotalPhysicalMemory / 1GB, 2) } else { $NC }
  ram_free_gib  = if ($os.FreePhysicalMemory) { [math]::Round($os.FreePhysicalMemory / 1MB, 2) } else { $NC }
  cpu_model     = ($cpu | Select-Object -First 1).Name
  cpu_sockets   = @($cpu).Count
  cpu_cores     = ($cpu | Measure-Object NumberOfCores -Sum).Sum
  cpu_threads   = ($cpu | Measure-Object NumberOfLogicalProcessors -Sum).Sum
}

$disks = Try-Get { @(Get-CimInstance Win32_DiskDrive | ForEach-Object {
  [ordered]@{ model = $_.Model; size_gib = [math]::Round($_.Size / 1GB, 1); interface = $_.InterfaceType; firmware = $_.FirmwareRevision } }) } 'DiskDrive'

# Network: the adapter(s) that are Up; if ServerAddress given, the one routing to it.
$route = $null
if ($ServerAddress) {
  $route = Try-Get { Find-NetRoute -RemoteIPAddress $ServerAddress | Select-Object -First 1 } 'Find-NetRoute'
}
$nics = Try-Get { @(Get-NetAdapter -Physical | Where-Object Status -eq 'Up' | ForEach-Object {
  $a = $_
  $ip  = @(Get-NetIPAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue | ForEach-Object { "$($_.IPAddress)/$($_.PrefixLength)" })
  $mtu = (Get-NetIPInterface -InterfaceIndex $a.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue).NlMtu
  $sp  = (Get-NetAdapterAdvancedProperty -Name $a.Name -RegistryKeyword '*SpeedDuplex' -ErrorAction SilentlyContinue).DisplayValue
  [ordered]@{
    name = $a.Name; description = $a.InterfaceDescription; driver_version = $a.DriverVersion
    driver_date = "$($a.DriverDate)"; firmware = $NC
    link_speed = $a.LinkSpeed; link_speed_bps = [int64]$a.Speed
    full_duplex = $a.FullDuplex; speed_duplex_setting = $sp
    mtu = $mtu; ipv4 = $ip; mac_oui = ($a.MacAddress -split '-' | Select-Object -First 3) -join '-'
    routes_to_server = [bool]($route -and $route.InterfaceIndex -eq $a.ifIndex)
  } }) } 'NetAdapter'

# SMB client
$smbCfg = Try-Get { Get-SmbClientConfiguration | Select-Object EnableMultichannel, ConnectionCountPerRssNetworkInterface, DirectoryCacheLifetime, FileInfoCacheLifetime, FileNotFoundCacheLifetime, EnableBandwidthThrottling, EnableLargeMtu, RequireSecuritySignature, EnableSecuritySignature } 'SmbClientConfiguration'
$smbConn = $NC
if ($ServerAddress) {
  $smbConn = Try-Get { @(Get-SmbConnection | Where-Object { $_.ServerName -like "*$ServerAddress*" } | Select-Object ServerName, ShareName, Dialect, Encrypted, Signed, NumOpens) } 'SmbConnection'
} else {
  $smbConn = Try-Get { @(Get-SmbConnection | Select-Object ServerName, ShareName, Dialect, Encrypted, Signed, NumOpens) } 'SmbConnection'
}
$smbMc = Try-Get { @(Get-SmbMultichannelConnection -ErrorAction Stop | Select-Object ServerName, ClientIpAddress, ServerIpAddress, ClientRssCapable) } 'SmbMultichannel'

# Tools present on PATH
function Tool-Info($n) { $c = Get-Command $n -ErrorAction SilentlyContinue; if ($c) { $c.Source } else { 'NOT INSTALLED' } }
$tools = [ordered]@{ fio = Tool-Info 'fio'; diskspd = Tool-Info 'diskspd'; python = Tool-Info 'python'; iperf3 = Tool-Info 'iperf3'; ssh = Tool-Info 'ssh' }

$out = [ordered]@{
  collected_local = (Get-Date).ToString('o')
  script = 'windows_discovery.ps1'
  system = $sys
  disks = $disks
  network_adapters = $nics
  smb_client_configuration = $smbCfg
  smb_connections = $smbConn
  smb_multichannel = $smbMc
  tools = $tools
  note = "Fields that could not be read are marked '$NC'; nothing is estimated."
}
$path = Join-Path $OutDir 'windows_discovery.json'
$out | ConvertTo-Json -Depth 6 | Set-Content -Path $path -Encoding UTF8
Write-Host "Wrote $path"
