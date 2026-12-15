# Methodology

## Architecture
Windows client (fio/DiskSpd) -> SMB share -> ZFS dataset `qs_bench` folder -> ARC -> single-disk vdev.
Stages: discovery -> pre-flight -> run -> telemetry -> parse -> statistics -> QA -> report -> evidence.

## Workload
Random mixed I/O, `rwmixread` 80 and 50, same block size / queue depth / jobs / runtime / ramp / working set / seed. The job files differ
only in `rwmixread` and job name (enforced by a unit test). Repetitions run A,B,A,B,A,B. fio lays out the test files before timing
starts; both scenarios share the same files. Write data is incompressible and non-dedupable so lz4/dedup cannot inflate results.
Defaults (4 KiB, 4 jobs x QD 8, 16 GiB) are a starting point; record any change in the report.

## Caches (state in every report)
| Layer | Treatment |
|---|---|
| Windows client cache | `direct=1` (no buffering); flags recorded |
| SMB client/server caching (leases/oplocks) | not disabled (would need a configuration change = needs approval) |
| ZFS ARC | not disabled. Pre-flight compares working set with ARC `c_max` (default needs >= 2x); ARC hit % in telemetry decides |
| Server OS page cache | may be used by Samba; not observable from the client |
| Physical disk | server disk MB/s telemetry; only this together with ARC-miss evidence supports any media statement |
A file larger than client RAM is not automatically larger than server ARC; the check uses server numbers.

## Statistics
Per run: IOPS, latency, throughput. Across runs: mean, median, min, max, sample stdev, CV. CV > 10% => investigate. Outliers are flagged, never deleted;
an exclusion requires written evidence. Percentiles come from the tool (fio histogram / DiskSpd table); the analyzer never recomputes or pools them.

## Interpretation rules
1 GbE is ~125 MB/s raw (~110-118 MB/s typical SMB payload). Mixed traffic uses both link directions, so aggregate MB/s above 125 is possible
only with full duplex and is flagged for review. A single disk is a plausible limit for random I/O, but that is a hypothesis until disk
telemetry and ARC hit ratios support it.

## Tool details
fio: `windowsaio`, `--output-format=json`, `lat_percentiles=1`, `percentile_list=50:90:95:99:99.9`.
DiskSpd: `-r -wN -tN -oN -dN -WN -L -Rxml -Z1M -z<seed>` plus a cache flag (`-Sr` by default; configurable, verify with `diskspd -?`).
