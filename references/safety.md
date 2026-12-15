# Safety

Enforced in code (`benchmark_runner.py`, tested in `tests/test_pipeline.py`):
- Authorization fields must be set; pre-flight checks 9/10 fail otherwise; `run` needs `--authorized`.
- Raw-device paths (`\\.\PhysicalDrive`, `/dev/`) refused; drive/share root refused.
- Test folder must be named `qs_bench*`; an existing folder without the runner marker is refused if non-empty.
- Free space: working set <= `max_free_fraction` (25%) of free and >= `min_free_reserve_gib` (20) left over.
- Cleanup deletes only `qs_bench.*.dat` and the marker, and requires `--confirm-delete`.
- Credentials are never requested; logs pass through a redaction filter. SSH must be key-based (`BatchMode=yes`).
- Discovery scripts are read-only. Nothing sets ZFS properties, SMB options, firewall or NIC settings.

Operator responsibilities: written owner approval, confirm the share is disposable, avoid business hours, keep other clients off the
server during runs, and run unelevated (elevation is only useful for the SMB dialect query).
