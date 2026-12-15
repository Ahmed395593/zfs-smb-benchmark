#!/usr/bin/env python3
"""Generates the Excel performance sheet, technical report (Markdown) and bid response (Markdown).

Usage:
  report_generator.py --evidence-dir evidence/RUN [--out-dir DIR] [--customer NAME]
                      [--due-date 2026-12-15] [--effort-hours 20]
Requires: openpyxl (pip install openpyxl). Needs results/results.json from results_analyzer.py.
SIMULATED evidence yields a sheet/report with a prominent banner on every page/sheet.
"""
import argparse
import datetime as dt
import string
import sys
from pathlib import Path

from common import load_json, NOT_COLLECTED as NC

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
except ImportError:
    sys.exit("openpyxl is required: pip install openpyxl")

ASSETS = Path(__file__).resolve().parent.parent / "assets"
RESULT_ROWS = [  # label, key, decimals
    ("Read IOPS", "read_iops", 0), ("Write IOPS", "write_iops", 0), ("Aggregate IOPS", "agg_iops", 0),
    ("Average read latency (ms)", "read_lat_avg_ms", 3), ("Average write latency (ms)", "write_lat_avg_ms", 3),
    ("Read median latency (ms)", "read_lat_p50_ms", 3), ("Write median latency (ms)", "write_lat_p50_ms", 3),
    ("Read p95 latency (ms)", "read_lat_p95_ms", 3), ("Write p95 latency (ms)", "write_lat_p95_ms", 3),
    ("Read p99 latency (ms)", "read_lat_p99_ms", 3), ("Write p99 latency (ms)", "write_lat_p99_ms", 3),
    ("Read throughput (MB/s, decimal)", "read_mb_s", 2), ("Write throughput (MB/s, decimal)", "write_mb_s", 2),
    ("Aggregate throughput (MB/s, decimal)", "agg_mb_s", 2),
    ("Read throughput (MiB/s)", "read_mib_s", 2), ("Write throughput (MiB/s)", "write_mib_s", 2),
    ("Aggregate throughput (MiB/s)", "agg_mib_s", 2),
]
HDR = PatternFill("solid", fgColor="1F3864")
SIM = PatternFill("solid", fgColor="FFC000")


def fmt(v, nd=2):
    return "NOT AVAILABLE" if v is None else (round(v, nd) if nd else round(v))


def observations(res):
    """Measured facts only, derived mechanically from results. Hypotheses are NOT generated here."""
    obs = []
    sc = res["scenarios"]
    a, b = sc.get("80_20"), sc.get("50_50")
    if a and b:
        ia, ib = a["summary"]["agg_iops"], b["summary"]["agg_iops"]
        if ia and ib:
            obs.append(f"Measured: mean aggregate IOPS {ia['mean']:.0f} (80/20) vs {ib['mean']:.0f} (50/50); "
                       f"ratio 50/50 : 80/20 = {ib['mean'] / ia['mean']:.2f}.")
        for d in ("read", "write"):
            la, lb = a["summary"][f"{d}_lat_avg_ms"], b["summary"][f"{d}_lat_avg_ms"]
            if la and lb:
                obs.append(f"Measured: mean {d} latency {la['mean']:.3f} ms (80/20) vs {lb['mean']:.3f} ms (50/50).")
        for d in ("read", "write"):
            la, lb = a["summary"][f"{d}_lat_p99_ms"], b["summary"][f"{d}_lat_p99_ms"]
            if la and lb:
                obs.append(f"Measured: {d} p99 latency (mean of per-run p99) {la['mean']:.3f} ms vs {lb['mean']:.3f} ms.")
    for sk, s in sc.items():
        t = s["summary"]["agg_mb_s"]
        if t:
            obs.append(f"Measured: {s['label']} aggregate throughput {t['mean']:.1f} MB/s = {t['mean'] / 125 * 100:.0f}% of 1 GbE raw line rate (125 MB/s).")
        c = s["summary"]["agg_iops"]
        if c and c["cv_pct"] is not None:
            obs.append(f"Measured: {s['label']} aggregate IOPS CV across {c['n']} runs = {c['cv_pct']}%.")
    for i in res["qa_issues"]:
        if i["level"] in ("WARN", "FAIL"):
            obs.append(f"{i['level']}: {i['message']}")
    obs.append("Not established by this data: the cause of any limit (network, disk, CPU, queueing, cache). "
               "Cross-check telemetry (ARC hit %, disk MB/s, NIC Mb/s, CPU) before asserting a bottleneck.")
    return obs


def build_xlsx(res, win, srv, path):
    wb = Workbook()
    sim = res["mode"] == "SIMULATED"

    def sheet(title, first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title
        if sim:
            ws["A1"] = res["banner"]
            ws["A1"].font = Font(bold=True, color="C00000", size=12)
            ws["A1"].fill = SIM
        return ws, (3 if sim else 1)

    def table(ws, r0, rows, header=None):
        r = r0
        if header:
            for c, h in enumerate(header, 1):
                x = ws.cell(r, c, h)
                x.font, x.fill = Font(bold=True, color="FFFFFF"), HDR
            r += 1
        for row in rows:
            for c, v in enumerate(row, 1):
                x = ws.cell(r, c, v if v is None or isinstance(v, (int, float, str)) else str(v))
                x.alignment = Alignment(wrap_text=True, vertical="top")
            r += 1
        return r

    ws, r = sheet("A Executive Summary", True)
    pre = (res.get("preflight") or {}).get("overall", "NOT RUN")
    wl = res.get("workload") or {}
    r = table(ws, r, [
        ("Evidence mode", res["mode"]), ("Run ID", res["run_id"]),
        ("Server", srv.get("hostname", NC) if srv else NC), ("Benchmark date", (res["scenarios"][next(iter(res["scenarios"]))]["runs"][0].get("start") or "UNKNOWN")[:10]),
        ("Objective", "Baseline random-I/O performance of a single-disk ZFS server over SMB/1 GbE, 80/20 and 50/50 read/write."),
        ("Pre-flight status", pre), ("QA status", res["qa_status"]),
        ("Scope", res["measurement_scope"]),
        ("Limitations", "Single client, single link; results are not valid for other block sizes, queue depths or cache states. "
                        "Percentiles are those reported by the tool; summaries are statistics of per-run values."),
    ], ["Item", "Value"])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 24, 110

    ws, r = sheet("B ZFS Server")
    z = srv or {}
    zp, ds, nic = z.get("zpool", {}), z.get("dataset_props", {}), z.get("nic", {})
    rows = [("CPU", f"{z.get('manufacturer', NC)} | {z.get('cpu_model', NC)} | sockets {z.get('cpu_sockets', NC)} | cores/socket {z.get('cpu_cores_per_socket', NC)} | threads {z.get('cpu_threads', NC)}"),
            ("System", f"{z.get('manufacturer', NC)} {z.get('model', NC)}"),
            ("RAM", f"{z.get('ram_total_gib', NC)} GiB installed; {z.get('ram_available_gib', NC)} GiB available at discovery"),
            ("Disk", f"model {z.get('disk_smart', {}).get('model', NC)}; firmware {z.get('disk_smart', {}).get('firmware', NC)}; capacity {z.get('disk_smart', {}).get('capacity', NC)}; lsblk: {z.get('disks_seen', NC)}"),
            ("Storage", f"ZFS {z.get('zfs_version', NC)}; pool {zp.get('pool', NC)}; state {zp.get('state', NC)}; data vdev leaves {zp.get('leaf_disks', NC)}; redundancy vdevs {zp.get('vdev_groups', NC)}; ashift {z.get('pool_props', {}).get('ashift', NC)}"),
            ("Dataset", f"{z.get('dataset', NC)}: " + ", ".join(f"{k}={v}" for k, v in ds.items())),
            ("ARC", z.get("arc", NC)),
            ("OS", f"{z.get('os', NC)}; kernel {z.get('kernel', NC)}"),
            ("Network", f"{nic.get('name', NC)} driver {nic.get('driver', NC)} {nic.get('driver_version', '')} fw {nic.get('firmware', NC)}; {nic.get('speed', NC)} {nic.get('duplex', NC)}; MTU {nic.get('mtu', NC)}"),
            ("SMB", z.get("smb", NC))]
    table(ws, r, rows, ["Category", "Information"])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 16, 130

    ws, r = sheet("C Windows Client")
    s = (win or {}).get("system", {})
    nics = (win or {}).get("network_adapters", [])
    rows = [("Laptop", f"{s.get('manufacturer', NC)} {s.get('model', NC)}"),
            ("OS", f"{s.get('os_caption', NC)} version {s.get('os_version', NC)} build {s.get('os_build', NC)}"),
            ("CPU", f"{s.get('cpu_model', NC)} ({s.get('cpu_cores', NC)} cores / {s.get('cpu_threads', NC)} threads)"),
            ("RAM", f"{s.get('ram_gib', NC)} GiB"),
            ("System disk", (win or {}).get("disks", NC)),
            ("NIC(s) up", nics if nics else NC),
            ("SMB client config", (win or {}).get("smb_client_configuration", NC)),
            ("SMB connections / dialect", (win or {}).get("smb_connections", NC))]
    table(ws, r, [(k, str(v)) for k, v in rows], ["Category", "Information"])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 22, 130

    ws, r = sheet("D Benchmark Config")
    first = next(iter(res["scenarios"].values()))["runs"][0]
    rows = [("Tool / version", f"{res.get('tool')} {res.get('tool_version') or ''}"),
            ("Executed on", "Windows client, I/O traverses the SMB share"),
            ("Command (first run)", first.get("command")),
            ("Block size", wl.get("block_size")), ("I/O engine", wl.get("ioengine") if res.get("tool") == "fio" else "DiskSpd (overlapped I/O)"),
            ("Queue depth per worker", wl.get("queue_depth")), ("Workers (jobs/threads)", wl.get("numjobs")),
            ("Runtime / ramp-up (s)", f"{wl.get('runtime_s')} / {wl.get('ramp_s')}"),
            ("Working set (GiB, total)", wl.get("working_set_gib")),
            ("Pattern / mix", "random; " + "; ".join(f"{k}: {v['nominal_read_pct']}% read" for k, v in res["scenarios"].items())),
            ("Buffered/direct", f"direct={wl.get('direct')} (client buffering disabled; SMB server cache and ZFS ARC remain active)"),
            ("Latency measurement", first.get("latency_source")),
            ("Repetitions planned", wl.get("repetitions")), ("Random seed", wl.get("randseed")),
            ("Data pattern", "incompressible, non-deduplicable (refill_buffers / DiskSpd -Z)"),
            ("Cache limitations", res["measurement_scope"])]
    table(ws, r, [(k, str(v)) for k, v in rows], ["Parameter", "Value"])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 28, 120

    ws, r = sheet("E Results")
    sks = list(res["scenarios"])
    hdr = ["Metric"]
    for sk in sks:
        lab = res["scenarios"][sk]["label"]
        hdr += [f"{lab} mean", f"{lab} median", f"{lab} min", f"{lab} max", f"{lab} stdev", f"{lab} CV %"]
    rows = []
    for label, key, nd in RESULT_ROWS:
        row = [label]
        for sk in sks:
            s_ = res["scenarios"][sk]["summary"].get(key)
            row += [fmt(s_[x], nd) if s_ else "NOT AVAILABLE" for x in ("mean", "median", "min", "max")] + \
                   ([fmt(s_["stdev"], nd + 1) if s_ and s_["stdev"] is not None else "n/a (n=1)"]) + \
                   ([s_["cv_pct"] if s_ and s_["cv_pct"] is not None else "n/a"])
        rows.append(row)
    r = table(ws, r, rows, hdr)
    ws.cell(r + 1, 1, "Latency rows summarise per-run values reported by the tool (e.g. mean of per-run p95); they are not pooled percentiles. "
                      "Aggregate IOPS = read + write and is never a per-direction figure.").alignment = Alignment(wrap_text=False)
    ws.column_dimensions["A"].width = 38
    for c in range(2, len(hdr) + 1):
        ws.column_dimensions[get_column_letter(c)].width = 14

    ws, r = sheet("E2 Individual Runs")
    hdr = ["Scenario", "Run", "Status", "Start", "Exit"] + [lab for lab, _, _ in [(x[0], 0, 0) for x in RESULT_ROWS]]
    rows = []
    for sk, sc in res["scenarios"].items():
        for e in sc["runs"]:
            m = e.get("metrics", {})
            rows.append([sk, e["repetition"], e["status"], e.get("start"), e.get("exit_code")] +
                        [fmt(m.get(k), nd) if m else "FAILED" for _, k, nd in RESULT_ROWS])
    table(ws, r, rows, hdr)
    ws.column_dimensions["A"].width = 10

    ws, r = sheet("F Observations")
    table(ws, r, [(o,) for o in observations(res)], ["Engineering observations (facts vs. not established)"])
    ws.column_dimensions["A"].width = 160

    ws, r = sheet("Pre-flight")
    pf = (res.get("preflight") or {}).get("checks", [])
    table(ws, r, [(c["id"], c["check"], c["status"], c["detail"]) for c in pf] or [("", "No pre-flight report", "NOT VERIFIED", "")],
          ["#", "Check", "Status", "Detail"])
    ws.column_dimensions["B"].width, ws.column_dimensions["D"].width = 45, 120

    ws, r = sheet("Telemetry")
    rows = []
    for fn, t in res["telemetry"].items():
        for col, v in (t.get("columns") or {}).items():
            rows.append((fn, col, v["mean"], v["max"]))
    table(ws, r, rows or [("NOT COLLECTED", "", "", "")], ["File", "Counter", "Mean", "Max"])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 34, 90

    ws, r = sheet("G Evidence")
    rows = [("Evidence directory", res["run_id"]), ("Manifest", "manifest.json"), ("Config used", "config_used.json"),
            ("Raw tool output", "raw/"), ("Normalised runs", "results/runs/"), ("Telemetry", "telemetry/"),
            ("Discovery", "discovery/"), ("Pre-flight", "preflight/"), ("Logs", "logs/runner.log"),
            ("QA", "results/qa_report.md; results/results.json")]
    rows += [(f"{sk} run {e['repetition']}", f"raw: {e.get('raw_file')} | {e.get('start')} -> {e.get('end')} | exit {e.get('exit_code')}")
             for sk, sc in res["scenarios"].items() for e in sc["runs"]]
    table(ws, r, rows, ["Artifact", "Location / timestamps"])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 26, 130
    wb.save(path)


def md_results_table(res):
    sks = list(res["scenarios"])
    lines = ["| Metric | " + " | ".join(f"{res['scenarios'][s]['label']} (mean ± sd, n)" for s in sks) + " |",
             "|---|" + "---|" * len(sks)]
    for label, key, nd in RESULT_ROWS:
        cells = []
        for sk in sks:
            s = res["scenarios"][sk]["summary"].get(key)
            if not s:
                cells.append("NOT AVAILABLE")
            else:
                sd = f" ± {s['stdev']:.{nd}f}" if s["stdev"] is not None else ""
                cells.append(f"{s['mean']:.{nd}f}{sd} (n={s['n']})")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--evidence-dir", required=True)
    ap.add_argument("--out-dir")
    ap.add_argument("--customer", default="[CUSTOMER]")
    ap.add_argument("--due-date", default="2026-12-15")
    ap.add_argument("--effort-hours", default="20")
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD) for testing")
    a = ap.parse_args()
    ev = Path(a.evidence_dir)
    res = load_json(ev / "results" / "results.json")
    out = Path(a.out_dir) if a.out_dir else ev / "report"
    out.mkdir(parents=True, exist_ok=True)
    srv = (res.get("preflight") or {}).get("server_profile")
    wp = ev / "discovery" / "windows_discovery.json"
    win = load_json(wp) if wp.exists() else None
    suffix = "_SIMULATED" if res["mode"] == "SIMULATED" else ""
    xlsx = out / f"performance_sheet{suffix}.xlsx"
    build_xlsx(res, win, srv, xlsx)

    banner = f"> **{res['banner']}**\n\n" if res["banner"] else ""
    tpl = string.Template((ASSETS / "technical_report.md").read_text(encoding="utf-8"))
    obs = "\n".join(f"- {o}" for o in observations(res))
    rep = tpl.safe_substitute(banner=banner, run_id=res["run_id"], mode=res["mode"], tool=f"{res.get('tool')} {res.get('tool_version') or ''}",
                              results_table=md_results_table(res), observations=obs, qa_status=res["qa_status"],
                              scope=res["measurement_scope"],
                              preflight="\n".join(f"- [{c['status']}] {c['check']}: {c['detail']}" for c in (res.get("preflight") or {}).get("checks", [])) or "NOT RUN",
                              workload="\n".join(f"- {k}: {v}" for k, v in (res.get("workload") or {}).items() if k != "scenarios"))
    (out / f"technical_report{suffix}.md").write_text(rep, encoding="utf-8")

    today = dt.date.fromisoformat(a.today) if a.today else dt.date.today()
    due = dt.date.fromisoformat(a.due_date)
    bid = string.Template((ASSETS / "bid_response.md").read_text(encoding="utf-8")).safe_substitute(
        customer=a.customer, due_date=f"{due:%A %d %B %Y}", effort_hours=a.effort_hours, today=f"{today:%d %B %Y}")
    (out / "bid_response.md").write_text(bid, encoding="utf-8")
    print(f"wrote {xlsx}\nwrote {out / ('technical_report' + suffix + '.md')}\nwrote {out / 'bid_response.md'}")


if __name__ == "__main__":
    main()
