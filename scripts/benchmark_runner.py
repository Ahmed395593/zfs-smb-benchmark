#!/usr/bin/env python3
"""Benchmark orchestration (run on the WINDOWS CLIENT so I/O traverses SMB).

Subcommands
  plan     Print the exact commands/env that would run. Touches nothing.
  run      Execute scenarios x repetitions (requires authorization + preflight not FAIL).
  ingest   Parse raw tool output you produced yourself (or synthetic fixtures) into normalised runs.
  cleanup  Delete ONLY the runner's own files inside its marker-protected directory.

Examples
  python benchmark_runner.py plan   --config config/benchmark_config.json --evidence-dir evidence/RUN1
  python benchmark_runner.py run    --config config/benchmark_config.json --evidence-dir evidence/RUN1 --authorized
  python benchmark_runner.py cleanup --config config/benchmark_config.json --confirm-delete

Safety: never touches raw devices, refuses non-dedicated directories, checks free space, never
changes ZFS/SMB/OS settings, never takes or logs credentials. Stdlib only.
"""
import argparse
import datetime as dt
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

from common import (get_logger, load_json, save_json, size_to_mib, bs_to_bytes, redact)
from parsers import parse_raw

MARKER = ".qs_zfs_smb_bench_marker"
OWN_FILE_GLOBS = ("qs_bench.*.dat",)
SCRIPT_DIR = Path(__file__).resolve().parent


class SafetyError(Exception):
    pass


# ---------------------------------------------------------------- safety guards
def guard_target(cfg, create=False):
    """Return the validated benchmark directory (Path). Raises SafetyError on any doubt."""
    au, tg, sf = cfg["authorization"], cfg["target"], cfg["safety"]
    if not (au.get("confirmed") and au.get("authorized_by")):
        raise SafetyError("authorization.confirmed + authorized_by are not set in the config")
    if not au.get("benchmark_location_is_dedicated_and_disposable"):
        raise SafetyError("benchmark_location_is_dedicated_and_disposable is not confirmed")
    base = tg.get("base_path", "")
    if not base:
        raise SafetyError("target.base_path is empty")
    low = base.lower().replace("/", "\\")
    if low.startswith("\\\\.\\") or low.startswith("\\\\?\\globalroot") or base.startswith("/dev/") \
            or "physicaldrive" in low:
        raise SafetyError("raw-device paths are forbidden")
    if not tg.get("subdir", "").startswith("qs_bench") or any(c in tg["subdir"] for c in "/\\:"):
        raise SafetyError("target.subdir must be a single folder name starting with 'qs_bench'")
    basep = Path(base)
    if not basep.is_dir():
        raise SafetyError(f"base_path not reachable: {base}")
    if len(basep.parts) <= 1 or str(basep) == basep.anchor:
        raise SafetyError("base_path must be a folder on the share, not a drive/share root")
    d = basep / tg["subdir"]
    if d.exists():
        if not (d / MARKER).exists():
            if any(d.iterdir()):
                raise SafetyError(f"{d} exists, is not empty and has no runner marker: refusing (could be real data)")
    elif create:
        d.mkdir()
    if create and not (d / MARKER).exists():
        (d / MARKER).write_text("created by zfs-smb-benchmark; only files matching qs_bench.*.dat are ever deleted\n")
    return d


def guard_capacity(cfg, path):
    need = cfg["workload"]["working_set_gib"]
    free = shutil.disk_usage(path).free / 2**30
    sf = cfg["safety"]
    if need > free * sf["max_free_fraction"]:
        raise SafetyError(f"working set {need} GiB exceeds {sf['max_free_fraction']*100:.0f}% of free space ({free:.1f} GiB)")
    if free - need < sf["min_free_reserve_gib"]:
        raise SafetyError(f"would leave < {sf['min_free_reserve_gib']} GiB free ({free:.1f} GiB free)")
    return free


def guard_preflight(ev, skip):
    p = ev / "preflight" / "preflight_report.json"
    if skip:
        return "SKIPPED (operator override, recorded in manifest)"
    if not p.exists():
        raise SafetyError("no preflight report; run preflight.py first (or --skip-preflight, discouraged)")
    st = load_json(p)["overall"]
    if st == "FAIL":
        raise SafetyError("preflight overall status is FAIL; fix before running")
    return st


# ---------------------------------------------------------------- command construction
def fio_escape_dir(p):
    s = str(p)
    if len(s) > 1 and s[1] == ":":
        s = s[0] + "\\:" + s[2:]  # fio on Windows needs the drive colon escaped
    return s


def build_env(cfg, bench_dir):
    wl = cfg["workload"]
    per_job_mib = max(1, int(size_to_mib(f"{wl['working_set_gib']}g") / wl["numjobs"]))
    return {
        "IOENGINE": wl["ioengine"], "DIRECT": str(wl["direct"]), "BENCH_DIR": fio_escape_dir(bench_dir),
        "BS": wl["block_size"], "IODEPTH": str(wl["queue_depth"]), "NUMJOBS": str(wl["numjobs"]),
        "SIZE": f"{per_job_mib}m", "RUNTIME": str(wl["runtime_s"]), "RAMP": str(wl["ramp_s"]),
        "RANDSEED": str(wl["randseed"]),
    }, per_job_mib


def build_cmd(cfg, scen_key, bench_dir, raw_path):
    wl = cfg["workload"]
    sc = wl["scenarios"][scen_key]
    env, per_job_mib = build_env(cfg, bench_dir)
    if wl["tool"] == "fio":
        job = SCRIPT_DIR / sc["jobfile"]
        cmd = [wl["fio_path"], str(job), "--output-format=json", f"--output={raw_path}"]
        return cmd, env
    if wl["tool"] == "diskspd":
        target = Path(bench_dir) / "qs_bench.0.dat"
        cmd = [wl["diskspd_path"], f"-b{wl['block_size'].upper()}", "-r", f"-w{100 - sc['read_pct']}",
               f"-t{wl['numjobs']}", f"-o{wl['queue_depth']}", f"-d{wl['runtime_s']}", f"-W{wl['ramp_s']}",
               "-L", "-Rxml", wl["diskspd_cache_flag"], "-Z1M", f"-z{wl['randseed']}",
               f"-c{int(size_to_mib(str(wl['working_set_gib']) + 'g'))}M", str(target)]
        return cmd, env
    raise SafetyError(f"unsupported tool {wl['tool']}")


def tool_version(cfg):
    wl = cfg["workload"]
    try:
        if wl["tool"] == "fio":
            return subprocess.run([wl["fio_path"], "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
        r = subprocess.run([wl["diskspd_path"], "-?"], capture_output=True, text=True, timeout=20)
        return (r.stdout + r.stderr).splitlines()[0].strip() if (r.stdout + r.stderr) else "UNKNOWN"
    except Exception as e:
        return f"UNKNOWN ({type(e).__name__})"


def prefill(cfg, bench_dir, raw, log):
    """Lay out the test files with large sequential writes so fio's own layout (slow 4 KiB direct writes) is skipped."""
    wl = cfg["workload"]
    env, per_job_mib = build_env(cfg, bench_dir)
    cmd = [wl["fio_path"], "--name=qs_prefill", f"--ioengine={wl['ioengine']}", "--thread=1", "--direct=1",
           f"--directory={env['BENCH_DIR']}", "--filename_format=qs_bench.$jobnum.dat", f"--numjobs={wl['numjobs']}",
           f"--size={per_job_mib}m", "--rw=write", "--bs=1m", "--iodepth=4", "--refill_buffers=1",
           "--buffer_compress_percentage=0", "--group_reporting", f"--output={raw / 'prefill.txt'}"]
    log.info("PREFILL: %s", " ".join(cmd))
    t = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=max(900, per_job_mib * wl["numjobs"]))
    log.info("PREFILL done in %.0fs exit=%s", time.time() - t, p.returncode)
    if p.returncode != 0:
        raise SafetyError(f"prefill failed: {p.stderr[:300]}")


# ---------------------------------------------------------------- telemetry
def start_telemetry(cfg, ev, tag):
    tl = cfg["telemetry"]
    procs = []
    if not tl.get("enabled"):
        return procs
    coll = SCRIPT_DIR / "telemetry_collector.py"
    (ev / "telemetry").mkdir(parents=True, exist_ok=True)
    if tl.get("client"):
        f = open(ev / "telemetry" / f"{tag}_client.csv", "w")
        procs.append((subprocess.Popen([sys.executable, str(coll), "--interval", str(tl["interval_s"])], stdout=f,
                                       stderr=subprocess.DEVNULL), f))
    if tl.get("server_via_ssh") and cfg["target"].get("server_ssh"):
        f = open(ev / "telemetry" / f"{tag}_server.csv", "w")
        inp = open(coll, "rb")
        nic = cfg["target"].get("server_nic")
        args = ["ssh", "-o", "BatchMode=yes", cfg["target"]["server_ssh"], "python3", "-", "--interval",
                str(tl["interval_s"])] + (["--iface", nic] if nic else [])
        procs.append((subprocess.Popen(args, stdin=inp, stdout=f, stderr=subprocess.DEVNULL), f))
    return procs


def stop_telemetry(procs):
    for p, f in procs:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
        f.close()


# ---------------------------------------------------------------- subcommands
def cmd_plan(cfg, ev, a):
    d = Path(cfg["target"]["base_path"] or "<base_path>") / cfg["target"]["subdir"]
    env, per = build_env(cfg, d)
    wl = cfg["workload"]
    print(f"Tool: {wl['tool']}   working set: {wl['working_set_gib']} GiB total = {wl['numjobs']} x {per} MiB")
    print("Environment passed to fio job files:")
    for k, v in env.items():
        print(f"  {k}={v}")
    for rep in range(1, wl["repetitions"] + 1):
        for sk in wl["scenarios"]:
            cmd, _ = build_cmd(cfg, sk, d, f"<raw>/{sk}_run{rep}.json")
            print(f"[rep {rep}] {sk}: {' '.join(cmd)}")
    print("Order is rep-major (A,B,A,B,A,B) so slow drift hits both scenarios equally.")


def cmd_run(cfg, ev, a):
    log = get_logger("runner", ev / "logs" / "runner.log")
    if not a.authorized:
        raise SafetyError("pass --authorized to confirm the infrastructure owner approved this run")
    pf = guard_preflight(ev, a.skip_preflight)
    d = guard_target(cfg, create=True)
    free = guard_capacity(cfg, d)
    wl = cfg["workload"]
    exe = shutil.which(wl["fio_path" if wl["tool"] == "fio" else "diskspd_path"])
    if not exe:
        raise SafetyError(f"{wl['tool']} not found on PATH; see references/installation.md")
    version = tool_version(cfg)
    run_id = ev.name
    log.info("run %s tool=%s (%s) bench_dir=%s free=%.1f GiB preflight=%s", run_id, wl["tool"], version, d, free, pf)
    raw, runs = ev / "raw", ev / "results" / "runs"
    raw.mkdir(parents=True, exist_ok=True)
    runs.mkdir(parents=True, exist_ok=True)
    manifest = {"mode": "REAL", "run_id": run_id, "created": dt.datetime.now().astimezone().isoformat(),
                "tool": wl["tool"], "tool_version": version, "client_platform": platform.platform(),
                "preflight": pf, "workload": wl, "bench_dir": str(d), "runs": []}
    save_json(ev / "manifest.json", manifest)
    save_json(ev / "config_used.json", cfg)
    if wl["tool"] == "fio":
        prefill(cfg, d, raw, log)
    timeout = wl["runtime_s"] + wl["ramp_s"] + 600  # prefill already done; allowance for slow runs
    for rep in range(1, wl["repetitions"] + 1):
        for sk, sc in wl["scenarios"].items():
            tag = f"{sk}_run{rep}"
            rawp = raw / (f"{tag}.json" if wl["tool"] == "fio" else f"{tag}.xml")
            cmd, env = build_cmd(cfg, sk, d, rawp)
            log.info("START %s: %s", tag, " ".join(cmd))
            tele = start_telemetry(cfg, ev, tag)
            t0 = dt.datetime.now().astimezone()
            rec = {"scenario": sk, "scenario_label": sc["label"], "nominal_read_pct": sc["read_pct"], "repetition": rep,
                   "command": redact(" ".join(cmd)), "start": t0.isoformat(), "status": "FAILED", "warnings": []}
            try:
                p = subprocess.run(cmd, env={**os.environ, **env}, capture_output=True, text=True, timeout=timeout)
                rec["exit_code"] = p.returncode
                (raw / f"{tag}.stderr.txt").write_text(p.stderr or "", encoding="utf-8")
                if wl["tool"] == "diskspd":
                    rawp.write_text(p.stdout, encoding="utf-8")
                if p.stderr.strip():
                    rec["warnings"].append("tool wrote to stderr (see raw/%s.stderr.txt)" % tag)
                if p.returncode == 0:
                    parsed = parse_raw(wl["tool"], rawp.read_text(encoding="utf-8", errors="replace"))
                    rec.update(parsed)
                    rec["status"] = "OK"
                else:
                    log.error("%s exit code %s: %s", tag, p.returncode, p.stderr[:500])
            except subprocess.TimeoutExpired:
                rec["exit_code"] = None
                rec["warnings"].append(f"timeout after {timeout}s")
                log.error("%s timed out", tag)
            except Exception as e:  # parse failures etc. - keep the failed record, never drop it
                rec["warnings"].append(f"{type(e).__name__}: {e}")
                log.error("%s failed: %s", tag, e)
            finally:
                stop_telemetry(tele)
            rec["end"] = dt.datetime.now().astimezone().isoformat()
            rec["raw_file"] = str(rawp.relative_to(ev)) if rawp.exists() else None
            save_json(runs / f"{tag}.json", rec)
            manifest["runs"].append({"tag": tag, "status": rec["status"]})
            save_json(ev / "manifest.json", manifest)
            log.info("END %s status=%s", tag, rec["status"])
            time.sleep(5)
    log.info("complete. Next: results_analyzer.py --evidence-dir %s", ev)
    print("Done. Run cleanup explicitly when finished: benchmark_runner.py cleanup --confirm-delete")


def cmd_ingest(cfg, ev, a):
    """Parse raw files named <scenario>_run<N>.(json|xml) in --raw-dir into normalised run records."""
    src = Path(a.raw_dir)
    wl = cfg["workload"]
    runs = ev / "results" / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in sorted(src.glob("*_run*.*")):
        if f.suffix not in (".json", ".xml") or f.name.endswith(".stderr.txt"):
            continue
        stem = f.stem
        sk, _, rep = stem.rpartition("_run")
        if sk not in wl["scenarios"] or not rep.isdigit():
            continue
        sc = wl["scenarios"][sk]
        rec = {"scenario": sk, "scenario_label": sc["label"], "nominal_read_pct": sc["read_pct"],
               "repetition": int(rep), "command": "INGESTED (not executed by this tool)", "warnings": [],
               "exit_code": None, "status": "OK", "raw_file": str(f)}
        try:
            rec.update(parse_raw("fio" if f.suffix == ".json" else "diskspd", f.read_text(encoding="utf-8", errors="replace")))
        except Exception as e:
            rec["status"], rec["warnings"] = "FAILED", [f"parse error: {e}"]
        save_json(runs / f"{stem}.json", rec)
        n += 1
    save_json(ev / "manifest.json", {"mode": a.mode, "run_id": ev.name, "tool": wl["tool"],
                                     "created": dt.datetime.now().astimezone().isoformat(),
                                     "workload": wl, "source": str(src), "runs": n})
    save_json(ev / "config_used.json", cfg)
    print(f"ingested {n} raw files as mode={a.mode}")


def cmd_cleanup(cfg, ev, a):
    if not a.confirm_delete:
        raise SafetyError("cleanup deletes the benchmark data files; pass --confirm-delete")
    d = guard_target(cfg, create=False)
    if not (d / MARKER).exists():
        raise SafetyError("marker missing; nothing deleted")
    removed = 0
    for g in OWN_FILE_GLOBS:
        for f in d.glob(g):
            f.unlink()
            removed += 1
    (d / MARKER).unlink()
    try:
        d.rmdir()  # only succeeds if now empty
    except OSError:
        print(f"note: {d} not removed (contains other files)")
    print(f"removed {removed} benchmark file(s)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["plan", "run", "ingest", "cleanup"])
    ap.add_argument("--config", required=True)
    ap.add_argument("--evidence-dir", default="evidence/run")
    ap.add_argument("--authorized", action="store_true")
    ap.add_argument("--skip-preflight", action="store_true")
    ap.add_argument("--confirm-delete", action="store_true")
    ap.add_argument("--raw-dir", help="ingest: directory of raw outputs")
    ap.add_argument("--mode", default="REAL", choices=["REAL", "SIMULATED"], help="ingest: label for the evidence")
    a = ap.parse_args()
    cfg = load_json(a.config)
    ev = Path(a.evidence_dir)
    try:
        {"plan": cmd_plan, "run": cmd_run, "ingest": cmd_ingest, "cleanup": cmd_cleanup}[a.command](cfg, ev, a)
    except SafetyError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        sys.exit(3)


if __name__ == "__main__":
    main()
