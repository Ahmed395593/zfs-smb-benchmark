#!/usr/bin/env python3
"""Resource telemetry sampler. Stdlib only, read-only, needs no admin rights.

Linux (ZFS server):  emits CSV to stdout: ts, cpu_pct, mem_avail_mb, arc_size_mb, arc_hit_pct_interval,
                     net_rx_mbps, net_tx_mbps, disk_read_mbps, disk_write_mbps, load1
Windows (client):    passes through `typeperf` CSV (CPU, memory, NIC throughput, SMB client counters).

Usage:
  telemetry_collector.py --interval 1 [--duration 130] [--iface eth0]
Remote (server) use from the Windows client, key-based SSH only:
  ssh -o BatchMode=yes user@server python3 - --interval 1 < telemetry_collector.py > server_telemetry.csv
Stop by terminating the process; every sample is flushed immediately.
"""
import argparse
import os
import subprocess
import sys
import time

WIN_COUNTERS = [
    r"\Processor(_Total)\% Processor Time",
    r"\Memory\Available MBytes",
    r"\Network Interface(*)\Bytes Received/sec",
    r"\Network Interface(*)\Bytes Sent/sec",
    r"\Network Interface(*)\Packets Received Errors",
    r"\Network Interface(*)\Packets Outbound Discarded",
    r"\SMB Client Shares(*)\Avg. sec/Read",
    r"\SMB Client Shares(*)\Avg. sec/Write",
    r"\SMB Client Shares(*)\Read Requests/sec",
    r"\SMB Client Shares(*)\Write Requests/sec",
]


def _read(path):
    with open(path) as f:
        return f.read()


def _cpu():
    p = _read("/proc/stat").splitlines()[0].split()[1:]
    v = list(map(int, p))
    return sum(v) - v[3] - (v[4] if len(v) > 4 else 0), sum(v)  # busy, total


def _mem_avail_mb():
    for line in _read("/proc/meminfo").splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1024
    return None


def _arc():
    try:
        d = {}
        for line in _read("/proc/spl/kstat/zfs/arcstats").splitlines()[2:]:
            f = line.split()
            d[f[0]] = int(f[2])
        return d
    except Exception:
        return {}


def _net(iface):
    rx = tx = 0
    for line in _read("/proc/net/dev").splitlines()[2:]:
        name, data = line.split(":", 1)
        name = name.strip()
        if (iface and name == iface) or (not iface and name != "lo" and not name.startswith(("veth", "docker", "br-"))):
            f = data.split()
            rx += int(f[0])
            tx += int(f[8])
    return rx, tx


def _disk():
    r = w = 0
    for line in _read("/proc/diskstats").splitlines():
        f = line.split()
        name = f[2]
        if name.startswith(("loop", "ram", "zd", "dm-", "md")) or name[-1].isdigit() and not name.startswith("nvme"):
            continue  # whole devices only (partitions excluded; nvme names end in digits so keep nvmeXnY only)
        if name.startswith("nvme") and "p" in name[4:]:
            continue
        r += int(f[5]) * 512
        w += int(f[9]) * 512
    return r, w


def linux_loop(interval, duration, iface):
    print("ts,cpu_pct,mem_avail_mb,arc_size_mb,arc_hit_pct_interval,net_rx_mbps,net_tx_mbps,"
          "disk_read_mbps,disk_write_mbps,load1", flush=True)
    pb, pt = _cpu()
    prx, ptx = _net(iface)
    pdr, pdw = _disk()
    pa = _arc()
    t0 = time.time()
    while duration is None or time.time() - t0 < duration:
        time.sleep(interval)
        b, t = _cpu()
        rx, tx = _net(iface)
        dr, dw = _disk()
        a = _arc()
        dh = a.get("hits", 0) - pa.get("hits", 0)
        dm = a.get("misses", 0) - pa.get("misses", 0)
        hit = 100.0 * dh / (dh + dm) if (dh + dm) else ""
        cpu = 100.0 * (b - pb) / (t - pt) if t > pt else ""
        mb = lambda x: x / 1e6 / interval  # decimal MB/s
        row = [time.strftime("%Y-%m-%dT%H:%M:%S"), cpu, _mem_avail_mb(),
               a.get("size", 0) / 1048576 if a else "", hit,
               mb(rx - prx) * 8 / 1.0, mb(tx - ptx) * 8 / 1.0,  # Mbit/s
               mb(dr - pdr), mb(dw - pdw), os.getloadavg()[0]]
        print(",".join("" if v == "" or v is None else (f"{v:.3f}" if isinstance(v, float) else str(v)) for v in row),
              flush=True)
        pb, pt, prx, ptx, pdr, pdw, pa = b, t, rx, tx, dr, dw, a


def windows_loop(interval, duration):
    cmd = ["typeperf", *WIN_COUNTERS, "-si", str(interval), "-y"]
    if duration:
        cmd += ["-sc", str(max(1, int(duration / interval)))]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
    try:
        for line in p.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
    finally:
        p.terminate()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--duration", type=float, default=None, help="seconds; default run until terminated")
    ap.add_argument("--iface", default=None, help="Linux NIC to monitor (default: all non-loopback)")
    a = ap.parse_args()
    try:
        if sys.platform.startswith("win"):
            windows_loop(a.interval, a.duration)
        elif sys.platform.startswith("linux"):
            linux_loop(a.interval, a.duration, a.iface)
        else:
            sys.exit(f"unsupported platform {sys.platform}")
    except (KeyboardInterrupt, BrokenPipeError):
        pass


if __name__ == "__main__":
    main()
