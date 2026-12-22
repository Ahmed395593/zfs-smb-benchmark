# Setup guide: zfs-smb-benchmark

How to install the skill, prepare a target and run a first benchmark of a ZFS server over SMB from a
Windows client. It contains no credentials, addresses or site data: keep those in your own local config.

## 1. What you need

| Item | Notes |
|---|---|
| Windows benchmark client | Wired gigabit (or faster) port. Turn Wi-Fi off during measured runs. |
| Python 3.9+ | Standard library only for the runner. `pip install openpyxl` for the Excel report. |
| fio for Windows | https://github.com/axboe/fio/releases. This is the primary tool. DiskSpd is optional and its parser is unverified against a real binary. |
| OpenSSH client | Optional. Used for server discovery and server-side telemetry (key login). |
| The target server | A ZFS server exporting a dedicated, disposable SMB share (see section 3). |

Ask before installing anything on a machine that is not yours.

## 2. Install the skill

1. Copy this folder (or unzip `zfs-smb-benchmark.zip`) to `%USERPROFILE%\.claude\skills\zfs-smb-benchmark\`
   (all projects) or `.claude\skills\zfs-smb-benchmark\` (one project). The folder name must stay
   `zfs-smb-benchmark`.
2. Check the install with no hardware needed:
   ```
   python -m unittest discover -s tests
   ```
   All tests should pass. `examples/simulated/` is a labelled SIMULATED example of the outputs.

## 3. Prepare the target (what to ask IT for)

- **Disk and pool.** One data disk, one vdev, no mirror or RAID-Z, on a pool built for the test
  (not the OS disk). Record the disk model and interface, and whether a RAID controller or write cache sits in front of it.
- **Dataset and share.** A dedicated dataset with a quota, exported as one SMB share with a single test user.
  SMB 3.x allowed. Write the share settings down: they affect results.
- **Size.** Working set at least 2x the ZFS cache (ARC), otherwise reads come from RAM. Keep the pool under about 50% full.
  Volume size is roughly `(2 x ARC) / max_free_fraction` plus the free-space reserve in the config.
  Example: 8 GiB RAM server, 16 GiB working set, 100 GiB volume. A 32 GiB RAM server needs a 200 GiB volume or more.
- **Network.** A wired path with link speed confirmed at 1000 Mb/s on both ends. No Wi-Fi, VPN, QoS shaping or
  firewall inspection in between. Jumbo frames the same at every hop, and the setting recorded.
- **Quiet server.** No backups, scrubs, resilvers, snapshots, replication or other workloads during the test.
- **Access.** Address, test account, and (optional) SSH with a key for read-only discovery. Server time in sync (NTP).
- **Time window.** About 1.5 to 2 hours idle. Each scenario runs 3 repetitions of the configured runtime plus ramp.

## 4. Configure

1. Copy `config/benchmark_config.json` to `config/my_site.local.json`. Files matching `*.local.json` are
   ignored by git, so site details never get committed.
2. Fill in:

   | Section | Field | Meaning |
   |---|---|---|
   | `authorization` | `confirmed`, `authorized_by`, `reference`, `benchmark_location_is_dedicated_and_disposable` | All must be set truthfully before a real run. The runner refuses otherwise. |
   | `target` | `base_path` | A folder on the mapped share (not the share root and not a raw device). Use forward slashes, e.g. `Z:/runs`. |
   | `target` | `subdir` | Folder the runner creates and marks. Must start with `qs_bench`. |
   | `target` | `server_address`, `server_ssh`, `zfs_pool`, `zfs_dataset`, `server_nic` | Optional, used by discovery and telemetry. |
   | `workload` | block size, queue depth, jobs, runtime, ramp, `working_set_gib`, repetitions | Defaults: 4k, QD 8, 4 jobs, 120 s, 15 s ramp, 16 GiB, 3 repetitions. |
   | `safety` | `max_free_fraction`, `min_free_reserve_gib` | Caps on how much free space the run may use. |
3. Map the share on the client with the test account, over the wired adapter only:
   ```
   net use Z: \\<server-or-volume-ip>\<share> /user:<test-user> * /persistent:no
   ```
   Enter the password when prompted. Never put it in the config or in any file under this folder.

## 5. First run

Run from the `scripts` folder, in this order. Use a fresh `--evidence-dir` for each run.

```
python benchmark_runner.py plan   --config ..\config\my_site.local.json --evidence-dir ..\evidence\RUN1
python benchmark_runner.py run    --config ..\config\my_site.local.json --evidence-dir ..\evidence\RUN1 --authorized
python results_analyzer.py        --evidence-dir ..\evidence\RUN1 --config ..\config\my_site.local.json
python report_generator.py        --evidence-dir ..\evidence\RUN1 --customer "<name>" --due-date <YYYY-MM-DD>
```

- `plan` prints the exact commands and touches nothing. Read it first.
- `run` does pre-flight checks (stops on a FAIL), lays out the test files, then runs both scenarios
  (80/20 and 50/50 random read/write) and the repetitions, and records client telemetry.
- `results_analyzer.py` writes `results.json` and `qa_report.md`. Read the QA report before using the numbers.
- `report_generator.py` writes the Excel sheet, technical report and bid response under `report/`.

Discovery scripts (`windows_discovery.ps1`, `network_validation.ps1`, `zfs_discovery.sh`) feed the pre-flight
checks. Their outputs go to `<evidence-dir>\discovery\`. Run the Windows ones elevated once to capture SMB connection details.

## 6. Check the run was genuine

- The `network_validation` output shows the SMB connection on the wired adapter at the expected speed.
- The ARP entry for the server address belongs to the server's own NIC, not a router.
- Pre-flight is PASS, or its warnings are written into the report.
- ARC hit rate is low enough that reads are not served from RAM.
- Latency percentiles come from the tool output. Statistics are over repetitions, not pooled.

## 7. Clean up

```
python benchmark_runner.py cleanup --config ..\config\my_site.local.json --confirm-delete
net use Z: /delete
```
Cleanup removes only the runner's own `qs_bench.*.dat` files inside its marker-protected folder.
Remove the test account and any temporary access when the testing is finished.

## 8. If something fails

See `references/troubleshooting.md`. Safety rules are in `references/safety.md`, the method in
`references/methodology.md`, and the install notes in `references/installation.md`.
