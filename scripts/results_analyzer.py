#!/usr/bin/env python3
"""Statistical analysis + quality assurance of normalised runs.

Usage: results_analyzer.py --evidence-dir evidence/RUN [--config cfg.json]
Reads  <ev>/results/runs/*.json, <ev>/manifest.json, <ev>/telemetry/*.csv, <ev>/preflight/*.json
Writes <ev>/results/results.json (schema: assets/results_schema.json) and <ev>/results/qa_report.md

Rules: no outlier is dropped (flagged only); percentiles are never recomputed or averaged into a
"true" percentile - the statistics over repetitions are labelled as statistics of per-run percentiles.
Units: IOPS = ops/s; throughput in decimal MB/s (1e6 B/s) AND MiB/s (2^20 B/s); latency in ms.
"""
import argparse
import csv
import statistics as st
import sys
from pathlib import Path

from common import load_json, save_json, fnum

METRICS = [  # key, label, unit
    ("read_iops", "Read IOPS", "IOPS"), ("write_iops", "Write IOPS", "IOPS"), ("agg_iops", "Aggregate IOPS", "IOPS"),
    ("read_lat_avg_ms", "Average read latency", "ms"), ("write_lat_avg_ms", "Average write latency", "ms"),
    ("read_lat_p50_ms", "Read median latency", "ms"), ("write_lat_p50_ms", "Write median latency", "ms"),
    ("read_lat_p95_ms", "Read p95 latency", "ms"), ("write_lat_p95_ms", "Write p95 latency", "ms"),
    ("read_lat_p99_ms", "Read p99 latency", "ms"), ("write_lat_p99_ms", "Write p99 latency", "ms"),
    ("read_mb_s", "Read throughput", "MB/s (decimal)"), ("write_mb_s", "Write throughput", "MB/s (decimal)"),
    ("agg_mb_s", "Aggregate throughput", "MB/s (decimal)"),
    ("read_mib_s", "Read throughput", "MiB/s"), ("write_mib_s", "Write throughput", "MiB/s"),
    ("agg_mib_s", "Aggregate throughput", "MiB/s"),
]


def run_metrics(rec):
    r, w = rec["read"], rec["write"]
    m = {}
    m["read_iops"], m["write_iops"] = r["iops"], w["iops"]
    m["agg_iops"] = (r["iops"] or 0) + (w["iops"] or 0)  # aggregate = sum; never reported as a per-direction number
    for d, x in (("read", r), ("write", w)):
        m[f"{d}_lat_avg_ms"] = x["lat_avg_ms"]
        for p in ("p50", "p95", "p99"):
            m[f"{d}_lat_{p}_ms"] = x[f"lat_{p}_ms"]
        bw = x["bw_bytes_s"]
        m[f"{d}_mb_s"] = None if bw is None else bw / 1e6
        m[f"{d}_mib_s"] = None if bw is None else bw / 1048576
    tot = (r["bw_bytes_s"] or 0) + (w["bw_bytes_s"] or 0)
    m["agg_mb_s"], m["agg_mib_s"] = tot / 1e6, tot / 1048576
    return m


def summarize(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    mean = st.fmean(vals)
    sd = st.stdev(vals) if len(vals) > 1 else None
    return {"n": len(vals), "mean": fnum(mean, 4), "median": fnum(st.median(vals), 4), "min": fnum(min(vals), 4),
            "max": fnum(max(vals), 4), "stdev": fnum(sd, 4),
            "cv_pct": fnum(100 * sd / mean, 2) if sd is not None and mean else None}


def telemetry_summary(ev):
    out = {}
    for f in sorted((ev / "telemetry").glob("*.csv")) if (ev / "telemetry").exists() else []:
        try:
            with open(f, newline="", encoding="utf-8", errors="replace") as fh:
                rows = [r for r in csv.reader(fh) if r]
        except OSError:
            continue
        if len(rows) < 2:
            out[f.name] = {"samples": 0, "note": "no samples collected"}
            continue
        hdr, data = rows[0], rows[1:]
        cols = {}
        for i, h in enumerate(hdr):
            vals = []
            for r in data:
                try:
                    vals.append(float(r[i]))
                except (ValueError, IndexError):
                    pass
            if vals and i > 0:
                cols[h.strip('"')] = {"mean": fnum(st.fmean(vals), 3), "max": fnum(max(vals), 3)}
        out[f.name] = {"samples": len(data), "columns": cols}
    return out


def qa(runs, manifest, cfg):
    sf = (cfg or {}).get("safety", {"ratio_tolerance_pct": 3.0, "cv_warn_pct": 10.0})
    issues = []

    def add(level, msg):
        issues.append({"level": level, "message": msg})

    ok = [r for r in runs if r.get("status") == "OK"]
    for r in runs:
        if r.get("status") != "OK":
            add("FAIL", f"{r['scenario']} run {r['repetition']} failed: {r.get('warnings')} (kept in evidence, excluded from statistics)")
    by = {}
    for r in ok:
        by.setdefault(r["scenario"], []).append(r)
    reps_needed = (cfg or {}).get("workload", {}).get("repetitions", 3)
    for sk, lst in by.items():
        if len(lst) < 3:
            add("WARN", f"scenario {sk}: only {len(lst)} successful repetition(s); >=3 recommended")
        elif len(lst) < reps_needed:
            add("WARN", f"scenario {sk}: {len(lst)} of {reps_needed} planned repetitions succeeded")
    if len(by) < 2:
        add("WARN", "fewer than two scenarios present; comparison is incomplete")
    for r in ok:
        rd, wr = r["read"]["ios"], r["write"]["ios"]
        if rd is None or wr is None or rd + wr == 0:
            add("FAIL", f"{r['scenario']} run {r['repetition']}: read or write I/O missing")
            continue
        pct = 100.0 * rd / (rd + wr)
        if abs(pct - r["nominal_read_pct"]) > sf["ratio_tolerance_pct"]:
            add("FAIL", f"{r['scenario']} run {r['repetition']}: measured read share {pct:.1f}% vs nominal {r['nominal_read_pct']}%")
        for d in ("read", "write"):
            for p in ("p95", "p99"):
                if r[d][f"lat_{p}_ms"] is None:
                    add("WARN", f"{r['scenario']} run {r['repetition']}: {d} {p} latency not reported by tool (left empty, not estimated)")
                    break
        if r["read"]["iops"] and r["write"]["iops"] and r["read"]["bw_bytes_s"]:
            bs = r["read"]["bw_bytes_s"] / r["read"]["iops"]
            if abs(bs - round(bs)) > 1 and bs > 1:
                add("WARN", f"{r['scenario']} run {r['repetition']}: mean read I/O size {bs:.0f} B (unexpected)")
    # cross-scenario consistency (same config); relies on manifest workload
    if manifest.get("mode") == "SIMULATED":
        add("INFO", "SIMULATED data: validates parsing/analysis/reporting only. NOT hardware performance.")
    # variability
    for sk, lst in by.items():
        s = summarize([run_metrics(r)["agg_iops"] for r in lst])
        if s and s["cv_pct"] is not None and s["cv_pct"] > sf["cv_warn_pct"]:
            add("WARN", f"scenario {sk}: aggregate IOPS CV {s['cv_pct']}% > {sf['cv_warn_pct']}% - investigate (cache warm-up, background load, network) before reporting")
    # aggregate-vs-component sanity
    for r in ok:
        m = run_metrics(r)
        if abs(m["agg_iops"] - (m["read_iops"] or 0) - (m["write_iops"] or 0)) > 1e-6:
            add("FAIL", "aggregate IOPS != read + write")
    # link ceiling: 1 Gb/s ~ 125 MB/s raw; flag if measured exceeds physical capability
    for r in ok:
        m = run_metrics(r)
        if m["agg_mb_s"] > 125:
            add("WARN", f"{r['scenario']} run {r['repetition']}: {m['agg_mb_s']:.0f} MB/s exceeds 1 GbE line rate (125 MB/s) - "
                        "check duplex (full-duplex read+write can approach 2x), caching or wrong path")
    return issues


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--evidence-dir", required=True)
    ap.add_argument("--config")
    a = ap.parse_args()
    ev = Path(a.evidence_dir)
    runs = [load_json(p) for p in sorted((ev / "results" / "runs").glob("*.json"))]
    if not runs:
        sys.exit("no runs found under results/runs")
    manifest = load_json(ev / "manifest.json") if (ev / "manifest.json").exists() else {"mode": "UNKNOWN"}
    cfg = load_json(a.config) if a.config else (load_json(ev / "config_used.json") if (ev / "config_used.json").exists() else None)
    issues = qa(runs, manifest, cfg)
    scenarios = {}
    for r in runs:
        scenarios.setdefault(r["scenario"], {"label": r["scenario_label"], "nominal_read_pct": r["nominal_read_pct"], "runs": []})
        entry = {"repetition": r["repetition"], "status": r["status"], "start": r.get("start"), "end": r.get("end"),
                 "exit_code": r.get("exit_code"), "warnings": r.get("warnings", []), "raw_file": r.get("raw_file"),
                 "command": r.get("command"), "latency_source": r.get("latency_source")}
        if r["status"] == "OK":
            entry["metrics"] = {k: fnum(v, 4) for k, v in run_metrics(r).items()}
        scenarios[r["scenario"]]["runs"].append(entry)
    for sk, sc in scenarios.items():
        good = [e["metrics"] for e in sc["runs"] if e["status"] == "OK"]
        sc["summary"] = {k: summarize([m.get(k) for m in good]) for k, _, _ in METRICS}
        sc["summary_note"] = ("Latency summary rows are statistics OF PER-RUN values (e.g. mean of per-run p95); "
                              "they are not a pooled percentile.")
    pre = ev / "preflight" / "preflight_report.json"
    result = {
        "schema_version": "1.0",
        "mode": manifest.get("mode", "UNKNOWN"),
        "banner": ("SIMULATED / PIPELINE VALIDATION ONLY - NOT A MEASUREMENT OF ANY PHYSICAL SYSTEM"
                   if manifest.get("mode") == "SIMULATED" else None),
        "run_id": manifest.get("run_id", ev.name),
        "tool": manifest.get("tool"), "tool_version": manifest.get("tool_version"),
        "workload": manifest.get("workload"),
        "preflight": load_json(pre) if pre.exists() else None,
        "scenarios": scenarios,
        "metric_units": {k: {"label": l, "unit": u} for k, l, u in METRICS},
        "telemetry": telemetry_summary(ev),
        "qa_issues": issues,
        "qa_status": "FAIL" if any(i["level"] == "FAIL" for i in issues) else ("WARN" if any(i["level"] == "WARN" for i in issues) else "PASS"),
        "measurement_scope": ("Application-visible SMB performance from the Windows client. Physical-media "
                              "performance is NOT claimed: ZFS ARC, SMB/client caching and network limits are in the path."),
    }
    save_json(ev / "results" / "results.json", result)
    md = ["# QA report", f"\nStatus: **{result['qa_status']}**   Mode: **{result['mode']}**\n"]
    md += [f"- **{i['level']}** {i['message']}" for i in issues] or ["- no issues"]
    (ev / "results" / "qa_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    sys.exit(1 if result["qa_status"] == "FAIL" else 0)


if __name__ == "__main__":
    main()
