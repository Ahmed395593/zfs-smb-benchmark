"""Turns the text emitted by zfs_discovery.sh into a structured server profile.

Everything not found is "NOT COLLECTED"; nothing is inferred beyond what the text states.
"""
import re
from common import NOT_COLLECTED as NC


def split_sections(text):
    secs, cur = {}, None
    for line in text.splitlines():
        m = re.match(r"^### (\S+)", line)
        if m:
            cur = m.group(1)
            secs[cur] = []
        elif cur:
            secs[cur].append(line)
    return {k: "\n".join(v) for k, v in secs.items()}


def kv(block):
    d = {}
    for line in block.splitlines():
        m = re.match(r"^([A-Za-z0-9_.]+)=(.*)$", line)
        if m:
            d[m.group(1)] = m.group(2).strip()
    return d


def parse_zpool_status(block):
    """Return pool name/state and the vdev structure found under 'config:'."""
    info = {"pool": NC, "state": NC, "vdev_groups": [], "leaf_disks": [], "special_vdevs": [], "errors": NC}
    m = re.search(r"^\s*pool:\s*(\S+)", block, re.M)
    if m:
        info["pool"] = m.group(1)
    m = re.search(r"^\s*state:\s*(\S+)", block, re.M)
    if m:
        info["state"] = m.group(1)
    m = re.search(r"^errors:\s*(.*)$", block, re.M)
    if m:
        info["errors"] = m.group(1).strip()
    cfg = re.search(r"config:\s*\n(.*?)(?:\n\s*\n|\nerrors:)", block, re.S)
    if not cfg:
        return info
    section = None  # None=data, else log/cache/spares/special/dedup
    for line in cfg.group(1).splitlines()[1:]:  # skip NAME STATE header
        if not line.strip() or line.strip().startswith("NAME"):
            continue
        name = line.split()[0]
        if name == info["pool"]:
            continue
        if name in ("logs", "cache", "spares", "special", "dedup"):
            section = name
            continue
        if re.match(r"^(mirror|raidz[123]?|draid\S*|replacing|spare)(-\d+)?$", name):
            (info["special_vdevs"] if section else info["vdev_groups"]).append(
                (section or "data") + ":" + name)
            continue
        entry = (section or "data") + ":" + name
        if section:
            info["special_vdevs"].append(entry)
        else:
            info["leaf_disks"].append(name)
    return info


def parse_ethtool(block):
    sp = re.search(r"Speed:\s*(\S+)", block)
    du = re.search(r"Duplex:\s*(\S+)", block)
    ln = re.search(r"Link detected:\s*(\S+)", block)
    drv = re.search(r"^driver:\s*(\S+)", block, re.M)
    ver = re.search(r"^version:\s*(.+)$", block, re.M)
    fw = re.search(r"^firmware-version:\s*(.+)$", block, re.M)
    return {
        "speed": sp.group(1) if sp else NC,
        "speed_mbps": int(re.match(r"(\d+)", sp.group(1)).group(1)) if sp and re.match(r"\d+", sp.group(1)) else None,
        "duplex": du.group(1) if du else NC,
        "link_detected": ln.group(1) if ln else NC,
        "driver": drv.group(1) if drv else NC,
        "driver_version": ver.group(1).strip() if ver else NC,
        "firmware": fw.group(1).strip() if fw else NC,
    }


def parse_arcstats(block):
    d = {}
    for line in block.splitlines():
        f = line.split()
        if len(f) == 3 and f[2].isdigit():
            d[f[0]] = int(f[2])
    return d


def parse_zfs_discovery(text):
    s = split_sections(text)
    ident = s.get("identity", "")
    osr = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', ident, re.M))
    hw = kv(s.get("hardware", ""))
    meminfo = dict(re.findall(r"^(\w+):\s+(\d+)\s*kB", s.get("hardware", ""), re.M))
    lscpu = dict((k.strip(), v.strip()) for k, v in re.findall(r"^([A-Za-z() -]+):\s+(.+)$", s.get("hardware", ""), re.M))
    props = {}
    for line in s.get("zfs_get", "").splitlines():
        parts = line.split("\t")
        if len(parts) == 2:
            props[parts[0]] = parts[1]
    pool_props = {}
    for line in s.get("zpool_get", "").splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            pool_props[parts[1]] = parts[2]
    arc = parse_arcstats(s.get("arcstats", ""))
    net = s.get("network", "")
    netkv = kv(net)
    zv = re.search(r"zfs-(\S+)", s.get("zfs_version", ""))
    smb_ver = re.search(r"Version\s+(\S+)", s.get("smb", ""))
    smbstatus = s.get("smb", "")
    proto = re.findall(r"\bSMB\d(?:_\d+)?\b", smbstatus)
    la = re.search(r"/proc/loadavg\n(\S+)", s.get("baseline", ""))
    disks = []
    for line in s.get("block_devices", "").splitlines():
        parts = line.split()
        if len(parts) >= 3 and re.match(r"^(sd|nvme|vd|hd)", parts[0]):
            disks.append(line.strip())
    smart = {}
    for k, pat in (("model", r"(?:Device Model|Model Number|Product):\s*(.+)"),
                   ("firmware", r"Firmware Version:\s*(.+)"),
                   ("capacity", r"User Capacity:\s*(.+)")):
        m = re.search(pat, s.get("block_devices", ""))
        smart[k] = m.group(1).strip() if m else NC
    return {
        "hostname": (re.search(r"\$ hostname\n(\S+)", ident) or [None, NC])[1],
        "kernel": (re.search(r"\$ uname -a\n(.+)", ident) or [None, NC])[1],
        "os": osr.get("PRETTY_NAME", NC),
        "manufacturer": hw.get("dmi.sys_vendor", NC),
        "model": hw.get("dmi.product_name", NC),
        "cpu_model": lscpu.get("Model name", NC),
        "cpu_threads": int(lscpu["CPU(s)"]) if lscpu.get("CPU(s)", "").isdigit() else NC,
        "cpu_cores_per_socket": lscpu.get("Core(s) per socket", NC),
        "cpu_sockets": lscpu.get("Socket(s)", NC),
        "ram_total_gib": round(int(meminfo["MemTotal"]) / 1048576, 2) if "MemTotal" in meminfo else NC,
        "ram_available_gib": round(int(meminfo["MemAvailable"]) / 1048576, 2) if "MemAvailable" in meminfo else NC,
        "disks_seen": disks,
        "disk_smart": smart,
        "zfs_version": zv.group(1) if zv else NC,
        "zpool": parse_zpool_status(s.get("zpool_status", "")),
        "pool_props": {k: pool_props.get(k, NC) for k in ("ashift", "size", "free", "capacity", "health", "autotrim", "fragmentation")},
        "dataset": (re.search(r"\$ zfs get -H -o property,value all (\S+)", s.get("zfs_get", "")) or [None, NC])[1],
        "dataset_props": {k: props.get(k, NC) for k in
                          ("recordsize", "compression", "dedup", "atime", "sync", "primarycache", "secondarycache",
                           "logbias", "mountpoint", "available", "quota")},
        "arc": {"size_bytes": arc.get("size"), "c_max_bytes": arc.get("c_max"), "c_bytes": arc.get("c"),
                "hits": arc.get("hits"), "misses": arc.get("misses")} if arc else NC,
        "nic": {"name": netkv.get("nic", NC), "mtu": int(netkv["mtu"]) if netkv.get("mtu", "").isdigit() else NC,
                "stat_rx_errors": netkv.get("stat.rx_errors", NC), "stat_tx_errors": netkv.get("stat.tx_errors", NC),
                "stat_rx_dropped": netkv.get("stat.rx_dropped", NC), "stat_tx_dropped": netkv.get("stat.tx_dropped", NC),
                **parse_ethtool(net)},
        "smb": {"samba_version": smb_ver.group(1) if smb_ver else NC,
                "protocols_in_use_seen": sorted(set(proto)) or NC,
                "collected": "Version" in smbstatus or "smbstatus" in smbstatus},
        "load1": float(la.group(1)) if la else None,
    }
