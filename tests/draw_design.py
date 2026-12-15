"""Draws the end-to-end design diagram: python tests/draw_design.py OUT.png"""
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

W, H = 20, 13.5
fig, ax = plt.subplots(figsize=(W, H), dpi=110)
ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")
NAVY, BLUE, GREEN, AMBER, RED, GREY = "#1F3864", "#DCE6F5", "#E2F0D9", "#FFF2CC", "#F8D7DA", "#F2F2F2"


def box(x, y, w, h, title, lines=(), fc=BLUE, ec=NAVY, tsize=11, lsize=8.6, bold=True):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12", fc=fc, ec=ec, lw=1.4))
    ax.text(x + w / 2, y + h - 0.28, title, ha="center", va="top", fontsize=tsize, weight="bold" if bold else "normal", color=NAVY)
    for i, l in enumerate(lines):
        ax.text(x + 0.15, y + h - 0.75 - i * 0.33, l, ha="left", va="top", fontsize=lsize, color="#222")


def arrow(x1, y1, x2, y2, label=None, color=NAVY):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="-|>", color=color, lw=1.8))
    if label:
        ax.text((x1 + x2) / 2 + 0.08, (y1 + y2) / 2 + 0.12, label, fontsize=8, color=color, ha="left")


ax.text(W / 2, H - 0.35, "zfs-smb-benchmark - end-to-end design", ha="center", fontsize=20, weight="bold", color=NAVY)
ax.text(W / 2, H - 0.8, "Claude Agent Skill: orchestrated, evidence-preserving SMB benchmark of a single-disk ZFS server (80/20 and 50/50 random read/write)",
        ha="center", fontsize=10.5, color="#444")

# topology strip
ty = H - 2.3
box(0.5, ty, 18.9, 1.2, "", fc=GREY, ec="#999")
for x, t, sub in ((1.0, "Windows laptop (client)", "fio / DiskSpd run HERE"), (7.2, "1 Gbps Ethernet", "negotiated speed/duplex, MTU, errors"),
                  (12.0, "ZFS server (SMB/CIFS)", "ARC + dataset qs_bench"), (16.2, "Single physical disk", "no RAID / mirror")):
    ax.add_patch(FancyBboxPatch((x, ty + 0.2), 3.1 if x != 7.2 else 3.6, 0.8, boxstyle="round,pad=0.02", fc="white", ec=NAVY, lw=1.3))
    ax.text(x + (1.55 if x != 7.2 else 1.8), ty + 0.72, t, ha="center", fontsize=10.5, weight="bold", color=NAVY)
    ax.text(x + (1.55 if x != 7.2 else 1.8), ty + 0.4, sub, ha="center", fontsize=8.2, color="#333")
arrow(4.1, ty + 0.6, 7.2, ty + 0.6); arrow(10.8, ty + 0.6, 12.0, ty + 0.6); arrow(15.1, ty + 0.6, 16.2, ty + 0.6)

# config / authorization
box(0.5, 8.3, 3.6, 2.2, "0  Inputs & authorization", ["config/benchmark_config.json", "target, workload, safety, telemetry",
    "authorization.confirmed + owner", "dedicated qs_bench* folder", "(never set on user's behalf)"], fc=AMBER)

# stage 1 discovery
box(4.7, 7.4, 4.3, 3.1, "1  Environment discovery (read-only)", ["windows_discovery.ps1 -> windows_discovery.json",
    "zfs_discovery.sh (over SSH) -> zfs_discovery.txt", "network_validation.ps1 -> speed, MTU, 445,",
    "   SMB dialect, loss, optional iperf3", "discovery_parser.py -> server profile", "unknown => NOT COLLECTED"])
arrow(4.1, 9.4, 4.7, 9.0)

# stage 2 preflight
box(9.6, 7.4, 4.2, 3.1, "2  Pre-flight gate", ["preflight.py: 12 checks", "PASS / FAIL / WARN / NOT VERIFIED",
    "single-disk topology, pool ONLINE,", "1000 Mb/s both ends, SMB >= 3.0,", "free space, authorization,", "working set vs ARC (cache risk)"], fc=GREEN)
arrow(9.0, 9.0, 9.6, 9.0)
ax.text(14.15, 10.0, "FAIL => STOP", fontsize=10, weight="bold", color="#9C0006", ha="left")
box(14.4, 7.4, 5.1, 2.4, "Safety guards (benchmark_runner.py)", ["raw devices / share root refused", "foreign non-empty folder refused (marker file)",
    "working set <= 25% free, 20 GiB reserve", "cleanup: only qs_bench.*.dat, --confirm-delete", "credentials never logged (redaction)"], fc=RED)
arrow(13.8, 8.6, 14.4, 8.6, color="#9C0006")

# stage 3 runner
box(0.5, 3.9, 5.6, 3.0, "3  Benchmark orchestration", ["benchmark_runner.py plan | run | ingest | cleanup",
    "benchmark_80_20.fio / benchmark_50_50.fio", "(only rwmixread differs - tested)", "fio (primary) | DiskSpd (alt) | CrystalDiskMark",
    "(supplementary only)", "A,B,A,B,A,B x >=3 reps; seed fixed;", "incompressible data; failures recorded"])
arrow(11.7, 7.4, 3.3, 6.9, "pass / warn")
# telemetry
box(6.6, 3.9, 4.3, 3.0, "3b  Telemetry", ["telemetry_collector.py (stdlib)", "client: typeperf (CPU, mem, NIC, SMB)", "server: /proc, ARC hits/size,",
    "   disk MB/s, NIC Mb/s (via ssh)", "CSV per run in telemetry/"], fc=GREEN)
arrow(6.1, 5.4, 6.6, 5.4)

# stage 4 parse
box(11.4, 3.9, 3.9, 3.0, "4  Parse & normalise", ["parsers.py", "fio JSON (lat/clat + histogram pcts)", "DiskSpd XML (-L percentile table)",
    "one model: read/write IOPS, lat avg/", "p50/p95/p99, bytes/s; None if absent"])
arrow(10.9, 5.4, 11.4, 5.4)

# stage 5 analyze
box(15.8, 3.9, 3.7, 3.0, "5  Analyze + QA", ["results_analyzer.py", "mean/median/min/max/stdev/CV", "read:write ratio, units,", "completeness, CV>10%, >125 MB/s",
    "no silent outlier removal", "-> results.json (schema)"], fc=GREEN)
arrow(15.3, 5.4, 15.8, 5.4)

# stage 6 report
box(0.5, 0.5, 7.6, 2.8, "6  Report generation (report_generator.py)", ["performance_sheet.xlsx  A exec summary, B server, C client,",
    "   D config, E results (+per-run), F observations, G evidence", "technical_report.md  (assets/ template)", "bid_response.md  (20 h, due Tue 15 Dec 2026)",
    "SIMULATED banner on every artifact when mode=SIMULATED"], fc=AMBER)
ax.plot([17.6, 17.6, 4.3], [3.9, 3.6, 3.6], color=NAVY, lw=1.8)
arrow(4.3, 3.6, 4.3, 3.3)

# evidence
box(8.7, 0.5, 6.4, 2.8, "7  Evidence package  evidence/<run>/", ["manifest.json  config_used.json", "discovery/  preflight/  raw/  telemetry/  logs/",
    "results/{runs/, results.json, qa_report.md}", "report/  - raw output, commands, timestamps,", "exit codes preserved; REAL vs SIMULATED labelled"])
arrow(8.1, 1.9, 8.7, 1.9)
box(15.7, 0.5, 3.8, 2.8, "Validation", ["tests/: 18 offline tests", "synthetic fixtures ->", "examples/simulated/ (SIMULATED)", "Real hardware run:", "outstanding"], fc=GREY, ec="#999")
ax.text(W / 2, 0.15, "Scope: application-visible SMB performance - physical-disk performance is never claimed from SMB results.", ha="center", fontsize=9.5, style="italic", color="#444")
fig.savefig(sys.argv[1], bbox_inches="tight", facecolor="white")
