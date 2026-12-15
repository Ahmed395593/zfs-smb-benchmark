# Technical Bid Response - ZFS-over-SMB Baseline Performance Benchmark

**Prepared for:** [CUSTOMER]  |  **Date prepared:** 13 December 2026  |  **Requested due date:** Tuesday 15 December 2026

## 1. Understanding of the objective
You require a measured baseline of a physical ZFS server with a single data disk, accessed over SMB from a physical Windows
laptop on 1 Gbps Ethernet: read, write and aggregate IOPS, read/write latency (average, p95, p99 where the tool reports
them) and throughput for 80/20 and 50/50 random read/write mixes, with the server, client, storage, filesystem and network
specifications documented.

## 2. Proposed methodology
- I/O is generated on the Windows client against a dedicated directory on the SMB share, so results are application-visible
  SMB performance. We do not claim raw physical-disk performance from SMB results.
- Primary tool fio (job files kept under version control); Microsoft DiskSpd as a Windows-native cross-check;
  CrystalDiskMark only as supplementary sanity validation.
- Both scenarios use identical block size, queue depth, worker count, runtime, ramp-up and working set; only the read share differs.
- At least three measured repetitions per scenario (budget permitting), interleaved A/B to spread drift.
- Pre-flight gates (pool health, single-disk topology, negotiated 1 Gbps link, SMB dialect, free capacity, authorization) must pass first.
- Working set is sized against server RAM/ZFS ARC and client RAM; residual cache effects are documented, not hidden.

## 3. Tooling and automation
A reusable skill with scripts for environment discovery (read-only), pre-flight validation, benchmark orchestration, telemetry,
parsing, statistics, QA and report generation. Automation does not replace engineering judgement: conclusions on bottlenecks
are made only where telemetry supports them.

## 4. Data collection and analysis
Per-run IOPS, latency, throughput; mean, median, min, max, standard deviation and coefficient of variation across runs;
CPU, memory, ARC, disk, NIC and SMB counters sampled during each run. Outliers are flagged and investigated, never silently removed.

## 5. Scenarios
- **Scenario A:** 80% random reads / 20% random writes.
- **Scenario B:** 50% random reads / 50% random writes.
Read and write metrics are reported separately; aggregate IOPS is reported only as the sum.

## 6. Deliverables
Excel performance sheet; technical report (methodology, results, limitations); raw evidence package (outputs, configs,
scripts, logs, telemetry, timestamps); installable skill archive; this bid-aligned trial-run record.

## 7. Trial-run commitment
One end-to-end trial (discovery, pre-flight, benchmark, parsing, metrics, sheet generation) on the authorized physical
environment. Where physical access is not yet available, the pipeline is validated with clearly labelled SIMULATED data,
which proves parsing and reporting only and is never presented as a hardware measurement.

## 8. Quality assurance and evidence
Automated checks: workload read/write ratio, unit consistency, run completeness, repetition variability, aggregate = read + write,
link-rate plausibility. All raw output is preserved; failed runs are recorded and explained.

## 9. Estimated effort
**20 working hours**, covering environment access and discovery, pre-flight, trial run, the measured repetitions
for both scenarios, analysis, and reporting. Effort assumes access is available when scheduled and that no re-testing is
caused by environmental faults.

## 10. Prerequisites, assumptions and exclusions
**Prerequisites (require physical/infrastructure access):** written authorization from the infrastructure owner; a dedicated,
non-production SMB share with sufficient free space; Windows client with fio and/or DiskSpd installed; SSH or console access
to the server for read-only discovery; both NICs negotiating 1 Gbps full duplex.
**Assumptions:** server and client are otherwise idle during runs; no ZFS/SMB/OS settings are changed without approval.
**Exclusions:** tuning, remediation, multi-client or multi-disk testing, raw-device or destructive tests, long-duration endurance
testing, and any claim about physical-media performance.
