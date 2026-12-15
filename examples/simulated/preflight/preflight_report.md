# Pre-flight report

**Overall: PASS WITH WARNINGS**

| # | Check | Status | Detail |
|---|---|---|---|
| 1 | Client and server identity | **PASS** | client=SIMULATED-LAPTOP; server=SIMULATED-ZFS |
| 2 | Single physical data disk, no RAID/mirror | **PASS** | pool tank: exactly one data vdev sda, no mirror/raidz/log/cache/special. Confirm the vdev maps to ONE physical disk (not a hardware-RAID LUN) - see disk model below. |
| 3 | ZFS pool health | **PASS** | state=ONLINE; errors=No known data errors |
| 4 | Pool/dataset configuration captured | **PASS** | ashift=12; recordsize=128K; compression=lz4; dedup=off; sync=standard; atime=off; missing=[] |
| 5 | SMB connectivity and dialect | **PASS** | dialect=3.1.1; tcp445=True; required>=3.0 |
| 6 | Negotiated 1000 Mb/s link | **PASS** | client=1000 Mb/s; server=1000 Mb/s; duplex client_full=True, server=Full |
| 7 | Free capacity for test files | **NOT VERIFIED** | share path not reachable from this host or not supplied |
| 8 | Client/server baseline (load, NIC errors, loss) | **PASS** | server load1=0.05 |
| 9 | Infrastructure-owner authorization | **PASS** | authorized_by=SYNTHETIC-EXAMPLE; ref= |
| 10 | Dedicated, non-production benchmark location | **PASS** | subdir=qs_bench; runner refuses any existing directory lacking its marker file |
| 11 | Working set vs ZFS ARC | **WARN** | ARC max=8.0 GiB; server RAM=16.0 GiB; client RAM=16 GiB; working set=1 GiB. Working set < 2.0x ARC max: reads may be served from ARC; results are application-visible SMB performance, NOT physical-disk performance. |
| 12 | Physical disk identity | **PASS** | model=SYNTH-DISK-1TB; firmware=0001; lsblk=['sda  SYNTH-DISK-1TB   931G    1 sata disk 0001'] |
