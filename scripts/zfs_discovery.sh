#!/bin/sh
# zfs_discovery.sh - READ-ONLY discovery of a ZFS/SMB server. Changes nothing.
# Usage: sh zfs_discovery.sh [-p POOL] [-d DATASET] [-i NIC] [-o OUTFILE]
# Run on the server (or: ssh user@server sh -s -- -p tank < zfs_discovery.sh > zfs_discovery.txt).
# Works without root where possible; commands that need root print "NOT COLLECTED" instead.
# Output format: sections "### name" followed by "$ command" and its output. Parsed by discovery_parser.py.

POOL=""; DS=""; NIC=""; OUT=""
while getopts "p:d:i:o:h" o; do
  case $o in
    p) POOL=$OPTARG;; d) DS=$OPTARG;; i) NIC=$OPTARG;; o) OUT=$OPTARG;;
    *) sed -n '2,5p' "$0"; exit 2;;
  esac
done
[ -n "$OUT" ] && exec >"$OUT"

sec() { printf '\n### %s\n' "$1"; }
run() { # run CMD... ; prints the command and output, or NOT COLLECTED
  printf '$ %s\n' "$*"
  if command -v "$1" >/dev/null 2>&1; then
    "$@" 2>&1 || printf 'NOT COLLECTED (exit %s)\n' "$?"
  else
    printf 'NOT COLLECTED (%s not installed)\n' "$1"
  fi
}

sec meta
printf 'collected_utc=%s\nuser=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(id -un)"
sec identity
run hostname
run uname -a
[ -r /etc/os-release ] && { echo '$ cat /etc/os-release'; cat /etc/os-release; }
sec hardware
for f in sys_vendor product_name product_version bios_version; do
  [ -r /sys/class/dmi/id/$f ] && printf 'dmi.%s=%s\n' "$f" "$(cat /sys/class/dmi/id/$f)" || printf 'dmi.%s=NOT COLLECTED\n' "$f"
done
run lscpu
echo '$ grep -E "MemTotal|MemAvailable" /proc/meminfo'; grep -E 'MemTotal|MemAvailable' /proc/meminfo
sec block_devices
run lsblk -d -o NAME,MODEL,SIZE,ROTA,TRAN,TYPE,REV
for d in $(lsblk -dn -o NAME,TYPE 2>/dev/null | awk '$2=="disk"{print $1}'); do
  printf '$ smartctl -i /dev/%s\n' "$d"
  if command -v smartctl >/dev/null 2>&1; then smartctl -i "/dev/$d" 2>&1 || echo "NOT COLLECTED (needs root?)"; else echo "NOT COLLECTED (smartctl not installed)"; fi
done
sec zfs_version
run zfs version
[ -r /sys/module/zfs/version ] && { echo '$ cat /sys/module/zfs/version'; cat /sys/module/zfs/version; }
sec zpool_list
run zpool list -v
sec zpool_status
run zpool status -v
if [ -n "$POOL" ]; then
  sec zpool_get
  run zpool get -H all "$POOL"
fi
sec zfs_datasets
run zfs list -o name,used,avail,refer,mountpoint
if [ -n "$DS" ]; then
  sec zfs_get
  printf '$ zfs get -H -o property,value all %s\n' "$DS"
  zfs get -H -o property,value all "$DS" 2>&1 || echo "NOT COLLECTED"
fi
sec arcstats
if [ -r /proc/spl/kstat/zfs/arcstats ]; then
  echo '$ cat /proc/spl/kstat/zfs/arcstats'; cat /proc/spl/kstat/zfs/arcstats
else echo 'NOT COLLECTED (arcstats not readable)'; fi
[ -r /sys/module/zfs/parameters/zfs_arc_max ] && printf 'zfs_arc_max=%s\n' "$(cat /sys/module/zfs/parameters/zfs_arc_max)"
sec network
run ip -o addr show
run ip -o link show
if [ -z "$NIC" ]; then NIC=$(ip route get 1.1.1.1 2>/dev/null | sed -n 's/.* dev \([^ ]*\).*/\1/p'); fi
if [ -z "$NIC" ]; then NIC=$(ip -o -4 route show default 2>/dev/null | sed -n 's/.* dev \([^ ]*\).*/\1/p' | head -n1); fi
if [ -z "$NIC" ]; then NIC=$(ip -o -4 addr show 2>/dev/null | awk '$2!="lo" && $2!~/^(docker|br-|veth)/ {print $2; exit}'); fi
printf 'nic=%s\n' "$NIC"
if [ -n "$NIC" ]; then
  run ethtool "$NIC"
  run ethtool -i "$NIC"
  run ethtool -S "$NIC"
  [ -r /sys/class/net/$NIC/mtu ] && printf 'mtu=%s\n' "$(cat /sys/class/net/$NIC/mtu)"
  [ -r /sys/class/net/$NIC/speed ] && printf 'sysfs_speed=%s\n' "$(cat /sys/class/net/$NIC/speed)"
  [ -r /sys/class/net/$NIC/duplex ] && printf 'sysfs_duplex=%s\n' "$(cat /sys/class/net/$NIC/duplex)"
  for c in rx_errors rx_dropped tx_errors tx_dropped; do
    [ -r /sys/class/net/$NIC/statistics/$c ] && printf 'stat.%s=%s\n' "$c" "$(cat /sys/class/net/$NIC/statistics/$c)"
  done
fi
sec smb
run smbd -V
run testparm -s
run smbstatus -b
sec baseline
echo '$ cat /proc/loadavg'; cat /proc/loadavg
run nproc
run df -hP
echo; echo '### end'
