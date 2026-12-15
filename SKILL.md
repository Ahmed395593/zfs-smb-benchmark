---
name: zfs-smb-benchmark
description: Orchestrates a safe, reproducible random-I/O benchmark of a physical single-disk ZFS server shared over SMB/CIFS to a Windows client on 1 Gbps Ethernet (80/20 and 50/50 read/write, fio or DiskSpd). Covers read-only discovery, pre-flight gates, runs, telemetry, statistics, QA, Excel performance sheet, technical report and bid response. Use when asked to benchmark, baseline or report ZFS/SMB storage performance, IOPS, latency or throughput.
compatibility: Orchestration runs on the Windows client (Windows 10/11, Python 3.9+, openpyxl for reports, fio or Microsoft DiskSpd on PATH). Server discovery needs a POSIX shell on the ZFS host. Analysis and reporting also run offline on any OS.
metadata:
  version: "1.0"
---

# ZFS-over-SMB benchmark

Topology: `Physical Windows Laptop -> 1 Gbps Ethernet -> ZFS Server -> Single Physical Disk`.
All I/O is generated on the Windows client against a dedicated folder on the SMB share. Results are
**application-visible SMB performance**, never "physical disk performance" (client cache, SMB server cache and ZFS ARC
sit in the path).

Paths below are relative to this skill directory. `$EV` = evidence directory, e.g. `evidence/<YYYYMMDD-site>`.

## Hard rules (never relax without explicit owner approval)
1. Get written infrastructure-owner authorization first; record it in `config/benchmark_config.json` (`authorization.*`). Do not set these flags on the user's behalf.
2. Never benchmark raw devices, never write outside the `qs_bench*` folder, never overwrite existing data, never fill the share (the runner enforces free-space limits).
3. Never change ZFS/SMB/OS/network settings or install software without asking. Discovery scripts are read-only.
4. Never invent hardware specs or measurements. Unknown = `NOT COLLECTED` / `NOT VERIFIED`. No physical access => results are `SIMULATED` and labelled so everywhere.
5. Never put credentials in logs, configs or commands (key-based SSH, already-mapped drive). Logs are redacted anyway.
6. Do not claim a bottleneck cause without telemetry evidence; separate measured facts from hypotheses.
7. Cleanup is explicit (`cleanup --confirm-delete`) and only deletes `qs_bench.*.dat` inside a marker-protected folder.

## Required inputs (ask the user if missing)
Server address, mapped share path (`base_path`: a folder on the share, not the root), ZFS pool/dataset/NIC names, key-based SSH login to the server, who authorized the test, approved time budget, tool availability (fio preferred; DiskSpd alternative; CrystalDiskMark only as a supplementary sanity check, never for mixed-latency analysis).

## Workflow
1. **Configure**: edit `config/benchmark_config.json` (`target.*`). Defaults: 4 KiB, QD 8 x 4 jobs, 120 s + 15 s ramp, 16 GiB working set, 3 repetitions, direct I/O. Identical for both scenarios.
2. **Discover** (read-only, into `$EV/discovery/`):
   - `powershell -ExecutionPolicy Bypass -File scripts/windows_discovery.ps1 -OutDir $EV/discovery -ServerAddress <ip>`
   - `ssh user@server sh -s -- -p <pool> -d <dataset> -i <nic> < scripts/zfs_discovery.sh > $EV/discovery/zfs_discovery.txt`
   - Open the share once, then `powershell -ExecutionPolicy Bypass -File scripts/network_validation.ps1 -ServerAddress <ip> -OutDir $EV/discovery` (add `-IperfServer` only if the owner started `iperf3 -s`).
3. **Pre-flight**: `python scripts/preflight.py --config <cfg> --evidence-dir $EV`. Stop on FAIL (not single-disk, pool not ONLINE, link != 1000 Mb/s, no authorization, insufficient space). Show the user PASS/FAIL/WARN/NOT VERIFIED per check and explain the cache check (working set vs ARC).
4. **Plan, then run**: `python scripts/benchmark_runner.py plan --config <cfg> --evidence-dir $EV` (show the commands), then, after the user confirms, `... run --config <cfg> --evidence-dir $EV --authorized`. Repetitions interleave A/B; raw output, telemetry, timestamps and exit codes are preserved; failed runs are recorded, not dropped. Do a 20 s smoke run first.
5. **Analyze**: `python scripts/results_analyzer.py --evidence-dir $EV` (statistics + QA: read/write ratio, units, completeness, CV, line-rate plausibility). Investigate every WARN/FAIL; never silently exclude a run.
6. **Report**: `python scripts/report_generator.py --evidence-dir $EV --customer "<name>" [--due-date YYYY-MM-DD]` -> Excel sheet, technical report, bid response.  The bid due date defaults to Tuesday 15 December 2026 (`--due-date`).
7. **Cleanup** only when the user agrees: `python scripts/benchmark_runner.py cleanup --config <cfg> --confirm-delete`.
8. Finish with a summary: what ran, what passed, what remains unverified, what needs physical access.

Results from a manual run or synthetic fixtures: `benchmark_runner.py ingest --raw-dir <dir> --mode REAL|SIMULATED --evidence-dir $EV`.

## Tool selection
fio (primary: `windowsaio`, JSON with percentiles) -> DiskSpd (`workload.tool = "diskspd"`, XML output; its parser follows the documented schema and must be validated on first real use) -> CrystalDiskMark (cross-check only). Verify `fio --version` / `diskspd -?` and that a short run yields percentiles before the full campaign.

## Metrics and units
Read/write/aggregate IOPS (aggregate = sum), avg/p50/p95/p99 latency (ms, as reported by the tool, never invented), throughput as decimal MB/s and MiB/s. Over repetitions: mean, median, min, max, sample stdev, CV%. Latency statistics are of per-run values, not pooled percentiles.

## References
- `references/methodology.md` - design, cache analysis, interpretation rules
- `references/safety.md` - safeguards and authorization
- `references/troubleshooting.md` - common failures
- `references/installation.md` - installation and execution guide
- `references/trial_run_checklist.md` - what a physical trial run needs
- Templates: `assets/technical_report.md`, `assets/bid_response.md`; schema: `assets/results_schema.json`; synthetic example: `examples/simulated/`
- Offline self-test (synthetic only): `python -m unittest discover -s tests`
