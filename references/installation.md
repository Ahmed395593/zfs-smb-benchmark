# Installation and execution

1. Copy this folder (or unzip `zfs-smb-benchmark.zip`) so it is a Claude skill, e.g. `%USERPROFILE%\.claude\skills\zfs-smb-benchmark\` (user level) or `.claude\skills\zfs-smb-benchmark\` in a project. The folder name must equal the skill name.
2. Prerequisites (ask before installing anything): Python 3.9+; `pip install openpyxl` (reports only); fio for Windows (github.com/axboe/fio/releases) and/or Microsoft DiskSpd (github.com/microsoft/diskspd/releases); OpenSSH client with key-based login to the server; optional iperf3.
3. Edit `config/benchmark_config.json` (JSON rather than YAML so the scripts need no third-party parser).
4. Follow `SKILL.md` workflow steps 2-7.
5. Self-test without hardware: `python -m unittest discover -s tests`. Synthetic end-to-end example: `examples/simulated/` (labelled SIMULATED).

Evidence layout:
```
evidence/<run>/ manifest.json config_used.json discovery/ preflight/ raw/ telemetry/ logs/
                results/{runs/,results.json,qa_report.md}  report/
```
Platform notes: the runner and client telemetry are Windows-first (`typeperf`); on Linux the runner works with fio and telemetry reads /proc.
`zfs_discovery.sh` targets Linux/OpenZFS; on FreeBSD-based systems several commands print NOT COLLECTED.
