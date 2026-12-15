# ZFS-over-SMB Baseline Performance Report

> **SIMULATED / PIPELINE VALIDATION ONLY - NOT A MEASUREMENT OF ANY PHYSICAL SYSTEM**

**Run ID:** simulated  |  **Evidence mode:** SIMULATED  |  **Tool:** fio   |  **QA status:** PASS

## 1. Objective and scope
Baseline random-I/O performance of a physical ZFS server (single physical data disk) shared over CIFS/SMB to a physical
Windows laptop across 1 Gbps Ethernet, for 80/20 and 50/50 read/write mixes.

```
Physical Windows Laptop -> 1 Gbps Ethernet -> ZFS Server -> Single Physical Disk
```

**Measurement scope:** Application-visible SMB performance from the Windows client. Physical-media performance is NOT claimed: ZFS ARC, SMB/client caching and network limits are in the path.

## 2. Pre-flight
- [PASS] Client and server identity: client=SIMULATED-LAPTOP; server=SIMULATED-ZFS
- [PASS] Single physical data disk, no RAID/mirror: pool tank: exactly one data vdev sda, no mirror/raidz/log/cache/special. Confirm the vdev maps to ONE physical disk (not a hardware-RAID LUN) - see disk model below.
- [PASS] ZFS pool health: state=ONLINE; errors=No known data errors
- [PASS] Pool/dataset configuration captured: ashift=12; recordsize=128K; compression=lz4; dedup=off; sync=standard; atime=off; missing=[]
- [PASS] SMB connectivity and dialect: dialect=3.1.1; tcp445=True; required>=3.0
- [PASS] Negotiated 1000 Mb/s link: client=1000 Mb/s; server=1000 Mb/s; duplex client_full=True, server=Full
- [NOT VERIFIED] Free capacity for test files: share path not reachable from this host or not supplied
- [PASS] Client/server baseline (load, NIC errors, loss): server load1=0.05
- [PASS] Infrastructure-owner authorization: authorized_by=SYNTHETIC-EXAMPLE; ref=
- [PASS] Dedicated, non-production benchmark location: subdir=qs_bench; runner refuses any existing directory lacking its marker file
- [WARN] Working set vs ZFS ARC: ARC max=8.0 GiB; server RAM=16.0 GiB; client RAM=16 GiB; working set=1 GiB. Working set < 2.0x ARC max: reads may be served from ARC; results are application-visible SMB performance, NOT physical-disk performance.
- [PASS] Physical disk identity: model=SYNTH-DISK-1TB; firmware=0001; lsblk=['sda  SYNTH-DISK-1TB   931G    1 sata disk 0001']

## 3. Benchmark configuration
- tool: fio
- ioengine: windowsaio
- block_size: 4k
- queue_depth: 8
- numjobs: 4
- runtime_s: 120
- ramp_s: 15
- working_set_gib: 1
- repetitions: 3
- direct: 1
- randseed: 12345
- diskspd_cache_flag: -Sr
- fio_path: fio
- diskspd_path: diskspd

Full command lines, job files and raw output are preserved in the evidence directory (`raw/`, `config_used.json`).

## 4. Results
| Metric | 50/50 read/write (mean ± sd, n) | 80/20 read/write (mean ± sd, n) |
|---|---|---|
| Read IOPS | 1578 ± 25 (n=3) | 2563 ± 68 (n=3) |
| Write IOPS | 1578 ± 25 (n=3) | 641 ± 17 (n=3) |
| Aggregate IOPS | 3155 ± 50 (n=3) | 3204 ± 85 (n=3) |
| Average read latency (ms) | 2.077 ± 0.063 (n=3) | 2.017 ± 0.018 (n=3) |
| Average write latency (ms) | 3.431 ± 0.029 (n=3) | 3.383 ± 0.064 (n=3) |
| Read median latency (ms) | 1.870 ± 0.056 (n=3) | 1.815 ± 0.017 (n=3) |
| Write median latency (ms) | 3.088 ± 0.026 (n=3) | 3.044 ± 0.058 (n=3) |
| Read p95 latency (ms) | 4.155 ± 0.125 (n=3) | 4.034 ± 0.037 (n=3) |
| Write p95 latency (ms) | 6.862 ± 0.058 (n=3) | 6.765 ± 0.128 (n=3) |
| Read p99 latency (ms) | 7.271 ± 0.219 (n=3) | 7.059 ± 0.065 (n=3) |
| Write p99 latency (ms) | 12.008 ± 0.102 (n=3) | 11.839 ± 0.225 (n=3) |
| Read throughput (MB/s, decimal) | 6.46 ± 0.10 (n=3) | 10.50 ± 0.28 (n=3) |
| Write throughput (MB/s, decimal) | 6.46 ± 0.10 (n=3) | 2.62 ± 0.07 (n=3) |
| Aggregate throughput (MB/s, decimal) | 12.92 ± 0.20 (n=3) | 13.12 ± 0.35 (n=3) |
| Read throughput (MiB/s) | 6.16 ± 0.10 (n=3) | 10.01 ± 0.27 (n=3) |
| Write throughput (MiB/s) | 6.16 ± 0.10 (n=3) | 2.50 ± 0.07 (n=3) |
| Aggregate throughput (MiB/s) | 12.32 ± 0.20 (n=3) | 12.51 ± 0.33 (n=3) |

Latency rows are statistics of per-run values reported by the tool, not pooled percentiles. Aggregate IOPS = read + write.
Throughput is decimal MB/s (1e6 B/s) and MiB/s (2^20 B/s) as labelled.

## 5. Engineering observations
- Measured: mean aggregate IOPS 3204 (80/20) vs 3155 (50/50); ratio 50/50 : 80/20 = 0.98.
- Measured: mean read latency 2.017 ms (80/20) vs 2.077 ms (50/50).
- Measured: mean write latency 3.383 ms (80/20) vs 3.431 ms (50/50).
- Measured: read p99 latency (mean of per-run p99) 7.059 ms vs 7.271 ms.
- Measured: write p99 latency (mean of per-run p99) 11.839 ms vs 12.008 ms.
- Measured: 50/50 read/write aggregate throughput 12.9 MB/s = 10% of 1 GbE raw line rate (125 MB/s).
- Measured: 50/50 read/write aggregate IOPS CV across 3 runs = 1.58%.
- Measured: 80/20 read/write aggregate throughput 13.1 MB/s = 10% of 1 GbE raw line rate (125 MB/s).
- Measured: 80/20 read/write aggregate IOPS CV across 3 runs = 2.67%.
- Not established by this data: the cause of any limit (network, disk, CPU, queueing, cache). Cross-check telemetry (ARC hit %, disk MB/s, NIC Mb/s, CPU) before asserting a bottleneck.

## 6. Limitations
- Application-visible SMB performance only; physical-disk performance is not claimed.
- Client caching, SMB server caching and ZFS ARC may contribute; see pre-flight check 11 and telemetry (ARC hit %).
- One client, one link, one block size/queue depth.

## 7. Evidence
See `manifest.json`, `raw/`, `telemetry/`, `discovery/`, `preflight/`, `results/results.json`, `results/qa_report.md`.
