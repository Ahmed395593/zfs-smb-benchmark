"""Offline QA of the whole pipeline using SYNTHETIC fixtures. Run: python -m unittest discover -s tests -v
Passing proves parsing/calculation/safety/report logic; it says nothing about real hardware."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import make_synthetic_fixtures as fx  # noqa: E402
import parsers  # noqa: E402
import preflight  # noqa: E402
import results_analyzer as ra  # noqa: E402
import benchmark_runner as br  # noqa: E402
from common import load_json, redact, size_to_mib  # noqa: E402
from discovery_parser import parse_zfs_discovery  # noqa: E402

CFG = load_json(ROOT / "config" / "benchmark_config.json")


def py(*args):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, cwd=ROOT)


class Parsing(unittest.TestCase):
    def test_fio_metrics_exact(self):
        import random
        d = fx.fio_json(random.Random(1), 80)
        p = parsers.parse_fio_json("warning\n" + json.dumps(d))
        r = d["jobs"][0]["read"]
        self.assertAlmostEqual(p["read"]["iops"], r["iops"])
        self.assertAlmostEqual(p["read"]["lat_p95_ms"], r["lat_ns"]["percentile"]["95.000000"] / 1e6)
        self.assertIn("lat", p["latency_source"])
        m = ra.run_metrics({**p, "scenario": "x"})
        self.assertAlmostEqual(m["agg_iops"], m["read_iops"] + m["write_iops"])
        self.assertAlmostEqual(m["read_mb_s"] / m["read_mib_s"], 1048576 / 1e6)

    def test_fio_pure_read_leaves_write_none(self):
        d = {"jobs": [{"job_runtime": 1000, "read": {"total_ios": 10, "iops": 10, "bw_bytes": 1, "lat_ns": {"mean": 1e6}},
                       "write": {"total_ios": 0}}]}
        p = parsers.parse_fio_json(json.dumps(d))
        self.assertIsNone(p["write"]["iops"])
        self.assertIsNone(p["read"]["lat_p95_ms"])  # not manufactured

    def test_diskspd(self):
        p = parsers.parse_diskspd_xml(fx.diskspd_xml())
        self.assertAlmostEqual(p["read"]["iops"], 25000 / 60)
        self.assertEqual(p["write"]["lat_p99_ms"], 20.0)

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            parsers.parse_fio_json("no json")

    def test_units(self):
        self.assertEqual(size_to_mib("4g"), 4096)
        self.assertEqual(size_to_mib("512k"), 0.5)


class Discovery(unittest.TestCase):
    def test_parse_fixture(self):
        z = parse_zfs_discovery(fx.ZFS_TXT)
        self.assertEqual(z["zpool"]["leaf_disks"], ["sda"])
        self.assertEqual(z["zpool"]["vdev_groups"], [])
        self.assertEqual(z["nic"]["speed_mbps"], 1000)
        self.assertEqual(z["dataset_props"]["recordsize"], "128K")
        self.assertEqual(z["dataset"], "tank/bench")
        self.assertEqual(z["pool_props"]["ashift"], "12")
        self.assertEqual(z["arc"]["c_max_bytes"], 8589934592)
        self.assertEqual(z["ram_total_gib"], 16.0)

    def test_mirror_is_fail(self):
        txt = fx.ZFS_TXT.replace("	  sda       ONLINE       0     0     0",
                                 "	  mirror-0  ONLINE       0     0     0\n	    sda     ONLINE       0     0     0\n	    sdb     ONLINE       0     0     0")
        z = parse_zfs_discovery(txt)
        cfg = copy.deepcopy(CFG)
        checks = preflight.run_checks(cfg, z, None, None, None)
        self.assertEqual(next(c for c in checks if c["id"] == 2)["status"], "FAIL")

    def test_missing_data_is_not_verified(self):
        checks = preflight.run_checks(copy.deepcopy(CFG), None, None, None, None)
        self.assertEqual(next(c for c in checks if c["id"] == 3)["status"], "NOT VERIFIED")
        self.assertEqual(next(c for c in checks if c["id"] == 9)["status"], "FAIL")  # unauthorised by default


class Safety(unittest.TestCase):
    def cfg(self, base):
        c = copy.deepcopy(CFG)
        c["authorization"].update(confirmed=True, authorized_by="tester", benchmark_location_is_dedicated_and_disposable=True)
        c["target"]["base_path"] = str(base)
        return c

    def test_unauthorised_refused(self):
        with tempfile.TemporaryDirectory() as t:
            c = self.cfg(Path(t) / "share")
            c["authorization"]["confirmed"] = False
            with self.assertRaises(br.SafetyError):
                br.guard_target(c)

    def test_raw_device_refused(self):
        c = self.cfg(r"\\.\PhysicalDrive1")
        with self.assertRaises(br.SafetyError):
            br.guard_target(c)

    def test_existing_foreign_dir_refused_and_cleanup_scoped(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t) / "share"
            (base / "qs_bench").mkdir(parents=True)
            (base / "qs_bench" / "precious.docx").write_text("x")
            c = self.cfg(base)
            with self.assertRaises(br.SafetyError):
                br.guard_target(c, create=True)

    def test_marker_dir_cleanup_only_own_files(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t) / "share"
            base.mkdir()
            c = self.cfg(base)
            d = br.guard_target(c, create=True)
            (d / "qs_bench.0.dat").write_text("x")
            (d / "other.txt").write_text("keep")
            class A: confirm_delete = True
            br.cmd_cleanup(c, Path(t), A)
            self.assertTrue((d / "other.txt").exists())
            self.assertFalse((d / "qs_bench.0.dat").exists())

    def test_capacity_guard(self):
        with tempfile.TemporaryDirectory() as t:
            c = self.cfg(t)
            c["workload"]["working_set_gib"] = 10 ** 6
            with self.assertRaises(br.SafetyError):
                br.guard_capacity(c, t)

    def test_redaction(self):
        self.assertNotIn("hunter2", redact("net use /user:bob hunter2 password=hunter2"))

    def test_plan_commands_identical_except_mix(self):
        c = copy.deepcopy(CFG)
        a, _ = br.build_cmd(c, "80_20", "Z:/qs_bench", "r.json")
        e, _ = br.build_cmd(c, "50_50", "Z:/qs_bench", "r.json")
        self.assertNotEqual(a[1], e[1])  # different job files
        ja = (ROOT / "scripts" / "benchmark_80_20.fio").read_text().splitlines()
        jb = (ROOT / "scripts" / "benchmark_50_50.fio").read_text().splitlines()
        diff = [(x, y) for x, y in zip(ja, jb) if x != y and not x.startswith(";")]
        self.assertEqual({d[0] for d in diff} | {d[1] for d in diff},
                         {"rwmixread=80", "rwmixread=50", "[qs_80_20]", "[qs_50_50]"})


class EndToEnd(unittest.TestCase):
    def test_simulated_pipeline(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            fixt, ev = t / "fx", t / "ev"
            fx.main(fixt)
            ev.mkdir()
            import shutil
            shutil.copytree(fixt / "discovery", ev / "discovery")
            cfgp = t / "cfg.json"
            c = copy.deepcopy(CFG)
            c["authorization"].update(confirmed=True, authorized_by="synthetic", benchmark_location_is_dedicated_and_disposable=True)
            c["workload"]["working_set_gib"] = 1
            cfgp.write_text(json.dumps(c))
            r = py("scripts/benchmark_runner.py", "ingest", "--config", cfgp, "--evidence-dir", ev, "--raw-dir", fixt / "raw", "--mode", "SIMULATED")
            self.assertEqual(r.returncode, 0, r.stderr)
            r = py("scripts/preflight.py", "--config", cfgp, "--evidence-dir", ev)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = py("scripts/results_analyzer.py", "--evidence-dir", ev)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            res = load_json(ev / "results" / "results.json")
            self.assertEqual(res["mode"], "SIMULATED")
            self.assertIn("SIMULATED", res["banner"])
            s = res["scenarios"]["80_20"]["summary"]["agg_iops"]
            self.assertEqual(s["n"], 3)
            self.assertLess(s["cv_pct"], 10)
            r = py("scripts/report_generator.py", "--evidence-dir", ev, "--today", "2026-12-13")
            self.assertEqual(r.returncode, 0, r.stderr)
            rep = ev / "report"
            self.assertTrue((rep / "performance_sheet_SIMULATED.xlsx").exists())
            self.assertIn("SIMULATED", (rep / "technical_report_SIMULATED.md").read_text(encoding="utf-8"))
            self.assertIn("Tuesday 15 December 2026", (rep / "bid_response.md").read_text(encoding="utf-8"))
            self.assertNotIn("DEADLINE", (rep / "bid_response.md").read_text(encoding="utf-8"))
            from openpyxl import load_workbook
            wb = load_workbook(rep / "performance_sheet_SIMULATED.xlsx")
            self.assertIn("SIMULATED", wb["E Results"]["A1"].value)

    def test_ratio_qa_fails(self):
        runs = [{"scenario": "80_20", "scenario_label": "x", "nominal_read_pct": 80, "repetition": i, "status": "OK",
                 "read": {"ios": 50, "iops": 5, "bw_bytes_s": 1, "lat_avg_ms": 1, "lat_p50_ms": 1, "lat_p95_ms": 1, "lat_p99_ms": 1},
                 "write": {"ios": 50, "iops": 5, "bw_bytes_s": 1, "lat_avg_ms": 1, "lat_p50_ms": 1, "lat_p95_ms": 1, "lat_p99_ms": 1}}
                for i in (1, 2, 3)]
        issues = ra.qa(runs, {"mode": "REAL"}, CFG)
        self.assertTrue(any(i["level"] == "FAIL" and "read share" in i["message"] for i in issues))

    def test_stats(self):
        s = ra.summarize([10, 20, 30])
        self.assertEqual((s["mean"], s["median"], s["min"], s["max"], s["stdev"]), (20, 20, 10, 30, 10))
        self.assertEqual(s["cv_pct"], 50.0)


if __name__ == "__main__":
    unittest.main()
