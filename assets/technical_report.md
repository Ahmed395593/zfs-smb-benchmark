# ZFS-over-SMB Baseline Performance Report

${banner}**Run ID:** ${run_id}  |  **Evidence mode:** ${mode}  |  **Tool:** ${tool}  |  **QA status:** ${qa_status}

## 1. Objective and scope
Baseline random-I/O performance of a physical ZFS server (single physical data disk) shared over CIFS/SMB to a physical
Windows laptop across 1 Gbps Ethernet, for 80/20 and 50/50 read/write mixes.

```
Physical Windows Laptop -> 1 Gbps Ethernet -> ZFS Server -> Single Physical Disk
```

**Measurement scope:** ${scope}

## 2. Pre-flight
${preflight}

## 3. Benchmark configuration
${workload}

Full command lines, job files and raw output are preserved in the evidence directory (`raw/`, `config_used.json`).

## 4. Results
${results_table}

Latency rows are statistics of per-run values reported by the tool, not pooled percentiles. Aggregate IOPS = read + write.
Throughput is decimal MB/s (1e6 B/s) and MiB/s (2^20 B/s) as labelled.

## 5. Engineering observations
${observations}

## 6. Limitations
- Application-visible SMB performance only; physical-disk performance is not claimed.
- Client caching, SMB server caching and ZFS ARC may contribute; see pre-flight check 11 and telemetry (ARC hit %).
- One client, one link, one block size/queue depth.

## 7. Evidence
See `manifest.json`, `raw/`, `telemetry/`, `discovery/`, `preflight/`, `results/results.json`, `results/qa_report.md`.
