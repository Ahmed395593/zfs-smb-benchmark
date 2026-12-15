#!/usr/bin/env python3
"""Pre-flight validation. Reads discovery evidence + config, writes preflight_report.json/.md.

Each check is PASS / FAIL / WARN / NOT VERIFIED. Exit code 1 if any FAIL (critical prerequisite).
Usage:
  preflight.py --config config/benchmark_config.json --evidence-dir evidence/RUN \
      [--zfs-discovery zfs_discovery.txt] [--windows-discovery windows_discovery.json] \
      [--network-validation network_validation.json]
Defaults look in <evidence-dir>/discovery/.
This script is read-only apart from the report files; it only calls shutil.disk_usage on the share.
"""
import argparse
import shutil
import sys
from pathlib import Path

from common import load_json, save_json, size_to_mib, NOT_COLLECTED as NC
from discovery_parser import parse_zfs_discovery

PASS, FAIL, WARN, NV = "PASS", "FAIL", "WARN", "NOT VERIFIED"


def dialect_tuple(d):
    try:
        return tuple(int(x) for x in str(d).split("."))
    except ValueError:
        return None


def run_checks(cfg, zfs, win, net, share_free_gib=None):
    checks = []

    def add(n, name, status, detail):
        checks.append({"id": n, "check": name, "status": status, "detail": detail})

    wl, sf, ex = cfg["workload"], cfg["safety"], cfg["expected"]
    ws_mib = wl["working_set_gib"] * 1024

    # 1 identity
    zh = zfs.get("hostname", NC) if zfs else NC
    wh = (win or {}).get("system", {}).get("hostname", NC) if win else NC
    add(1, "Client and server identity", PASS if NC not in (zh, wh) else (WARN if zfs or win else NV),
        f"client={wh}; server={zh}")

    # 2 topology
    if zfs:
        z = zfs["zpool"]
        leaves, groups, special = z["leaf_disks"], z["vdev_groups"], z["special_vdevs"]
        if z["pool"] == NC:
            add(2, "Single physical data disk, no RAID/mirror", NV, "zpool status not parseable")
        elif groups or special or len(leaves) != 1:
            add(2, "Single physical data disk, no RAID/mirror", FAIL,
                f"leaf disks={leaves}; redundancy/aux vdevs={groups + special}")
        else:
            add(2, "Single physical data disk, no RAID/mirror", PASS,
                f"pool {z['pool']}: exactly one data vdev {leaves[0]}, no mirror/raidz/log/cache/special. "
                "Confirm the vdev maps to ONE physical disk (not a hardware-RAID LUN) - see disk model below.")
    else:
        add(2, "Single physical data disk, no RAID/mirror", NV, "no ZFS discovery supplied")

    # 3 health
    if zfs:
        st = zfs["zpool"]["state"]
        add(3, "ZFS pool health", PASS if st == "ONLINE" else (NV if st == NC else FAIL),
            f"state={st}; errors={zfs['zpool']['errors']}")
    else:
        add(3, "ZFS pool health", NV, "no ZFS discovery")

    # 4 config captured
    if zfs:
        dp = zfs["dataset_props"]
        missing = [k for k in ("recordsize", "compression", "dedup", "atime", "sync") if dp.get(k) == NC]
        add(4, "Pool/dataset configuration captured", PASS if not missing and zfs["pool_props"].get("ashift") != NC
            else WARN, f"ashift={zfs['pool_props'].get('ashift')}; recordsize={dp.get('recordsize')}; "
                       f"compression={dp.get('compression')}; dedup={dp.get('dedup')}; sync={dp.get('sync')}; "
                       f"atime={dp.get('atime')}; missing={missing}")
    else:
        add(4, "Pool/dataset configuration captured", NV, "no ZFS discovery")

    # 5 SMB dialect
    dialect = None
    if net and isinstance(net.get("smb_connections"), list) and net["smb_connections"]:
        dialect = net["smb_connections"][0].get("Dialect")
    elif win and isinstance(win.get("smb_connections"), list) and win["smb_connections"]:
        dialect = win["smb_connections"][0].get("Dialect")
    tcp = (net or {}).get("tcp445_open")
    src = "client"
    if not dialect and zfs and isinstance(zfs["smb"].get("protocols_in_use_seen"), list):
        seen = [x.replace("SMB", "").replace("_", ".") for x in zfs["smb"]["protocols_in_use_seen"]]
        if seen:
            dialect, src = max(seen, key=lambda d: dialect_tuple(d) or (0,)), "server smbstatus"
    if dialect:
        ok = (dialect_tuple(dialect) or (0,)) >= dialect_tuple(ex["min_smb_dialect"])
        add(5, "SMB connectivity and dialect", PASS if ok and tcp is not False else FAIL,
            f"dialect={dialect} (from {src}); tcp445={tcp}; required>={ex['min_smb_dialect']}")
    else:
        add(5, "SMB connectivity and dialect", WARN if tcp else NV,
            f"tcp445={tcp}; no active SMB connection seen - open the share, then re-run network_validation.ps1")

    # 6 link speed (both ends)
    cl_mbps = (net or {}).get("nic", {}).get("link_speed_mbps") if isinstance((net or {}).get("nic"), dict) else None
    sv_mbps = zfs["nic"].get("speed_mbps") if zfs else None
    want = ex["link_speed_mbps"]
    bits = []
    for who, v in (("client", cl_mbps), ("server", sv_mbps)):
        bits.append(f"{who}={'NOT VERIFIED' if v is None else str(v) + ' Mb/s'}")
    if cl_mbps is None and sv_mbps is None:
        add(6, f"Negotiated {want} Mb/s link", NV, "; ".join(bits))
    elif any(v is not None and v != want for v in (cl_mbps, sv_mbps)):
        add(6, f"Negotiated {want} Mb/s link", FAIL, "; ".join(bits) + f" (expected {want})")
    else:
        full = (net or {}).get("nic", {}).get("full_duplex") if isinstance((net or {}).get("nic"), dict) else None
        duplex_ok = (zfs["nic"]["duplex"] if zfs else "Full") == "Full" and full is not False
        add(6, f"Negotiated {want} Mb/s link", PASS if (cl_mbps and sv_mbps and duplex_ok) else WARN,
            "; ".join(bits) + (f"; duplex client_full={full}, server={zfs['nic']['duplex'] if zfs else NC}"))

    # 7 capacity
    need_gib = wl["working_set_gib"]
    if share_free_gib is None:
        add(7, "Free capacity for test files", NV, "share path not reachable from this host or not supplied")
    else:
        lim = share_free_gib * sf["max_free_fraction"]
        if need_gib > lim or share_free_gib - need_gib < sf["min_free_reserve_gib"]:
            add(7, "Free capacity for test files", FAIL,
                f"free={share_free_gib:.1f} GiB; need {need_gib} GiB (limit {sf['max_free_fraction']*100:.0f}% of free "
                f"and >= {sf['min_free_reserve_gib']} GiB reserve left)")
        else:
            add(7, "Free capacity for test files", PASS, f"free={share_free_gib:.1f} GiB; need {need_gib} GiB")

    # 8 baselines
    notes, st = [], PASS
    if zfs:
        thr = zfs.get("cpu_threads")
        if zfs.get("load1") is not None and isinstance(thr, int) and zfs["load1"] > 0.5 * thr:
            st = WARN
            notes.append(f"server load1={zfs['load1']} on {thr} threads")
        else:
            notes.append(f"server load1={zfs.get('load1')}")
        if zfs["nic"].get("stat_rx_errors") not in (NC, "0") or zfs["nic"].get("stat_tx_errors") not in (NC, "0"):
            st = WARN
            notes.append("server NIC reports errors")
    else:
        st = NV
    if net and isinstance(net.get("ping"), dict) and net["ping"].get("loss_pct", 0) > 0:
        st = WARN if st == PASS else st
        notes.append(f"ping loss {net['ping']['loss_pct']}%")
    add(8, "Client/server baseline (load, NIC errors, loss)", st, "; ".join(notes) or "no data")

    # 9 authorization
    au = cfg["authorization"]
    if au.get("confirmed") and au.get("authorized_by"):
        add(9, "Infrastructure-owner authorization", PASS, f"authorized_by={au['authorized_by']}; ref={au.get('reference')}")
    else:
        add(9, "Infrastructure-owner authorization", FAIL,
            "authorization.confirmed/authorized_by not set in config. Obtain the owner's written approval first.")

    # 10 dedicated location
    sub = cfg["target"].get("subdir", "")
    if not au.get("benchmark_location_is_dedicated_and_disposable"):
        add(10, "Dedicated, non-production benchmark location", FAIL,
            "benchmark_location_is_dedicated_and_disposable is not confirmed true")
    elif not sub.startswith("qs_bench"):
        add(10, "Dedicated, non-production benchmark location", FAIL, f"subdir {sub!r} must start with 'qs_bench'")
    else:
        add(10, "Dedicated, non-production benchmark location", PASS,
            f"subdir={sub}; runner refuses any existing directory lacking its marker file")

    # cache analysis (informational but recorded in the same table)
    if zfs and isinstance(zfs.get("arc"), dict) and zfs["arc"].get("c_max_bytes"):
        arc_gib = zfs["arc"]["c_max_bytes"] / 2**30
        ram_gib = zfs.get("ram_total_gib")
        cl_ram = (win or {}).get("system", {}).get("ram_gib") if win else None
        f = sf["cache_margin_factor"]
        parts = [f"ARC max={arc_gib:.1f} GiB", f"server RAM={ram_gib} GiB", f"client RAM={cl_ram} GiB",
                 f"working set={need_gib} GiB"]
        if need_gib < f * arc_gib:
            add(11, "Working set vs ZFS ARC", WARN,
                "; ".join(parts) + f". Working set < {f}x ARC max: reads may be served from ARC; results "
                "are application-visible SMB performance, NOT physical-disk performance.")
        else:
            add(11, "Working set vs ZFS ARC", PASS, "; ".join(parts) + f". >= {f}x ARC max; "
                "ARC hit ratio during runs (telemetry) still decides - verify, do not assume.")
    else:
        add(11, "Working set vs ZFS ARC", NV, "ARC size not collected; cannot judge cache effects")

    # disk identity
    if zfs:
        m = zfs["disk_smart"].get("model", NC)
        add(12, "Physical disk identity", PASS if m != NC else WARN,
            f"model={m}; firmware={zfs['disk_smart'].get('firmware')}; lsblk={zfs['disks_seen']}")
    return checks


def overall(checks):
    s = {c["status"] for c in checks}
    if FAIL in s:
        return "FAIL"
    if WARN in s or NV in s:
        return "PASS WITH WARNINGS"
    return "PASS"


def to_markdown(checks, status):
    lines = [f"# Pre-flight report\n\n**Overall: {status}**\n", "| # | Check | Status | Detail |", "|---|---|---|---|"]
    for c in checks:
        lines.append(f"| {c['id']} | {c['check']} | **{c['status']}** | {c['detail'].replace('|', '/')} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--evidence-dir", required=True)
    ap.add_argument("--zfs-discovery")
    ap.add_argument("--windows-discovery")
    ap.add_argument("--network-validation")
    a = ap.parse_args()
    ev = Path(a.evidence_dir)
    d = ev / "discovery"
    cfg = load_json(a.config)

    def pick(arg, name):
        p = Path(arg) if arg else d / name
        return p if p.exists() else None

    zp, wp, np_ = pick(a.zfs_discovery, "zfs_discovery.txt"), pick(a.windows_discovery, "windows_discovery.json"), \
        pick(a.network_validation, "network_validation.json")
    zfs = parse_zfs_discovery(zp.read_text(encoding="utf-8", errors="replace")) if zp else None
    win = load_json(wp) if wp else None
    net = load_json(np_) if np_ else None
    free = None
    base = cfg["target"].get("base_path")
    if base and Path(base).exists():
        free = shutil.disk_usage(base).free / 2**30
    checks = run_checks(cfg, zfs, win, net, free)
    status = overall(checks)
    out = ev / "preflight"
    save_json(out / "preflight_report.json", {"overall": status, "checks": checks,
                                              "server_profile": zfs, "inputs": [str(x) for x in (zp, wp, np_) if x]})
    (out / "preflight_report.md").write_text(to_markdown(checks, status), encoding="utf-8")
    print(to_markdown(checks, status))
    sys.exit(1 if status == "FAIL" else 0)


if __name__ == "__main__":
    main()
