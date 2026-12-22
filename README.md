# zfs-smb-benchmark (Claude Agent Skill)

Benchmarks a physical single-disk ZFS server shared over SMB/CIFS to a physical Windows laptop on 1 Gbps Ethernet:
80/20 and 50/50 random read/write, with discovery, pre-flight gates, orchestration, telemetry, statistics, QA, Excel sheet,
technical report and bid response. Entry point for Claude: [SKILL.md](SKILL.md). Setup guide: [SETUP.md](SETUP.md). Install notes: [references/installation.md](references/installation.md).

```
Physical Windows Laptop -> 1 Gbps Ethernet -> ZFS Server -> Single Physical Disk
```

## Layout
| Path | Purpose |
|---|---|
| `SETUP.md` | Step-by-step setup: prerequisites, target preparation (what to ask IT), config, first run, cleanup |
| `SKILL.md` | Skill definition + workflow (Agent Skills spec: name, description, compatibility, metadata) |
| `scripts/windows_discovery.ps1`, `network_validation.ps1`, `zfs_discovery.sh` | Read-only discovery / network validation |
| `scripts/discovery_parser.py`, `preflight.py` | Parse discovery text; PASS/FAIL/WARN/NOT VERIFIED gate |
| `scripts/benchmark_80_20.fio`, `benchmark_50_50.fio`, `benchmark_runner.py` | Workloads + guarded orchestration (fio, DiskSpd) |
| `scripts/telemetry_collector.py` | Client (typeperf) and server (/proc, ARC) sampling |
| `scripts/parsers.py`, `results_analyzer.py`, `report_generator.py`, `common.py` | Normalisation, statistics, QA, XLSX/MD reports |
| `config/benchmark_config.json` | All parameters (JSON instead of YAML: no third-party parser needed) |
| `assets/` | Technical report + bid templates, results schema (the XLSX is generated, not a static template) |
| `references/` | Methodology, safety, troubleshooting, install, trial checklist |
| `tests/`, `examples/simulated/` | Offline QA with synthetic fixtures; SIMULATED example output |

## Status (honest summary)
**Implemented:** everything above.
**Tested offline (18 unit/integration tests, all pass):** fio and DiskSpd parsing, metric maths and units, statistics, QA rules, ZFS discovery parsing
(single disk vs mirror), pre-flight logic, safety guards (authorization, raw device, foreign folder, capacity, scoped cleanup, redaction), identical-workload
enforcement, full ingest->preflight->analyze->XLSX/report pipeline.
**Tested for real:** `windows_discovery.ps1` ran on a Windows 10 machine (hardware/OS/CPU/RAM collected; SMB connection query needs elevation - documented).
**Syntax-checked only:** `network_validation.ps1` (needs a server), `zfs_discovery.sh` (not executed on a ZFS host).
**Not verified (needs hardware):** fio/DiskSpd execution over a real share, fio escaping of Windows drive paths, DiskSpd XML parser and `-Sr` flag against a real binary,
server telemetry over SSH, `typeperf` counter names for SMB Client Shares on the target Windows build, real results.
**Requires physical access/authorization:** the whole trial run - see [references/trial_run_checklist.md](references/trial_run_checklist.md).
`examples/simulated/` is SYNTHETIC and says so on every artifact; it is not a measurement.
