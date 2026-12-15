"""Parsers that normalise raw fio / DiskSpd output into one metric model.

Normalised record:
{
  "tool": "fio"|"diskspd", "runtime_s": float,
  "read":  {"ios", "iops", "bw_bytes_s", "lat_avg_ms", "lat_p50_ms", "lat_p95_ms", "lat_p99_ms"},
  "write": {... same ...},
  "latency_source": str   # which latency (completion/total) and how percentiles were obtained
}
Any value the tool did not report is None (never invented).
"""
import json
import xml.etree.ElementTree as ET


def _empty():
    return {k: None for k in ("ios", "iops", "bw_bytes_s", "lat_avg_ms",
                              "lat_p50_ms", "lat_p95_ms", "lat_p99_ms")}


def _pct(percentiles, want):
    """Look up a percentile in a dict keyed by strings like '95.000000'."""
    for k, v in (percentiles or {}).items():
        try:
            if abs(float(k) - want) < 1e-9:
                return v
        except ValueError:
            continue
    return None


def parse_fio_json(text):
    """Parse `fio --output-format=json[+]` output (group_reporting => jobs[0])."""
    start = text.find("{")  # fio may print warnings before the JSON document
    if start < 0:
        raise ValueError("no JSON object found in fio output")
    data = json.loads(text[start:])
    jobs = data.get("jobs") or []
    if not jobs:
        raise ValueError("fio output has no jobs")
    if len(jobs) > 1:
        raise ValueError(f"expected 1 grouped job, got {len(jobs)}; use group_reporting=1")
    job = jobs[0]
    out = {"tool": "fio", "fio_version": data.get("fio version"),
           "read": _empty(), "write": _empty()}
    out["runtime_s"] = (job.get("job_runtime") or job.get("read", {}).get("runtime", 0)) / 1000.0
    used_lat = None
    for d in ("read", "write"):
        sec = job.get(d) or {}
        if not sec.get("total_ios"):
            continue
        r = out[d]
        r["ios"] = sec["total_ios"]
        r["iops"] = sec.get("iops")
        r["bw_bytes_s"] = sec.get("bw_bytes") if sec.get("bw_bytes") is not None else (
            sec["bw"] * 1024 if sec.get("bw") is not None else None)
        # Prefer total latency (submission->completion) when fio reported it, else completion latency.
        for key, label in (("lat_ns", "total latency (lat)"), ("clat_ns", "completion latency (clat)")):
            blk = sec.get(key)
            if blk and blk.get("mean") is not None:
                r["lat_avg_ms"] = blk["mean"] / 1e6
                pc = blk.get("percentile")
                for want, name in ((50.0, "lat_p50_ms"), (95.0, "lat_p95_ms"), (99.0, "lat_p99_ms")):
                    v = _pct(pc, want)
                    r[name] = None if v is None else v / 1e6
                used_lat = used_lat or label
                break
    out["latency_source"] = (f"fio {used_lat}; percentiles from fio's own histogram "
                             "(percentile_list), not recomputed" if used_lat else "NOT AVAILABLE")
    return out


def parse_diskspd_xml(text):
    """Parse `diskspd -Rxml -L` output. Percentiles come from DiskSpd's <Latency><Bucket> table.

    NOTE: written against DiskSpd's documented XML schema; validate against a real
    run on first use (see references/troubleshooting.md).
    """
    start = text.find("<Results")
    if start < 0:
        raise ValueError("no <Results> element found in DiskSpd XML output")
    root = ET.fromstring(text[start:text.rfind("</Results>") + len("</Results>")])
    ts = root.find("TimeSpan")
    if ts is None:
        raise ValueError("DiskSpd XML has no TimeSpan")
    secs = float(ts.findtext("TestTimeSeconds"))
    out = {"tool": "diskspd", "runtime_s": secs, "read": _empty(), "write": _empty()}
    sums = {"read": [0, 0], "write": [0, 0]}  # [count, bytes]
    for t in ts.iter("Target"):
        sums["read"][0] += int(t.findtext("ReadCount") or 0)
        sums["read"][1] += int(t.findtext("ReadBytes") or 0)
        sums["write"][0] += int(t.findtext("WriteCount") or 0)
        sums["write"][1] += int(t.findtext("WriteBytes") or 0)
    lat = ts.find("Latency")
    for d in ("read", "write"):
        cnt, byt = sums[d]
        if not cnt:
            continue
        r = out[d]
        cap = d.capitalize()
        r["ios"], r["iops"], r["bw_bytes_s"] = cnt, cnt / secs, byt / secs
        if lat is not None:
            avg = lat.findtext(f"Average{cap}Milliseconds")
            r["lat_avg_ms"] = float(avg) if avg not in (None, "") else None
            for b in lat.iter("Bucket"):
                p = b.findtext("Percentile")
                v = b.findtext(f"{cap}Milliseconds")
                if p is None or v in (None, ""):
                    continue
                for want, name in ((50.0, "lat_p50_ms"), (95.0, "lat_p95_ms"), (99.0, "lat_p99_ms")):
                    if abs(float(p) - want) < 1e-9:
                        r[name] = float(v)
    out["latency_source"] = ("DiskSpd -L latency (per-I/O, ms); percentiles from DiskSpd percentile "
                             "table" if lat is not None else "NOT AVAILABLE (run without -L)")
    return out


def parse_raw(tool, text):
    if tool == "fio":
        return parse_fio_json(text)
    if tool == "diskspd":
        return parse_diskspd_xml(text)
    raise ValueError(f"unknown tool {tool!r}")
