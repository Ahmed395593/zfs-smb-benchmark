#!/usr/bin/env python3
"""Creates SYNTHETIC fixtures (fio JSON, DiskSpd XML, discovery output) for offline pipeline validation.

EVERYTHING produced here is fictional. Numbers are drawn from a seeded RNG and describe no real hardware.
Usage: make_synthetic_fixtures.py OUTDIR
"""
import json
import random
import sys
from pathlib import Path

ZFS_TXT = """
### meta
collected_utc=2026-01-01T00:00:00Z
user=SYNTHETIC
### identity
$ hostname
SIMULATED-ZFS
$ uname -a
Linux SIMULATED-ZFS 0.0.0-synthetic #1 SMP x86_64 GNU/Linux
$ cat /etc/os-release
PRETTY_NAME="Synthetic Linux 0"
### hardware
dmi.sys_vendor=SYNTHETIC-VENDOR
dmi.product_name=SYNTHETIC-SERVER
dmi.product_version=NOT COLLECTED
dmi.bios_version=NOT COLLECTED
$ lscpu
CPU(s):                          8
Model name:                      Synthetic CPU @ 0.0GHz
Thread(s) per core:              2
Core(s) per socket:              4
Socket(s):                       1
$ grep -E "MemTotal|MemAvailable" /proc/meminfo
MemTotal:       16777216 kB
MemAvailable:   15728640 kB
### block_devices
$ lsblk -d -o NAME,MODEL,SIZE,ROTA,TRAN,TYPE,REV
NAME MODEL            SIZE ROTA TRAN TYPE REV
sda  SYNTH-DISK-1TB   931G    1 sata disk 0001
$ smartctl -i /dev/sda
Device Model:     SYNTH-DISK-1TB
Firmware Version: 0001
User Capacity:    1,000,204,886,016 bytes [1.00 TB]
### zfs_version
$ zfs version
zfs-2.2.0-synthetic
zfs-kmod-2.2.0-synthetic
### zpool_status
$ zpool status -v
  pool: tank
 state: ONLINE
config:

	NAME        STATE     READ WRITE CKSUM
	tank        ONLINE       0     0     0
	  sda       ONLINE       0     0     0

errors: No known data errors
### zpool_get
$ zpool get -H all tank
tank	ashift	12	local
tank	size	928G	-
tank	free	900G	-
tank	health	ONLINE	-
### zfs_get
$ zfs get -H -o property,value all tank/bench
recordsize	128K
compression	lz4
dedup	off
atime	off
sync	standard
primarycache	all
### arcstats
$ cat /proc/spl/kstat/zfs/arcstats
13 1 0x01 123 33456 1 2
name                            type data
hits                            4    1000000
misses                          4    50000
size                            4    2147483648
c                               4    4294967296
c_max                           4    8589934592
### network
$ ip -o addr show
nic=eth0
$ ethtool eth0
Settings for eth0:
	Speed: 1000Mb/s
	Duplex: Full
	Link detected: yes
$ ethtool -i eth0
driver: synth
version: 1.0
firmware-version: NOT COLLECTED
mtu=1500
stat.rx_errors=0
stat.tx_errors=0
### smb
$ smbd -V
Version 4.0.0-synthetic
### baseline
$ cat /proc/loadavg
0.05 0.03 0.01 1/200 1234
### end
"""


def fio_json(rng, read_pct, bs=4096, runtime_s=120):
    total = 3200.0 * (1 + rng.uniform(-0.03, 0.03))
    out = {"fio version": "fio-SYNTHETIC", "jobs": [{"jobname": "synthetic", "job_runtime": runtime_s * 1000}]}
    job = out["jobs"][0]
    for d, share in (("read", read_pct / 100), ("write", 1 - read_pct / 100)):
        iops = total * share
        mean_ns = (2.1e6 if d == "read" else 3.4e6) * (1 + rng.uniform(-0.05, 0.05))
        job[d] = {"total_ios": int(iops * runtime_s), "iops": iops, "bw_bytes": iops * bs, "bw": iops * bs / 1024,
                  "runtime": runtime_s * 1000,
                  "lat_ns": {"mean": mean_ns, "percentile": {"50.000000": mean_ns * 0.9, "90.000000": mean_ns * 1.6,
                                                              "95.000000": mean_ns * 2.0, "99.000000": mean_ns * 3.5,
                                                              "99.900000": mean_ns * 8}},
                  "clat_ns": {"mean": mean_ns * 0.95}}
    return out


def diskspd_xml():
    return """<Results><System/><Profile/><TimeSpan><TestTimeSeconds>60.00</TestTimeSeconds>
<Thread><Target><Path>x</Path><ReadBytes>102400000</ReadBytes><ReadCount>25000</ReadCount>
<WriteBytes>40960000</WriteBytes><WriteCount>10000</WriteCount></Target></Thread>
<Latency><AverageReadMilliseconds>2.5</AverageReadMilliseconds><AverageWriteMilliseconds>4.0</AverageWriteMilliseconds>
<Bucket><Percentile>50</Percentile><ReadMilliseconds>2.0</ReadMilliseconds><WriteMilliseconds>3.0</WriteMilliseconds></Bucket>
<Bucket><Percentile>95</Percentile><ReadMilliseconds>6.0</ReadMilliseconds><WriteMilliseconds>9.0</WriteMilliseconds></Bucket>
<Bucket><Percentile>99</Percentile><ReadMilliseconds>12.0</ReadMilliseconds><WriteMilliseconds>20.0</WriteMilliseconds></Bucket>
</Latency></TimeSpan></Results>"""


def main(out):
    out = Path(out)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    (out / "discovery").mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)
    for rep in (1, 2, 3):
        for sk, pct in (("80_20", 80), ("50_50", 50)):
            (out / "raw" / f"{sk}_run{rep}.json").write_text(
                "fio: synthetic warning line before JSON\n" + json.dumps(fio_json(rng, pct)), encoding="utf-8")
    (out / "discovery" / "zfs_discovery.txt").write_text(ZFS_TXT, encoding="utf-8")
    (out / "discovery" / "windows_discovery.json").write_text(json.dumps({
        "system": {"hostname": "SIMULATED-LAPTOP", "manufacturer": "SYNTHETIC", "model": "SYNTHETIC-LAPTOP",
                   "os_caption": "Synthetic Windows", "os_version": "0.0", "os_build": "0", "ram_gib": 16,
                   "cpu_model": "Synthetic CPU", "cpu_cores": 4, "cpu_threads": 8},
        "disks": [{"model": "SYNTH-NVME"}], "network_adapters": [{"name": "Ethernet", "link_speed": "1 Gbps"}],
        "smb_connections": [{"ServerName": "synthetic", "Dialect": "3.1.1"}]}), encoding="utf-8")
    (out / "discovery" / "network_validation.json").write_text(json.dumps({
        "nic": {"link_speed_mbps": 1000, "full_duplex": True, "mtu": 1500}, "tcp445_open": True,
        "ping": {"loss_pct": 0}, "smb_connections": [{"ServerName": "synthetic", "Dialect": "3.1.1"}]}), encoding="utf-8")
    (out / "diskspd_sample.xml").write_text(diskspd_xml(), encoding="utf-8")
    print(f"synthetic fixtures written to {out}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
