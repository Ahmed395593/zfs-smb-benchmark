# Troubleshooting

| Symptom | Cause / action |
|---|---|
| `REFUSED: ...` from runner | A safety guard fired; the message names it. Fix the cause; do not bypass. |
| fio cannot open directory | Use a mapped drive (`Z:`); UNC paths are unreliable in fio on Windows. The runner escapes the drive colon. |
| fio: ioengine `windowsaio` unknown | Not a Windows fio build. |
| No percentiles in results | Old fio, or `lat_percentiles` unsupported. Upgrade; the analyzer leaves the field empty and warns. |
| `Get-SmbConnection` Access denied | Needs elevated PowerShell (observed on a non-admin Windows 10 session). Run network_validation elevated once, or read `smbstatus -b` on the server. Check 5 stays WARN/NOT VERIFIED meanwhile. |
| SMB connection list empty | Open the share (map the drive, touch a file) first, then re-run network_validation. |
| Link not 1000 Mb/s | Cable/port/switch/NIC setting; fix, then re-run discovery. Do not benchmark at 100 Mb/s. |
| MB/s above 125 | Check duplex, caching, wrong path (local disk?). QA warns. |
| CV > 10% | Check telemetry for background load, ARC warm-up, link errors; consider longer ramp-up; never discard silently. |
| ARC hit % high | Working set too small for server RAM; raise `working_set_gib` (within the 25% free-space limit) or report as cache-assisted. |
| Server telemetry CSV empty | SSH key auth not configured or python3 missing on the server. |
| DiskSpd parse error | The parser is not yet validated against real output: keep one raw XML and adjust `parsers.parse_diskspd_xml`. |
